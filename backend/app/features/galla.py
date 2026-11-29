"""Cash drawer entries and traceable daily reconciliation."""

import json
from datetime import timedelta

from ..db import IST, iso
from .expenses import expense_entries, has_phrase, spoken_amount


SCHEMA = """
CREATE TABLE IF NOT EXISTS drawer_entries (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    kind TEXT NOT NULL CHECK (kind IN ('opening', 'payout', 'count')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    note TEXT NOT NULL DEFAULT '',
    reconciliation TEXT,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES drawer_entries(shop_id, id)
);
CREATE INDEX IF NOT EXISTS drawer_shop_time ON drawer_entries(shop_id, created_at);
"""


def day_start(at):
    return at.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)


def parse_drawer(tokens):
    if has_phrase(tokens, "galle se"):
        kind = "payout"
    elif has_phrase(tokens, "galle mein") and any(
        has_phrase(tokens, phrase) for phrase in ("hisaab milao", "milaan", "gino", "hai")
    ):
        kind = "count"
    elif has_phrase(tokens, "aaj ka galla") or (
        has_phrase(tokens, "galle mein") and any(
            has_phrase(tokens, word) for word in ("shuru", "शुरू", "opening")
        )
    ):
        kind = "opening"
    else:
        return None
    return {"kind": kind, "amount_paise": spoken_amount(tokens)}


def _active_entries(db, shop_id, at):
    return [dict(row) for row in db.q("""SELECT e.* FROM drawer_entries e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM drawer_entries r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(day_start(at)), iso(at), iso(at)))]


def sale_payments(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT p.*, b.created_at FROM bills b
        JOIN bill_payments p ON p.bill_id = b.id
        WHERE b.shop_id = ? AND b.created_at BETWEEN ? AND ?
        AND (b.status = 'closed' OR b.voided_at > ?)
        ORDER BY b.created_at, b.id, p.mode""", (shop_id, iso(start), iso(end), iso(end)))]


def repayments(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT e.* FROM ledger e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.type = 'payment'
        AND NOT EXISTS (SELECT 1 FROM ledger r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(start), iso(end), iso(end)))]


def register_cash(db, shop_id, at, kind, amount_paise, note=""):
    """Record a confirmed opening, payout or count in the caller's transaction."""
    if kind not in ("opening", "payout", "count"):
        raise ValueError("Unknown drawer entry")
    if type(amount_paise) is not int or not int(kind == "payout") <= amount_paise <= 2**63 - 1:
        raise ValueError("Enter a valid cash amount in paise")
    if kind == "opening":
        row = db.one("""INSERT INTO drawer_entries (shop_id, kind, amount_paise, note, created_at)
            SELECT ?, 'opening', ?, ?, ? WHERE NOT EXISTS (
                SELECT 1 FROM drawer_entries e
                WHERE e.shop_id = ? AND e.kind = 'opening' AND e.created_at >= ?
                AND e.created_at < ? AND e.reverses_id IS NULL
                AND NOT EXISTS (SELECT 1 FROM drawer_entries r
                    WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id)
            ) RETURNING id""", (shop_id, amount_paise, note, iso(at), shop_id,
                                 iso(day_start(at)), iso(day_start(at) + timedelta(days=1))))
        return row["id"] if row else None
    reconciliation = None
    if kind == "count":
        report = drawer_report(db, shop_id, at)
        reconciliation = json.dumps({"lines": report["lines"],
                                     "expected_paise": report["expected_paise"],
                                     "difference_paise": amount_paise - report["expected_paise"]})
    return db.run("""INSERT INTO drawer_entries
        (shop_id, kind, amount_paise, note, created_at, reconciliation) VALUES (?, ?, ?, ?, ?, ?)""",
        (shop_id, kind, amount_paise, note, iso(at), reconciliation))


def reverse_cash(db, shop_id, entry_id, at):
    row = db.one("""INSERT INTO drawer_entries
        (shop_id, kind, amount_paise, note, created_at, reverses_id)
        SELECT shop_id, kind, amount_paise, note, ?, id FROM drawer_entries
        WHERE shop_id = ? AND id = ? AND reverses_id IS NULL AND created_at <= ?
        ON CONFLICT (shop_id, reverses_id) DO NOTHING RETURNING id""",
        (iso(at), shop_id, entry_id, iso(at)))
    return row["id"] if row else None


def drawer_report(db, shop_id, at):
    start = day_start(at)
    entries = _active_entries(db, shop_id, at)
    opening = [row for row in entries if row["kind"] == "opening"]
    payouts = [{"source": "drawer", **row} for row in entries if row["kind"] == "payout"]
    payouts.extend({"source": "expense", **row} for row in expense_entries(db, shop_id, start, at)
                   if row["pay_mode"] == "cash")
    payouts.sort(key=lambda row: (row["created_at"], row["source"], row["id"]))
    groups = {
        "opening": opening,
        "cash_sales": [r for r in sale_payments(db, shop_id, start, at) if r["mode"] == "cash"],
        "cash_repayments": [r for r in repayments(db, shop_id, start, at) if r["pay_mode"] == "cash"],
        "payouts": payouts,
    }
    lines = {key: {"entries": rows, "amount_paise": sum(row["amount_paise"] for row in rows)}
             for key, rows in groups.items()}
    expected = (lines["opening"]["amount_paise"] + lines["cash_sales"]["amount_paise"]
                + lines["cash_repayments"]["amount_paise"] - lines["payouts"]["amount_paise"])
    latest_count = next((row for row in reversed(entries) if row["kind"] == "count"), None)
    if latest_count:
        snapshot = json.loads(latest_count.pop("reconciliation"))
        latest_count.update(snapshot)
    return {"start": iso(start), "end": iso(at), "lines": lines, "expected_paise": expected,
            "latest_count": latest_count}
