"""Product records and signed stock movements."""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING

from ..db import iso
from . import InvalidRecord, MissingRecord

if TYPE_CHECKING:
    from ..features import Ctx

UNITS = {"kg", "litre", "packet", "piece"}
MAX_QTY = 1_000_000
MAX_PAISE = 100_000_000_000


def _record(row) -> dict:
    return dict(row, aliases=json.loads(row["aliases"]))


def products(ctx: Ctx) -> list[dict]:
    return [_record(row) for row in ctx.db.q(
        "SELECT * FROM products WHERE shop_id = ? AND archived = 0 ORDER BY id", (ctx.shop_id,))]


def product(ctx: Ctx, product_id: int) -> dict:
    row = ctx.db.one("SELECT * FROM products WHERE shop_id = ? AND id = ? AND archived = 0",
                     (ctx.shop_id, product_id))
    if row is None:
        raise MissingRecord("product not found")
    return _record(row)


def low_stock(ctx: Ctx) -> list[dict]:
    return [dict(row) for row in ctx.db.q(
        "SELECT id, name, stock, unit, reorder_level FROM products WHERE shop_id = ?"
        " AND archived = 0 AND stock <= reorder_level ORDER BY stock / MAX(reorder_level, 1), id", (ctx.shop_id,))]


def add_product(ctx: Ctx, *, name: str, name_hi: str, unit: str, price_paise: int,
                aliases: list[str] | None = None, cost_paise: int | None = None, reorder_level: float = 0,
                pack_size: float | None = None, pack_unit: str | None = None, opening_stock: float = 0,
                unpriced: bool = False) -> int:
    name, name_hi = name.strip(), name_hi.strip()
    if not name or not name_hi or len(name) > 100 or len(name_hi) > 100 or unit not in UNITS:
        raise InvalidRecord("product needs a name, display name and valid unit")
    for amount in (price_paise, cost_paise):
        if amount is not None and (type(amount) is not int or not 0 <= amount <= MAX_PAISE):
            raise InvalidRecord("price and cost must be non-negative integer paise")
    if price_paise is None:
        raise InvalidRecord("price is required")
    for qty in (opening_stock, reorder_level):
        if not math.isfinite(qty) or not 0 <= qty <= MAX_QTY:
            raise InvalidRecord("stock and reorder level must be non-negative quantities")
    if pack_size is not None and (not math.isfinite(pack_size) or not 0 < pack_size <= MAX_QTY
                                  or pack_unit not in {"kg", "litre"}):
        raise InvalidRecord("pack size needs a positive quantity in kg or litre")
    if pack_size is None and pack_unit is not None:
        raise InvalidRecord("pack unit needs a pack size")
    aliases = list(dict.fromkeys(alias.strip() for alias in (aliases or []) if alias.strip()))
    if len(aliases) > 30 or any(len(alias) > 100 for alias in aliases):
        raise InvalidRecord("too many aliases or an alias is too long")
    existing = ctx.db.q("SELECT name FROM products WHERE shop_id = ? AND archived = 0", (ctx.shop_id,))
    if any(row["name"].casefold() == name.casefold() for row in existing):
        raise InvalidRecord("a product with that name already exists")
    return ctx.db.run(
        "INSERT INTO products (shop_id, name, name_hi, aliases, unit, price_paise, cost_paise, stock,"
        " reorder_level, pack_size, pack_unit, unpriced) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ctx.shop_id, name, name_hi, json.dumps(aliases, ensure_ascii=False), unit, price_paise,
         cost_paise, opening_stock, reorder_level, pack_size, pack_unit, unpriced),
    )


def record_price(ctx: Ctx, product_id: int, amount_paise: int, *, previous_paise: int | None) -> int:
    """Append a confirmed price change in the caller's transaction."""
    item = product(ctx, product_id)
    if type(amount_paise) is not int or not 0 <= amount_paise <= MAX_PAISE:
        raise InvalidRecord("price must be non-negative integer paise")
    old = item["price_paise"]
    if old != (amount_paise if previous_paise is None else previous_paise):
        raise InvalidRecord("product price changed after read-back")
    ctx.db.run("UPDATE products SET price_paise = ? WHERE shop_id = ? AND id = ?",
               (amount_paise, ctx.shop_id, product_id))
    return ctx.db.run(
        "INSERT INTO product_price_history (shop_id, product_id, before_paise, after_paise, created_at)"
        " VALUES (?, ?, ?, ?, ?)", (ctx.shop_id, product_id, previous_paise, amount_paise, iso(ctx.now())))


def reverse_price(ctx: Ctx, change_id: int) -> None:
    row = ctx.db.one(
        "SELECT h.* FROM product_price_history h JOIN products p ON p.shop_id = h.shop_id AND p.id = h.product_id"
        " WHERE h.shop_id = ? AND h.id = ? AND h.reverses_id IS NULL AND p.archived = 0"
        " AND p.price_paise = h.after_paise AND NOT EXISTS (SELECT 1 FROM product_price_history r"
        " WHERE r.shop_id = h.shop_id AND r.reverses_id = h.id)", (ctx.shop_id, change_id))
    if row is None:
        raise InvalidRecord("product price change cannot be undone")
    if row["before_paise"] is None:
        ctx.db.run("UPDATE products SET archived = 1 WHERE shop_id = ? AND id = ?", (ctx.shop_id, row["product_id"]))
    else:
        ctx.db.run("UPDATE products SET price_paise = ? WHERE shop_id = ? AND id = ?",
                   (row["before_paise"], ctx.shop_id, row["product_id"]))
    ctx.db.run(
        "INSERT INTO product_price_history (shop_id, product_id, before_paise, after_paise, reverses_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)", (ctx.shop_id, row["product_id"], row["after_paise"], row["before_paise"],
                                      change_id, iso(ctx.now())))


def move(ctx: Ctx, product_id: int, kind: str, qty: float, *, ref_type: str | None = None,
         ref_id: int | None = None, note: str = "", at=None) -> dict:
    """Append a movement and update the shelf quantity in the caller's transaction."""
    item = product(ctx, product_id)
    if kind not in {"sale", "stock_in", "adjust", "reversal"} or not math.isfinite(qty) or abs(qty) > MAX_QTY:
        raise InvalidRecord("stock movement needs a valid type and quantity")
    qty = round(qty, 4)
    if not qty or (kind == "stock_in" and qty < 0) or (kind == "sale" and qty > 0):
        raise InvalidRecord("stock movement quantity has the wrong sign or precision")
    new_stock = round(item["stock"] + qty, 4)
    if kind == "adjust" and qty < 0 and new_stock < 0:
        raise InvalidRecord("stock adjustment exceeds available stock")
    created_at = iso(at or ctx.now())
    movement_id = ctx.db.run(
        "INSERT INTO stock_movements (shop_id, product_id, type, qty, ref_type, ref_id, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (ctx.shop_id, product_id, kind, qty, ref_type, ref_id, note, created_at),
    )
    ctx.db.run("UPDATE products SET stock = ? WHERE shop_id = ? AND id = ?", (new_stock, ctx.shop_id, product_id))
    ctx.shop.emit("stock_changed", product_id=product_id, qty=qty, type=kind, ref_type=ref_type, ref_id=ref_id,
                  movement_id=movement_id, bill_id=ref_id if ref_type == "bill" else None)
    return {"id": movement_id, "shop_id": ctx.shop_id, "product_id": product_id, "type": kind, "qty": qty,
            "ref_type": ref_type, "ref_id": ref_id, "stock": new_stock, "note": note, "created_at": created_at}


def reverse(ctx: Ctx, movement_id: int) -> None:
    row = ctx.db.one(
        "SELECT product_id, qty FROM stock_movements WHERE shop_id = ? AND id = ? AND type IN ('stock_in', 'adjust')",
        (ctx.shop_id, movement_id))
    if row and not ctx.db.one(
        "SELECT id FROM stock_movements WHERE shop_id = ? AND ref_type IN ('movement', 'stock_movement') AND ref_id = ?"
        " AND type = 'reversal'", (ctx.shop_id, movement_id),
    ):
        move(ctx, row["product_id"], "reversal", -row["qty"], ref_type="stock_movement", ref_id=movement_id)
