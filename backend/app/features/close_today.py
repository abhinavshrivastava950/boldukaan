"""Append-only evidence for a shop's daily close."""

import json
from datetime import date, datetime, timedelta

from ..db import IST, iso


CASH_ADDITIONS = {
    "owner_cash": "Maalik ne nakad rakhe",
    "supplier_refund": "Supplier se nakad wapas",
}
CASH_FACTORS = {"counted": 1, "opening": -1, "payouts": 1, "cash_repayments": -1,
                "owner_cash": -1, "supplier_refund": -1}
SHORTFALL_REASONS = {
    "expense": ("Kharcha", "खर्चा", "Expense"),
    "withdrawal": ("Ghar le gaye", "घर ले गए", "Took cash home"),
    "supplier": ("Supplier ko diya", "सप्लायर को दिया", "Paid a supplier"),
    "unknown": ("Pata nahi", "पता नहीं", "I don't know"),
}


SCHEMA = """
CREATE TABLE IF NOT EXISTS galla_cash_additions (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    kind TEXT NOT NULL CHECK (kind IN ('owner_cash', 'supplier_refund')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES galla_cash_additions(shop_id, id)
);
CREATE INDEX IF NOT EXISTS galla_cash_additions_day ON galla_cash_additions(shop_id, created_at);
CREATE TABLE IF NOT EXISTS galla_close_records (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    business_date TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('draft', 'close', 'correction', 'reversal')),
    root_id INTEGER,
    evidence TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (root_id IS NOT NULL OR kind IN ('draft', 'close')),
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, root_id) REFERENCES galla_close_records(shop_id, id)
);
CREATE INDEX IF NOT EXISTS galla_close_records_day ON galla_close_records(shop_id, business_date, id);
CREATE INDEX IF NOT EXISTS galla_close_records_root ON galla_close_records(shop_id, root_id, id);
"""


def add_cash(db, shop_id, at, kind, amount_paise, note=""):
    if kind not in ("owner_cash", "supplier_refund") or type(amount_paise) is not int or not 0 < amount_paise < 2**63:
        raise ValueError("Invalid cash addition")
    return db.run("""INSERT INTO galla_cash_additions (shop_id, kind, amount_paise, note, created_at)
        VALUES (?, ?, ?, ?, ?)""", (shop_id, kind, amount_paise, note, iso(at)))


def reverse_added_cash(db, shop_id, entry_id, at):
    return db.one("""INSERT INTO galla_cash_additions (shop_id, kind, amount_paise, note, created_at, reverses_id)
        SELECT shop_id, kind, amount_paise, note, ?, id FROM galla_cash_additions
        WHERE shop_id = ? AND id = ? AND reverses_id IS NULL AND created_at <= ?
        ON CONFLICT (shop_id, reverses_id) DO NOTHING RETURNING id
    """, (iso(at), shop_id, entry_id, iso(at)))


def cash_additions(db, shop_id, start, end, *, as_of=None):
    return [dict(row) for row in db.q("""SELECT e.* FROM galla_cash_additions e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM galla_cash_additions r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id
    """, (shop_id, iso(start), iso(end), iso(as_of or end)))]


def _record(row):
    return dict(row, root_id=row["root_id"] or row["id"], evidence=json.loads(row["evidence"])) if row else None


def close_history(db, shop_id, record_id):
    root = db.one("SELECT id, root_id FROM galla_close_records WHERE shop_id = ? AND id = ?", (shop_id, record_id))
    if not root:
        return []
    root_id = root["root_id"] or root["id"]
    return [_record(row) for row in db.q("""SELECT * FROM galla_close_records
        WHERE shop_id = ? AND (id = ? OR root_id = ?) ORDER BY id
    """, (shop_id, root_id, root_id))]


def latest_close(db, shop_id, business_date):
    return _record(db.one("""SELECT e.* FROM galla_close_records e
        WHERE e.shop_id = ? AND e.business_date = ? AND e.kind != 'reversal'
        AND NOT EXISTS (SELECT 1 FROM galla_close_records later
            WHERE later.shop_id = e.shop_id AND later.root_id = COALESCE(e.root_id, e.id) AND later.id > e.id)
        ORDER BY e.id DESC LIMIT 1
    """, (shop_id, business_date)))


def append_close(db, shop_id, at, business_date, kind, evidence, *, previous=None):
    """Append to the reviewed version. A stale preview cannot replace newer evidence."""
    transitions = {"draft": {"draft", "close", "reversal"}, "close": {"correction", "reversal"},
                   "correction": {"correction", "reversal"}}
    root_id = None
    with db.transaction():
        if previous is not None:
            history = close_history(db, shop_id, previous)
            latest = history[-1] if history else None
            if (not latest or latest["id"] != previous or latest["business_date"] != business_date
                    or kind not in transitions.get(latest["kind"], ())):
                raise ValueError("Close changed after review")
            root_id = latest["root_id"]
        elif kind not in ("draft", "close"):
            raise ValueError("A revision needs an existing close")
        return db.run("""INSERT INTO galla_close_records
            (shop_id, business_date, kind, root_id, evidence, created_at) VALUES (?, ?, ?, ?, ?, ?)
        """, (shop_id, business_date, kind, root_id, json.dumps(evidence, ensure_ascii=False), iso(at)))


def day_receipts(ctx, day, now):
    from .upi import received_entries

    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), IST)
    end = min(start + timedelta(days=1, seconds=-1), now)
    return received_entries(ctx, start, end, classified_at=now)


def statement_evidence(ctx, day, now):
    from .upi import StatementEntry, parse_statement_csv, received_entries, reconcile_statement

    snapshot = ctx.db.one("""SELECT id, csv FROM upi_statements WHERE shop_id = ? AND created_at <= ?
        ORDER BY id DESC LIMIT 1""", (ctx.shop_id, iso(now)))
    if not snapshot:
        return {}, []
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), IST)
    receipts = received_entries(ctx, start - timedelta(days=1), min(start + timedelta(days=2), now),
                                classified_at=now)
    books = [StatementEntry(row["receipt_id"], row["amount_paise"], datetime.fromisoformat(row["created_at"]),
                            row["reference"]) for row in receipts]
    result = reconcile_statement(parse_statement_csv(snapshot["csv"]), books)

    def as_evidence(entry):
        return {"statement_id": snapshot["id"], "reference": entry.reference, "amount_paise": entry.amount_paise,
                "created_at": iso(entry.timestamp)}

    return ({book.id: as_evidence(entry) for entry, book in result.matched},
            [as_evidence(entry) for entry in result.statement_only if entry.timestamp.astimezone(IST).date().isoformat() == day])


def evidence(ctx, day, now, cash_lines, udhaar_given_paise, cash_checked, shortfall=None):
    from .upi import close_upi_summary

    receipts = day_receipts(ctx, day, now)
    amounts = close_upi_summary(receipts)
    cash = None
    missing = 0
    if cash_lines["counted"]["entries"] and cash_lines["opening"]["entries"]:
        cash = sum(factor * cash_lines[key]["amount_paise"] for key, factor in CASH_FACTORS.items())
        if cash < 0:
            missing = -cash
            recorded = cash_lines.get("cash_shortfall", {}).get("entries")
            detail = recorded[0] if recorded else shortfall
            if detail and detail["amount_paise"] == missing and detail["reason"] in SHORTFALL_REASONS:
                line = {**detail, "note": SHORTFALL_REASONS[detail["reason"]][0]}
                cash_lines = dict(cash_lines, cash_shortfall={"entries": [line], "amount_paise": missing})
                cash = 0
            else:
                cash = None
    questions = []
    if not cash_lines["opening"]["entries"]:
        questions.append("Galle ki shuru ki rakam boliye.")
    if not cash_lines["counted"]["entries"]:
        questions.append("Galle ki aakhiri ginti boliye.")
    if missing and cash is None:
        questions.append("Kam nakad ka kaaran batayein.")
    for key, label in CASH_ADDITIONS.items():
        if key not in cash_checked and not cash_lines[key]["entries"]:
            questions.append(f"{label}? Rakam batayein, ya nahi boliye.")
    if amounts["unclassified_paise"]:
        questions.append("UPI ko bikri ya purane udhaar mein rakhein.")
    matched, statement_only = statement_evidence(ctx, day, now)
    if statement_only:
        questions.append("Statement ki bina-mili UPI entries check karein.")
    fields = ("receipt_id", "source", "id", "reference", "created_at", "amount_paise", "sale_paise",
              "old_udhaar_paise", "unclassified_paise", "matched", "classification_id")
    return {"cash_lines": cash_lines, "receipts": [{**{key: row[key] for key in fields},
                                                      "statement_match": matched.get(row["receipt_id"])}
                                                     for row in receipts],
            "statement_only": statement_only,
            "cash_paise": cash, "estimated_paid_sales_paise": None if cash is None else cash + amounts["sale_paise"],
            "shortfall_paise": missing,
            "udhaar_given_paise": udhaar_given_paise, "cash_checked": sorted(cash_checked),
            "questions": questions, **amounts}
