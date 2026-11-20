"""Session-bound, explicitly invoked calendar adapters for the personal planner."""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Literal
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictBool, ValidationError, model_validator

from .store import KST, ROOT, database, encode, now
from .tools import Failure

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
TOKEN_LOCK = Lock()
EVENT_FIELDS = "id,summary,start,end,location,status,transparency,etag,extendedProperties/private"


class CalendarInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID


class CalendarRange(CalendarInput):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def valid_range(self):
        if not timedelta(0) < self.end - self.start <= timedelta(days=366):
            raise ValueError("조회 기간은 366일 이내여야 합니다.")
        return self


class RegisterPlan(CalendarInput):
    plan_id: UUID
    confirmed: StrictBool


class CalendarEvent(BaseModel):
    id: str
    title: str
    start: AwareDatetime
    end: AwareDatetime
    plan_id: UUID | None = None
    location: str | None = None


class CalendarList(BaseModel):
    provider: Literal["local", "google"]
    events: list[CalendarEvent]


class Registration(BaseModel):
    provider: Literal["local", "google"]
    event: CalendarEvent
    created: bool


class CalendarError(Exception):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.detail = {"code": code, "message": message, "retryable": retryable}


def calendar_registry():
    result = []
    for name, description, inputs, output in (
        ("list_calendar_events", "동의한 세션의 지정 기간과 겹치는 캘린더 일정 조회", CalendarRange, CalendarList),
        ("register_calendar_event", "사용자가 명시적으로 확인한 저장 계획의 캘린더 등록", RegisterPlan, Registration),
    ):
        result.append({"name": name, "type": "local_api", "description": description,
                       "endpoint": ("GET" if name.startswith("list") else "POST") + " /api/calendar/events",
                       "input": inputs.model_json_schema(), "output": output.model_json_schema(),
                       "failure": Failure.model_json_schema(),
                       "requires_confirmation": name.startswith("register")})
    return result


def initialize_calendar():
    with database(write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS calendar_events(
            sid TEXT NOT NULL, plan_id TEXT NOT NULL, start_time TEXT NOT NULL,
            end_time TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(sid,plan_id))""")
        db.execute("CREATE INDEX IF NOT EXISTS calendar_session_time ON calendar_events(sid,start_time,end_time)")


def provider():
    name = os.getenv("CALENDAR_PROVIDER", "").strip().lower() or "local"
    if name not in ("local", "google"):
        raise CalendarError("INVALID_CONFIG", "CALENDAR_PROVIDER에 local 또는 google을 설정해 주세요.")
    return name


def token_path(sid):
    return ROOT / "data" / "google-calendar" / (str(UUID(str(sid))) + ".json")


def check_owner(sid):
    raw = os.getenv("GOOGLE_CALENDAR_SESSION_ID", "").strip()
    try:
        owner = str(UUID(raw))
    except ValueError:
        raise CalendarError("CALENDAR_NOT_CONNECTED", "GOOGLE_CALENDAR_SESSION_ID에 연결할 세션 ID를 설정해 주세요.") from None
    if owner != sid:
        raise CalendarError("CALENDAR_NOT_CONNECTED", "이 세션에 연결된 Google 캘린더가 없습니다.")


def status(sid):
    try:
        name = provider()
        if name == "google":
            check_owner(sid)
            if not token_path(sid).is_file() and not os.getenv("GOOGLE_CALENDAR_ACCESS_TOKEN", "").strip():
                raise CalendarError("CALENDAR_NOT_CONNECTED", "Google Calendar OAuth 연결이 필요합니다.")
        message = "로컬 캘린더 사용 가능" if name == "local" else "Google 인증 설정 있음 · 조회 시 인증 확인"
        return {"provider": name, "connected": True, "message": message}
    except CalendarError as err:
        return {"provider": os.getenv("CALENDAR_PROVIDER", "local"), "connected": False, "message": str(err)}


def save_token(path, credentials):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        json.dump(credentials, handle)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def google_token(sid):
    check_owner(sid)
    path = token_path(sid)
    if not path.is_file():
        token = os.getenv("GOOGLE_CALENDAR_ACCESS_TOKEN", "").strip()
        if token:
            return token
        raise CalendarError("CALENDAR_NOT_CONNECTED", "Google Calendar OAuth 연결이 필요합니다.")
    with TOKEN_LOCK:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            expiration = datetime.fromisoformat(saved["expiry"].replace("Z", "+00:00"))
            if expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=timezone.utc)
            if expiration > datetime.now(timezone.utc) + timedelta(seconds=60):
                return saved["token"]
            response = httpx.post(TOKEN_ENDPOINT, timeout=12, data={
                "grant_type": "refresh_token", "refresh_token": saved["refresh_token"],
                "client_id": saved["client_id"], "client_secret": saved["client_secret"],
            })
            if response.status_code in (400, 401, 403):
                raise CalendarError("CALENDAR_NOT_CONNECTED", "Google 승인이 만료되었습니다. OAuth 연결을 다시 진행해 주세요.")
            check_response(response)
            body = response.json()
            saved.update(token=body["access_token"], expiry=(datetime.now(timezone.utc)
                         + timedelta(seconds=int(body["expires_in"]))).isoformat())
            if body.get("refresh_token"):
                saved["refresh_token"] = body["refresh_token"]
            save_token(path, saved)
            return saved["token"]
        except (ValueError, OSError, TypeError, KeyError):
            raise CalendarError("CALENDAR_NOT_CONNECTED", "저장된 인증 파일을 확인하거나 OAuth 연결을 다시 진행해 주세요.") from None


def check_response(response):
    code = response.status_code
    if 200 <= code < 300:
        return
    if code == 401:
        raise CalendarError("CALENDAR_NOT_CONNECTED", "Google 승인이 만료되었습니다. OAuth 연결을 확인해 주세요.")
    if code == 429 or (code == 403 and "rateLimitExceeded" in response.text):
        raise CalendarError("RATE_LIMITED", "Google 캘린더의 호출 한도에 도달했습니다.", True)
    if code in (403, 404):
        raise CalendarError("CALENDAR_ACCESS_DENIED", "캘린더 ID와 Google 계정의 읽기·쓰기 권한을 확인해 주세요.")
    if code in (409, 412):
        raise CalendarError("CALENDAR_CONFLICT", "일정이 변경되었습니다. 조회한 뒤 다시 확인해 주세요.", True)
    raise CalendarError("UPSTREAM_ERROR", "Google 캘린더 요청을 처리할 수 없습니다.", code >= 500)


def google_request(sid, method, suffix="", **kwargs):
    calendar = quote(os.getenv("GOOGLE_CALENDAR_ID", "").strip() or "primary", safe="")
    url = f"https://www.googleapis.com/calendar/v3/calendars/{calendar}/events{suffix}"
    headers = {"Authorization": "Bearer " + google_token(sid), **kwargs.pop("headers", {})}
    return httpx.request(method, url, headers=headers, timeout=12, **kwargs)


def local_time(value):
    return value.astimezone(KST).isoformat()


def event_time(value, default_zone):
    if value.get("dateTime"):
        parsed = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
    else:
        parsed = datetime.fromisoformat(value["date"])
    if parsed.tzinfo is None:
        zone = value.get("timeZone") or default_zone
        if zone == "Asia/Seoul":
            tz = KST
        elif zone in ("UTC", "Etc/UTC", "GMT"):
            tz = timezone.utc
        else:
            tz = ZoneInfo(zone)
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(KST)


def google_events(query):
    sid = str(query.session_id)
    # Google drops fractional seconds in list bounds. Widen the request, then filter exactly.
    lower = query.start.replace(microsecond=0)
    upper = query.end.replace(microsecond=0) + timedelta(seconds=bool(query.end.microsecond))
    params = {"timeMin": lower.isoformat(), "timeMax": upper.isoformat(), "singleEvents": "true",
              "orderBy": "startTime", "maxResults": 2500,
              "fields": f"timeZone,nextPageToken,items({EVENT_FIELDS})"}
    events = []
    seen = set()
    while True:
        response = google_request(sid, "GET", params=params)
        check_response(response)
        body = response.json()
        for row in body.get("items", []):
            if row.get("status") == "cancelled" or row.get("transparency") == "transparent":
                continue
            start = event_time(row["start"], body.get("timeZone", "Asia/Seoul"))
            end = event_time(row["end"], body.get("timeZone", "Asia/Seoul"))
            if end <= query.start or start >= query.end:
                continue
            private = row.get("extendedProperties", {}).get("private", {})
            owned = private.get("kboOwner") == owner_marker(sid)
            foreign = private.get("kboOwner") and not owned
            title = "기존 일정" if foreign else row.get("summary") or "기존 일정"
            events.append({"id": row["id"], "title": title,
                           "start": local_time(start), "end": local_time(end),
                           "plan_id": private.get("kboPlan") if owned else None,
                           "location": None if foreign else row.get("location")})
        page = body.get("nextPageToken")
        if not page:
            return events
        if page in seen:
            raise CalendarError("UPSTREAM_ERROR", "Google 캘린더의 다음 페이지를 확인할 수 없습니다.", True)
        seen.add(page)
        params["pageToken"] = page


def owner_marker(sid):
    return hashlib.sha256(("kbo-owner:" + sid).encode()).hexdigest()


def plan_event(sid, plan):
    event_id = hashlib.sha256(f"kbo-event:{sid}:{plan['id']}".encode()).hexdigest()
    return {"id": event_id, "plan_id": plan["id"], "title": "KBO 직관 · " + plan["game"],
            "location": plan["stadium"], "start": plan["start"], "end": plan["end"]}


def google_register(sid, plan, event):
    private = {"kboOwner": owner_marker(sid), "kboPlan": plan["id"]}
    content = {"summary": event["title"], "location": plan["stadium"],
               "start": {"dateTime": event["start"]}, "end": {"dateTime": event["end"]}}
    params = {"fields": EVENT_FIELDS}
    response = google_request(sid, "POST", json={"id": event["id"], **content,
                              "extendedProperties": {"private": private}}, params=params)
    if response.status_code != 409:
        check_response(response)
        return True
    # A lost successful POST and a collision have the same 409 response.
    suffix = "/" + event["id"]
    response = google_request(sid, "GET", suffix, params=params)
    check_response(response)
    existing = response.json()
    tags = existing.get("extendedProperties", {}).get("private", {})
    if (any(tags.get(k) != v for k, v in private.items())
            or existing.get("status") == "cancelled" or not existing.get("etag")):
        raise CalendarError("CALENDAR_CONFLICT", "기존 일정을 이 계획의 등록 기록으로 확인할 수 없습니다.")
    same_times = all(existing.get(k, {}).get("dateTime") and
                     event_time(existing[k], "Asia/Seoul") == datetime.fromisoformat(event[k])
                     for k in ("start", "end"))
    if not same_times or existing.get("summary") != content["summary"] or existing.get("location") != content["location"]:
        response = google_request(sid, "PATCH", suffix, params=params, json=content,
                                  headers={"If-Match": existing["etag"]})
        check_response(response)
    return False


def perform(action):
    try:
        data = action()
        return {"ok": True, "data": data, "source": "Google Calendar" if data["provider"] == "google"
                else "로컬 캘린더 · SQLite", "fetched_at": now()}
    except CalendarError as err:
        detail = err.detail
    except ValidationError:
        detail = {"code": "INVALID_INPUT", "message": "세션 ID·계획 ID·시간대 및 조회 기간을 확인해 주세요.", "retryable": False}
    except httpx.TimeoutException:
        detail = {"code": "TIMEOUT", "message": "Google 캘린더 요청 시간이 초과되었습니다.", "retryable": True}
    except httpx.RequestError:
        detail = {"code": "UPSTREAM_ERROR", "message": "Google 캘린더 연결을 확인해 주세요.", "retryable": True}
    except sqlite3.Error:
        detail = {"code": "STORAGE_ERROR", "message": "캘린더 저장소를 사용할 수 없습니다.", "retryable": True}
    except (ValueError, KeyError, TypeError, AttributeError, ZoneInfoNotFoundError):
        detail = {"code": "UPSTREAM_ERROR", "message": "캘린더 데이터 또는 시간대를 확인할 수 없습니다.", "retryable": False}
    return {"ok": False, "error": detail}


def list_calendar_events(session_id, start, end):
    def read():
        query = CalendarRange(session_id=session_id, start=start, end=end)
        name = provider()
        if name == "google":
            records = google_events(query)
        else:
            with database() as db:
                rows = db.execute("""SELECT body FROM calendar_events WHERE sid=? AND
                    start_time < ? AND end_time > ? ORDER BY start_time,plan_id""",
                    (str(query.session_id), local_time(query.end), local_time(query.start)))
                records = [json.loads(row[0]) for row in rows]
        return {"provider": name, "events": records}
    return perform(read)


def register_calendar_event(session_id, plan_id, confirmed):
    def register():
        request = RegisterPlan(session_id=session_id, plan_id=plan_id, confirmed=confirmed)
        if not request.confirmed:
            raise CalendarError("CONFIRMATION_REQUIRED", "선택한 계획의 캘린더 등록을 확인해 주세요.")
        name = provider()
        sid, pid = str(request.session_id), str(request.plan_id)
        with database(write=name == "local") as db:
            row = db.execute("SELECT body FROM plans WHERE sid=? AND id=?", (sid, pid)).fetchone()
            if row is None:
                raise CalendarError("PLAN_NOT_FOUND", "현재 세션에서 저장한 계획을 찾을 수 없습니다.")
            plan = json.loads(row[0])
            event = plan_event(sid, plan)
            if name == "local":
                created = db.execute("SELECT 1 FROM calendar_events WHERE sid=? AND plan_id=?", (sid,pid)).fetchone() is None
                db.execute("""INSERT INTO calendar_events VALUES(?,?,?,?,?) ON CONFLICT(sid,plan_id)
                    DO UPDATE SET start_time=excluded.start_time,end_time=excluded.end_time,body=excluded.body""",
                    (sid, pid, event["start"], event["end"], encode(event)))
        if name == "google":
            created = google_register(sid, plan, event)
        return {"provider": name, "event": event, "created": created}
    return perform(register)


def authorize():
    import argparse
    parser = argparse.ArgumentParser(description="로컬 사용자 Google Calendar OAuth 연결")
    parser.add_argument("--session-id", type=UUID, required=True)
    parser.add_argument("--client-config", type=Path, required=True)
    args = parser.parse_args()
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        parser.exit(1, "가상환경에 google-auth-oauthlib와 tzdata를 설치해 주세요.\n")
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(args.client_config), [CALENDAR_SCOPE],
                                                         autogenerate_code_verifier=True)
        credentials = flow.run_local_server(host="127.0.0.1", port=0, access_type="offline", prompt="consent",
                                            authorization_prompt_message="브라우저에서 Google Calendar 연결을 승인해 주세요.")
        if not credentials.refresh_token:
            parser.exit(1, "갱신 권한을 받지 못했습니다. Google 계정 연결을 다시 확인해 주세요.\n")
        save_token(token_path(args.session_id), json.loads(credentials.to_json()))
    except Exception:
        parser.exit(1, "OAuth 연결에 실패했습니다. 데스크톱 클라이언트 파일과 동의 화면을 확인해 주세요.\n")
    print("Google 캘린더 연결 정보를 저장했습니다.")


if __name__ == "__main__":
    authorize()
