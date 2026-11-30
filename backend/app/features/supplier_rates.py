"""Compare the latest known per-unit purchase rate for each supplier."""

from __future__ import annotations

from datetime import datetime
from math import isfinite

from . import Ctx, Feature, Utterance
from .supplier import find_supplier
from ..db import IST, iso
from ..fmt import UNIT_SAY, money, money_say, to_paise
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse, pretty_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS supplier_rates (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL,
    supplier TEXT NOT NULL,
    supplier_hi TEXT,
    rate_paise INTEGER NOT NULL CHECK (rate_paise > 0),
    purchased INTEGER NOT NULL CHECK (purchased IN (0, 1)),
    created_at TEXT NOT NULL,
    purchase_anchor INTEGER NOT NULL,
    reverses_id INTEGER UNIQUE,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES supplier_rates(shop_id, id)
);
CREATE INDEX IF NOT EXISTS supplier_rates_by_product ON supplier_rates(shop_id, product_id);
"""


def _keys(text):
    return tuple(token.key for token in tokenize(text or "") if not token.sep)


def _product(u, words):
    match = u.m.product_at(words, 0, allow_verbish=True, fuzzy=False)
    return match[0] if match and match[1] == len(words) else None


def _day(timestamp):
    value = datetime.fromisoformat(timestamp)
    return (value.astimezone(IST) if value.tzinfo else value).date().isoformat()


def ranked_rates(ctx: Ctx, product_id: int) -> list[dict]:
    """Use active bill lines and owner rates, keeping purchase date separate from quote date."""
    rows = ctx.db.q(
        """SELECT id, supplier, NULL AS supplier_hi, unit_cost_paise AS rate_paise,
                  1 AS purchased, created_at, 'bill' AS source, id AS purchase_anchor
           FROM purchases p WHERE shop_id = ? AND product_id = ? AND supplier IS NOT NULL
             AND reverses_id IS NULL AND NOT EXISTS (
               SELECT 1 FROM purchases r WHERE r.shop_id = p.shop_id AND r.reverses_id = p.id)
           UNION ALL
           SELECT id, supplier, supplier_hi, rate_paise, purchased, created_at, 'voice' AS source, purchase_anchor
           FROM supplier_rates p WHERE shop_id = ? AND product_id = ?
             AND reverses_id IS NULL AND NOT EXISTS (
               SELECT 1 FROM supplier_rates r WHERE r.shop_id = p.shop_id AND r.reverses_id = p.id)
           ORDER BY created_at DESC, purchase_anchor DESC, source DESC, id DESC""",
        (ctx.shop_id, product_id, ctx.shop_id, product_id),
    )
    suppliers, identities = {}, {}
    for row in rows:
        heard = row["supplier"]
        if heard not in identities:
            matches = find_supplier(ctx, heard)
            identities[heard] = matches[0] if len(matches) == 1 else {}
        supplier = identities[heard]
        name = supplier.get("name", heard)
        rate = suppliers.setdefault(_keys(name), {
            "supplier": name, "supplier_hi": supplier.get("name_hi") or row["supplier_hi"] or name,
            "rate_paise": None, "last_purchase_date": None,
        })
        day = _day(row["created_at"])
        if row["purchased"] and rate["last_purchase_date"] is None:
            rate["last_purchase_date"] = day
        if row["rate_paise"] and rate["rate_paise"] is None:
            rate.update(rate_paise=row["rate_paise"], rate_date=day,
                        source="purchase" if row["purchased"] else "quote")
    return sorted((rate for rate in suppliers.values() if rate["rate_paise"] is not None),
                  key=lambda rate: (rate["rate_paise"], rate["supplier"].casefold()))


COMPARE_SUFFIXES = tuple(map(_keys, (
    "sabse sasta kaun deta hai", "sabse sasta kaun deta", "ka rate compare karo",
    "ka rate compare kijiye", "ka daam compare karo", "ki keemat ki tulna karo",
)))
COMPARE_PREFIXES = tuple(map(_keys, (
    "which supplier is cheapest for", "cheapest supplier for", "compare supplier prices for",
)))
CURRENCY = {pkey(word) for word in ("rupee", "rupees", "rupaye", "rupay", "rupya", "rs", "each")}


def _detect_rate(u, keys):
    words = u.words
    for marker, suffix, purchased in (
        ("ne", "mein diya", True), ("ne", "me diya", True),
        ("ka", "hai", False), ("sold", "", True),
    ):
        end = _keys(suffix)
        if end and keys[-len(end):] != end:
            continue
        body = words[:-len(end)] if end else words
        for index, word in enumerate(body[1:], 1):
            if index > 5 or word.key != pkey(marker) or any(t.is_number for t in body[:index]):
                continue
            item = body[index + 1:]
            for split in range(1, len(item)):
                amount_at = split + 1 if marker == "sold" else split
                if amount_at == len(item) or (marker == "sold" and item[split].key != pkey("for")):
                    continue
                pid = _product(u, item[:split])
                if pid is None:
                    continue
                amount_token = item[amount_at]
                number = read_number(item, amount_at)
                if amount_token.raw.startswith(("-", "−")) and amount_token.roman.replace(".", "").isdecimal():
                    number = (0, amount_at + 1)
                if not number or any(t.key not in CURRENCY for t in item[number[1]:]):
                    continue
                value = number[0]
                paise = to_paise(value) if isfinite(value) and 0 < value < 2**63 / 100 else 0
                return Parse("supplier_rates.record", 1, u.text, extra={
                    "strong": True, "product_id": pid, "supplier": pretty_name(body[:index]),
                    "supplier_hi": " ".join(t.raw for t in body[:index]),
                    "rate_paise": paise, "purchased": purchased,
                })
    return None


class SupplierRatesFeature(Feature):
    name = "supplier_rates"
    schema = SCHEMA
    priority = 79

    def detect(self, u: Utterance) -> Parse | None:
        keys = tuple(t.key for t in u.words)
        for phrase in COMPARE_SUFFIXES:
            if keys[-len(phrase):] == phrase:
                return self.comparison(u, u.words[:-len(phrase)])
        for phrase in COMPARE_PREFIXES:
            if keys[:len(phrase)] == phrase:
                return self.comparison(u, u.words[len(phrase):])
        return _detect_rate(u, keys)

    @staticmethod
    def comparison(u, item):
        return Parse("supplier_rates.compare", 1, u.text,
                     extra={"strong": True, "product_id": _product(u, item)})

    def handle(self, ctx, p):
        from ..engine import Reply

        pid = p.extra["product_id"]
        if pid is None:
            return Reply("Kis saamaan ka supplier rate chahiye? Saamaan ka poora naam boliye.",
                         "किस सामान का सप्लायर रेट चाहिए? सामान का पूरा नाम बोलिए।", "warn")
        product = ctx.shop.product(pid)
        unit = product["unit"]
        unit_hi = UNIT_SAY.get(unit, unit)
        if p.intent.endswith(".compare"):
            rows = ranked_rates(ctx, pid)
            card = {"type": p.intent, "item": product["name"], "unit": unit, "rows": rows}
            if not rows:
                return Reply(f"{product['name']} ka supplier rate abhi darj nahi hai.",
                             f"{product['name_hi']} का सप्लायर रेट अभी दर्ज नहीं है।", card=card)
            text = [f"{row['supplier']} {money(row['rate_paise'])}/{unit}"
                    f" (aakhri khareed {row['last_purchase_date'] or 'darj nahi'})" for row in rows]
            say = [f"{row['supplier_hi']} से {money_say(row['rate_paise'])} प्रति {unit_hi}। "
                   f"आख़िरी ख़रीद {row['last_purchase_date'] or 'दर्ज नहीं'}।" for row in rows]
            return Reply(f"{product['name']} ke supplier rate, saste se: {', '.join(text)}.",
                         f"{product['name_hi']} के सप्लायर रेट। सबसे सस्ता पहले। {' '.join(say)}", card=card)

        rate = p.extra["rate_paise"]
        if not 0 < rate < 2**63:
            return Reply("Ek unit ka sahi khareed daam boliye.",
                         "एक यूनिट का सही ख़रीद दाम बोलिए।", "warn", status="failed")
        name = p.extra["supplier"]
        matches = find_supplier(ctx, p.extra["supplier_hi"])
        if len(matches) > 1:
            return Reply("Kaunse supplier ka rate? Poora naam bolkar rate dobara batayein.",
                         "कौनसे सप्लायर का रेट? पूरा नाम बोलकर रेट दोबारा बताइए।", "warn", status="failed")
        supplier = matches[0] if matches else {}
        name = supplier.get("name", name)
        name_hi = supplier.get("name_hi") or p.extra["supplier_hi"]
        action = {"feature": self.name, "product_id": pid, "supplier": name, "supplier_hi": name_hi,
                  "rate_paise": rate, "purchased": p.extra["purchased"]}
        label = "khareed rate" if action["purchased"] else "bataya hua rate"
        spoken = "ख़रीद रेट" if action["purchased"] else "बताया हुआ रेट"
        return ctx.shop.confirm(
            action, f"{name} se {product['name']}, {money(rate)}/{unit} {label} likhun?",
            f"{name_hi} से {product['name_hi']}, {money_say(rate)} प्रति {unit_hi} {spoken} लिखूँ?",
        )

    def confirmed(self, ctx, action):
        from ..engine import Reply

        pid = action["product_id"]
        if not ctx.db.one("SELECT 1 FROM products WHERE shop_id = ? AND id = ? AND archived = 0",
                          (ctx.shop_id, pid)):
            return Reply("Yeh saamaan ab stock list mein nahi hai.", "यह सामान अब स्टॉक लिस्ट में नहीं है।",
                         "warn", status="failed")
        # The tables have independent IDs and second-resolution timestamps. Remember
        # which purchase rows already existed to order voice and bills in the same second.
        purchase_anchor = ctx.db.one(
            "SELECT COALESCE(MAX(id), 0) AS anchor FROM purchases WHERE shop_id = ? AND product_id = ?",
            (ctx.shop_id, pid),
        )["anchor"]
        row_id = ctx.db.run(
            """INSERT INTO supplier_rates
                 (shop_id, product_id, supplier, supplier_hi, rate_paise, purchased, created_at, purchase_anchor)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (ctx.shop_id, pid, action["supplier"], action["supplier_hi"], action["rate_paise"],
             action["purchased"], iso(ctx.now()), purchase_anchor),
        )
        ctx.shop.push_undo({"feature": self.name, "id": row_id, "label": action["supplier"]})
        return Reply("Supplier ka rate likh diya.", "सप्लायर का रेट लिख दिया।")

    def undo(self, ctx, entry):
        from ..engine import Reply

        ctx.db.run(
            """INSERT INTO supplier_rates
                 (shop_id, product_id, supplier, supplier_hi, rate_paise, purchased, created_at, purchase_anchor, reverses_id)
               SELECT shop_id, product_id, supplier, supplier_hi, rate_paise, purchased, ?, purchase_anchor, id
               FROM supplier_rates WHERE shop_id = ? AND id = ? AND reverses_id IS NULL
               ON CONFLICT(reverses_id) DO NOTHING""",
            (iso(ctx.now()), ctx.shop_id, entry["id"]),
        )
        return Reply("Woh supplier rate hata diya.", "वह सप्लायर रेट हटा दिया।")


FEATURE = SupplierRatesFeature()
