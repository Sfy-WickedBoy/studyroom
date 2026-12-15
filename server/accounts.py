"""Opaque, revocable sessions. Only token hashes are stored in the database."""

import hashlib
import secrets
import time
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response

from .db import connect, uid
from .library import remove_examples, seed

PASSWORDS = PasswordHasher()
MEMBER = "studyroom_member"
GUEST = "studyroom_guest"
MAX_AGE = 30 * 86400


def _hash(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def _cookie(request: Request, name: str) -> str:
    # Cookies ignore the port. A localhost tunnel may share a browser with the desktop app.
    return "hosted_" + name if request.app.state.hosted else name


def _identity(db, request: Request):
    for name in (MEMBER, GUEST):
        value = request.cookies.get(_cookie(request, name))
        if not value:
            continue
        row = db.execute(
            """SELECT u.id, u.password IS NULL AS guest FROM sessions s JOIN users u ON s.user_id=u.id
               WHERE s.hash=? AND s.expires>?""",
            (_hash(value), int(time.time())),
        ).fetchone()
        if row and bool(row["guest"]) == (name == GUEST):
            return dict(row)
    return None


def _issue(db, request: Request, response: Response, user_id, *, guest=False):
    name = _cookie(request, GUEST if guest else MEMBER)
    token = secrets.token_urlsafe(32)
    db.execute(
        "DELETE FROM sessions WHERE hash=? OR expires<=?",
        (_hash(request.cookies.get(name, "")), int(time.time())),
    )
    db.execute(
        "INSERT INTO sessions VALUES (?,?,?)", (_hash(token), user_id, int(time.time()) + MAX_AGE)
    )
    response.set_cookie(
        key=name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=MAX_AGE,
        path="/",
    )


def bootstrap(db, request, response):
    user = _identity(db, request)
    if user:
        return user["id"]
    guest_id = uid()
    db.execute("INSERT INTO users(id,name) VALUES (?,?)", (guest_id, "同学"))
    _issue(db, request, response, guest_id, guest=True)
    seed(db, guest_id)
    return guest_id


def current_user(request: Request) -> str:
    with connect(request.app.state.db) as db:
        user = _identity(db, request)
    if not user:
        raise HTTPException(401, "当前会话已过期，请刷新后重新登录")
    expected = request.headers.get("X-Studyroom-User")
    if expected and expected != user["id"]:
        raise HTTPException(409, "当前账号已经切换，请刷新后再操作")
    return user["id"]


def _normalized(name):
    return unicodedata.normalize("NFKC", name).strip().casefold()


def register(request: Request, response: Response, user_id, credentials):
    name = credentials.name.strip()
    login = _normalized(name)
    if not 2 <= len(login) <= 24 or not login.isprintable():
        raise HTTPException(422, "用户名需要 2 至 24 个可见字符")
    password = credentials.password.get_secret_value()
    if len(password) < 8:
        raise HTTPException(422, "密码至少需要 8 位")
    hashed = PASSWORDS.hash(password)
    with connect(request.app.state.db, write=True) as db:
        user = _identity(db, request)
        if not user or not user["guest"] or user["id"] != user_id:
            raise HTTPException(409, "请先退出当前账号")
        if db.execute("SELECT 1 FROM users WHERE login=?", (login,)).fetchone():
            raise HTTPException(409, "这个用户名已经被使用")
        if not credentials.keep_examples:
            remove_examples(db, user_id)
        db.execute(
            "UPDATE users SET name=?, login=?, password=? WHERE id=?",
            (name, login, hashed, user_id),
        )
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        response.delete_cookie(
            _cookie(request, GUEST), path="/", secure=request.url.scheme == "https"
        )
        _issue(db, request, response, user_id)


def login(request: Request, response: Response, credentials):
    path = request.app.state.db
    with connect(path) as db:
        row = db.execute(
            "SELECT id, password FROM users WHERE login=?", (_normalized(credentials.name),)
        ).fetchone()
    try:
        if not row or not PASSWORDS.verify(
            row["password"], credentials.password.get_secret_value()
        ):
            raise VerificationError
    except VerificationError as exc:
        raise HTTPException(401, "用户名或密码不正确") from exc
    with connect(path, write=True) as db:
        _issue(db, request, response, row["id"])


def logout(request, response):
    name = _cookie(request, MEMBER)
    with connect(request.app.state.db, write=True) as db:
        db.execute("DELETE FROM sessions WHERE hash=?", (_hash(request.cookies.get(name, "")),))
    response.delete_cookie(name, path="/", secure=request.url.scheme == "https")
