"""Confirmed purchase prices and a spoken, partial-coverage profit estimate."""

from __future__ import annotations

import re

from .. import fmt
from ..db import iso
from ..lang.lexicon import UNIT_KEYS
from ..lang.normalize import tokenize
from ..lang.parse import Parse
from ..services import MissingRecord, inventory
from . import Feature
from .expenses import expense_entries, spoken_amount
from .stock import estimate_profit, matching_products, report_periods


_COST = r"(?:khar(?:ee|i)d(?:i)?(?: (?:daam|bhaav|bhav))?|ख़?रीद(?: (?:दाम|भाव))?|cost(?: price)?)"
_COST_STATEMENT = (
    re.compile(rf"(?P<item>.+?) (?:ka|ki|ke|का|की|के) {_COST} (?P<rate>.+)", re.IGNORECASE),
    re.compile(r"(?:set )?(?:cost(?: price)?|purchase price) of (?P<item>.+?) (?:is|to) (?P<rate>.+)", re.IGNORECASE),
)
_IMPLICIT_COST = re.compile(
    r"(?P<body>.+) (?:mein|me|में|मे) (?:aata|aati|आता|आती) (?:hai|है)", re.IGNORECASE
)
_RATE_END = re.compile(
    r"(?: (?:hai|hain|है|हैं|rakho|रखो|likho|लिखो|likh do|लिख दो))?(?: (?:please|प्लीज़|प्लीज))?$",
    re.IGNORECASE,
)
_RATE_UNIT = re.compile(r"(?P<amount>.+?) (?:per|prati|प्रति) (?P<unit>\S+)", re.IGNORECASE)


def read_rate(text, product_unit):
    """Require one unambiguous amount for the product's billing unit."""
    amount = _RATE_END.sub("", text)
    if re.search(r"[-−]\s*(?:₹\s*)?\d", amount):
        return None
    if match := _RATE_UNIT.fullmatch(amount):
        unit = tokenize(match["unit"])
        if len(unit) != 1 or UNIT_KEYS.get(unit[0].key) != (product_unit, 1.0):
            return None
        amount = match["amount"]
    tokens = tokenize(amount)
    if not tokens or any(token.sep for token in tokens):
        return None
    if amount.casefold() in {"zero", "shunya", "शून्य", "शून्‍य"}:
        return 0
    rate = spoken_amount(tokens, standalone=True)
    return rate if rate is not None and rate <= inventory.MAX_PAISE else None


def _cost_input(u):
    text = " ".join((u.normalized or u.text).strip(" \t\r\n.,!?।").split())
    for pattern in _COST_STATEMENT:
        if match := pattern.fullmatch(text):
            return matching_products(u.m.products.values(), match["item"]), match["rate"]
    if match := _IMPLICIT_COST.fullmatch(text):
        # Recognize a real product prefix before treating "aata hai" as a cost.
        words = match["body"].split()
        for end in range(len(words) - 1, 0, -1):
            ids = matching_products(u.m.products.values(), " ".join(words[:end]))
            if ids:
                return ids, " ".join(words[end:])
    return None


def apply_cost(ctx, item, amount):
    """Apply an already reviewed cost in the caller's transaction."""
    if item["cost_paise"] == amount:
        return None
    ctx.db.run("UPDATE products SET cost_paise = ? WHERE shop_id = ? AND id = ? AND archived = 0",
               (amount, ctx.shop_id, item["id"]))
    return {"product_id": item["id"], "before_paise": item["cost_paise"], "cost_paise": amount}


def restore_cost(ctx, change):
    # A later inventory purchase or another price change takes precedence.
    return ctx.db.one("""UPDATE products SET cost_paise = ?
        WHERE shop_id = ? AND id = ? AND archived = 0 AND cost_paise IS ? RETURNING id""",
        (change["before_paise"], ctx.shop_id, change["product_id"], change["cost_paise"])) is not None


def supplier_rate(details, quoted_unit_paise):
    """Take the invoice's explicit or implied quoted rate for a known item."""
    if (details["product_id"] is not None and quoted_unit_paise is not None
            and 0 <= quoted_unit_paise <= inventory.MAX_PAISE):
        return quoted_unit_paise
    return None


def _refund_lines(ctx, start, end):
    return ctx.db.q(
        """SELECT -r.qty AS qty, -r.amount_paise AS line_paise, p.cost_paise
           FROM counter_returns r
           JOIN products p ON p.shop_id = r.shop_id AND p.id = r.product_id
           LEFT JOIN bill_items i ON i.shop_id = r.shop_id AND i.id = r.source_item_id
           WHERE r.shop_id = ? AND r.created_at >= ? AND r.created_at < ?
             AND r.reverses_id IS NULL AND r.stock_neutral = 0
             AND (r.mode IN ('cash', 'udhaar') OR r.exchange_bill_id IS NOT NULL)
             AND COALESCE(i.quantity_known, 1) = 1
             AND NOT EXISTS (SELECT 1 FROM counter_returns x
                 WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id AND x.created_at < ?)""",
        (ctx.shop_id, iso(start), iso(end), iso(end)),
    )


def profit_reply(ctx, weekly):
    from ..engine import Reply

    at = ctx.now()
    today, week, _, end = report_periods(at)
    period, period_hi, start = ("Is hafte", "इस हफ़्ते", week) if weekly else ("Aaj", "आज", today)
    totals = estimate_profit(ctx.db, ctx.shop_id, start, end, refund_lines=_refund_lines(ctx, start, end))
    expenses = sum(row["amount_paise"] for row in expense_entries(ctx.db, ctx.shop_id, start, at))
    gross = totals["profit_paise"]
    net = gross - expenses
    card = {"type": "stock.profit", "period": period, "from": iso(start), "until": iso(end),
            **totals, "estimated": True, "gross_profit_paise": gross,
            "expenses_paise": expenses, "net_profit_paise": net}
    text = f"{period} ka munafa andaaza: gross {fmt.money(gross)}, kharche ke baad net {fmt.money(net)}."
    say = f"{period_hi} का अंदाज़ी सकल मुनाफ़ा {fmt.money_say(gross)}। खर्च के बाद {fmt.money_say(net)}।"
    if not totals["sale_lines"]:
        text += f" {period} abhi bikri nahi likhi gayi."
        say += f" {period_hi} अभी बिक्री नहीं लिखी गई।"
    missing = totals["missing_cost_lines"]
    if missing:
        text += f" {missing} bikri lines ka kharid daam nahi tha."
        say += f" {missing} बिक्री लाइनों का ख़रीद दाम नहीं था।"
    text += " Gross: jin bikriyon ka daam maloom hai, unki bikri minus kharid. Net: gross minus likhe hue kharche."
    say += " सकल मुनाफ़ा, जिनकी लागत मालूम है उनकी बिक्री में से ख़रीद घटाकर। शुद्ध मुनाफ़ा, उसमें से लिखे हुए खर्च घटाकर।"
    return Reply(text, say, card=card)


class ProfitFeature(Feature):
    name = "profit"
    priority = 74

    def detect(self, u):
        if cost := _cost_input(u):
            choices, rate = cost
            return Parse("profit.cost", 1, u.text, extra={"choices": choices, "rate": rate, "strong": True})
        return None

    def handle(self, ctx, p):
        from ..engine import Reply

        choices = p.extra["choices"]
        if len(choices) != 1:
            return Reply("Kharid daam ke liye saamaan ka poora naam boliye.",
                         "ख़रीद दाम के लिए सामान का पूरा नाम बोलिए।", "warn", status="failed")
        item = inventory.product(ctx, choices[0])
        unit = item["unit"]
        unit_hi = fmt.UNIT_SAY.get(unit, unit)
        amount = read_rate(p.extra["rate"], unit)
        if amount is None:
            return Reply(f"Har {unit} ka ek kharid daam boliye.",
                         f"हर {unit_hi} का एक ख़रीद दाम बोलिए।", "warn", status="failed")
        action = {"feature": self.name, "product_id": item["id"], "amount_paise": amount,
                  "before_paise": item["cost_paise"]}
        return ctx.shop.confirm(action,
                                f"{item['name']} ka kharid daam {fmt.money(amount)} per {unit} likhun?",
                                f"{item['name_hi']} का ख़रीद दाम {fmt.money_say(amount)} प्रति {unit_hi} लिखूँ?",
                                card={"type": "profit.cost_review", "name": item["name"], "unit": unit,
                                      "cost_paise": amount})

    def confirmed(self, ctx, action):
        from ..engine import Reply

        try:
            item = inventory.product(ctx, action["product_id"])
        except MissingRecord:
            return Reply("Saamaan ab list mein nahi hai.", "सामान अब सूची में नहीं है।", "warn", status="failed")
        if item["cost_paise"] != action["before_paise"]:
            return Reply("Kharid daam badal gaya. Naya daam dobara boliye.",
                         "ख़रीद दाम बदल गया। नया दाम दोबारा बोलिए।", "warn", status="failed")
        if change := apply_cost(ctx, item, action["amount_paise"]):
            ctx.shop.push_undo({"feature": self.name, "label": item["name"], **change})
        return Reply("Kharid daam likh diya.", "ख़रीद दाम लिख दिया।")

    def undo(self, ctx, entry):
        from ..engine import Reply

        if not restore_cost(ctx, entry):
            return Reply("Kharid daam badal gaya.", "ख़रीद दाम बदल गया।", "warn", status="failed")
        return Reply("Pichhla kharid daam wapas aa gaya.", "पिछला ख़रीद दाम वापस आ गया।")


FEATURE = ProfitFeature()
