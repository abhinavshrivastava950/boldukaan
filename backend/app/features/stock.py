"""Shop-scoped inventory operations. Writes run inside the caller's transaction."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from urllib.parse import urlencode

from ..db import iso
from ..fmt import qty_label, qty_say
from ..lang.normalize import tokenize


SCHEMA = """
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    supplier TEXT,
    qty REAL NOT NULL CHECK (qty <> 0),
    total_paise INTEGER,
    unit_cost_paise INTEGER,
    previous_cost_paise INTEGER,
    reverses_id INTEGER REFERENCES purchases(id),
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, reverses_id)
);
CREATE INDEX IF NOT EXISTS purchases_product ON purchases(shop_id, product_id, id);
CREATE TABLE IF NOT EXISTS stock_pack_changes (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    previous_size REAL,
    previous_unit TEXT,
    UNIQUE (shop_id, purchase_id)
);
CREATE TABLE IF NOT EXISTS stock_reorder_changes (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    previous_level REAL NOT NULL,
    level REAL NOT NULL,
    reverses_id INTEGER REFERENCES stock_reorder_changes(id),
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, reverses_id)
);
"""


def name_key(name):
    return tuple(token.key for token in tokenize(name) if token.key and not token.sep)


def matching_products(products, name):
    """Return all exact alias matches so ambiguous names can be clarified."""
    key = name_key(name)
    return [
        p["id"] for p in products if key and any(
            name_key(alias) == key
            for alias in [p["name"], p.get("name_hi") or "", *p.get("aliases", [])]
        )
    ]


def product(db, shop_id, product_id):
    row = db.one("SELECT * FROM products WHERE shop_id = ? AND id = ?", (shop_id, product_id))
    if row is None:
        raise ValueError("unknown product")
    return row


def quantity(value, *, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("invalid quantity")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError("invalid quantity")
    return value


def in_product_unit(row, value, unit, sack_size=None):
    """Convert an explicit quantity. None means the sack weight is needed."""
    if unit is None or unit == row["unit"]:
        return value
    if unit == "bori" and row["unit"] == "kg":
        size = sack_size if sack_size is not None else (
            row["pack_size"] if row["pack_unit"] == "bori" else None
        )
        return value * quantity(size) if size is not None else None
    if row["pack_unit"] == unit and row["pack_size"]:
        return value / row["pack_size"]
    raise ValueError("unit does not match product")


def rounded_paise(value):
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def movement(db, shop_id, product_id, kind, delta, at, *, ref_type=None, ref_id=None, note=""):
    movement_id = db.run(
        "INSERT INTO stock_movements (shop_id, product_id, type, qty, ref_type, ref_id, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (shop_id, product_id, kind, delta, ref_type, ref_id, note, iso(at)),
    )
    db.run("UPDATE products SET stock = stock + ? WHERE shop_id = ? AND id = ?",
           (delta, shop_id, product_id))
    return movement_id


def receive_stock(db, shop_id, product_id, qty, at, *, total_paise=None, supplier=None, sack_size=None):
    """Apply an already confirmed purchase, with qty in the product's own unit."""
    row = product(db, shop_id, product_id)
    quantity(qty)
    if total_paise is not None and (type(total_paise) is not int or total_paise < 0):
        raise ValueError("invalid purchase amount")
    if sack_size is not None:
        quantity(sack_size)
        if row["unit"] != "kg":
            raise ValueError("sack weight requires a kg product")
    unit_cost = new_cost = None
    if total_paise is not None:
        old_qty = Decimal(str(max(row["stock"], 0))) if row["cost_paise"] is not None else Decimal(0)
        incoming = Decimal(str(qty))
        unit_cost = rounded_paise(Decimal(total_paise) / incoming)
        new_cost = rounded_paise(
            (old_qty * (row["cost_paise"] or 0) + total_paise) / (old_qty + incoming)
        )
    purchase_id = db.run(
        "INSERT INTO purchases (shop_id, product_id, supplier, qty, total_paise, unit_cost_paise,"
        " previous_cost_paise, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (shop_id, product_id, supplier, qty, total_paise, unit_cost, row["cost_paise"], iso(at)),
    )
    if new_cost is not None:
        db.run("UPDATE products SET cost_paise = ? WHERE shop_id = ? AND id = ?",
               (new_cost, shop_id, product_id))
    if sack_size is not None:
        db.run(
            "INSERT INTO stock_pack_changes (shop_id, product_id, purchase_id, previous_size, previous_unit)"
            " VALUES (?, ?, ?, ?, ?)",
            (shop_id, product_id, purchase_id, row["pack_size"], row["pack_unit"]),
        )
        db.run("UPDATE products SET pack_size = ?, pack_unit = 'bori' WHERE shop_id = ? AND id = ?",
               (sack_size, shop_id, product_id))
    return movement(db, shop_id, product_id, "stock_in", qty, at,
                    ref_type="purchase", ref_id=purchase_id)


def adjust_stock(db, shop_id, product_id, qty, at, *, damage=False):
    row = product(db, shop_id, product_id)
    quantity(qty, allow_zero=not damage)
    if damage and qty > row["stock"]:
        raise ValueError("damage exceeds available stock")
    delta = -qty if damage else qty - row["stock"]
    if delta == 0:
        return None
    return movement(db, shop_id, product_id, "adjust", delta, at,
                    note="damage" if damage else "count")


def record_replacement(db, shop_id, product_id, qty, at, resolution_id):
    product(db, shop_id, product_id)
    quantity(qty)
    existing = db.one(
        "SELECT id FROM stock_movements WHERE shop_id = ? AND ref_type = 'supplier_replacement'"
        " AND ref_id = ? AND type = 'stock_in'", (shop_id, resolution_id),
    )
    if existing:
        return None
    return movement(db, shop_id, product_id, "stock_in", qty, at,
                    ref_type="supplier_replacement", ref_id=resolution_id)


def reverse_movement(db, shop_id, movement_id, at):
    original = db.one(
        "SELECT * FROM stock_movements WHERE shop_id = ? AND id = ? AND type IN ('stock_in', 'adjust')",
        (shop_id, movement_id),
    )
    if not original:
        raise ValueError("unknown movement")
    if db.one("SELECT id FROM stock_movements WHERE shop_id = ? AND type = 'reversal'"
              " AND ref_type = 'stock_movement' AND ref_id = ?", (shop_id, movement_id)):
        return None
    pid = original["product_id"]
    row = product(db, shop_id, pid)
    if original["qty"] > 0 and row["stock"] < original["qty"] - 1e-9:
        raise ValueError("insufficient stock to undo")
    if original["ref_type"] == "purchase":
        reverse_purchase(db, shop_id, original["ref_id"], at)
    return movement(db, shop_id, pid, "reversal", -original["qty"], at,
                    ref_type="stock_movement", ref_id=movement_id, note="undo")


def reverse_purchase(db, shop_id, purchase_id, at):
    row = db.one("SELECT * FROM purchases WHERE shop_id = ? AND id = ?", (shop_id, purchase_id))
    pid = row["product_id"]
    pack = db.one("SELECT * FROM stock_pack_changes WHERE shop_id = ? AND purchase_id = ?",
                  (shop_id, purchase_id))
    if (row["total_paise"] is not None or pack) and db.one(
        "SELECT p.id FROM purchases p WHERE p.shop_id = ? AND p.product_id = ? AND p.id > ?"
        " AND p.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM purchases r"
        " WHERE r.shop_id = p.shop_id AND r.reverses_id = p.id)",
        (shop_id, pid, purchase_id),
    ):
        raise ValueError("undo newer purchases first")
    total = row["total_paise"]
    db.run(
        "INSERT INTO purchases (shop_id, product_id, supplier, qty, total_paise, unit_cost_paise,"
        " previous_cost_paise, reverses_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (shop_id, pid, row["supplier"], -row["qty"], -total if total is not None else None,
         row["unit_cost_paise"], None, purchase_id, iso(at)),
    )
    if total is not None:
        db.run("UPDATE products SET cost_paise = ? WHERE shop_id = ? AND id = ?",
               (row["previous_cost_paise"], shop_id, pid))
    if pack:
        db.run("UPDATE products SET pack_size = ?, pack_unit = ? WHERE shop_id = ? AND id = ?",
               (pack["previous_size"], pack["previous_unit"], shop_id, pid))


def set_reorder_level(db, shop_id, product_id, level, at):
    row = product(db, shop_id, product_id)
    quantity(level, allow_zero=True)
    return write_reorder_level(db, shop_id, product_id, row["reorder_level"], level, at)


def write_reorder_level(db, shop_id, product_id, previous, level, at, reverses_id=None):
    entry = db.run(
        "INSERT INTO stock_reorder_changes (shop_id, product_id, previous_level, level, reverses_id,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?)", (shop_id, product_id, previous, level, reverses_id, iso(at)),
    )
    db.run("UPDATE products SET reorder_level = ? WHERE shop_id = ? AND id = ?",
           (level, shop_id, product_id))
    return entry


def reverse_reorder_level(db, shop_id, entry_id, at):
    row = db.one(
        "SELECT * FROM stock_reorder_changes WHERE shop_id = ? AND id = ? AND reverses_id IS NULL",
        (shop_id, entry_id),
    )
    if row is None:
        raise ValueError("unknown reorder change")
    if db.one("SELECT id FROM stock_reorder_changes WHERE shop_id = ? AND reverses_id = ?",
              (shop_id, entry_id)):
        return None
    if db.one(
        "SELECT e.id FROM stock_reorder_changes e WHERE e.shop_id = ? AND e.product_id = ? AND e.id > ?"
        " AND e.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM stock_reorder_changes r"
        " WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id)",
        (shop_id, row["product_id"], entry_id),
    ):
        raise ValueError("undo newer reorder changes first")
    return write_reorder_level(db, shop_id, row["product_id"], row["level"],
                               row["previous_level"], at, entry_id)


def stock_check(ctx, product, qty):
    if product["stock"] >= qty:
        return None
    available = max(0, product["stock"])
    label = qty_label(available, product["unit"]) if available else "0"
    say = qty_say(available, product["unit"]) if available else "शून्य"
    return (f"Stock mein sirf {label} hai, phir bhi bill banaun?",
            f"स्टॉक में सिर्फ़ {say} है, फिर भी बिल बनाऊँ?")


def whatsapp_draft(message, phone=None):
    digits = "".join(c for c in (phone or "") if c in "0123456789")
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?{urlencode({'text': message})}"


def reorder_groups(db, shop_id, at, suppliers=None):
    """Group low-stock items by last active named purchase, or the default supplier."""
    rows = db.q(
        "SELECT p.id, p.name, p.name_hi, p.unit, p.stock, p.reorder_level,"
        " COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN i.qty END), 0) AS sold,"
        " (SELECT x.supplier FROM purchases x WHERE x.shop_id = p.shop_id AND x.product_id = p.id"
        " AND x.supplier IS NOT NULL AND x.reverses_id IS NULL AND NOT EXISTS"
        " (SELECT 1 FROM purchases r WHERE r.shop_id = x.shop_id AND r.reverses_id = x.id)"
        " ORDER BY x.created_at DESC, x.id DESC LIMIT 1) AS supplier"
        " FROM products p LEFT JOIN bill_items i ON i.product_id = p.id"
        " LEFT JOIN bills b ON b.id = i.bill_id AND b.shop_id = p.shop_id"
        " AND b.status = 'closed' AND b.created_at BETWEEN ? AND ?"
        " WHERE p.shop_id = ? AND p.stock <= p.reorder_level GROUP BY p.id ORDER BY p.name",
        (iso(at - timedelta(days=14)), iso(at), shop_id),
    )
    groups = {}
    for row in rows:
        item = dict(row)
        supplier = (suppliers or {}).get(name_key(item.pop("supplier") or ""))
        name = supplier["name"] if supplier else "Default supplier"
        group = groups.setdefault(name, {"supplier": name, "items": []})
        item["suggested_qty"] = round(max(0, item.pop("sold") * 7 / 14 - item["stock"]), 3)
        group["items"].append(item)
    for name, group in groups.items():
        order = ["Namaste, yeh saamaan bhej dijiye:"]
        for item in group["items"]:
            if item["suggested_qty"] > 0:
                order.append(f"{item['name']} – {qty_label(item['suggested_qty'], item['unit'])}")
        supplier = (suppliers or {}).get(name_key(name), {})
        group["draft"] = whatsapp_draft("\n".join(order), supplier.get("phone")) if len(order) > 1 else None
    return list(groups.values())


def sales_by_product(db, shop_id, start, end):
    """Closed bill sales within [start, end), grouped by product and unit."""
    return [dict(row) for row in db.q(
        "SELECT p.id, p.name, p.name_hi, p.unit, SUM(i.qty) AS qty,"
        " SUM(i.line_paise) AS sales_paise"
        " FROM bills b JOIN bill_items i ON i.bill_id = b.id"
        " JOIN products p ON p.id = i.product_id AND p.shop_id = b.shop_id"
        " WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at >= ? AND b.created_at < ?"
        " GROUP BY p.id ORDER BY qty DESC, p.name, p.id", (shop_id, iso(start), iso(end)),
    )]


def estimate_profit(db, shop_id, start, end):
    """Estimate using current average cost. Count sales lines without a recorded cost."""
    rows = db.q(
        "SELECT i.qty, i.unit_price_paise, p.cost_paise"
        " FROM bills b JOIN bill_items i ON i.bill_id = b.id"
        " JOIN products p ON p.id = i.product_id AND p.shop_id = b.shop_id"
        " WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at >= ? AND b.created_at < ?",
        (shop_id, iso(start), iso(end)),
    )
    profit = sum((
        (row["unit_price_paise"] - row["cost_paise"]) * Decimal(str(row["qty"]))
        for row in rows if row["cost_paise"] is not None
    ), Decimal(0))
    return {"profit_paise": rounded_paise(profit), "missing_cost_lines": sum(
        row["cost_paise"] is None for row in rows
    )}


def seed_stock(db, shop_id, at):
    """Record demo purchase history alongside the demo's opening balances."""
    for index, row in enumerate(db.q(
        "SELECT * FROM products WHERE shop_id = ? ORDER BY id", (shop_id,),
    )):
        cost = rounded_paise(Decimal(row["price_paise"]) * Decimal(80 + index % 11) / 100)
        db.run("UPDATE products SET cost_paise = ? WHERE shop_id = ? AND id = ?",
               (cost, shop_id, row["id"]))
        for days in (14 - index % 4, 7 - index % 4):
            qty = max(row["reorder_level"], 1)
            db.run(
                "INSERT INTO purchases (shop_id, product_id, qty, total_paise, unit_cost_paise,"
                " previous_cost_paise, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (shop_id, row["id"], qty, rounded_paise(Decimal(str(qty)) * cost), cost, cost,
                 iso(at - timedelta(days=days))),
            )
