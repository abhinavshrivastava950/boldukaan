"""Shop-scoped record APIs and counter controls."""

from __future__ import annotations

import json
import secrets
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt

from . import visitor_demos
from .api_context import get_shop, require_khata, select_shop, set_shop_cookie, set_unlock_cookie
from .db import IST, iso, now
from .engine import ResetMode, Shop
from .services import InvalidRecord, MissingRecord, analytics, inventory, sales, shops, write_review

router = APIRouter(prefix="/api")
SelectedShop = Annotated[Shop, Depends(get_shop)]
UnlockedShop = Annotated[Shop, Depends(require_khata)]
RequestKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
RecordId = Annotated[int, Path(gt=0, le=2**63 - 1)]


class ProductInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    name_hi: str | None = Field(None, max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=30)
    unit: Literal["kg", "litre", "packet", "piece"]
    price_paise: StrictInt = Field(ge=0, le=inventory.MAX_PAISE)
    cost_paise: StrictInt | None = Field(None, ge=0, le=inventory.MAX_PAISE)
    stock: float = Field(0, ge=0, le=inventory.MAX_QTY)
    reorder_level: float = Field(0, ge=0, le=inventory.MAX_QTY)
    pack_size: float | None = Field(None, gt=0, le=inventory.MAX_QTY)
    pack_unit: Literal["kg", "litre"] | None = None


class MovementInput(BaseModel):
    product_id: StrictInt = Field(gt=0, le=2**63 - 1)
    type: Literal["stock_in", "adjust"]
    qty: float = Field(ge=-inventory.MAX_QTY, le=inventory.MAX_QTY)
    note: str = Field("", max_length=500)


class CreditInput(BaseModel):
    customer_id: StrictInt | None = Field(None, gt=0, le=2**63 - 1)
    type: Literal["credit", "payment"] | None = None
    amount_paise: StrictInt | None = Field(None, gt=0, le=inventory.MAX_PAISE)
    pay_mode: Literal["cash", "upi", "udhaar"] | None = None
    note: str = Field("", max_length=500)
    confirmation_id: str | None = Field(None, min_length=16, max_length=64)


class ShopInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    owner: str = Field(min_length=1, max_length=100)


class PinInput(BaseModel):
    pin: str | None = Field(..., max_length=8)


def _write(shop: Shop, endpoint: str, key: str | None, status: int, operation, *, state_result: bool = False) -> JSONResponse:
    with shop.db.lock, shop.db.transaction():
        args = (shop.shop_id, endpoint, key)
        if key is not None:
            saved = shop.db.one(
                "SELECT status_code, result_json FROM rest_requests WHERE shop_id = ? AND endpoint = ? AND request_id = ?",
                args,
            )
            if saved:
                result = shop.state() if state_result and not shop.khata_unlocked else json.loads(saved["result_json"])
                return JSONResponse(result, status_code=saved["status_code"])
        result = operation()
        if key is not None:
            shop.db.run(
                "INSERT INTO rest_requests (shop_id, endpoint, request_id, status_code, result_json)"
                " VALUES (?, ?, ?, ?, ?)", (*args, status, json.dumps(result, ensure_ascii=False)),
            )
        return JSONResponse(result, status_code=status)


@router.get("/dashboard/summary")
def dashboard(shop: SelectedShop) -> dict:
    with shop.db.lock:
        return analytics.dashboard(shop.ctx, khata_unlocked=shop.khata_unlocked)


@router.get("/products")
def products(shop: SelectedShop) -> dict:
    with shop.db.lock:
        return {"products": inventory.products(shop.ctx)}


@router.post("/products", status_code=201)
def add_product(body: ProductInput, shop: SelectedShop, key: RequestKey = None) -> JSONResponse:
    def add():
        product_id = inventory.add_product(
            shop.ctx, name=body.name, name_hi=body.name_hi or body.name, aliases=body.aliases, unit=body.unit,
            price_paise=body.price_paise, cost_paise=body.cost_paise, reorder_level=body.reorder_level,
            pack_size=body.pack_size, pack_unit=body.pack_unit,
        )
        if body.stock:
            _stock_in_or_adjust(shop, product_id, "stock_in", body.stock, "Opening stock")
        return inventory.product(shop.ctx, product_id)

    return _write(shop, "products", key, 201, add)


def _stock_in_or_adjust(shop: Shop, product_id: int, kind: str, qty: float, note: str) -> dict:
    movement = inventory.move(shop.ctx, product_id, kind, qty, note=note)
    shop.push_undo({"type": "stock_movement", "movement_id": movement["id"], "label": "stock"})
    return movement


@router.post("/inventory/movements", status_code=201)
def add_movement(body: MovementInput, shop: SelectedShop, key: RequestKey = None) -> JSONResponse:
    return _write(shop, "inventory/movements", key, 201, lambda: _stock_in_or_adjust(
        shop, body.product_id, body.type, body.qty, body.note))


def _period(start: date | None, end: date | None) -> tuple[str | None, str | None]:
    if start and end and start > end:
        raise InvalidRecord("start must be on or before end")
    lower = iso(datetime.combine(start, time.min, IST)) if start else None
    upper = iso(datetime.combine(end + timedelta(days=1), time.min, IST)) if end and end < date.max else None
    return lower, upper


@router.get("/sales")
def bills(shop: SelectedShop, start: date | None = None, end: date | None = None,
          limit: Annotated[int, Query(ge=1, le=200)] = 100, offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0) -> dict:
    with shop.db.lock:
        rows = sales.bills(shop.ctx, *_period(start, end), limit=limit, offset=offset)
        if not shop.khata_unlocked:
            for row in rows:
                if row["customer_id"]:
                    row.update(customer_id=None, label=None)
                # A partial breakdown plus the bill total reveals the omitted amount.
                row.pop("payments")
        return {"bills": rows}


@router.get("/sales/summary")
def sales_summary(shop: SelectedShop, days: Annotated[int | None, Query(ge=1, le=366)] = None,
                  start: date | None = None, end: date | None = None) -> dict:
    with shop.db.lock:
        if days is not None:
            if start is not None or end is not None:
                raise InvalidRecord("choose days or a date range")
            rows = sales.daily(shop.ctx, days)
            if not shop.khata_unlocked:
                rows = [{key: row[key] for key in ("date", "total_paise", "bills")} for row in rows]
            return {"days": rows}
        result = sales.summary(shop.ctx, *_period(start, end))
        if not shop.khata_unlocked:
            result.pop("payments_paise")
        return result


@router.get("/customers")
def customers(shop: UnlockedShop) -> dict:
    with shop.db.lock:
        return {"customers": shop.customer_list()}


@router.get("/customers/{cid}")
def customer(cid: RecordId, shop: UnlockedShop) -> dict:
    with shop.db.lock:
        detail = shop.customer_detail(cid)
        if detail is None:
            raise MissingRecord("customer not found")
        return detail


@router.post("/credits", responses={201: {"description": "Recorded"}, 202: {"description": "Awaiting confirmation"}})
def record_credit(body: CreditInput, shop: UnlockedShop, key: RequestKey = None) -> JSONResponse:
    if body.confirmation_id is not None:
        if any(value is not None for value in (body.customer_id, body.type, body.amount_paise, body.pay_mode)) or body.note:
            raise InvalidRecord("confirmation uses the reviewed entry")
        return _write(shop, "credits/confirm", key, 201, lambda: _confirm_credit(shop, body.confirmation_id))

    if body.customer_id is None or body.type is None or body.amount_paise is None:
        raise InvalidRecord("customer_id, type and amount_paise are required")
    mode = body.pay_mode or ("udhaar" if body.type == "credit" else "cash")
    if (mode == "udhaar") != (body.type == "credit"):
        raise InvalidRecord("credit uses udhaar and payments use cash or UPI")
    action = {"type": body.type, "customer_id": body.customer_id, "amount_paise": body.amount_paise,
              "pay_mode": mode, "note": body.note}
    return _write(shop, "credits/review", key, 202, lambda: _review_credit(shop, action))


def _review_credit(shop: Shop, action: dict) -> dict:
    text, say = shop.credit_readback(action)
    keys, notes, _ = write_review.assess(shop.ctx, action)
    text, say = write_review.append_notes(text, say, notes)
    confirmation_id = secrets.token_urlsafe(24)
    current = now()
    shop.db.run("DELETE FROM kv WHERE shop_id = ? AND key GLOB 'rest_credit:*'"
                " AND json_extract(value, '$.expires') <= ?", (shop.shop_id, iso(current)))
    shop.db.set_kv(f"rest_credit:{confirmation_id}", {"action": action, "warning_keys": keys,
                                                    "expires": iso(current + timedelta(minutes=10))},
                   shop_id=shop.shop_id)
    return {"status": "asked", "reply": {"text": text, "say": say, "tone": "ask"}, "confirmation_id": confirmation_id}


def _confirm_credit(shop: Shop, confirmation_id: str) -> dict:
    key = f"rest_credit:{confirmation_id}"
    pending = shop.db.get_kv(key, shop_id=shop.shop_id)
    if pending is None or pending["expires"] <= iso(now()):
        raise HTTPException(410, "Credit confirmation expired. Review the entry again.")
    keys, _, _ = write_review.assess(shop.ctx, pending["action"])
    if set(keys) - set(pending.get("warning_keys", [])):
        raise HTTPException(409, "The account changed. Review the entry again.")
    result = shop.record_confirmed_credit(pending["action"])
    shop.db.run("DELETE FROM kv WHERE shop_id = ? AND key = ?", (shop.shop_id, key))
    return {"status": result.status, "reply": {"text": result.text, "say": result.say, "tone": result.tone}}


@router.post("/bills")
def open_bill(shop: SelectedShop, key: RequestKey = None) -> JSONResponse:
    def open_and_read():
        shop.new_counter_bill()
        return shop.state()

    return _write(shop, "bills", key, 200, open_and_read, state_result=True)


@router.post("/bills/{bill_id}/activate")
def activate_bill(bill_id: str, shop: SelectedShop, key: RequestKey = None) -> JSONResponse:
    def activate_and_read():
        shop.activate_counter_bill(bill_id)
        return shop.state()

    return _write(shop, f"bills/{bill_id}/activate", key, 200, activate_and_read, state_result=True)


@router.post("/reset")
def reset(shop: UnlockedShop, key: RequestKey = None, mode: ResetMode = "default") -> JSONResponse:
    def reset_and_read():
        shop.reset(mode=mode)
        return shop.state()

    with shop.db.lock:
        if not shop.db.one("SELECT 1 FROM shops WHERE id = ? AND is_demo = 1", (shop.shop_id,)):
            raise HTTPException(409, "Select the demo shop to reset its data.")
        return _write(shop, "reset/no_bills" if mode == "no_bills" else "reset", key, 200, reset_and_read, state_result=True)


@router.get("/shops")
def list_shops(shop: SelectedShop) -> dict:
    with shop.db.lock:
        owner = shop.db.one("SELECT visitor_session FROM shops WHERE id = ?", (shop.shop_id,))["visitor_session"]
        return {"shops": shops.all_shops(shop.db, visitor=owner), "selected_id": shop.shop_id}


@router.post("/shops", status_code=201)
def add_shop(body: ShopInput, request: Request, shop: SelectedShop, key: RequestKey = None) -> JSONResponse:
    # A repeated create can arrive with the cookie that already selected the new shop.
    with shop.db.lock:
        owner = visitor_demos.require_owner(request)
        registry = Shop(shop.db, visitor_demos.demo_shop_id(shop.db, owner))
        created = _write(registry, "shops", key, 201,
                         lambda: {"id": shops.create(shop.db, body.name, body.owner, visitor=owner)})
        return _select_response(request, json.loads(created.body)["id"], status=201)


@router.post("/shops/{shop_id}/select")
def use_shop(shop_id: RecordId, request: Request) -> JSONResponse:
    return _select_response(request, shop_id)


def _select_response(request: Request, shop_id: int, status: int = 200) -> JSONResponse:
    selected = select_shop(request, shop_id)
    with selected.db.lock:
        response = JSONResponse(selected.state(), status_code=status)
    set_shop_cookie(request, response, shop_id)
    return response


@router.post("/shops/current/pin")
def change_pin(body: PinInput, request: Request, shop: UnlockedShop, key: RequestKey = None) -> JSONResponse:
    def change():
        digest = shops.set_pin(shop.db, shop.shop_id, body.pin)
        return {"pin_set": bool(digest)}

    with shop.db.lock:
        _write(shop, "shops/current/pin", key, 200, change)
        digest = shops.pin_hash(shop.db, shop.shop_id)
        response = JSONResponse(shop.state())
    set_unlock_cookie(request, response, shop.shop_id, digest)
    return response


@router.post("/unlock")
def unlock(body: PinInput, request: Request, shop: SelectedShop) -> JSONResponse:
    client = request.client.host if request.client else "unknown"
    with shop.db.lock:
        with shop.db.transaction():
            digest, retry_after = shops.check_unlock(shop.db, shop.shop_id, client, body.pin or "")
        if retry_after:
            raise HTTPException(429, "Too many PIN attempts. Try again shortly.",
                                headers={"Retry-After": str(retry_after)})
        if retry_after == 0:
            raise HTTPException(403, "PIN did not match")
        shop.khata_unlocked = True
        response = JSONResponse(shop.state())
    set_unlock_cookie(request, response, shop.shop_id, digest)
    return response
