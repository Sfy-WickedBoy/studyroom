"""Cross-feature tests for upgrades to existing workspaces."""

import sqlite3
from pathlib import Path

import httpx
import pytest
from conftest import HEADERS, apply, ok, plan, preview, state, upload
from fastapi import HTTPException
from fastapi.testclient import TestClient

from server import planner
from server.api import create_app
from server.db import connect
from server.search import initialize_search, search_materials


@pytest.mark.parametrize("name", ["高等数学期末复习重点.pdf", "第六章 树与二叉树.pptx"])
def test_backfill_uses_original_bytes_and_keeps_existing_tasks_and_quotes(client, app, name):
    original = (Path("server/examples") / name).read_bytes()
    pid = plan(client, "高等数学" if name.endswith("pdf") else "数据结构")
    fid = upload(client, name, original)[0]["id"]
    route = "/api/materials/" + fid
    before = ok(client.get(route))
    assert before["locations"]
    quote = before["body"][:10]
    card = ok(
        client.post(
            "/api/reviews",
            json={
                "question": "复习哪一节？",
                "answer": quote,
                "quote": quote,
                "offset": 0,
                "material_id": fid,
            },
        )
    )
    ok(apply(client, pid, preview(client, pid)))
    legacy_state = state(client)
    assert any(t["material_id"] == fid for t in legacy_state["tasks"])
    with connect(app.state.db, write=True) as db:
        db.execute("DELETE FROM material_locations WHERE material_id=?", (fid,))
    create_app(app.state.db.parent)
    assert ok(client.get(route))["locations"] == []
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        assert other.post(route + "/locations").status_code == 404
    for _ in range(2):
        assert ok(client.post(route + "/locations"))["locations"] == before["locations"]
        assert ok(client.get(route)) == before
    assert client.get(route + "/download").content == original
    assert state(client)["tasks"] == legacy_state["tasks"]
    assert ok(client.get("/api/reviews/" + card["id"]))["quote"] == quote
    with connect(app.state.db, write=True) as db:
        db.execute("UPDATE materials SET body='历史版本' WHERE id=?", (fid,))
    assert client.post(route + "/locations").status_code == 409
    retained = ok(client.get(route))
    assert retained["body"] == "历史版本" and retained["locations"] == []


def test_single_plan_respects_other_reservations_and_rejects_stale_draft(client, app):
    a = plan(client, "微积分", minutes=60, days=0)
    b = plan(client, "数理逻辑", minutes=70, days=0)
    user = state(client)["user"]["id"]
    pre_limit = preview(client, b)
    with connect(app.state.db, write=True) as db:
        db.execute("INSERT INTO study_limits VALUES (?,?)", (user, 90))
    assert apply(client, b, pre_limit).status_code == 409
    before = preview(client, b)
    ok(apply(client, a, preview(client, a)))
    assert apply(client, b, before).status_code == 409
    after = preview(client, b)
    assert sum(t["minutes"] for t in after["tasks"]) == 30
    assert "全科" in after["warnings"][0]
    ok(apply(client, b, after))
    result = state(client)
    assert result["daily_limit"] == sum(t["minutes"] for t in result["tasks"]) == 90
    task = next(t for t in result["tasks"] if t["plan_id"] == b)
    ok(client.patch("/api/tasks/" + task["id"], json={"done": True}))
    assert client.post(f"/api/plans/{b}/preview", json={}).status_code == 422
    with TestClient(app, headers=HEADERS) as other:
        assert state(other)["daily_limit"] is None


def test_original_reads_are_bounded_private_and_support_ranges(client, app):
    content = b"abcdefghi" * 122000
    fid = upload(client, "原件.bin", content)[0]["id"]
    route = f"/api/materials/{fid}/download"
    response = client.get(route)
    assert response.content == content
    assert response.status_code == 200 and response.headers["accept-ranges"] == "bytes"
    assert response.headers["cache-control"] == "no-store"
    for spec, first, end in [
        ("0-0", 0, 1),
        ("1-600000", 1, 600001),
        ("-120", len(content) - 120, len(content)),
        ("1052100-", 1052100, len(content)),
        ("91-9000000", 91, len(content)),
    ]:
        part = client.get(route, headers={"Range": "bytes=" + spec})
        assert part.status_code == 206 and part.content == content[first:end]
        assert part.headers["content-range"] == f"bytes {first}-{end - 1}/{len(content)}"
        assert part.headers["content-length"] == str(end - first)
    for spec in ("bytes=9-7", "bytes=2000000-", "bytes=-0", "bytes=0-2,4-9", "bytes=-"):
        invalid = client.get(route, headers={"Range": spec})
        assert invalid.status_code == 416
        assert invalid.headers["content-range"] == f"bytes */{len(content)}"
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        assert other.get(route, headers={"Range": "bytes=0-9"}).status_code == 404


def test_existing_library_is_indexed_once_and_matches_are_literal(tmp_path):
    # Construct a pre-index database containing both a real upload and a hidden demo.
    path = tmp_path / "studyroom.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(Path("server/schema.sql").read_text(encoding="utf-8"))
    conn.execute("INSERT INTO users(id,name,password) VALUES ('a','A','test')")
    for i, text in enumerate(['📒矩阵的特征向量 "abc" * AND λ %_X OR NOT', "线性代数中的特征向量"]):
        conn.execute(
            """INSERT INTO materials
               (id,user_id,name,size,digest,format,body,status,note,sample,created_at)
               VALUES (?,'a','甲',230,?,'txt',?,'text','',?,0)""",
            (str(i), str(i), text, i),
        )
    conn.commit()
    conn.close()
    for _ in range(2):
        create_app(tmp_path)
        with connect(path) as db:
            for word in ("📒", "📒矩阵", "矩阵", "特征向量", '"aBc"', "* AND", "λ %_X", "OR NOT"):
                assert list(search_materials(db, "a", word)) == ["0"]
            for word in ("线性代数", "abc*", '" OR "', " ", "\0"):
                assert not search_materials(db, "a", word)
    with connect(path, write=True) as db:
        db.execute("UPDATE materials SET body='微积分' WHERE id='0'")
        assert not search_materials(db, "a", "特征向量")
        assert search_materials(db, "a", "微积分") == {"0": "微积分"}
        db.execute("DELETE FROM materials WHERE id='0'")
        assert not search_materials(db, "a", "微积分")


@pytest.mark.parametrize("message", ["no such module: fts5", "no such tokenizer: trigram"])
def test_moving_to_a_sqlite_without_fts_keeps_uploads_working(client, app, message):
    class WithoutFTS(sqlite3.Connection):
        def execute(self, statement, *args, **kwargs):
            if "temp.fts_probe" in statement:
                raise sqlite3.OperationalError(message)
            return super().execute(statement, *args, **kwargs)

    db = sqlite3.connect(app.state.db, factory=WithoutFTS)
    initialize_search(db)
    db.close()
    fid = upload(client, "课程.txt", "查找三角函数的极限")[0]["id"]
    for _ in range(2):
        assert fid in ok(client.post("/api/search", json={"query": "三角函数"}))
        create_app(app.state.db.parent)


def test_shared_ai_json_transport_checks_scope_and_errors(monkeypatch):
    sent = []

    def fake(self, url, headers, json):
        sent.append(json["messages"])
        assert not self.follow_redirects
        content = '{"answer":"ok"}' if len(sent) == 1 else "[1]"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx.Client, "post", fake)
    args = ("deepseek", "test", "only-fake", {"text": "limit"})
    assert planner.chat_json(*args, system="tutor") == {"answer": "ok"}
    assert sent[0][0] == {"role": "system", "content": "tutor"}
    with pytest.raises(HTTPException) as error:
        planner.chat_json(*args, system="tutor")
    assert error.value.status_code == 502 and "only-fake" not in error.value.detail
    with pytest.raises(HTTPException) as error:
        planner.chat_json("deepseek", "bad model", "only-fake", {}, system="tutor")
    assert error.value.status_code == 422 and len(sent) == 2
