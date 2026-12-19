"""Account-scoped self-tests and FSRS scheduling, independent of planner tasks."""

from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fsrs import Card, Rating, Scheduler
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .accounts import current_user
from .db import ZONE, connect, rows, uid

router = APIRouter(prefix="/api")
User = Annotated[str, Depends(current_user)]
scheduler = Scheduler(enable_fuzzing=False)
SCHEDULER_VERSION = "fsrs-" + version("fsrs")
PAGE_SIZE = 20
RequestId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Revision = Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]


class CardContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
    reason: str = Field("", max_length=300)
    subject_id: str | None = Field(None, max_length=64)
    material_id: str | None = Field(None, max_length=64)
    quote: str = Field("", max_length=3000)
    offset: int | None = Field(None, ge=0, le=120000, strict=True)


class NewCard(CardContent):
    request_id: RequestId | None = None


class EditCard(CardContent):
    version: Revision


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Revision
    request_id: RequestId
    rating: int = Field(ge=1, le=4, strict=True)
    response: str = Field("", max_length=4000)
    reason: str | None = Field(None, max_length=300)


class Filters(BaseModel):
    mode: Literal["all", "due", "weak", "sprint"] = "all"
    subject_id: str = Field("", max_length=64)
    query: str = Field("", max_length=100)
    page: int = Field(1, ge=1, le=1000000)


def _now():
    return datetime.now(UTC)


def _counts(db, user_id, now):
    return dict(
        db.execute(
            """SELECT count(*) AS total, coalesce(sum(due_at<=:now), 0) AS due,
                      min(CASE WHEN due_at>:now THEN due_at END) AS next_due
               FROM workspace_reviews WHERE user_id=:user""",
            {"now": now.isoformat(), "user": user_id},
        ).fetchone()
    )


def overview(db, user_id):
    """Schedule one reminder against the server clock, including outside the review page."""
    now = _now()
    counts = _counts(db, user_id, now)
    next_due = counts.pop("next_due")
    delay = (datetime.fromisoformat(next_due) - now) if next_due else None
    return {
        "review_summary": counts,
        "review_due_in_ms": int(delay.total_seconds() * 1000) if delay is not None else None,
    }


def _owned(db, user, card_id):
    card = db.execute(
        "SELECT * FROM workspace_reviews WHERE id=? AND user_id=?", (card_id, user)
    ).fetchone()
    if not card:
        raise HTTPException(404, "找不到这道错题")
    return card


def _check_version(card, expected):
    if card["version"] != expected:
        raise HTTPException(409, "这道题已在其他页面更新，请重新打开后再试")


def _content(db, user, form: CardContent):
    """Resolve exact source text in the owner's workspace using Unicode code points."""
    subject_id, offset = form.subject_id, form.offset
    material = None
    if form.material_id is not None:
        material = db.execute(
            "SELECT subject_id,sample,body FROM workspace_materials WHERE id=? AND user_id=?",
            (form.material_id, user),
        ).fetchone()
        if not material:
            raise HTTPException(404, "找不到来源资料")
        if subject_id is None:
            subject_id = material["subject_id"]
        if form.quote:
            body = material["body"]
            if offset is None:
                offset = body.find(form.quote)
                if offset >= 0 and body.find(form.quote, offset + 1) >= 0:
                    raise HTTPException(422, "原文有多处匹配，请多摘录几字或从资料中选取")
            if offset < 0 or not body.startswith(form.quote, offset):
                raise HTTPException(422, "摘录与原文不符，请重新选取原文")
    if (form.quote and not material) or (not form.quote and offset is not None):
        raise HTTPException(422, "原文定位需要来源资料和对应的摘录")
    sample = material["sample"] if material else 0
    if subject_id is not None:
        subject = db.execute(
            """SELECT p.sample FROM subjects s JOIN workspace_plans p ON p.id=s.plan_id
               WHERE s.id=? AND p.user_id=?""",
            (subject_id, user),
        ).fetchone()
        if not subject:
            raise HTTPException(404, "找不到这个科目")
        if material and (
            material["subject_id"] not in (None, subject_id) or sample != subject["sample"]
        ):
            raise HTTPException(422, "来源资料与科目不匹配，请重新选择")
        sample = subject["sample"]
    return {
        "question": form.question,
        "answer": form.answer,
        "reason": form.reason.strip(),
        "material_id": form.material_id,
        "subject_id": subject_id,
        "sample": sample,
        "quote": form.quote,
        "quote_offset": offset,
    }


@router.post("/reviews")
def create_card(request: Request, user: User, form: NewCard):
    with connect(request.app.state.db, write=True) as db:
        values = _content(db, user, form)
        if form.request_id:
            prior = db.execute(
                "SELECT * FROM workspace_reviews WHERE user_id=? AND create_request=?",
                (user, form.request_id),
            ).fetchone()
            if prior:
                if any(prior[key] != value for key, value in values.items()):
                    raise HTTPException(409, "这次添加已提交，请刷新错题本")
                return {"id": prior["id"]}
        card_id = uid()
        state = Card(card_id=int(card_id, 16), due=_now())
        db.execute(
            """INSERT INTO review_cards(id,user_id,question,answer,reason,subject_id,material_id,
                      sample,quote,quote_offset,state,due_at,create_request)
               VALUES (:id,:user,:question,:answer,:reason,:subject_id,:material_id,
                      :sample,:quote,:quote_offset,:state,:due,:request_id)""",
            dict(
                values,
                id=card_id,
                user=user,
                state=state.to_json(),
                due=state.due.isoformat(),
                request_id=form.request_id,
            ),
        )
        return {"id": card_id}


@router.put("/reviews/{card_id}")
def edit_card(request: Request, user: User, card_id: str, form: EditCard):
    with connect(request.app.state.db, write=True) as db:
        card = _owned(db, user, card_id)
        _check_version(card, form.version)
        values = _content(db, user, form)
        if card["sample"] != values["sample"]:
            raise HTTPException(422, "示例题与个人题不能互相转换，请单独新建")
        db.execute(
            """UPDATE review_cards SET question=:question,answer=:answer,reason=:reason,
                      subject_id=:subject_id,material_id=:material_id,quote=:quote,
                      quote_offset=:quote_offset,version=version+1 WHERE id=:id AND user_id=:user""",
            dict(values, id=card_id, user=user),
        )
        return {"id": card_id}


@router.delete("/reviews/{card_id}")
def delete_card(request: Request, user: User, card_id: str, version: int):
    with connect(request.app.state.db, write=True) as db:
        _check_version(_owned(db, user, card_id), version)
        db.execute("DELETE FROM review_cards WHERE id=? AND user_id=?", (card_id, user))
        return {"ok": True}


def _after_deadline(due_at, deadline):
    return bool(
        deadline and datetime.fromisoformat(due_at).astimezone(ZONE).date().isoformat() > deadline
    )


@router.get("/reviews")
def list_cards(request: Request, user: User, filters: Annotated[Filters, Query()]):
    return search_cards(request, user, filters)


@router.post("/reviews/search")
def search_cards(request: Request, user: User, filters: Filters):
    """The UI sends free text in the body so it stays out of access logs."""
    now = _now()
    today = now.astimezone(ZONE).date()
    with connect(request.app.state.db) as db:
        result = db.execute(
            """WITH matching AS (
                SELECT c.id, c.subject_id, c.plan_id, c.sample, c.deadline, c.due_at, c.version,
                       substr(c.question,1,180) AS question, c.due_at<=:now AS due,
                       (SELECT rating FROM review_events WHERE card_id=c.id
                        ORDER BY version DESC LIMIT 1) AS last_rating
                FROM workspace_reviews c WHERE c.user_id=:user
                AND (:subject='' OR c.subject_id=:subject
                     OR (:subject='unassigned' AND c.subject_id IS NULL))
                AND (:query='' OR instr(lower(c.question),lower(:query))
                     OR instr(lower(c.reason),lower(:query)))
                AND (:mode!='due' OR c.due_at<=:now)
                AND (:mode!='sprint' OR c.deadline BETWEEN :today AND :end)
            )
            SELECT * FROM matching
            WHERE :mode!='weak' OR last_rating IN (1,2)
            ORDER BY due DESC,
                CASE WHEN :mode='sprint' THEN last_rating IN (1,2) END DESC,
                CASE WHEN :mode='sprint' THEN deadline END, due_at, id
            LIMIT :limit OFFSET :skip""",
            {
                "user": user,
                "mode": filters.mode,
                "subject": filters.subject_id,
                "query": filters.query.strip(),
                "now": now.isoformat(),
                "today": today.isoformat(),
                "end": (today + timedelta(days=7)).isoformat(),
                "limit": PAGE_SIZE + 1,
                "skip": (filters.page - 1) * PAGE_SIZE,
            },
        ).fetchall()
        counts = _counts(db, user, now)
    items = [
        dict(
            row,
            due=bool(row["due"]),
            after_deadline=_after_deadline(row["due_at"], row["deadline"]),
        )
        for row in result[:PAGE_SIZE]
    ]
    return {
        "items": items,
        "has_more": len(result) > PAGE_SIZE,
        "now": now.isoformat(),
        **counts,
    }


@router.get("/reviews/{card_id}")
def get_card(request: Request, user: User, card_id: str):
    with connect(request.app.state.db) as db:
        card = _owned(db, user, card_id)
        history = rows(
            db,
            """SELECT reviewed_at,rating,response,reason,due_at FROM review_events
               WHERE card_id=? ORDER BY version DESC LIMIT 10""",
            card_id,
        )
        return {
            **{
                key: card[key]
                for key in (
                    "id",
                    "subject_id",
                    "plan_id",
                    "sample",
                    "material_id",
                    "deadline",
                    "question",
                    "answer",
                    "reason",
                    "quote",
                    "due_at",
                    "version",
                )
            },
            "offset": card["quote_offset"],
            "due": card["due_at"] <= _now().isoformat(),
            "history": history,
        }


@router.post("/reviews/{card_id}/rate")
def rate_card(request: Request, user: User, card_id: str, form: Attempt):
    # BEGIN IMMEDIATE serializes the version check, log append and state transition.
    with connect(request.app.state.db, write=True) as db:
        card = _owned(db, user, card_id)
        event = db.execute(
            "SELECT * FROM review_events WHERE card_id=? AND request_id=?",
            (card_id, form.request_id),
        ).fetchone()
        response = form.response.strip()
        if event:
            if (
                event["version"] != form.version
                or event["rating"] != form.rating
                or event["response"] != response
                or (form.reason is not None and event["reason"] != form.reason.strip())
            ):
                raise HTTPException(409, "这次评分已经提交，请重新打开错题")
            due = event["due_at"]
        else:
            _check_version(card, form.version)
            reason = card["reason"] if form.reason is None else form.reason.strip()
            now = _now()
            state = Card.from_json(card["state"])
            if state.last_review and now < state.last_review:
                raise HTTPException(409, "当前时间早于上次复习，请检查系统时间")
            updated, log = scheduler.review_card(state, Rating(form.rating), review_datetime=now)
            due = updated.due.isoformat()
            db.execute(
                """INSERT INTO review_events(card_id,request_id,version,reviewed_at,rating,
                          response,reason,due_at,scheduler) VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    card_id,
                    form.request_id,
                    form.version,
                    log.review_datetime.isoformat(),
                    int(log.rating),
                    response,
                    reason,
                    due,
                    SCHEDULER_VERSION,
                ),
            )
            db.execute(
                """UPDATE review_cards SET state=?,due_at=?,reason=?,version=version+1
                   WHERE id=? AND user_id=?""",
                (updated.to_json(), due, reason, card_id, user),
            )
        return {"due_at": due, "after_deadline": _after_deadline(due, card["deadline"])}
