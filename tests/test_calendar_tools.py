from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from conftest import HEADERS, apply, ok, plan, preview, state
from fastapi.testclient import TestClient
from icalendar import Calendar

from server.db import connect, today, uid
from server.library import add_tasks

EXPORT = "/api/calendar.ics"


def _day(offset):
    return (today() + timedelta(days=offset)).isoformat()


def _task(db, pid, offset, minutes, *, done=False, title="梳理 · 定积分"):
    task = dict(
        id=uid(),
        plan_id=pid,
        subject_id=None,
        material_id=None,
        day=_day(offset),
        title=title,
        detail="正文不应出现在日历文件里",
        minutes=minutes,
        done=done,
    )
    add_tasks(db, [task])
    return task


def _move(client, task, day, swap=None):
    return client.patch(
        f"/api/tasks/{task['id']}/day",
        json={
            "plan_id": task["plan_id"],
            "from_day": task["day"],
            "day": day,
            "swap_id": swap["id"] if swap else None,
        },
    )


def _events(client):
    response = client.get(EXPORT)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert "studyroom.ics" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    assert b"\n" not in response.content.replace(b"\r\n", b"")
    assert "正文不应出现在日历文件里" not in response.text
    return Calendar.from_ical(response.content).walk("VEVENT")


def test_swap_full_days_preserves_task_identity_and_invalidates_draft(client):
    pid = plan(client, "高等数学", days=2, minutes=60)
    ok(apply(client, pid, preview(client, pid)))
    before = state(client)["tasks"]
    first = before[0]
    second = next(t for t in before if t["day"] == _day(1))
    draft = preview(client, pid)
    blocked = _move(client, first, second["day"])
    assert blocked.status_code == 422 and "本计划上限" in blocked.text
    assert state(client)["tasks"] == before
    ok(_move(client, first, second["day"], second))
    assert _move(client, first, second["day"], second).status_code == 409
    assert apply(client, pid, draft).status_code == 409
    after = {t["id"]: t for t in state(client)["tasks"]}
    first["day"], second["day"] = second["day"], first["day"]
    assert after == {t["id"]: t for t in before}


def test_move_checks_overdue_dates_deadline_completion_and_stale_swap(client, app):
    pid = plan(client, "化学", days=2, minutes=60)
    other = plan(client, "物理")
    with connect(app.state.db, write=True) as db:
        overdue = _task(db, pid, -1, 20)
        task = _task(db, pid, 0, 30)
        done = _task(db, pid, 1, 40, done=True)
        partner = _task(db, pid, 2, 20)
        outside = _task(db, other, 2, 20)
    before = state(client)["tasks"]
    for day in ["2026-02-30", _day(-1), _day(0), _day(3)]:
        assert _move(client, task, day).status_code == 422
    assert _move(client, task, _day(1)).status_code == 422  # Completed work uses time.
    assert _move(client, done, _day(2)).status_code == 409
    assert _move(client, task, _day(1), done).status_code == 409
    assert _move(client, task, _day(1), partner).status_code == 409
    assert _move(client, task, _day(2), outside).status_code == 409
    assert _move(client, overdue, _day(2), partner).status_code == 422
    assert state(client)["tasks"] == before
    ok(_move(client, overdue, _day(0)))
    ok(_move(client, task, _day(2)))
    assert _move(client, task, _day(1)).status_code == 409


@pytest.mark.parametrize("side", [0, 1])
def test_global_limit_checks_both_days_and_rolls_back_the_pair(client, app, side):
    pid = plan(client, "线性代数", minutes=60)
    other = plan(client, "英语")
    user = state(client)["user"]["id"]
    with connect(app.state.db, write=True) as db:
        db.execute("INSERT INTO study_limits VALUES (?,?)", (user, 75))
        smaller = _task(db, pid, side, 20)
        larger = _task(db, pid, 1 - side, 40)
        _task(db, other, side, 45, done=True)
    before = state(client)["tasks"]
    task, partner = (larger, smaller) if side else (smaller, larger)
    response = _move(client, task, partner["day"], partner)
    assert response.status_code == 422 and "全科上限 10 分钟" in response.text
    assert state(client)["tasks"] == before


def test_two_moves_cannot_both_take_the_last_slot(client, app):
    pid = plan(client, "英语", minutes=30)
    with connect(app.state.db, write=True) as db:
        tasks = [_task(db, pid, day, 30) for day in (0, 1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda t: _move(client, t, _day(2)), tasks))
    assert sorted(r.status_code for r in results) == [200, 422]
    assert len([t for t in state(client)["tasks"] if t["day"] == _day(2)]) == 1


def test_calendar_is_private_and_ignores_examples(client, app):
    ok(client.post("/api/examples"))
    demo = state(client)["tasks"]
    assert client.get(EXPORT).status_code == 404
    pid = plan(client, "微积分", minutes=60)
    user = state(client)["user"]["id"]
    with connect(app.state.db, write=True) as db:
        db.execute("INSERT INTO study_limits VALUES (?,?)", (user, 30))
        task = _task(db, pid, 0, 30)
    ok(_move(client, task, _day(1)))
    assert len(_events(client)) == 1
    assert client.get(EXPORT, headers={"X-Studyroom-User": "stale"}).status_code == 409
    with TestClient(app, headers=HEADERS) as other:
        assert other.get(EXPORT).status_code == 401
        state(other)
        assert other.get(EXPORT).status_code == 404
        assert _move(other, task, _day(2)).status_code == 404
        other_pid = plan(other, "大学英语")
        with connect(app.state.db, write=True) as db:
            own = _task(db, other_pid, 0, 30)
        assert _move(other, own, _day(1), task).status_code == 404
        assert _move(other, demo[0], _day(1)).status_code == 404
        assert len(_events(other)) == 1


def test_hidden_legacy_example_cannot_be_adjusted_even_with_the_owner_cookie(client, app):
    ok(client.post("/api/auth/register", json={"name": "小周", "password": "example-test"}))
    personal = plan(client, "高等数学")
    demo = plan(client, "高等数学")
    with connect(app.state.db, write=True) as db:
        db.execute("UPDATE plans SET sample=1 WHERE id=?", (demo,))
        hidden = _task(db, demo, 0, 30, title="旧示例")
        own = _task(db, personal, 1, 30)
    assert _move(client, hidden, _day(1)).status_code == 404
    assert _move(client, own, _day(0), hidden).status_code == 404
    assert _move(client, {**own, "plan_id": demo}, _day(0)).status_code == 409
    (event,) = _events(client)
    assert "旧示例" not in event["SUMMARY"] and event.decoded("DTSTART").isoformat() == own["day"]


def test_export_round_trip_and_stable_uid_after_move(client, app):
    last = date(today().year, 12, 31)
    offset = (last - today()).days
    pid = plan(client, "数学", days=offset, title="数学,专题")
    title = "复习微积分、矩阵与向量 " * 10 + ",A;B\\C\nEND:VEVENT"
    with connect(app.state.db, write=True) as db:
        task = _task(db, pid, -1, 25, title=title)
        _task(db, pid, 0, 20, done=True)
    (old,) = _events(client)
    assert old.decoded("DTSTART") == today() - timedelta(days=1)
    ok(_move(client, task, last.isoformat()))
    (event,) = _events(client)
    assert str(event["SUMMARY"]) == f"数学,专题 · {title}（25 分钟）"
    assert event["UID"] == old["UID"]
    assert event.decoded("DTSTAMP").utcoffset() == timedelta(0)
    assert event.decoded("DTSTART") == last
    assert event.decoded("DTEND") == last + timedelta(days=1)
    assert event["TRANSP"] == "TRANSPARENT"


def test_full_year_export_survives_chunk_boundaries(client):
    pid = plan(client, "英语", days=365, minutes=30)
    ok(apply(client, pid, preview(client, pid)))
    events = _events(client)
    assert len({event["UID"] for event in events}) == len(events) == 366
