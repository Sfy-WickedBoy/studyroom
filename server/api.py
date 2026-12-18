"""Local Studyroom API and production SPA host."""

import asyncio
import json
import os
import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import accounts, library, planner
from .accounts import current_user
from .classify import compact, reclassify
from .db import ROOT, connect, initialize, owned_plan, owned_subjects, today, uid, workspace
from .extract import MAX_FILE, MIB, ReadError, extension, extract, filename, unpack
from .outline import concepts, sections

User = Annotated[str, Depends(current_user)]


class Credentials(BaseModel):
    name: str = Field(max_length=48)
    password: SecretStr = Field(max_length=256)


class Plan(BaseModel):
    title: str = Field("", max_length=60)
    deadline: date
    daily_minutes: int = Field(90, ge=15, le=480)
    subjects: list[str] = Field(min_length=1, max_length=20)
    color: str = "blue"

    def validate_fields(self):
        self.subjects = [s.strip() for s in self.subjects]
        if any(not compact(s) or len(s) > 32 for s in self.subjects):
            raise HTTPException(422, "请输入有效的科目名，每科不超过 32 个字")
        if len(set(map(compact, self.subjects))) != len(self.subjects):
            raise HTTPException(422, "同一个计划中不能有重复科目")
        self.title = self.title.strip() or (
            self.subjects[0]
            if len(self.subjects) == 1
            else f"{self.subjects[0]}等{len(self.subjects)}科复习"
        )
        if not 0 <= (self.deadline - today()).days <= 365:
            raise HTTPException(422, "截止日期应在今天至未来一年内")
        if self.color not in library.COLORS:
            raise HTTPException(422, "请选择计划颜色")


class NewPlan(Plan):
    combine: bool = False


class Move(BaseModel):
    subject_id: str | None
    automatic: bool = False


class Done(BaseModel):
    done: bool


class TextQuery(BaseModel):
    query: str = Field(min_length=1, max_length=100)


class Generate(BaseModel):
    mode: Literal["local", "ai"] = "local"
    provider: str = Field("", max_length=32)
    model: str = Field("", max_length=120)
    api_key: SecretStr = SecretStr("")


class Apply(BaseModel):
    draft_id: str


def create_app(folder: Path | None = None):
    app = FastAPI(title="Studyroom", docs_url=None, redoc_url=None, openapi_url=None)
    hosted = os.getenv("STUDYROOM_HOSTED") == "1"
    app.state.hosted = hosted
    app.state.db = initialize(folder)
    with connect(app.state.db, write=True) as db:
        library.detach_legacy_uploads(db)
    upload_slot = asyncio.Semaphore(1)
    member_mib = int(os.getenv("STUDYROOM_QUOTA_MIB", "1024"))
    guest_mib = int(os.getenv("STUDYROOM_GUEST_QUOTA_MIB", "100"))
    extra_hosts = [h.strip() for h in os.getenv("STUDYROOM_HOSTS", "").split(",") if h.strip()]
    if hosted and ("*" in extra_hosts or min(member_mib, guest_mib) <= 0):
        raise ValueError("服务器模式需要明确的主机名和正数存储配额")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "localhost",
            "127.0.0.1",
            "[::1]",
            *([] if hosted else ["testserver"]),
            *extra_hosts,
        ],
    )

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if (
                request.headers.get("X-Studyroom") != "1"
                or request.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                return JSONResponse({"detail": "请求来源无效"}, status_code=403)
            limit = MAX_FILE + MIB if request.url.path == "/api/materials" else 64 * 1024
            length = request.headers.get("content-length", "0")
            if (
                not length.isdigit()
                or int(length) > limit
                or request.headers.get("transfer-encoding")
            ):
                return JSONResponse({"detail": "请求过大，单个文件上限为 50 MB"}, status_code=413)
        if hosted and request.method == "POST" and request.url.path == "/api/materials":
            # Bound memory before multipart parsing and OCR on a small, single-worker server.
            if upload_slot.locked():
                return JSONResponse({"detail": "还有资料正在解析，请稍后重试"}, status_code=429)
            if shutil.disk_usage(app.state.db.parent).free < 1024 * MIB:
                return JSONResponse({"detail": "服务器剩余空间不足，请联系管理员"}, status_code=507)
            async with upload_slot:
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        if request.url.path.startswith("/api/") or request.url.path in ("/", "/index.html"):
            response.headers["Cache-Control"] = "no-store"
        elif response.status_code == 200 and (
            request.url.path.startswith("/assets/") or request.url.path == "/study-cat-v1.webp"
        ):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exc):
        # Pydantic's default error JSON may include raw credentials.
        return JSONResponse({"detail": "输入内容格式不正确，请检查后重试"}, status_code=422)

    @app.exception_handler(sqlite3.OperationalError)
    async def storage_error(_request, _exc):
        return JSONResponse({"detail": "存储暂时不可用，请稍后重试或联系管理员"}, status_code=503)

    @app.get("/api/health")
    def health():
        return {"ok": True, "app": "studyroom"}

    @app.post("/api/bootstrap")
    def bootstrap(request: Request, response: Response):
        with connect(app.state.db, write=True) as db:
            user_id = accounts.bootstrap(db, request, response)
            result = workspace(db, user_id)
        result["hosted"] = hosted
        if hosted:
            result["quota_mib"] = guest_mib if result["user"]["guest"] else member_mib
        result["providers"] = [
            {"id": k, "name": v[0], "url": v[1], "model": v[2]}
            for k, v in planner.providers().items()
        ]
        return result

    @app.post("/api/auth/register")
    def register(request: Request, response: Response, user: User, form: Credentials):
        accounts.register(request, response, user, form)
        return {"ok": True}

    @app.post("/api/auth/login")
    def login(request: Request, response: Response, form: Credentials):
        accounts.login(request, response, form)
        return {"ok": True}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response, user: User):
        accounts.logout(request, response)
        return {"ok": True}

    def require_guest(db, user):
        if not db.execute(
            "SELECT 1 FROM users WHERE id=? AND password IS NULL", (user,)
        ).fetchone():
            raise HTTPException(403, "示例仅在访客空间可用")

    @app.post("/api/examples")
    def show_examples(user: User):
        with connect(app.state.db, write=True) as db:
            require_guest(db, user)
            if db.execute(
                """SELECT 1 FROM plans WHERE user_id=? AND sample=0
                   UNION ALL SELECT 1 FROM materials WHERE user_id=? AND sample=0 LIMIT 1""",
                (user, user),
            ).fetchone():
                raise HTTPException(409, "已有个人计划或资料，无法加载示例")
            if not db.execute("SELECT 1 FROM plans WHERE user_id=?", (user,)).fetchone():
                library.seed(db, user)
        return {"ok": True}

    @app.delete("/api/examples")
    def clear_examples(user: User):
        with connect(app.state.db, write=True) as db:
            require_guest(db, user)
            return {"matched": library.remove_examples(db, user)}

    @app.post("/api/plans")
    def create_plan(user: User, form: NewPlan):
        prefix = form.title.strip()
        form.validate_fields()
        with connect(app.state.db, write=True) as db:
            groups = [form.subjects] if form.combine else [[name] for name in form.subjects]
            ids = []
            for i, group in enumerate(groups):
                title = form.title
                if len(groups) > 1:
                    title = f"{prefix} · {group[0]}" if prefix else group[0]
                    if len(title) > 60:
                        raise HTTPException(422, "计划名称加科目名不能超过 60 个字，请缩短名称")
                ids.append(
                    library.insert_plan(
                        db,
                        user,
                        title,
                        form.deadline.isoformat(),
                        form.daily_minutes,
                        group,
                        library.plan_color(form.color, i),
                    )
                )
            return {"id": ids[0], "ids": ids, "matched": reclassify(db, user)}

    @app.post("/api/plans/{plan_id}/split")
    def split(user: User, plan_id: str):
        with connect(app.state.db, write=True) as db:
            return {"ids": library.split_plan(db, user, plan_id)}

    @app.put("/api/plans/{plan_id}")
    def update_plan(user: User, plan_id: str, form: Plan):
        form.validate_fields()
        with connect(app.state.db, write=True) as db:
            plan = owned_plan(db, user, plan_id)
            current = {s["name"]: s["id"] for s in owned_subjects(db, user, plan_id)}
            for name, sid in current.items():
                if name not in form.subjects:
                    db.execute("DELETE FROM subjects WHERE id=?", (sid,))
            for name in form.subjects:
                if name not in current:
                    db.execute("INSERT INTO subjects VALUES (?,?,?)", (uid(), plan_id, name))
            changed = (
                set(current) != set(form.subjects)
                or plan["daily_minutes"] != form.daily_minutes
                or plan["deadline"] != form.deadline.isoformat()
            )
            db.execute(
                """UPDATE plans SET title=?, deadline=?, daily_minutes=?, color=?, sample=0
                   WHERE id=? AND user_id=?""",
                (
                    form.title,
                    form.deadline.isoformat(),
                    form.daily_minutes,
                    form.color,
                    plan_id,
                    user,
                ),
            )
            if plan["sample"]:
                # Editing a demo creates a personal plan, without its fabricated progress.
                db.execute("DELETE FROM tasks WHERE plan_id=?", (plan_id,))
                db.execute("DELETE FROM drafts WHERE plan_id=?", (plan_id,))
                db.execute(
                    """UPDATE materials SET subject_id=NULL WHERE sample=1 AND user_id=?
                       AND subject_id IN (SELECT id FROM subjects WHERE plan_id=?)""",
                    (user, plan_id),
                )
                db.execute(
                    "UPDATE plans SET source=NULL, changed=0, summary='' WHERE id=?", (plan_id,)
                )
            elif changed:
                db.execute("DELETE FROM tasks WHERE plan_id=? AND done=0", (plan_id,))
                db.execute("UPDATE plans SET changed=1, summary='' WHERE id=?", (plan_id,))
            return {"id": plan_id, "matched": library.rematch(db, user)}

    @app.delete("/api/plans/{plan_id}")
    def delete_plan(user: User, plan_id: str):
        with connect(app.state.db, write=True) as db:
            owned_plan(db, user, plan_id)
            db.execute("DELETE FROM plans WHERE id=? AND user_id=?", (plan_id, user))
            return {"matched": library.rematch(db, user)}

    @app.post("/api/materials")
    def upload(user: User, file: list[UploadFile]):
        if not file or len(file) > 30:
            raise HTTPException(422, "每批可以上传 1 到 30 个文件")
        parts = []
        total = 0
        for incoming in file:
            name = filename(incoming.filename or "")
            data = incoming.file.read(MAX_FILE + 1)
            if not data:
                raise HTTPException(422, "文件内容为空，无法导入")
            total += len(data)
            if total > MAX_FILE:
                raise HTTPException(413, "单批文件不能超过 50 MB")
            if extension(name) == "zip":
                if len(file) > 1:
                    raise HTTPException(422, "ZIP 压缩包请单独导入")
                try:
                    parts = unpack(data)
                except ReadError as exc:
                    raise HTTPException(422, str(exc)) from exc
            else:
                parts.append((name, data))
        # OCR can take seconds. Never hold a database lock during extraction.
        items = [library.File(n, b, extract(n, b)) for n, b in parts]
        with connect(app.state.db, write=True) as db:
            results = [library.insert_file(db, user, item) for item in items]
            if hosted:
                # Check after deduplication, inside the transaction, so failed batches roll back.
                guest = db.execute(
                    "SELECT password IS NULL FROM users WHERE id=?", (user,)
                ).fetchone()[0]
                quota = guest_mib if guest else member_mib
                count, total_size = db.execute(
                    "SELECT count(*), coalesce(sum(size),0) FROM materials WHERE user_id=? AND sample=0",
                    (user,),
                ).fetchone()
                if total_size > quota * MIB or count > 500:
                    raise HTTPException(413, f"资料总量上限为 {quota} MiB、500 份，请先清理资料")
            matched = reclassify(db, user) if any(not r["duplicate"] for r in results) else 0
            return {"files": results, "matched": matched}

    @app.get("/api/materials/{file_id}")
    def preview(user: User, file_id: str):
        with connect(app.state.db) as db:
            row = db.execute(
                """SELECT m.body,s.name FROM workspace_materials m LEFT JOIN subjects s ON s.id=m.subject_id
                   WHERE m.id=? AND m.user_id=?""",
                (file_id, user),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "找不到这份资料")
        body = row["body"]
        return {
            "body": body,
            "chapters": [s.title for s in sections(body)],
            "concepts": concepts(body, row["name"] or ""),
        }

    @app.post("/api/search")
    def search(user: User, form: TextQuery):
        key = form.query.strip()
        if not key:
            return {}
        with connect(app.state.db) as db:
            rows = db.execute(
                """SELECT id,substr(body,max(1,instr(lower(body),lower(?))-26),110) AS excerpt
                   FROM workspace_materials WHERE user_id=? AND instr(lower(body),lower(?))>0
                   ORDER BY seq DESC""",
                (key, user, key),
            )
            return {r["id"]: " ".join(r["excerpt"].split()) for r in rows}

    @app.get("/api/materials/{file_id}/download")
    def download(user: User, file_id: str):
        with connect(app.state.db) as db:
            row = db.execute(
                """SELECT m.name,o.content FROM workspace_materials m JOIN originals o ON o.material_id=m.id
                   WHERE m.id=? AND m.user_id=?""",
                (file_id, user),
            ).fetchone()
        if not row:
            raise HTTPException(404, "找不到这份资料")
        return Response(
            row["content"],
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["name"], safe="")
            },
        )

    @app.patch("/api/materials/{file_id}")
    def move(user: User, file_id: str, form: Move):
        with connect(app.state.db, write=True) as db:
            if form.subject_id is not None and form.subject_id not in {
                s["id"] for s in owned_subjects(db, user) if not s["sample"]
            }:
                raise HTTPException(404, "目标科目不存在")
            mode = 0 if form.automatic else 1 if form.subject_id else 2
            result = db.execute(
                """UPDATE materials SET subject_id=?, reason=?, manual=?
                   WHERE id=? AND user_id=? AND sample=0""",
                (
                    form.subject_id,
                    ("", "手动指定科目", "手动移至待归类")[mode],
                    mode,
                    file_id,
                    user,
                ),
            )
            if not result.rowcount:
                raise HTTPException(404, "找不到这份资料")
            return {"matched": reclassify(db, user)}

    @app.delete("/api/materials/{file_id}")
    def delete_file(user: User, file_id: str):
        with connect(app.state.db, write=True) as db:
            result = db.execute(
                """DELETE FROM materials
                   WHERE id IN (SELECT id FROM workspace_materials WHERE id=? AND user_id=?)""",
                (file_id, user),
            )
            if not result.rowcount:
                raise HTTPException(404, "找不到这份资料")
            return {"matched": reclassify(db, user)}

    @app.post("/api/materials/rematch")
    def rematch(user: User):
        with connect(app.state.db, write=True) as db:
            return {"matched": reclassify(db, user)}

    @app.patch("/api/tasks/{task_id}")
    def complete(user: User, task_id: str, form: Done):
        with connect(app.state.db, write=True) as db:
            result = db.execute(
                """UPDATE tasks SET done=?
                   WHERE id IN (SELECT id FROM workspace_tasks WHERE id=? AND user_id=?)""",
                (form.done, task_id, user),
            )
            if not result.rowcount:
                raise HTTPException(404, "找不到这项任务")
        return {"ok": True}

    @app.post("/api/plans/{plan_id}/preview")
    def draft(user: User, plan_id: str, form: Generate):
        with connect(app.state.db) as db:
            data = planner.snapshot(db, user, plan_id)
        if form.mode == "ai" and not re.fullmatch(r"[A-Za-z0-9_/.:+-]{1,120}", form.model):
            raise HTTPException(422, "模型名称格式不正确")
        preview = planner.generate(
            data,
            mode=form.mode,
            provider=form.provider,
            model=form.model,
            api_key=form.api_key.get_secret_value(),
        )
        draft_id = uid()
        with connect(app.state.db, write=True) as db:
            owned_plan(db, user, plan_id)
            db.execute(
                "INSERT OR REPLACE INTO drafts(id,plan_id,fingerprint,payload) VALUES (?,?,?,?)",
                (
                    draft_id,
                    plan_id,
                    planner.fingerprint(data),
                    json.dumps(preview, ensure_ascii=False),
                ),
            )
        return {**preview, "id": draft_id}

    @app.post("/api/plans/{plan_id}/apply")
    def apply(user: User, plan_id: str, form: Apply):
        with connect(app.state.db, write=True) as db:
            data = planner.snapshot(db, user, plan_id)
            draft = db.execute(
                "SELECT * FROM drafts WHERE id=? AND plan_id=?", (form.draft_id, plan_id)
            ).fetchone()
            if not draft or draft["fingerprint"] != planner.fingerprint(data):
                raise HTTPException(409, "计划、资料或任务进度已更新，请重新生成日程")
            payload = json.loads(draft["payload"])
            db.execute("DELETE FROM tasks WHERE plan_id=? AND done=0", (plan_id,))
            library.add_tasks(db, payload["tasks"])
            db.execute(
                "UPDATE plans SET source=?, summary=?, changed=0 WHERE id=?",
                (payload["source"], payload["summary"], plan_id),
            )
            db.execute("DELETE FROM drafts WHERE plan_id=?", (plan_id,))
        return {"ok": True}

    dist = ROOT / "dist"
    if dist.joinpath("index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="studyroom")
    return app
