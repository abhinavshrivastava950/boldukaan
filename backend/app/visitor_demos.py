"""Cookie-bound, temporary shops for the live judge deployment."""

from __future__ import annotations

import hashlib
import re
import secrets
import time

from fastapi import HTTPException, Request, Response

from . import seed
from .db import Database
from .services import shops

VISITOR_COOKIE = "boldukaan_visitor"
VISITOR_SECONDS = 24 * 60 * 60
VISITOR_HEADER = "X-Boldukaan-Visitor"
_TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}")


def enabled(request: Request) -> bool:
    return getattr(request.app.state, "visitor_demos", False)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _active_owner(request: Request, timestamp: int) -> str | None:
    token = request.cookies.get(VISITOR_COOKIE, "")
    if not _TOKEN.fullmatch(token):
        return None
    owner = _token_hash(token)
    if request.app.state.db.one(
        "SELECT 1 FROM visitor_sessions WHERE token_hash = ? AND expires_at > ?", (owner, timestamp)
    ):
        return owner
    return None


def require_owner(request: Request) -> str | None:
    if not enabled(request):
        return None
    owner = _active_owner(request, int(time.time()))
    if owner is None:
        raise HTTPException(428, "Open the app to start a fresh demo.", headers={VISITOR_HEADER: "required"})
    return owner


def can_read_public(request: Request, owner: str | None) -> bool:
    if not enabled(request):
        return owner is None
    return owner is not None and owner == _active_owner(request, int(time.time()))


def demo_shop_id(db: Database, owner: str | None) -> int:
    if owner is None:
        return 1
    return db.one("SELECT id FROM shops WHERE visitor_session = ? AND is_demo = 1", (owner,))["id"]


def expire(db: Database, timestamp: int) -> None:
    """Delete expired sessions and all of their shop-scoped records in the caller's transaction."""
    for row in db.q(
        "SELECT shops.id FROM shops JOIN visitor_sessions ON visitor_session = token_hash WHERE expires_at <= ?",
        (timestamp,),
    ):
        db.wipe(row["id"], preserve_shop_creates=False)
        db.run("DELETE FROM shops WHERE id = ?", (row["id"],))
    db.run("DELETE FROM visitor_sessions WHERE expires_at <= ?", (timestamp,))


def start(request: Request) -> Response:
    response = Response(status_code=204)
    if not enabled(request):
        return response
    if request.headers.get(VISITOR_HEADER) != "start":
        raise HTTPException(400, "Start the demo from the app.")
    from .engine import Shop

    db = request.app.state.db
    with db.lock, db.transaction():
        timestamp = int(time.time())
        expire(db, timestamp)
        if _active_owner(request, timestamp) is not None:
            return response
        token = secrets.token_urlsafe(32)
        owner = _token_hash(token)
        db.run("INSERT INTO visitor_sessions (token_hash, expires_at) VALUES (?, ?)",
               (owner, timestamp + VISITOR_SECONDS))
        shop_id = shops.create(db, seed.SHOP["name"], seed.SHOP["owner"], visitor=owner, demo=True)
        Shop(db, shop_id).reset()
    response.set_cookie(VISITOR_COOKIE, token, max_age=VISITOR_SECONDS, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
    return response
