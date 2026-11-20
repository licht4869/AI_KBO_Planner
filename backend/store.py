import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))


def now():
    return datetime.now(KST).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@contextmanager
def database(write=False):
    path = Path(os.getenv("PLANNER_DB", str(ROOT / "data" / "planner.sqlite3")))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    with database() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            sid TEXT, mode TEXT, rid TEXT, context TEXT, PRIMARY KEY(sid,mode));
        CREATE TABLE IF NOT EXISTS requests (
            sid TEXT, rid TEXT, result TEXT, PRIMARY KEY(sid,rid));
        CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY, sid TEXT, rid TEXT, body TEXT, UNIQUE(sid,rid));
        CREATE TABLE IF NOT EXISTS events (
            sid TEXT, rid TEXT, seq INTEGER, at TEXT, body TEXT, PRIMARY KEY(sid,rid,seq));
        """)


def session_plans(conn, sid):
    return [json.loads(row[0]) for row in conn.execute(
        "SELECT body FROM plans WHERE sid=? ORDER BY rowid DESC", (sid,))]


def with_conflicts(plan, plans):
    clashes = [p["id"] for p in plans if p["id"] != plan["id"]
               and p["start"] < plan["end"] and plan["start"] < p["end"]]
    return {**plan, "conflicts": clashes}

