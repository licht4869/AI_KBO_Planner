"""Stateful KBO trip planning. All timestamps used in decisions are KST."""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from .planner import plan, bind_task
from . import supervision, tools, worker


KST = timezone(timedelta(hours=9))
DEMO_DATE = date(2026, 11, 19)
TEAMS = ["한화", "삼성", "롯데", "두산", "키움", "NC", "LG", "KIA", "KT", "SSG"]
CLOCK = r"(오전\s*|오후\s*)?(\d{1,2})\s*(?:시\s*(?:(\d{1,2})\s*분|반)?|:(\d{2}))"
FIELDS = {
    "team", "home", "date_from", "date_to", "origin", "departure", "margin",
    "meal", "meal_minutes", "buffer_minutes", "departures", "place_id",
    "check_calendar", "restaurant_id", "forecast", "restaurant_query",
}


def clock_value(match):
    period, hour, minute, colon_minute = match.groups()
    hour = int(hour)
    if period:
        if not 1 <= hour <= 12:
            raise ValueError("오전·오후 시각은 1~12시로 입력해 주세요.")
        hour = hour % 12 + (12 if period.strip() == "오후" else 0)
    return datetime(2000, 1, 1, hour, int(minute or colon_minute or (30 if "반" in match[0] else 0))).strftime("%H:%M")


def extract_dates(message, today):
    message = re.sub(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", r"\1-\2-\3", message)
    pattern = r"(?<!\d)(?:(\d{4})[-./](\d{1,2})[-./](\d{1,2})|(\d{1,2})월\s*(\d{1,2})일|(\d{1,2})일(?:까지|사이|동안|(?=\s|$)))"
    dates = []
    for match in re.finditer(pattern, message):
        year, month, day, ko_month, ko_day, bare_day = match.groups()
        dates.append(date(int(year or (dates[-1].year if dates else today.year)), int(month or ko_month or (dates[-1].month if dates else today.month)), int(day or ko_day or bare_day)))
    if not dates:
        for token, offset in (("모레", 2), ("내일", 1), ("오늘", 0)):
            if token in message:
                dates.append(today + timedelta(days=offset))
        if "주말" in message:
            monday = today - timedelta(days=today.weekday())
            saturday = monday + timedelta(days=5 + (7 if "다음" in message else 0))
            if saturday + timedelta(days=1) < today:
                saturday += timedelta(days=7)
            dates.extend([max(today, saturday), saturday + timedelta(days=1)])
        for weekday in re.findall("([월화수목금토일])요일", message):
            index = "월화수목금토일".index(weekday)
            anchor = (today - timedelta(days=today.weekday()) + timedelta(days=7)) if "다음 주" in message or "다음주" in message else today
            dates.append(anchor + timedelta(days=(index - anchor.weekday()) % 7))
    if not dates and re.search(r"아무\s*날|날짜\s*(?:상관\s*없|무관)|앞으로\s*(?:7일|일주일)", message):
        dates = [today, today + timedelta(days=6)]
    return {"date_from": dates[0].isoformat(), "date_to": dates[-1].isoformat()} if dates else {}


def parse_changes(message, previous, today):
    changes = extract_dates(message, today)
    for team in TEAMS:
        if team in message.upper():
            changes["team"] = team
            break
    if "홈" in message:
        changes["home"] = True
    elif "원정" in message:
        changes["home"] = False
    for name in tools.ORIGINS:
        if name in message:
            changes["origin"] = name
            break
    origin = re.search(r"([가-힣a-zA-Z0-9·.\-]+(?:역|터미널|시청|공항|정류장|학교|아파트|동|마을|구청|센터|집))\s*에서", message)
    if origin:
        changes["origin"] = origin[1]
    elif "에서" in message and "origin" not in changes:
        origin = re.search(r"([가-힣A-Za-z0-9]+)에서", message)
        if origin and origin[1] not in ("계획", "일정", "상황"):
            changes["origin"] = origin[1]
    coords = re.search(r"(-?\d{2,3}\.\d+)\s*,\s*(-?\d{1,2}\.\d+)", message)
    if coords:
        changes["origin"] = ",".join(coords.groups())
    clocks = list(re.finditer(CLOCK, message))
    if clocks:
        changes["departure"] = clock_value(clocks[0])
        changes["departures"] = [clock_value(m) for m in clocks[1:]] if re.search(r"또는|혹은|아니면", message) else []
    shift = re.search(r"(\d+)\s*(분|시간)\s*(늦|뒤로|미뤄|앞당|일찍|당겨)", message)
    if shift and previous.get("departure"):
        minutes = int(shift[1]) * (60 if shift[2] == "시간" else 1)
        minutes *= -1 if shift[3] in ("앞당", "일찍", "당겨") else 1
        original = datetime.strptime(previous["departure"], "%H:%M")
        value = original + timedelta(minutes=minutes)
        if original.date() != value.date():
            raise ValueError("출발 시각 변경으로 날짜가 바뀝니다.")
        changes.update(departure=value.strftime("%H:%M"), departures=[])
    margin = re.search(r"(\d+)\s*(분|시간)\s*(?:전|여유)", message)
    if margin:
        changes["margin"] = int(margin[1]) * (60 if margin[2] == "시간" else 1)
    if re.search("식사|식당|밥|직행", message):
        if re.search(r"직행|식사\s*없이|식당\s*없이|식사\s*안", message):
            changes["meal"] = "none"
        else:
            changes["meal"] = "optional" if re.search("가능하면|가능하다면|되면|선호", message) else "required"
    stay = re.search(r"(?:식사|체류)(?:\s*시간)?\s*(?:은|는|을|를)?\s*(\d+)\s*분", message)
    if stay:
        changes["meal_minutes"] = int(stay[1])
    restaurant = re.search(r"([가-힣A-Za-z0-9]+)에서\s*(?:식사|밥)",message)
    if restaurant and restaurant[1] not in ("식당","음식점","구장","경기장"):
        changes["restaurant_query"] = restaurant[1]
        if changes.get("origin") == restaurant[1]:
            changes.pop("origin")
    bare_minutes = re.fullmatch(r"\s*(\d+)\s*분[.!\s]*",message)
    if bare_minutes:
        field = "meal_minutes" if previous.get("meal") == "required" and previous.get("margin") is not None else "margin"
        changes[field] = int(bare_minutes[1])
    if "날씨" in message or "예보" in message:
        changes["forecast"] = True
    return changes


class State(TypedDict, total=False):
    message: str
    context: dict
    mode: str
    supplied: dict
    emit: Callable
    conditions: dict
    session_id: str
    evidence: Callable
    audit: dict
    reviewed_sequence: int
    repair_stage: str
    knowledge: bool
    documents: list
    model_planned: bool
    cache: dict
    rate_limits: dict
    today: str
    status: str
    answer: str
    steps: list
    origin: list
    schedule_only: bool
    coverage_notice: str | None
    games: list
    candidates: list
    cursor: int
    variant: int
    more_variants: bool
    direct_candidate: int
    direct_reason: str
    replan_count: int
    evaluation: list
    preview: dict | None
    choices: list
    stop_reason: str
    missing_fields: list
    confirmed_stadiums: dict
    pending_venue_game: str


def event(state, kind, stage, **values):
    state["emit"]({"kind": kind, "stage": stage, **values})


def invoke(state, name, args):
    if state.get("model_planned") and name == "find_kbo_games":
        event(state,"llm_call","planner",tool=name,reason="모델이 해석한 요청의 첫 작업을 스키마와 대조")
        selection = tools.gms_decide(state["message"], {"expected_tool":name,"tool_args":args})
        calls = (selection.get("data") or {}).get("tool_calls", [])
        selected = next((c for c in calls if c["name"] == name and c["args"] == args),None)
        event(state,"decision","planner",tool=name,success=bool(selected),
              reason="모델이 선택한 입력 확인" if selected else "검증된 작업 입력 적용")
        if selected:
            args = selected["args"]
    task = bind_task(name, args, state["conditions"])
    return worker.execute(state, task)


def error_text(result):
    error = result.get("error", {})
    return f"{error.get('message', '조회 실패')} ({error.get('code', 'UPSTREAM_ERROR')})"


def validate_conditions(c):
    for field in ("origin","team","restaurant_query","place_id","restaurant_id","date_from","date_to"):
        if c.get(field) is not None and (not isinstance(c[field],str) or len(c[field])>200):
            raise ValueError("조건 형식 오류")
    if c.get("home") is not None and not isinstance(c["home"], bool):
        raise ValueError("홈·원정 조건 형식 오류")
    if not isinstance(c.get("departures",[]),list) or len(c.get("departures",[]))>24:
        raise ValueError("대체 출발 시각 형식 오류")
    if c.get("departure"):
        c["departure"] = datetime.strptime(str(c["departure"]), "%H:%M").strftime("%H:%M")
    c["departures"] = [datetime.strptime(t, "%H:%M").strftime("%H:%M") for t in c.get("departures", [])]
    for field in ("margin", "buffer_minutes", "meal_minutes"):
        if c.get(field) is not None:
            c[field] = int(c[field])
            if not 0 <= c[field] <= 1440:
                raise ValueError("시간 여유와 체류 시간은 0~1440분으로 지정해 주세요.")
    if c.get("meal") not in ("none", "required", "optional"):
        raise ValueError("식사 여부를 다시 선택해 주세요.")
    if c.get("date_from") and c.get("date_to"):
        days = (date.fromisoformat(c["date_to"]) - date.fromisoformat(c["date_from"])).days
        if days < 0 or days > 30:
            raise ValueError("날짜 범위를 시작일부터 31일 이내로 지정해 주세요.")


def analyse(s):
    msg = s["message"].strip()
    c = {"meal": "none", "buffer_minutes": 0, **s["context"].get("conditions", {})}
    if re.fullmatch(r"(?:안녕(?:하세요)?|반가워요?|고마워요?|감사합니다)[!.~\s]*", msg) or re.search(r"사용법|어떻게\s*사용|뭘\s*할|도움말", msg):
        event(s, "decision", "analyse", reason="사용법 안내 · 외부 조회 불필요")
        return {"status":"info", "conditions":c, "answer":"응원 구단, 관람 날짜, 출발지와 시각, 경기 시작 몇 분 전에 도착할지 알려주세요. 예를 들어 ‘토요일 한화 홈경기, 대전역에서 16시 출발, 경기 30분 전 도착’이라고 입력하세요."}
    if re.search(r"규칙|규정|룰북|판정|보크|인필드.?플라이|지명타자|프로필|선수.{0,10}(기록|경력|포지션)|콜드게임|승률|타율|평균자책점|도루|병살|FA 자격|ABS|스트라이크.?존|체크.?스윙|피치.?클록", msg, re.I) and not re.search("출발|도착", msg):
        event(s, "decision", "analyse", reason="2회차 지식 문서 검색")
        return {"knowledge":True, "conditions":c}
    schedule_only = bool(re.search(r"경기.*(?:일정|정보|시간|시각|검색|조회|알려|언제)", msg)) and not re.search(r"출발|도착|직관|계획|동선|경유", msg)
    model_planned = False
    try:
        updates = {}
        parsed = parse_changes(msg, c, date.fromisoformat(s["today"]))
        explicit = {**c, **parsed, **s["supplied"]}
        complete = all(explicit.get(k) is not None for k in ("team","origin","date_from","departure","margin"))
        known_plan = bool(parsed) and bool(re.search("홈경기|직관|출발|도착|식사|계획", msg))
        if s["mode"] == "live" and os.getenv("GMS_KEY") and not (schedule_only or complete or known_plan):
            event(s, "llm_call", "planner", reason="규칙만으로 분류되지 않은 요청 해석")
            model = tools.gms_decide(msg, {"conditions": c, "today": s["today"], "condition_fields":sorted(FIELDS), "task":"현재 발화에서 명시한 변경 필드만 추출. 날짜 YYYY-MM-DD, departure HH:MM, meal none/required/optional, margin/meal_minutes/buffer_minutes 분 단위, home 불리언."})
            extracted = (model.get("data") or {}).get("conditions") or {}
            model_planned = model["ok"]
            if model["ok"]:
                decision = model["data"]
                event(s, "decision", "analyse", success=True, output={"intent": decision["intent"]},
                      reason=decision["reason"])
            else:
                event(s, "decision", "analyse", reason=error_text(model), success=False)
            if model["ok"] and model["data"].get("intent") == "knowledge":
                return {"knowledge":True,"conditions":c}
            schedule_only = schedule_only or (model["ok"] and model["data"].get("intent") == "schedule")
            if isinstance(extracted,dict):
                updates.update({k:v for k,v in extracted.items() if k in FIELDS and v is not None})
            if model["ok"] and model["data"].get("intent") == "help":
                return {"conditions":c, "status":"info", "answer":"구단, 관람 날짜, 출발지와 출발 시각, 경기 시작 전 도착 여유 시간을 입력하세요. 완료된 계획은 종료 시각을 확인한 후 저장할 수 있습니다."}
        elif s["mode"] == "live" and not os.getenv("GMS_KEY"):
            event(s,"decision","analyse",reason="GMS_KEY 미설정 · 입력 규칙으로 조건 분석")
        updates.update(parsed)
        if not updates and s["context"].get("missing_fields")==["origin"] and len(msg) < 100:
            updates["origin"] = msg
        choices = s["context"].get("choices", [])
        for i, place in enumerate(choices, 1):
            if place["name"] == msg or place["id"] == msg or re.fullmatch(fr"{i}\s*번?", msg):
                updates[s["context"].get("choice_field","place_id")] = place["id"]
        updates.update({k:v for k,v in s["supplied"].items() if k in FIELDS and v not in (None, "")})
        for source, selected in (("origin", "place_id"), ("restaurant_query", "restaurant_id")):
            if source in updates and c.get(source) != updates[source]:
                c.pop(selected, None)
        c.update(updates)
        if c.get("date_from") and not c.get("date_to"):
            c["date_to"] = c["date_from"]
        validate_conditions(c)
    except (ValueError, TypeError, OverflowError):
        return {"conditions":s["context"].get("conditions", {}), "status":"clarify","answer":"날짜와 시각을 확인해 주세요. 날짜 범위는 최대 31일, 시각은 00:00~23:59이며 여유 시간은 0~1440분입니다."}
    labels = {"team":"응원 구단", "date_from":"관람 날짜 또는 날짜 범위", "origin":"출발지",
              "departure":"출발 가능 시각", "margin":"경기 시작 전 도착 여유 시간(분)"}
    if schedule_only:
        labels = {"team": "조회할 구단"}
        if not c.get("date_from"):
            c.update(date_from=s["today"], date_to=str(date.fromisoformat(s["today"]) + timedelta(days=6)))
    missing = [key for key in labels if c.get(key) in (None,"")]
    if not schedule_only and c.get("meal") == "required" and not c.get("meal_minutes"):
        labels["meal_minutes"] = "식사에 사용할 시간(분)"
        missing.append("meal_minutes")
    if missing:
        return {"conditions":c,"status":"clarify","missing_fields":missing,
                "answer":", ".join(labels[k] for k in missing)+"을(를) 알려주세요."}
    event(s,"decision","analyse", reason="관람 조건과 선호 확인 · 일정 조회", input=c)
    confirmed_stadiums = dict(s["context"].get("confirmed_stadiums",{}))
    pending_game = s["context"].get("pending_venue_game")
    if pending_game:
        for sid,venue in tools.STADIUMS.items():
            if msg in (sid,venue["name"]):
                confirmed_stadiums[pending_game] = sid
    return {"conditions":c, "confirmed_stadiums":confirmed_stadiums, "schedule_only":schedule_only,
            "model_planned":model_planned}


def select_place(s, result, field, label):
    if not result["ok"]:
        return None, {"status":"unavailable", "answer":label+" 조회 · "+error_text(result)}
    places = result["data"]["places"]
    chosen = next((p for p in places if p["id"] == s["conditions"].get(field)), None)
    if not places:
        return None, {"status":"clarify","answer":label+" 검색 결과가 없습니다. 다른 이름을 입력해 주세요."}
    if not chosen and len(places) > 1:
        return None, {"status":"clarify","choices":places,"stop_reason":field,"answer":label+"를 선택해 주세요. "+" / ".join(f"{i}번 {p['name']} ({p.get('address','')})" for i,p in enumerate(places,1))}
    return chosen or places[0], None


def discover(s):
    if s.get("knowledge"):
        result = invoke(s, "search_kbo_knowledge", {"query":s["message"]})
        if not result["ok"]:
            return {"status":"unavailable", "answer":error_text(result)}
        docs = result["data"]["matches"]
        best = docs[0]
        excerpt = best["text"] if len(best["text"]) <= 400 else best["text"][:400] + "…"
        return {"status":"info", "answer":f"{best['title']} · {best['source']}\n{excerpt}",
                "documents":docs}
    c = s["conditions"]
    args = {"start_date":c["date_from"],"end_date":c["date_to"],"team":c["team"],"home_only":c.get("home") is True}
    result = invoke(s, "find_kbo_games", args)
    if not result["ok"]:
        event(s,"decision","planner",reason="후보 조회 실패로 다음 도구의 입력을 확보할 수 없습니다.",
              input=result["worker"])
        return {"status":"unavailable","answer":error_text(result)}
    data = result["data"]
    return {**select_games(s, data["games"]), "coverage_notice": data.get("coverage_notice")}


def select_games(s, games):
    c = s["conditions"]
    if c.get("home") is False:
        games = [g for g in games if c["team"].upper() in str(g["away"]).upper()]
    if not games:
        return {"status":"unavailable","answer":"조회한 경기 중 홈·원정 조건에 일치하는 일정이 없습니다."}
    if s.get("schedule_only"):
        statuses = {"scheduled":"예정","closed":"종료","cancelled":"취소","postponed":"연기","unknown":"상태 미확인"}
        lines = [f"{kst(g['start']):%Y-%m-%d %H:%M} · {g['away']} @ {g['home']} · {g['venue_name']} · "
                 f"{statuses.get(g['status'], g['status'])}" for g in games]
        return {"status":"info","games":games,"answer":"한국시간 경기 일정\n" + "\n".join(lines)}
    origin = tools.ORIGINS.get(c["origin"])
    if not origin:
        if re.fullmatch(r"-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?",c["origin"]):
            origin = list(map(float,c["origin"].split(",")))
            if not (-180 <= origin[0] <= 180 and -90 <= origin[1] <= 90):
                return {"status":"clarify","answer":"출발지의 경도, 위도를 확인해 주세요."}
        else:
            place, fail = select_place(s, invoke(s,"search_places",{"query":c["origin"]}), "place_id","출발지")
            if fail:
                return fail
            origin = place["coords"]
    candidates = [(g, t) for g in sorted(games, key=lambda g:g.get("start") or "9999") for t in dict.fromkeys([c["departure"], *c.get("departures",[])])]
    return {"origin":origin,"candidates":candidates}


def kst(value):
    return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(KST)


def evaluate(s):
    c = s["conditions"]
    game, departure_clock = s["candidates"][s["cursor"]]
    stadium_id = game.get("stadium_id") or s.get("confirmed_stadiums",{}).get(game["id"])
    stadium = tools.STADIUMS.get(stadium_id)
    item = {"game_id":game["id"],"game":f"{game['away']} @ {game['home']}","departure":departure_clock,"result":"판단 보류"}
    evaluations = [*s["evaluation"], item]
    def deferred(reason):
        item["reason"] = reason
        return {"evaluation":evaluations}
    if game.get("status") not in ("scheduled","not_started"):
        return deferred(f"경기 상태 확인 필요 ({game.get('status')})")
    if not game.get("confirmed") or not game.get("start"):
        return deferred("경기 시작 시각 미확정")
    if not stadium or not stadium.get("coords"):
        item["venue_name"] = game.get("venue_name") or "미확인"
        return deferred("구장 좌표 미확인 · 경기 구장 확인 필요")
    start = kst(game["start"])
    depart = datetime.combine(start.date(),datetime.strptime(departure_clock,"%H:%M").time(),tzinfo=KST)
    deadline = start - timedelta(minutes=c["margin"])
    forecast_args = {"stadium_id":stadium_id,"at":start.isoformat()}
    notes = []
    variants = []
    if s.get("direct_candidate") == s["cursor"]:
        notes.append(s["direct_reason"])
    elif c["meal"] != "none":
        if c.get("meal_minutes"):
            result = invoke(s,"search_places",{"query":c.get("restaurant_query") or "음식점","near":stadium["coords"],"category":"FD6"})
            if result["ok"] and not c.get("restaurant_query"):
                places = result["data"]["places"]
                variants.extend(places[:3])
                if not places:
                    notes.append("구장 주변 식당 검색 결과 없음")
            else:
                place, fail = select_place(s,result,"restaurant_id","식당")
                if fail and fail.get("choices"):
                    return fail
                if place:
                    variants.append(place)
                elif fail:
                    notes.append(fail["answer"])
                    event(s,"decision","planner",reason="식당 조회 실패 · 허용된 직행 또는 다른 경기 후보 평가",
                          input=result["worker"])
                    if c["meal"] == "optional" and result["worker"]["action"] == "replan":
                        reason = fail["answer"] + " · 선택한 식사 선호에 따라 직행을 확인합니다."
                        return {**deferred(reason),"direct_candidate":s["cursor"],
                                "direct_reason":reason,"more_variants":True}
        else:
            notes.append("식사 체류 시간이 지정되지 않아 직행으로 계산했습니다.")
    if c["meal"] != "required":
        variants.append(None)
    if not variants:
        return deferred(" · ".join(notes) or "경유할 식당 없음")
    # Venue and restaurant lookups can change after their cache entry expires.
    if s["variant"] >= len(variants):
        return deferred("선택한 경유지 후보를 더 이상 확인할 수 없습니다.")
    restaurant = variants[s["variant"]]
    locations = [(stadium["name"], stadium["coords"])]
    stay_minutes = 0
    if restaurant:
        locations.insert(0, (restaurant["name"], restaurant["coords"]))
        stay_minutes = c["meal_minutes"]

    travel_budget = int((deadline - depart).total_seconds()) - 60 * (c["buffer_minutes"] + stay_minutes)
    item.update(allowed_seconds=travel_budget, deadline=deadline.isoformat(),
                via=restaurant["name"] if restaurant else None)
    legs = []
    now, point = depart, s["origin"]
    for index, (label, destination) in enumerate(locations):
        args = {"game_id": game["id"], "origin": point, "destination": destination, "departure": now.isoformat()}
        route = invoke(s, "estimate_drive", args)
        detail = route.get("data") or {}
        if not route["ok"] or detail.get("seconds") is None or detail.get("meters") is None:
            item["reason"] = error_text(route) if not route["ok"] else "이동 시간 또는 거리 누락"
            break
        arrival = now + timedelta(seconds=detail["seconds"])
        legs.append({
            "to": label, "departure": now.isoformat(), "arrival": arrival.isoformat(),
            "seconds": detail["seconds"], "meters": detail["meters"], "source": route.get("source"),
            "url": detail.get("url"),
        })
        now, point = arrival, destination
        if index == 0:
            now += timedelta(minutes=stay_minutes)
    else:
        arrival = now + timedelta(minutes=c["buffer_minutes"])
        difference = int((deadline - arrival).total_seconds())
        item.update(result="충족" if difference >= 0 else "미충족",
                    slack_seconds=difference, arrival=arrival.isoformat())

    calendar = None
    if item["result"] == "충족" and c.get("check_calendar"):
        # Calendar intervals exclude their end. The first pitch itself is a required instant.
        busy = invoke(s, "list_calendar_events", {"start":depart.isoformat(),
                                                   "end":(start + timedelta(seconds=1)).isoformat()})
        if not busy["ok"]:
            item.update(result="판단 보류", reason="캘린더 확인 실패 · "+error_text(busy))
        elif busy["data"]["events"]:
            item.update(result="미충족", reason="출발부터 경기 시작까지 기존 일정과 겹칩니다.",
                        calendar_conflicts=len(busy["data"]["events"]))
        else:
            calendar = {"checked_until":start.isoformat(),"events":[],"provider":busy["data"]["provider"]}
            notes.append("출발부터 경기 시작까지 캘린더 충돌이 없습니다. 관람 종료 시각은 저장할 때 확인하세요.")
    forecast = invoke(s, "get_stadium_forecast", forecast_args)
    if item["result"] != "충족":
        item["forecast"] = forecast
        return {"evaluation": evaluations, "more_variants": s["variant"] + 1 < len(variants)}
    if not forecast["ok"]:
        notes.append("예보 · " + error_text(forecast))
    game_source = "테스트 데이터" if s["mode"] == "demo" else tools.GAME_PROVIDER
    sources = [game_source, *(leg["source"] for leg in legs), forecast.get("source")]
    if s["mode"] == "live":
        sources.extend([game.get("source_url"), tools.ROUTE_URL, stadium.get("url")])
        if restaurant:
            sources.append(restaurant.get("url"))
    preview = {
        "game_id": game["id"], "game": item["game"], "stadium": stadium["name"],
        "game_start": start.isoformat(), "date": start.date().isoformat(), "origin": c["origin"],
        "start": depart.isoformat(), "arrival": item["arrival"], "deadline": item["deadline"],
        "route": legs, "forecast": forecast, "sources": list(dict.fromkeys(filter(None, sources))),
        "notes": notes, "result": item["result"], "slack_seconds": item["slack_seconds"],
        "allowed_seconds": travel_budget,
    }
    if calendar:
        preview["calendar"] = calendar
    if restaurant:
        preview.update(restaurant=restaurant["name"], restaurant_address=restaurant.get("address"),
                       restaurant_url=restaurant.get("url"), meal_minutes=stay_minutes)
    answer = (f"{start:%m월 %d일} {item['game']} · {c['origin']}에서 {depart:%H:%M} 출발하면 "
              f"{stadium['name']}에 {arrival:%H:%M:%S} 도착 예정입니다. 도착 마감은 "
              f"{deadline:%H:%M}이고 경기는 {start:%H:%M}에 시작합니다.")
    return {"status": "ready", "answer": " ".join([answer, *notes]), "preview": preview, "evaluation": evaluations}


def after_evaluate(s):
    if s.get("status"):
        return "respond"
    more = s["more_variants"] or s["cursor"] + 1 < len(s["candidates"])
    return "replan" if more and s["replan_count"] < 3 else "finish"


def replan(s):
    cursor = s["cursor"] if s["more_variants"] else s["cursor"] + 1
    variant = s["variant"] + 1 if s["more_variants"] else 0
    if s.get("direct_candidate") == cursor:
        variant = 0
    game, departure = s["candidates"][cursor]
    event(s,"replan","replan",reason="이전 후보로 조건을 충족하지 못해 허용 범위 내 다음 후보 평가",input={"game_id":game["id"],"departure":departure},output={"attempt":s["replan_count"]+1})
    next_plan = plan({**s, "cursor":cursor})
    return {**next_plan, "cursor":cursor,"variant":variant,"more_variants":False,"replan_count":s["replan_count"]+1}


def finish(s):
    more = s["more_variants"] or s["cursor"]+1 < len(s["candidates"])
    reason = "재계획 상한 3회에 도달했습니다." if more else "허용된 후보를 모두 확인했습니다."
    pending = next((row for row in s["evaluation"] if "venue_name" in row),None)
    if pending:
        names = ", ".join(venue["name"] for venue in tools.STADIUMS.values())
        return {"status":"clarify","pending_venue_game":pending["game_id"],"answer":f"{reason} {pending['game']}의 구장 표기는 ‘{pending['venue_name']}’입니다. 구장을 확인한 후 등록된 구장명({names})을 입력해 주세요."}
    last = s["evaluation"][-1]
    detail = last.get("reason") or f"마감보다 {abs(last.get('slack_seconds',0))}초 늦게 도착합니다."
    return {"status":"unavailable","answer":f"{reason} 마지막 후보는 {last['result']}입니다. {detail} 날짜 범위, 출발 시각 또는 도착 여유 시간을 조정해 주세요.", "stop_reason":reason}


def review(s, stage):
    audit = supervision.assess(s["evidence"]())
    fresh = [w for w in audit["warnings"] if w["sequence"] > s.get("reviewed_sequence",0)]
    if not fresh:
        return {"audit":audit,"repair_stage":""}
    event(s, "audit_feedback", "logger", output=fresh)
    return {"audit":audit,"repair_stage":stage,"reviewed_sequence":fresh[-1]["sequence"]}


def repair(s):
    if s["replan_count"] >= 3:
        event(s,"decision","planner",reason="검증 경고와 재계획 상한으로 남은 작업 종료",output=[])
        return {"steps":[], "repair_stage":"", "preview":None,"status":"unavailable",
                "answer":"재계획 상한 3회에 도달했습니다. 실행 로그의 평가와 후보별 사유를 확인해 주세요."}
    event(s,"replan","planner",reason="로깅 Agent 경고에 따라 작업 목록 재구성",output=s["audit"]["warnings"])
    return {**plan(s), "status":"", "preview":None, "replan_count":s["replan_count"]+1}


def respond(state):
    answer = state["answer"]
    if state.get("coverage_notice"):
        answer += "\n" + state["coverage_notice"]
    return {"answer": answer}


def build_graph():
    graph = StateGraph(State)
    def wrap(name, fn):
        def run(state):
            event(state,"stage_enter",name)
            result = fn(state)
            event(state,"stage_exit",name)
            return result
        return run
    for name,fn in (("analyse",analyse),("plan",plan),("discover",discover),("evaluate",evaluate),("replan",replan),("finish",finish),("respond",respond)):
        graph.add_node(name,wrap(name,fn))
    graph.add_edge(START,"analyse")
    graph.add_conditional_edges("analyse",lambda s:"respond" if s.get("status") else "plan")
    graph.add_edge("plan","discover")
    graph.add_node("review_discovery", lambda s: review(s, "discover"))
    graph.add_node("review_candidate", lambda s: review(s, "evaluate"))
    graph.add_edge("discover","review_discovery")
    graph.add_edge("evaluate","review_candidate")
    graph.add_conditional_edges("review_discovery",lambda s: "repair" if s.get("repair_stage") else
                                "respond" if s.get("status") else "evaluate")
    graph.add_conditional_edges("review_candidate",lambda s: "repair" if s.get("repair_stage") else after_evaluate(s))
    graph.add_node("repair", repair)
    graph.add_conditional_edges("repair", lambda s:s["repair_stage"] if s["repair_stage"] else "respond")
    graph.add_edge("replan","evaluate")
    graph.add_edge("finish","respond")
    graph.add_edge("respond",END)
    return graph.compile()


GRAPH = build_graph()


def run_chat(message: str, context: dict, emit: Callable[[dict],None], mode="demo", conditions: dict | None=None, session_id="", evidence=lambda: []):
    if context.get("mode",mode) != mode:
        context = {}
    s = GRAPH.invoke({"session_id":session_id,"evidence":evidence,"message":message,"context":context,"mode":mode,"supplied":conditions or {},"emit":emit,"cache":dict(context.get("cache", {})),"rate_limits":{},"today":str(DEMO_DATE if mode=="demo" else datetime.now(KST).date()),"cursor":0,"variant":0,"more_variants":False,"replan_count":0,"evaluation":[],"steps":[]})
    audit = supervision.diagnose(supervision.assess(evidence()), mode, emit)
    emit({"kind":"audit","stage":"logger","output":audit})
    next_context = {
        "mode": mode, "conditions": s["conditions"], "cache": s["cache"], "last_request": message,
        "last_response": s["answer"], "preview": s.get("preview"), "choices": s.get("choices",[]),
        "choice_field": s.get("stop_reason","place_id"), "pending_venue_game": s.get("pending_venue_game"),
        "confirmed_stadiums": s.get("confirmed_stadiums",{}), "missing_fields": s.get("missing_fields",[]),
    }
    if s["status"] == "info":
        next_context = {**context,"cache":s["cache"],"last_request":message,"last_response":s["answer"]}
    return {**{k:s.get(k) for k in ("status","answer","preview","conditions","evaluation","replan_count","steps")},"audit":audit,"documents":s.get("documents",[]),"games":s.get("games",[]),"choices":s.get("choices",[]),"context":next_context}
