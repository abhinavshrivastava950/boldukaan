"""Resolve the shop and khata permissions for the current HTTP request."""

from __future__ import annotations

import hmac
import secrets
import time
from contextvars import ContextVar
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from . import visitor_demos
from .engine import Shop
from .services import MissingRecord

SHOP_COOKIE = "boldukaan_shop"
UNLOCK_COOKIE = "boldukaan_unlock"
UNLOCK_SECONDS = 8 * 60 * 60
_SIGNING_KEY = secrets.token_bytes(32)
_feature_shop: ContextVar[Shop | None] = ContextVar("feature_shop", default=None)
_PUBLIC_FEATURE_READS = {"/api/upi/qr.svg", "/api/online/catalog"}


class AppShop:
    """Resolve legacy app.state.shop access to the current feature request."""

    def __init__(self, default: Shop):
        self._default = default

    def __getattr__(self, name):
        return getattr(_feature_shop.get() or self._default, name)


def _signature(shop_id: int, expiry: int, pin_hash: str) -> str:
    return hmac.digest(_SIGNING_KEY, f"{shop_id}:{expiry}:{pin_hash}".encode(), "sha256").hex()


def _shop_signature(shop_id: str) -> str:
    return hmac.digest(_SIGNING_KEY, f"shop:{shop_id}".encode(), "sha256").hex()


def _has_unlock(request: Request, shop_id: int, pin_hash: str) -> bool:
    token = request.cookies.get(UNLOCK_COOKIE, "").split(".")
    if len(token) != 2:
        return False
    try:
        expiry = int(token[0])
    except ValueError:
        return False
    if not time.time() < expiry <= time.time() + UNLOCK_SECONDS:
        return False
    return hmac.compare_digest(_signature(shop_id, expiry, pin_hash).encode(), token[1].encode())


def select_shop(request: Request, shop_id: int) -> Shop:
    with request.app.state.db.lock:
        return _select_shop(request, shop_id, visitor_demos.require_owner(request))


def _select_shop(request: Request, shop_id: int, owner: str | None) -> Shop:
    db = request.app.state.db
    record = db.one("SELECT pin_hash FROM shops WHERE id = ? AND visitor_session IS ?", (shop_id, owner))
    if record is None:
        raise MissingRecord("shop not found")
    digest = record["pin_hash"]
    unlocked = not digest or _has_unlock(request, shop_id, digest)
    shop = Shop(db, shop_id, khata_unlocked=unlocked)
    shop.refresh_demo_day()
    return shop


def get_shop(request: Request) -> Shop:
    value, _, signature = request.cookies.get(SHOP_COOKIE, "").partition(".")
    shop_id = None
    if (0 < len(value) <= 19 and value.isascii() and value.isdecimal()
            and hmac.compare_digest(_shop_signature(value).encode(), signature.encode())):
        signed_id = int(value)
        if 1 <= signed_id <= 2**63 - 1:
            shop_id = signed_id
    db = request.app.state.db
    with db.lock:
        owner = visitor_demos.require_owner(request)
        fallback = visitor_demos.demo_shop_id(db, owner)
        try:
            selected = _select_shop(request, shop_id or fallback, owner)
        except MissingRecord:
            selected = _select_shop(request, fallback, owner)
    request.state.shop = selected
    return selected


def require_khata(shop: Annotated[Shop, Depends(get_shop)]) -> Shop:
    if not shop.khata_unlocked:
        raise HTTPException(423, "Khata locked. Enter the owner PIN.")
    return shop


async def bind_feature_shop(request: Request, shop: Annotated[Shop, Depends(get_shop)]):
    if not shop.khata_unlocked and (request.method != "GET" or request.url.path not in _PUBLIC_FEATURE_READS):
        require_khata(shop)
    token = _feature_shop.set(shop)
    try:
        yield
    finally:
        _feature_shop.reset(token)


def set_shop_cookie(request: Request, response: Response, shop_id: int) -> None:
    value = str(shop_id)
    response.set_cookie(SHOP_COOKIE, f"{value}.{_shop_signature(value)}",
                        httponly=True, samesite="lax", secure=request.url.scheme == "https")


def set_unlock_cookie(request: Request, response: Response, shop_id: int, pin_hash: str | None) -> None:
    secure = request.url.scheme == "https"
    if not pin_hash:
        response.delete_cookie(UNLOCK_COOKIE, httponly=True, samesite="strict", secure=secure)
        return
    expiry = int(time.time()) + UNLOCK_SECONDS
    token = f"{expiry}.{_signature(shop_id, expiry, pin_hash)}"
    response.set_cookie(UNLOCK_COOKIE, token, max_age=UNLOCK_SECONDS, httponly=True, samesite="strict", secure=secure)
