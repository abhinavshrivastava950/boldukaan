"""Shop-scoped supplier shortfalls and their append-only resolution history."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from urllib.parse import urlencode

from ..db import iso
from ..lang.lexicon import UNIT_KEYS
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse, pretty_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    name_hi TEXT,
    phone TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, name COLLATE NOCASE),
    UNIQUE (shop_id, id)
);

CREATE TABLE IF NOT EXISTS supplier_issues (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    supplier_id INTEGER NOT NULL,
    product_id INTEGER REFERENCES products(id),
    item TEXT NOT NULL,
    unit TEXT NOT NULL,
    promised_qty REAL CHECK (promised_qty > 0),
    received_qty REAL CHECK (received_qty >= 0),
    shortage_qty REAL NOT NULL CHECK (shortage_qty > 0),
    total_paise INTEGER CHECK (total_paise >= 0),
    unit_price_paise INTEGER CHECK (unit_price_paise >= 0),
    reference TEXT,
    promised_by TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, supplier_id) REFERENCES suppliers(shop_id, id)
);

CREATE TABLE IF NOT EXISTS supplier_events (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    issue_id INTEGER NOT NULL,
    type TEXT NOT NULL CHECK (type IN (
        'report', 'replacement', 'credit', 'refund', 'correction', 'close', 'reversal'
    )),
    qty REAL CHECK (qty >= 0),
    amount_paise INTEGER CHECK (amount_paise >= 0),
    reference TEXT,
    promised_by TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    request_id TEXT NOT NULL,
    UNIQUE (shop_id, request_id),
    UNIQUE (shop_id, issue_id, id),
    UNIQUE (reverses_id),
    FOREIGN KEY (shop_id, issue_id) REFERENCES supplier_issues(shop_id, id),
    FOREIGN KEY (shop_id, issue_id, reverses_id) REFERENCES supplier_events(shop_id, issue_id, id)
);

CREATE INDEX IF NOT EXISTS supplier_issues_by_supplier ON supplier_issues(shop_id, supplier_id);
CREATE INDEX IF NOT EXISTS supplier_events_by_issue ON supplier_events(shop_id, issue_id, id);
"""


class SupplierError(ValueError):
    """An ambiguous or invalid supplier operation."""


def _name_keys(name):
    return tuple(token.key for token in tokenize(name or "") if not token.sep)


def list_suppliers(ctx):
    return [dict(row) for row in ctx.db.q(
        "SELECT * FROM suppliers WHERE shop_id = ? ORDER BY name, id", (ctx.shop_id,)
    )]


def find_supplier(ctx, name):
    """Return exact matches, then partial matches, for the caller to disambiguate."""
    keys = _name_keys(name)
    if not keys:
        return []
    exact, partial = [], []
    for supplier in list_suppliers(ctx):
        names = [_name_keys(supplier[field]) for field in ("name", "name_hi")]
        if keys in names:
            exact.append(supplier)
        elif any(seq[:len(keys)] == keys or seq[-len(keys):] == keys for seq in names):
            partial.append(supplier)
    return exact or partial


def _supplier(ctx, supplier_id):
    row = ctx.db.one(
        "SELECT * FROM suppliers WHERE shop_id = ? AND id = ?", (ctx.shop_id, supplier_id)
    )
    if row is None:
        raise SupplierError("supplier")
    return dict(row)


def supplier_phone(ctx, supplier_id):
    row = ctx.db.one(
        "SELECT phone FROM suppliers WHERE shop_id = ? AND id = ?", (ctx.shop_id, supplier_id)
    )
    return row["phone"] if row else None


def _ensure_supplier(ctx, name, name_hi=None):
    if not name or not _name_keys(name):
        raise SupplierError("supplier")
    ctx.db.run(
        """INSERT INTO suppliers (shop_id, name, name_hi, created_at) VALUES (?, ?, ?, ?)
           ON CONFLICT DO NOTHING""",
        (ctx.shop_id, name, name_hi, iso(ctx.now())),
    )
    return ctx.db.one(
        "SELECT id FROM suppliers WHERE shop_id = ? AND name = ? COLLATE NOCASE",
        (ctx.shop_id, name),
    )["id"]


def _date(value):
    if value is not None:
        try:
            if date.fromisoformat(value).isoformat() == value:
                return value
        except (TypeError, ValueError):
            pass
        raise SupplierError("promised_by")


def _quantity(value, *, zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise SupplierError("quantity")
    value = round(value, 9)
    if value < 0 or (value == 0 and not zero):
        raise SupplierError("quantity")
    return value


def _amount(value, *, zero=False):
    if type(value) is not int or not (int(not zero) <= value < 2**63):
        raise SupplierError("amount")
    return value


def _cost(total, qty):
    if total is None or not qty:
        return None
    return int((Decimal(total) / Decimal(str(qty))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _existing(ctx, request_id, event_type, issue_id=None):
    if not isinstance(request_id, str) or not request_id.strip():
        raise SupplierError("request_id")
    row = ctx.db.one(
        "SELECT * FROM supplier_events WHERE shop_id = ? AND request_id = ?",
        (ctx.shop_id, request_id),
    )
    if row and (row["type"] != event_type or (issue_id is not None and row["issue_id"] != issue_id)):
        raise SupplierError("request_id")
    return dict(row) if row else None


def _event(ctx, issue_id, event_type, request_id, *, qty=None, amount_paise=None,
           reference=None, promised_by=None, note=None, reverses_id=None):
    event_id = ctx.db.run(
        """INSERT INTO supplier_events
           (shop_id, issue_id, type, qty, amount_paise, reference, promised_by, note,
            created_at, reverses_id, request_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ctx.shop_id, issue_id, event_type, qty, amount_paise, reference, promised_by, note,
         iso(ctx.now()), reverses_id, request_id),
    )
    return dict(ctx.db.one(
        "SELECT * FROM supplier_events WHERE shop_id = ? AND id = ?", (ctx.shop_id, event_id)
    ))


def _active_events(ctx, issue_id):
    return ctx.db.q(
        """SELECT e.* FROM supplier_events e
           WHERE e.shop_id = ? AND e.issue_id = ? AND e.type <> 'reversal'
           AND NOT EXISTS (
               SELECT 1 FROM supplier_events r WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id
           )
           ORDER BY e.id""",
        (ctx.shop_id, issue_id),
    )


def get_issue(ctx, issue_id):
    issue = ctx.db.one(
        """SELECT i.*, s.name AS supplier_name, s.name_hi AS supplier_name_hi
           FROM supplier_issues i JOIN suppliers s ON s.shop_id = i.shop_id AND s.id = i.supplier_id
           WHERE i.shop_id = ? AND i.id = ?""",
        (ctx.shop_id, issue_id),
    )
    if issue is None:
        return None
    events = _active_events(ctx, issue_id)
    if not events:
        return None
    issue = dict(issue)
    settled_qty = sum(e["qty"] for e in events if e["type"] in ("replacement", "credit", "refund"))
    issue["pending_qty"] = max(0, round(issue["shortage_qty"] - settled_qty, 9))
    issue["status"] = ("closed" if events[-1]["type"] == "close"
                       else "open" if issue["pending_qty"] else "resolved")
    for event_type in ("credit", "refund"):
        issue[f"{event_type}_paise"] = sum(
            e["amount_paise"] for e in events if e["type"] == event_type
        )
    for event in events:
        if event["type"] == "correction":
            for field in ("reference", "promised_by"):
                if event[field] is not None:
                    issue[field] = event[field]
    issue["quoted_unit_paise"] = (
        issue["unit_price_paise"] if issue["unit_price_paise"] is not None
        else _cost(issue["total_paise"], issue["promised_qty"])
    )
    issue["received_unit_paise"] = _cost(issue["total_paise"], issue["received_qty"])
    today = ctx.now().date().isoformat()
    issue["overdue"] = bool(issue["status"] == "open" and issue["promised_by"]
                            and issue["promised_by"] < today)
    issue["undated"] = issue["status"] == "open" and issue["promised_by"] is None
    return issue


def list_issues(ctx, supplier_id=None, *, open_only=False):
    rows = ctx.db.q(
        """SELECT id FROM supplier_issues
           WHERE shop_id = ? AND (? IS NULL OR supplier_id = ?) ORDER BY id DESC""",
        (ctx.shop_id, supplier_id, supplier_id),
    )
    issues = [get_issue(ctx, row["id"]) for row in rows]
    return [issue for issue in issues if issue and (not open_only or issue["status"] == "open")]


def report_details(ctx, *, item=None, unit=None, product_id=None, promised_qty=None,
                   received_qty=None, shortage_qty=None, total_paise=None,
                   unit_price_paise=None, reference=None, promised_by=None, note=None):
    """Validate the same details for the read-back and the confirmed write."""
    if product_id is not None:
        product = ctx.db.one(
            "SELECT name, unit FROM products WHERE shop_id = ? AND id = ?", (ctx.shop_id, product_id)
        )
        if product is None:
            raise SupplierError("item")
        if unit is not None and unit != product["unit"]:
            raise SupplierError("unit")
        item, unit = product["name"], product["unit"]
    if not isinstance(item, str) or not item.strip():
        raise SupplierError("item")
    if not isinstance(unit, str) or not unit.strip():
        raise SupplierError("unit")
    if shortage_qty is None:
        promised_qty = _quantity(promised_qty)
        received_qty = _quantity(received_qty, zero=True)
        if promised_qty <= received_qty:
            raise SupplierError("no_shortage")
        shortage_qty = round(promised_qty - received_qty, 9)
    else:
        shortage_qty = _quantity(shortage_qty)
        if promised_qty is not None or received_qty is not None:
            raise SupplierError("quantity")
    for value in (total_paise, unit_price_paise):
        if value is not None:
            _amount(value, zero=True)
    return dict(product_id=product_id, item=item.strip(), unit=unit, promised_qty=promised_qty,
                received_qty=received_qty, shortage_qty=shortage_qty, total_paise=total_paise,
                unit_price_paise=unit_price_paise, reference=reference, promised_by=_date(promised_by),
                note=note)


def save_report(ctx, request_id, *, supplier_id=None, supplier_name=None, name_hi=None, **details):
    """Persist a confirmed report, creating a confirmed new supplier atomically."""
    with ctx.db.transaction():
        existing = _existing(ctx, request_id, "report")
        if existing:
            return existing, False
        fields = report_details(ctx, **details)
        if supplier_id is None:
            supplier_id = _ensure_supplier(ctx, supplier_name, name_hi)
        _supplier(ctx, supplier_id)
        issue_id = ctx.db.run(
            """INSERT INTO supplier_issues
               (shop_id, supplier_id, product_id, item, unit, promised_qty, received_qty,
                shortage_qty, total_paise, unit_price_paise, reference, promised_by, note, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ctx.shop_id, supplier_id, *fields.values(), iso(ctx.now())),
        )
        return _event(ctx, issue_id, "report", request_id, qty=fields["shortage_qty"]), True


def resolution_details(issue, event_type, *, qty=None, unit=None, amount_paise=None):
    if issue is None or issue["status"] != "open":
        raise SupplierError("issue")
    if event_type == "close":
        return {}
    if unit is not None and unit != issue["unit"]:
        raise SupplierError("unit")
    qty = _quantity(qty)
    if qty > issue["pending_qty"]:
        raise SupplierError("over_resolution")
    fields = {"qty": qty}
    if event_type in ("credit", "refund"):
        fields["amount_paise"] = _amount(amount_paise)
        remaining = issue["total_paise"]
        if remaining is not None:
            remaining -= issue["credit_paise"] + issue["refund_paise"]
            if amount_paise > remaining:
                raise SupplierError("amount")
    return fields


def save_resolution(ctx, request_id, issue_id, event_type, *, note=None, **details):
    if event_type not in ("replacement", "credit", "refund", "close"):
        raise SupplierError("event")
    with ctx.db.transaction():
        existing = _existing(ctx, request_id, event_type, issue_id)
        if existing:
            return existing, False
        fields = resolution_details(get_issue(ctx, issue_id), event_type, **details)
        return _event(ctx, issue_id, event_type, request_id, note=note, **fields), True


def save_correction(ctx, request_id, issue_id, *, reference=None, promised_by=None):
    with ctx.db.transaction():
        existing = _existing(ctx, request_id, "correction", issue_id)
        if existing:
            return existing, False
        issue = get_issue(ctx, issue_id)
        if issue is None or issue["status"] != "open":
            raise SupplierError("issue")
        if not reference and not promised_by:
            raise SupplierError("correction")
        return _event(ctx, issue_id, "correction", request_id, reference=reference,
                      promised_by=_date(promised_by)), True


def reverse_event(ctx, request_id, event_id):
    with ctx.db.transaction():
        target = ctx.db.one(
            "SELECT * FROM supplier_events WHERE shop_id = ? AND id = ?", (ctx.shop_id, event_id)
        )
        if target is None:
            raise SupplierError("event")
        issue_id = target["issue_id"]
        existing = _existing(ctx, request_id, "reversal", issue_id)
        if existing:
            if existing["reverses_id"] != event_id:
                raise SupplierError("request_id")
            return existing, False
        events = _active_events(ctx, issue_id)
        if not events or events[-1]["id"] != event_id:
            raise SupplierError("event")
        return _event(ctx, issue_id, "reversal", request_id, reverses_id=event_id), True


def follow_up(ctx, issues):
    """Prepare a WhatsApp draft for one supplier's open issues."""
    if not issues or any(i["status"] != "open" or i["supplier_id"] != issues[0]["supplier_id"]
                         or i["shop_id"] != ctx.shop_id for i in issues):
        raise SupplierError("issue")
    supplier = issues[0]
    lines = [f"Namaste {supplier['supplier_name']}, yeh samaan baaki hai:"]
    for issue in issues:
        line = f"- {issue['item']}: {issue['pending_qty']:g} {issue['unit']} baaki"
        if issue["reference"]:
            line += f" (ref: {issue['reference']})"
        if issue["promised_by"]:
            line += f", {issue['promised_by']} tak"
        lines.append(line)
    lines.append("Bacha hua samaan kab bhejenge?")
    phone = supplier_phone(ctx, supplier["supplier_id"]) or ""
    digits = "".join(digit for digit in phone if digit in "0123456789")
    if len(digits) == 10:
        digits = "91" + digits
    phone_path = digits if 11 <= len(digits) <= 15 else ""
    return {"label": "WhatsApp draft", "url": f"https://wa.me/{phone_path}?"
            + urlencode({"text": "\n".join(lines)})}


def _marker(words, *phrases):
    """Find a whole phrase and return the bounds of its matching token span."""
    keys = [word.key for word in words]
    for start in range(len(words)):
        for phrase in phrases:
            sequence = [pkey(word) for word in phrase.split()]
            end = start + len(sequence)
            if keys[start:end] == sequence:
                return start, end
    return None


def _quantity_span(words, start=0):
    if start >= len(words) or words[start].raw.startswith("-"):
        return None, None, start
    number = read_number(words, start)
    if number is None:
        return None, None, start
    value, end = number
    unit, factor = UNIT_KEYS.get(words[end].key, (None, 1)) if end < len(words) else (None, 1)
    return value * factor, unit, end + bool(unit)


def _price(words):
    for start in range(len(words)):
        amount, unit, end = _quantity_span(words, start)
        if amount is not None and unit is None and end < len(words):
            marker = _marker(words[end:end + 1], "rupaye", "rupay", "rupees", "rupee", "rs")
            if marker and isfinite(amount) and 0 <= amount < 2**63 / 100:
                return int((Decimal(str(amount)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return None


def _item_details(words, matcher, *, exclude=None):
    if not words:
        return {}
    keys = [word.key for word in words]
    matches = []
    for product in matcher.products.values():
        for alias in (product["name"], product.get("name_hi") or "", *(product.get("aliases") or [])):
            alias_keys = list(_name_keys(alias))
            if keys == alias_keys:
                matches.append(product["id"])
                break
    if len(matches) > 1:
        return {}
    if matches:
        return {"product_id": matches[0]}
    if exclude or any(_quantity_span(words, i)[0] is not None for i in range(len(words))):
        return {}
    return {"item": pretty_name(words)}


def _report_fields(words, matcher):
    """Recognize a bonus deal, expected versus received, or shortage alone."""
    free = _marker(words, "free bole the", "free kaha tha", "free bole")
    expected = _marker(words, "aane the", "aane tha", "aana tha", "milne the")
    shortage = _marker(words, "kam bheja", "kam bheje", "kam bheji")
    if free:
        with_bonus = _marker(words[:free[0]], "ke saath", "ke sath")
        first = _marker(words[:free[0]], "ke")
        if not with_bonus or not first or first[0] == with_bonus[0]:
            return {}
        base, unit, base_end = _quantity_span(words, first[1])
        bonus, bonus_unit, bonus_end = _quantity_span(words, with_bonus[1])
        if base_end != with_bonus[0] or bonus_end != free[0]:
            return {}
        item = _item_details(words[:first[0]], matcher)
        promised = base + bonus if base is not None and bonus is not None else None
        units = [unit, bonus_unit]
        rest = words[free[1]:]
    elif expected:
        promised, unit, end = _quantity_span(words)
        item = _item_details(words[end:expected[0]], matcher)
        units = [unit]
        rest = words[expected[1]:]
    elif shortage:
        missing, unit, end = _quantity_span(words)
        return _item_details(words[end:shortage[0]], matcher) | {"shortage_qty": missing, "unit": unit}
    else:
        return {}
    contrast = _marker(rest, "lekin", "sirf", "par")
    received_words = rest[contrast[1]:] if contrast else rest
    arrived = _marker(received_words, "hi aaye", "hi aae", "hi aaya", "hi aayaa",
                      "aaye", "aae", "aaya", "aayaa", "mila", "mile")
    received, unit, end = _quantity_span(received_words)
    if not arrived or end != arrived[0]:
        received = None
    units = set(filter(None, [*units, unit]))
    return item | {"promised_qty": promised, "received_qty": received,
                   "unit": next(iter(units)) if len(units) == 1 else None,
                   "unit_conflict": len(units) > 1, "total_paise": _price(rest)}


def _reference_and_date(words):
    fields = {}
    reference = _marker(words, "bill number", "bill no", "bill nambar", "reference")
    if reference:
        _, end = reference
        stop = _marker(words[end:], "aaj tak", "kal tak", "parson tak", "parso tak")
        ref_words = words[end:end + stop[0]] if stop else words[end:]
        if ref_words:
            fields["reference"] = " ".join(word.raw for word in ref_words)
    for phrase, days in (("aaj tak", 0), ("kal tak", 1), ("parso tak", 2), ("parson tak", 2)):
        if _marker(words, phrase):
            fields["due_in_days"] = days
            break
    return fields


def detect(u):
    """Propose supplier commands from the registry's Utterance fields."""
    words = u.words
    markers = _marker(words, "wale ne", "wala ne", "ne", "se", "ko", "ka")
    start, end = markers if markers else (0, 0)
    name_words = words[:start]
    if _marker(name_words[:1], "supplier"):
        name_words = name_words[1:]
    rest = words[end:]
    if (_marker(rest, "free bole", "free kaha tha", "aane the", "aane tha", "aana tha",
                "milne the", "kam bheja", "kam bheje", "kam bheji")):
        op, fields = "report", _report_fields(rest, u.m) | _reference_and_date(rest)
    elif name_words and _marker(rest, "kya lena baaki", "kya lena baki", "kya baaki lena"):
        op, fields = "pending", {}
    elif name_words and _marker(rest, "message bhejo", "whatsapp bhejo", "message bhej do"):
        op, fields = "follow_up", {}
    elif name_words and _marker(rest, "hisaab clear", "hisaab band"):
        op, fields = "close", {}
    elif name_words and _marker(rest, "kam kar diye", "kam kar diya", "credit diya"):
        op, fields = "credit", {"amount_paise": _price(rest)}
    elif name_words and _marker(rest, "refund diya", "refund kar diya", "paise wapas diye"):
        op, fields = "refund", {"amount_paise": _price(rest)}
    elif name_words and _marker(rest, "de diya", "de diye", "wapas bheja"):
        marker = _marker(rest, "de diya", "de diye", "wapas bheja")
        qty, unit, qty_end = _quantity_span(rest)
        item = _item_details(rest[qty_end:marker[0]], u.m, exclude=_price(rest) is not None)
        if not unit and not item:
            return None
        op, fields = "replacement", item | {"qty": qty, "unit": unit}
    else:
        fields = _reference_and_date(rest)
        if not fields:
            return None
        op = "correction"
    if name_words:
        fields["supplier_name"] = pretty_name(name_words)
        fields["name_hi"] = " ".join(word.raw for word in name_words)
    parse = Parse(f"supplier.{op}", 0.95, u.text)
    # Standalone mode still supports the pre-registry Parse shape.
    parse.extra = fields | {"strong": True}
    return parse
