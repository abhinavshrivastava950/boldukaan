"""Shelf expiry records and inventory alerts for the stock feature."""

from datetime import date, timedelta

from ..db import iso


SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_expiries (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    expires_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES stock_expiries(shop_id, id)
);
CREATE INDEX IF NOT EXISTS stock_expiries_by_date ON stock_expiries(shop_id, expires_on);
"""

ALERT_DAYS = 7
DEAD_STOCK_DAYS = 30
ACTIVE = """e.reverses_id IS NULL AND NOT EXISTS (
    SELECT 1 FROM stock_expiries r WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id)"""
MONTHS_HI = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
             "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")


def expiry_labels(expires_on):
    day = date.fromisoformat(expires_on)
    return (f"{day.day} {day:%b %Y}", f"{day.day} {MONTHS_HI[day.month - 1]} {day.year}")


def record_expiry(ctx, product_id, expires_on):
    if ctx.db.one(
        f"""SELECT 1 FROM stock_expiries e WHERE e.shop_id = ? AND e.product_id = ?
            AND e.expires_on = ? AND {ACTIVE}""", (ctx.shop_id, product_id, expires_on),
    ):
        return None
    return ctx.db.run(
        "INSERT INTO stock_expiries (shop_id, product_id, expires_on, created_at) VALUES (?, ?, ?, ?)",
        (ctx.shop_id, product_id, expires_on, iso(ctx.now())),
    )


def reverse_expiry(ctx, entry_id):
    row = ctx.db.one(
        f"SELECT e.product_id, e.expires_on FROM stock_expiries e WHERE e.shop_id = ? AND e.id = ? AND {ACTIVE}",
        (ctx.shop_id, entry_id),
    )
    if row:
        ctx.db.run(
            "INSERT INTO stock_expiries (shop_id, product_id, expires_on, created_at, reverses_id) VALUES (?, ?, ?, ?, ?)",
            (ctx.shop_id, row["product_id"], row["expires_on"], iso(ctx.now()), entry_id),
        )


def expiry_alerts(ctx, today):
    rows = ctx.db.q(
        f"""SELECT e.id, e.product_id, e.expires_on, p.name, p.name_hi
            FROM stock_expiries e JOIN products p ON p.shop_id = e.shop_id AND p.id = e.product_id
            WHERE e.shop_id = ? AND p.archived = 0 AND e.expires_on <= ? AND {ACTIVE}
            ORDER BY e.expires_on, p.name, e.id""",
        (ctx.shop_id, (today + timedelta(days=ALERT_DAYS)).isoformat()),
    )
    return [dict(row, days_left=(date.fromisoformat(row["expires_on"]) - today).days) for row in rows]


def dead_stock(ctx, at):
    """Products still on the shelf with no completed bill sale in the window."""
    cutoff = iso(at - timedelta(days=DEAD_STOCK_DAYS))
    rows = ctx.db.q(
        """WITH sold AS (
            SELECT i.product_id, MAX(b.created_at) AS last_sale
            FROM bills b JOIN bill_items i ON i.shop_id = b.shop_id AND i.bill_id = b.id
            WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at <= ?
            GROUP BY i.product_id
        ), aged_shelf AS (
            SELECT m.product_id FROM stock_movements m
            WHERE m.shop_id = ? AND m.created_at <= ? AND m.type IN ('stock_in', 'adjust')
              AND NOT EXISTS (
                SELECT 1 FROM stock_movements r WHERE r.shop_id = m.shop_id
                  AND r.ref_type IN ('movement', 'stock_movement') AND r.ref_id = m.id AND r.type = 'reversal'
              )
            UNION
            SELECT b.product_id FROM purchases b
            WHERE b.shop_id = ? AND b.created_at <= ? AND b.qty > 0
              AND NOT EXISTS (SELECT 1 FROM purchases r WHERE r.shop_id = b.shop_id AND r.reverses_id = b.id)
            UNION
            SELECT product_id FROM product_price_history
            WHERE shop_id = ? AND created_at <= ? AND before_paise IS NULL AND reverses_id IS NULL
        )
        SELECT p.id, p.name, p.name_hi, p.stock, p.unit, sold.last_sale
        FROM products p LEFT JOIN sold ON sold.product_id = p.id
        WHERE p.shop_id = ? AND p.archived = 0 AND p.stock > 0
          AND (sold.last_sale < ? OR
              (sold.last_sale IS NULL AND p.id IN (SELECT product_id FROM aged_shelf)))
        ORDER BY p.name COLLATE NOCASE, p.id""",
        (ctx.shop_id, iso(at), ctx.shop_id, cutoff, ctx.shop_id, cutoff, ctx.shop_id, cutoff, ctx.shop_id, cutoff),
    )
    return [dict(row) for row in rows]
