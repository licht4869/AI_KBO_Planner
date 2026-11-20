"""Reproduce checklist items 2 and 14 using an isolated DB and a GMS HTTP fixture."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import tools
from backend.main import app


def verify(client):
    def schedule(**dates):
        return tools.call_tool("find_kbo_games", {"team": "한화", **dates}, "demo")

    default = schedule()["data"]
    assert [default["queried_start_date"], default["queried_end_date"]] == ["2026-11-19", "2026-11-25"]
    assert default["coverage_notice"] is None
    partial = schedule(start_date="2026-11-29", end_date="2026-12-02")["data"]
    assert partial["end_date"] == "2026-12-02" and partial["queried_end_date"] == "2026-11-30"
    before = schedule(start_date="2026-11-17", end_date="2026-11-21")["data"]
    assert before["queried_start_date"] == "2026-11-19"
    outside = schedule(start_date="2026-12-01")["error"]
    assert outside["code"] == "NO_RESULT" and "2026-11-30" in outside["message"]

    def chat(message, **body):
        response = client.post("/api/chat", json={"message": message, **body})
        response.raise_for_status()
        return response.json()

    period = {"date_from": "2026-11-29", "date_to": "2026-12-02"}
    listing = chat("한화 홈경기 일정 알려줘", conditions=period)
    plan = chat("한화 홈경기 대전역에서 16시 출발 경기 시작 30분 전 도착", conditions=period)
    assert plan["status"] == "ready" and listing["games"]
    for result in (listing, plan):
        assert partial["coverage_notice"] in result["answer"]
    cached = chat("한화 홈경기 일정 알려줘", session_id=listing["session_id"], conditions=period)
    assert partial["coverage_notice"] in cached["answer"]
    assert any(e["kind"] == "tool_cache" for e in cached["events"])

    reason = "사용자가 플래너에서 할 수 있는 일을 물었습니다."
    payload = {"intent": "help", "conditions": {}, "reason": reason}
    upstream = {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    with patch.dict(os.environ, {"GMS_KEY": "fixture"}), patch.object(tools, "request", return_value=upstream):
        help_result = chat("여기서는 무엇이 가능한가요?", mode="live")
    events = client.get("/api/logs/" + help_result["session_id"]).json()
    assert events == help_result["events"] and help_result["status"] == "info"
    assert all(e["session_id"] == help_result["session_id"] for e in events)
    assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
    decision, = [e for e in events if e.get("output") == {"intent": "help"}]
    assert decision["reason"] == reason
    return {
        "partial_demo_coverage": {
            "requested_range": [partial["start_date"], partial["end_date"]],
            "queried_range": [partial["queried_start_date"], partial["queried_end_date"]],
            "coverage_notice": partial["coverage_notice"],
            "schedule_answer": listing["answer"], "plan_answer": plan["answer"],
            "out_of_range": outside,
        },
        "model_decisions": [e for e in events if e["kind"] in ("llm_call", "decision")],
        "model_decision_source": "GMS HTTP 응답 모의 · FastAPI 대화 실행 및 SQLite 로그 상세 재조회",
    }


def run():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PLANNER_DB": str(Path(tmp) / "test.db")}):
        with TestClient(app) as client:
            return verify(client)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
