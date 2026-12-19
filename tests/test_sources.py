import io
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
from conftest import HEADERS, apply, form, ok, plan, preview, state, upload
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from server import extract, sources
from server.db import connect, initialize

BATCH = "/api/materials/batch-classify"


def scan(pages):
    buf = io.BytesIO()
    images = [Image.new("RGB", (40, 55), (255, 250, i)) for i in range(pages)]
    images[0].save(buf, format="PDF", save_all=True, append_images=images[1:])
    return buf.getvalue()


def deck(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for path, content in parts.items():
            archive.writestr("ppt/" + path, content)
    return buf.getvalue()


def move(client, ids, target=None, automatic=False):
    return client.post(
        BATCH, json={"material_ids": ids, "subject_id": target, "automatic": automatic}
    )


def catalog(client):
    return {m["id"]: m for m in state(client)["materials"]}


def test_pdf_sources_clean_unicode_skip_blank_and_delete(client, app, monkeypatch):
    # The first and last pages repeat a quote. Offsets count 🧮 as one character.
    answers = iter([" \r\n🧮矩阵\r\n\r\n\r\n运算\x0c例题 ", "", "\t矩阵\r\n "])
    monkeypatch.setattr(extract, "_ocr", lambda _: next(answers))
    content = scan(3)
    fid = upload(client, "讲义.pdf", content)[0]["id"]
    result = ok(client.get("/api/materials/" + fid))
    first = "🧮矩阵\n\n运算 例题"
    assert result["body"] == first + "\n\n矩阵"
    assert result["locations"] == [
        {"start": 0, "end": len(first), "label": "第 1 页", "page": 1},
        {"start": len(first) + 2, "end": len(first) + 4, "label": "第 3 页", "page": 3},
    ]
    assert "locations" not in catalog(client)[fid]
    monkeypatch.setattr(extract, "_ocr", lambda _: "其他内容")
    assert upload(client, "副本.pdf", content)[0]["duplicate"]
    assert ok(client.get("/api/materials/" + fid)) == result
    with TestClient(app, headers=HEADERS) as other:
        state(other)
        assert other.get("/api/materials/" + fid).status_code == 404
        another = upload(other, "讲义.pdf", content)[0]["id"]
        assert another != fid
    ok(client.delete("/api/materials/" + fid))
    with connect(app.state.db) as db:
        assert not sources.locations(db, fid)
        assert len(sources.locations(db, another)) == 3


def test_pdf_clips_last_location_and_limits_ocr(monkeypatch):
    pages = iter(["甲" * (extract.MAX_BODY - 5), "🧮矩阵求逆"])
    monkeypatch.setattr(extract, "_ocr", lambda _: next(pages))
    doc = extract.extract("扫描.pdf", scan(2))
    last = doc.locations[-1]
    assert len(doc.body) == last.end == extract.MAX_BODY
    assert doc.body[last.start : last.end] == "🧮矩阵"
    assert last.page == 2 and "仅保留" in doc.note
    monkeypatch.setattr(extract, "_ocr", lambda _: "方程")
    limited = extract.extract("长扫描.pdf", scan(10))
    assert [s.page for s in limited.locations] == list(range(1, 9))
    assert "跳过 2 页" in limited.note


def test_native_pdf_survives_ocr_failure_and_body_change(client, app, monkeypatch):
    # Use real text pages around a scan that cannot be recognized.
    original = Path(__file__).resolve().parents[1] / "server/examples/高等数学期末复习重点.pdf"
    buf = io.BytesIO()
    source = pdfium.PdfDocument(original)
    mixed = pdfium.PdfDocument.new()
    try:
        mixed.import_pages(source, pages=[0])
        mixed.new_page(100, 100).close()
        mixed.import_pages(source, pages=[0])
        mixed.save(buf)
    finally:
        mixed.close()
        source.close()

    def unavailable(_):
        raise RuntimeError("OCR unavailable")

    monkeypatch.setattr(extract, "_ocr", unavailable)
    fid = upload(client, "混合讲义.pdf", buf.getvalue())[0]["id"]
    result = ok(client.get("/api/materials/" + fid))
    spans = result["locations"]
    assert [s["page"] for s in spans] == [1, 3]
    assert all("Calculus" in result["body"][s["start"] : s["end"]] for s in spans)
    assert "1 页 OCR 失败" in catalog(client)[fid]["note"]
    with connect(app.state.db, write=True) as db:
        db.execute("UPDATE materials SET body=? WHERE id=?", ("新版正文", fid))
    assert ok(client.get("/api/materials/" + fid))["locations"] == []


def test_pptx_resolves_order_notes_and_image_only_slide(client, monkeypatch):
    picture = io.BytesIO()
    Image.new("RGB", (450, 350), "white").save(picture, "PNG")
    long_text = "行列式" * 30
    data = deck(
        {
            "presentation.xml": """<presentation xmlns:r="urn:rel"><sldIdLst>
                <sldId id="321" r:id="first"/><sldId id="333" r:id="missing"/>
                <sldId id="257" r:id="third"/></sldIdLst></presentation>""",
            "_rels/presentation.xml.rels": """<Relationships>
                <Relationship Id="third" Target="/ppt/slides/slide2.xml"/>
                <Relationship Id="first" Target="slides/slide9.xml"/>
                <Relationship Id="missing" Target="slides/slide4.xml" TargetMode="External"/>
                </Relationships>""",
            "slides/slide2.xml": "<sld><p><t>图例</t></p></sld>",
            "slides/slide4.xml": "<sld><p><t>无法确定的段落</t></p></sld>",
            "slides/slide9.xml": f"<sld><p><t>🧮{long_text}</t></p></sld>",
            "slides/_rels/slide9.xml.rels": """<Relationships>
                <Relationship Id="notes" Target="../notesSlides/notesSlide6.xml"/>
                </Relationships>""",
            "slides/_rels/slide2.xml.rels": """<Relationships>
                <Relationship Id="picture" Target="../media/image8.png"/>
                </Relationships>""",
            "notesSlides/notesSlide6.xml": "<notes><p><t>课后练习</t></p></notes>",
            "media/image8.png": picture.getvalue(),
        }
    )
    monkeypatch.setattr(extract, "_ocr", lambda _: " 图中矩阵\r\n")
    fid = upload(client, "课件.pptx", data)[0]["id"]
    result = ok(client.get("/api/materials/" + fid))
    body = result["body"]
    assert body.endswith("无法确定的段落")
    spans = result["locations"]
    assert [(s["label"], body[s["start"] : s["end"]]) for s in spans] == [
        ("第 1 张幻灯片", "🧮" + long_text),
        ("第 1 张幻灯片 · 备注", "课后练习"),
        ("第 3 张幻灯片", "图例"),
        ("第 3 张幻灯片 · 图片", "图中矩阵"),
    ]
    assert all(s["page"] is None for s in spans)


def test_missing_presentation_order_and_old_materials_keep_text_only(client, app):
    data = deck(
        {
            "presentation.xml": "<broken",
            "slides/slide8.xml": "<sld><p><t>绪论</t></p><p><t>小结</t></p></sld>",
        }
    )
    fid = upload(client, "老课件.pptx", data)[0]["id"]
    initialize(app.state.db.parent)
    result = ok(client.get("/api/materials/" + fid))
    assert result["body"] == "绪论\n小结"
    assert result["locations"] == []


def test_shared_slide_image_does_not_invent_an_owner(monkeypatch):
    image = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(image, "PNG")
    rels = '<Relationships><Relationship Id="i" Target="../media/a.png"/></Relationships>'
    data = deck(
        {
            "presentation.xml": """<presentation xmlns:r="urn:rel"><sldIdLst>
                <sldId r:id="a"/><sldId r:id="b"/></sldIdLst></presentation>""",
            "_rels/presentation.xml.rels": """<Relationships>
                <Relationship Id="a" Target="slides/intro.xml"/>
                <Relationship Id="b" Target="slides/end.xml"/></Relationships>""",
            "slides/intro.xml": "<sld><p><t>开篇</t></p></sld>",
            "slides/end.xml": "<sld><p><t>小结</t></p></sld>",
            "slides/_rels/intro.xml.rels": rels,
            "slides/_rels/end.xml.rels": rels,
            "media/a.png": image.getvalue(),
        }
    )
    monkeypatch.setattr(extract, "_ocr", lambda _: "共享图例")
    result = extract.extract("课件.pptx", data)
    assert result.body == "开篇\n小结\n共享图例"
    assert [result.body[s.start : s.end] for s in result.locations] == ["开篇", "小结"]


def test_batch_respects_manual_inbox_and_restore(client):
    pid = plan(client, "数据结构", "线性代数")
    target, automatic = [s["id"] for s in state(client)["plans"][0]["subjects"]]
    ids = [upload(client, "笔记.txt", body)[0]["id"] for body in ("行列式", "特征向量")]
    assert ok(move(client, ids, target))["updated"] == 2
    ok(move(client, ids[:1]))
    ok(client.post("/api/materials/rematch"))
    files = catalog(client)
    assert files[ids[0]]["manual"] == 2 and files[ids[0]]["subject_id"] is None
    assert files[ids[1]]["manual"] == 1 and files[ids[1]]["subject_id"] == target
    ok(client.put("/api/plans/" + pid, json=form("线性代数")))
    files = catalog(client)
    assert files[ids[0]]["manual"] == 2
    assert not files[ids[1]]["manual"] and files[ids[1]]["subject_id"] == automatic
    ok(move(client, ids, automatic=True))
    assert all(m["manual"] == 0 and m["subject_id"] == automatic for m in catalog(client).values())


def test_restoring_same_subject_preserves_task_links(client):
    pid = plan(client, "数据结构")
    fid = upload(client, "笔记.txt", "二叉树的遍历")[0]["id"]
    sid = catalog(client)[fid]["subject_id"]
    ok(move(client, [fid], sid))
    ok(apply(client, pid, preview(client, pid)))
    tasks = state(client)["tasks"]
    assert any(t["material_id"] == fid for t in tasks)
    ok(move(client, [fid], automatic=True))
    assert state(client)["tasks"] == tasks


def test_batch_rejects_foreign_or_demo_without_partial_update(guest, app):
    sample = state(guest)["materials"][0]
    plan(guest, "地域文化")
    sid = next(p for p in state(guest)["plans"] if not p["sample"])["subjects"][0]["id"]
    fid = upload(guest, "第一讲.txt", "古城建筑演变与江南园林设计传统")[0]["id"]
    other_text = "古城建筑演变与江南园林设计、装饰图案"
    related = upload(guest, "第二讲.txt", other_text)[0]["id"]
    before = catalog(guest)
    with TestClient(app, headers=HEADERS) as other:
        assert move(other, [fid], sid).status_code == 401
        state(other)
        plan(other, "地域文化")
        foreign = state(other)["plans"][0]["subjects"][0]["id"]
        other_id = upload(other, "第二讲.txt", other_text)[0]["id"]
        assert move(guest, [fid, other_id], sid).status_code == 404
        assert move(guest, [fid], foreign).status_code == 404
        assert move(guest, [fid, sample["id"]], sid).status_code == 404
        assert move(guest, [fid], sample["subject_id"]).status_code == 404
        assert catalog(guest) == before
        ok(move(guest, [fid], sid))
        assert "相似" in catalog(guest)[related]["reason"]
        assert catalog(other)[other_id]["subject_id"] is None


def test_invalid_batch_and_rollback(client, monkeypatch):
    plan(client, "数据结构")
    fid = upload(client, "笔记.txt", "二叉树的遍历")[0]["id"]
    before = catalog(client)
    sid = before[fid]["subject_id"]
    for ids in ([], [fid, fid], [str(i) for i in range(501)]):
        assert move(client, ids).status_code == 422
    assert move(client, [fid], sid, automatic=True).status_code == 422
    assert move(client, [fid, "不存在"], sid).status_code == 404

    def fail(db, user):
        raise HTTPException(409, "中止重新归类")

    monkeypatch.setattr(sources, "reclassify", fail)
    assert move(client, [fid]).status_code == 409
    assert catalog(client) == before


def test_batch_handles_full_quota_and_stale_tab(client):
    ids = []
    for start in range(0, 500, 30):
        files = [
            ("file", (f"note-{i}.txt", f"课堂摘录 {i}".encode()))
            for i in range(start, min(start + 30, 500))
        ]
        batch = ok(client.post("/api/materials", files=files))
        ids.extend(item["id"] for item in batch["files"])
    stale = client.post(
        BATCH,
        json={"material_ids": ids, "subject_id": None},
        headers={"X-Studyroom-User": "another-user"},
    )
    assert stale.status_code == 409
    assert not any(item["manual"] for item in catalog(client).values())
    assert ok(move(client, ids))["updated"] == 500
    assert all(item["manual"] == 2 for item in catalog(client).values())
