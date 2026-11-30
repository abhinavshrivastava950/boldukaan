"""Shop-scoped inventory operations. Writes run inside the caller's transaction."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from urllib.parse import urlencode

from . import Feature, stock_alerts, stock_change
from ..db import iso
from .. import fmt
from ..fmt import qty_label, qty_say
from ..lang.items import lookup as lookup_item
from ..lang.lexicon import UNIT_KEYS
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse, pretty_name
from ..lang.translit import has_devanagari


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
""" + stock_alerts.SCHEMA


def name_key(name):
    return tuple(token.key for token in tokenize(name.replace("-", " ")) if token.key and not token.sep)


def matching_products(products, name):
    """Return all exact alias matches so ambiguous names can be clarified."""
    key = name_key(name)
    products = list(products)
    matches = [
        p["id"] for p in products if key and any(
            name_key(alias) == key
            for alias in [p["name"], p.get("name_hi") or "", *(p.get("aliases") or [])]
        )
    ]
    if matches:
        return matches
    item = lookup_item(tokenize(name))
    return [p["id"] for p in products if name_key(p["name"]) == name_key(item.name)] if item else []


def product(db, shop_id, product_id):
    row = db.one("SELECT * FROM products WHERE shop_id = ? AND id = ? AND archived = 0", (shop_id, product_id))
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
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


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
    if total_paise is not None and (type(total_paise) is not int or not 0 <= total_paise < 2**63):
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
        if max(unit_cost, new_cost) >= 2**63:
            raise ValueError("unit cost too large")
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


def record_replacement(db, shop_id, product_id, qty, at, event_id):
    product(db, shop_id, product_id)
    quantity(qty)
    existing = db.one(
        "SELECT id FROM stock_movements WHERE shop_id = ? AND ref_type = 'supplier_replacement'"
        " AND ref_id = ? AND type = 'stock_in'", (shop_id, event_id),
    )
    if existing:
        return None
    return movement(db, shop_id, product_id, "stock_in", qty, at,
                    ref_type="supplier_replacement", ref_id=event_id)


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
    if (original["ref_type"] != "supplier_replacement" and original["qty"] > 0
            and row["stock"] < original["qty"] - 1e-9):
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
    """A warning (text, say) when a bill line needs more than the counted stock.

    The engine adds the question ("Phir bhi bill banaun?"), so this returns only
    the fact. A sales history alone does not establish a counted stock balance.
    """
    if product["stock"] >= qty:
        return None
    if ctx.db.one(
            "SELECT 1 FROM stock_movements m WHERE m.shop_id = ? AND m.product_id = ?"
            " AND m.type IN ('stock_in', 'adjust') AND NOT EXISTS (SELECT 1 FROM stock_movements r"
            " WHERE r.shop_id = m.shop_id AND r.type = 'reversal'"
            " AND r.ref_type IN ('movement', 'stock_movement') AND r.ref_id = m.id) LIMIT 1",
            (ctx.shop_id, product["id"])) is None:
        return None
    available = max(0, product["stock"])
    label = qty_label(available, product["unit"]) if available else "0"
    say = qty_say(available, product["unit"]) if available else "शून्य"
    name, name_hi = product.get("name"), product.get("name_hi")
    return (f"Stock mein sirf {label}{' ' + name if name else ''} hai.",
            f"स्टॉक में सिर्फ़ {say}{' ' + name_hi if name_hi else ''} है।")


def whatsapp_draft(message, phone=None):
    digits = "".join(c for c in (phone or "") if c in "0123456789")
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?{urlencode({'text': message})}"


def reorder_groups(db, shop_id, at, resolve_supplier=None, supplier_rates=None):
    """Group low-stock items by cheapest known supplier, falling back to purchase history."""
    rows = db.q(
        "SELECT p.id, p.name, p.name_hi, p.unit, p.stock, p.reorder_level,"
        " COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN i.qty END), 0) AS sold,"
        " (SELECT x.supplier FROM purchases x WHERE x.shop_id = p.shop_id AND x.product_id = p.id"
        " AND x.supplier IS NOT NULL AND x.reverses_id IS NULL AND NOT EXISTS"
        " (SELECT 1 FROM purchases r WHERE r.shop_id = x.shop_id AND r.reverses_id = x.id)"
        " ORDER BY x.created_at DESC, x.id DESC LIMIT 1) AS supplier"
        " FROM products p LEFT JOIN bill_items i ON i.product_id = p.id AND i.shop_id = p.shop_id"
        " AND i.quantity_known"
        " LEFT JOIN bills b ON b.id = i.bill_id AND b.shop_id = p.shop_id"
        " AND b.status = 'closed' AND b.created_at BETWEEN ? AND ?"
        " WHERE p.shop_id = ? AND p.archived = 0 AND p.stock <= p.reorder_level GROUP BY p.id ORDER BY p.name",
        (iso(at - timedelta(days=14)), iso(at), shop_id),
    )
    groups = {}
    phones = {}
    for row in rows:
        item = dict(row)
        heard = item.pop("supplier")
        rates = supplier_rates(item["id"]) if supplier_rates else []
        if rates:
            cheapest = rates[0]
            heard = cheapest["supplier"]
            item["supplier_rate_paise"] = cheapest["rate_paise"]
        supplier = resolve_supplier(heard) if heard and resolve_supplier else None
        name = supplier["name"] if supplier else "Default supplier"
        group = groups.setdefault(name, {"supplier": name, "items": []})
        if supplier:
            phones[name] = supplier.get("phone")
        item["suggested_qty"] = round(max(
            1, item["reorder_level"] - item["stock"], item.pop("sold") * 7 / 14 - item["stock"],
        ), 3)
        group["items"].append(item)
    for name, group in groups.items():
        order = ["Namaste, yeh saamaan bhej dijiye:"]
        for item in group["items"]:
            if item["suggested_qty"] > 0:
                order.append(f"{item['name']} – {qty_label(item['suggested_qty'], item['unit'])}")
        group["draft"] = whatsapp_draft("\n".join(order), phones.get(name)) if len(order) > 1 else None
    return list(groups.values())


def sales_by_product(db, shop_id, start, end):
    """Closed bill sales within [start, end), grouped by product and unit."""
    return [dict(row) for row in db.q(
        "SELECT p.id, p.name, p.name_hi, p.unit, SUM(CASE WHEN i.quantity_known THEN i.qty ELSE 0 END) AS qty,"
        " SUM(i.line_paise) AS sales_paise"
        " FROM bills b JOIN bill_items i ON i.bill_id = b.id AND i.shop_id = b.shop_id"
        " JOIN products p ON p.id = i.product_id AND p.shop_id = b.shop_id"
        " WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at >= ? AND b.created_at < ?"
        " GROUP BY p.id ORDER BY qty DESC, p.name, p.id", (shop_id, iso(start), iso(end)),
    )]


def estimate_profit(db, shop_id, start, end, *, refund_lines=()):
    """Estimate from current costs, excluding sales lines without usable costs."""
    rows = db.q(
        "SELECT i.qty, i.line_paise, CASE WHEN i.quantity_known THEN p.cost_paise END AS cost_paise"
        " FROM bills b JOIN bill_items i ON i.bill_id = b.id AND i.shop_id = b.shop_id"
        " JOIN products p ON p.id = i.product_id AND p.shop_id = b.shop_id"
        " WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at >= ? AND b.created_at < ?",
        (shop_id, iso(start), iso(end)),
    )
    profit = sum((
        row["line_paise"] - row["cost_paise"] * Decimal(str(row["qty"]))
        for row in [*rows, *refund_lines] if row["cost_paise"] is not None
    ), Decimal(0))
    return {"profit_paise": rounded_paise(profit), "sale_lines": len(rows), "missing_cost_lines": sum(
        row["cost_paise"] is None for row in rows
    )}


def recent_purchases(db, shop_id):
    return [dict(row) for row in db.q(
        "SELECT r.id, p.name, p.unit, r.qty, r.supplier, r.total_paise, r.unit_cost_paise,"
        " r.created_at FROM purchases r JOIN products p ON p.shop_id = r.shop_id AND p.id = r.product_id"
        " WHERE r.shop_id = ? AND r.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM purchases v"
        " WHERE v.shop_id = r.shop_id AND v.reverses_id = r.id)"
        " ORDER BY r.created_at DESC, r.id DESC LIMIT 20", (shop_id,),
    )]


def seed_stock(db, shop_id, at):
    """Record demo purchase history alongside the demo's opening balances."""
    for index, row in enumerate(db.q(
        "SELECT * FROM products WHERE shop_id = ? AND archived = 0 ORDER BY id", (shop_id,),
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


def keys(text):
    return set(name_key(text))


SACK_KEYS = keys("bori boriyaan boriyan sack sacks बोरी बोरियाँ")
ARRIVAL_KEYS = keys("aaya aaye aayi aain aae ayi arrived received आया आए आये आई आईं")
RECEIVE_PREFIX_KEYS = keys("receive received got risiv रिसीव")
GOODS_OR_PAYMENT_KEYS = keys("mila mile mili मिला मिले मिली")
ADD_KEYS = keys("add jod jodo jodiye dalo daalo ऐड जोड़ जोड़ो जोड़िए डालो")
DAL_KEY = pkey("dal")
ASR_ADD_KEYS = keys("at ad एट ऐट एड")
STOCK_DESTINATION_KEYS = keys("in into to इन इंटू टू")
STOCK_ARTICLE_KEYS = keys("the थे द")
STOCK_LOCATION_KEYS = STOCK_DESTINATION_KEYS | STOCK_ARTICLE_KEYS | keys("mein main me mai mei में मे")
STOCK_OUT_KEYS = keys("khatam khatm samapt finished ख़त्म खत्म ख़तम खतम समाप्त")
STOCK_OUT_TAIL_KEYS = keys("ho hua gaya gayi gaye hai हो हुआ गया गई गए है")
RETURN_KEYS = keys("wapas vapas return returned exchange वापस वापिस")
DAMAGE_KEYS = keys("toot toote tooti damaged expired टूट टूटे टूटी")
SET_KEYS = keys("kar rakho rakh set karo कर रखो रख करो")
CURRENCY_KEYS = keys("rupaye rupees rupay rs inr रुपए रुपये")
PER_UNIT_KEYS = keys("per prati प्रति")
BILL_KEYS = keys("bill बिल")
FILLER_KEYS = keys("aaj today abhi kal gaye gaya gayi hua hui please आज अभी कल गए गया गयी हुआ हुई")
RECEIVE_FILLER_KEYS = FILLER_KEYS | keys("we i have ve टुडे वे")
LINKER_KEYS = keys("ka ke ki ko का के की को")
LIMIT_KEYS = keys("limit reorder लिमिट")
STOCK_KEYS = keys("stock stok inventory स्टॉक इन्वेंटरी")
EXPIRY_KEYS = keys("expire expires expiring expiry एक्सपायर एक्सपायरी")
DAY_KEYS = keys("din day days दिन")
IN_DAYS_KEYS = keys("mein main me mai mei में मे in within")
EXPIRY_FUTURE_KEYS = keys("hoga hogi honge होगा होगी होंगे")


def read_measure(tokens, index):
    number = read_number(tokens, index)
    if not number:
        return None
    value, end = number
    if end < len(tokens):
        key = tokens[end].key
        if key in SACK_KEYS:
            return value, "bori", end + 1
        if key in UNIT_KEYS:
            unit, factor = UNIT_KEYS[key]
            return value * factor, unit, end + 1
    return value, None, end


def purchase_paise(value):
    if isfinite(value) and value >= 0:
        paise = fmt.to_paise(value)
        if paise < 2**63:
            return paise
    return None


def split_item(tokens, ignored):
    """Extract an explicit measure and preserve the complete spoken product name."""
    item = []
    measures = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.sep or token.key in ignored:
            i += 1
            continue
        if token.key in LINKER_KEYS and (i + 1 == len(tokens) or tokens[i + 1].key in ignored):
            i += 1
            continue
        measure = read_measure(tokens, i)
        if measure:
            value, unit, i = measure
            measures.append((value, unit))
        else:
            item.append(token)
            i += 1
    value, unit = measures[0] if len(measures) == 1 else (None, None)
    return {"item": " ".join(t.raw for t in item), "qty": value, "unit": unit}


def parse_receipt(tokens, marker):
    head, tail = tokens[:marker], tokens[marker + 1:]
    supplier = None
    supplier_raw = ""
    source = next((i for i, t in enumerate(head) if t.key == pkey("se") and i), None)
    if source is not None:
        name = [t for t in head[:source] if t.key not in FILLER_KEYS and not t.sep]
        supplier = pretty_name(name) or None
        supplier_raw = " ".join(t.raw for t in name)
        head = head[source + 1:]
    action = split_item(head, FILLER_KEYS)
    tail = [t for t in tail if not t.sep and t.key not in FILLER_KEYS | LINKER_KEYS]
    if len(tail) > 2 and tail[-2].key in PER_UNIT_KEYS:
        action["quoted_rate"] = " ".join(t.raw for t in tail if t.key not in BILL_KEYS)
    number = read_number(tail, 0)
    amount = None
    if number and all(t.key in CURRENCY_KEYS | BILL_KEYS for t in tail[number[1]:]):
        amount = purchase_paise(number[0])
    return dict(action, supplier=supplier, supplier_raw=supplier_raw,
                amount_paise=amount, ask_amount=bool(tail and amount is None and "quoted_rate" not in action))


def parse_stock_add(tokens):
    # Bare dal/daal is also the shop's lentil alias. Only drop it in the verb slot of "dal do".
    verbs = ADD_KEYS | SET_KEYS
    if ends_with_dal_do(tokens):
        tokens = tokens[:-2]
    elif len(tokens) >= 2 and tokens[-2].key in verbs and tokens[-1].key == pkey("do"):
        tokens = tokens[:-1]
    return split_item(tokens, FILLER_KEYS | verbs | STOCK_KEYS | STOCK_LOCATION_KEYS)


def ends_with_dal_do(tokens):
    return len(tokens) >= 2 and tokens[-2].key == DAL_KEY and tokens[-1].key == pkey("do")


def heard_stock_add(tokens):
    """Accept likely speech substitutions only in 'at <measure> <item> in the stock'."""
    if len(tokens) < 5 or tokens[0].key not in ASR_ADD_KEYS or tokens[-1].key not in STOCK_KEYS:
        return None
    destination = len(tokens) - (3 if tokens[-2].key in STOCK_ARTICLE_KEYS else 2)
    if tokens[destination].key not in STOCK_DESTINATION_KEYS:
        return None
    body = tokens[1:destination]
    if not (measure := read_measure(body, 0)) or measure[2] >= len(body):
        return None
    action = split_item(body, set())
    return action if action["qty"] is not None and action["item"] else None


def parse_expiry(tokens):
    if tokens[-1].key in EXPIRY_FUTURE_KEYS:
        tokens = tokens[:-1]
    marker = next(i for i, token in enumerate(tokens) if token.key in EXPIRY_KEYS)
    if marker == len(tokens) - 1:
        for start in range(1, marker):
            if number := read_number(tokens, start):
                days, end = number
                suffix = tokens[end:marker]
                if suffix and suffix[0].key in DAY_KEYS and (
                    len(suffix) == 1 or (len(suffix) == 2 and suffix[1].key in IN_DAYS_KEYS)
                ):
                    return {"item": " ".join(t.raw for t in tokens[:start]), "days": days}
    elif marker and tokens[marker + 1].key in IN_DAYS_KEYS:
        number = read_number(tokens, marker + 2)
        if number and number[1] == len(tokens) - 1 and tokens[-1].key in DAY_KEYS:
            return {"item": " ".join(t.raw for t in tokens[:marker]), "days": number[0]}
    return None


def report_periods(at):
    today = at.replace(hour=0, minute=0, second=0, microsecond=0)
    week = today - timedelta(days=today.weekday())
    return today, week, week - timedelta(days=7), at + timedelta(seconds=1)


def money_labels(paise):
    return fmt.money(paise), fmt.money_say(paise)


class StockFeature(Feature):
    name = "stock"
    schema = SCHEMA
    priority = 80

    def detect(self, u):
        words = {t.key for t in u.words}
        if len(u.words) > 4 and tuple(t.key for t in u.words[-4:]) == name_key("is out of stock"):
            item = " ".join(t.raw for t in u.words[:-4])
            products = list(u.m.products.values())
            if name_key(item) == name_key("monkey") and not matching_products(products, item):
                item = "Maggi"
            if matching_products(products, item):
                return Parse("stock.count", 1, u.text, extra={"item": item, "qty": 0, "unit": None, "strong": True})
        if words & stock_change.GAVE and words & stock_change.BILL:
            if change := stock_change.parse(u.words):
                return Parse("stock.change", 1, u.text, extra=dict(change, strong=True))
        op = None
        data = {}
        heard_add = heard_stock_add(u.tokens)
        stock_add = words & ADD_KEYS or ends_with_dal_do(u.tokens)
        explicit_receive = bool(words & STOCK_KEYS and (stock_add or heard_add) and not words & RETURN_KEYS)
        receive_prefix = next((i for i, token in enumerate(u.words) if token.key in RECEIVE_PREFIX_KEYS), None)
        prefix_receipt = (receive_prefix is not None
                          and all(t.key in RECEIVE_FILLER_KEYS for t in u.words[:receive_prefix]))
        phrase_key = tuple(t.key for t in u.words)
        reorder_list = phrase_key in (name_key("restock list"), name_key("reorder list"))
        if reorder_list or (words & keys("mangwana mangana order मँगवाना मंगवाना") and words & keys("kya what क्या")):
            if words & keys("customer customers grahak ग्राहक"):
                return None
            op = "reorder"
        elif phrase_key in (name_key("dead stock"), name_key("dead stock list"), name_key("slow moving stock")):
            op = "dead_stock"
        elif words & EXPIRY_KEYS and words & keys("kya what list alerts क्या लिस्ट"):
            op = "expiry_list"
        elif words & EXPIRY_KEYS:
            # A pack may interpret "din" as "give". Keep it as a day in an expiry phrase.
            raw = [t for t in tokenize(u.text) if not t.sep]
            expiry = words if words & DAY_KEYS else {t.key for t in raw}
            if not expiry & EXPIRY_KEYS or not expiry & DAY_KEYS:
                return None
            if "DENY" in u.tags:
                op = "unchanged"
            else:
                op, data = "expiry", parse_expiry(u.words if words & DAY_KEYS else raw) or {}
        elif words & keys("munafa profit kamaya मुनाफ़ा कमाया"):
            op = "profit"
            data["week"] = bool(words & keys("hafte hafta week हफ़्ते"))
        elif words & keys("hafte hafta week हफ़्ते") and words & keys("vs versus mukable मुकाबले"):
            op = "trend"
        elif (words & keys("zyada jyaada ज़्यादा ज्यादा") and words & keys("bik bika बिक बिका")
              or words >= keys("best sellers")):
            op = "best"
        elif explicit_receive:
            if "DENY" in u.tags:
                op = "unchanged"
            elif u.tags & {"BILL", "MONEY", "PAYMODE", "UDHAAR", "KHATA", "KITNA"}:
                op = "clarify_receipt"
            else:
                op, data = "receive", heard_add or parse_stock_add(u.tokens)
        elif words & SET_KEYS and words & (STOCK_KEYS | LIMIT_KEYS):
            op = "limit" if words & LIMIT_KEYS else "count"
            tokens = u.tokens
            if len(tokens) >= 2 and tokens[-2].key in SET_KEYS and tokens[-1].key in keys("do दो"):
                tokens = tokens[:-1]
            data = split_item(tokens, FILLER_KEYS | SET_KEYS | STOCK_KEYS | LIMIT_KEYS)
            if op == "limit" and not (data["unit"] or words & STOCK_KEYS
                                      or matching_products(u.m.products.values(), data["item"])):
                return None
        elif words & DAMAGE_KEYS:
            marker = next(i for i, t in enumerate(u.tokens) if t.key in DAMAGE_KEYS)
            op = "damage"
            data = split_item(u.tokens[:marker], FILLER_KEYS)
        elif (words & STOCK_OUT_KEYS and not words & RETURN_KEYS
              and not u.tags & {"ALL", "BILL", "DENY", "KITNA", "MONEY", "UDHAAR", "KHATA"}):
            marker = next(i for i, t in enumerate(u.tokens) if t.key in STOCK_OUT_KEYS)
            if not marker or any(t.key not in STOCK_OUT_TAIL_KEYS for t in u.tokens[marker + 1:]):
                return None
            item = " ".join(t.raw for t in u.tokens[:marker] if t.key not in FILLER_KEYS | STOCK_KEYS)
            if not matching_products(u.m.products.values(), item):
                return None
            op, data = "count", {"item": item, "qty": 0, "unit": None}
        elif prefix_receipt and not u.tags & {"DIGITAL", "PAYMODE", "MONEY", "KHATA", "UDHAAR", "KITNA"}:
            if not u.core.customer:
                receipt = split_item(u.words[receive_prefix + 1:], RECEIVE_FILLER_KEYS)
                if receipt["qty"] is not None and matching_products(u.m.products.values(), receipt["item"]):
                    op, data = ("unchanged", {}) if "DENY" in u.tags else ("receive", receipt)
        elif words & (ARRIVAL_KEYS | GOODS_OR_PAYMENT_KEYS):
            if (keys("aane the") <= words or words & (RETURN_KEYS | keys("free bonus lekin magar फ्री लेकिन मगर"))
                    or u.tags & {"KITNA", "DIGITAL", "PAYMODE", "UDHAAR", "KHATA"}):
                return None
            marker = next(i for i, t in enumerate(u.tokens) if t.key in ARRIVAL_KEYS | GOODS_OR_PAYMENT_KEYS)
            if not marker:
                return None
            if "DENY" in u.tags:
                denied = split_item(u.tokens[:marker], FILLER_KEYS | keys("nahi nahin nai na नहीं नही ना"))
                if not matching_products(u.m.products.values(), denied["item"]):
                    return None
                op = "unchanged"
            else:
                op, data = "receive", parse_receipt(u.tokens, marker)
                if u.tokens[marker].key in GOODS_OR_PAYMENT_KEYS and (
                    data["qty"] is None or not matching_products(u.m.products.values(), data["item"])
                ):
                    return None
        if op:
            strong = (op != "receive" or explicit_receive or bool(matching_products(u.m.products.values(), data["item"]))
                      or (u.core.intent == "add_items" and data["qty"] is not None and bool(data["item"])))
            return Parse(f"stock.{op}", 1, u.text, extra=dict(data, strong=strong))
        if (not u.m.products and u.core.intent in ("unknown", "add_items") and "STOCK" in u.tags
                and (words & STOCK_KEYS or "KITNA" in u.tags)):
            return Parse("stock.empty", 1, u.text, extra={"strong": True})
        return None

    def handle(self, ctx, p):
        from ..engine import Reply

        op = p.intent.partition(".")[2]
        if op == "tea_ghee":
            return self.ask_tea_or_ghee(ctx)
        if op == "change":
            text, say, card = stock_change.read_back(p.extra["received_paise"], p.extra["bill_paise"])
            return Reply(text, say, card=card)
        if op in ("unchanged", "clarify_receipt"):
            if op == "unchanged":
                return Reply("Stock mein koi badlav nahi kiya.", "स्टॉक में कोई बदलाव नहीं किया।")
            return Reply("Kitna saamaan stock mein aaya? Misal: 10 kilo chawal aaya.",
                         "कितना सामान स्टॉक में आया? मिसाल: दस किलो चावल आया।", "warn", status="failed")
        if op == "empty":
            return self.empty_catalog()
        if op == "reorder":
            return self.reorder_reply(ctx)
        if op in ("expiry_list", "dead_stock"):
            return self.alert_reply(ctx, op)
        if op in ("profit", "best", "trend"):
            return self.report_reply(ctx, op, p.extra.get("week"))
        action = {k: v for k, v in p.extra.items() if k != "strong"}
        if op == "expiry":
            days = action.get("days")
            if days is None or not 0 <= days <= 3650 or int(days) != days:
                return Reply("Expiry kitne din mein hai? Misal: Amul doodh 3 din mein expire.",
                             "एक्सपायरी कितने दिन में है? मिसाल: अमूल दूध तीन दिन में एक्सपायर।",
                             "warn", status="failed")
            action["expires_on"] = (ctx.now().date() + timedelta(days=int(days))).isoformat()
        return self.prepare(ctx, dict(action, feature=self.name, op=op))

    def prepare(self, ctx, action):
        if "product_id" not in action:
            items = ctx.shop.products()
            if not items:
                return self.empty_catalog(action.get("item", ""), writing=True)
            ids = matching_products(items, action.get("item", ""))
            if len(ids) != 1:
                action["product_choices"] = ids
                return ctx.shop.ask(
                    self.name, "product", "Kaunsa saamaan?", "कौन सा सामान?", action,
                    options=[{"label": p["name"], "send": str(ids.index(p["id"]) + 1)}
                             for p in items if p["id"] in ids],
                )
            action["product_id"] = ids[0]
        row = product(ctx.db, ctx.shop_id, action["product_id"])
        op = action["op"]
        if op == "expiry":
            label, spoken = stock_alerts.expiry_labels(action["expires_on"])
            return ctx.shop.confirm(
                action, f"{row['name']} ki expiry {label} likhun?",
                f"{row['name_hi']} की एक्सपायरी {spoken} लिखूँ?",
                card={"type": "stock.expiry_confirm", "name": row["name"], "expires_on": action["expires_on"]},
            )
        try:
            value = quantity(action.get("qty"), allow_zero=op in ("count", "limit"))
        except ValueError:
            return ctx.shop.ask(self.name, "qty", "Kitna saamaan?", "कितना सामान?", action)
        try:
            qty = in_product_unit(row, value, action.get("unit"), action.get("sack_size"))
            if qty is not None:
                quantity(qty, allow_zero=op in ("count", "limit"))
        except ValueError:
            return ctx.shop.ask(self.name, "qty", f"Kitna {row['unit']}?", "कितना सामान?", action)
        if qty is None:
            return ctx.shop.ask(self.name, "sack", "Ek bori kitne kilo ki?", "एक बोरी कितने किलो की?", action)
        unit_rate = None
        if action.get("quoted_rate"):
            from .profit import read_rate

            unit_rate = read_rate(action["quoted_rate"], row["unit"])
            total = rounded_paise(Decimal(str(qty)) * unit_rate) if unit_rate is not None else None
            if total is None or total >= 2**63:
                action.pop("quoted_rate")
                action["ask_amount"] = True
            else:
                action["amount_paise"] = total
        if action.get("ask_amount"):
            return ctx.shop.ask(self.name, "amount", "Bill kitne ka hai?", "बिल कितने का है?", action)
        if op == "damage" and qty > row["stock"]:
            return ctx.shop.ask(self.name, "qty", "Stock mein isse kam hai. Kitna kharab hua?",
                                "स्टॉक में इससे कम है। कितना ख़राब हुआ?", action)
        action["product_qty"] = qty
        label = f"{qty_label(qty, row['unit'])} {row['name']}" if qty else f"0 {row['name']}"
        say_label = f"{qty_say(qty, row['unit'])} {row['name_hi']}" if qty else f"शून्य {row['name_hi']}"
        prompts = {
            "receive": (f"{label} stock mein jodun?", f"{say_label} स्टॉक में जोड़ूँ?"),
            "damage": (f"{label} kharab likhun?", f"{say_label} ख़राब लिखूँ?"),
            "count": (f"{row['name']} ka stock {qty_label(qty, row['unit'])} karun?",
                      f"{row['name_hi']} का स्टॉक {qty_say(qty, row['unit'])} करूँ?"),
            "limit": (f"{row['name']} ka limit {qty_label(qty, row['unit'])} rakhun?",
                      f"{row['name_hi']} की लिमिट {qty_say(qty, row['unit'])} रखूँ?"),
        }
        text, say = prompts[op]
        if action.get("supplier"):
            text += f" {action['supplier']} se."
            if has_devanagari(action["supplier_raw"]):
                say += f" {action['supplier_raw']} से।"
        if action.get("amount_paise") is not None:
            amount, spoken = money_labels(action["amount_paise"])
            text += f" Bill {amount} ka."
            say += f" बिल {spoken} का।"
        if unit_rate is not None:
            text += f" Rate {fmt.money(unit_rate)} per {row['unit']}."
            say += f" दर {fmt.money_say(unit_rate)} प्रति {fmt.UNIT_SAY.get(row['unit'], row['unit'])}।"
        return ctx.shop.confirm(action, text, say, card={
            "type": "stock.confirm", "op": op, "item": row["name"], "qty": qty, "unit": row["unit"],
            "amount_paise": action.get("amount_paise"), "supplier": action.get("supplier"),
        })

    def ask_tea_or_ghee(self, ctx):
        return ctx.shop.ask(self.name, "tea_ghee", "Quarter kilo tea ya ghee?", "पाव किलो चाय या घी?", {},
                            options=[{"label": "Tea", "send": "tea"}, {"label": "Ghee", "send": "ghee"}])

    def answer(self, ctx, pending, p):
        if pending["feature_kind"] == "tea_ghee":
            from ..lang.parse import Matcher

            heard = name_key(p.transcript or p.heard)
            choices = {name_key("ghee"): "ghee", name_key("tea"): "tea", name_key("chai"): "tea"}
            if heard not in choices and p.ordinal not in (1, 2):
                return self.ask_tea_or_ghee(ctx)
            item = choices.get(heard) or ("tea", "ghee")[p.ordinal - 1]
            shop = ctx.shop
            choice = shop.parse_command(f"add a quarter kilo of {item}", Matcher(shop.products(), shop.customers()))
            return shop._do_add_items(choice)
        action = pending["data"].copy()
        kind = pending["feature_kind"]
        if "." in p.intent:
            return None
        if kind == "product":
            choices = action["product_choices"]
            tokens = tokenize(p.heard)
            number = read_number(tokens, 0)
            index = p.ordinal or (number[0] if number and number[1] == len(tokens) else 0)
            if 1 <= index <= len(choices) and index == int(index):
                action["product_id"] = choices[int(index) - 1]
            else:
                action["item"] = p.heard
        else:
            tokens = tokenize(p.heard)
            measure = read_measure(tokens, 0)
            if kind == "amount":
                if measure and all(t.key in CURRENCY_KEYS | BILL_KEYS | FILLER_KEYS | LINKER_KEYS
                                   for t in tokens[measure[2]:]):
                    value, unit, _ = measure
                    amount = purchase_paise(value) if unit is None else None
                    if amount is not None:
                        action.update(amount_paise=amount, ask_amount=False)
            elif measure and measure[2] == len(tokens):
                value, unit, _ = measure
                if kind == "qty":
                    action.update(qty=value, unit=unit)
                elif unit in (None, "kg") and isfinite(value) and value > 0:
                    action["sack_size"] = value
        return self.prepare(ctx, action)

    def confirmed(self, ctx, action):
        from ..engine import Reply
        from . import get
        from .requests import list_requests

        op = action["op"]
        if op == "expiry":
            try:
                row = product(ctx.db, ctx.shop_id, action["product_id"])
            except ValueError:
                return self.empty_catalog(action["item"], writing=True)
            entry_id = stock_alerts.record_expiry(ctx, row["id"], action["expires_on"])
            if entry_id is None:
                return Reply("Yeh expiry pehle se likhi hai.", "यह एक्सपायरी पहले से लिखी है।")
            ctx.shop.push_undo({"feature": self.name, "label": row["name"], "op": op, "id": entry_id})
            label, spoken = stock_alerts.expiry_labels(action["expires_on"])
            return Reply(f"{row['name']} ki expiry {label} likh di.",
                         f"{row['name_hi']} की एक्सपायरी {spoken} लिख दी।")
        db, shop_id, pid, qty, at = ctx.db, ctx.shop_id, action["product_id"], action["product_qty"], ctx.now()
        alert_requests = op == "receive" and get("requests") is not None
        before = {r["id"] for r in list_requests(db, shop_id, "ready")} if alert_requests else set()
        try:
            if op == "limit":
                entry_id = set_reorder_level(db, shop_id, pid, qty, at)
            elif op == "receive":
                entry_id = receive_stock(db, shop_id, pid, qty, at, total_paise=action.get("amount_paise"),
                                         supplier=action.get("supplier"), sack_size=action.get("sack_size"))
            else:
                entry_id = adjust_stock(db, shop_id, pid, qty, at, damage=op == "damage")
        except ValueError:
            return Reply("Stock badal gaya. Dobara dekhein?", "स्टॉक बदल गया। दोबारा देखें?",
                         "warn", status="failed")
        if entry_id is not None:
            ctx.shop.push_undo({"feature": self.name, "label": action["item"], "op": op, "id": entry_id})
        if op == "limit":
            return Reply("Mangwane ka limit rakh diya.", "मँगवाने की लिमिट रख दी।")
        if entry_id is not None:
            change = db.one("SELECT qty FROM stock_movements WHERE shop_id = ? AND id = ?",
                            (shop_id, entry_id))["qty"]
            ctx.shop.emit("stock_changed", product_id=pid, qty=change,
                          type="stock_in" if op == "receive" else "adjust", movement_id=entry_id)
        if op != "receive":
            return Reply("Stock theek kar diya.", "स्टॉक ठीक कर दिया।")
        ready = ([r for r in list_requests(db, shop_id, "ready") if r["id"] not in before]
                 if alert_requests else [])
        text, say = "Stock jod diya.", "स्टॉक जोड़ दिया।"
        if ready:
            text += f" {len(ready)} grahak ko khabar de sakte hain."
            say += f" {len(ready)} ग्राहक को ख़बर दे सकते हैं।"
        return Reply(text, say, card={"type": "stock.received", "ready": ready},
                     link={"label": "WhatsApp draft", "url": ready[0]["draft"]} if ready else None)

    def undo(self, ctx, entry):
        from ..engine import Reply

        mid = None
        try:
            if entry["op"] == "limit":
                reverse_reorder_level(ctx.db, ctx.shop_id, entry["id"], ctx.now())
            elif entry["op"] == "expiry":
                stock_alerts.reverse_expiry(ctx, entry["id"])
                return Reply("Pichhli expiry entry palat di.", "पिछली एक्सपायरी एंट्री पलट दी।")
            else:
                mid = reverse_movement(ctx.db, ctx.shop_id, entry["id"], ctx.now())
        except ValueError:
            ctx.shop.push_undo(entry)
            return Reply("Stock badal gaya hai. Pehle stock gin lijiye.", "स्टॉक बदल गया है। पहले स्टॉक गिन लीजिए।",
                         "warn", status="failed")
        if mid is not None:
            row = ctx.db.one("SELECT product_id, qty FROM stock_movements WHERE shop_id = ? AND id = ?",
                             (ctx.shop_id, mid))
            ctx.shop.emit("stock_changed", product_id=row["product_id"], qty=row["qty"],
                          type="reversal", movement_id=mid)
        return Reply("Pichhli stock entry palat di.", "पिछली स्टॉक एंट्री पलट दी।")

    def line_check(self, ctx, product, qty):
        return stock_check(ctx, product, qty)

    def confirm_notes(self, ctx, action):
        spoken = action.get("spoken_amount_paise")
        items = action.get("spoken_items")
        if spoken is None or not items:
            return []
        quantities = {}
        for item in items:
            pid = item["product_id"]
            quantities[pid] = quantities.get(pid, 0) + item["qty"]
        products = {pid: product(ctx.db, ctx.shop_id, pid) for pid in quantities}
        expected = sum(fmt.line_amount(qty, products[pid]["price_paise"]) for pid, qty in quantities.items())
        if expected <= 0 or expected == spoken:
            return []
        # Read back any mismatch when the owner explicitly corrected a price quote.
        if not action.get("corrected_spoken_price") and (
            abs(spoken - expected) < 2000 or max(spoken, expected) < 3 * min(spoken, expected)
        ):
            return []
        only = next(iter(products.values())) if len(products) == 1 else None
        name = only["name"] if only else "In saamaanon"
        name_hi = only["name_hi"] if only else "इन सामानों"
        return [(f"{name} ka daam {fmt.money(expected)} hai, aapne {fmt.money(spoken)} bola. Sahi hai?",
                 f"{name_hi} का दाम {fmt.money_say(expected)} है, आपने {fmt.money_say(spoken)} बोला। सही है?")]

    def on_event(self, ctx, event, data):
        if event != "supplier_replacement" or data.get("product_id") is None:
            return
        pid, qty = data["product_id"], data.get("qty") or 0
        db, shop_id, at = ctx.db, ctx.shop_id, ctx.now()
        original_id = data.get("reverses_id")
        if original_id is not None:
            original = db.one(
                "SELECT id, qty FROM stock_movements WHERE shop_id = ? AND product_id = ?"
                " AND type = 'stock_in' AND ref_type = 'supplier_replacement' AND ref_id = ?",
                (shop_id, pid, original_id),
            )
            if original is not None:
                mid = reverse_movement(db, shop_id, original["id"], at)
                if mid is not None:
                    ctx.shop.emit("stock_changed", product_id=pid, qty=-original["qty"], type="reversal",
                                  movement_id=mid)
            return
        event_id = data.get("event_id", data.get("resolution_id"))
        if qty > 0 and event_id is not None:
            mid = record_replacement(db, shop_id, pid, qty, at, event_id)
            if mid is not None:
                ctx.shop.emit("stock_changed", product_id=pid, qty=qty, type="stock_in", movement_id=mid)

    def reorder(self, ctx):
        from . import get

        if get("supplier") is None:
            return reorder_groups(ctx.db, ctx.shop_id, ctx.now())
        from .supplier import find_supplier
        from .supplier_rates import ranked_rates

        def resolve(name):
            matches = find_supplier(ctx, name)
            return matches[0] if len(matches) == 1 else {"name": name}
        return reorder_groups(ctx.db, ctx.shop_id, ctx.now(), resolve, lambda pid: ranked_rates(ctx, pid))

    def reorder_reply(self, ctx):
        from ..engine import Reply

        groups = self.reorder(ctx)
        if not groups:
            if not ctx.db.one("SELECT 1 FROM products WHERE shop_id = ? LIMIT 1", (ctx.shop_id,)):
                return self.empty_catalog()
            return Reply("Abhi mangwane ki zarurat nahi hai.", "अभी मँगवाने की ज़रूरत नहीं है।")
        items = [item for group in groups for item in group["items"]]
        text = ", ".join(f"{item['name']} ({qty_label(item['stock'], item['unit'])} bacha)"
                         for item in items)
        say = ", ".join(item["name_hi"] for item in items)
        draft = next((group["draft"] for group in groups if group["draft"]), None)
        return Reply(f"Kam stock mein {text}.", f"कम स्टॉक में {say}।",
                     card={"type": "stock.reorder", "groups": groups},
                     link={"label": "WhatsApp order", "url": draft} if draft else None)

    def alert_reply(self, ctx, op):
        from ..engine import Reply

        at = ctx.now()
        if op == "dead_stock":
            window = stock_alerts.DEAD_STOCK_DAYS
            items = stock_alerts.dead_stock(ctx, at)
            card = {"type": "stock.dead_stock", "items": items, "days": window}
            if not items:
                return Reply(f"{window} din se bina bikri wala saamaan nahi mila.",
                             f"{window} दिन से बिना बिक्री वाला सामान नहीं मिला।", card=card)
            labels = ", ".join(row["name"] for row in items)
            spoken = ", ".join(row["name_hi"] for row in items)
            return Reply(f"{window} din se nahi bika: {labels}.", f"{window} दिन से नहीं बिका: {spoken}।", card=card)
        items = stock_alerts.expiry_alerts(ctx, at.date())
        window = stock_alerts.ALERT_DAYS
        card = {"type": "stock.expiry_list", "items": items, "days": window}
        if not items:
            return Reply(f"Koi likhi hui expiry guzri nahi hai aur agle {window} din mein bhi nahi hai.",
                         f"कोई लिखी हुई एक्सपायरी गुज़री नहीं है और अगले {window} दिन में भी नहीं है।", card=card)
        labels, spoken = [], []
        for row in items:
            label, say = stock_alerts.expiry_labels(row["expires_on"])
            labels.append(f"{row['name']} {label}")
            spoken.append(f"{row['name_hi']} {say}")
        return Reply(f"Expiry ki list: {', '.join(labels)}.", f"एक्सपायरी की सूची: {', '.join(spoken)}।", card=card)

    def empty_catalog(self, item="", *, writing=False):
        from ..engine import Reply

        text = f"'{item}' abhi list mein nahi hai." if item else "Stock ki list abhi khaali hai."
        say = f"{item} अभी लिस्ट में नहीं है।" if item else "स्टॉक की लिस्ट अभी ख़ाली है।"
        return Reply(f"{text} Pehle saamaan ka bikri daam likhiye, phir stock boliye.",
                     f"{say} पहले सामान का बिक्री दाम लिखिए, फिर स्टॉक बोलिए।",
                     "warn" if writing else "ok", status="failed" if writing else "done")

    def report_reply(self, ctx, op, weekly):
        from ..engine import Reply

        if op == "profit":
            from .profit import profit_reply

            return profit_reply(ctx, weekly)
        today, week, previous, end = report_periods(ctx.now())
        period, spoken_period, start = "Is hafte", "इस हफ़्ते", week
        card = {"type": f"stock.{op}", "period": period, "from": iso(start), "until": iso(end)}
        items = sales_by_product(ctx.db, ctx.shop_id, start, end)
        if op == "trend":
            prior = sales_by_product(ctx.db, ctx.shop_id, previous, week)
            total = sum(i["sales_paise"] for i in items)
            prior_total = sum(i["sales_paise"] for i in prior)
            card = dict(card, items=items, previous=prior, sales_paise=total,
                        previous_sales_paise=prior_total, previous_from=iso(previous), previous_until=iso(week))
            if not items and not prior:
                return Reply("Is hafte aur pichhle hafte ki bikri abhi nahi likhi gayi.",
                             "इस हफ़्ते और पिछले हफ़्ते की बिक्री अभी नहीं लिखी गई।", card=card)
            amount, say = money_labels(total)
            last_amount, last_say = money_labels(prior_total)
            return Reply(f"Is hafte bikri {amount}. Pichhle hafte {last_amount}.",
                         f"इस हफ़्ते बिक्री {say}। पिछले हफ़्ते {last_say}।",
                         card=card)
        if not items:
            return Reply(f"{period} abhi bikri nahi hui.", f"{spoken_period} अभी बिक्री नहीं हुई।",
                         card=dict(card, items=[]))
        top_by_unit = {}
        for item in items:
            top_by_unit.setdefault(item["unit"], item)
        top = list(top_by_unit.values())
        labels = ", ".join(f"{i['name']} {qty_label(i['qty'], i['unit'])}" for i in top)
        spoken = ", ".join(f"{i['name_hi']} {qty_say(i['qty'], i['unit'])}" for i in top)
        return Reply(f"{period} sabse zyada bika: {labels}.", f"{spoken_period} सबसे ज़्यादा बिका, {spoken}।",
                     card=dict(card, items=items))

    def seed(self, ctx, t0):
        seed_stock(ctx.db, ctx.shop_id, t0)

    def state(self, ctx):
        products = ctx.db.q(
            "SELECT id, name, unit, stock, reorder_level, price_paise FROM products"
            " WHERE shop_id = ? AND archived = 0 ORDER BY name COLLATE NOCASE, id", (ctx.shop_id,),
        )
        state = {"products": [dict(row) for row in products],
                 "reorder": self.reorder(ctx),
                 "purchases": recent_purchases(ctx.db, ctx.shop_id)}
        if products:
            at = ctx.now()
            state.update(expiry_alerts=stock_alerts.expiry_alerts(ctx, at.date()),
                         dead_stock=stock_alerts.dead_stock(ctx, at))
        return state


FEATURE = StockFeature()
