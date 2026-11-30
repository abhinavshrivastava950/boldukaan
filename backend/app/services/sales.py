"""Bill items, payments, sales history and reversals."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from ..db import Database, iso
from ..fmt import line_amount, qty_label
from . import InvalidRecord, credit, inventory

if TYPE_CHECKING:
    from ..features import Ctx


def charge_for(product: dict, qty: float) -> int:
    return product["bill_line_paise"] if "bill_line_paise" in product else line_amount(qty, product["price_paise"])


def total_for(lines: list[tuple[dict, float]]) -> int:
    return sum(charge_for(product, qty) for product, qty in lines)


def close(ctx: Ctx, lines: list[tuple[dict, float]], customer_id: int | None, payments: list[dict],
          at=None, *, adjust_stock: bool = True, label: str | None = None) -> int:
    at = at or ctx.now()
    amounts = [charge_for(product, qty) for product, qty in lines]
    total = sum(amounts)
    modes = {part.get("mode") for part in payments}
    if not lines or not payments or len(modes) != len(payments) or modes - {"cash", "upi", "udhaar"}:
        raise InvalidRecord("bill needs items and distinct supported payment modes")
    if any(type(part.get("amount_paise")) is not int or part["amount_paise"] < 0 for part in payments):
        raise InvalidRecord("bill payments must be non-negative integer paise")
    if sum(part["amount_paise"] for part in payments) != total:
        raise InvalidRecord("bill payments must match the total")
    for part in payments:
        if part.get("ref") is not None and not isinstance(part["ref"], str):
            raise InvalidRecord("payment reference must be text")
        if part["mode"] == "udhaar" and (customer_id is None or part["amount_paise"] == 0):
            raise InvalidRecord("an udhaar payment needs a customer and a positive amount")

    bill_id = ctx.db.run(
        "INSERT INTO bills (shop_id, customer_id, status, total_paise, label, created_at)"
        " VALUES (?, ?, 'closed', ?, ?, ?)", (ctx.shop_id, customer_id, total, label, iso(at)),
    )
    movement_ids = []
    for (product, qty), amount in zip(lines, amounts):
        quantity_known = product.get("quantity_known", True)
        ctx.db.run(
            "INSERT INTO bill_items (shop_id, bill_id, product_id, qty, unit_price_paise, line_paise, quantity_known)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ctx.shop_id, bill_id, product["id"], qty, product["price_paise"], amount, quantity_known),
        )
        if adjust_stock and quantity_known:
            movement = inventory.move(ctx, product["id"], "sale", -qty, ref_type="bill", ref_id=bill_id, at=at)
            movement_ids.append(movement["id"])
    ledger_id = None
    for payment in payments:
        mode, amount = payment["mode"], payment["amount_paise"]
        ctx.db.run("INSERT INTO bill_payments (shop_id, bill_id, mode, amount_paise, ref) VALUES (?, ?, ?, ?, ?)",
                   (ctx.shop_id, bill_id, mode, amount, payment.get("ref")))
        if mode == "udhaar":
            note = ", ".join(f"{qty_label(qty, product['unit'])} {product['name']}"
                             if product.get("quantity_known", True) else product["name"] for product, qty in lines)
            ledger_id = credit.record(ctx, customer_id, "credit", amount, note, bill_id, at,
                                      pay_mode="udhaar", notify=adjust_stock)
    if adjust_stock:
        ctx.shop.emit("bill_closed", bill_id=bill_id, payments=payments, total_paise=total, customer_id=customer_id,
                      ledger_id=ledger_id, movement_ids=movement_ids)
    return bill_id


def void(ctx: Ctx, bill_id: int) -> list[dict]:
    args = (ctx.shop_id, bill_id)
    if not ctx.db.one("SELECT id FROM bills WHERE shop_id = ? AND id = ? AND status = 'closed'", args):
        return []
    if ctx.db.one("""SELECT 1 FROM counter_returns r
        WHERE r.shop_id = ? AND r.source_bill_id = ? AND r.reverses_id IS NULL AND NOT EXISTS (
            SELECT 1 FROM counter_returns x WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id
        )""", args):
        raise InvalidRecord("reverse the return before voiding its original purchase")
    ledger_ids = []
    for row in ctx.db.q("SELECT id FROM ledger WHERE shop_id = ? AND bill_id = ? AND type = 'credit'", args):
        reversal_id = credit.reverse(ctx, row["id"], "Galti sudhaari: bill radd")
        if reversal_id is not None:
            ledger_ids.append(reversal_id)
    at = ctx.now()
    movements = ctx.db.q(
        "SELECT product_id, qty FROM stock_movements WHERE shop_id = ? AND ref_id = ?"
        " AND ref_type = 'bill' AND type = 'sale'", args)
    movement_ids = []
    for row in movements:
        movement = inventory.move(ctx, row["product_id"], "reversal", -row["qty"],
                                  ref_type="bill", ref_id=bill_id, at=at)
        movement_ids.append(movement["id"])
    ctx.db.run("UPDATE bills SET status = 'void', voided_at = ? WHERE shop_id = ? AND id = ?", (iso(at), *args))
    payments = [dict(row) for row in ctx.db.q(
        "SELECT mode, amount_paise, ref FROM bill_payments WHERE shop_id = ? AND bill_id = ? ORDER BY id", args)]
    ctx.shop.emit("bill_voided", bill_id=bill_id, payments=payments, ledger_ids=ledger_ids, movement_ids=movement_ids)
    return [dict(row) for row in ctx.db.q("SELECT * FROM bill_items WHERE shop_id = ? AND bill_id = ? ORDER BY id", args)]


def _period(shop_id: int, start: str | None, stop: str | None) -> tuple[str, tuple]:
    filters, values = ["b.shop_id = ?"], [shop_id]
    if start is not None:
        filters.append("b.created_at >= ?")
        values.append(start)
    if stop is not None:
        filters.append("b.created_at < ?")
        values.append(stop)
    return " AND ".join(filters), tuple(values)


def payment_entries(db: Database, shop_id: int, start: datetime, end: datetime, *,
                    pay_mode: str | None = None) -> list[dict]:
    """Return itemised bill payments still active at the inclusive reporting cutoff."""
    return _payment_entries(db, shop_id, start, end, pay_mode=pay_mode, as_of_cutoff=True)


def _payment_entries(db: Database, shop_id: int, start: datetime, end: datetime, *,
                     pay_mode: str | None = None, as_of_cutoff: bool) -> list[dict]:
    stop = iso(end)
    bill_filter = "(b.status = 'closed' OR b.voided_at > ?)" if as_of_cutoff else "b.status = 'closed'"
    mode_filter = " AND p.mode = ?" if pay_mode is not None else ""
    args = (shop_id, iso(start), stop)
    if as_of_cutoff:
        args = (*args, stop)
    if pay_mode is not None:
        args = (*args, pay_mode)
    rows = db.q(
        "SELECT p.*, b.created_at FROM bills b JOIN bill_payments p ON p.bill_id = b.id AND p.shop_id = b.shop_id"
        f" WHERE b.shop_id = ? AND b.created_at BETWEEN ? AND ? AND {bill_filter}"
        f"{mode_filter} ORDER BY b.created_at, b.id, p.mode", args,
    )
    payments = [dict(row) for row in rows]
    refunds = _refund_entries(db, shop_id, iso(start), stop, pay_mode=pay_mode,
                              inclusive=True, as_of_cutoff=as_of_cutoff)
    return sorted([*payments, *refunds], key=lambda row: (row["created_at"], row["bill_id"] or 0, row["mode"]))


def _refund_entries(db: Database, shop_id: int, start: str | None, stop: str | None, *,
                    pay_mode: str | None = None, inclusive: bool = False, as_of_cutoff: bool = False) -> list[dict]:
    filters = ["r.shop_id = ?", "r.reverses_id IS NULL", "r.mode IN ('cash', 'udhaar')"]
    args = [shop_id]
    if start is not None:
        filters.append("r.created_at >= ?")
        args.append(start)
    if stop is not None:
        filters.append("r.created_at <= ?" if inclusive else "r.created_at < ?")
        args.append(stop)
    if pay_mode is not None:
        filters.append("r.mode = ?")
        args.append(pay_mode)
    reversal_cutoff = " AND x.created_at <= ?" if as_of_cutoff else ""
    if as_of_cutoff:
        args.append(stop)
    rows = db.q(f"""SELECT r.id, r.id AS return_id, r.source_bill_id AS bill_id, r.mode,
        -r.amount_paise AS amount_paise, r.created_at, NULL AS ref
        FROM counter_returns r WHERE {' AND '.join(filters)} AND NOT EXISTS (
            SELECT 1 FROM counter_returns x WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id{reversal_cutoff}
        )""", tuple(args))
    return [dict(row) for row in rows]


def payments_by_mode(db: Database, shop_id: int, start: datetime, end: datetime) -> dict:
    """Total closed, non-void bill payments by mode and return their trace rows."""
    totals = {"cash_paise": 0, "upi_paise": 0, "udhaar_paise": 0}
    entries = []
    for row in _payment_entries(db, shop_id, start, end, as_of_cutoff=False):
        totals[f"{row['mode']}_paise"] += row["amount_paise"]
        entries.append({key: row[key] for key in ("bill_id", "mode", "amount_paise", "created_at", "return_id")
                        if key in row})
    return {**totals, "entries": entries}


def summary(ctx: Ctx, start: str | None = None, stop: str | None = None) -> dict:
    period, args = _period(ctx.shop_id, start, stop)
    closed = f"{period} AND b.status = 'closed'"
    totals = ctx.db.one(f"SELECT COALESCE(SUM(b.total_paise), 0) AS sales_total_paise, COUNT(*) AS bills_count"
                        f" FROM bills b WHERE {closed}", args)
    payments = {"cash": 0, "upi": 0, "udhaar": 0}
    for row in ctx.db.q(
        "SELECT p.mode, SUM(p.amount_paise) AS amount FROM bill_payments p"
        " JOIN bills b ON b.shop_id = p.shop_id AND b.id = p.bill_id"
        f" WHERE {closed} GROUP BY p.mode", args,
    ):
        payments[row["mode"]] = row["amount"]
    total = totals["sales_total_paise"]
    for refund in _refund_entries(ctx.db, ctx.shop_id, start, stop):
        amount = refund["amount_paise"]
        payments[refund["mode"]] += amount
        total += amount
    return dict(totals, sales_total_paise=total, payments_paise=payments)


def daily(ctx: Ctx, days: int) -> list[dict]:
    end = ctx.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = end - timedelta(days=days)
    rows = ctx.db.q("""
        WITH period AS (
            SELECT shop_id, id, substr(created_at, 1, 10) AS date, total_paise
            FROM bills WHERE shop_id = ? AND status = 'closed' AND created_at >= ? AND created_at < ?
        ), totals AS (
            SELECT date, SUM(total_paise) AS total_paise, COUNT(*) AS bills FROM period GROUP BY date
        ), payments AS (
            SELECT date, mode, SUM(amount_paise) AS amount FROM bill_payments
            JOIN period ON period.shop_id = bill_payments.shop_id AND period.id = bill_payments.bill_id
            GROUP BY date, mode
        )
        SELECT date, total_paise, bills,
            COALESCE(MAX(CASE WHEN mode = 'cash' THEN amount END), 0) AS cash_paise,
            COALESCE(MAX(CASE WHEN mode = 'upi' THEN amount END), 0) AS upi_paise,
            COALESCE(MAX(CASE WHEN mode = 'udhaar' THEN amount END), 0) AS udhaar_paise
        FROM totals LEFT JOIN payments USING (date) GROUP BY date
        """, (ctx.shop_id, iso(start), iso(end)))
    by_day = {row["date"]: dict(row) for row in rows}
    for refund in _refund_entries(ctx.db, ctx.shop_id, iso(start), iso(end)):
        date = refund["created_at"][:10]
        day = by_day.setdefault(date, {"date": date, "total_paise": 0, "bills": 0,
                                       "cash_paise": 0, "upi_paise": 0, "udhaar_paise": 0})
        day["total_paise"] += refund["amount_paise"]
        day[f"{refund['mode']}_paise"] += refund["amount_paise"]
    result = []
    for offset in range(days):
        date = (start + timedelta(days=offset)).date().isoformat()
        result.append(by_day.get(date, {"date": date, "total_paise": 0, "bills": 0,
                                        "cash_paise": 0, "upi_paise": 0, "udhaar_paise": 0}))
    return result


def bills(ctx: Ctx, start: str | None = None, stop: str | None = None, *, limit: int = 100, offset: int = 0) -> list[dict]:
    period, args = _period(ctx.shop_id, start, stop)
    rows = ctx.db.q(f"SELECT b.* FROM bills b WHERE {period} ORDER BY b.created_at DESC, b.id DESC LIMIT ? OFFSET ?",
                    (*args, limit, offset))
    result = []
    for row in rows:
        bill_args = (ctx.shop_id, row["id"])
        items = ctx.db.q(
            "SELECT i.product_id, p.name, p.name_hi, p.unit, i.qty, i.unit_price_paise, i.line_paise, i.quantity_known"
            " FROM bill_items i JOIN products p ON p.shop_id = i.shop_id AND p.id = i.product_id"
            " WHERE i.shop_id = ? AND i.bill_id = ? ORDER BY i.id", bill_args)
        payments = ctx.db.q(
            "SELECT mode, amount_paise, ref FROM bill_payments WHERE shop_id = ? AND bill_id = ? ORDER BY id", bill_args)
        result.append(dict(row, items=[dict(item) for item in items], payments=[dict(part) for part in payments]))
    return result
