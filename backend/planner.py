"""Plan read-only tasks, binding fixed arguments and allowed alternatives."""
from pydantic import BaseModel
from . import tools


class Task(BaseModel):
    tool: str
    arguments: dict
    fixed: list[str]
    alternatives: list[str]


def bind_task(name, args, conditions):
    alternatives = []
    if name == "search_places" and args.get("category") == "FD6" and not conditions.get("restaurant_query"):
        alternatives = [q for q in ("식당", "음식점") if q != args["query"]]
    return Task(tool=name, arguments=args, alternatives=alternatives,
                fixed=[key for key in args if key != "query" or not alternatives])


def plan(s):
    steps = [
        {"tool":"find_kbo_games","from":"확정 날짜 범위·구단·홈/원정 조건"},
        {"tool":"estimate_drive","from":"경기 ID·확인된 구장 좌표·출발 시각"},
        {"tool":"get_stadium_forecast","from":"경기 구장 ID·경기 시작 시각"},
    ]
    if s.get("knowledge"):
        steps = [{"tool":"search_kbo_knowledge","from":"사용자 질문과 2회차 문서 색인"}]
    elif s.get("schedule_only"):
        steps = steps[:1]
    elif ((not s.get("origin") and s["conditions"]["origin"] not in tools.ORIGINS)
          or (s["conditions"]["meal"] != "none" and s.get("direct_candidate") != s["cursor"])):
        steps.insert(1, {"tool":"search_places","from":"출발지 검색어 또는 후보 구장의 주변 식당"})
    if not s.get("knowledge") and not s.get("schedule_only") and s["conditions"].get("check_calendar"):
        steps.insert(-1, {"tool":"list_calendar_events","from":"세션·확정 출발 시각·경기 시작 시각"})
    s["emit"]({"kind":"decision","stage":"plan","reason":"요청 처리에 필요한 작업 목록 구성","output":steps})
    return {"steps":steps}


