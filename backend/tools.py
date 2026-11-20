"""Read-only planning tools. Credentials never enter the tool contract."""
from __future__ import annotations

import json
import logging
import os
from hashlib import sha256
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema

# HTTPX logs complete URLs at INFO. KMA requires its key in the query string.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

KST = timezone(timedelta(hours=9))
KMA_URL = "https://www.data.go.kr/data/15084084/openapi.do"
ROUTE_URL = "https://developers.kakaomobility.com/guide/navi-api/future"
SPORT_URL = "https://www.koreabaseball.com/Schedule/Schedule.aspx"
GAME_PROVIDER = "SSAFY GMS 웹 검색"
STADIUMS = {
    "daejeon": {"name": "대전 한화생명 볼파크", "address": "대전광역시 중구 대종로 373",
                "coords": [127.43127, 36.31618], "grid": [68, 100],
                "aliases": ["daejeon hanwha life ballpark", "hanwha life ballpark", "대전 한화생명 볼파크", "대전 한화생명볼파크", "한화생명볼파크", "한화생명 볼파크"],
                "url": "https://www.openstreetmap.org/way/1467519889"}
}
ORIGINS = {"대전역": [127.4327435, 36.3314374]}
TEAMS = {"한화": "Hanwha Eagles", "LG": "LG Twins", "두산": "Doosan Bears", "KIA": "Kia Tigers",
         "KT": "KT Wiz", "삼성": "Samsung Lions", "롯데": "Lotte Giants", "키움": "Kiwoom Heroes",
         "NC": "NC Dinos", "SSG": "SSG Landers"}
Coords = Annotated[
    tuple[Annotated[float, Field(ge=-180, le=180)], Annotated[float, Field(ge=-90, le=90)]],
    WithJsonSchema({"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
                    "description": "WGS84 [경도(-180~180), 위도(-90~90)]"}),
]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GamesQuery(Inputs):
    team: str = Field(min_length=1, max_length=64)
    start_date: date | None = None
    end_date: date | None = None
    home_only: bool = True


class PlaceQuery(Inputs):
    query: str = Field(min_length=1, max_length=100)
    near: Coords | None = None
    category: str | None = None
    radius: int = Field(default=1000, ge=1, le=20000)


class DriveQuery(Inputs):
    game_id: str = Field(min_length=1, max_length=100)
    origin: Coords
    destination: Coords
    departure: datetime


class ForecastQuery(Inputs):
    stadium_id: str
    at: datetime


class Game(BaseModel):
    id: str
    home: str
    away: str
    start: datetime
    confirmed: bool
    status: str
    stadium_id: str | None
    venue_name: str = ""
    venue_id: str | None = None
    source_url: str | None = None


class Games(BaseModel):
    games: list[Game]
    start_date: date
    end_date: date
    queried_start_date: date
    queried_end_date: date
    coverage_notice: str | None = None
    url: str


class Place(BaseModel):
    id: str
    name: str
    coords: Coords
    address: str
    url: str


class Places(BaseModel):
    places: list[Place]


class Route(BaseModel):
    game_id: str
    seconds: int | None = Field(ge=0)
    meters: int | None = Field(ge=0)
    departure: datetime
    url: str


class Forecast(BaseModel):
    stadium_id: str
    name: str
    address: str
    base_time: datetime
    at: datetime
    pop: int | None = Field(default=None, ge=0, le=100)
    temperature: float | None = None
    precipitation_type: str | None = None
    url: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool


class Failure(BaseModel):
    ok: Literal[False] = False
    error: ErrorDetail


class ToolError(Exception):
    def __init__(self, code, message, retryable=False):
        self.response = Failure(error=ErrorDetail(code=code, message=message, retryable=retryable)).model_dump()


def success(data, source):
    return {"ok": True, "data": data, "source": source, "fetched_at": datetime.now(KST).isoformat()}


def key(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ToolError("MISSING_API_KEY", f"백엔드 .env에서 {name} 설정 후 서버를 재시작해주세요.")
    return value


def request(method, url, *, timeout=15, **kwargs):
    try:
        response = httpx.request(method, url, timeout=timeout, **kwargs)
    except httpx.TimeoutException:
        raise ToolError("TIMEOUT", "제공자 응답 시간이 초과되었습니다.", True) from None
    except httpx.RequestError:
        raise ToolError("UPSTREAM_ERROR", "제공자 연결을 확인해주세요.", True) from None
    if response.status_code == 429:
        raise ToolError("RATE_LIMITED", "제공자 호출 한도에 도달했습니다.", True)
    if response.status_code in (401, 403):
        raise ToolError("ACCESS_DENIED", "제공자의 키 승인·이용 권한과 할당량을 확인해주세요.")
    if not response.is_success:
        raise ToolError("UPSTREAM_ERROR", f"제공자가 요청을 처리하지 못했습니다 (HTTP {response.status_code}).", response.status_code >= 500)
    try:
        return response.json()
    except ValueError:
        raise ToolError("UPSTREAM_ERROR", "제공자가 JSON 형식의 데이터를 반환하지 않았습니다.") from None


def kst(value):
    return value.astimezone(KST) if value.tzinfo else value.replace(tzinfo=KST)


def days(first, last):
    for i in range((last - first).days + 1):
        yield first + timedelta(days=i)


def team_name(name):
    simple = name.lower().replace(" ", "")
    for short, english in TEAMS.items():
        if simple.startswith(short.lower()) or simple == english.lower().replace(" ", ""):
            return short
    return name


def gms_config():
    token = key("GMS_KEY")
    base = (os.getenv("GMS_BASE_URL") or "https://gms.ssafy.io/gmsapi/api.openai.com/v1").rstrip("/")
    base = base.removesuffix("/chat/completions").removesuffix("/responses")
    if not base.startswith("https://"):
        raise ToolError("INVALID_INPUT", "GMS_BASE_URL에는 HTTPS 주소를 입력해주세요.")
    return base, (os.getenv("KBO_MODEL") or "gpt-6.1-sol").strip(), {"Authorization": "Bearer " + token}


class SearchRow(BaseModel):
    home: str
    away: str
    start: datetime
    venue: str
    status: Literal["scheduled", "closed", "cancelled", "postponed", "unknown"]
    source_url: str


class ScheduleSearch(BaseModel):
    games: list[SearchRow]
    coverage: Literal["found", "no_games", "unverified"]
    source_url: str


def search_schedule(q, start, end):
    base, model, headers = gms_config()
    schema = ScheduleSearch.model_json_schema()
    for obj in [schema, *schema.get("$defs", {}).values()]:
        obj["additionalProperties"] = False
    domains = ("koreabaseball.com", "hanwhaeagles.co.kr", "sports.naver.com")
    payload = {
        "model": model, "store": False,
        "tools": [{"type": "web_search", "filters": {"allowed_domains": list(domains)}}],
        "tool_choice": "required", "include": ["web_search_call.action.sources"],
        "instructions": (
            "Search actual Korean KBO first-team league and postseason schedules. Match the exact year, dates, "
            "team and home_only condition. Include completed or cancelled games with their actual status. "
            "Return only games with a documented start time (ISO 8601 with Korean +09:00 offset). "
            "Use short Korean team names and the actual venue. Use exact retrieved source URLs for each game "
            "and the overall schedule. Use no_games only if a source confirms no matching games; "
            "if evidence is missing, return unverified. Never guess a game, its time, or a URL."
        ),
        "input": json.dumps({"start": str(start), "end": str(end), "timezone": "Asia/Seoul",
                             "team": q.team, "home_only": q.home_only}, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "kbo_schedule", "strict": True, "schema": schema}},
    }
    result = request("POST", base + "/responses", headers=headers, json=payload, timeout=90)
    outputs = result.get("output", [])
    searches = [row for row in outputs if row.get("type") == "web_search_call" and row.get("status") == "completed"]
    parts = [part for row in outputs if row.get("type") == "message" for part in row.get("content", [])
             if part.get("type") == "output_text"]
    evidence = {src.get("url") for row in searches for src in (row.get("action") or {}).get("sources", [])}
    evidence.update(a.get("url") for part in parts for a in part.get("annotations", []) if a.get("type") == "url_citation")
    def supported(url):
        parsed = urlsplit(url)
        return url in evidence and parsed.scheme == "https" and any(
            parsed.hostname == d or (parsed.hostname or "").endswith("." + d) for d in domains)
    if not searches or not parts or result.get("status") != "completed":
        raise ToolError("SEARCH_UNVERIFIED", "경기 일정 웹 검색을 완료하지 못했습니다.", True)
    data = ScheduleSearch.model_validate_json("".join(p["text"] for p in parts))
    games = {}
    for row in data.games:
        home, away = team_name(row.home), team_name(row.away)
        if (not supported(row.source_url) or row.start.tzinfo is None or home not in TEAMS or away not in TEAMS
                or home == away or team_name(q.team) not in ([home] if q.home_only else [home, away])):
            continue
        at = kst(row.start)
        if not start <= at.date() <= end:
            continue
        identity = f"{at.isoformat()}|{home}|{away}"
        gid = "kbo-" + sha256(identity.encode()).hexdigest()[:20]
        stadium = next((k for k, v in STADIUMS.items() if row.venue.strip().lower() in
                        [*v["aliases"], v["name"].lower()]), None)
        games[gid] = Game(id=gid, home=home, away=away, start=at, confirmed=True, status=row.status,
                          stadium_id=stadium, venue_name=row.venue, source_url=row.source_url)
    if data.coverage == "found" and games:
        return Games(games=sorted(games.values(), key=lambda g: g.start), start_date=start, end_date=end,
                     queried_start_date=start, queried_end_date=end,
                     url=next(iter(games.values())).source_url)
    if data.coverage == "no_games" and not data.games and supported(data.source_url):
        raise ToolError("NO_RESULT", f"{start}~{end} KST에 일치하는 경기 일정이 없습니다. {data.source_url}")
    raise ToolError("SEARCH_UNVERIFIED", "검색 출처에서 날짜·홈/원정·시작 시각을 확인하지 못했습니다.")


def find_games(q, demo):
    today = date(2026, 11, 19) if demo else datetime.now(KST).date()
    start = q.start_date or today
    end = q.end_date or start + timedelta(days=6)
    if not 0 <= (end-start).days <= 30:
        raise ToolError("INVALID_INPUT", "경기 조회 범위는 시작일을 포함해 1~31일입니다. 날짜 범위를 지정해주세요.")
    if not demo:
        return search_schedule(q, start, end)
    last_demo_day = date(2026, 11, 30)
    first, last = max(start, today), min(end, last_demo_day)
    if first > last:
        raise ToolError("NO_RESULT", f"요청 기간 {start}~{end}은 데모 제공 기간 {today}~{last_demo_day} 밖이라 조회할 수 없습니다.")
    notice = None
    if (first, last) != (start, end):
        notice = f"요청 기간은 {start}~{end}이며, 데모 데이터로 조회한 기간은 {first}~{last}입니다."
    games = {}
    for day in days(first, last):
        away = ["LG", "두산", "KIA"][day.day % 3]
        if team_name(q.team) not in (["한화"] if q.home_only else ["한화", away]):
            continue
        at = datetime.combine(day, datetime.min.time(), KST).replace(hour=17 if day.weekday()==5 else 18)
        game = Game(id=f"demo-{day}", home="한화", away=away, start=at, confirmed=True,
                    status="scheduled", stadium_id="daejeon", venue_name=STADIUMS["daejeon"]["name"])
        games[game.id] = game
    if not games:
        raise ToolError("NO_RESULT", f"{first}~{last} KST에 일치하는 경기 일정이 없습니다." + (f" {notice}" if notice else ""))
    return Games(games=sorted(games.values(), key=lambda g:g.start), start_date=start, end_date=end,
                 queried_start_date=first, queried_end_date=last, coverage_notice=notice, url=SPORT_URL)


def search(q, demo):
    if demo:
        if q.category == "FD6" or q.query in ("식당", "음식점"):
            rows = [Place(id="demo-dining", name="구장 앞 국수집 (테스트)", coords=(127.4305,36.3180),
                          address="대전 중구 · 테스트 장소", url="")]
        else:
            rows = [Place(id="demo-station", name=name, coords=xy, address="대전역 1번 출구", url="")
                    for name,xy in ORIGINS.items() if q.query in name]
    else:
        params = {"query": q.query, "size": 5}
        if q.category:
            params["category_group_code"] = q.category
        if q.near:
            params.update(x=q.near[0], y=q.near[1], radius=q.radius, sort="distance")
        data = request("GET","https://dapi.kakao.com/v2/local/search/keyword.json",params=params,
                       headers={"Authorization": "KakaoAK " + key("KAKAO_REST_API_KEY")})
        rows = [Place(id=r["id"], name=r["place_name"], coords=(float(r["x"]),float(r["y"])),
                      address=r.get("road_address_name") or r["address_name"], url=r["place_url"]) for r in data["documents"]]
    if not rows:
        raise ToolError("NO_RESULT","조건에 맞는 장소를 찾지 못했습니다.")
    return Places(places=rows)


def drive(q, demo):
    at = kst(q.departure)
    if demo:
        food = (127.4305,36.3180)
        seconds, meters = (900, 1800) if food in (q.origin,q.destination) else (1500, 3200)
    else:
        token = key("KAKAO_REST_API_KEY")
        if at.replace(second=0,microsecond=0) <= datetime.now(KST):
            raise ToolError("INVALID_INPUT","미래 운행 정보는 현재 이후의 출발 분만 조회할 수 있습니다.")
        data = request("GET","https://apis-navi.kakaomobility.com/v1/future/directions",
                       params={"origin": ",".join(map(str,q.origin)), "destination": ",".join(map(str,q.destination)),
                               "departure_time": at.strftime("%Y%m%d%H%M")}, headers={"Authorization":"KakaoAK " + token})
        routes = data["routes"]
        if not routes or routes[0].get("result_code") != 0:
            raise ToolError("NO_RESULT","해당 출발 시각과 좌표의 자동차 경로가 제공되지 않았습니다.")
        summary = routes[0].get("summary") or {}
        seconds, meters = summary.get("duration"), summary.get("distance")
    return Route(game_id=q.game_id, seconds=seconds, meters=meters, departure=at, url=ROUTE_URL)


def forecast(q, demo):
    s = STADIUMS.get(q.stadium_id)
    if not s:
        raise ToolError("INVALID_INPUT","확인된 구장과 격자가 필요합니다.")
    at = kst(q.at).replace(minute=0,second=0,microsecond=0)
    now = datetime(2026,11,19,12,tzinfo=KST) if demo else datetime.now(KST)
    available = now - timedelta(minutes=10)
    base = available.replace(minute=0,second=0,microsecond=0) - timedelta(hours=(available.hour-2)%3)
    if demo:
        if at.date() == date(2026,11,23):
            raise ToolError("NO_RESULT","테스트 데이터에서 해당 시각의 예보가 누락되었습니다.")
        fields = {"pop":20, "temperature":17.0}
    else:
        token = key("KMA_SERVICE_KEY")
        last = base.replace(hour=0) + timedelta(days=5 if base.hour>=17 else 4)
        if at <= base or at > last:
            raise ToolError("FORECAST_UNAVAILABLE","요청한 시각은 현재 발표된 단기예보 범위 밖입니다.")
        data = request("GET","https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst",
                       params={"serviceKey":token,"dataType":"JSON","numOfRows":2000,"pageNo":1,
                               "base_date":base.strftime("%Y%m%d"),"base_time":base.strftime("%H%M"),
                               "nx":s["grid"][0],"ny":s["grid"][1]})["response"]
        code = str(data["header"]["resultCode"])
        if code in ("03","3"):
            raise ToolError("NO_RESULT","기상청에서 해당 격자 예보를 제공하지 않았습니다.")
        if code == "22":
            raise ToolError("RATE_LIMITED","기상청 조회 한도를 확인해주세요.",True)
        if code in ("20","30","31","32"):
            raise ToolError("ACCESS_DENIED","기상청 서비스키와 활용 승인 상태를 확인해주세요.")
        if code not in ("00","0"):
            raise ToolError("UPSTREAM_ERROR","기상청 인증 또는 자료 제공 상태를 확인해주세요.")
        items = (data.get("body",{}).get("items") or {}).get("item",[])
        values = {item["category"]: item["fcstValue"] for item in items
                  if item["fcstDate"]+item["fcstTime"] == at.strftime("%Y%m%d%H%M")}
        if "TMP" not in values and "PTY" not in values:
            raise ToolError("NO_RESULT","발표 범위 내에 요청한 시각의 기온·강수형태 자료가 없습니다.")
        fields = {"temperature": values.get("TMP"), "precipitation_type": values.get("PTY")}
    return Forecast(stadium_id=q.stadium_id,name=s["name"],address=s["address"],base_time=base,at=at,url=KMA_URL,**fields)


TOOLS = {
    "find_kbo_games": ("KBO 날짜·구단별 경기 후보 조회",GamesQuery,Games,find_games,GAME_PROVIDER),
    "search_places": ("키워드 또는 구장 주변 음식점 검색",PlaceQuery,Places,search,"카카오 로컬"),
    "estimate_drive": ("경기 후보의 출발 시각별 자동차 이동 시간·거리 조회",DriveQuery,Route,drive,"카카오모빌리티"),
    "get_stadium_forecast": ("구장 격자의 경기 시간대 단기예보 조회",ForecastQuery,Forecast,forecast,"기상청 단기예보"),
}


def registry():
    from .calendar_tools import calendar_registry
    from .rag import RagQuery, RagResult
    external = [{"type":"external_api", "name":name, "description":desc,
             "input":inp.model_json_schema(), "output":out.model_json_schema(),
             "failure":Failure.model_json_schema(), "provider":provider}
            for name,(desc,inp,out,_,provider) in TOOLS.items()]
    return external + calendar_registry() + [
                       {"type":"local_api","name":"search_kbo_knowledge","description":"2회차 KBO 문서 색인에서 규정·선수 자료 검색",
                        "input":RagQuery.model_json_schema(), "output":RagResult.model_json_schema(),
                        "failure":Failure.model_json_schema()},
                       {"type":"local_api", "name":"list_saved_plans", "description":"현재 세션의 저장 계획 조회",
                        "endpoint":"GET /api/plans", "input":{"type":"object","required":["session_id"],
                        "properties":{"session_id":{"type":"string","format":"uuid"}}},
                        "output":{"type":"array","items":{"$ref":"/openapi.json#/components/schemas/Plan"}}}]


def call_tool(name, args, mode="live"):
    if name == "search_kbo_knowledge" and mode in ("demo","live"):
        from .rag import RagQuery, search_kbo_knowledge
        try:
            return search_kbo_knowledge(**RagQuery.model_validate(args).model_dump(), mode=mode)
        except ValidationError:
            return ToolError("INVALID_INPUT","검색어와 결과 개수를 확인해 주세요.").response
        except Exception:
            return ToolError("UPSTREAM_ERROR","지식 색인을 조회하지 못했습니다.").response
    if name not in TOOLS or mode not in ("demo","live"):
        return ToolError("INVALID_INPUT","지원하는 도구와 제공자 모드를 선택해주세요.").response
    _, schema, _, execute, provider = TOOLS[name]
    try:
        inputs = schema.model_validate(args)
    except ValidationError:
        return ToolError("INVALID_INPUT","도구 입력값의 필드와 형식을 확인해주세요.").response
    try:
        result = execute(inputs, mode=="demo")
        return success(result.model_dump(mode="json"), "테스트 데이터 · "+provider if mode=="demo" else provider)
    except ToolError as error:
        return error.response
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return ToolError("UPSTREAM_ERROR","제공자 응답의 필드 또는 형식을 확인할 수 없습니다.").response
    except Exception:
        logging.getLogger(__name__).error("Tool 실행 실패: %s", name)
        return ToolError("UPSTREAM_ERROR","외부 조회를 완료하지 못했습니다.", True).response


class Analysis(BaseModel):
    intent: Literal["plan", "help", "clarify", "schedule", "knowledge"]
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")
    conditions: dict = Field(default_factory=dict)
    answer: str = ""


def gms_decide(message, context):
    """A model may propose read-only tool calls. The graph verifies their inputs."""
    try:
        base, model, headers = gms_config()
        endpoint = base + "/chat/completions"
        expected = context.get("expected_tool")
        instruction = (
            "KBO 일정 플래너입니다. 도구 호출이 필요한 경우 검증된 context.tool_args의 값과 "
            "동일한 인수로 적합한 도구를 선택하세요. 내부 추론과 추정 데이터는 출력하지 마세요."
            if expected else
            "KBO 일정 분석기입니다. JSON 객체 {intent, reason, conditions, answer}를 반환하세요. "
            "reason에는 분류의 근거가 된 요청의 특징을 한국어 한 문장으로 요약하세요. 내부 추론이나 개인정보는 쓰지 마세요. "
            "intent는 plan, help, clarify, schedule, knowledge 중 하나입니다. 선수 자료·규정·용어는 knowledge, 경기 일정은 schedule, 이동 계획은 plan입니다. conditions에는 지금 사용자가 명시적으로 변경한 "
            "필드만 넣습니다. team(구단 약칭), home(홈 true, 원정 false), date_from/date_to(YYYY-MM-DD), "
            "origin(출발지), departure(HH:MM), departures(허용한 대안 시각 목록), margin(경기 전 분), "
            "meal(none/optional/required), meal_minutes, buffer_minutes, forecast(boolean), restaurant_query를 씁니다. "
            "오늘과 기존 조건은 context에 있습니다. 알려주지 않은 날짜나 시간은 만들지 마세요."
        )
        payload = {"model":model,"messages":[{"role":"system","content":instruction},{"role":"user","content":
                   json.dumps({"message":message,"context":context},ensure_ascii=False)}]}
        if expected:
            payload["tools"] = [{"type":"function","function":{"name":n,"description":spec[0],
                                "parameters":spec[1].model_json_schema()}} for n,spec in TOOLS.items()]
            payload["tool_choice"] = "auto"
        else:
            payload["response_format"] = {"type":"json_object"}
        result = request("POST",endpoint,headers=headers,json=payload)
        response = result["choices"][0]["message"]
        calls = []
        for call in response.get("tool_calls") or []:
            function = call["function"]
            if function["name"] in TOOLS:
                args = json.loads(function["arguments"])
                TOOLS[function["name"]][1].model_validate(args)
                calls.append({"name":function["name"],"args":args})
        data = {"tool_calls": calls}
        if not expected:
            data.update(Analysis.model_validate_json(response["content"]).model_dump())
        return success(data, "SSAFY GMS")
    except ToolError as error:
        return error.response
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return ToolError("UPSTREAM_ERROR","GMS 응답을 검증하지 못했습니다. 모델의 도구 호출 지원 여부를 확인해주세요.").response
    except Exception:
        logging.getLogger(__name__).error("GMS 판단 요청 실패")
        return ToolError("UPSTREAM_ERROR","GMS 판단 요청을 완료하지 못했습니다.", True).response
