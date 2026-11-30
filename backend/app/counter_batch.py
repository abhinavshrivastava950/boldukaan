"""Prepare and review multiple counter entries without writing the books."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import uuid4

from .features import expenses, galla, supplier
from .fmt import money, money_say
from .lang.clauses import split_clauses
from .lang.close_answer import parse_close_answer
from .lang.langs import rewrite
from .lang.lexicon import FUNCTION_KEYS, tags_for
from .lang.normalize import Token, pkey, tokenize
from .lang.numbers import is_numberish, read_number
from .lang.parse import Matcher, Parse, pretty_name
from .services import InvalidRecord, credit
from .services.inventory import MAX_PAISE

if TYPE_CHECKING:
    from .engine import Reply, Shop


LABELS = {
    "opening": ("Shuru ka galla", "शुरू का गल्ला"),
    "payout": ("Galle se diye", "गल्ले से दिए"),
    "cash_repayment": ("Purana udhaar cash jama", "पुराना उधार नकद जमा"),
    "upi_repayment": ("Purana udhaar UPI jama", "पुराना उधार यूपीआई जमा"),
    "count": ("Galle ki ginti", "गल्ले की गिनती"),
    "owner_cash": ("Apne paise galle mein", "अपने पैसे गल्ले में"),
    "supplier_refund": ("Supplier se cash wapas", "सप्लायर से नकद वापस"),
}
# What to ask, in plain words, when a row is missing its amount or khata.
ASK_AMOUNT = {
    "opening": ("Galle ki shuru ki rakam boliye: subah kitne the?", "गल्ले की शुरुआती रकम बताइए: सुबह कितने थे?"),
    "count": ("Galle mein abhi kitne rupaye hain?", "गल्ले में अभी कितने रुपये हैं?"),
    "payout": ("Galle se kitne diye?", "गल्ले से कितने दिए?"),
    "cash_repayment": ("Purane udhaar mein kitna cash mila?", "पुराने उधार में कितना नकद मिला?"),
    "upi_repayment": ("Purane udhaar mein kitna UPI mila?", "पुराने उधार में कितना यूपीआई मिला?"),
    "owner_cash": ("Apne kitne paise galle mein rakhe?", "अपने कितने पैसे गल्ले में रखे?"),
    "supplier_refund": ("Supplier se kitna cash wapas mila?", "सप्लायर से कितना नकद वापस मिला?"),
}
ASK_CUSTOMER = ("Kiska purana udhaar jama hua? Naam boliye ya neeche chuniye.", "किसका पुराना उधार जमा हुआ? नाम बताइए।")
DRAWER_KINDS = {"opening", "payout", "count", "owner_cash", "supplier_refund"}
REPAYMENT_KINDS = {"cash_repayment", "upi_repayment"}
_OLD_DUES = ("purana udhaar", "purane udhaar", "old dues", "old debt", "previous balance")
_ADVANCE_YES = {tuple(t.key for t in tokenize(phrase) if not t.sep)
                for phrase in ("haan advance", "हाँ एडवांस", "yes advance", "haan advance jama karo")}
ROW_FIELDS = ("id", "kind", "amount_paise", "note", "customer_id", "customer_name")
_OPENING = {"subah", "morning", "shuru", "opening"}
_PAYOUT_END = {"diye", "diya", "die", "dediye", "dediya", "paid"}
_CLOSE_FILLERS = {"haan", "han", "to", "toh", "dekho", "dekhiye", "aaj", "today", "the", "well", "so"}
_SUPPLIER = {pkey(word) for word in ("supplier", "saplaayar", "wholesaler", "distributor")}
_OPENING_WORDS = _OPENING | {
    "was", "were", "is", "with", "at", "started", "cash", "balance", "float", "in", "the", "this",
    "galla", "galle", "mein", "men", "se", "ki", "rakam", "tha", "thi", "hai", "hain", "zero",
}
_DRAWER_NOUNS = {"drawer", "till", "register"}
_DRAWER_BALANCE = {"has", "held", "holds", "counted", "is", "contains"}
_DRAWER_WORDS = _DRAWER_NOUNS | _DRAWER_BALANCE | {
    "cash", "in", "the", "i", "there", "now", "right", "currently", "remaining", "left", "total", "my", "zero",
}
_ENGLISH_NUMBER_AND = re.compile(
    r"(?:(?<=\bhundred)|(?<=\bthousand))\s+and\s+(?=(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety)\b)", re.IGNORECASE,
)
_CLOCK_OPENING = re.compile(
    r"^(?P<opening>subah|सुबह)\s+\d{1,2}:[0-5०-५]\d"
    r"(?:\s+(?:baje|बजे))?(?:\s+(?:hai|hain|tha|the|है|हैं|था|थे))?(?=\s|$)",
    re.IGNORECASE,
)
_PAYOUT_BEFORE_REPAYMENT = re.compile(
    r"(?P<payout>.+?\s+(?:diye|diya|दिए|दिये|दिया))\s+"
    r"(?P<repayment>[^\d]+?\s+(?:ne|ने)\s+(?:₹\s*)?\d.*)$", re.IGNORECASE,
)
_COUNT_IN_DRAWER = re.compile(r"(?:gall?e mein|गल्ले में|गले में)\s+(?:₹\s*)?\d", re.IGNORECASE)
_ORDINALS = {
    "pehli": 1, "pehla": 1, "first": 1, "dusri": 2, "doosri": 2, "dusra": 2, "second": 2,
    "tisri": 3, "teesri": 3, "tisra": 3, "third": 3, "chauthi": 4, "chautha": 4, "fourth": 4,
}
_ROW_WORDS = {"entry", "entri", "row", "line", "number", "nambar"}
_EDIT_END = {"karo", "kardo", "kariye", "rakho", "set"}


def _cash_amount(tokens: list[Token]) -> int | None:
    # “For milk” does not contain the number four despite sharing a phonetic key.
    return expenses.spoken_amount([
        replace(token, is_number=True, value=0) if token.roman == "zero" else token
        for token in tokens if token.roman != "for"
    ])


def _drawer_kind(tokens: list[Token], p: Parse) -> str | None:
    words = [token.roman for token in tokens]
    if p.intent in {"galla.opening", "galla.payout", "galla.count"}:
        if p.intent == "galla.count" and "KITNA" in p.tags and _cash_amount(tokens) is None:
            return None
        return p.extra["kind"]
    vocabulary = {word.roman for word in tokens if not is_numberish(word) and "MONEY" not in tags_for(word.key)}
    if vocabulary <= _OPENING_WORDS and (vocabulary & _OPENING or words[:2] == ["started", "with"]):
        return "opening"
    hindi_count = (expenses.has_phrase(tokens, "galle mein")
                   and vocabulary & {"bache", "bacha", "gina", "gine", "ginne"})
    english_count = (vocabulary <= _DRAWER_WORDS and vocabulary & _DRAWER_NOUNS
                     and vocabulary & _DRAWER_BALANCE)
    if (hindi_count or english_count) and _cash_amount(tokens) is not None:
        return "count"
    return None


def _owner_cash(tokens: list[Token]) -> bool:
    words = {token.roman for token in tokens}
    if {"my", "own", "cash"} <= words and words & {"added", "put", "topped"}:
        return True
    return (any(expenses.has_phrase(tokens, phrase) for phrase in ("maine", "mainne", "main ne", "apne paise"))
            and ("apne" in words or expenses.has_phrase(tokens, "galle mein"))
            and bool(words & {"daale", "dale", "daala", "dala", "rakhe", "rakha", "jode"}))


def _supplier_refund(shop: Shop, tokens: list[Token], tags: set[str]) -> tuple[str, int | None] | None:
    if tags & {"UDHAAR", "KHATA", "DIGITAL"}:
        return None
    words = {token.roman for token in tokens}
    refunded = words & {"refunded", "refund"}
    if not refunded and not (words & {"wapas", "vapas", "vaapas", "lautaye", "lautaya"} and "PAY_VERB" in tags):
        return None
    marker = next((i for i, token in enumerate(tokens)
                   if tags_for(token.key) & {"NE", "SE"} or token.roman in {"refunded", "refund"}), 0)
    name = " ".join(t.raw for t in tokens[:marker])
    if not name:
        return None
    amount = _cash_amount(tokens[marker + 1:])
    if any(t.key in _SUPPLIER for t in tokens[:marker]):
        return name, amount
    if expenses.payment_mode(tokens) == "cash":
        hits = supplier.find_supplier(shop.ctx, name)
        if len(hits) == 1:
            return hits[0]["name"], amount
    return None


def _payout(tokens: list[Token], tags: set[str]) -> tuple[str, int | None] | None:
    if tags & {"UDHAAR", "KHATA", "DIGITAL", "NE", "SE"}:
        return None
    words = [token.roman for token in tokens]
    if words[:1] == ["paid"] or words[:2] == ["i", "paid"]:
        return " ".join(words), _cash_amount(tokens)
    recipient_end = next((i for i, token in enumerate(tokens) if "KO" in tags_for(token.key)), 0)
    if not recipient_end or not set(words[recipient_end + 1:]) & _PAYOUT_END:
        return None
    return " ".join(words[:recipient_end]), _payout_amount(tokens, recipient_end)


def _payout_amount(tokens: list[Token], recipient_end: int) -> int | None:
    # An amount can precede or follow a recipient. Exclude the name itself.
    start = 2 if expenses.has_phrase(tokens[:2], "galle se") else 0
    if start < recipient_end and "MONEY" in tags_for(tokens[start].key):
        start += 1
    # "Chai" can share a number key, but here it names the vendor.
    prefix = (read_number(tokens, start)
              if start < recipient_end and tokens[start].roman not in {"chai", "chay", "chaay"} else None)
    before = None
    if prefix:
        end = prefix[1]
        if end < recipient_end and "MONEY" in tags_for(tokens[end].key):
            end += 1
        before = _cash_amount(tokens[start:end])
    after = tokens[recipient_end + 1:]
    if before is None:
        return _cash_amount(after)
    return None if any(is_numberish(token) for token in after) else before


def _row(shop: Shop, p: Parse, tokens: list[Token], kind: str | None,
         fragment: str, matcher: Matcher, drawer: bool) -> dict | None:
    amount = _cash_amount(tokens)
    row = {"amount_paise": amount, "note": "", "customer_id": None, "customer_name": None, "candidates": []}
    intent = p.intent
    if intent == "galla.cash_addition":
        return dict(row, kind=p.extra["kind"], note=fragment)
    if drawer and "DIGITAL" not in p.tags and _owner_cash(tokens):
        return dict(row, kind="owner_cash")
    if drawer and (refund := _supplier_refund(shop, tokens, p.tags)):
        return dict(row, kind="supplier_refund", note=refund[0], amount_paise=refund[1])
    if kind:
        if kind == "payout":
            row["note"] = fragment
            # Vendor labels like "chai wale" can sound like a separate numeral.
            recipient_end = next((i for i, token in enumerate(tokens) if "KO" in tags_for(token.key)), None)
            if recipient_end is not None:
                row["amount_paise"] = _payout_amount(tokens, recipient_end)
        return dict(row, kind=kind)
    if drawer and (payout := _payout(tokens, p.tags)):
        return dict(row, kind="payout", note=payout[0], amount_paise=payout[1])
    mode = "upi" if "DIGITAL" in p.tags else "cash"
    old_dues = any(expenses.has_phrase(tokens, phrase) for phrase in _OLD_DUES)
    old_payment = (intent == "checkout_split" and {"NE", "PAY_VERB", "UDHAAR"} <= p.tags
                   and expenses.payment_mode(tokens) == mode and amount is not None)
    if (intent == "record_payment" or old_payment) and not p.full and (
        mode == "cash" or (drawer and old_dues)
    ):
        ref = p.customer or p.new_name
        if ref:
            ids = ref.ids or matcher.customer_suggestions(ref.name_raw or ref.name)
            row.update(customer_name=ref.name, spoken_customer=ref.name, candidates=ids)
            if p.customer and len(ids) == 1:
                row.update(customer_id=ids[0], customer_name=matcher.customers[ids[0]]["name"])
            elif p.new_name:
                row.update(new_name=ref.name, new_name_hi=ref.name_raw or ref.name)
        return dict(row, kind=f"{mode}_repayment", old_dues=old_dues)
    return None


def _ask_order(row: dict) -> tuple[int, int]:
    """Missing amounts are asked one at a time: the drawer count first, then the opening float."""
    return ({"count": 0, "opening": 1}.get(row["kind"], 2), row["id"])


def _missing_amount(row: dict) -> bool:
    amount = row["amount_paise"]
    return amount is None or amount > MAX_PAISE or (row["kind"] not in {"opening", "count"} and amount <= 0)


def _close_fragments(text: str, language: str | None) -> list[str]:
    fragments = split_clauses(_ENGLISH_NUMBER_AND.sub(" ", text), language)
    if not fragments or not _COUNT_IN_DRAWER.search(text):
        return fragments
    opening = _CLOCK_OPENING.match(fragments[0])
    if opening is None:
        return fragments
    rest = fragments[0][opening.end():].strip()
    if not rest:
        return [opening["opening"], *fragments[1:]]
    # The recognizer can drop both boundaries between opening, payout and repayment.
    if continuing := _PAYOUT_BEFORE_REPAYMENT.fullmatch(rest):
        return [opening["opening"], continuing["payout"], continuing["repayment"], *fragments[1:]]
    return [opening["opening"], rest, *fragments[1:]]


def propose(shop: Shop, text: str, matcher: Matcher, language: str | None) -> dict | None:
    fragments = _close_fragments(text, language)
    if len(fragments) < 2:
        return None
    parses = [shop.parse_command(fragment, matcher, language) for fragment in fragments]
    clauses = [tokenize(p.heard) for p in parses]
    clauses = [tokens[next((i for i, token in enumerate(tokens) if token.roman not in _CLOSE_FILLERS), len(tokens)):]
               for tokens in clauses]
    kinds = [_drawer_kind(tokens, p) for tokens, p in zip(clauses, parses)]
    drawer = any(kinds) or any(_owner_cash(tokens) and expenses.has_phrase(tokens, "galle mein")
                               for tokens in clauses)
    rows, unresolved = [], []
    for fragment, p, tokens, kind in zip(fragments, parses, clauses, kinds):
        row = _row(shop, p, tokens, kind, fragment, matcher, drawer)
        if row is None:
            unresolved.append(fragment)
        else:
            rows.append(dict(row, id=len(rows) + 1))
    if len(rows) < 2:
        return None
    day = galla.day_start(shop.ctx.now()).date().isoformat()
    return {"type": "counter_batch", "rows": rows, "unresolved": unresolved, "day": day,
            "close": any(row["kind"] == "count" for row in rows)}


def _name_key(row: dict) -> tuple:
    return tuple(word.key for word in tokenize(row.get("new_name_hi") or row.get("new_name") or ""))


def _awaits_prior_balance(row: dict, close: bool) -> bool:
    return bool(close and row.get("old_dues") and row.get("new_name")
                and not (row["customer_id"] or row.get("create_customer") or row.get("opening_unknown")))


def _missing_customer(row: dict) -> bool:
    return row["kind"] in REPAYMENT_KINDS and not (
        row["customer_id"] or row.get("create_customer") or row.get("opening_unknown"))


def repayment_outcomes(shop: Shop, rows: list[dict], recorded: dict) -> dict:
    """Project repayments in spoken order after omitting already booked amounts."""
    balances, outcomes = {}, {}
    for row in rows:
        row_id = str(row["id"])
        amount = row["amount_paise"]
        if row["kind"] not in REPAYMENT_KINDS or amount is None or row_id in recorded:
            continue
        if (customer_id := row["customer_id"]) is not None:
            key = customer_id
            if key not in balances:
                balances[key] = shop.balance(customer_id)
        elif row.get("prior_balance_paise") is not None:
            key = _name_key(row)
            balances.setdefault(key, row["prior_balance_paise"])
        else:
            continue
        excess = max(0, amount - max(0, balances[key]))
        balances[key] -= amount
        outcomes[row_id] = {"baaki_paise": max(0, balances[key]), "advance_paise": excess}
    return outcomes


def says_advance_yes(text: str) -> bool:
    return tuple(token.key for token in tokenize(text) if not token.sep) in _ADVANCE_YES


def review(shop: Shop, action: dict) -> Reply:
    from .engine import Reply

    rows, unresolved = [], list(action["unresolved"])
    for row in action["rows"]:
        if row["kind"] in LABELS:
            rows.append(row)
        elif row["kind"] == "repayment" and row.get("pay_mode") == "cash":
            rows.append(dict(row, kind="cash_repayment"))
        else:
            unresolved.append(row["note"] or "Purani entry phir boliye.")
    rows.sort(key=lambda row: row["id"])
    current_opening = opening_snapshot(shop, action["day"] if action.get("close") else None)
    opening = sum(row["kind"] == "opening" for row in rows)
    counts = sum(row["kind"] == "count" for row in rows)
    if counts and current_opening is None and not opening:
        rows = [*rows, {"id": max(row["id"] for row in rows) + 1, "kind": "opening", "amount_paise": None, "note": "",
                        "customer_id": None, "customer_name": None, "candidates": []}]
    asks = []  # (order, Roman question, Hindi question); the reply asks only the first one
    if opening > 1 or counts > 1:
        asks.append(((-1, 0), "Shuru ki rakam aur ginti ek-ek baar boliye.", "शुरू की रकम और गिनती एक-एक बार बोलिए।"))
    if unresolved:
        asks.append(((-1, 1), "Yeh hissa samajh nahi aaya. Poora hisaab dobara boliye.",
                     "यह हिस्सा समझ नहीं आया। पूरा हिसाब दोबारा बोलिए।"))
    repeated = Counter(row["kind"] for row in rows if _missing_amount(row))
    is_close = bool(action.get("close"))
    evidence = (galla.close_evidence(shop.ctx, action["day"], shop.ctx.now(), rows, action.get("cash_checked", ()),
                                     shortfall=action.get("shortfall")) if is_close else None)
    recorded = evidence.get("recorded_rows", {}) if evidence else {}
    unnamed = sum(_missing_customer(row) and str(row["id"]) not in recorded for row in rows)
    outcomes = repayment_outcomes(shop, rows, recorded) if is_close else {}
    advances = {row_id: outcome["advance_paise"] for row_id, outcome in outcomes.items() if outcome["advance_paise"]}
    public_rows, row_meta, text, say = [], {}, [], []
    options = []
    balance_asks = set()
    for row in rows:
        label, label_hi = LABELS[row["kind"]]
        amount = row["amount_paise"]
        missing_amount = _missing_amount(row)
        missing_customer = _missing_customer(row) and str(row["id"]) not in recorded
        public = {key: row[key] for key in ROW_FIELDS}
        meta = {"label": label, "missing": [], "corrected": bool(row.get("corrected"))}
        if missing_amount:
            meta["missing"].append("amount_paise")
            question, question_hi = ASK_AMOUNT[row["kind"]]
            if repeated[row["kind"]] > 1:
                question, question_hi = f"Entry {row['id']}: {question}", f"एंट्री {row['id']}: {question_hi}"
            asks.append((_ask_order(row), question, question_hi))
        if missing_customer:
            question, question_hi = ASK_CUSTOMER
            if _awaits_prior_balance(row, is_close):
                new_name, name_hi = row["new_name"], row["new_name_hi"]
                meta.update(new_customer=new_name, opening_balance_required=True)
                meta["missing"].append("prior_balance_paise")
                if not missing_amount:
                    question = f"{money(amount)} dene se pehle {new_name} ka kitna baaki tha?"
                    question_hi = f"{money_say(amount)} देने से पहले {name_hi} का कितना बाकी था?"
                    balance_asks.add(row["id"])
            else:
                meta["missing"].append("customer_id")
            if (new_name := row.get("new_name")) and not _awaits_prior_balance(row, is_close):
                question = f"{new_name} ka khata nahi mila. Naya khata kholun?"
                question_hi = f"{row['new_name_hi']} का खाता नहीं मिला। नया खाता खोलूँ?"
                meta["new_customer"] = new_name
                options.append({"label": f"Naya khata kholun? {new_name}",
                                "send": f"entry {row['id']} naya khata {new_name}"})
            if unnamed > 1:
                question, question_hi = f"Entry {row['id']}: {question}", f"एंट्री {row['id']}: {question_hi}"
            if not (_awaits_prior_balance(row, is_close) and missing_amount):
                asks.append(((3, row["id"]), question, question_hi))
            meta["customers"] = [shop.customer(cid)["name"] for cid in row["candidates"]]
            options.extend({"label": name, "send": f"entry {row['id']} khata {name}"}
                           for name in meta["customers"])
        public_rows.append(public)
        row_meta[str(row["id"])] = meta
        if row["kind"] == "opening" and current_opening is not None and not missing_amount:
            old_amount = current_opening["amount_paise"]
            meta["existing_amount_paise"] = old_amount
            if old_amount == amount:
                meta["status"] = "already_recorded"
                public["note"] = "Pehle se likha hai"
                text.append(f"{label} {money(amount)} pehle se likha hai")
                say.append(f"{label_hi} {money_say(amount)} पहले से लिखा है")
            else:
                meta["status"] = "correction"
                public["note"] = f"Subah {money(amount)} bola, likha {money(old_amount)} tha. Badlun?"
                text.append(public["note"])
                say.append(f"सुबह {money_say(amount)} बोला, लिखा {money_say(old_amount)} था। बदलूँ?")
            continue
        detail = row["customer_name"] or row["note"]
        suffix = f" · {detail}" if detail else ""
        if row.get("opening_unknown") and not missing_amount:
            meta["opening_balance_unknown"] = True
            text.append(f"{label} {money(amount)} · {detail}. Pehle ka baaki baad mein likhenge")
            say.append(f"{label_hi} {money_say(amount)}। {row['new_name_hi']} का पहले का बाकी बाद में लिखेंगे")
            continue
        if row.get("prior_balance_paise") is not None and not missing_amount and str(row["id"]) in outcomes:
            meta["prior_balance_paise"] = row["prior_balance_paise"]
            after = outcomes[str(row["id"])]["baaki_paise"]
            text.append(f"{detail}: {money(amount)} jama, {money(after)} abhi baaki")
            say.append(f"{row['new_name_hi']} के {money_say(amount)} जमा, {money_say(after)} अभी बाकी")
            continue
        if row.get("create_customer") and str(row["id"]) not in recorded:
            meta["new_customer"] = row["new_name"]
            public["note"] = "Naya khata, advance jama"
            text.append(f"{row['new_name']} ka naya khata kholkar {money(amount or 0)} advance jama karun?")
            say.append(f"{row['new_name_hi']} का नया खाता खोलकर {money_say(amount or 0)} एडवांस जमा करूँ?")
            continue
        text.append(f"{label} {money(amount) if amount is not None else '?'}{suffix}")
        say.append(f"{label_hi} {money_say(amount) if amount is not None else 'कितना?'}{suffix}")
    asks.sort(key=lambda ask: ask[0])
    prior_balance_row_id = (asks[0][0][1] if asks and asks[0][0][0] == 3 and asks[0][0][1] in balance_asks else None)
    if prior_balance_row_id:
        options.insert(0, {"label": "Abhi pata nahi (pehle ka khata)", "send": "abhi pata nahi"})
    problems = [question for _, question, _ in asks]
    confirmation_id = uuid4().hex
    draft = {"rows": public_rows, "row_meta": row_meta, "ready": not problems,
            "problems": problems, "unresolved": unresolved, "pending_id": confirmation_id,
            "prior_balance_row_id": prior_balance_row_id}
    action = dict(action, rows=rows, unresolved=unresolved, ready=not problems,
                  confirmation_id=confirmation_id, opening=current_opening, advances=advances,
                  prior_balance_row_id=prior_balance_row_id)
    if evidence:
        draft.update(business_date=action["day"], estimate=evidence)
        action.update(reviewed_receipts=evidence["receipts"], reviewed_statement_only=evidence["statement_only"],
                      reviewed_recorded_rows=recorded,
                      rows=[dict(row, already_recorded=str(row["id"]) in recorded) for row in rows])
        for index, row in enumerate(rows):
            if str(row["id"]) in recorded:
                text[index] += " · Pehle se likha hai"
                say[index] += " · पहले से लिखा है"
        if not problems and evidence["shortfall_paise"] and evidence["cash_paise"] is None:
            question, speech = galla.shortfall_question(evidence)
            problems.append(question)
            asks.append(((4, 0), question, speech))
            draft.update(ready=False, shortfall={"amount_paise": evidence["shortfall_paise"]})
            action["ready"] = False
            options.extend({"label": labels[0], "send": labels[0]}
                           for labels in galla.close_today.SHORTFALL_REASONS.values())
        record = galla.save_close_review(shop.ctx, action)
        action["draft_id"] = record["id"]
        if not problems:
            summary, speech = galla.close_message(evidence)
            text.append(summary.rstrip("."))
            say.append(speech.rstrip("।"))
            if line := evidence["cash_lines"].get("cash_shortfall"):
                detail = line["entries"][0]
                label, spoken_label, _ = galla.close_today.SHORTFALL_REASONS[detail["reason"]]
                text.append(f"Kam nakad {money(line['amount_paise'])} · {label}")
                say.append(f"कम नकद {money_say(line['amount_paise'])} · {spoken_label}")
            if any("Rakam batayein" in question for question in evidence["questions"]):
                text.append("Maalik ne nakad rakhe ya supplier se nakad wapas mile? Rakam ho to batayein")
                say.append("मालिक ने नकद रखे या सप्लायर से नकद वापस मिले? रकम हो तो बताइए")
    card = galla.build_close_review(shop.ctx, draft)
    if not problems:
        prompt, spoken = ". ".join(text) + ". Sab likhun?", "। ".join(say) + "। सब लिखूँ?"
        if advances:
            prompt += f" {money(sum(advances.values()))} advance banega. 'Haan, advance' boliye."
            spoken += f" {money_say(sum(advances.values()))} एडवांस बनेगा। 'हाँ एडवांस' बोलिए।"
        reply = shop.confirm(action, prompt, spoken, card)
        shop._set_pending(dict(shop._pending(), card=card, options=reply.actions))
        return reply
    # One question at a time, so a bare spoken amount always answers the question that was asked.
    prompt, spoken = asks[0][1], asks[0][2]
    if action.get("close") and not unresolved and all(_missing_amount(row) for row in rows):
        # A bare "close today": show the one sentence that closes the day.
        example = ("doodh wale ko 260 diye, ab galle mein 4200 hain" if current_opening is not None
                   else "subah 500 the, doodh wale ko 260 diye, ab galle mein 4200 hain")
        prompt += f" Ya poora hisaab ek line mein boliye: '{example}'."
        spoken += " या पूरा हिसाब एक लाइन में बोलिए।"
    options = [dict(option, pending_id=action["confirmation_id"]) for option in options]
    shop._set_pending({"kind": "confirm", "action": action, "prompt": prompt, "say": spoken, "options": options,
                       "card": card})
    return Reply(prompt, spoken, "ask", actions=options, status="asked", card=card)


def edit(shop: Shop, pending: dict, text: str, language: str | None = None) -> Reply | None:
    """Apply one unambiguous correction to the draft and read it back."""
    from .engine import Reply

    def retry() -> Reply:
        return Reply("Kaunsi entry? Aise boliye: 'dusri entry 250 karo' ya poora naam.",
                     "कौन सी एंट्री? ऐसे बोलिए: 'दूसरी एंट्री 250 करो' या पूरा नाम।",
                     "ask", actions=pending["options"], status="asked", card=pending["card"])

    action = pending["action"]
    rows = action["rows"]
    if (row_id := action.get("prior_balance_row_id")) and (answer := parse_close_answer(text, language)):
        row = next(row for row in rows if row["id"] == row_id)
        if answer.amount_paise is not None and answer.amount_paise > MAX_PAISE:
            return Reply("Pehle ka sahi baaki boliye.", "पहले का सही बाकी बताइए।", "ask",
                         actions=pending["options"], status="asked", card=pending["card"])
        resolved = [dict(entry, prior_balance_paise=answer.amount_paise, opening_unknown=answer.kind == "unknown",
                         create_customer=answer.kind == "amount", corrected=True, candidates=[])
                    if _awaits_prior_balance(entry, True) and _name_key(entry) == _name_key(row) else entry
                    for entry in rows]
        return review(shop, dict(action, rows=resolved))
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
        if _new_khata_request(after):
            edit_kind = "new_customer"
        elif after and after[0].roman in {"khata", "khaata", "customer", "naam"}:
            after, edit_kind = after[1:], "customer"
        elif after and after[0].roman in {"amount", "rakam"}:
            after, edit_kind = after[1:], "amount"
    elif _new_khata_request(words):
        edit_kind = "new_customer"
    elif (deny := next((i for i, word in enumerate(words) if "DENY" in tags_for(word.key)), 0)) > 0:
        before, after = words[:deny], words[deny + 1:]
    elif romans[0] in {"badal", "badlo", "change"}:
        after, edit_kind = words[2:] if romans[1:2] == ["do"] else words[1:], "amount"
        selected = [row for row in rows if row["amount_paise"] is None]
    elif expenses.spoken_amount(after, standalone=True) is not None:
        selected = [row for row in rows if pending["card"]["row_meta"][str(row["id"])]["missing"] == ["amount_paise"]]
        if not selected:
            return None
        # A bare amount answers the one question the review asked (see _ask_order).
        selected = sorted(selected, key=_ask_order)[:1]
        edit_kind = "amount"
    else:
        selected = [row for row in rows if _missing_customer(row)]
        if len(selected) != 1 or not _valid_customer_name(words):
            return None
        edit_kind = "customer"
    if after and after[-1].roman in _EDIT_END:
        after = after[:-1]

    old_amount = expenses.spoken_amount(before, standalone=True) if before else None
    amount = expenses.spoken_amount(after, standalone=True)
    if edit_kind == "new_customer":
        prospects = [row for row in selected if row.get("new_name") and not row["customer_id"]]
        spoken = [word.key for word in after[2:]]
        if spoken:
            prospects = [row for row in prospects if spoken == [
                word.key for word in tokenize(row["new_name"])
            ]] or (prospects if all(word.roman in {"kholun", "kholu", "khol", "do", "karo"} for word in after[2:]) else [])
        if len(prospects) != 1:
            return retry()
        if _awaits_prior_balance(prospects[0], bool(action.get("close"))):
            return review(shop, action)
        updated = dict(prospects[0], create_customer=True, candidates=[], corrected=True)
    elif amount is not None and edit_kind != "customer":
        if before and old_amount is None:
            return retry()
        if old_amount is not None:
            selected = [row for row in selected if row["amount_paise"] == old_amount]
        if len(selected) != 1 or amount > MAX_PAISE or (amount == 0 and selected[0]["kind"] not in {"opening", "count"}):
            return retry()
        updated = dict(selected[0], amount_paise=amount, corrected=True)
    else:
        if edit_kind == "amount":
            return retry()
        names = Matcher([], shop.customers())
        ids, name_words = names.spoken_customer(" ".join(word.raw for word in after))
        if not ids and not _valid_customer_name(name_words):
            return retry()
        selected = [row for row in selected if row["kind"] in REPAYMENT_KINDS]
        if before:
            old_ids, old_words = names.spoken_customer(" ".join(word.raw for word in before))
            old_keys = [word.key for word in old_words]
            selected = [row for row in selected if row["customer_id"] in old_ids or
                        [word.key for word in tokenize(row["customer_name"] or "")] == old_keys]
        if len(selected) != 1:
            return retry()
        if len(ids) == 1:
            updated = dict(selected[0], customer_id=ids[0], customer_name=names.customers[ids[0]]["name"],
                           new_name=None, new_name_hi=None, create_customer=False, candidates=[], corrected=True,
                           opening_unknown=False, prior_balance_paise=None, spoken_customer=pretty_name(name_words))
        else:
            name, name_hi = pretty_name(name_words), " ".join(word.raw for word in name_words)
            updated = dict(selected[0], customer_id=None, customer_name=name, create_customer=False,
                           new_name=name if not ids else None, new_name_hi=name_hi if not ids else None,
                           candidates=ids or names.customer_suggestions(name_hi), corrected=True,
                           opening_unknown=False, prior_balance_paise=None, spoken_customer=name)
    return review(shop, dict(action, rows=[updated if row["id"] == updated["id"] else row for row in rows]))


def _valid_customer_name(words: list[Token]) -> bool:
    return 1 <= len(words) <= 3 and all(word.roman.isalpha() and word.key not in FUNCTION_KEYS for word in words)


def _new_khata_request(words: list[Token]) -> bool:
    return len(words) >= 2 and "NEW" in tags_for(words[0].key) and "KHATA" in tags_for(words[1].key)


def resolve_new_accounts(shop: Shop, rows: list[dict]) -> list[dict]:
    """Resolve reviewed new-account rows inside the posting transaction."""
    if not any(row.get("create_customer") for row in rows):
        return rows
    matcher = Matcher([], shop.customers())
    created = {}
    resolved = []
    for row in rows:
        if row.get("create_customer") and not row.get("already_recorded"):
            ids, words = matcher.spoken_customer(row["new_name_hi"])
            if ids or not _valid_customer_name(words):
                raise InvalidRecord("the selected account changed")
            key = tuple(word.key for word in words)
            if key not in created:
                created[key] = credit.add_customer(shop.ctx, row["new_name"], row["new_name_hi"])
            row = dict(row, customer_id=created[key])
        resolved.append(row)
    return resolved


def opening_snapshot(shop: Shop, day: str | None = None) -> dict | None:
    at = shop.ctx.now()
    report = galla.drawer_report(shop.db, shop.shop_id, galla.close_cutoff(day, at), as_of=at)
    entries = report["lines"]["opening"]["entries"]
    return next(({key: row[key] for key in ("id", "amount_paise", "note", "created_at")} for row in entries), None)


def entry_action(row: dict) -> dict:
    kind = row["kind"]
    if kind in DRAWER_KINDS:
        return {"feature": "galla", "op": kind, "amount_paise": row["amount_paise"], "note": row["note"]}
    return {"type": "payment", "customer_id": row["customer_id"], "amount_paise": row["amount_paise"],
            "pay_mode": "upi" if kind == "upi_repayment" else "cash"}
