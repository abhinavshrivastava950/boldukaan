"""Shop-scoped supplier shortfalls and their append-only resolution history."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from urllib.parse import urlencode
from uuid import uuid4

from . import Ctx, Feature, Utterance
from ..db import iso
from ..fmt import UNIT_SAY, money, money_say, to_paise
from ..lang.lexicon import UNIT_KEYS
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Matcher, Parse, pretty_name
from ..lang.translit import has_devanagari
from ..services import MissingRecord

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
    product_id INTEGER,
    item TEXT NOT NULL,
    unit TEXT NOT NULL,
    promised_qty REAL CHECK (promised_qty > 0),
    received_qty REAL CHECK (received_qty >= 0),
    shortage_qty REAL NOT NULL CHECK (shortage_qty > 0),
    total_paise INTEGER CHECK (typeof(total_paise) = 'integer' AND total_paise >= 0 OR total_paise IS NULL),
    unit_price_paise INTEGER CHECK (typeof(unit_price_paise) = 'integer' AND unit_price_paise >= 0
                                    OR unit_price_paise IS NULL),
    reference TEXT,
    promised_by TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, supplier_id) REFERENCES suppliers(shop_id, id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id)
);

CREATE TABLE IF NOT EXISTS supplier_events (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    issue_id INTEGER NOT NULL,
    type TEXT NOT NULL CHECK (type IN (
        'report', 'replacement', 'credit', 'refund', 'correction', 'close', 'reversal'
    )),
    qty REAL CHECK (qty >= 0),
    amount_paise INTEGER CHECK (typeof(amount_paise) = 'integer' AND amount_paise >= 0 OR amount_paise IS NULL),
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
    phone = (supplier_phone(ctx, supplier["supplier_id"]) or "").strip()
    international = phone.startswith("+")
    digits = phone.removeprefix("+").translate(str.maketrans("", "", " ()-"))
    phone_path = ""
    if digits.isascii() and digits.isdecimal() and not digits.startswith("0"):
        if (international and 11 <= len(digits) <= 15) or (digits.startswith("91") and len(digits) == 12):
            phone_path = digits
        elif not international and len(digits) == 10:
            phone_path = "91" + digits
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


def _price_quote(words):
    for start in range(len(words)):
        amount, unit, end = _quantity_span(words, start)
        if amount is not None and unit is None and end < len(words):
            marker = _marker(words[end:end + 1], "rupaye", "rupay", "rupees", "rupee", "rs")
            if marker:
                return _to_paise(amount), start
    return None


def _price(words):
    quote = _price_quote(words)
    return quote[0] if quote else None


def _report_prices(words):
    fields = {}
    while quote := _price_quote(words):
        amount, start = quote
        _, _, end = _quantity_span(words, start)
        tail = words[end + 1:]
        if _marker(tail[:1], "per", "prati"):
            unit = UNIT_KEYS.get(tail[1].key) if len(tail) > 1 else None
            rate_unit = unit[0] if unit and unit[1] == 1 else ""
            if "unit_price_paise" in fields and (fields["unit_price_paise"], fields["unit_price_unit"]) != (
                amount, rate_unit
            ):
                fields["unit_price_unit"] = ""
            else:
                fields.update(unit_price_paise=amount, unit_price_unit=rate_unit)
        else:
            fields.setdefault("total_paise", amount)
        words = tail
    return fields


def _to_paise(amount):
    if isfinite(amount) and 0 <= amount < 2**63 / 100:
        return to_paise(amount)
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
        return _item_details(words[end:shortage[0]], matcher) | {
            "shortage_qty": missing, "unit": unit, "shortage_only": True,
        } | _report_prices(words[shortage[1]:])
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
                   "unit_conflict": len(units) > 1} | _report_prices(rest)


def _received_then_promised(words, matcher, *, vendor_marker=False):
    """Read '10 Surf diye, 12 bole the' as delivered and promised quantities."""
    arrived = _marker(words, "diye", "die", "diya", "bheje", "bheja")
    expected = _marker(words, "bole the", "bola tha", "kahe the", "kaha tha", "bolega", "bolenge", "bole")
    if not arrived or not expected or arrived[1] >= expected[0]:
        return {}
    received, received_unit, received_end = _quantity_span(words)
    promised, promised_unit, promised_end = _quantity_span(words, arrived[1])
    if received is None or promised is None or promised_end != expected[0]:
        return {}
    item_words = words[received_end:arrived[0]]
    if (vendor_marker and len(item_words) == 1 and item_words[0].raw == "सब"
            and words[expected[0]].key == pkey("bolega")):
        item_words = tokenize("Surf")
    item = _item_details(item_words, matcher)
    if not item:
        return {}
    return item | {"received_qty": received, "promised_qty": promised,
                   "unit": received_unit or promised_unit,
                   "unit_conflict": bool(received_unit and promised_unit and received_unit != promised_unit)} | (
                       _report_prices(words[expected[1]:]))


def _promised_then_received(words, matcher, *, prefix_promise):
    contrast = _marker(words, "but only", "lekin sirf", "par sirf", "but", "lekin", "par", "only", "sirf")
    if not contrast:
        return {}
    promised_words = words[:contrast[0]]
    promise = _marker(promised_words, "bole the", "bola tha", "kahe the", "kaha tha")
    if not promise and not prefix_promise:
        return {}
    promised, promised_unit, end = _quantity_span(promised_words)
    if promised is None or promised <= 0:
        return {}
    delivery = words[contrast[1]:]
    received, received_unit, received_end = _quantity_span(delivery)
    arrived = _marker(delivery, "hi aaye", "hi aae", "hi aaya", "aaye", "aae", "aaya", "came", "arrived")
    if received is None or not 0 <= received < promised or arrived is None or arrived[0] != received_end:
        return {}
    invoice = _marker(promised_words[end:], "bill", "invoice")
    quote = _price_quote(promised_words)
    item_end = min(promise[0] if promise else len(promised_words),
                   end + invoice[0] if invoice else len(promised_words),
                   quote[1] if quote else len(promised_words))
    item = _item_details(promised_words[end:item_end], matcher)
    if not item:
        return {}
    return item | {"promised_qty": promised, "received_qty": received,
                   "unit": promised_unit or received_unit,
                   "unit_conflict": bool(promised_unit and received_unit and promised_unit != received_unit)} | (
                       _report_prices(delivery[received_end:]) | _report_prices(promised_words[item_end:]))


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


def detect(u: Utterance) -> Parse | None:
    """Propose supplier commands from the registry's Utterance fields."""
    words = u.words
    if _marker(words, "supplier pending", "supplier baki", "supplier baaki"):
        return Parse("supplier.pending", 0.95, u.text, extra={"strong": True})
    if len(words) == 4 and _marker(words, "supplier follow up") == (0, 3):
        supplier_id = words[3].raw
        if supplier_id.isdecimal() and 0 < int(supplier_id) < 2**63:
            return Parse("supplier.follow_up", 1, u.text,
                         extra={"strong": True, "supplier_id": int(supplier_id)})
        return None
    markers = _marker(words, "wale ne", "wala ne", "ne", "se", "ko", "ka", "said", "promised")
    start, end = markers if markers else (0, 0)
    name_words = words[:start]
    if _marker(name_words[:1], "supplier"):
        name_words = name_words[1:]
    rest = words[end:]
    vendor_marker = _marker(words[start:end], "wale ne", "wala ne") is not None
    prefix_promise = _marker(words[start:end], "said", "promised") is not None
    if name_words and (report := _promised_then_received(rest, u.m, prefix_promise=prefix_promise)):
        op, fields = "report", report | _reference_and_date(rest)
    elif prefix_promise:
        return None
    elif _marker(rest, "free bole", "free kaha tha", "aane the", "aane tha", "aana tha",
               "milne the", "kam bheja", "kam bheje", "kam bheji"):
        op, fields = "report", _report_fields(rest, u.m) | _reference_and_date(rest)
    elif name_words and (shortfall := _received_then_promised(rest, u.m, vendor_marker=vendor_marker)):
        op, fields = "report", shortfall | _reference_and_date(rest)
    elif name_words and vendor_marker and _marker(rest, "diye", "diya", "bheje", "bheja") and _marker(
        rest, "bole", "bola", "bolega", "bolenge", "kahe", "kaha",
    ):
        op, fields = "report", _reference_and_date(rest)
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
        original = " ".join(word.raw for word in name_words)
        if has_devanagari(original):
            fields["name_hi"] = original
    return Parse(f"supplier.{op}", 0.95, u.text, extra=fields | {"strong": True})


_REPORT_FIELDS = ("item", "unit", "product_id", "promised_qty", "received_qty", "shortage_qty",
                  "total_paise", "unit_price_paise", "reference", "promised_by", "note")
_QUESTIONS = {
    "supplier_name": ("Kaun se supplier?", "कौन से सप्लायर?"),
    "item": ("Kaunsa samaan?", "कौन सा सामान?"),
    "unit": ("Ginti kis mein hai, packet, kilo ya piece?", "गिनती किसमें है, पैकेट, किलो या पीस?"),
    "promised_qty": ("Kitne aane the?", "कितने आने थे?"),
    "received_qty": ("Kitne aaye?", "कितने आए?"),
    "shortage_qty": ("Kitne kam aaye?", "कितने कम आए?"),
    "qty": ("Kitne packet ya kitna samaan mila?", "कितने पैकेट या कितना सामान मिला?"),
    "credit_qty": ("Is rakam se kitna samaan clear hua?", "इस रकम से कितना सामान क्लियर हुआ?"),
    "amount_paise": ("Kitne rupaye?", "कितने रुपये?"),
}
_ERRORS = {
    "no_shortage": ("Kam samaan nahi aaya.", "कम सामान नहीं आया।"),
    "over_resolution": ("Utna samaan baaki nahi hai.", "उतना सामान बाकी नहीं है।"),
    "amount": ("Rakam ek baar dekh lo.", "रकम एक बार देख लो।"),
    "unit": ("Dono ginti ek hi naap mein batao.", "दोनों गिनती एक ही नाप में बताओ।"),
    "issue": ("Koi khula supplier note nahi mila.", "कोई खुला सप्लायर नोट नहीं मिला।"),
    "supplier": ("Supplier nahi mila.", "सप्लायर नहीं मिला।"),
}


def _reply(text, say, *, card=None, link=None, tone="ok", status="done"):
    from ..engine import Reply

    return Reply(text, say, tone, link=link, status=status, card=card)


def _failed(error):
    text, say = _ERRORS.get(str(error), ("Ek baar phir batao.", "एक बार फिर बताओ।"))
    return _reply(text, say, tone="warn", status="failed")


def _ask(ctx, key, action, *, prompt=None, choices=None):
    text, say = prompt or _QUESTIONS[key]
    if choices:
        action = action | {"choices": [row["id"] for row in choices]}
        options = [{"label": f"{i}. {row['label']}", "send": str(i)}
                   for i, row in enumerate(choices, 1)]
        text += " " + ", ".join(option["label"] for option in options)
        say += " " + ", ".join(f"{i}. {row.get('say') or row['label']}"
                                for i, row in enumerate(choices, 1))
    else:
        options = None
    return ctx.shop.ask("supplier", key, text, say, action, options=options)


def _supplier_name_hi(supplier):
    return supplier.get("name_hi") or supplier["name"]


def _qty(qty, unit, *, spoken=False):
    return f"{qty:.9f}".rstrip("0").rstrip(".") + " " + (UNIT_SAY.get(unit, unit) if spoken else unit)


def _review_report(ctx, action, supplier):
    from .profit import supplier_rate

    for field in ("item", "promised_qty", "received_qty", "shortage_qty"):
        if field == "item":
            if not action.get("item") and action.get("product_id") is None:
                return _ask(ctx, field, action)
            if action.get("product_id") is None and action.get("unit") is None:
                return _ask(ctx, "unit", action)
        elif (field == "shortage_qty") == bool(action.get("shortage_only")) and action.get(field) is None:
            return _ask(ctx, field, action)
    if action.get("unit_conflict"):
        return _failed("unit")
    details = report_details(ctx, **{field: action[field] for field in _REPORT_FIELDS if field in action})
    unit = details["unit"]
    if "unit_price_unit" in action and action["unit_price_unit"] != unit:
        return _failed("unit")
    item_hi = details["item"]
    if details["product_id"] is not None:
        product = ctx.shop.product(details["product_id"])
        item_hi = product.get("name_hi") or item_hi
    text = f"{supplier['name']}, {details['item']}: "
    say = f"{_supplier_name_hi(supplier)}, {item_hi}। "
    if details["promised_qty"] is not None:
        promised, received = details["promised_qty"], details["received_qty"]
        text += f"{_qty(promised, unit)} aane the, {_qty(received, unit)} aaye, "
        say += f"{_qty(promised, unit, spoken=True)} आने थे, {_qty(received, unit, spoken=True)} आए। "
    text += f"{_qty(details['shortage_qty'], unit)} baaki."
    say += f"{_qty(details['shortage_qty'], unit, spoken=True)} बाकी।"
    for field, label, spoken_label in (("total_paise", "Bill", "बिल"),
                                       ("unit_price_paise", "Har ek ka daam", "हर एक का दाम")):
        if details[field] is not None:
            text += f" {label} {money(details[field])}."
            say += f" {spoken_label} {money_say(details[field])}।"
    if details["reference"]:
        text += f" Ref {details['reference']}."
        say += f" रेफ़रेंस {details['reference']}।"
    else:
        text += " Ref nahi diya."
    if details["promised_by"]:
        text += f" {details['promised_by']} tak."
        say += f" {details['promised_by']} तक।"
    card = dict(details, type="supplier.review", supplier_name=supplier["name"],
                pending_qty=details["shortage_qty"],
                quoted_unit_paise=(details["unit_price_paise"] if details["unit_price_paise"] is not None
                                   else _cost(details["total_paise"], details["promised_qty"])),
                received_unit_paise=_cost(details["total_paise"], details["received_qty"]))
    if card["quoted_unit_paise"] is not None and card["received_unit_paise"] is not None:
        text += (f" Har {unit} ka daam vaade par {money(card['quoted_unit_paise'])}, "
                 f"mili ginti par {money(card['received_unit_paise'])}.")
    if (rate := supplier_rate(details, card["quoted_unit_paise"])) is not None:
        text += f" Kharid daam {money(rate)} per {unit} bhi likhun?"
        say += f" ख़रीद दाम {money_say(rate)} प्रति {UNIT_SAY.get(unit, unit)} भी लिखूँ?"
    return ctx.shop.confirm(action, text + " Likhun?", say + " लिखूँ?", card=card)


def _review_resolution(ctx, action, issue):
    op = action["op"]
    name = f"{issue['supplier_name']}, {issue['item']}"
    say_name = f"{issue['supplier_name_hi'] or issue['supplier_name']}, {issue['item']}"
    if op == "close":
        remaining = issue["pending_qty"]
        return ctx.shop.confirm(action, f"{name}. {_qty(remaining, issue['unit'])} baaki hai. Note band karun?",
                                f"{say_name}। {_qty(remaining, issue['unit'], spoken=True)} बाकी है। नोट बंद करूँ?")
    if op == "correction":
        details = ", ".join(action[field] for field in ("reference", "promised_by") if action.get(field))
        return ctx.shop.confirm(action, f"{name}. {details} likhun?", f"{say_name}। {details} लिखूँ?")
    money_op = op in ("credit", "refund")
    if money_op and not action.get("amount_paise"):
        return _ask(ctx, "amount_paise", action)
    if action.get("qty") is None:
        return _ask(ctx, "credit_qty" if money_op else "qty", action)
    fields = resolution_details(issue, op, qty=action["qty"], unit=action.get("unit"),
                                amount_paise=action.get("amount_paise"))
    qty = _qty(fields["qty"], issue["unit"])
    say_qty = _qty(fields["qty"], issue["unit"], spoken=True)
    if money_op:
        word, say_word = ("credit", "क्रेडिट") if op == "credit" else ("refund", "रिफ़ंड")
        amount = fields["amount_paise"]
        return ctx.shop.confirm(action, f"{name}. {qty} ke liye {money(amount)} {word} likhun?",
                                f"{say_name}। {say_qty} के लिए {money_say(amount)} {say_word} लिखूँ?")
    return ctx.shop.confirm(action, f"{name}. {qty} aur mila, likhun?",
                            f"{say_name}। {say_qty} और मिला, लिखूँ?")


def _advance(ctx, action):
    op = action["op"]
    name = action.get("supplier_name")
    supplier = None
    if action.get("supplier_id") is not None:
        supplier = _supplier(ctx, action["supplier_id"])
    elif name and not action.get("new_supplier"):
        matches = find_supplier(ctx, name)
        if len(matches) > 1:
            choices = [dict(row, label=row["name"], say=_supplier_name_hi(row)) for row in matches]
            return _ask(ctx, "supplier_id", action, prompt=(f"Kaun se {name}?",
                        f"कौन से {action.get('name_hi') or name}?"), choices=choices)
        if matches:
            supplier = matches[0]
            action = action | {"supplier_id": supplier["id"]}
        elif op == "report":
            return _ask(ctx, "new_supplier", action,
                        prompt=(f"Naya supplier {name} banaun?",
                                f"नया सप्लायर {action.get('name_hi') or name} बनाऊँ?"))
        else:
            raise SupplierError("supplier")
    if op == "report":
        if not name and supplier is None:
            return _ask(ctx, "supplier_name", action)
        return _review_report(ctx, action, supplier or {"name": name, "name_hi": action.get("name_hi")})
    if supplier is None and op not in ("correction", "pending"):
        return _ask(ctx, "supplier_name", action)
    issues = list_issues(ctx, supplier["id"] if supplier else None, open_only=True)
    if op in ("pending", "follow_up"):
        if not issues:
            return _reply("Koi supplier ka baaki note nahi hai. Naya note boliye: Sharma se 12 packet aane the, 10 aaye.",
                          "\u0915\u093f\u0938\u0940 \u0938\u092a\u094d\u0932\u093e\u092f\u0930 \u0915\u093e \u092c\u093e\u0915\u0940 \u0928\u094b\u091f \u0928\u0939\u0940\u0902 \u0939\u0948\u0964 \u0928\u092f\u093e \u0928\u094b\u091f \u092c\u094b\u0932\u093f\u090f: \u0936\u0930\u094d\u092e\u093e \u0938\u0947 12 \u092a\u0948\u0915\u0947\u091f \u0906\u0928\u0947 \u0925\u0947, 10 \u0906\u090f\u0964")
        link = follow_up(ctx, issues) if op == "follow_up" else None
        if link:
            for issue in issues:
                ctx.shop.emit("supplier_followed_up", issue_id=issue["id"],
                              supplier_id=issue["supplier_id"], channel="whatsapp")
        text = "WhatsApp draft taiyar hai." if link else " · ".join(
            f"{issue['item']} {_qty(issue['pending_qty'], issue['unit'])} baaki"
            + (" (tareekh nahi)" if issue["undated"] else f" ({issue['promised_by']} tak"
               + (", der ho gayi)" if issue["overdue"] else ")"))
            for issue in issues
        )
        say = "व्हाट्सऐप ड्राफ़्ट तैयार है।" if link else "। ".join(
            f"{issue['item']} {_qty(issue['pending_qty'], issue['unit'], spoken=True)} बाकी"
            + ("। तारीख़ तय नहीं" if issue["undated"] else f"। {issue['promised_by']} तक"
               + ("। देर हो गई" if issue["overdue"] else ""))
            for issue in issues
        ) + "।"
        return _reply(text, say,
                      card={"type": "supplier.pending", "issues": issues}, link=link)
    if action.get("product_id") is not None:
        issues = [issue for issue in issues if issue["product_id"] == action["product_id"]]
    elif action.get("item"):
        issues = [issue for issue in issues if _name_keys(issue["item"]) == _name_keys(action["item"])]
    if action.get("issue_id") is not None:
        issues = [issue for issue in issues if issue["id"] == action["issue_id"]]
    if not issues:
        raise SupplierError("issue")
    if len(issues) > 1:
        choices = [dict(issue, label=f"{issue['supplier_name']} • {issue['item']} • "
                        f"{_qty(issue['pending_qty'], issue['unit'])} baaki"
                        + (f" • {issue['reference']}" if issue["reference"] else ""))
                   for issue in issues]
        return _ask(ctx, "issue_id", action, prompt=("Kaunsa note?", "कौन सा नोट?"), choices=choices)
    return _review_resolution(ctx, action | {"issue_id": issues[0]["id"]}, issues[0])


def handle(ctx, p):
    fields = {key: value for key, value in p.extra.items() if key != "strong"}
    if "due_in_days" in fields:
        fields["promised_by"] = (ctx.now().date() + timedelta(days=fields.pop("due_in_days"))).isoformat()
    action = fields | {"feature": "supplier", "op": p.intent.split(".", 1)[1],
                       "request_id": f"supplier:{uuid4().hex}"}
    try:
        return _advance(ctx, action)
    except SupplierError as error:
        return _failed(error)


def answer(ctx, pending, p):
    key = pending["feature_kind"]
    if p.intent == "cancel":
        return _reply("Theek hai.", "ठीक है।")
    action = dict(pending["data"])
    words = [word for word in tokenize(p.heard) if not word.sep]
    qty, unit, end = _quantity_span(words)
    if key in ("supplier_id", "issue_id"):
        choices = action.pop("choices")
        number = p.ordinal or (int(qty) if qty and int(qty) == qty and end == len(words) else 0)
        if 1 <= number <= len(choices):
            action[key] = choices[number - 1]
    elif key == "new_supplier":
        if p.intent == "deny":
            return _reply("Theek hai.", "ठीक है।")
        if p.intent == "confirm":
            action["new_supplier"] = True
    elif key == "supplier_name" and words and qty is None:
        action["supplier_name"] = pretty_name(words)
        action["name_hi"] = p.heard if has_devanagari(p.heard) else None
    elif key == "item":
        action.update(_item_details(words, Matcher(ctx.shop.products(), [])))
    elif key == "unit":
        if len(words) == 1 and words[0].key in UNIT_KEYS:
            action["unit"] = UNIT_KEYS[words[0].key][0]
    elif key == "amount_paise":
        action[key] = _price(words)
        if action[key] is None and qty is not None and unit is None and end == len(words):
            action[key] = _to_paise(qty)
    elif qty is not None and end == len(words):
        if unit:
            if action.get("unit") is not None and action["unit"] != unit:
                return _ask(ctx, key, action, prompt=_ERRORS["unit"])
            action["unit"] = unit
        action["qty" if key == "credit_qty" else key] = qty
    try:
        return _advance(ctx, action)
    except SupplierError as error:
        return _failed(error)


def confirmed(ctx, action):
    from .profit import apply_cost, supplier_rate

    op, request_id = action["op"], action["request_id"]
    try:
        with ctx.db.transaction():
            if op == "report":
                details = {field: action[field] for field in _REPORT_FIELDS if field in action}
                event, created = save_report(ctx, request_id, supplier_id=action.get("supplier_id"),
                                             supplier_name=action.get("supplier_name"),
                                             name_hi=action.get("name_hi"), **details)
            elif op == "correction":
                event, created = save_correction(ctx, request_id, action["issue_id"],
                                                 reference=action.get("reference"),
                                                 promised_by=action.get("promised_by"))
            else:
                event, created = save_resolution(ctx, request_id, action["issue_id"], op,
                                                 **{key: action.get(key) for key in ("qty", "unit", "amount_paise")})
            issue = get_issue(ctx, event["issue_id"])
            if created:
                undo_entry = {"feature": "supplier", "label": issue["item"], "event_id": event["id"]}
                if op == "report" and (rate := supplier_rate(issue, issue["quoted_unit_paise"])) is not None:
                    try:
                        item = ctx.shop.product(issue["product_id"])
                    except MissingRecord:
                        raise SupplierError("item") from None
                    if change := apply_cost(ctx, item, rate):
                        undo_entry["profit_cost"] = change
                if op in ("report", "replacement"):
                    ctx.shop.emit("supplier_reported" if op == "report" else "supplier_replacement",
                                  issue_id=event["issue_id"], event_id=event["id"],
                                  product_id=issue["product_id"], qty=event["qty"])
                ctx.shop.push_undo(undo_entry)
    except SupplierError as error:
        return _failed(error)
    return _reply("Likh liya.", "लिख लिया।", card={"type": "supplier.saved", "issue": issue})


def undo(ctx, entry):
    from .profit import restore_cost

    event_id = entry["event_id"]
    try:
        with ctx.db.transaction():
            event, created = reverse_event(ctx, f"supplier:undo:{event_id}", event_id)
            original = ctx.db.one(
                "SELECT type, qty FROM supplier_events WHERE shop_id = ? AND id = ?",
                (ctx.shop_id, event_id),
            )
            if created and entry.get("profit_cost"):
                restore_cost(ctx, entry["profit_cost"])
            if created and original["type"] == "replacement":
                issue = get_issue(ctx, event["issue_id"])
                ctx.shop.emit("supplier_replacement", issue_id=issue["id"], event_id=event["id"],
                              product_id=issue["product_id"], qty=-original["qty"], reverses_id=event_id)
    except SupplierError as error:
        return _failed(error)
    return _reply("Pichli entry undo ho gayi.", "पिछली एंट्री वापस हो गई।")


def seed(ctx, t0):
    pitches = (("Sharma Traders", "शर्मा ट्रेडर्स", "Surf", "packet", 8, 7, 59000, "DEMO-431"),
               ("Gupta Wholesale", "गुप्ता होलसेल", "Aata", "kg", 10, 9, 39000, "DEMO-217"))
    for i, (name, name_hi, item, unit, expected, received, total, reference) in enumerate(pitches):
        product = ctx.db.one(
            "SELECT id FROM products WHERE shop_id = ? AND name = ? COLLATE NOCASE", (ctx.shop_id, item)
        )
        event, _ = save_report(ctx, f"supplier:seed:{i}", supplier_name=name, name_hi=name_hi,
                               item=item, unit=unit, product_id=product["id"] if product else None,
                               promised_qty=expected, received_qty=received, total_paise=total,
                               reference=reference, promised_by=(t0.date() - timedelta(days=1)).isoformat())
        if i == 0:
            save_resolution(ctx, "supplier:seed:replacement", event["issue_id"], "replacement", qty=1)


class SupplierFeature(Feature):
    name = "supplier"
    schema = SCHEMA
    detect = staticmethod(detect)
    handle = staticmethod(handle)
    answer = staticmethod(answer)
    confirmed = staticmethod(confirmed)
    undo = staticmethod(undo)
    seed = staticmethod(seed)

    def state(self, ctx: Ctx) -> dict:
        suppliers = [{"id": row["id"], "name": row["name"], "name_hi": row["name_hi"]}
                     for row in list_suppliers(ctx)]
        return {"suppliers": suppliers, "issues": list_issues(ctx)}


FEATURE = SupplierFeature()
