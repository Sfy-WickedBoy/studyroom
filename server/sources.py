"""Original document locations and whole-batch corrections for one workspace."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .accounts import current_user
from .classify import reclassify
from .db import connect, owned_subjects, rows, today
from .extract import extract
from .library import insert_locations

router = APIRouter(prefix="/api")


def locations(db, file_id: str) -> list[dict]:
    """Read spans only after the caller verified access to the parent material."""
    return rows(
        db,
        """SELECT start, end, label, page FROM material_locations
           WHERE material_id=? ORDER BY start""",
        file_id,
    )


@router.post("/materials/{file_id}/locations")
def backfill_locations(request: Request, user: Annotated[str, Depends(current_user)], file_id: str):
    """Add page boundaries to a legacy upload without rewriting the text used by old quotes."""
    path = request.app.state.db
    query = """SELECT name, format, digest, body FROM workspace_materials
               WHERE id=? AND user_id=? AND sample=0"""
    with connect(path) as db:
        old = db.execute(query, (file_id, user)).fetchone()
        if not old:
            raise HTTPException(404, "找不到这份资料")
        if old["format"] not in ("pdf", "pptx", "pptm") or not old["body"]:
            raise HTTPException(422, "仅可为有正文的 PDF 或演示文稿补齐出处")
        if existing := locations(db, file_id):
            return {"locations": existing}
        original = db.execute(
            "SELECT content FROM originals WHERE material_id=?", (file_id,)
        ).fetchone()
        if not original:
            raise HTTPException(404, "找不到这份资料的原件")

    # OCR can be slow. Only write after checking that the same upload is still visible.
    text = extract(old["name"], original["content"])
    if not text.locations or text.body != old["body"]:
        raise HTTPException(409, "无法将原件页码与已有正文准确对应，已保留原文和摘录")
    with connect(path, write=True) as db:
        if db.execute(query, (file_id, user)).fetchone() != old:
            raise HTTPException(409, "这份资料已变化，请重新打开后再试")
        if not locations(db, file_id):
            insert_locations(db, file_id, text)
        return {"locations": locations(db, file_id)}


class BatchMove(BaseModel):
    material_ids: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        min_length=1, max_length=500
    )
    subject_id: str | None = Field(min_length=1, max_length=64)
    automatic: bool = False


@router.post("/materials/batch-classify")
def batch_classify(request: Request, user: Annotated[str, Depends(current_user)], form: BatchMove):
    ids = form.material_ids
    if len(set(ids)) != len(ids) or (form.automatic and form.subject_id is not None):
        raise HTTPException(422, "请检查所选资料和归类方式")
    with connect(request.app.state.db, write=True) as db:
        if form.subject_id and form.subject_id not in {
            s["id"] for s in owned_subjects(db, user) if not s["sample"]
        }:
            raise HTTPException(404, "目标科目不存在")
        placeholders = ",".join("?" for _ in ids)
        count = db.execute(
            f"""SELECT count(*) FROM workspace_materials
                WHERE user_id=? AND sample=0 AND id IN ({placeholders})""",
            (user, *ids),
        ).fetchone()[0]
        if count != len(ids):
            raise HTTPException(404, "部分资料不可用，未更改任何归类")
        if form.automatic:
            # Keep active links until reclassification decides whether to move them.
            # Setting them to NULL first would detach existing tasks even on a no-op.
            db.execute(
                f"""UPDATE materials SET manual=0, reason='',
                    subject_id=CASE WHEN subject_id IN (
                        SELECT s.id FROM subjects s JOIN workspace_plans p ON p.id=s.plan_id
                        WHERE p.user_id=? AND p.sample=0 AND p.deadline>=?
                    ) THEN subject_id END
                    WHERE user_id=? AND sample=0 AND id IN ({placeholders})""",
                (user, today().isoformat(), user, *ids),
            )
        else:
            mode, reason = (1, "手动指定科目") if form.subject_id else (2, "手动移至待归类")
            db.execute(
                f"""UPDATE materials SET subject_id=?, manual=?, reason=?
                    WHERE user_id=? AND sample=0 AND id IN ({placeholders})""",
                (form.subject_id, mode, reason, user, *ids),
            )
        return {"updated": count, "matched": reclassify(db, user)}
