"""Prepare and review multiple counter entries without writing the books."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from .features import expenses, galla
from .fmt import money, money_say
from .lang.clauses import split_clauses
from .lang.lexicon import tags_for
from .lang.normalize import tokenize
from .lang.numbers import read_number
from .lang.parse import Matcher, Parse
from .services.inventory import MAX_PAISE

if TYPE_CHECKING:
    from .engine import Reply, Shop


LABELS = {
    "opening": ("Shuru ka galla", "शुरू का गल्ला"),
    "payout": ("Galle se diye", "गल्ले से दिए"),
    "repayment": ("Purana udhaar jama", "पुराना उधार जमा"),
    "credit": ("Naya udhaar", "नया उधार"),
    "count": ("Galle ki ginti", "गल्ले की गिनती"),
}
DRAWER_KINDS = {"opening", "payout", "count"}
_OPENING = {"subah", "morning", "shuru"}
_PAYOUT_END = {"diye", "diya", "die", "dediye", "dediya", "paid"}


def _row(p: Parse, fragment: str, matcher: Matcher, drawer: bool) -> dict | None:
    tokens = tokenize(p.heard)
    amount = expenses.spoken_amount(tokens)
    row = {"amount_paise": amount, "note": "", "customer_id": None, "customer_name": None,
           "candidates": [], "pay_mode": None}
    intent = p.intent
    if intent in {"galla.opening", "galla.payout", "galla.count"}:
        kind = p.extra["kind"]
        if kind == "payout":
            row["note"] = fragment
        return dict(row, kind=kind)
    if drawer and tokens and tokens[0].roman in _OPENING and not p.tags & {"PAY_VERB", "UDHAAR", "KHATA"}:
        return dict(row, kind="opening")
    if drawer and tokens and tokens[-1].roman in _PAYOUT_END and not p.tags & {
        "NE", "SE", "UDHAAR", "KHATA", "DIGITAL",
    }:
        recipient_end = next((i for i, token in enumerate(tokens) if "KO" in tags_for(token.key)), 0)
        if recipient_end and read_number(tokens, recipient_end + 1):
            return dict(row, kind="payout", note=" ".join(token.raw for token in tokens[:recipient_end]))
    old_cash = (intent == "checkout_split" and {"NE", "PAY_VERB", "UDHAAR"} <= p.tags
                and expenses.payment_mode(tokens) == "cash" and amount is not None)
    if (intent in {"record_payment", "credit_amount"} or old_cash) and not p.full:
        ref = p.customer or p.new_name
        if ref:
            ids = ref.ids or matcher.customer_suggestions(ref.name_raw or ref.name)
            row.update(customer_name=ref.name, candidates=ids)
            if p.customer and len(ids) == 1:
                row.update(customer_id=ids[0], customer_name=matcher.customers[ids[0]]["name"])
        kind = "credit" if intent == "credit_amount" else "repayment"
        return dict(row, kind=kind, pay_mode="udhaar" if kind == "credit" else p.pay_mode or "cash")
    return None


def propose(shop: Shop, text: str, matcher: Matcher, language: str | None) -> dict | None:
    fragments = split_clauses(text)
    if len(fragments) < 2:
        return None
    parses = [shop.parse_command(fragment, matcher, language) for fragment in fragments]
    drawer = any(p.intent in {"galla.opening", "galla.payout", "galla.count"} for p in parses)
    rows, unresolved = [], []
    for fragment, p in zip(fragments, parses):
        row = _row(p, fragment, matcher, drawer)
        if row is None:
            unresolved.append(fragment)
        else:
            rows.append(dict(row, id=len(rows) + 1))
    if len(rows) < 2:
        return None
    day = galla.day_start(shop.ctx.now()).date().isoformat() if drawer else None
    return {"type": "counter_batch", "rows": rows, "unresolved": unresolved, "day": day}


def review(shop: Shop, action: dict) -> Reply:
    from .engine import Reply

    rows = action["rows"]
    has_opening = action["day"] is not None and opening_exists(shop)
    opening = sum(row["kind"] == "opening" for row in rows)
    counts = sum(row["kind"] == "count" for row in rows)
    if counts and not has_opening and not opening:
        rows = [*rows, {"id": len(rows) + 1, "kind": "opening", "amount_paise": None, "note": "",
                        "customer_id": None, "customer_name": None, "candidates": [], "pay_mode": None}]
    problems = []
    if opening > 1 or counts > 1:
        problems.append("Shuru ki rakam aur ginti ek-ek baar boliye.")
    if opening and has_opening:
        problems.append("Aaj ka galla pehle hi shuru ho gaya. Shuru ki rakam ke bina dobara boliye.")
    if action["unresolved"]:
        problems.append("Yeh hissa samajh nahi aaya. Poora hisaab dobara boliye.")
    public_rows, text, say = [], [], []
    options = []
    for row in rows:
        label, label_hi = LABELS[row["kind"]]
        amount = row["amount_paise"]
        missing_amount = (amount is None or amount > MAX_PAISE
                          or (row["kind"] not in {"opening", "count"} and amount <= 0))
        missing_customer = row["kind"] in {"credit", "repayment"} and row["customer_id"] is None
        public = {key: val for key, val in row.items() if key != "candidates"}
        public.update(label=label, missing=[])
        if missing_amount:
            public["missing"].append("amount_paise")
            problems.append(f"Entry {row['id']} ki rakam boliye.")
        if missing_customer:
            public["missing"].append("customer_id")
            problems.append(f"Entry {row['id']} ka khata chuniye.")
            public["customers"] = [shop.customer(cid)["name"] for cid in row["candidates"]]
            options.extend({"label": name, "send": f"entry {row['id']} khata {name}"}
                           for name in public["customers"])
        public_rows.append(public)
        suffix = f" · {row['customer_name'] or row['note']}" if row["customer_name"] or row["note"] else ""
        text.append(f"{label} {money(amount) if amount is not None else '?'}{suffix}")
        say.append(f"{label_hi} {money_say(amount) if amount is not None else 'कितना?'}{suffix}")
    card = {"type": "galla.batch", "rows": public_rows, "ready": not problems,
            "problems": problems, "unresolved": action["unresolved"]}
    action = dict(action, rows=rows, ready=not problems, confirmation_id=uuid4().hex)
    if not problems:
        reply = shop.confirm(action, ". ".join(text) + ". Sab likhun?", "। ".join(say) + "। सब लिखूँ?", card)
        shop._set_pending(dict(shop._pending(), card=card))
        return reply
    prompt = " ".join(problems)
    spoken = "कुछ जानकारी बाकी है। नीचे दिखी एंट्री की रकम या खाता बताइए।"
    shop._set_pending({"kind": "confirm", "action": action, "prompt": prompt, "options": options,
                       "card": card})
    return Reply(prompt, spoken, "ask", actions=options, status="asked", card=card)


def opening_exists(shop: Shop) -> bool:
    report = galla.drawer_report(shop.db, shop.shop_id, shop.ctx.now())
    return bool(report["lines"]["opening"]["entries"])


def entry_action(row: dict) -> dict:
    kind = row["kind"]
    if kind in DRAWER_KINDS:
        return {"feature": "galla", "op": kind, "amount_paise": row["amount_paise"], "note": row["note"]}
    return {"type": "payment" if kind == "repayment" else "credit",
            "customer_id": row["customer_id"], "amount_paise": row["amount_paise"], "pay_mode": row["pay_mode"]}
