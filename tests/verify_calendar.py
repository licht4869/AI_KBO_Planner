"""Offline verification of the calendar REST routes and Google request contract."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import calendar_tools as calendar
from backend.calendar_api import router
from backend.store import database, initialize

START = "2026-11-21T16:00:00+09:00"
END = "2026-11-21T20:00:00+09:00"


def verify(tmp):
    sid, other, pid = [str(uuid4()) for _ in range(3)]
    path = Path(tmp)
    app = FastAPI()
    app.include_router(router)
    initialize()
    calendar.initialize_calendar()
    plan = dict(id=pid, game="LG @ 한화", stadium="대전 한화생명 볼파크", start=START, end=END)
    with database(write=True) as db:
        db.execute("INSERT INTO plans VALUES(?,?,?,?)", (pid, sid, str(uuid4()), json.dumps(plan)))
    client = TestClient(app)
    payload = {"session_id": sid, "plan_id": pid, "confirmed": True}
    query = {"session_id": sid, "start": START, "end": END}

    def register(**changes):
        return client.post("/api/calendar/events", json={**payload, **changes}).json()

    def listing(**changes):
        return client.get("/api/calendar/events", params={**query, **changes}).json()

    assert listing()["data"]["events"] == []
    assert register(confirmed=False)["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert client.post("/api/calendar/events", json={**payload, "confirmed": "yes"}).status_code == 422
    assert register(session_id=other)["error"]["code"] == "PLAN_NOT_FOUND"
    assert register(plan_id=str(uuid4()))["error"]["code"] == "PLAN_NOT_FOUND"
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(lambda _: register()["data"], range(3)))
    assert sum(r["created"] for r in responses) == 1
    assert len({r["event"]["id"] for r in responses}) == 1
    assert len(listing()["data"]["events"]) == 1
    assert listing(session_id=other)["data"]["events"] == []
    assert listing(start=END, end="2026-11-21T22:00:00+09:00")["data"]["events"] == []
    assert listing(start="2026-11-21T10:00:00+09:00", end=START)["data"]["events"] == []
    assert listing(start=END, end=START)["error"]["code"] == "INVALID_INPUT"
    new_end = "2026-11-21T19:30:00+09:00"
    plan["end"] = new_end
    with database(write=True) as db:
        db.execute("UPDATE plans SET body=? WHERE id=?", (json.dumps(plan), pid))
    assert listing()["data"]["events"][0]["end"] == END
    renewed = register()["data"]
    assert not renewed["created"] and renewed["event"]["end"] == new_end

    calls = []
    stored = {}
    def transport(method, url, **opts):
        assert url.startswith("https://www.googleapis.com/calendar/v3/calendars/primary/events")
        assert opts["headers"]["Authorization"] == "Bearer contract-test"
        calls.append(method)
        if method == "POST":
            if stored:
                return httpx.Response(409)
            stored.update(opts["json"], etag='"1"')
            return httpx.Response(200, json=stored)
        if method == "PATCH":
            assert opts["headers"]["If-Match"] == '"1"'
            stored.update(opts["json"])
            return httpx.Response(200, json=stored)
        if url.endswith("/" + stored["id"]):
            return httpx.Response(200, json=stored)
        if not opts["params"].get("pageToken"):
            return httpx.Response(200, json={"timeZone":"Asia/Seoul", "nextPageToken":"p2", "items":[
                {"id":"allday","summary":"종일 일정","start":{"date":"2026-11-21"},"end":{"date":"2026-11-22"}},
                {"id":"transparent","transparency":"transparent"}, {"id":"cancel","status":"cancelled"}]})
        return httpx.Response(200, json={"items":[stored]})

    test_token = path / "oauth.json"
    with patch.dict(os.environ, CALENDAR_PROVIDER="google", GOOGLE_CALENDAR_SESSION_ID=sid,
                    GOOGLE_CALENDAR_ACCESS_TOKEN="contract-test", GOOGLE_CALENDAR_ID="primary"), \
         patch.object(calendar, "token_path", return_value=test_token), \
         patch.object(httpx, "request", side_effect=transport):
        assert listing(session_id=other)["error"]["code"] == "CALENDAR_NOT_CONNECTED"
        assert register(confirmed=False)["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert not calls
        assert register()["data"]["created"] and not register()["data"]["created"]
        assert calls == ["POST", "POST", "GET"]
        assert stored["id"] == renewed["event"]["id"]
        stored.update(summary="수정 전 제목")
        assert not register()["data"]["created"] and calls[-1] == "PATCH"
        records = listing()["data"]["events"]
        assert [r["id"] for r in records] == ["allday", stored["id"]]
        assert records[1]["plan_id"] == pid and records[0]["end"].startswith("2026-11-22T00:00:")
        stored["extendedProperties"]["private"]["kboOwner"] = "unrelated"
        assert register()["error"]["code"] == "CALENDAR_CONFLICT" and calls[-1] == "GET"
        assert [r["plan_id"] for r in listing()["data"]["events"]] == [None, None]
        calendar.save_token(test_token, {"expiry": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "token":"expired", "refresh_token":"mock-refresh", "client_id":"mock-id", "client_secret":"mock-secret"})
        with patch.object(httpx, "post", return_value=httpx.Response(200, json={"access_token":"new", "expires_in":3600})) as refresh:
            assert calendar.google_token(sid) == "new" and calendar.google_token(sid) == "new"
            assert refresh.call_count == 1
        with patch.object(httpx, "request", return_value=httpx.Response(429)):
            assert listing()["error"]["code"] == "RATE_LIMITED"
        with patch.object(httpx, "request", side_effect=httpx.ReadTimeout("test")):
            assert listing()["error"]["code"] == "TIMEOUT"
    client.close()
    print("PASS · local consent, session ownership, idempotency, concurrent writes, adjacency, explicit update")
    print("PASS · Google mocked registration, duplicate, ETag, ownership, pagination, all-day, refresh, quota and timeout")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch.dict(os.environ, PLANNER_DB=str(Path(tmp)/"calendar.sqlite3"), CALENDAR_PROVIDER="local"):
        verify(tmp)
