from typing import Generic, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel

from .calendar_tools import (CalendarList, RegisterPlan, Registration, list_calendar_events,
                             register_calendar_event, status)
from .tools import Failure

router = APIRouter(prefix="/api/calendar", tags=["Calendar"])
Data = TypeVar("Data")


class Success(BaseModel, Generic[Data]):
    ok: Literal[True]
    data: Data
    source: str
    fetched_at: AwareDatetime


class Status(BaseModel):
    provider: str
    connected: bool
    message: str


@router.get("/status", response_model=Status)
def get_status(session_id: UUID):
    return status(str(session_id))


@router.get("/events", response_model=Success[CalendarList] | Failure)
def list_events(session_id: UUID, start: AwareDatetime, end: AwareDatetime):
    return list_calendar_events(str(session_id), start, end)


@router.post("/events", response_model=Success[Registration] | Failure)
def register(body: RegisterPlan):
    return register_calendar_event(str(body.session_id), str(body.plan_id), body.confirmed)
