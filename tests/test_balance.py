from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from random import Random

import pytest
from conftest import HEADERS, apply, ok, plan, preview, state, upload
from fastapi import HTTPException
from fastapi.testclient import TestClient

from server import balance, planner
from server.db import connect, initialize, today

PREVIEW = "/api/balance/preview"
APPLY = "/api/balance/apply"
CLEAR = "/api/balance/clear"


def propose(client, minutes, *ids):
    body = {"daily_minutes": minutes}
    if ids:
        body["plan_ids"] = ids
    return ok(client.post(PREVIEW, json=body))


def adopt(client, draft):
    return client.post(APPLY, json={"draft_id": draft["id"]})


def day(offset=0):
    return (today() + timedelta(days=offset)).isoformat()


def seed_task(app, pid, tid, *, offset=0, minutes=30, done=0, material=None, title="复习"):
    with connect(app.state.db, write=True) as db:
        db.execute(
            """INSERT INTO tasks(id,plan_id,subject_id,material_id,day,title,detail,minutes,done)
               SELECT ?,plan_id,id,?,?,?,'保留原练习',?,? FROM subjects WHERE plan_id=? LIMIT 1""",
            (tid, material, day(offset), title, minutes, done, pid),
        )


def check_caps(data, limit):
    plans = {p["id"]: p for p in data["plans"]}
    global_minutes, by_plan = Counter(), Counter()
    for t in data["tasks"]:
        pid, d = t["plan_id"], t["day"]
        if d < data["today"] or plans[pid]["sample"]:
            continue
        assert d <= plans[pid]["deadline"]
        assert t["minutes"] > 0
        global_minutes[d] += t["minutes"]
        by_plan[pid, d] += t["minutes"]
        assert global_minutes[d] <= limit
        assert by_plan[pid, d] <= plans[pid]["daily_minutes"]


def test_fresh_cross_plan_preview_and_apply(client, app, monkeypatch):
    monkeypatch.setattr(planner, "query_model", lambda *a: pytest.fail("unexpected model call"))
    a = plan(client, "高等数学", days=0, minutes=90)
    b = plan(client, "大学英语", days=1, minutes=90)
    upload(client, "高等数学.txt", "第一章 极限\n极限")
    upload(client, "大学英语.txt", "第一章 阅读\n词汇")
    before = state(client)
    draft = propose(client, 90)
    assert state(client) == before
    assert before["daily_limit"] is None
    assert [p["id"] for p in draft["plans"]] == [a, b]
    assert {t["plan_id"] for t in draft["tasks"]} == {a, b}
    assert all(t["material_id"] for t in draft["tasks"])
    assert draft["days"][0]["total"] == 90
    assert all(t["day"] == day() for t in draft["tasks"] if t["plan_id"] == a)
    assert any(t["day"] == day(1) for t in draft["tasks"] if t["plan_id"] == b)
    ok(adopt(client, draft))
    after = state(client)
    check_caps(after, 90)
    assert {t["id"] for t in after["tasks"]} == {t["id"] for t in draft["tasks"]}
    assert after["daily_limit"] == 90
    assert adopt(client, draft).status_code == 409
    initialize(app.state.db.parent)
    assert state(client) == after
    again = propose(client, 90)
    ok(adopt(client, again))
    assert state(client)["tasks"] == after["tasks"]


def test_completed_unselected_and_short_remainder(client, app):
    a = plan(client, "高等数学", minutes=90, days=0)
    b = plan(client, "大学英语", minutes=15, days=0)
    c = plan(client, "数据结构", minutes=90, days=0)
    seed_task(app, a, "done", done=1, minutes=30)
    seed_task(app, b, "fixed", minutes=15)
    seed_task(app, c, "pending", minutes=60)
    before = {t["id"]: t for t in state(client)["tasks"]}
    assert client.post(PREVIEW, json={"daily_minutes": 30, "plan_ids": [a, c]}).status_code == 422
    small = propose(client, 55, a, c)
    assert small["tasks"][0]["minutes"] == 10
    draft = propose(client, 90, a, c)
    assert draft["days"] == [{"day": day(), "done": 30, "reserved": 15, "minutes": 45, "total": 90}]
    assert sum(p["shortened_minutes"] for p in draft["plans"]) == 15
    assert adopt(client, small).status_code == 409
    ok(adopt(client, draft))
    after = state(client)
    check_caps(after, 90)
    tasks = {t["id"]: t for t in after["tasks"]}
    assert tasks["done"] == before["done"]
    assert tasks["fixed"] == before["fixed"]
    assert tasks["pending"] == {**before["pending"], "minutes": 45}


def test_catch_up_before_new_chapter_and_keep_unplaced_history(client, app):
    pid = plan(client, "高等数学", days=0, minutes=15)
    mid = upload(client, "高等数学.txt", "第一章 极限\n极限\n第二章 导数\n导数")[0]["id"]
    seed_task(app, pid, "missed", offset=-2, material=mid, title="梳理 · 第二章 导数", minutes=15)
    seed_task(app, pid, "also-missed", offset=-1, title="上次错题", minutes=20)
    draft = propose(client, 15)
    assert [t["id"] for t in draft["tasks"]] == ["missed"]
    result = draft["plans"][0]
    assert (result["covered"], result["required"], result["recovered"]) == (1, 3, 1)
    assert [item["title"] for item in draft["omitted"]] == ["上次错题", "第一章 极限"]
    assert any("保留" in message for message in draft["warnings"])
    ok(adopt(client, draft))
    tasks = {t["id"]: t for t in state(client)["tasks"]}
    assert tasks["missed"]["day"] == day()
    assert tasks["missed"]["detail"] == "保留原练习"
    assert tasks["missed"]["material_id"] == mid
    assert tasks["also-missed"]["day"] == day(-1)


def test_local_additions_to_ai_plan_keep_uncovered_chapters_visible(client, app, monkeypatch):
    monkeypatch.setattr(planner, "query_model", lambda *a: pytest.fail("unexpected model call"))
    pid = plan(client, "高等数学", days=0, minutes=45)
    original = upload(client, "高等数学讲义.txt", "第一章 极限\n数列极限")[0]["id"]
    seed_task(
        app, pid, "ai", material=original, title="梳理 · 数列极限证明技巧", minutes=15, done=1
    )
    with connect(app.state.db, write=True) as db:
        db.execute("UPDATE plans SET source='ai' WHERE id=?", (pid,))
    extra = upload(client, "高等数学补充.txt", "第二章 导数\n导数\n第三章 积分\n积分")[0]["id"]
    draft = propose(client, 30)
    assert len(draft["omitted"]) == 1
    assert all(t["material_id"] == extra for t in draft["tasks"])
    ok(adopt(client, draft))
    retry = propose(client, 45)
    assert {t["title"] for t in retry["tasks"]} == {"梳理 · 第二章 导数", "梳理 · 第三章 积分"}
    assert not retry["omitted"]
    ok(adopt(client, retry))
    assert len(state(client)["tasks"]) == 3


def test_relocate_flexible_plan_and_keep_merged_cap(client, app):
    later = plan(client, "大学英语", "数据结构", days=1, minutes=15)
    urgent = plan(client, "高等数学", days=0, minutes=15)
    seed_task(app, later, "flex", minutes=15)
    draft = propose(client, 15)
    assert [(t["plan_id"], t["day"]) for t in draft["tasks"]] == [
        (urgent, day()),
        (later, day(1)),
    ]
    assert draft["omitted"][0]["plan_id"] == later
    ok(adopt(client, draft))
    check_caps(state(client), 15)
    seed_task(app, urgent, "no-room", minutes=30)
    before = state(client)
    resp = client.post(PREVIEW, json={"daily_minutes": 15})
    assert resp.status_code == 422 and "已有任务" in resp.text
    assert state(client) == before


def test_keep_estimates_when_another_day_has_space(client, app):
    urgent = plan(client, "数据结构", days=0, minutes=45)
    later = plan(client, "操作系统", days=1, minutes=45)
    seed_task(app, later, "flexible", minutes=45)
    seed_task(app, urgent, "fixed-day", minutes=45)
    draft = propose(client, 45)
    assert [(t["id"], t["day"], t["minutes"]) for t in draft["tasks"]] == [
        ("fixed-day", day(), 45),
        ("flexible", day(1), 45),
    ]
    assert not any(p["shortened_minutes"] for p in draft["plans"])


def test_new_estimate_does_not_shorten_old_work_without_need(client, app):
    assigned = plan(client, "数据结构", days=0, minutes=45)
    plan(client, "操作系统", days=0, minutes=45)
    seed_task(app, assigned, "before", minutes=45)
    draft = propose(client, 60)
    assert next(t for t in draft["tasks"] if t["id"] == "before")["minutes"] == 45
    assert draft["days"][0]["total"] == 60


def test_chain_moves_before_reporting_shortage(client, app):
    first = plan(client, "高等数学", days=1, minutes=15)
    second = plan(client, "大学英语", days=2, minutes=15)
    urgent = plan(client, "计算机网络", days=0, minutes=15)
    seed_task(app, first, "today", minutes=15)
    seed_task(app, second, "tomorrow", offset=1, minutes=15)
    draft = propose(client, 15)
    assert [(t["plan_id"], t["day"]) for t in draft["tasks"]] == [
        (urgent, day()),
        (first, day(1)),
        (second, day(2)),
    ]
    ok(adopt(client, draft))
    check_caps(state(client), 15)


def test_existing_ten_minute_sessions_can_share_a_remainder(client, app):
    for i in range(2):
        pid = plan(client, f"专业课{i}", minutes=25, days=0)
        seed_task(app, pid, f"done{i}", minutes=15, done=1)
        seed_task(app, pid, f"ten{i}", minutes=10)
    before = state(client)
    draft = propose(client, 50)
    ok(adopt(client, draft))
    assert state(client)["tasks"] == before["tasks"]


def test_lowered_plan_cap_cannot_erase_completed_minutes(client, app):
    pid = plan(client, "电子技术", minutes=15, days=1)
    seed_task(app, pid, "done", done=1, minutes=45)
    before = state(client)
    response = client.post(PREVIEW, json={"daily_minutes": 90})
    assert response.status_code == 422
    assert "已完成 45 分钟" in response.text and "15 分钟" in response.text
    assert state(client) == before


def test_new_work_follows_equal_deadline_rounds_and_expiry(client, app):
    expired = plan(client, "操作系统", days=0)
    with connect(app.state.db, write=True) as db:
        db.execute("UPDATE plans SET deadline=? WHERE id=?", (day(-1), expired))
    assert (
        client.post(PREVIEW, json={"daily_minutes": 60, "plan_ids": [expired]}).status_code == 422
    )
    a = plan(client, "高等数学", days=0)
    b = plan(client, "大学英语", days=0)
    upload(client, "高等数学.txt", "第一章 极限\n极限\n第二章 导数\n导数\n第三章 积分\n积分")
    draft = propose(client, 30)
    assert [t["plan_id"] for t in draft["tasks"]] == [a, b]
    assert len(draft["omitted"]) == 2


@pytest.mark.parametrize("change", ["date", "done", "split", "materials", "other", "limit"])
def test_changed_inputs_invalidate_entire_draft(client, app, monkeypatch, change):
    a = plan(client, "高等数学", "大学英语", days=1)
    b = plan(client, "数据结构", days=2)
    seed_task(app, a, "old", offset=-1)
    seed_task(app, b, "fixed")
    draft = propose(client, 90, a)
    if change == "date":
        monkeypatch.setattr(balance, "today", lambda: today() + timedelta(days=1))
    elif change == "done":
        ok(client.patch("/api/tasks/old", json={"done": True}))
    elif change == "split":
        ok(client.post(f"/api/plans/{a}/split"))
    elif change == "materials":
        upload(client, "高等数学.txt", "极限和导数")
    elif change == "other":
        seed_task(app, b, "new", offset=1)
    else:
        with connect(app.state.db, write=True) as db:
            db.execute("INSERT INTO study_limits SELECT user_id,60 FROM plans WHERE id=?", (a,))
    before = state(client)
    assert adopt(client, draft).status_code == 409
    assert state(client) == before


def test_sample_and_other_accounts_are_out_of_scope(guest, app):
    demo = state(guest)
    assert guest.post(PREVIEW, json={"daily_minutes": 90}).status_code == 422
    assert state(guest) == demo
    pid = plan(guest, "统计学", days=0)
    draft = propose(guest, 15)
    assert [p["id"] for p in draft["plans"]] == [pid]
    assert (
        guest.post(
            PREVIEW, json={"daily_minutes": 15, "plan_ids": [demo["plans"][0]["id"]]}
        ).status_code
        == 404
    )
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        foreign = plan(other, "操作系统")
        assert adopt(other, draft).status_code == 409
        assert other.post(PREVIEW, json={"daily_minutes": 15, "plan_ids": [pid]}).status_code == 404
        assert (
            guest.post(PREVIEW, json={"daily_minutes": 15, "plan_ids": [pid, foreign]}).status_code
            == 404
        )
        assert state(other)["daily_limit"] is None
    ok(adopt(guest, draft))
    assert [t for t in state(guest)["tasks"] if t["plan_id"] != pid] == demo["tasks"]


def test_user_controls_and_single_plan_drafts(client):
    pid = plan(client, "计算机网络", days=0)
    for bad in [True, 0, 14, 481, 30.4, "90"]:
        assert client.post(PREVIEW, json={"daily_minutes": bad}).status_code == 422
    for ids in [[], [pid, pid]]:
        assert client.post(PREVIEW, json={"daily_minutes": 60, "plan_ids": ids}).status_code == 422
    single = preview(client, pid)
    draft = propose(client, 90)
    forged = {"draft_id": draft["id"], "tasks": [{"minutes": 999}]}
    assert client.post(APPLY, json=forged).status_code == 422
    ok(apply(client, pid, single))
    assert adopt(client, draft).status_code == 409
    ok(adopt(client, propose(client, 60)))
    before = state(client)
    assert client.post(CLEAR, json={"daily_minutes": 60}).status_code == 422
    assert client.post(CLEAR, json={"daily_minutes": 30, "confirm": "解除上限"}).status_code == 409
    new = propose(client, 75)
    ok(client.post(CLEAR, json={"daily_minutes": 60, "confirm": "解除上限"}))
    assert adopt(client, new).status_code == 409
    assert state(client) == {**before, "daily_limit": None}


def test_limit_survives_split_and_reserves_time_for_other_plans(client, app):
    merged = plan(client, "高等数学", "大学英语", days=1, minutes=30)
    separate = plan(client, "数据结构", days=1)
    seed_task(app, merged, "record", minutes=30, done=1)
    old = preview(client, separate)
    ok(adopt(client, propose(client, 30, merged)))
    assert apply(client, separate, old).status_code == 409
    before = state(client)
    ok(client.post(f"/api/plans/{merged}/split"))
    after = state(client)
    assert after["daily_limit"] == 30
    assert {t["id"] for t in after["tasks"]} == {t["id"] for t in before["tasks"]}
    assert any(t["id"] == "record" and t["done"] for t in after["tasks"])
    check_caps(after, 30)
    response = client.post(f"/api/plans/{separate}/preview", json={})
    assert response.status_code == 422
    ok(client.post(CLEAR, json={"daily_minutes": 30, "confirm": "解除上限"}))
    assert preview(client, separate)["tasks"]


def test_simultaneous_apply_commits_only_once(client, app):
    plan(client, "大学英语", days=1)
    draft = propose(client, 65)

    def submit(_):
        with TestClient(app, headers=HEADERS, cookies=client.cookies) as tab:
            return adopt(tab, draft).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 409]
    assert len(state(client)["tasks"]) == len(draft["tasks"])


def test_mid_preview_change_and_atomic_rollback(client, app, monkeypatch):
    pid = plan(client, "高等数学", days=1)
    plan(client, "大学英语", days=1)
    seed_task(app, pid, "catch-up", offset=-1)
    original = balance._preview

    def concurrent_change(*args):
        seed_task(app, pid, "other-tab", offset=1)
        return original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(balance, "_preview", concurrent_change)
        assert client.post(PREVIEW, json={"daily_minutes": 60}).status_code == 409
    before = state(client)
    draft = propose(client, 60)

    def failed_write(db, tasks):
        assert tasks
        assert db.execute("SELECT day FROM tasks WHERE id='catch-up'").fetchone()[0] == day()
        raise HTTPException(503, "模拟写入失败")

    with monkeypatch.context() as patch:
        patch.setattr(balance.library, "add_tasks", failed_write)
        assert adopt(client, draft).status_code == 503
    assert state(client) == before
    ok(adopt(client, draft))


def test_mixed_budgets_never_exceed_available_minutes():
    rng = Random(20261219)
    for _ in range(80):
        limit = rng.randint(15, 180)
        plans, work, units = {}, [], {}
        for i in range(rng.randint(1, 6)):
            pid = f"p{i}"
            cap = rng.randint(15, 90)
            plans[pid] = {
                "id": pid,
                "title": pid,
                "daily_minutes": cap,
                "deadline": day(rng.randint(0, 7)),
                "source": None,
            }
            work.append(
                {
                    "id": pid,
                    "plan_id": pid,
                    "subject_id": pid,
                    "material_id": None,
                    "title": pid,
                    "day": day(-1),
                    "minutes": cap,
                    "done": 0,
                }
            )
            units[pid] = [
                planner.Unit(pid, pid, f"课题{j}", "目标", "练习") for j in range(rng.randint(1, 9))
            ]
        already = rng.randint(1, min(limit, plans["p0"]["daily_minutes"]))
        fixed = {**work[0], "id": "done", "day": day(), "minutes": already, "done": 1}
        data = {"today": day(), "tasks": [fixed, *work]}
        draft = balance._preview(data, plans, units, [], limit)
        assert all(d["total"] <= limit for d in draft["days"])
        assert len({t["id"] for t in draft["tasks"]}) == len(draft["tasks"])
        assert all(t["day"] >= day() and t["minutes"] >= 10 for t in draft["tasks"])
        check_caps(
            {
                "today": day(),
                "tasks": [fixed, *draft["tasks"]],
                "plans": [{**p, "sample": 0} for p in plans.values()],
            },
            limit,
        )


def test_many_files_keep_bodies_out_of_snapshots_and_drafts(client, app):
    pid = plan(client, "高等数学", days=365, minutes=480)
    user = state(client)["user"]["id"]
    with connect(app.state.db, write=True) as db:
        sid = db.execute("SELECT id FROM subjects WHERE plan_id=?", (pid,)).fetchone()[0]
        db.executemany(
            """INSERT INTO materials
               (id,user_id,subject_id,name,size,digest,format,body,status,note,created_at)
               VALUES (?,?,?,?,0,?,'txt',?,'text','',0)""",
            (
                (
                    f"mat{i}",
                    user,
                    sid,
                    f"高数{i}.txt",
                    f"digest{i}",
                    "".join(f"第{j}章 极限{i}\n不应保留整篇正文\n" for j in range(1, 13)),
                )
                for i in range(500)
            ),
        )
        snapshot = balance._snapshot(db, user)
        assert len(snapshot["files"]) == 500
        assert all("body" not in file for file in snapshot["files"])
    draft = propose(client, 480)
    assert draft["plans"][0]["covered"] == 6000
    assert len(draft["days"]) == 366
    assert max(d["total"] for d in draft["days"]) <= 480
    with connect(app.state.db) as db:
        row = db.execute(
            "SELECT instr(payload,?) FROM balance_drafts WHERE user_id=?",
            ("不应保留整篇正文", user),
        ).fetchone()
        assert row[0] == 0
