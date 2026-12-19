"""SQLite connection boundaries, ownership checks and workspace projections."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .search import initialize_search

ROOT = Path(__file__).resolve().parents[1]
ZONE = ZoneInfo("Asia/Shanghai")


def today() -> date:
    return datetime.now(ZONE).date()


def uid() -> str:
    return uuid4().hex


@contextmanager
def connect(path: Path, *, write=False):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(folder: Path | None = None) -> Path:
    directory = folder or Path(os.environ.get("STUDYROOM_DATA", ROOT / ".data"))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "studyroom.sqlite3"
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        for name in ("schema.sql", "balance.sql", "sources.sql", "reviews.sql"):
            db.executescript(Path(__file__).with_name(name).read_text("utf-8"))
        initialize_search(db)
    finally:
        db.close()
    return path


def rows(db, sql: str, *args):
    return [dict(r) for r in db.execute(sql, args)]


def daily_limit(db, user_id: str) -> int | None:
    row = db.execute(
        "SELECT daily_minutes FROM study_limits WHERE user_id=?", (user_id,)
    ).fetchone()
    return row[0] if row else None


def owned_plan(db, user_id: str, plan_id: str):
    plan = db.execute(
        "SELECT * FROM workspace_plans WHERE id=? AND user_id=?", (plan_id, user_id)
    ).fetchone()
    if not plan:
        raise HTTPException(404, "找不到这个复习计划")
    return dict(plan)


def owned_subjects(db, user_id: str, plan_id: str | None = None):
    return rows(
        db,
        """SELECT s.id, s.name, s.plan_id, p.title AS plan_title, p.deadline, p.sample
           FROM subjects s JOIN workspace_plans p ON p.id=s.plan_id
           WHERE p.user_id=? AND (? IS NULL OR p.id=?) ORDER BY s.rowid""",
        user_id,
        plan_id,
        plan_id,
    )


def workspace(db, user_id: str):
    user = dict(
        db.execute(
            "SELECT id, name, password IS NULL AS guest FROM users WHERE id=?", (user_id,)
        ).fetchone()
    )
    plans = rows(
        db,
        """SELECT id, title, deadline, daily_minutes, color, sample, source, summary, changed
               FROM workspace_plans WHERE user_id=? ORDER BY seq DESC""",
        user_id,
    )
    subjects = owned_subjects(db, user_id)
    for plan in plans:
        plan["subjects"] = [
            {"id": s["id"], "name": s["name"]} for s in subjects if s["plan_id"] == plan["id"]
        ]
    materials = rows(
        db,
        """SELECT m.id, m.name, m.size, m.format, m.status, m.note, m.subject_id, m.reason,
                  m.manual, m.created_at, m.sample, s.plan_id, length(m.body) AS chars
           FROM workspace_materials m LEFT JOIN subjects s ON s.id=m.subject_id
           WHERE m.user_id=? ORDER BY m.seq DESC""",
        user_id,
    )
    tasks = rows(
        db,
        """SELECT id, plan_id, subject_id, material_id, day, title, detail, minutes, done
           FROM workspace_tasks WHERE user_id=? ORDER BY day, seq""",
        user_id,
    )
    return {
        "user": user,
        "today": today().isoformat(),
        "plans": plans,
        "materials": materials,
        "tasks": tasks,
        "daily_limit": daily_limit(db, user_id),
    }
