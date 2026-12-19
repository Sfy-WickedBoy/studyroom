import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta

import pytest
from conftest import HEADERS, apply, form, ok, plan, preview, state, upload
from fastapi.testclient import TestClient
from fsrs import Card, Rating, Scheduler

from server import reviews
from server.db import connect, initialize, today

BASE = "/api/reviews"
ITEM = {"question": "求 x² 的导数", "answer": "2x", "reason": "公式记错"}


def add(client, **changes):
    return BASE + "/" + ok(client.post(BASE, json={**ITEM, **changes}))["id"]


def listed(client, **filters):
    return ok(client.post(BASE + "/search", json=filters))["items"]


def attempt(version=1, rating=1, request_id="attempt", **changes):
    return {"version": version, "rating": rating, "request_id": request_id, **changes}


def test_four_grades_match_fsrs_and_logs_survive_restart(client, app, monkeypatch):
    now = datetime(2026, 3, 1, 8, 10, 6, tzinfo=UTC)
    monkeypatch.setattr(reviews, "_now", lambda: now)
    assert state(client)["review_summary"] == {"total": 0, "due": 0}
    assert state(client)["review_due_in_ms"] is None
    intervals = []
    for rating in range(1, 5):
        path = add(client, question=f"第 {rating} 题")
        assert ok(client.get(path))["history"] == []
        result = ok(client.post(path + "/rate", json=attempt(rating=rating)))
        expected, _ = Scheduler(enable_fuzzing=False).review_card(
            Card(card_id=rating, due=now), Rating(rating), review_datetime=now
        )
        assert result["due_at"] == expected.due.isoformat()
        intervals.append(expected.due - now)
    assert len(set(intervals)) == 4 and intervals == sorted(intervals)
    assert state(client)["review_due_in_ms"] == int(intervals[0].total_seconds() * 1000)
    assert state(client)["review_summary"] == {"total": 4, "due": 0}
    assert listed(client, mode="due") == []
    assert [r["last_rating"] for r in listed(client, mode="weak")] == [1, 2]
    assert not {"answer", "state", "history", "response"} & listed(client)[0].keys()

    now += intervals[0]
    assert state(client)["review_summary"] == {"total": 4, "due": 1}
    assert state(client)["review_due_in_ms"] == int(
        (intervals[1] - intervals[0]).total_seconds() * 1000
    )
    card = listed(client, mode="due")[0]
    assert card["last_rating"] == 1
    path = BASE + "/" + card["id"]
    result = ok(client.post(path + "/rate", json=attempt(2, 3, "second", response="2x")))
    initialize(app.state.db.parent)  # Repeat all CREATE statements against populated tables.
    detail = ok(client.get(path))
    assert detail["due_at"] == result["due_at"]
    assert [r["rating"] for r in detail["history"]] == [3, 1]
    assert detail["history"][0]["response"] == "2x"
    assert state(client)["review_summary"] == {"total": 4, "due": 0}
    with connect(app.state.db) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT scheduler FROM review_events").fetchone()[0].startswith("fsrs-6.")


def test_mutations_are_versioned_and_retries_do_not_advance_twice(client, app):
    path = add(client, request_id="create1")
    assert add(client, request_id="create1") == path
    assert (
        client.post(BASE, json={**ITEM, "answer": "x", "request_id": "create1"}).status_code == 409
    )
    assert state(client)["review_summary"] == {"total": 1, "due": 1}
    rating = attempt(response="x", reason="漏乘指数")
    first = ok(client.post(path + "/rate", json=rating))
    assert ok(client.post(path + "/rate", json=rating)) == first
    assert client.post(path + "/rate", json={**rating, "rating": 3}).status_code == 409
    assert client.post(path + "/rate", json=attempt(request_id="stale")).status_code == 409
    old = ok(client.get(path))
    assert old["version"] == 2 and old["reason"] == "漏乘指数" and len(old["history"]) == 1
    edited = {**ITEM, "answer": "f′(x)=2x", "version": 2}
    ok(client.put(path, json=edited))
    assert client.put(path, json=edited).status_code == 409
    assert client.delete(path + "?version=2").status_code == 409
    assert ok(client.post(path + "/rate", json=rating)) == first
    latest = ok(client.get(path))
    assert latest["answer"] == edited["answer"]
    assert latest["history"] == old["history"] and latest["due_at"] == first["due_at"]
    ok(client.delete(path + "?version=3"))
    assert client.get(path).status_code == 404
    with connect(app.state.db) as db:
        assert db.execute("SELECT count(*) FROM review_events").fetchone()[0] == 0


def test_parallel_submissions_are_serialized(client, app):
    path = add(client)
    cookies = dict(client.cookies)

    def submit(token):
        with TestClient(app, headers=HEADERS) as tab:
            tab.cookies.update(cookies)
            return tab.post(path + "/rate", json=attempt(request_id=token)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, ["tab1", "tab2"])) == [200, 409]
    assert len(ok(client.get(path))["history"]) == 1


def test_rate_rolls_back_if_update_fails_and_rejects_clock_rollback(client, app, monkeypatch):
    now = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(reviews, "_now", lambda: now)
    path = add(client)
    before = ok(client.get(path))
    # Inject a failure between the event insert and card update in the test database.
    with connect(app.state.db, write=True) as db:
        db.execute(
            """CREATE TRIGGER simulate_failure BEFORE UPDATE OF state ON review_cards
               BEGIN SELECT RAISE(ABORT, 'simulated update failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="simulated update failure"):
        client.post(path + "/rate", json=attempt())
    assert ok(client.get(path)) == before
    with connect(app.state.db, write=True) as db:
        db.execute("DROP TRIGGER simulate_failure")
    ok(client.post(path + "/rate", json=attempt()))
    now -= timedelta(seconds=1)
    assert client.post(path + "/rate", json=attempt(2, 2, "clock")).status_code == 409
    assert len(ok(client.get(path))["history"]) == 1


def test_shanghai_deadline_and_real_minute_interval(client, monkeypatch):
    now = datetime.combine(today(), time(15, 59, 20), tzinfo=UTC)
    monkeypatch.setattr(reviews, "_now", lambda: now)
    pid = plan(client, "高等数学", days=0)
    subject = state(client)["plans"][0]["subjects"][0]["id"]
    path = add(client, subject_id=subject)
    assert len(listed(client, mode="sprint")) == 1
    due = ok(client.post(path + "/rate", json=attempt()))
    assert due["after_deadline"] and due["due_at"] == (now + timedelta(minutes=1)).isoformat()
    assert listed(client, mode="sprint")[0]["after_deadline"]
    now += timedelta(seconds=40)
    assert not listed(client, mode="sprint") and not listed(client, mode="due")
    now += timedelta(seconds=20)
    assert len(listed(client, mode="due")) == 1
    ok(client.put("/api/plans/" + pid, json=form("高等数学", days=8)))
    assert not listed(client, mode="sprint")[0]["after_deadline"]
    ok(client.put("/api/plans/" + pid, json=form("高等数学", days=9)))
    assert not listed(client, mode="sprint")
    assert ok(client.get(path))["due_at"] == due["due_at"]


def test_source_code_points_split_tasks_and_reclassification(client):
    pid = plan(client, "高等数学", "数据结构")
    fid = upload(client, "数据结构.md", "📒二叉树与链表。\n📒二叉树先序遍历。")[0]["id"]
    body = ok(client.get("/api/materials/" + fid))["body"]
    subjects = state(client)["plans"][0]["subjects"]
    math, trees = (s["id"] for s in subjects)
    offset = body.rindex("二叉树")
    source = {"material_id": fid, "quote": "二叉树", "offset": offset}
    for invalid in ({"offset": offset + 1}, {"offset": None}, {"subject_id": math}, {"quote": ""}):
        assert client.post(BASE, json={**ITEM, **source, **invalid}).status_code == 422
    path = add(client, **source)
    ok(client.post(path + "/rate", json=attempt()))
    before = ok(client.get(path))
    assert before["subject_id"] == trees and before["offset"] == offset
    assert len(listed(client, subject_id=trees, query="公式")) == 1
    assert not listed(client, subject_id=math)
    ok(apply(client, pid, preview(client, pid)))
    tid = state(client)["tasks"][0]["id"]
    for done in (True, False):
        ok(client.patch("/api/tasks/" + tid, json={"done": done}))
    ok(apply(client, pid, preview(client, pid)))
    assert before == ok(client.get(path))
    ok(client.post("/api/plans/" + pid + "/split"))
    split = ok(client.get(path))
    assert split["plan_id"] != pid and split["subject_id"] == trees
    assert split["history"] == before["history"]
    ok(client.patch("/api/materials/" + fid, json={"subject_id": math}))
    moved = ok(client.get(path))
    assert moved["subject_id"] == trees and moved["material_id"] is None
    assert moved["quote"] == "" and moved["offset"] is None
    assert client.post(path + "/rate", json=attempt(2, 3, "stale")).status_code == 409
    ok(client.delete("/api/plans/" + split["plan_id"]))
    detached = ok(client.get(path))
    assert detached["subject_id"] is None and detached["history"] == before["history"]
    assert listed(client, subject_id="unassigned")[0]["id"] == detached["id"]
    ok(client.post(path + "/rate", json=attempt(detached["version"], 3, "next")))


def test_delete_source_preserves_personal_card_without_relinking(client):
    text = "原文中独一无二的片段"
    fid = upload(client, "原文.txt", text)[0]["id"]
    path = add(client, material_id=fid, quote="独一无二")
    assert ok(client.get(path))["offset"] == 3
    ok(client.delete("/api/materials/" + fid))
    assert upload(client, "原文.txt", text)[0]["id"] != fid
    detached = ok(client.get(path))
    assert (
        detached["material_id"] is None and detached["quote"] == "" and detached["offset"] is None
    )
    assert detached["version"] == 2
    ok(client.post(path + "/rate", json=attempt(2)))


def test_inbox_source_can_be_assigned_to_selected_subject_then_unlinked(client):
    plan(client, "高等数学")
    fid = upload(client, "随记.txt", "这是一段待整理的文字")[0]["id"]
    workspace = state(client)
    assert workspace["materials"][0]["subject_id"] is None
    sid = workspace["plans"][0]["subjects"][0]["id"]
    path = add(client, subject_id=sid, material_id=fid, quote="待整理")
    ok(client.patch("/api/materials/" + fid, json={"subject_id": sid}))
    assert ok(client.get(path))["material_id"] == fid
    ok(client.patch("/api/materials/" + fid, json={"subject_id": None}))
    card = ok(client.get(path))
    assert card["material_id"] is None and not card["quote"] and card["subject_id"] == sid


def test_private_cards_and_links_are_scoped_to_the_session(client, app):
    plan(client, "高等数学")
    fid = upload(client, "高等数学.md", "函数求导法则")[0]["id"]
    owner = state(client)
    subject = owner["plans"][0]["subjects"][0]["id"]
    path = add(client, material_id=fid, subject_id=subject, request_id="shared")
    ok(client.post(path + "/rate", json=attempt()))
    with TestClient(app, headers=HEADERS) as other:
        assert other.get(BASE).status_code == 401
        other_id = state(other)["user"]["id"]
        assert other_id != owner["user"]["id"]
        assert not listed(other) and not listed(other, subject_id=subject)
        for link in ({"material_id": fid}, {"subject_id": subject}):
            assert other.post(BASE, json={**ITEM, **link}).status_code == 404
        assert other.get(path).status_code == 404
        assert other.put(path, json={**ITEM, "version": 2}).status_code == 404
        assert other.post(path + "/rate", json=attempt()).status_code == 404
        assert other.delete(path + "?version=2").status_code == 404
        assert add(other, request_id="shared") != path
        assert client.get(path, headers={"X-Studyroom-User": other_id}).status_code == 409
    assert state(client)["review_summary"] == {"total": 1, "due": 0}


@pytest.mark.parametrize("action", ["clear", "register"])
def test_removing_demos_drops_only_demo_reviews(guest, app, action):
    initial = state(guest)
    personal = add(guest)
    demo = add(guest, material_id=initial["materials"][0]["id"])
    demo_subject = add(guest, subject_id=initial["plans"][0]["subjects"][0]["id"])
    for path in (demo, demo_subject, personal):
        ok(guest.post(path + "/rate", json=attempt()))
    assert ok(guest.get(demo))["sample"] == 1
    assert guest.put(demo, json={**ITEM, "version": 2}).status_code == 422
    if action == "clear":
        ok(guest.delete("/api/examples"))
    else:
        ok(guest.post("/api/auth/register", json={"name": "新同学", "password": "example-learner"}))
    assert [r["id"] for r in listed(guest)] == [personal.split("/")[-1]]
    assert guest.get(demo).status_code == guest.get(demo_subject).status_code == 404
    assert len(ok(guest.get(personal))["history"]) == 1
    with connect(app.state.db) as db:
        assert db.execute("SELECT count(*) FROM review_events").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM review_cards").fetchone()[0] == 1


def test_converting_demo_plan_drops_its_grades(guest):
    demo = state(guest)["plans"][0]
    subject = demo["subjects"][0]
    path = add(guest, subject_id=subject["id"])
    ok(guest.post(path + "/rate", json=attempt()))
    ok(guest.put("/api/plans/" + demo["id"], json=form(subject["name"])))
    assert guest.get(path).status_code == 404
    assert state(guest)["review_summary"] == {"total": 0, "due": 0}


def test_reject_invalid_content_and_client_supplied_schedule(client):
    for invalid in (
        {"question": "  "},
        {"answer": "\t"},
        {"quote": "无来源"},
        {"offset": 0},
        {"user_id": "guest"},
        {"reason": "长" * 301},
        {"due_at": "2000-01-01"},
    ):
        assert client.post(BASE, json={**ITEM, **invalid}).status_code == 422
    path = add(client)
    for invalid in (
        {"rating": 0},
        {"rating": True},
        {"rating": 5},
        {"version": -1},
        {"request_id": ""},
        {"response": "答" * 4001},
        {"reviewed_at": "2000-01-01"},
        {"state": "{}"},
    ):
        assert client.post(path + "/rate", json={**attempt(), **invalid}).status_code == 422
    assert ok(client.get(path))["history"] == []
    assert not listed(client, query="' OR 1=1 --")
    assert client.get(BASE + "?mode=invented").status_code == 422


def test_history_window_keeps_full_log_and_expired_plan_does_not_block_review(
    client, app, monkeypatch
):
    plan(client, "大学英语", days=0)
    sid = state(client)["plans"][0]["subjects"][0]["id"]
    now = datetime.combine(today() + timedelta(days=1), time(8), tzinfo=UTC)
    monkeypatch.setattr(reviews, "_now", lambda: now)
    path = add(client, subject_id=sid)
    assert not listed(client, mode="sprint")
    for i in range(12):
        assert len(listed(client, mode="due")) == 1
        body = attempt(i + 1, 1, f"try-{i}", response=f"作答 {i}")
        next_time = ok(client.post(path + "/rate", json=body))
        now = datetime.fromisoformat(next_time["due_at"])
    history = ok(client.get(path))["history"]
    assert [entry["response"] for entry in history] == [f"作答 {i}" for i in range(11, 1, -1)]
    with connect(app.state.db) as db:
        assert db.execute("SELECT count(*) FROM review_events").fetchone()[0] == 12


def test_due_first_paging_and_sprint_weakness(client, monkeypatch):
    now = datetime.combine(today(), time(6), tzinfo=UTC)
    monkeypatch.setattr(reviews, "_now", lambda: now)
    plan(client, "数据结构", days=7)
    sid = state(client)["plans"][0]["subjects"][0]["id"]
    paths = [
        add(client, subject_id=sid, question=f"问题 {i}") for i in range(reviews.PAGE_SIZE + 1)
    ]
    # Easy and Hard schedule into the future, only Hard belongs in the weak subset.
    ok(client.post(paths[0] + "/rate", json=attempt(rating=4)))
    ok(client.post(paths[1] + "/rate", json=attempt(rating=2)))
    first = ok(client.get(BASE))
    second = ok(client.get(BASE + "?page=2"))
    assert first["has_more"] and not second["has_more"]
    items = first["items"] + second["items"]
    assert len(set(r["id"] for r in items)) == len(paths)
    assert all(r["due"] for r in items[:-2])
    assert [r["last_rating"] for r in items[-2:]] == [2, 4]
    assert len(listed(client, mode="weak")) == 1
    assert len(listed(client, mode="sprint")) == reviews.PAGE_SIZE
