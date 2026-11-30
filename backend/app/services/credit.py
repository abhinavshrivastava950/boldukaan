"""Customers, khata balances and append-only ledger operations."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from ..db import Database, iso
from . import InvalidRecord, MissingRecord

if TYPE_CHECKING:
    from ..features import Ctx


def customers(ctx: Ctx) -> list[dict]:
    return [dict(row) for row in ctx.db.q("SELECT * FROM customers WHERE shop_id = ? ORDER BY id", (ctx.shop_id,))]


def customer(ctx: Ctx, customer_id: int) -> dict:
    row = ctx.db.one("SELECT * FROM customers WHERE shop_id = ? AND id = ?", (ctx.shop_id, customer_id))
    if row is None:
        raise MissingRecord("customer not found")
    return dict(row)


def add_customer(ctx: Ctx, name: str, name_hi: str, phone: str | None = None, at=None) -> int:
    return ctx.db.run(
        "INSERT INTO customers (shop_id, name, name_hi, phone, created_at) VALUES (?, ?, ?, ?, ?)",
        (ctx.shop_id, name, name_hi, phone, iso(at or ctx.now())),
    )


def balance(ctx: Ctx, customer_id: int) -> int:
    return ctx.db.one(
        "SELECT COALESCE(SUM(delta_paise), 0) FROM ledger WHERE shop_id = ? AND customer_id = ?",
        (ctx.shop_id, customer_id),
    )[0]


def customer_rows(ctx: Ctx, customer_id: int | None = None) -> list[dict]:
    args = (ctx.shop_id,) if customer_id is None else (ctx.shop_id, customer_id)
    where = "c.shop_id = ?" if customer_id is None else "c.shop_id = ? AND c.id = ?"
    return [dict(row) for row in ctx.db.q(
        "SELECT c.id, c.name, c.name_hi, COALESCE(SUM(l.delta_paise), 0) AS balance_paise,"
        " MAX(l.created_at) AS last_activity FROM customers c LEFT JOIN ledger l"
        " ON l.shop_id = c.shop_id AND l.customer_id = c.id"
        f" WHERE {where} GROUP BY c.id ORDER BY c.id", args)]


def customer_row(ctx: Ctx, customer_id: int) -> dict:
    rows = customer_rows(ctx, customer_id)
    if not rows:
        raise MissingRecord("customer not found")
    return rows[0]


def history(ctx: Ctx, customer_id: int) -> list[dict]:
    entries, running = [], 0
    for row in ctx.db.q("SELECT * FROM ledger WHERE shop_id = ? AND customer_id = ? ORDER BY created_at, id",
                        (ctx.shop_id, customer_id)):
        running += row["delta_paise"]
        entries.append(dict(row, running_balance_paise=running))
    return list(reversed(entries))


def payment_entries(db: Database, shop_id: int, start: datetime, end: datetime, *,
                    pay_mode: str | None = None) -> list[dict]:
    """Read payment_entries(db, shop_id, start, end, *, pay_mode=None).

    Return khata collections through the inclusive cutoff, with optional cash
    or UPI filtering. A reversal after the cutoff leaves that snapshot intact.
    """
    stop = iso(end)
    mode_filter = (" AND e.pay_mode = ?" if pay_mode is not None
                   else " AND COALESCE(e.pay_mode, 'cash') != 'udhaar'")
    args = (shop_id, iso(start), stop, stop)
    if pay_mode is not None:
        args = (*args, pay_mode)
    rows = db.q(
        "SELECT e.* FROM ledger e WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.type = 'payment'"
        " AND COALESCE(e.pay_mode, 'cash') != 'udhaar'"
        " AND NOT EXISTS (SELECT 1 FROM ledger r"
        " WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)"
        f"{mode_filter} ORDER BY e.created_at, e.id", args,
    )
    return [dict(row) for row in rows]


def period_totals(ctx: Ctx, start: str) -> dict:
    return dict(ctx.db.one(
        "SELECT COALESCE(SUM(CASE WHEN type = 'credit' THEN amount_paise END), 0) AS udhaar_given,"
        " COALESCE(SUM(CASE WHEN type = 'payment' AND COALESCE(pay_mode, 'cash') != 'udhaar'"
        " THEN amount_paise END), 0) AS collected"
        " FROM ledger WHERE shop_id = ? AND reversed = 0 AND created_at >= ?", (ctx.shop_id, start)))


def record(ctx: Ctx, customer_id: int, kind: str, amount_paise: int, note: str, bill_id: int | None = None,
           at=None, *, reverses: int | None = None, delta: int | None = None,
           pay_mode: str | None = None, ref: str | None = None, notify: bool = True,
           non_cash_adjustment: bool = False) -> int:
    """Append an entry and notify features in the caller's transaction."""
    customer(ctx, customer_id)
    if type(amount_paise) is not int or not 0 < amount_paise <= 2**63 - 1:
        raise InvalidRecord("amount must be positive integer paise")
    if kind in {"credit", "opening"} and pay_mode not in {None, "udhaar"}:
        raise InvalidRecord("credit and opening balances use udhaar")
    if kind == "payment" and pay_mode not in {None, "cash", "upi"} and not (non_cash_adjustment and pay_mode == "udhaar"):
        raise InvalidRecord("payment uses cash or UPI")
    if kind not in {"credit", "opening", "payment", "reversal"}:
        raise InvalidRecord("unknown ledger entry type")
    if ref is not None and not isinstance(ref, str):
        raise InvalidRecord("payment reference must be text")
    pay_mode = pay_mode or {"credit": "udhaar", "opening": "udhaar", "payment": "cash"}.get(kind)
    if delta is None:
        delta = amount_paise if kind in {"opening", "credit"} else -amount_paise
    entry_id = ctx.db.run(
        "INSERT INTO ledger (shop_id, customer_id, type, amount_paise, delta_paise, pay_mode, ref, bill_id,"
        " note, reverses_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ctx.shop_id, customer_id, kind, amount_paise, delta, pay_mode, ref, bill_id, note, reverses, iso(at or ctx.now())),
    )
    event = {"credit": "credit_written", "payment": "payment_recorded"}.get(kind)
    if notify and event:
        ctx.shop.emit(event, customer_id=customer_id, amount_paise=amount_paise, pay_mode=pay_mode,
                      bill_id=bill_id, ledger_id=entry_id, ref=ref)
    return entry_id


def record_opening(ctx: Ctx, customer_id: int, opening_paise: int, note: str, *, at=None) -> int | None:
    """Bring forward old debt without booking a sale or collection."""
    if type(opening_paise) is int and opening_paise == 0:
        customer(ctx, customer_id)
        return None
    return record(ctx, customer_id, "opening", opening_paise, note, at=at)


def adjust_return(ctx: Ctx, customer_id: int, amount_paise: int, bill_id: int, at=None) -> int:
    """Credit returned goods to a khata without booking a cash or UPI collection."""
    return record(ctx, customer_id, "payment", amount_paise, "Maal wapas", bill_id, at,
                  pay_mode="udhaar", notify=False, non_cash_adjustment=True)


def write_off(ctx: Ctx, customer_id: int, amount_paise: int) -> int:
    """Reduce outstanding credit without recording a cash or UPI collection."""
    if amount_paise > ctx.shop.balance(customer_id):
        raise InvalidRecord("Write-off exceeds the outstanding balance")
    return record(ctx, customer_id, "payment", amount_paise, "Udhaar maaf",
                  pay_mode="udhaar", notify=False, non_cash_adjustment=True)


def reverse(ctx: Ctx, entry_id: int, note: str) -> int | None:
    row = ctx.db.one("SELECT * FROM ledger WHERE shop_id = ? AND id = ?", (ctx.shop_id, entry_id))
    if row is None or row["reversed"]:
        return
    reversal_id = record(ctx, row["customer_id"], "reversal", row["amount_paise"], note, row["bill_id"],
                         reverses=entry_id, delta=-row["delta_paise"], pay_mode=row["pay_mode"])
    ctx.db.run("UPDATE ledger SET reversed = 1 WHERE shop_id = ? AND id = ?", (ctx.shop_id, entry_id))
    return reversal_id
