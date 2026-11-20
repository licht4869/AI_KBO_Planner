"""Rules operate on a single request's ordered, recorded events."""
import json
from typing import Literal

from pydantic import BaseModel

from . import tools


class Recovery(BaseModel):
    action: Literal["retry", "skip", "replan"]
    query: str = ""


class Diagnosis(BaseModel):
    diagnosis: str


def ask_role(instruction, evidence, schema):
    base, model, headers = tools.gms_config()
    response = tools.request("POST", base + "/chat/completions", headers=headers, json={
        "model": model, "response_format": {"type": "json_object"},
        "messages": [{"role":"system", "content":instruction},
                     {"role":"user", "content":json.dumps(evidence, ensure_ascii=False)}]})
    return schema.model_validate_json(response["choices"][0]["message"]["content"])


def assess(events):
    tasks, calls, warnings = None, set(), []
    replans = 0
    observed = False
    incomplete = False
    for e in events:
        kind = e["kind"]
        if kind == "decision" and e["stage"] == "plan":
            tasks = {step["tool"] for step in e["output"]}
        if kind == "decision" and e["stage"] == "analyse":
            observed = True
        codes = []
        if kind == "tool_request":
            observed = True
            if tasks is None:
                incomplete = True
            elif e["tool"] not in tasks:
                codes.append(("UNPLANNED_TOOL", "작업 목록에 없는 도구를 호출했습니다."))
            signature = (e["tool"], json.dumps(e["input"], ensure_ascii=False, sort_keys=True))
            if signature in calls:
                codes.append(("DUPLICATE_CALL", "같은 도구를 같은 인자로 다시 호출했습니다."))
            calls.add(signature)
        if kind == "replan":
            replans += 1
            if replans > 3:
                codes.append(("REPLAN_LIMIT", "한 요청에서 재계획 상한 3회를 초과했습니다."))
        if codes:
            context = {"stage":e["stage"],"tool":e.get("tool"),"planned_tools":sorted(tasks or ()),
                       "input_fields":sorted(e.get("input",{})), "replans":replans}
            warnings.extend({"code":code, "sequence":e["sequence"], "message":message, "evidence":context}
                            for code,message in codes)
    status = "anomaly" if warnings else "normal" if observed and not incomplete else "insufficient"
    return {"status": status, "warnings": warnings, "diagnosis": None}


def diagnose(audit, mode, emit):
    if not audit["warnings"]:
        return audit
    if mode != "live":
        return {**audit, "diagnosis_status":"demo"}
    emit({"kind":"llm_call", "stage":"logger", "reason":"규칙 경고 원인 진단"})
    try:
        result = ask_role("규칙 경고의 원인 후보와 수정할 Agent를 한국어 3문장 이내로 진단하고 "
                          'JSON {"diagnosis":"..."}로 답하세요.', audit["warnings"], Diagnosis)
        return {**audit, "diagnosis":result.diagnosis[:600], "diagnosis_status":"completed"}
    except Exception:
        return {**audit, "diagnosis_status":"unavailable"}
