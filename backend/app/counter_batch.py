"""Prepare and review multiple counter entries without writing the books."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from .features import close_today, expenses, galla
from .fmt import money, money_say
from .lang.clauses import split_clauses
from .lang.langs import rewrite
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
    "owner_cash": ("Maalik ne nakad rakhe", "मालिक ने नकद रखे"),
    "supplier_refund": ("Supplier se nakad wapas", "सप्लायर से नकद वापस"),
}
DRAWER_KINDS = {"opening", "payout", "count", *close_today.CASH_ADDITIONS}
_OPENING = {"subah", "morning", "shuru"}
_PAYOUT_END = {"diye", "diya", "die", "dediye", "dediya", "paid"}
_ORDINALS = {
    "pehli": 1, "pehla": 1, "first": 1, "dusri": 2, "doosri": 2, "dusra": 2, "second": 2,
    "tisri": 3, "teesri": 3, "tisra": 3, "third": 3, "chauthi": 4, "chautha": 4, "fourth": 4,
}
_ROW_WORDS = {"entry", "entri", "row", "line", "number", "nambar"}
_EDIT_END = {"karo", "kardo", "kariye", "rakho", "set"}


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
    if drawer and intent == "galla.cash_addition":
        return dict(row, kind=p.extra["kind"], note=fragment)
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
    return {"type": "counter_batch", "rows": rows, "unresolved": unresolved, "day": day,
            "close": any(row["kind"] == "count" for row in rows)}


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
        detail = row["customer_name"] or row["note"]
        suffix = f" · {detail}" if detail else ""
        mode, mode_hi = {"cash": (" cash", " नकद"), "upi": (" UPI", " यूपीआई")}.get(row["pay_mode"], ("", ""))
        text.append(f"{label} {money(amount) if amount is not None else '?'}{mode}{suffix}")
        say.append(f"{label_hi} {money_say(amount) if amount is not None else 'कितना?'}{mode_hi}{suffix}")
    card = {"type": "galla.batch", "rows": public_rows, "ready": not problems,
            "problems": problems, "unresolved": action["unresolved"]}
    action = dict(action, rows=rows, ready=not problems, confirmation_id=uuid4().hex)
    card["confirmation_id"] = action["confirmation_id"]
    if action.get("close"):
        record = galla.save_close_review(shop.ctx, action)
        action["draft_id"] = record["id"]
        card["close_today"] = galla.close_evidence(shop.ctx, action["day"], shop.ctx.now(), rows,
                                                   action.get("cash_checked", ()))
        action["reviewed_receipts"] = card["close_today"]["receipts"]
        action["reviewed_statement_only"] = card["close_today"]["statement_only"]
        card["business_date"] = action["day"]
        if not problems:
            summary, speech = galla.close_message(card["close_today"])
            text.append(summary.rstrip("."))
            say.append(speech.rstrip("।"))
            questions = card["close_today"]["questions"]
            if any("Rakam batayein" in question for question in questions):
                text.append("Maalik ne nakad rakhe ya supplier se nakad wapas mile? Rakam ho to batayein")
                say.append("मालिक ने नकद रखे या सप्लायर से नकद वापस मिले? रकम हो तो बताइए")
    if not problems:
        reply = shop.confirm(action, ". ".join(text) + ". Sab likhun?", "। ".join(say) + "। सब लिखूँ?", card)
        shop._set_pending(dict(shop._pending(), card=card))
        return reply
    prompt = " ".join(problems)
    if missing_opening := any(row["kind"] == "opening" and row["missing"] for row in public_rows):
        prompt = "Galle ki shuru ki rakam boliye. " + prompt
    spoken = "कुछ जानकारी बाकी है। नीचे दिखी एंट्री की रकम या खाता बताइए।"
    if missing_opening:
        spoken = "गल्ले की शुरुआती रकम बताइए।"
    options = [dict(option, pending_id=action["confirmation_id"]) for option in options]
    shop._set_pending({"kind": "confirm", "action": action, "prompt": prompt, "options": options,
                       "card": card})
    return Reply(prompt, spoken, "ask", actions=options, status="asked", card=card)


def edit(shop: Shop, pending: dict, text: str, language: str | None = None) -> Reply | None:
    """Apply one unambiguous correction to the draft and read it back."""
    from .engine import Reply

    def retry() -> Reply:
        return Reply("Kaunsi entry? Entry ka number aur nayi rakam ya poora naam boliye.",
                     "कौन सी एंट्री? नंबर और नई रक़म या पूरा नाम बोलिए।",
                     "ask", actions=pending["options"], status="asked", card=pending["card"])

    action = pending["action"]
    rows = action["rows"]
    words = [word for word in tokenize(rewrite(text, language)) if not word.sep]
    romans = [word.roman for word in words]
    if not words:
        return None
    before, after = [], words
    selected = rows
    edit_kind = None
    if len(words) >= 2 and (romans[0] in _ROW_WORDS or (romans[0] in _ORDINALS and romans[1] in _ROW_WORDS)):
        if romans[0] in _ORDINALS:
            row_id, start = _ORDINALS[romans[0]], 2
        elif number := read_number(words, 1):
            row_id, start = number
        else:
            return retry()
        selected = [row for row in rows if row["id"] == row_id]
        after = words[start:]
        if after and after[0].roman in {"khata", "khaata", "customer", "naam"}:
            after, edit_kind = after[1:], "customer"
        elif after and after[0].roman in {"amount", "rakam"}:
            after, edit_kind = after[1:], "amount"
    elif (deny := next((i for i, word in enumerate(words) if "DENY" in tags_for(word.key)), 0)) > 0:
        before, after = words[:deny], words[deny + 1:]
    elif romans[0] in {"badal", "badlo", "change"}:
        after, edit_kind = words[2:] if romans[1:2] == ["do"] else words[1:], "amount"
        selected = [row for row in rows if row["amount_paise"] is None]
    elif len([row for row in pending["card"]["rows"] if row["missing"] == ["amount_paise"]]) == 1:
        selected = [row for row, public in zip(rows, pending["card"]["rows"]) if public["missing"] == ["amount_paise"]]
        if expenses.spoken_amount(after, standalone=True) is None:
            return None
        edit_kind = "amount"
    else:
        return None
    if after and after[-1].roman in _EDIT_END:
        after = after[:-1]

    old_amount = expenses.spoken_amount(before, standalone=True) if before else None
    amount = expenses.spoken_amount(after, standalone=True)
    if amount is not None and edit_kind != "customer":
        if before and old_amount is None:
            return retry()
        if old_amount is not None:
            selected = [row for row in selected if row["amount_paise"] == old_amount]
        if len(selected) != 1 or amount > MAX_PAISE or (amount == 0 and selected[0]["kind"] not in {"opening", "count"}):
            return retry()
        updated = dict(selected[0], amount_paise=amount)
    else:
        if edit_kind == "amount":
            return retry()
        names = Matcher([], shop.customers())
        ids, _ = names.spoken_customer(" ".join(word.raw for word in after))
        if len(ids) != 1:
            return retry()
        selected = [row for row in selected if row["kind"] in {"credit", "repayment"}]
        if before:
            old_ids, old_words = names.spoken_customer(" ".join(word.raw for word in before))
            old_keys = [word.key for word in old_words]
            selected = [row for row in selected if row["customer_id"] in old_ids or
                        [word.key for word in tokenize(row["customer_name"] or "")] == old_keys]
        if len(selected) != 1:
            return retry()
        updated = dict(selected[0], customer_id=ids[0], customer_name=names.customers[ids[0]]["name"], candidates=[])
    return review(shop, dict(action, rows=[updated if row["id"] == updated["id"] else row for row in rows]))


def opening_exists(shop: Shop) -> bool:
    report = galla.drawer_report(shop.db, shop.shop_id, shop.ctx.now())
    return bool(report["lines"]["opening"]["entries"])


def entry_action(row: dict) -> dict:
    kind = row["kind"]
    if kind in DRAWER_KINDS:
        return {"feature": "galla", "op": kind, "amount_paise": row["amount_paise"], "note": row["note"]}
    return {"type": "payment" if kind == "repayment" else "credit",
            "customer_id": row["customer_id"], "amount_paise": row["amount_paise"], "pay_mode": row["pay_mode"]}
