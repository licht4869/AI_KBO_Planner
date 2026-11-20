"""Exercise role boundaries and calendar constraints without paid or personal accounts."""
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend import supervision, tools, worker
from backend.main import app
from .verify import NORMAL


def post(client, message, sid=None, **kwargs):
    body = {"session_id":sid or str(uuid4()),"message":message,**kwargs}
    response = client.post("/api/chat",json=body)
    response.raise_for_status()
    return response.json()


def audit_checks():
    empty = supervision.assess([])
    assert empty["status"] == "insufficient"
    plan = {"sequence":1,"kind":"decision","stage":"plan","output":[{"tool":"search_places"}]}
    call = {"sequence":2,"kind":"tool_request","stage":"worker","tool":"search_places","input":{"query":"대전역"}}
    events = [plan,call,dict(call,sequence=3),dict(call,sequence=4,tool="estimate_drive")]
    events.extend({"sequence":5+i,"kind":"replan","stage":"planner"} for i in range(4))
    assert supervision.assess([call])["status"] == "insufficient"
    audit = supervision.assess(events)
    assert [w["code"] for w in audit["warnings"]] == ["DUPLICATE_CALL","UNPLANNED_TOOL","REPLAN_LIMIT"]
    with patch.object(supervision,"ask_role",return_value=supervision.Diagnosis(diagnosis="재계획 입력을 확인하세요.")) as llm:
        assert supervision.diagnose(supervision.assess([plan,call]),"live",lambda e:None)["status"]=="normal"
        llm.assert_not_called()
        assert supervision.diagnose(audit,"live",lambda e:None)["diagnosis"]
        llm.assert_called_once()
    with patch.object(supervision,"ask_role",side_effect=RuntimeError):
        failed = supervision.diagnose(audit,"live",lambda e:None)
        assert failed["diagnosis_status"]=="unavailable" and failed["warnings"]==audit["warnings"]


def verify_roles(client):
    original = tools.call_tool
    rows = []
    prompt = "토요일 한화 홈경기 대전역에서 15시 30분 출발, 식사 30분, 경기 시작 30분 전 도착"

    def fixture(name, args, mode):
        if name=="search_places" and args["query"]=="음식점":
            return tools.ToolError("NO_RESULT","테스트 검색어에 결과가 없습니다.").response
        return original(name,args,"demo")

    for enabled in ("0","1"):
        with (patch.dict(os.environ,{"WORKER_LLM":enabled,"GMS_KEY":"fixture-only"}),
              patch.object(tools,"call_tool",side_effect=fixture),
              patch.object(supervision,"ask_role",return_value=supervision.Recovery(action="retry",query="식당"))):
            start=perf_counter()
            result=post(client,prompt,mode="live",conditions={"date_from":"2026-11-21","date_to":"2026-11-21"})
            elapsed=round((perf_counter()-start)*1000,1)
            events=result["events"]
            requests=[e["input"] for e in events if e["kind"]=="tool_request" and e["tool"]=="search_places"]
            count=sum(e["kind"]=="llm_call" for e in events)
            assert len(requests)==1+int(enabled) and count==int(enabled)
            if enabled=="1":
                assert requests[0]["near"]==requests[1]["near"] and requests[0]["category"]==requests[1]["category"]
                assert result["status"]=="ready" and result["audit"]["status"]=="normal"
            else:
                assert result["status"]=="unavailable"
            rows.append({"worker_llm":enabled=="1","llm_calls":count,"replans":result["replan_count"],
                         "elapsed_ms":elapsed,"status":result["status"]})
    with (patch.dict(os.environ,{"GMS_KEY":"fixture-only"}), patch.object(tools,"call_tool",
          return_value=tools.ToolError("MISSING_API_KEY","테스트 설정 누락").response),
          patch.object(supervision,"ask_role") as llm):
        assert post(client,NORMAL,mode="live")["status"]=="unavailable"
        llm.assert_not_called()
    for action, replans in (("skip",0),("replan",1)):
        with (patch.dict(os.environ,{"WORKER_LLM":"1","GMS_KEY":"fixture-only"}),
              patch.object(tools,"call_tool",side_effect=fixture),
              patch.object(supervision,"ask_role",return_value=supervision.Recovery(action=action))):
            fallback = post(client,prompt+" 식사는 가능하면",mode="live",
                            conditions={"meal":"optional","date_from":"2026-11-21","date_to":"2026-11-21"})
            assert fallback["status"]=="ready" and fallback["replan_count"]==replans
            if action=="replan":
                assert "search_places" not in [step["tool"] for step in fallback["steps"]]
    return rows


def verify_feedback(client):
    execute = worker.execute
    injected = False

    def duplicate(state, task):
        nonlocal injected
        result=execute(state,task)
        if not injected and task.tool=="find_kbo_games":
            injected=True
            state["cache"].clear()  # simulate an actual duplicate call
            execute(state,task)
        return result

    with patch.object(worker,"execute",side_effect=duplicate):
        result=post(client,NORMAL)
    assert result["status"]=="ready" and result["replan_count"]==1
    assert result["audit"]["warnings"][0]["code"]=="DUPLICATE_CALL"
    assert any(e["kind"]=="replan" and e["stage"]=="planner" for e in result["events"])
    persisted=client.get("/api/logs/"+result["session_id"]).json()
    assert any(e["kind"]=="audit" and e["output"]==result["audit"] for e in persisted)


def verify_busy(client):
    sid=str(uuid4())
    result=post(client,NORMAL,sid)
    plan=client.post("/api/plans",json={"session_id":sid,"request_id":result["request_id"],
                                        "end":"2026-11-21T22:00:00+09:00"}).json()
    body={"session_id":sid,"plan_id":plan["id"],"confirmed":True}
    assert client.post("/api/calendar/events",json=body).json()["ok"]
    next_plan=post(client,"11월 21일부터 22일까지 한화 홈경기 대전역에서 16시 출발 경기 30분 전 도착",
                   sid,conditions={"check_calendar":True})
    assert next_plan["status"]=="ready" and next_plan["preview"]["date"]=="2026-11-22"
    assert next_plan["evaluation"][0]["calendar_conflicts"]==1
    assert next_plan["audit"]["status"]=="normal"


if __name__=="__main__":
    audit_checks()
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"PLANNER_DB":str(Path(tmp)/"test.db"),
                                                                     "CALENDAR_PROVIDER":"local"}), TestClient(app) as client:
        comparison=verify_roles(client)
        verify_feedback(client)
        verify_busy(client)
        assert post(client,NORMAL)["audit"]["status"]=="normal"
        with patch.dict(os.environ,{"KBO_RAG_INDEX":str(Path(tmp)/"absent")}):
            missing = post(client,"인필드 플라이 규칙 알려줘")
            assert missing["status"]=="unavailable" and "NO_INDEX" in missing["answer"]
        result = post(client,"인필드 플라이 규칙 알려줘")
        assert result["documents"] and all(doc["source_url"] for doc in result["documents"])
    print(json.dumps(comparison,indent=2))
    print("Role, diagnosis, planner feedback and calendar constraint checks passed.")
