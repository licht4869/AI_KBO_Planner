import json
import os
import sqlite3
from urllib.parse import quote
from collections import OrderedDict
from threading import RLock

from .store import database, encode, now


def sanitize(value):
    secrets = set()
    for name in ("GMS_KEY", "KAKAO_REST_API_KEY", "KMA_SERVICE_KEY", "GOOGLE_CALENDAR_ACCESS_TOKEN"):
        secret = os.getenv(name)
        if secret:
            secrets.update((secret, quote(secret, safe="")))
    return _redact(value, secrets)


def _redact(value, secrets):
    if isinstance(value, dict):
        return {_redact(key, secrets): _redact(v, secrets) for key, v in value.items()
                if key.lower() not in {"authorization", "apikey", "api_key", "servicekey", "token",
                                       "gms_key", "kakao_rest_api_key", "kma_service_key"}}
    if isinstance(value, list):
        return [_redact(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "[가림]")
    return value


def log_event(event):
    with database(write=True) as conn:
        conn.execute("INSERT INTO events VALUES(?,?,?,?,?)", (
            event["session_id"], event["request_id"], event["sequence"], event["at"], encode(event)))


class EventBus:
    def __init__(self):
        self.lock = RLock()
        self.active = {}
        self.recent = OrderedDict()
        self.subscribers = [log_event]

    def start(self, sid, rid):
        with self.lock:
            self.active[sid, rid] = []

        def emit(fields):
            with self.lock:
                events = self.active[sid, rid]
                event = sanitize({**fields, "session_id": sid, "request_id": rid,
                                  "sequence": len(events) + 1, "at": now()})
                events.append(event)
            for subscriber in self.subscribers:
                try:
                    subscriber(event)
                except Exception:
                    # Subscribers are optional. Polling still reads the in-memory stream.
                    continue
        return emit

    def read(self, sid, rid):
        with self.lock:
            return list(self.active.get((sid, rid), self.recent.get((sid, rid), [])))

    def recorded(self, sid, rid):
        if not self.subscribers:
            return []
        try:
            with database() as db:
                rows = db.execute("SELECT body FROM events WHERE sid=? AND rid=? ORDER BY seq", (sid, rid))
                records = [json.loads(row[0]) for row in rows]
            # A failed subscriber can leave holes. Partial evidence cannot certify an execution.
            return records if len(records) == len(self.read(sid, rid)) else []
        except (sqlite3.Error, OSError, ValueError):
            return []

    def finish(self, sid, rid):
        with self.lock:
            self.recent[sid, rid] = self.active.pop((sid, rid))
            while len(self.recent) > 64:
                self.recent.popitem(last=False)

    def clear(self, sid):
        with self.lock:
            for key in list(self.recent):
                if key[0] == sid:
                    del self.recent[key]

