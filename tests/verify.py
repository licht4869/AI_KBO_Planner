"""Run submission scenarios against FastAPI and an isolated temporary SQLite DB."""
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.main import app, bus
from backend.tools import TOOLS, ToolError, call_tool
from backend.events import sanitize
from backend.store import ROOT

FIRST = "11월 21일부터 22일까지 한화 홈경기, 대전역에서 16시 이후에 차로 출발해서 시작 30분 전까지 도착하게 짜줘."
NORMAL = "토요일 한화 홈경기, 대전역에서 16시 이후에 차로 출발해서 시작 30분 전까지 도착하게 짜줘."
FOLLOW = "기존 계획에서 출발을 30분 늦춰줘. 식사는 경기 전에 가능하면 하고 싶어."


def uid():
    return str(uuid4())


def ok(response):
    response.raise_for_status()
    return response.json()


def verify(output):
    scenarios = []
    def scenario(client, sid, message, expected, replans, expectation, mode="demo"):
        rid = uid()
        before = perf_counter()
        data = ok(client.post("/api/chat",json=dict(session_id=sid,request_id=rid,message=message,mode=mode)))
        elapsed = round((perf_counter()-before)*1000,1)
        assert data["status"] == expected, data
        assert data["replan_count"] == replans, data
        events = data["events"]
        assert [e["sequence"] for e in events] == list(range(1,len(events)+1))
        assert all(e["session_id"] == sid and e["request_id"] == rid for e in events)
        calls = [e["tool"] for e in events if e["kind"]=="tool_request"]
        scenarios.append(dict(input=message, expected=expectation, actual=data["answer"], mode=mode,
            status=expected, tool_order=calls, replans=replans, elapsed_ms=elapsed, difference="기대와 일치"))
        return data

    with TestClient(app) as client:
        a,b = uid(),uid()
        direct = scenario(client,a,NORMAL,"ready",0,"토요일 직행 충족")
        assert direct["preview"]["result"] == "충족"
        (output/"normal-log.json").write_text(json.dumps(direct,ensure_ascii=False,indent=2),encoding="utf-8")
        def save(data):
            end = datetime.fromisoformat(data["preview"]["game_start"])+timedelta(hours=3)
            return ok(client.post("/api/plans",json=dict(session_id=a,request_id=data["request_id"],end=end.isoformat())))
        with ThreadPoolExecutor(max_workers=2) as pool:
            pair=list(pool.map(save,[direct,direct]))
        assert pair[0]["id"]==pair[1]["id"]
        one=pair[0]
        base=scenario(client,a,FIRST,"ready",0,"사용자가 허용한 이틀 중 첫 경기 충족")
        two=save(base)
        assert one["id"] in two["conflicts"]
        again=scenario(client,a,FOLLOW,"ready",1,"30분 늦춘 출발 시각으로 재조회 후 일요일 경기 선택")
        assert again["preview"]["date"]=="2026-11-22"
        assert any(e["kind"]=="tool_cache" for e in again["events"])
        (output/"replan-log.json").write_text(json.dumps(again,ensure_ascii=False,indent=2),encoding="utf-8")
        scenario(client,b,"11월 21일부터 26일까지 한화 홈경기 대전역에서 23시 출발, 경기 시작 30분 전 도착","unavailable",3,"미충족 후보 네 건 평가 후 중단")
        partial=scenario(client,b,"11월 23일 한화 홈경기 대전역에서 14시 출발 경기 시작 30분 전 도착","ready",0,"구장 예보 실패와 이동 계획을 함께 표시")
        assert not partial["preview"]["forecast"]["ok"]
        # Even an unexpected adapter exception must leave a usable driving plan.
        def broken_forecast(*args):
            raise RuntimeError("provider-internal-diagnostic")
        spec = TOOLS["get_stadium_forecast"]
        with patch.dict(TOOLS, {"get_stadium_forecast": (*spec[:3], broken_forecast, spec[4])}):
            failed = ok(client.post("/api/chat", json={"message":NORMAL}))
            assert failed["status"] == "ready" and not failed["preview"]["forecast"]["ok"]
            assert "provider-internal-diagnostic" not in str(failed)
        attempts = []
        def exhausted(*args):
            attempts.append(1)
            raise ToolError("RATE_LIMITED", "한도 도달", True)
        with patch.dict(TOOLS, {"get_stadium_forecast": (*spec[:3], exhausted, spec[4])}):
            limited = ok(client.post("/api/chat",json={"message":"11월 21일부터 26일까지 한화 홈경기 대전역에서 23시 출발, 경기 시작 30분 전 도착"}))
            assert limited["replan_count"] == 3 and len(attempts) == 1
        schedule_query = {"session_id":uid(),"message":"11월 21일 한화 홈경기 일정 알려줘"}
        for expected_kind in ("tool_request", "tool_cache"):
            repeat = ok(client.post("/api/chat",json=schedule_query))
            assert repeat["games"] and any(e["kind"] == expected_kind for e in repeat["events"])
            if expected_kind == "tool_cache":
                assert not any(e["kind"] == "tool_request" for e in repeat["events"])
        meal=scenario(client,uid(),"토요일 한화 홈경기 대전역에서 15시 30분 출발, 식사 30분, 경기 시작 30분 전 도착",
                      "ready",0,"식당 체류 후 두 번째 구간을 조회하고 마감과 같은 시각에 도착")
        route=meal["preview"]["route"]
        assert meal["preview"]["slack_seconds"]==0 and len(route)==2
        assert datetime.fromisoformat(route[1]["departure"])-datetime.fromisoformat(route[0]["arrival"])==timedelta(minutes=30)
        info=scenario(client,uid(),"이 서비스는 어떻게 사용해?","info",0,"Tool 호출 없이 사용법 안내")
        assert not any(e["kind"]=="tool_request" for e in info["events"])
        scenario(client,uid(),"한화 홈경기에 가고 싶어","clarify",0,"새 세션은 날짜·출발지를 다시 질문")
        with patch.dict(os.environ,{k:"" for k in ("GMS_KEY","KMA_SERVICE_KEY","KAKAO_REST_API_KEY")}):
            missing=scenario(client,uid(),NORMAL,"unavailable",0,"설정 누락을 실제 API 모드에서 안내","live")
            assert "GMS_KEY" in str(missing)
        path="/api/plans/"+two["id"]
        with patch.dict(os.environ,{"KMA_SERVICE_KEY":"test/+secret"}):
            masked=ok(client.patch(path,params={"session_id":a},json={"stadium":"test/+secret"}))
            assert masked["stadium"]=="[가림]"
            assert sanitize({"test/+secret":["test%2F%2Bsecret"], "GMS_KEY":"sensitive"})=={"[가림]":["[가림]"]}
        assert client.get(path,params={"session_id":b}).status_code==404
        changed=ok(client.patch(path,params={"session_id":a},json={
            "start":one["end"],"game_start":"2026-11-22T19:00:00+09:00","end":"2026-11-22T22:00:00+09:00",
            "stadium":"수정한 구장"}))
        assert changed["edited"] and not changed["conflicts"] and "arrival" not in changed
        assert len(ok(client.get("/api/plans",params={"session_id":a})))==2
        assert client.delete(path,params={"session_id":a}).status_code==204
        assert ok(client.get("/api/logs",params={"session_id":a}))[0]["event_count"]>0
        assert all(e["session_id"]==a for e in ok(client.get("/api/logs/"+a)))
        assert client.delete("/api/logs/"+a).status_code==204
        assert not ok(client.get("/api/logs/"+a))
        with patch.object(bus,"subscribers",[]):
            sid=uid()
            scenario(client,sid,NORMAL,"ready",0,"로거를 분리해도 정상 완주")
            assert not ok(client.get("/api/logs/"+sid))
        assert ok(client.get("/openapi.json"))["paths"]["/api/chat"]["post"]
        assert len(ok(client.get("/api/tools")))>=4
        for name in ("estimate_drive","search_places","get_stadium_forecast"):
            assert call_tool(name,{},mode="demo")["error"]["code"]=="INVALID_INPUT"
        assert not call_tool("find_kbo_games",{"start_date":"bad"},mode="demo")["ok"]
        default=call_tool("find_kbo_games",{"team":"한화"},mode="demo")["data"]
        assert (default["start_date"], default["end_date"])==("2026-11-19","2026-11-25")
    subprocess.run([sys.executable, "-c",
        "import sys; from fastapi.testclient import TestClient; from backend.main import app; "
        "c=TestClient(app); p=c.get('/api/plans/'+sys.argv[1],params={'session_id':sys.argv[2]}); "
        "assert p.status_code==200 and p.json()['id']==sys.argv[1]",
        one["id"],a],cwd=Path(os.environ["PLANNER_DB"]).parent,
        env={**os.environ,"PYTHONPATH":str(ROOT)},check=True)
    (output/"scenarios.json").write_text(json.dumps(scenarios,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(scenarios)} scenarios passed, including API, event, session and SQLite checks.")


if __name__=="__main__":
    destination=ROOT/"docs"/"evidence"
    destination.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{"PLANNER_DB":str(Path(temp)/"test.db")}):
        verify(destination)
