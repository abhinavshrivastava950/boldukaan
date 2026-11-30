"""Append-only evidence for a shop's daily close."""

import json

from ..db import iso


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


def cash_additions(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT e.* FROM galla_cash_additions e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM galla_cash_additions r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id
    """, (shop_id, iso(start), iso(end), iso(end)))]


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
