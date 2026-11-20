"""Execute planner-bound tasks. Only an inferred restaurant keyword is revisable."""
import json
import os
import time
from typing import Literal
from pydantic import BaseModel

from . import supervision, tools


class Outcome(BaseModel):
    tool: str
    action: Literal["completed","skip","replan"]
    attempts: int
    error_code: str | None = None


def execute(state, task):
    emit = state["emit"]
    name, args = task.tool, task.arguments.copy()
    emit({"kind":"planner_task","stage":"planner","tool":name,"output":task.model_dump()})
    attempts, action = 0, "completed"
    while True:
        key = json.dumps([tools.GAME_PROVIDER,name,args], sort_keys=True, ensure_ascii=False)
        entry = state["cache"].get(key) if name != "list_calendar_events" else None
        if entry and name == "find_kbo_games" and "queried_start_date" not in entry["result"]["data"]:
            entry = None  # Older session caches predate coverage reporting.
        if entry and (state["mode"] == "demo" or time.time()-entry["time"] < 300):
            result = entry["result"]
            emit({"kind":"tool_cache","stage":"worker","tool":name,"input":args,"output":result,"success":True,"duration_ms":0})
            break
        if name in state["rate_limits"]:
            result = state["rate_limits"][name]
            action = "skip"
            emit({"kind":"tool_cache","stage":"worker","tool":name,"input":args,"output":result,"success":False,"duration_ms":0})
            break
        emit({"kind":"tool_request","stage":"worker","tool":name,"input":args})
        before = time.perf_counter()
        if name == "list_calendar_events":
            from .calendar_tools import list_calendar_events
            result = list_calendar_events(state["session_id"], **args)
            if result["ok"]:
                data = result["data"]
                result = {**result,"data":{**data,"events":[{"start":e["start"],"end":e["end"]}
                                                            for e in data["events"]]}}
        else:
            result = tools.call_tool(name, args, mode=state["mode"])
        attempts += 1
        emit({"kind":"tool_result","stage":"worker","tool":name,"output":result,
              "success":result["ok"],"duration_ms":round((time.perf_counter()-before)*1000)})
        if result["ok"]:
            if name != "list_calendar_events":
                state["cache"][key] = {"time":time.time(), "result":result}
                while len(state["cache"]) > 80:
                    del state["cache"][next(iter(state["cache"]))]
            break
        code = result["error"]["code"]
        if code == "RATE_LIMITED":
            state["rate_limits"][name] = result
        action = "replan"
        if (not task.alternatives or code not in {"INVALID_INPUT","NO_RESULT","NOT_FOUND"} or attempts >= 2
                or state["mode"] != "live" or os.getenv("WORKER_LLM","1") == "0" or not os.getenv("GMS_KEY")):
            break
        emit({"kind":"llm_call","stage":"worker","tool":name,"reason":"변경 가능한 검색어의 실패 처리"})
        try:
            decision = supervision.ask_role(
                '허용된 대체 검색어로 재시도하거나 건너뛰거나 재계획을 요청하세요. '
                'JSON {"action":"retry|skip|replan","query":"허용 검색어"}로 답하세요.',
                {"error":code,"alternatives":task.alternatives}, supervision.Recovery)
        except Exception:
            emit({"kind":"worker_decision","stage":"worker","tool":name,"reason":"모델 응답 확인 실패 · Planner에 전달"})
            break
        if decision.action == "retry" and decision.query in task.alternatives:
            args["query"] = decision.query
            emit({"kind":"worker_decision","stage":"worker","tool":name,"reason":"허용 검색어로 1회 재시도","input":args})
            action = "completed"
            continue
        action = "skip" if decision.action == "skip" else "replan"
        emit({"kind":"worker_decision","stage":"worker","tool":name,"output":{"action":action},
              "reason":"재시도 없이 Planner에 수행 결과 전달"})
        break
    outcome = Outcome(tool=name, action=action, attempts=attempts, error_code=result.get("error",{}).get("code"))
    emit({"kind":"worker_result","stage":"worker","tool":name,"output":outcome.model_dump()})
    return {**result, "worker":outcome.model_dump()}
