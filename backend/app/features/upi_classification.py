"""Append-only allocation of bank receipts for the no-bill close."""

from __future__ import annotations

from datetime import datetime

from . import Ctx
from ..db import iso
from ..services import credit


SCHEMA = """
CREATE TABLE IF NOT EXISTS upi_receipt_classifications (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    inbox_id INTEGER NOT NULL,
    sale_paise INTEGER NOT NULL CHECK (typeof(sale_paise) = 'integer' AND sale_paise >= 0),
    old_udhaar_paise INTEGER NOT NULL CHECK (typeof(old_udhaar_paise) = 'integer' AND old_udhaar_paise >= 0),
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES upi_receipt_classifications(shop_id, id)
);
CREATE INDEX IF NOT EXISTS upi_classifications_inbox ON upi_receipt_classifications(shop_id, inbox_id, id);
CREATE TABLE IF NOT EXISTS upi_classification_payment_postings (
    shop_id INTEGER NOT NULL,
    classification_id INTEGER NOT NULL,
    ledger_id INTEGER NOT NULL,
    PRIMARY KEY (shop_id, ledger_id),
    FOREIGN KEY (shop_id, classification_id) REFERENCES upi_receipt_classifications(shop_id, id),
    FOREIGN KEY (shop_id, ledger_id) REFERENCES ledger(shop_id, id)
);
CREATE INDEX IF NOT EXISTS upi_classification_postings_event
    ON upi_classification_payment_postings(shop_id, classification_id);
CREATE TABLE IF NOT EXISTS upi_classification_owner_transfers (
    shop_id INTEGER NOT NULL,
    classification_id INTEGER NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise > 0),
    PRIMARY KEY (shop_id, classification_id),
    FOREIGN KEY (shop_id, classification_id) REFERENCES upi_receipt_classifications(shop_id, id)
);
"""


def active_classifications(ctx: Ctx, cutoff: datetime) -> dict[int, dict]:
    rows = ctx.db.q("""
        SELECT c.id, c.inbox_id, c.sale_paise, c.old_udhaar_paise, COALESCE(o.amount_paise, 0) AS owner_paise
        FROM upi_receipt_classifications c
        LEFT JOIN upi_classification_owner_transfers o ON o.shop_id = c.shop_id AND o.classification_id = c.id
        WHERE c.shop_id = :shop AND c.created_at <= :cutoff AND c.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM upi_receipt_classifications r
                        WHERE r.shop_id = c.shop_id AND r.reverses_id = c.id AND r.created_at <= :cutoff)
        ORDER BY c.id
    """, {"shop": ctx.shop_id, "cutoff": iso(cutoff)})
    return {row["inbox_id"]: dict(row) for row in rows}


def append_classification(ctx: Ctx, inbox_id: int, sale_paise: int, old_udhaar_paise: int, owner_paise: int = 0) -> int:
    event_id = ctx.db.run("INSERT INTO upi_receipt_classifications"
                          " (shop_id, inbox_id, sale_paise, old_udhaar_paise, created_at) VALUES (?, ?, ?, ?, ?)",
                          (ctx.shop_id, inbox_id, sale_paise, old_udhaar_paise, iso(ctx.now())))
    if owner_paise:
        ctx.db.run("INSERT INTO upi_classification_owner_transfers VALUES (?, ?, ?)",
                   (ctx.shop_id, event_id, owner_paise))
    return event_id


def payment_postings(ctx: Ctx) -> list:
    return ctx.db.q("SELECT classification_id, ledger_id FROM upi_classification_payment_postings"
                    " WHERE shop_id = ? ORDER BY ledger_id", (ctx.shop_id,))


def post_payment(ctx: Ctx, event_id: int, customer_id: int, amount_paise: int, reference: str | None) -> int:
    ledger_id = credit.record(ctx, customer_id, "payment", amount_paise, "UPI purana udhaar",
                              pay_mode="upi", ref=reference)
    ctx.db.run("INSERT INTO upi_classification_payment_postings VALUES (?, ?, ?)",
               (ctx.shop_id, event_id, ledger_id))
    return ledger_id


def reverse_classification(ctx: Ctx, event_id: int) -> bool:
    reversal = ctx.db.one("""
        INSERT INTO upi_receipt_classifications (shop_id, inbox_id, sale_paise, old_udhaar_paise, created_at, reverses_id)
        SELECT shop_id, inbox_id, sale_paise, old_udhaar_paise, ?, id FROM upi_receipt_classifications
        WHERE shop_id = ? AND id = ? AND reverses_id IS NULL
        ON CONFLICT (shop_id, reverses_id) DO NOTHING RETURNING id
    """, (iso(ctx.now()), ctx.shop_id, event_id))
    return reversal is not None
