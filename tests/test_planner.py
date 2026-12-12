from collections import defaultdict
from datetime import timedelta

import httpx
import pytest
from conftest import apply, form, ok, plan, preview, state, upload
from fastapi import HTTPException

from server import planner
from server.db import connect, today

FAKE_KEY = "fake-for-tests-not-real"
CONFIG = {"mode": "ai", "provider": "deepseek", "model": "example", "api_key": FAKE_KEY}


@pytest.mark.parametrize(
    ("minutes", "days"), [(15, 0), (20, 3), (45, 7), (90, 2), (121, 13), (480, 8)]
)
def test_time_budget_and_topic_coverage(client, minutes, days):
    pid = plan(client, "操作系统", "计算机网络", days=days, minutes=minutes)
    upload(client, "notes.md", "进程调度与死锁，考察页面置换和虚拟内存")
    upload(client, "02.txt", "网络层和数据链路层，TCP 三次握手")
    draft = preview(client, pid)
    assert draft["source"] == "local"
    assert not state(client)["tasks"]
    assert draft["used"] == 2
    ok(apply(client, pid, draft))
    tasks = state(client)["tasks"]
    assert tasks == draft["tasks"]
    totals = defaultdict(int)
    for task in tasks:
        assert task["material_id"]
        assert task["subject_id"]
        assert task["detail"]
        assert today().isoformat() <= task["day"] <= (today() + timedelta(days=days)).isoformat()
        totals[task["day"]] += task["minutes"]
    assert len(totals) == days + 1 and set(totals.values()) == {minutes}
    if days:
        assert len({t["material_id"] for t in tasks}) == 2
    else:
        assert draft["warnings"]
    assert apply(client, pid, draft).status_code == 409


def test_concurrent_changes_block_stale_plans(client):
    pid = plan(client, "大学物理")
    draft = preview(client, pid)
    assert draft["warnings"]
    upload(client, "讲义.txt", "角动量和简谐振动")
    assert apply(client, pid, draft).status_code == 409
    new = preview(client, pid)
    ok(apply(client, pid, new))
    old = preview(client, pid)
    first = new["tasks"][0]
    ok(client.patch("/api/tasks/" + first["id"], json={"done": True}))
    assert apply(client, pid, old).status_code == 409
    regenerated = preview(client, pid)
    ok(apply(client, pid, regenerated))
    tasks = state(client)["tasks"]
    completed = [t for t in tasks if t["done"]]
    assert len(completed) == 1 and completed[0]["id"] == first["id"]
    assert sum(t["minutes"] for t in tasks if t["day"] == first["day"]) == 90
    ok(client.put("/api/plans/" + pid, json=form("大学物理", days=12)))
    assert state(client)["tasks"] == completed


def test_do_not_double_book_fully_completed_day(client):
    pid = plan(client, "高等数学", days=0, minutes=30)
    item = preview(client, pid)
    ok(apply(client, pid, item))
    ok(client.patch("/api/tasks/" + item["tasks"][0]["id"], json={"done": True}))
    assert client.post("/api/plans/" + pid + "/preview", json={}).status_code == 422
    assert state(client)["tasks"][0]["done"]


def test_ai_requires_text_and_explicit_settings(client, monkeypatch):
    pid = plan(client, "数学")
    monkeypatch.setattr(planner, "query_model", lambda *args: pytest.fail("unexpected model call"))
    preview(client, pid)
    upload(client, "数学.mp3", b"sample")
    assert client.post(f"/api/plans/{pid}/preview", json=CONFIG).status_code == 422
    preview(client, pid)


def test_ai_scope_validity_fallback_and_no_stored_credentials(client, app, monkeypatch):
    pid = plan(client, "高等数学", "大学英语")
    plan(client, "数据库")
    source = upload(client, "数学讲义.md", "洛必达法则，导数与极限")[0]
    upload(client, "高等数学.mp3", b"sample")
    upload(client, "另一门课.md", "SQL 主键 外键 SEPARATE_COURSE")
    upload(client, "生活.txt", "课后安排 PERSONAL")

    def fake(provider, model, api_key, prompt):
        assert (provider, model, api_key) == ("deepseek", "example", FAKE_KEY)
        assert len(prompt["materials"]) == 1
        assert "洛必达" in str(prompt)
        assert "SEPARATE_COURSE" not in str(prompt) and "PERSONAL" not in str(prompt)
        assert prompt["deadline"] == form("高等数学")["deadline"]
        return {
            "summary": "对照导数定义。",
            "units": [
                {
                    "ref": 1,
                    "topic": "洛必达法则",
                    "goal": "解释条件",
                    "exercise": "三道不定式",
                    "weight": 3,
                },
                {"ref": 8, "topic": "其他计划", "goal": "不应出现", "exercise": "错误"},
                {"ref": True, "topic": "错误类型", "goal": "不能出现", "exercise": "错误"},
                {},
                None,
            ],
        }

    monkeypatch.setattr(planner, "query_model", fake)
    draft = preview(client, pid, **CONFIG)
    assert draft["source"] == "ai" and draft["used"] == 1
    assert (
        "洛必达法则" in str(draft) and "其他计划" not in str(draft) and "错误类型" not in str(draft)
    )
    assert draft["tasks"][0]["material_id"] == source["id"]
    assert len(draft["warnings"]) == 2
    with connect(app.state.db) as db:
        assert FAKE_KEY not in "\n".join(db.iterdump())
    ok(apply(client, pid, draft))
    before = state(client)
    monkeypatch.setattr(planner, "query_model", lambda *args: {"units": [{"ref": 44}]})
    response = client.post(f"/api/plans/{pid}/preview", json=CONFIG)
    assert response.status_code == 502 and FAKE_KEY not in response.text
    assert state(client) == before


def test_provider_protocol_and_errors(monkeypatch):
    result = {"summary": "summary", "units": []}
    statuses = [200, 401, 403, 429, 502, 200, 302]

    def fake_post(self, url, headers, json):
        assert url == "https://api.deepseek.com/chat/completions"
        assert headers == {"Authorization": "Bearer " + FAKE_KEY}
        assert len(json["messages"]) == 2 and json["model"] == "test"
        assert not self.follow_redirects
        status = statuses.pop(0)
        if status == 200 and len(statuses) > 1:
            text = '\x60\x60\x60json\n{"summary":"summary","units":[]}\n\x60\x60\x60'
            return httpx.Response(status, json={"choices": [{"message": {"content": text}}]})
        return httpx.Response(status, text=FAKE_KEY)

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    assert planner.query_model("deepseek", "test", FAKE_KEY, {}) == result
    for expected in [422, 422, 429, 502, 502, 502]:
        with pytest.raises(HTTPException) as info:
            planner.query_model("deepseek", "test", FAKE_KEY, {})
        assert info.value.status_code == expected and FAKE_KEY not in str(info.value)
    with pytest.raises(HTTPException):
        planner.query_model("unlisted", "test", FAKE_KEY, {})


def test_provider_timeout_does_not_leak_key(monkeypatch):
    def unavailable(*args, **kwargs):
        raise httpx.ReadTimeout(FAKE_KEY)

    monkeypatch.setattr(httpx.Client, "post", unavailable)
    with pytest.raises(HTTPException) as info:
        planner.query_model("deepseek", "test", FAKE_KEY, {})
    assert info.value.status_code == 502 and FAKE_KEY not in str(info.value)


def test_short_deadline_allocates_time_across_files(client):
    pid = plan(client, "数据结构", "高等数学", days=0, minutes=45)
    upload(
        client, "数据结构-讲义.txt", "第一章 链表\n链表\n第二章 哈希表\n哈希表\n第三章 堆排序\n排序"
    )
    upload(client, "数据结构-补充.txt", "第一章 二叉树\n二叉树递归遍历")
    upload(client, "高数.txt", "第一讲 极限\n极限\n第二讲 洛必达法则\n导数")
    draft = preview(client, pid)
    assert len({t["material_id"] for t in draft["tasks"]}) == 3
    assert "3/6" in draft["warnings"][0]


def test_long_day_with_one_topic_uses_distinct_activities(client):
    pid = plan(client, "大学英语", days=0, minutes=480)
    upload(client, "作文.txt", "英语写作和语法")
    tasks = preview(client, pid)["tasks"]
    assert len({t["title"] for t in tasks}) == len(tasks)
    assert max(t["minutes"] for t in tasks) <= 60


def test_replanning_prioritizes_unfinished_material(client):
    pid = plan(client, "数据结构", days=1, minutes=60)
    first = upload(client, "图复习.md", "图论与拓扑排序、邻接矩阵")[0]["id"]
    second = upload(client, "树复习.md", "二叉树和红黑树")[0]["id"]
    initial = preview(client, pid)
    ok(apply(client, pid, initial))
    assert initial["tasks"][0]["material_id"] == first
    ok(client.patch("/api/tasks/" + initial["tasks"][0]["id"], json={"done": True}))
    revised = preview(client, pid)
    assert revised["tasks"][0]["material_id"] == second
