import hashlib
import io
import zipfile
from urllib.parse import unquote

import pytest
from conftest import HEADERS, apply, form, ok, plan, preview, state, upload
from fastapi.testclient import TestClient

from server import library, planner
from server.api import create_app
from server.db import connect


def test_separate_by_default(client):
    data = form("大学英语", "高等数学", "数据结构", title="")
    del data["combine"]
    result = ok(client.post("/api/plans", json=data))
    plans = state(client)["plans"]
    assert len(result["ids"]) == len(plans) == 3
    assert {p["title"] for p in plans} == set(data["subjects"])
    assert all(p["daily_minutes"] == 90 and len(p["subjects"]) == 1 for p in plans)


def test_split_preserves_materials_and_progress(client, app):
    pid = plan(client, "大学英语", "高等数学", "数据结构")
    upload(client, "数据结构.txt", "二叉树与链表")
    ok(apply(client, pid, preview(client, pid)))
    before = state(client)
    tid = before["tasks"][0]["id"]
    ok(client.patch("/api/tasks/" + tid, json={"done": True}))
    route = "/api/plans/" + pid + "/split"
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        assert other.post(route).status_code == 404
    assert len(ok(client.post(route))["ids"]) == 3
    after = state(client)
    owners = {p["subjects"][0]["id"]: p["id"] for p in after["plans"]}
    assert len(owners) == 3
    for key in ("tasks", "materials"):
        assert {x["id"] for x in before[key]} == {x["id"] for x in after[key]}
        assert all(x["plan_id"] == owners[x["subject_id"]] for x in after[key])
    assert after["tasks"][0]["done"]
    assert client.post(route).status_code == 409


def test_examples_are_opt_in_and_guest_only(client):
    empty = state(client)
    assert not any(empty[k] for k in ("plans", "materials", "tasks"))
    ok(client.post("/api/examples"))
    demo = state(client)
    ok(client.post("/api/examples"))
    assert state(client) == demo
    ok(client.delete("/api/examples"))
    assert state(client) == empty
    plan(client, "生理学")
    assert client.post("/api/examples").status_code == 409
    ok(client.post("/api/auth/register", json={"name": "小新", "password": "test-pass"}))
    assert client.post("/api/examples").status_code == 403
    assert client.delete("/api/examples").status_code == 403


def test_demo_progress_never_follows_a_customized_plan(guest):
    pid = state(guest)["plans"][0]["id"]
    ok(guest.put("/api/plans/" + pid, json=form("高等数学")))
    ok(guest.post("/api/auth/register", json={"name": "夏同学", "password": "test-pass"}))
    personal = state(guest)
    assert [p["id"] for p in personal["plans"]] == [pid]
    assert not personal["tasks"] and not personal["materials"]
    assert not personal["plans"][0]["source"]


def test_guest_registration_keeps_own_work_only(guest, app):
    initial = state(guest)
    assert len(initial["plans"]) == 3
    assert len(initial["materials"]) == 9
    assert initial["tasks"]
    file = upload(guest, "新笔记.txt", "二叉树遍历和链表反转")[0]
    assert state(guest)["materials"][0]["plan_id"] is None
    pid = plan(guest, "高数")
    actual = upload(guest, "test.md", "高等数学：积分与极限")[0]
    assert state(guest)["materials"][0]["plan_id"] == pid
    credentials = {"name": "学生甲", "password": "temporary-password-88"}
    old_cookie = guest.cookies.get("studyroom_guest")
    # A stale client sending the retired opt-in must not import any demo data.
    ok(guest.post("/api/auth/register", json={**credentials, "keep_examples": True}))
    saved = state(guest)
    assert not saved["user"]["guest"]
    assert saved["user"]["id"] == initial["user"]["id"]
    assert {f["id"] for f in saved["materials"]} == {file["id"], actual["id"]}
    assert [p["id"] for p in saved["plans"]] == [pid]
    assert not saved["tasks"]
    assert saved["materials"][1]["subject_id"] is None
    member_cookie = guest.cookies.get("studyroom_member")
    with connect(app.state.db) as db:
        row = db.execute("SELECT password FROM users WHERE id=?", (saved["user"]["id"],)).fetchone()
        assert row[0].startswith("$argon2id$")
        assert credentials["password"] not in row[0]
        entry = db.execute(
            "SELECT hash FROM sessions WHERE user_id=?", (saved["user"]["id"],)
        ).fetchone()
        assert entry[0] == hashlib.sha256(member_cookie.encode()).hexdigest()
    with TestClient(app, headers=HEADERS) as other:
        other.cookies.set("studyroom_guest", old_cookie)
        assert other.get("/api/materials/" + file["id"]).status_code == 401
        assert state(other)["user"]["id"] != saved["user"]["id"]
        assert other.post("/api/auth/register", json=credentials).status_code == 409
    ok(guest.post("/api/auth/logout"))
    assert state(guest)["user"]["guest"]
    with TestClient(app, headers=HEADERS) as revoked:
        revoked.cookies.set("studyroom_member", member_cookie)
        assert revoked.get("/api/materials/" + file["id"]).status_code == 401
    bad = guest.post("/api/auth/login", json={**credentials, "password": "incorrect-password"})
    assert bad.status_code == 401 and "incorrect-password" not in bad.text
    ok(guest.post("/api/auth/login", json=credentials))
    assert state(guest) == saved


def test_existing_member_with_demos_keeps_only_personal_work(client, app, tmp_path):
    credentials = {"name": "老用户", "password": "test-pass"}
    ok(client.post("/api/auth/register", json=credentials))
    pid = plan(client, "高等数学", title="高等数学")
    upload(client, "笔记.txt", "偏导数与定积分")
    ok(apply(client, pid, preview(client, pid)))
    task = state(client)["tasks"][0]
    ok(client.patch("/api/tasks/" + task["id"], json={"done": True}))
    original = state(client)
    uid = original["user"]["id"]
    fid = upload(client, "自制讲义.txt", "微积分与高等数学")[0]["id"]
    # Simulate an installation upgraded while a member still has an active session.
    with connect(app.state.db, write=True) as db:
        library.seed(db, uid)
        demo = db.execute("SELECT id,subject_id FROM materials WHERE sample=1 LIMIT 1").fetchone()
        old_plan, old_task = db.execute(
            "SELECT plan_id,id FROM tasks WHERE material_id=? LIMIT 1", (demo["id"],)
        ).fetchone()
        db.execute(
            "UPDATE materials SET subject_id=?,manual=1 WHERE id=?", (demo["subject_id"], fid)
        )
    create_app(tmp_path)
    personal = state(client)
    assert [p["id"] for p in personal["plans"]] == [pid]
    assert personal["tasks"] == original["tasks"]
    assert len(personal["materials"]) == 2
    assert all(m["plan_id"] == pid and not m["sample"] for m in personal["materials"])
    assert not personal["materials"][0]["manual"]
    create_app(tmp_path)
    assert state(client) == personal
    ok(client.post("/api/auth/logout"))
    ok(client.post("/api/auth/login", json=credentials))
    assert state(client) == personal
    old = "/api/materials/" + demo["id"]
    assert client.get(old).status_code == 404
    assert client.get(old + "/download").status_code == 404
    assert client.patch(old, json={"subject_id": None}).status_code == 404
    assert client.delete(old).status_code == 404
    assert (
        client.patch("/api/materials/" + fid, json={"subject_id": demo["subject_id"]}).status_code
        == 404
    )
    assert client.patch("/api/tasks/" + old_task, json={"done": True}).status_code == 404
    assert client.post("/api/plans/" + old_plan + "/preview", json={}).status_code == 404
    assert client.delete("/api/plans/" + old_plan).status_code == 404
    assert not ok(client.post("/api/search", json={"query": "Calculus"}))
    with connect(app.state.db) as db:
        assert db.execute("SELECT count(*) FROM materials WHERE sample=1").fetchone()[0] == 9
        snapshot = planner.snapshot(db, uid, pid)
        assert {m["id"] for m in snapshot["files"]} == {m["id"] for m in personal["materials"]}
    sample = library.example_file("高等数学期末复习重点.pdf")
    own = upload(client, "我的讲义.pdf", sample.data)[0]
    assert not own["duplicate"] and len(state(client)["materials"]) == 3
    assert upload(client, "副本.pdf", sample.data)[0]["duplicate"]
    assert client.get("/api/materials/" + own["id"] + "/download").content == sample.data


def test_every_resource_is_scoped_to_its_owner(client, app):
    pid = plan(client, "数据结构")
    fid = upload(client, "笔记.md", "二叉树的遍历")[0]["id"]
    draft = preview(client, pid)
    ok(apply(client, pid, draft))
    first = state(client)
    task = first["tasks"][0]
    draft = preview(client, pid)
    with TestClient(app, headers=HEADERS) as other:
        assert other.get("/api/materials/" + fid).status_code == 401
        state(other)
        plan(other, "数据结构")
        second = state(other)
        foreign = second["plans"][0]["subjects"][0]["id"]
        assert first["user"]["id"] != second["user"]["id"]
        assert other.get("/api/materials/" + fid).status_code == 404
        assert other.get("/api/materials/" + fid + "/download").status_code == 404
        assert other.delete("/api/materials/" + fid).status_code == 404
        assert other.patch("/api/materials/" + fid, json={"subject_id": foreign}).status_code == 404
        assert (
            client.patch("/api/materials/" + fid, json={"subject_id": foreign}).status_code == 404
        )
        assert other.put("/api/plans/" + pid, json=form("数学")).status_code == 404
        assert other.post("/api/plans/" + pid + "/preview", json={}).status_code == 404
        assert apply(other, pid, draft).status_code == 404
        assert other.patch("/api/tasks/" + task["id"], json={"done": True}).status_code == 404
        assert other.delete("/api/plans/" + pid).status_code == 404
        assert state(client) == first
        assert state(other) == second
        # Identical hashes deduplicate only within the same user.
        assert not upload(other, "test.md", "二叉树的遍历")[0]["duplicate"]


def test_same_origin_and_stale_tabs(client, app):
    assert TestClient(app).post("/api/bootstrap").status_code == 403
    assert (
        client.delete("/api/examples", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    )
    stale = {"X-Studyroom-User": "different-session"}
    assert client.post("/api/plans", headers=stale, json=form("英语")).status_code == 409
    invalid = client.post("/api/auth/register", json={"name": "A", "password": "a" * 500})
    assert invalid.status_code == 422 and "a" * 12 not in invalid.text
    assert client.post("/api/bootstrap").headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "payload",
    [
        form(),
        form(" "),
        form("A", "a"),
        form("数学", days=-1),
        form("英语", days=366),
        form("日语", minutes=0),
        form("汉语", minutes=481),
        {**form("文学"), "color": "missing"},
    ],
)
def test_plan_validation(client, payload):
    assert client.post("/api/plans", json=payload).status_code == 422
    assert not state(client)["plans"]


def test_earlier_upload_reclassified_on_create_update_delete(client):
    fid = upload(client, "期末.txt", "二叉树和哈希表的时间复杂度")[0]["id"]
    assert state(client)["materials"][0]["subject_id"] is None
    pid = plan(client, "高等数学", "数据结构")
    data = state(client)
    hit = data["materials"][0]
    assert hit["plan_id"] == pid and hit["subject_id"] == data["plans"][0]["subjects"][1]["id"]
    assert "二叉树" in hit["reason"]
    ok(
        client.patch(
            "/api/materials/" + fid, json={"subject_id": data["plans"][0]["subjects"][0]["id"]}
        )
    )
    ok(client.post("/api/materials/rematch"))
    assert state(client)["materials"][0]["manual"]
    ok(client.patch("/api/materials/" + fid, json={"subject_id": None, "automatic": True}))
    assert state(client)["materials"][0]["subject_id"] == hit["subject_id"]
    ok(client.patch("/api/materials/" + fid, json={"subject_id": hit["subject_id"]}))
    ok(client.put("/api/plans/" + pid, json=form("线性代数")))
    file = state(client)["materials"][0]
    assert file["subject_id"] is None and not file["manual"]
    ok(client.put("/api/plans/" + pid, json=form("数据结构")))
    assert state(client)["materials"][0]["plan_id"] == pid
    ok(client.delete("/api/plans/" + pid))
    assert state(client)["materials"][0]["plan_id"] is None
    assert (
        client.get("/api/materials/" + fid + "/download").content.decode()
        == "二叉树和哈希表的时间复杂度"
    )
    ok(client.delete("/api/materials/" + fid))
    assert client.get("/api/materials/" + fid + "/download").status_code == 404


def test_learning_from_correction_is_private(client, app):
    plan(client, "地方文化专题")
    first = upload(client, "讲义01.txt", "古城建筑演变与江南园林设计传统")[0]["id"]
    upload(client, "第二讲.txt", "古城建筑演变与江南园林设计、装饰图案")
    info = state(client)
    assert all(not f["subject_id"] for f in info["materials"])
    sid = info["plans"][0]["subjects"][0]["id"]
    ok(client.patch("/api/materials/" + first, json={"subject_id": sid}))
    second = state(client)["materials"][0]
    assert second["subject_id"] == sid and "相似" in second["reason"]
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        plan(other, "地方文化专题")
        upload(other, "第二讲.txt", "古城建筑演变与江南园林设计、装饰图案")
        assert state(other)["materials"][0]["subject_id"] is None


def test_zip_duplicate_filename_only_and_download(client):
    pid = plan(client, "高等数学")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("讲义/资料.txt", "高数：导数和极限")
        z.writestr("另一目录/资料.txt", "高数：导数和极限")
        z.writestr("录音/高等数学.mp3", b"audio")
        z.writestr("__MACOSX/._ignored", b"unused")
    results = upload(client, "课程资料.zip", buf.getvalue())
    assert len(results) == 3
    assert results[1]["duplicate"]
    files = state(client)["materials"]
    assert len(files) == 2 and all(f["plan_id"] == pid for f in files)
    assert files[0]["status"] == "filename" and not files[0]["chars"]
    download = client.get("/api/materials/" + files[0]["id"] + "/download")
    assert download.content == b"audio"
    assert "高等数学.mp3" in unquote(download.headers["content-disposition"])
    assert download.headers["content-type"] == "application/octet-stream"
    assert not any("body" in f for f in files)


def test_failed_and_unsupported_uploads(client):
    assert client.post("/api/materials", files={"file": ("empty.pdf", b"")}).status_code == 422
    assert client.post("/api/materials", files={"file": ("bad.zip", b"oops")}).status_code == 422
    upload(client, "破损文件.pdf", b"invalid")
    file = state(client)["materials"][0]
    assert file["status"] == "filename"
    assert file["chars"] == 0 and not file["plan_id"]
    assert client.get("/api/materials/" + file["id"] + "/download").content == b"invalid"


def test_one_batch_handles_several_courses_and_duplicates(client):
    plan(client, "高等数学", "线性代数")
    items = [
        ("file", (name, body.encode()))
        for name, body in [
            ("第一讲.txt", "洛必达法则和定积分"),
            ("第二讲.md", "线性方程组与矩阵特征值"),
            ("重复.txt", "洛必达法则和定积分"),
        ]
    ]
    result = ok(client.post("/api/materials", files=items))
    assert result["matched"] == 2 and result["files"][-1]["duplicate"]
    files = state(client)["materials"]
    assert len(files) == 2 and len({f["subject_id"] for f in files}) == 2
    assert client.post("/api/materials", files=items * 11).status_code == 422


def test_search_chapters_and_grounded_schedule(client, app):
    pid = plan(client, "线性代数")
    body = "第一章 矩阵运算\n学习矩阵与行列式。\n第二章 特征值\n概念和例题\n## 方程组\n线性方程组"
    fid = upload(client, "讲义.md", body)[0]["id"]
    hits = ok(client.post("/api/search", json={"query": "行列式"}))
    assert list(hits) == [fid] and "行列式" in hits[fid]
    assert not ok(client.post("/api/search", json={"query": "%"}))
    data = ok(client.get("/api/materials/" + fid))
    assert data["body"] == body
    assert data["chapters"] == ["第一章 矩阵运算", "第二章 特征值", "方程组"]
    assert {"矩阵", "行列式", "特征值"}.issubset(data["concepts"])
    tasks = preview(client, pid)["tasks"]
    assert [t["title"] for t in tasks[:3]] == ["梳理 · " + s for s in data["chapters"]]
    assert all(t["material_id"] == fid for t in tasks)
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        assert not ok(other.post("/api/search", json={"query": "矩阵运算"}))
