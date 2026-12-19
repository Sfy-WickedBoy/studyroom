"""Move assigned tasks safely and export a private, all-day calendar snapshot."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from icalendar import Event
from pydantic import BaseModel, Field

from .accounts import current_user
from .db import connect, daily_limit, today

router = APIRouter(prefix="/api")
User = Annotated[str, Depends(current_user)]


class ChangeDay(BaseModel, extra="forbid"):
    plan_id: str = Field(min_length=1, max_length=64)
    from_day: date
    day: date
    swap_id: str | None = Field(None, min_length=1, max_length=64)


def _pending(db, user, task_id, plan_id, expected_day):
    task = db.execute(
        """SELECT t.plan_id, t.day, t.done, p.sample, p.deadline, p.daily_minutes
           FROM workspace_tasks t JOIN workspace_plans p ON p.id=t.plan_id
           WHERE t.id=? AND t.user_id=?""",
        (task_id, user),
    ).fetchone()
    if not task:
        raise HTTPException(404, "找不到这项任务，请刷新日历")
    if task["done"] or task["day"] != expected_day or task["plan_id"] != plan_id:
        raise HTTPException(409, "任务的进度、日期或所属计划已变更，请重新选择")
    return task


def _check_load(db, user, task, day, limit):
    # Charge both completed and pending work. Guest examples have a separate budget.
    planned, total = db.execute(
        """SELECT sum(CASE WHEN t.plan_id=? THEN t.minutes ELSE 0 END), sum(t.minutes)
           FROM workspace_tasks t JOIN workspace_plans p ON p.id=t.plan_id
           WHERE t.user_id=? AND t.day=? AND p.sample=?""",
        (task["plan_id"], user, day, task["sample"]),
    ).fetchone()
    if planned > task["daily_minutes"]:
        excess = planned - task["daily_minutes"]
        raise HTTPException(422, f"{day} 超出本计划上限 {excess} 分钟，请换一天或交换任务")
    if limit is not None and total > limit:
        raise HTTPException(422, f"{day} 超出全科上限 {total - limit} 分钟，请换一天或交换任务")


@router.patch("/tasks/{task_id}/day")
def change_day(request: Request, user: User, task_id: str, form: ChangeDay):
    source, target = form.from_day.isoformat(), form.day.isoformat()
    with connect(request.app.state.db, write=True) as db:
        task = _pending(db, user, task_id, form.plan_id, source)
        first = today().isoformat()
        if not first <= target <= task["deadline"]:
            raise HTTPException(422, "新日期须在今天至计划截止日之间，含截止日")
        if source == target or form.swap_id == task_id:
            raise HTTPException(422, "请选择不同的复习日期和任务")
        if form.swap_id:
            if not first <= source <= task["deadline"]:
                raise HTTPException(422, "不能把交换的任务安排到过去或截止日之后")
            _pending(db, user, form.swap_id, form.plan_id, target)
            db.execute("UPDATE tasks SET day=? WHERE id=?", (source, form.swap_id))
        db.execute("UPDATE tasks SET day=? WHERE id=?", (target, task_id))

        # BEGIN IMMEDIATE protects the checks and both writes. Any error rolls them back.
        limit = None if task["sample"] else daily_limit(db, user)
        _check_load(db, user, task, target, limit)
        if form.swap_id:
            _check_load(db, user, task, source, limit)
    return {"ok": True}


def _calendar(tasks):
    # Serialize in chunks instead of keeping a year of Event objects in memory.
    chunk = bytearray(
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Studyroom//Study Calendar//ZH\r\n"
    )
    stamp = datetime.now(UTC)
    for task in tasks:
        day = date.fromisoformat(task["day"])
        event = Event.new(
            uid=f"task-{task['id']}@studyroom.local",
            stamp=stamp,
            start=day,
            end=day + timedelta(days=1),
            summary=f"{task['plan']} · {task['title']}（{task['minutes']} 分钟）",
            transparency="TRANSPARENT",
            classification="PRIVATE",
        )
        chunk.extend(event.to_ical())
        if len(chunk) >= 65536:
            yield bytes(chunk)
            chunk.clear()
    yield bytes(chunk) + b"END:VCALENDAR\r\n"


@router.get("/calendar.ics")
def export_calendar(request: Request, user: User):
    with connect(request.app.state.db) as db:
        tasks = db.execute(
            """SELECT t.id, t.day, t.title, t.minutes, p.title AS plan
               FROM workspace_tasks t JOIN workspace_plans p ON p.id=t.plan_id
               WHERE t.user_id=? AND p.sample=0 AND t.done=0 ORDER BY t.day, t.seq""",
            (user,),
        ).fetchall()
    if not tasks:
        raise HTTPException(404, "暂无可导出的未完成个人任务")
    return StreamingResponse(
        _calendar(tasks),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="studyroom.ics"'},
    )
