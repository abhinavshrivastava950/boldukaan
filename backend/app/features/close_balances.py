"""Receipts whose brought-forward khata balance still needs the owner's input."""

from datetime import datetime

from ..db import iso
from ..services import InvalidRecord, credit


SCHEMA = """
CREATE TABLE IF NOT EXISTS galla_pending_balances (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    business_date TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    customer_name_hi TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    pay_mode TEXT NOT NULL CHECK (pay_mode IN ('cash', 'upi')),
    effective_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    inbox_id INTEGER,
    reference TEXT,
    payment_ledger_id INTEGER REFERENCES ledger(id),
    opening_ledger_id INTEGER REFERENCES ledger(id),
    resolved_at TEXT,
    reversed_at TEXT,
    FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id)
);
CREATE INDEX IF NOT EXISTS galla_pending_balances_shop_day ON galla_pending_balances(shop_id, business_date, id);
CREATE UNIQUE INDEX IF NOT EXISTS galla_pending_balances_inbox
    ON galla_pending_balances(shop_id, inbox_id)
    WHERE inbox_id IS NOT NULL AND resolved_at IS NULL AND reversed_at IS NULL;
"""


def _active(db, shop_id, where="", args=()):
    return [dict(row) for row in db.q(
        "SELECT * FROM galla_pending_balances WHERE shop_id = ? AND resolved_at IS NULL AND reversed_at IS NULL "
        f"{where} ORDER BY effective_at, id", (shop_id, *args))]


def pending_balances(ctx, day=None):
    records = _active(ctx.db, ctx.shop_id, "AND business_date = ?" if day else "", (day,) if day else ())
    return [{"id": row["id"], "close_date": row["business_date"], "customer_name": row["customer_name"],
             "customer_name_hi": row["customer_name_hi"], "collected_paise": row["amount_paise"],
             "method": row["pay_mode"]} for row in records]


def active_balance(ctx, pending_id):
    rows = _active(ctx.db, ctx.shop_id, "AND id = ?", (pending_id,))
    return rows[0] if rows else None


def receipts(db, shop_id, start, end, pay_mode):
    return _active(db, shop_id, "AND pay_mode = ? AND effective_at BETWEEN ? AND ?",
                   (pay_mode, iso(start), iso(end)))


def reserves_inbox(ctx, inbox_id):
    return ctx.db.one("""SELECT 1 FROM galla_pending_balances WHERE shop_id = ? AND inbox_id = ?
        AND resolved_at IS NULL AND reversed_at IS NULL""", (ctx.shop_id, inbox_id)) is not None


def defer(ctx, day, row, pay_mode, at, *, inbox_id=None, reference=None):
    return ctx.db.run("""INSERT INTO galla_pending_balances
        (shop_id, business_date, customer_name, customer_name_hi, amount_paise, pay_mode, effective_at,
         created_at, inbox_id, reference)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ctx.shop_id, day, row["new_name"], row["new_name_hi"], row["amount_paise"], pay_mode,
         iso(at), iso(ctx.now()), inbox_id, reference))


def cancel(ctx, pending_id):
    return ctx.db.one("""
        UPDATE galla_pending_balances SET reversed_at = ?
        WHERE shop_id = ? AND id = ? AND resolved_at IS NULL AND reversed_at IS NULL RETURNING id
    """, (iso(ctx.now()), ctx.shop_id, pending_id))


def resolve(ctx, row, customer_id, prior_balance_paise, *, add_opening):
    cutoff = datetime.fromisoformat(row["effective_at"])
    opening_id = credit.record_opening(ctx, customer_id, prior_balance_paise, "Pehle ka udhaar", at=cutoff) if add_opening else None
    payment_id = credit.record(ctx, customer_id, "payment", row["amount_paise"], "Purana udhaar jama",
                               at=cutoff, pay_mode=row["pay_mode"], ref=row["reference"])
    if not ctx.db.one("""
        UPDATE galla_pending_balances SET resolved_at = ?, opening_ledger_id = ?, payment_ledger_id = ?
        WHERE shop_id = ? AND id = ? AND resolved_at IS NULL AND reversed_at IS NULL RETURNING id
    """, (iso(ctx.now()), opening_id, payment_id, ctx.shop_id, row["id"])):
        raise InvalidRecord("pending balance changed")
    return payment_id


def undo_resolution(ctx, pending_id):
    row = ctx.db.one("""
        SELECT * FROM galla_pending_balances WHERE shop_id = ? AND id = ?
        AND resolved_at IS NOT NULL AND reversed_at IS NULL
    """, (ctx.shop_id, pending_id))
    if not row:
        raise InvalidRecord("pending balance changed")
    for ledger_id in (row["payment_ledger_id"], row["opening_ledger_id"]):
        if ledger_id is not None and credit.reverse(ctx, ledger_id, "Pehle ka hisaab radd") is None:
            raise InvalidRecord("ledger changed")
    ctx.db.run("""UPDATE galla_pending_balances SET resolved_at = NULL, opening_ledger_id = NULL, payment_ledger_id = NULL
        WHERE shop_id = ? AND id = ?""", (ctx.shop_id, pending_id))
