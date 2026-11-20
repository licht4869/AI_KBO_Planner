import json
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from importlib.resources import files
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from dotenv import load_dotenv

from .events import EventBus, sanitize
from .store import KST, ROOT, database, encode, initialize, now, session_plans, with_conflicts

load_dotenv(ROOT / "backend" / ".env")
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
from .agent import run_chat
from .tools import registry
from .calendar_api import router as calendar_router
from .calendar_tools import initialize_calendar

bus = EventBus()
if os.getenv("PLANNER_LOGGING", "1") == "0":
    bus.subscribers.clear()
session_locks = [Lock() for _ in range(128)]


@asynccontextmanager
async def lifespan(app):
    initialize()
    initialize_calendar()
    yield


app = FastAPI(title="KBO 직관 일정 플래너", version="1.0", lifespan=lifespan, docs_url=None)
app.include_router(calendar_router)
app.mount("/swagger-assets", StaticFiles(directory=str(files("swagger_ui") / "static")), name="swagger-assets")


@app.get("/docs", include_in_schema=False)
def docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title=app.title,
        swagger_js_url="/swagger-assets/swagger-ui-bundle.js",
        swagger_css_url="/swagger-assets/swagger-ui.css",
        swagger_favicon_url="/swagger-assets/favicon-32x32.png")


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc):
    return JSONResponse(status_code=422, content={"detail": "입력 형식과 필수 항목을 확인해 주세요."})


class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check_calendar: bool | None = None
    team: str | None = Field(None, max_length=64)
    home: bool | None = None
    date_from: date | None = None
    date_to: date | None = None
    origin: str | None = Field(None, max_length=100)
    departure: str | None = None
    departures: list[str] | None = Field(None, max_length=24)
    margin: int | None = Field(None, ge=0, le=1440)
    buffer_minutes: int | None = Field(None, ge=0, le=1440)
    meal: Literal["none","optional","required"] | None = None
    meal_minutes: int | None = Field(None, ge=0, le=1440)
    restaurant_query: str | None = Field(None, max_length=100)
    restaurant_id: str | None = None
    place_id: str | None = None
    forecast: bool | None = None


class Chat(BaseModel):
    session_id: UUID = Field(default_factory=uuid4)
    request_id: UUID = Field(default_factory=uuid4)
    message: str = Field(min_length=1, max_length=3000)
    mode: Literal["demo", "live"] = "demo"
    conditions: Conditions = Field(default_factory=Conditions)


class Event(BaseModel):
    model_config = ConfigDict(extra="allow")
    session_id: UUID
    request_id: UUID
    at: datetime
    sequence: int
    kind: str
    stage: str


class ChatResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    session_id: UUID
    request_id: UUID
    answer: str
    status: str
    preview: dict | None
    events: list[Event]


class Save(BaseModel):
    session_id: UUID
    request_id: UUID
    end: AwareDatetime


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stadium: str | None = Field(default=None, min_length=1, max_length=100)
    start: AwareDatetime | None = None
    game_start: AwareDatetime | None = None
    end: AwareDatetime | None = None


class Plan(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: UUID
    game: str
    stadium: str
    start: datetime
    game_start: datetime
    end: datetime
    created_at: datetime
    conflicts: list[UUID]


class LogSummary(BaseModel):
    session_id: UUID
    updated_at: datetime
    event_count: int


@app.get("/api/tools")
def tool_registry():
    return registry()


@app.get("/api/events/{session_id}/{request_id}", response_model=list[Event])
def progress(session_id: UUID, request_id: UUID):
    return bus.read(str(session_id), str(request_id))


@app.post("/api/chat", response_model=ChatResult)
def chat(body: Chat):
    sid, rid = str(body.session_id), str(body.request_id)
    with session_locks[body.session_id.int % len(session_locks)]:
        with database() as db:
            stored = db.execute("SELECT result FROM requests WHERE sid=? AND rid=?", (sid,rid)).fetchone()
            if stored:
                events = bus.read(sid, rid) or [json.loads(record[0]) for record in db.execute(
                    "SELECT body FROM events WHERE sid=? AND rid=? ORDER BY seq", (sid, rid))]
                return {**json.loads(stored[0]), "events": events}
            row = db.execute("SELECT context,rid FROM sessions WHERE sid=? AND mode=?", (sid,body.mode)).fetchone()
        publish = bus.start(sid, rid)
        try:
            result = run_chat(sanitize(body.message), json.loads(row[0]) if row else {},
                              publish, mode=body.mode, conditions=sanitize(body.conditions.model_dump(
                                  exclude_none=True, mode="json")), session_id=sid,
                              evidence=lambda: bus.recorded(sid,rid))
            context = result.pop("context")
            result = sanitize({**result, "session_id": sid, "request_id": rid, "mode": body.mode})
            preview_request = row["rid"] if row and result["status"] == "info" else rid
            with database(write=True) as db:
                db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)",
                           (sid, body.mode, preview_request, encode(sanitize(context))))
                db.execute("INSERT INTO requests VALUES(?,?,?)", (sid, rid, encode(result)))
            return {**result, "events": bus.read(sid,rid)}
        finally:
            bus.finish(sid,rid)


def check_times(plan):
    for key in ("start","game_start","end"):
        plan[key] = datetime.fromisoformat(plan[key]).astimezone(KST).isoformat()
    if not plan["start"] <= plan["game_start"] < plan["end"]:
        raise HTTPException(422, "출발·경기 시작·관람 종료 시각의 순서를 확인해 주세요.")
    plan["date"] = plan["game_start"][:10]


@app.post("/api/plans", response_model=Plan)
def save(body: Save):
    sid,rid = str(body.session_id),str(body.request_id)
    with database(write=True) as db:
        plans = session_plans(db, sid)
        existing = next((p for p in plans if p["request_id"] == rid), None)
        if existing:
            return with_conflicts(existing, plans)
        row = db.execute("""SELECT result FROM requests JOIN sessions USING(sid,rid)
                            WHERE sid=? AND rid=?""",(sid,rid)).fetchone()
        preview = json.loads(row[0]).get("preview") if row else None
        if not preview:
            raise HTTPException(409, "현재 세션에서 계획을 다시 확인해 주세요.")
        plan = {**preview, "id":str(uuid4()), "request_id":rid, "created_at":now(),
                "end":body.end.isoformat(), "edited":False, "mode":json.loads(row[0])["mode"]}
        check_times(plan)
        db.execute("INSERT INTO plans VALUES(?,?,?,?)",(plan["id"],sid,rid,encode(plan)))
        return with_conflicts(plan,plans)


@app.get("/api/plans", response_model=list[Plan])
def plans(session_id: UUID):
    with database() as db:
        records = session_plans(db,str(session_id))
        return [with_conflicts(p,records) for p in records]


def find_plan(db, sid, pid):
    row = db.execute("SELECT body FROM plans WHERE sid=? AND id=?", (str(sid),str(pid))).fetchone()
    if not row:
        raise HTTPException(404, "계획을 찾을 수 없습니다.")
    return json.loads(row[0])


@app.get("/api/plans/{plan_id}", response_model=Plan)
def detail(plan_id: UUID, session_id: UUID):
    with database() as db:
        return with_conflicts(find_plan(db,session_id,plan_id), session_plans(db,str(session_id)))


@app.patch("/api/plans/{plan_id}", response_model=Plan)
def edit(plan_id: UUID, session_id: UUID, body: Edit):
    with database(write=True) as db:
        plan = find_plan(db,session_id,plan_id)
        changes = sanitize(body.model_dump(exclude_none=True,mode="json"))
        original = {key:plan[key] for key in ("start","stadium","game_start")}
        plan.update(changes)
        check_times(plan)
        if any(original[k] != plan[k] for k in original):
            # Only user-confirmed schedule fields remain valid after a route change.
            keep = ("id","game","stadium","date","game_start","start","end","created_at","request_id","mode")
            plan = {k:plan[k] for k in keep}
            plan.update(edited=True, assessment="수정된 일정 · 이동 및 예보 재조회 필요")
        db.execute("UPDATE plans SET body=? WHERE id=?", (encode(plan),str(plan_id)))
        return with_conflicts(plan,session_plans(db,str(session_id)))


@app.delete("/api/plans/{plan_id}", status_code=204)
def remove(plan_id: UUID, session_id: UUID):
    with database(write=True) as db:
        find_plan(db,session_id,plan_id)
        db.execute("DELETE FROM plans WHERE id=?",(str(plan_id),))
    return Response(status_code=204)


@app.get("/api/logs",response_model=list[LogSummary])
def logs(session_id: UUID):
    with database() as db:
        return [dict(row) for row in db.execute("""SELECT sid AS session_id,max(at) AS updated_at,
                count(*) AS event_count FROM events WHERE sid=? GROUP BY sid""",(str(session_id),))]


@app.get("/api/logs/{session_id}",response_model=list[Event])
def history(session_id: UUID):
    with database() as db:
        return [json.loads(row[0]) for row in db.execute(
            "SELECT body FROM events WHERE sid=? ORDER BY rowid",(str(session_id),))]


@app.delete("/api/logs/{session_id}",status_code=204)
def clear_history(session_id: UUID):
    with session_locks[session_id.int % len(session_locks)]:
        with database(write=True) as db:
            db.execute("DELETE FROM events WHERE sid=?",(str(session_id),))
        bus.clear(str(session_id))
    return Response(status_code=204)


app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True, check_dir=False), name="frontend")
