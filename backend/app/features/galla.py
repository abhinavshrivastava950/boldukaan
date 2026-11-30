"""Cash drawer entries and traceable daily reconciliation."""

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

from .. import fmt
from ..db import IST, iso
from ..lang.close_answer import parse_close_answer
from ..lang.lexicon import UNIT_KEYS
from ..lang.numbers import read_number
from ..lang.normalize import pkey, tokenize
from ..lang.parse import Matcher
from ..services import InvalidRecord, MissingRecord, credit, sales
from ..services.inventory import MAX_PAISE
from . import Feature
from . import close_balances, close_today
from .close_balances import pending_balances
from .expenses import PAYMENT_MODES, expense_entries, has_phrase, spoken_amount
from .upi import close_upi_summary, link_close_repayment, received_entries


SCHEMA = close_today.SCHEMA + close_balances.SCHEMA + """
CREATE TABLE IF NOT EXISTS drawer_entries (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    kind TEXT NOT NULL CHECK (kind IN ('opening', 'payout', 'count')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    note TEXT NOT NULL DEFAULT '',
    reconciliation TEXT,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES drawer_entries(shop_id, id)
);
CREATE INDEX IF NOT EXISTS drawer_shop_time ON drawer_entries(shop_id, created_at);
CREATE TABLE IF NOT EXISTS drawer_opening_corrections (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    id INTEGER NOT NULL,
    supersedes_id INTEGER NOT NULL,
    PRIMARY KEY (shop_id, id),
    FOREIGN KEY (shop_id, id) REFERENCES drawer_entries(shop_id, id),
    FOREIGN KEY (shop_id, supersedes_id) REFERENCES drawer_entries(shop_id, id)
);
"""

_VENDOR_SUFFIX = re.compile(r"([vw]aa?l[ae])$")
_GAVE_CASH = {"diya", "diyaa", "diye", "die", "dediya", "dediye", "dedie"}


def day_start(at):
    return at.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)


def close_cutoff(day, now):
    if not day:
        return now
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), IST)
    return min(now, start + timedelta(days=1, seconds=-1))


def _payout_prefix(tokens):
    number = read_number(tokens, 0) if tokens and tokens[0].roman not in {"chai", "chay", "chaay"} else None
    if number:
        for end in (number[1] + 1, number[1]):
            if end < len(tokens) and (amount := spoken_amount(tokens[:end], standalone=True)) is not None:
                return tokens[end:], amount
    return tokens, None


def _vendor_payout(tokens):
    """Read a cash payment with an explicit vendor and exactly one amount."""
    words = [token for token in tokens if not token.sep]
    if any(has_phrase(words, mode) for mode in PAYMENT_MODES["upi"]):
        return None
    if has_phrase(words[:2], "galle se"):
        words = words[2:]
    marker = next((i for i, token in enumerate(words) if token.roman == "ko"), 0)
    if not marker:
        return None
    recipient, before = _payout_prefix(words[:marker])
    if before is not None and recipient[0].key in UNIT_KEYS:
        return None
    suffix = _VENDOR_SUFFIX.search(recipient[-1].roman)
    if not suffix or (len(recipient) == 1 and not suffix.start()):
        return None
    tail = words[marker + 1:]
    verbs = [i for i, token in enumerate(tail) if token.roman in _GAVE_CASH]
    if len(verbs) != 1:
        return None
    end = verbs[0]
    start = end - 1 if end and tail[end - 1].roman == "de" else end
    amount_tokens = tail[:start] + tail[end + 1:]
    after = spoken_amount(amount_tokens, standalone=True)
    if before is None and after is None:
        return None
    if before is not None and any(token.roman not in {"cash", "nakad"} for token in amount_tokens):
        return None
    return {"kind": "payout", "amount_paise": after if before is None else before,
            "recipient": " ".join(token.raw.lower() for token in recipient)}


def parse_drawer(tokens):
    if vendor := _vendor_payout(tokens):
        return vendor
    if has_phrase(tokens, "galle se"):
        kind = "payout"
    elif has_phrase(tokens, "aaj ka galla") or has_phrase(tokens, "आज का गल्ला") or (
        has_phrase(tokens, "galle mein") and any(
            has_phrase(tokens, word) for word in ("shuru", "शुरू", "opening")
        )
    ):
        kind = "opening"
    elif has_phrase(tokens, "galle mein") and any(
        has_phrase(tokens, phrase) for phrase in ("hisaab milao", "milaan", "gino", "hai", "हैं")
    ):
        kind = "count"
    else:
        return None
    return {"kind": kind, "amount_paise": spoken_amount(tokens)}


def _active_entries(db, shop_id, at, *, as_of=None):
    rows = db.q("""SELECT e.*, c.supersedes_id FROM drawer_entries e
        LEFT JOIN drawer_opening_corrections c ON c.shop_id = e.shop_id AND c.id = e.id
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM drawer_entries r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(day_start(at)), iso(at), iso(as_of or at)))
    opening = next((row for row in reversed(rows) if row["kind"] == "opening"), None)
    return [dict(row) for row in rows if row["kind"] != "opening" or row["id"] == opening["id"]]


def sale_payments(db, shop_id, start, end):
    return sales.payment_entries(db, shop_id, start, end)


def repayments(db, shop_id, start, end):
    return credit.payment_entries(db, shop_id, start, end)


def credit_given(db, shop_id, start, end):
    return db.one("""SELECT COALESCE(SUM(l.amount_paise), 0) AS total FROM ledger l
        WHERE l.shop_id = ? AND l.type = 'credit' AND l.created_at BETWEEN ? AND ?
        AND NOT EXISTS (SELECT 1 FROM ledger r
            WHERE r.shop_id = l.shop_id AND r.reverses_id = l.id AND r.created_at <= ?)
    """, (shop_id, iso(start), iso(end), iso(end)))["total"]


def _upi_inputs(db, shop_id, start, end, classified_at):
    from ..engine import Shop

    receipts = received_entries(Shop(db, shop_id).ctx, start, end, classified_at=classified_at)
    repayments = [dict(row, id=row["ledger_id"], source="ledger", created_at=row["matched_at"],
                       inbox_id=row["id"] if row["source"] == "upi_inbox" else None)
                  for row in receipts if row["ledger_id"] is not None]
    return receipts, repayments


def sales_estimate(db, shop_id, at, *, drawer=None, count=None, classified_at=None):
    """Estimate paid sales with one cash count and the day's UPI receipts."""
    drawer = drawer if drawer is not None else drawer_report(db, shop_id, at)
    count = count if count is not None else drawer["latest_count"]
    cash_lines = count["lines"] if count else drawer["lines"]
    receipts, upi_collected = _upi_inputs(db, shop_id, day_start(at), at, classified_at or at)
    upi = close_upi_summary(receipts)
    count_entries = [{key: count[key] for key in ("id", "created_at", "amount_paise")}] if count else []
    lines = {
        "counted": {"entries": count_entries, "amount_paise": count["amount_paise"] if count else None},
        "opening": cash_lines["opening"],
        "payouts": cash_lines["payouts"],
        "cash_repayments": cash_lines["cash_repayments"],
        "upi_received": {"entries": receipts, "amount_paise": sum(row["amount_paise"] for row in receipts)},
        "upi_repayments": {"entries": upi_collected,
                           "amount_paise": sum(row["amount_paise"] for row in upi_collected)},
        "upi_sales": {"entries": [dict(row, amount_paise=row["sale_paise"]) for row in receipts if row["sale_paise"]],
                      "amount_paise": upi["sale_paise"]},
    }
    opening = lines["opening"]
    for kind in ("owner_cash", "supplier_refund"):
        if kind in cash_lines:
            lines[kind] = cash_lines[kind]
    cash = None if not count or not opening["entries"] else (
        count["amount_paise"] - opening["amount_paise"] + lines["payouts"]["amount_paise"]
        - lines["cash_repayments"]["amount_paise"]
        - sum(lines[kind]["amount_paise"] for kind in ("owner_cash", "supplier_refund") if kind in lines)
    )
    shortfall = -min(cash or 0, 0)
    cash = None if cash is None else max(cash, 0)
    return {"estimated": True, "start": drawer["start"], "end": drawer["end"], "lines": lines,
            "cash_paise": cash, "upi_paise": upi["sale_paise"], "shortfall_paise": shortfall,
            "unclassified_upi_paise": upi["unclassified_paise"],
            "total_paise": None if cash is None else cash + upi["sale_paise"]}


def estimate_message(estimate):
    if estimate["total_paise"] is not None:
        return (f"Aaj ki andaazi bikri {fmt.money(estimate['total_paise'])}.",
                f"आज की अंदाज़ी बिक्री {fmt.money_say(estimate['total_paise'])}।")
    if not estimate["lines"]["opening"]["entries"]:
        return ("Andaaze ke liye galle ki shuru ki rakam chahiye.", "अंदाज़े के लिए गल्ले की शुरू की रक़म चाहिए।")
    return ("Bikri ka andaaza lagane ke liye galla giniye.", "बिक्री का अंदाज़ा लगाने के लिए गल्ला गिनिए।")


def register_cash(db, shop_id, at, kind, amount_paise, note="", *, supersedes=None, as_of=None):
    """Record a confirmed opening, payout or count in the caller's transaction."""
    if kind in close_today.CASH_ADDITIONS:
        return close_today.add_cash(db, shop_id, at, kind, amount_paise, note)
    if kind not in ("opening", "payout", "count"):
        raise ValueError("Unknown drawer entry")
    if type(amount_paise) is not int or not int(kind == "payout") <= amount_paise <= 2**63 - 1:
        raise ValueError("Enter a valid cash amount in paise")
    if kind == "opening":
        if supersedes is not None:
            entries = drawer_report(db, shop_id, at, as_of=as_of)["lines"]["opening"]["entries"]
            if not entries or entries[0]["id"] != supersedes:
                return None
            entry_id = db.run("""INSERT INTO drawer_entries (shop_id, kind, amount_paise, note, created_at)
                VALUES (?, 'opening', ?, ?, ?)""", (shop_id, amount_paise, note, iso(at)))
            db.run("INSERT INTO drawer_opening_corrections VALUES (?, ?, ?)", (shop_id, entry_id, supersedes))
            return entry_id
        row = db.one("""INSERT INTO drawer_entries (shop_id, kind, amount_paise, note, created_at)
            SELECT ?, 'opening', ?, ?, ? WHERE NOT EXISTS (
                SELECT 1 FROM drawer_entries e
                WHERE e.shop_id = ? AND e.kind = 'opening' AND e.created_at >= ?
                AND e.created_at < ? AND e.reverses_id IS NULL
                AND NOT EXISTS (SELECT 1 FROM drawer_entries r
                    WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id)
            ) RETURNING id""", (shop_id, amount_paise, note, iso(at), shop_id,
                                 iso(day_start(at)), iso(day_start(at) + timedelta(days=1))))
        return row["id"] if row else None
    reconciliation = None
    if kind == "count":
        report = drawer_report(db, shop_id, at, as_of=as_of)
        reconciliation = json.dumps({"lines": report["lines"],
                                     "expected_paise": report["expected_paise"],
                                     "difference_paise": amount_paise - report["expected_paise"]})
    return db.run("""INSERT INTO drawer_entries
        (shop_id, kind, amount_paise, note, created_at, reconciliation) VALUES (?, ?, ?, ?, ?, ?)""",
        (shop_id, kind, amount_paise, note, iso(at), reconciliation))


def reverse_cash(db, shop_id, entry_id, at):
    row = db.one("""INSERT INTO drawer_entries
        (shop_id, kind, amount_paise, note, created_at, reverses_id)
        SELECT shop_id, kind, amount_paise, note, ?, id FROM drawer_entries
        WHERE shop_id = ? AND id = ? AND reverses_id IS NULL AND created_at <= ?
        ON CONFLICT (shop_id, reverses_id) DO NOTHING RETURNING id""",
        (iso(at), shop_id, entry_id, iso(at)))
    return row["id"] if row else None


def drawer_report(db, shop_id, at, *, as_of=None):
    start = day_start(at)
    entries = _active_entries(db, shop_id, at, as_of=as_of)
    opening = [row for row in entries if row["kind"] == "opening"]
    payouts = [{"source": "drawer", **row} for row in entries if row["kind"] == "payout"]
    payouts.extend({"source": "expense", **row} for row in expense_entries(db, shop_id, start, at)
                   if row["pay_mode"] == "cash")
    payouts.sort(key=lambda row: (row["created_at"], row["source"], row["id"]))
    groups = {
        "opening": opening,
        "cash_sales": sales.payment_entries(db, shop_id, start, at, pay_mode="cash"),
        "cash_repayments": credit.payment_entries(db, shop_id, start, at, pay_mode="cash"),
        "payouts": payouts,
    }
    if as_of and as_of > at:
        groups["cash_repayments"] = [row for row in groups["cash_repayments"] if not row["reversed"]]
    groups["cash_repayments"].extend(_pending_repayments(db, shop_id, start, at, "cash"))
    for entry in close_today.cash_additions(db, shop_id, start, at, as_of=as_of):
        groups.setdefault(entry["kind"], []).append(entry)
    lines = {key: {"entries": rows, "amount_paise": sum(row["amount_paise"] for row in rows)}
             for key, rows in groups.items()}
    expected = (lines["opening"]["amount_paise"] + lines["cash_sales"]["amount_paise"]
                + lines["cash_repayments"]["amount_paise"] - lines["payouts"]["amount_paise"]
                + sum(lines[kind]["amount_paise"] for kind in ("owner_cash", "supplier_refund") if kind in lines))
    latest_count = next((row for row in reversed(entries) if row["kind"] == "count"), None)
    if latest_count:
        snapshot = json.loads(latest_count.pop("reconciliation"))
        latest_count.update(snapshot)
    return {"start": iso(start), "end": iso(at), "lines": lines, "expected_paise": expected,
            "latest_count": latest_count}


def count_message(difference_paise):
    if difference_paise == 0:
        return "Galla mil gaya.", "गल्ला मिल गया।"
    label, label_hi = ("kam", "कम") if difference_paise < 0 else ("zyada", "ज़्यादा")
    difference = abs(difference_paise)
    return f"{fmt.money(difference)} {label} hai.", f"{fmt.money_say(difference)} {label_hi} हैं।"


def today_summary(ctx, at, drawer, estimate, *, close=None):
    start = day_start(at)
    billed = sales.summary(ctx, iso(start), iso(at + timedelta(seconds=1)))
    modes = sales.payments_by_mode(ctx.db, ctx.shop_id, start, at)
    collected = repayments(ctx.db, ctx.shop_id, start, at)
    expenses = expense_entries(ctx.db, ctx.shop_id, start, at)
    counted = drawer["latest_count"]
    if close and close["estimated_paid_sales_paise"] is not None:
        estimate = {"total_paise": close["estimated_paid_sales_paise"],
                    "cash_paise": close["cash_paise"], "upi_paise": close["sale_paise"],
                    "unclassified_upi_paise": close["unclassified_paise"]}
    has_estimate = estimate["total_paise"] is not None
    return {
        "basis": "count" if has_estimate else "bills",
        "sales_paise": estimate["total_paise"] if has_estimate else billed["sales_total_paise"],
        "cash_sales_paise": estimate["cash_paise"] if has_estimate else modes["cash_paise"],
        "upi_sales_paise": estimate["upi_paise"] if has_estimate else modes["upi_paise"],
        "unclassified_upi_paise": estimate["unclassified_upi_paise"],
        "udhaar_given_paise": credit_given(ctx.db, ctx.shop_id, start, at),
        "collected_paise": (sum(row["amount_paise"] for row in collected if row["pay_mode"] in ("cash", "upi"))
                            + sum(row["amount_paise"] for mode in ("cash", "upi")
                                  for row in close_balances.receipts(ctx.db, ctx.shop_id, start, at, mode))),
        "expenses_paise": sum(row["amount_paise"] for row in expenses),
        "counted_cash_paise": counted["amount_paise"] if counted else None,
        "expected_cash_paise": (drawer["expected_paise"]
                                if billed["bills_count"] and drawer["lines"]["opening"]["entries"] else None),
        "bills_count": billed["bills_count"],
        "estimate": has_estimate,
        "updated_at": iso(at),
    }


def _public_close(record):
    return dict(record, evidence={key: val for key, val in record["evidence"].items() if key != "posted"})


def close_card(ctx, record):
    history = close_today.close_history(ctx.db, ctx.shop_id, record["id"])
    original = next((entry for entry in history if entry["kind"] == "close"), None)
    record = _public_close(record)
    return {"type": "galla.close_saved", **record, "close_id": record["id"],
            "estimate": close_estimate(record["evidence"]),
            "original": _public_close(original) if original and original["id"] != record["id"] else None}


def close_update(ctx, record, at):
    saved = record["evidence"]
    live = close_today.evidence(ctx, record["business_date"], at, saved["cash_lines"],
                               saved["udhaar_given_paise"], saved["cash_checked"])
    if live["estimated_paid_sales_paise"] is None or live == dict(saved, shortfall_paise=saved.get("shortfall_paise", 0)):
        return None
    return {"evidence": live, "sales_delta_paise": live["estimated_paid_sales_paise"] - saved["estimated_paid_sales_paise"],
            "unclassified_delta_paise": live["unclassified_paise"] - saved["unclassified_paise"]}


def close_estimate(value):
    """Expose receipt rows alongside the cash calculation for the close UI."""
    return {**value, "lines": {**value["cash_lines"],
                               "upi_received": {"entries": value["receipts"],
                                                "amount_paise": sum(row["amount_paise"] for row in value["receipts"])}}}


def close_message(value):
    sales = value["estimated_paid_sales_paise"]
    if sales is None:
        return " ".join(value["questions"][:1]), "गल्ले की बची जानकारी बताइए।"
    open_upi = value["unclassified_paise"]
    return (f"{fmt.money(sales)} estimated paid sales · {fmt.money(open_upi)} UPI ka hisaab baaki. "
            f"Naya udhaar {fmt.money(value['udhaar_given_paise'])}.",
            f"भुगतान वाली अंदाज़ी बिक्री {fmt.money_say(sales)}। "
            f"यूपीआई का हिसाब बाकी {fmt.money_say(open_upi)}। नया उधार {fmt.money_say(value['udhaar_given_paise'])}।")


def _payout_recipient(note, amount):
    tokens = [token for token in tokenize(note) if not token.sep]
    if has_phrase(tokens[:2], "galle se"):
        tokens = tokens[2:]
    words = [token.roman for token in tokens]
    if "to" in words and "paid" in words:
        return tuple(token.key for token in tokens[words.index("to") + 1:])
    if "ko" in words:
        tokens = tokens[:words.index("ko")]
    recipient, prefix_amount = _payout_prefix(tokens)
    if prefix_amount == amount:
        tokens = recipient
    if tokens and (suffix := _VENDOR_SUFFIX.search(tokens[-1].roman)):
        stem = tokens[-1].roman[:suffix.start()]
        tokens = tokens[:-1] + tokenize(f"{stem} wale")
    return tuple(token.key for token in tokens)


def _pending_repayments(db, shop_id, start, end, mode):
    return [{"id": row["id"], "source": "pending_balance", "amount_paise": row["amount_paise"],
             "customer_id": None, "customer_name": row["customer_name"], "note": row["customer_name"],
             "created_at": row["effective_at"]}
            for row in close_balances.receipts(db, shop_id, start, end, mode)]


def _person_key(name):
    return tuple(token.key for token in tokenize(name or "") if not token.sep)


def recorded_close_rows(report, rows, upi_repayments=()):
    """Match each spoken row to at most one earlier, still-active ledger or drawer row."""
    sources = {"payout": report["lines"]["payouts"]["entries"],
               "cash_repayment": report["lines"]["cash_repayments"]["entries"],
               "upi_repayment": upi_repayments}
    matched, used = {}, set()
    for row in rows:
        kind, amount = row["kind"], row["amount_paise"]
        if kind not in sources or amount is None:
            continue
        key = _payout_recipient(row["note"], amount) if kind == "payout" else row["customer_id"]
        names = {_person_key(row["customer_name"]), _person_key(row.get("spoken_customer"))} - {()}
        if not key and (kind == "payout" or not names):
            continue
        for entry in sources[kind]:
            identity = kind, entry.get("source"), entry["id"]
            if (identity in used or entry["amount_paise"] != amount
                    or (kind == "payout" and entry["source"] != "drawer")):
                continue
            existing = _payout_recipient(entry["note"], amount) if kind == "payout" else entry["customer_id"]
            same_customer = (_person_key(entry["customer_name"]) in names
                             if entry.get("source") == "pending_balance" else key is not None and existing == key)
            if same_customer:
                matched[str(row["id"])] = entry["id"]
                used.add(identity)
                break
    return matched


def _recorded_close_rows(ctx, report, rows, cutoff):
    upi = []
    if any(row["kind"] == "upi_repayment" for row in rows):
        start = day_start(cutoff)
        upi = credit.payment_entries(ctx.db, ctx.shop_id, start, cutoff, pay_mode="upi")
        if ctx.now() > cutoff:
            upi = [row for row in upi if not row["reversed"]]
        upi.extend(_pending_repayments(ctx.db, ctx.shop_id, start, cutoff, "upi"))
    return recorded_close_rows(report, rows, upi)


def close_upi_matches(receipts, row):
    if row["kind"] != "upi_repayment":
        return []
    names = {_person_key(row["customer_name"]), _person_key(row.get("spoken_customer"))} - {()}
    return [receipt for receipt in receipts if receipt["source"] == "upi_inbox"
            and receipt["matched"] == "unassigned" and not receipt["classification_id"]
            and receipt["amount_paise"] == row["amount_paise"] and _person_key(receipt["payer"]) in names]


def close_evidence(ctx, day, at, rows=(), cash_checked=(), shortfall=None):
    cutoff = close_cutoff(day, at)
    report = drawer_report(ctx.db, ctx.shop_id, cutoff, as_of=at)
    recorded = _recorded_close_rows(ctx, report, rows, cutoff)
    count = report["latest_count"]
    source = report["lines"] if rows or not count else count["lines"]
    lines = {key: {"entries": list(source.get(key, {}).get("entries", [])),
                   "amount_paise": source.get(key, {}).get("amount_paise", 0)}
             for key in close_today.CASH_FACTORS}
    if count:
        lines["counted"] = {"entries": [{key: count[key] for key in ("id", "created_at", "amount_paise")}],
                            "amount_paise": count["amount_paise"]}
    udhaar = credit_given(ctx.db, ctx.shop_id, day_start(cutoff), cutoff)
    keys = {"count": "counted", "payout": "payouts", "repayment": "cash_repayments",
            "cash_repayment": "cash_repayments",
            "opening": "opening", **{key: key for key in close_today.CASH_ADDITIONS}}
    for row in rows:
        amount, kind = row["amount_paise"], row["kind"]
        if amount is None or str(row["id"]) in recorded:
            continue
        if kind == "credit":
            udhaar += amount
        key = keys.get(kind)
        if not key or (key == "cash_repayments" and
                       (not (row["customer_id"] or row.get("create_customer") or row.get("opening_unknown"))
                        or (kind == "repayment" and row["pay_mode"] != "cash"))):
            continue
        if kind in {"opening", "count"}:
            lines[key] = {"amount_paise": 0, "entries": []}
        lines[key]["amount_paise"] += amount
        lines[key]["entries"].append({"amount_paise": amount, "note": row["customer_name"] or row["note"],
                                      "draft_row": row["id"]})
    value = close_today.evidence(ctx, day, at, lines, udhaar, cash_checked, shortfall)
    if rows:
        value["recorded_rows"] = recorded
    return value


def save_close_review(ctx, action):
    at = ctx.now()
    day = action["day"]
    current = close_today.latest_close(ctx.db, ctx.shop_id, day)
    # An earlier saved close remains available if the new draft is cancelled.
    previous = current["id"] if current and current["kind"] == "draft" else None
    data = {key: action[key] for key in ("type", "rows", "unresolved", "day", "close", "cash_checked", "shortfall", "past_close")
            if key in action}
    if previous and data == current["evidence"]["action"]:
        return current
    evidence = {"action": data}
    record_id = close_today.append_close(ctx.db, ctx.shop_id, at, day, "draft", evidence, previous=previous)
    return close_today.close_history(ctx.db, ctx.shop_id, record_id)[-1]


def build_close_review(ctx, draft):
    card = {"type": "galla.close_review", **draft}
    if "business_date" in draft:
        card["estimate"] = close_estimate(draft["estimate"])
        for row in card["rows"]:
            if str(row["id"]) in card["estimate"].get("recorded_rows", {}):
                row["note"] = "Pehle se likha hai"
                card["row_meta"][str(row["id"])]["status"] = "already_recorded"
    return card


def shortfall_question(value):
    amount = value["shortfall_paise"]
    return (f"{fmt.money(amount)} kam hai. Kya hua? Kharcha, ghar le gaye, supplier ko diya, ya pata nahi?",
            f"{fmt.money_say(amount)} कम हैं। क्या हुआ? खर्चा, घर ले गए, सप्लायर को दिया, या पता नहीं?")


def answer_close_shortfall(ctx, pending, p):
    missing = pending["card"].get("shortfall")
    if not missing:
        return None
    from .. import counter_batch

    def words(text):
        return tuple(token.roman for token in tokenize(text) if not token.sep)

    heard = words(p.heard)
    for reason, labels in close_today.SHORTFALL_REASONS.items():
        if heard in {words(label) for label in labels}:
            return counter_batch.review(ctx.shop, dict(pending["action"], shortfall={
                "reason": reason, "amount_paise": missing["amount_paise"],
            }))
    return None


def save_close(ctx, rows, count_card):
    """Post the reviewed close inside the engine's transaction."""
    at = ctx.now()
    day = count_card["day"]
    cutoff = close_cutoff(day, at)
    opening = count_card["opening"]
    report = drawer_report(ctx.db, ctx.shop_id, cutoff, as_of=at)
    recorded = _recorded_close_rows(ctx, report, rows, cutoff)
    if recorded != count_card.get("reviewed_recorded_rows", {}):
        raise ValueError("Recorded rows changed")
    posted = []
    opened = set()
    used_inbox = set()
    receipts = close_today.day_receipts(ctx, day, at) if any(row["kind"] == "upi_repayment" for row in rows) else []
    for row in sorted(rows, key=lambda row: row["kind"] == "count"):
        kind, amount = row["kind"], row["amount_paise"]
        if str(row["id"]) in recorded or (kind == "opening" and opening and opening["amount_paise"] == amount):
            continue
        if kind in {"cash_repayment", "upi_repayment"}:
            mode = "upi" if kind == "upi_repayment" else "cash"
            matches = close_upi_matches(receipts, row)
            if len(matches) > 1 or (matches and matches[0]["id"] in used_inbox):
                raise ValueError("Ambiguous UPI repayment")
            inbox_id, ref = (matches[0]["id"], matches[0]["reference"]) if matches else (None, None)
            if inbox_id is not None:
                used_inbox.add(inbox_id)
            if row.get("opening_unknown"):
                entry_id = close_balances.defer(ctx, day, row, mode, cutoff, inbox_id=inbox_id, reference=ref)
                posted.append({"id": entry_id, "kind": "pending_balance"})
                continue
            customer_id = row["customer_id"]
            if row.get("prior_balance_paise") is not None and customer_id not in opened:
                opening_id = credit.record_opening(ctx, customer_id, row["prior_balance_paise"],
                                                   "Pehle ka udhaar", at=cutoff)
                if opening_id is not None:
                    posted.append({"id": opening_id, "kind": "khata_opening"})
                opened.add(customer_id)
            entry_id = credit.record(ctx, customer_id, "payment", amount, row["note"] or "Purana udhaar jama",
                                     at=cutoff, pay_mode=mode, ref=ref)
            if inbox_id is not None:
                link_close_repayment(ctx, inbox_id, entry_id)
        else:
            supersedes = opening["id"] if kind == "opening" and opening else None
            entry_id = register_cash(ctx.db, ctx.shop_id, cutoff, kind, amount, row["note"], supersedes=supersedes, as_of=at)
        if entry_id is None:
            raise ValueError("Opening changed")
        posted.append({"id": entry_id, "kind": kind})
        if kind == "count":
            count = drawer_report(ctx.db, ctx.shop_id, cutoff, as_of=at)["latest_count"]
            ctx.shop.emit("drawer_counted", entry_id=entry_id, counted_paise=amount,
                          difference_paise=count["difference_paise"])
    evidence = close_evidence(ctx, day, at, cash_checked=count_card.get("cash_checked", ()),
                              shortfall=count_card.get("shortfall"))
    if evidence["estimated_paid_sales_paise"] is None:
        raise ValueError("Close needs a counted drawer and a reason for missing cash")
    record_id = close_today.append_close(ctx.db, ctx.shop_id, at, day, "close", {**evidence, "posted": posted},
                                        previous=count_card["draft_id"])
    return close_card(ctx, close_today.close_history(ctx.db, ctx.shop_id, record_id)[-1])


def undo_close(ctx, close_id):
    at = ctx.now()
    history = close_today.close_history(ctx.db, ctx.shop_id, close_id)
    original = next((row for row in history if row["id"] == close_id and row["kind"] == "close"), None)
    if not original or history[-1]["kind"] == "reversal":
        raise ValueError("Close already reversed")
    current = history[-1]
    for entry in reversed(original["evidence"].get("posted", ())):
        kind, entry_id = entry["kind"], entry["id"]
        if kind in {"cash_repayment", "upi_repayment", "khata_opening"}:
            reversed_id = credit.reverse(ctx, entry_id, "Din ka hisaab radd")
        elif kind == "pending_balance":
            reversed_id = close_balances.cancel(ctx, entry_id)
        elif kind in close_today.CASH_ADDITIONS:
            reversed_id = close_today.reverse_added_cash(ctx.db, ctx.shop_id, entry_id, at)
        else:
            reversed_id = reverse_cash(ctx.db, ctx.shop_id, entry_id, at)
        if not reversed_id:
            raise ValueError("Close entries changed")
        if kind == "count":
            ctx.shop.emit("drawer_count_reversed", entry_id=reversed_id, reverses_id=entry_id)
    close_today.append_close(ctx.db, ctx.shop_id, at, current["business_date"], "reversal", {},
                             previous=current["id"])


def cancel_close(ctx, action):
    if action.get("draft_id"):
        close_today.append_close(ctx.db, ctx.shop_id, ctx.now(), action["day"], "reversal", {},
                                 previous=action["draft_id"])


def _opening_basis(ctx, row):
    ids, _ = Matcher([], ctx.shop.customers()).spoken_customer(row["customer_name_hi"])
    if len(ids) > 1:
        raise InvalidRecord("multiple customers match the pending name")
    if not ids:
        return {"customer_id": None, "historical_paise": None, "balance_paise": 0}
    [customer_id] = ids
    earlier = [entry for entry in credit.history(ctx, customer_id) if entry["created_at"] <= row["effective_at"]
               and not entry["reversed"] and entry["type"] != "reversal"]
    return {"customer_id": customer_id, "historical_paise": sum(entry["delta_paise"] for entry in earlier) if earlier else None,
            "balance_paise": credit.balance(ctx, customer_id)}


def resolve_balance(ctx, pending_id, prior_balance_paise=None):
    """Draft the missing opening balance for a previously collected receipt."""
    from ..engine import Reply

    row = close_balances.active_balance(ctx, pending_id)
    if not row:
        return Reply("Yeh purana hisaab ab baaki nahi hai.", "यह पुराना हिसाब अब बाकी नहीं है।", "warn", status="failed")
    collected = row["amount_paise"]
    if type(prior_balance_paise) is not int or not 0 <= prior_balance_paise <= MAX_PAISE:
        return ctx.shop.ask(
            "galla", "prior_balance", f"{fmt.money(collected)} dene se pehle {row['customer_name']} ka kitna baaki tha?",
            f"{fmt.money_say(collected)} देने से पहले {row['customer_name_hi']} का कितना बाकी था?",
            {"pending_balance_id": pending_id}, [{"label": "Abhi pata nahi", "send": "abhi pata nahi"}])
    try:
        basis = _opening_basis(ctx, row)
    except InvalidRecord:
        return Reply("Is naam ke kai khaate hain. Pehle sahi khata milaiye.", "इस नाम के कई खाते हैं। पहले सही खाता मिलाइए।",
                     "warn", status="failed")
    historical = basis["historical_paise"]
    if historical is not None and historical != prior_balance_paise:
        return Reply(f"Pehle ka {fmt.money(historical)} is khate mein likha hai. Rakam phir milaiye.",
                     f"इस खाते में पहले का {fmt.money_say(historical)} लिखा है। रकम फिर मिलाइए।", "warn", status="failed")
    current = basis["balance_paise"] + (prior_balance_paise if historical is None else 0) - collected
    advance = max(0, collected - max(0, prior_balance_paise))
    text = (f"{row['customer_name']}: pehle {fmt.money(prior_balance_paise)} baaki, {fmt.money(collected)} jama, "
            f"{fmt.money(max(0, current))} abhi baaki. Likhun?")
    say = (f"{row['customer_name_hi']} के पहले {fmt.money_say(prior_balance_paise)} बाकी, {fmt.money_say(collected)} जमा, "
           f"{fmt.money_say(max(0, current))} अभी बाकी। लिखूँ?")
    if advance:
        text += f" {fmt.money(advance)} advance banega. 'Haan, advance' boliye."
        say += f" {fmt.money_say(advance)} एडवांस बनेगा। 'हाँ एडवांस' बोलिए।"
    card = {"type": "galla.resolve_balance", "id": pending_id, "prior_balance_paise": prior_balance_paise,
            "collected_paise": collected, "remaining_paise": max(0, current), "advance_paise": advance}
    return ctx.shop.confirm({"feature": "galla", "op": "resolve_balance", "pending_balance_id": pending_id,
                             "prior_balance_paise": prior_balance_paise, "basis": basis,
                             "advances": {str(pending_id): advance} if advance else {},
                             "amount_paise": max(collected, prior_balance_paise)}, text, say, card)


class GallaFeature(Feature):
    name = "galla"
    schema = SCHEMA
    priority = 65

    def detect(self, u):
        heard = " ".join(token.roman for token in u.tokens if not token.sep)
        if match := re.fullmatch(r"galla resolve balance ([1-9]\d{0,17})(?: (\d{1,18}))?", heard):
            return replace(u.core, intent="galla.resolve_balance", confidence=1, extra={
                "strong": True, "pending_balance_id": int(match[1]),
                "prior_balance_paise": int(match[2]) if match[2] is not None else None,
            })
        words = u.words
        marker = next((i for i, word in enumerate(words[:4]) if i and word.key == pkey("ka")), None)
        if marker is not None and len(words) > marker + 2 and words[marker + 1].key == pkey("pehle"):
            answer = parse_close_answer(" ".join(word.raw for word in words[marker + 1:]), u.language)
            if answer and answer.kind == "amount":
                return replace(u.core, intent="galla.resolve_balance", confidence=1, extra={
                    "strong": True, "customer_name": " ".join(word.raw for word in words[:marker]),
                    "prior_balance_paise": answer.amount_paise,
                })
        intent = None
        if heard in {"close yesterday", "kal ka hisaab band karo", "kal ka galla band karo",
                     "kal ka hisaab band karein", "कल का हिसाब बंद करो"}:
            return replace(u.core, intent="galla.close", confidence=1, extra={"strong": True, "days_ago": 1})
        if heard in {"close today", "try a no bill close", "aaj ka hisaab band karo", "aaj ka galla band karo",
                     "aaj ka din band karo", "bina bill ka hisaab"}:
            intent = "close"
        elif heard in {"kal ka close milao", "kal ka hisaab milao", "reconcile yesterday", "aaj ka close milao"}:
            intent = "reconcile"
        elif heard in {"close update karo", "close update karein", "update close", "aaj ka close update karo",
                       "kal ka close update karo"}:
            intent = "close_update"
        elif heard.startswith("maalik ne nakad rakhe") or heard.startswith("supplier se nakad wapas"):
            kind = "owner_cash" if heard.startswith("maalik") else "supplier_refund"
            return replace(u.core, intent="galla.cash_addition", confidence=1, extra={"strong": True, "kind": kind})
        if intent:
            return replace(u.core, intent=f"galla.{intent}", confidence=1, extra={"strong": True})
        data = parse_drawer(u.tokens)
        if data is None:
            return None
        return replace(u.core, intent=f"galla.{data['kind']}", confidence=1, extra={**data, "strong": True})

    def handle(self, ctx, p):
        if p.intent == "galla.resolve_balance":
            amount = p.extra["prior_balance_paise"]
            if pending_id := p.extra.get("pending_balance_id"):
                return resolve_balance(ctx, pending_id, amount)
            from ..engine import Reply

            name = _person_key(p.extra["customer_name"])
            rows = [row for row in pending_balances(ctx) if name in {
                _person_key(row["customer_name"]), _person_key(row["customer_name_hi"]),
            }]
            if len(rows) == 1:
                return resolve_balance(ctx, rows[0]["id"], amount)
            if rows:
                return Reply("Kaunsi jama entry? Neeche chuniye.", "कौन सी जमा एंट्री? नीचे चुनिए।", "ask",
                             actions=[{"label": f"{row['close_date']} · {fmt.money(row['collected_paise'])}",
                                       "send": f"galla resolve balance {row['id']} {amount}"} for row in rows], status="asked")
            return Reply("Is naam ka pehle ka hisaab abhi baaki nahi hai.",
                         "इस नाम का पहले का हिसाब अभी बाकी नहीं है।", "warn", status="failed")
        if p.intent == "galla.close":
            return replace(self._close(ctx, p.extra.get("days_ago", 0)), navigate="galla")
        if p.intent == "galla.reconcile":
            day = day_start(ctx.now()).date()
            if not has_phrase(tokenize(p.heard), "aaj"):
                day -= timedelta(days=1)
            return self._reconcile(ctx, day)
        if p.intent == "galla.close_update":
            tokens = tokenize(p.heard)
            now = ctx.now()
            day = day_start(now).date()
            yesterday = day - timedelta(days=1)
            if has_phrase(tokens, "kal"):
                day = yesterday
            elif not has_phrase(tokens, "aaj"):
                today = close_today.latest_close(ctx.db, ctx.shop_id, day.isoformat())
                if not today or today["kind"] == "draft" or not close_update(ctx, _public_close(today), now):
                    day = yesterday if close_today.latest_close(ctx.db, ctx.shop_id, yesterday.isoformat()) else day
            return self._reconcile(ctx, day)
        if p.intent == "galla.cash_addition":
            return self._cash_addition(ctx, p)
        kind = p.extra["kind"]
        return self._review(ctx, {"feature": self.name, "op": kind, "amount_paise": p.extra["amount_paise"],
                                  "estimate_first": any(has_phrase(tokenize(p.heard), phrase)
                                                        for phrase in ("aaj galle mein", "आज गल्ले में")),
                                  "note": p.heard if kind == "payout" else "",
                                  "recipient": p.extra.get("recipient")})

    def _close(self, ctx, days_ago=0):
        from .. import counter_batch
        from ..engine import Reply

        at = ctx.now()
        day = (day_start(at).date() - timedelta(days=days_ago)).isoformat()
        current = close_today.latest_close(ctx.db, ctx.shop_id, day)
        if current and current["kind"] == "draft":
            return counter_batch.review(ctx.shop, current["evidence"]["action"])
        if current:
            card = close_card(ctx, current)
            update = close_update(ctx, card, at)
            if update:
                card["update"] = update
            text, say = close_message(update["evidence"] if update else card["evidence"])
            if update:
                text += f" Saved close {fmt.money(card['evidence']['estimated_paid_sales_paise'])}. 'Close update karo' boliye."
                say += f" सेव किया हिसाब {fmt.money_say(card['evidence']['estimated_paid_sales_paise'])} है। क्लोज़ अपडेट करो बोलिए।"
            return Reply(text, say, card=card)
        report = drawer_report(ctx.db, ctx.shop_id, close_cutoff(day, at), as_of=at)
        count = report["latest_count"]
        missing = [] if report["lines"]["opening"]["entries"] else ["opening"]
        rows = [self._close_row(i, key) for i, key in enumerate([*missing, "count"], 1)]
        if count:
            rows[-1]["amount_paise"] = count["amount_paise"]
        return counter_batch.review(ctx.shop, {"type": "counter_batch", "day": day, "rows": rows,
                                              "unresolved": [], "close": True, "past_close": bool(days_ago)})

    @staticmethod
    def _close_row(index, kind, amount=None):
        return {"id": index, "kind": kind, "amount_paise": amount, "note": "", "customer_name": None,
                "customer_id": None, "candidates": [], "pay_mode": None}

    def _cash_addition(self, ctx, p):
        from .. import counter_batch
        from ..engine import Reply

        at = ctx.now()
        pending = ctx.shop._pending() or {}
        day = pending.get("action", {}).get("day") or day_start(at).date().isoformat()
        current = close_today.latest_close(ctx.db, ctx.shop_id, day)
        if not current or current["kind"] != "draft":
            return Reply("Pehle 'close today' boliye.", "पहले आज का हिसाब खोलिए।", "ask", status="asked")
        tokens = tokenize(p.heard)
        kind = p.extra["kind"]
        amount = 0 if has_phrase(tokens, "nahi") else spoken_amount(tokens)
        if amount is None or not 0 <= amount <= MAX_PAISE:
            return Reply("Nakad rakam batayein, ya nahi boliye.", "नकद रकम बताइए, या नहीं बोलिए।",
                         "ask", status="asked")
        action = current["evidence"]["action"]
        rows = action["rows"]
        existing = next((row for row in rows if row["kind"] == kind), None)
        rows = [row for row in rows if row["kind"] != kind]
        if amount:
            index = existing["id"] if existing else max(row["id"] for row in rows) + 1
            rows.append(self._close_row(index, kind, amount))
        cash_checked = sorted(set(action.get("cash_checked", ())) | {kind})
        return counter_batch.review(ctx.shop, dict(action, rows=rows, cash_checked=cash_checked))

    def _reconcile(self, ctx, day):
        from ..engine import Reply

        at = ctx.now()
        day = day.isoformat()
        current = close_today.latest_close(ctx.db, ctx.shop_id, day)
        if not current or current["kind"] == "draft":
            return Reply("Is din ka close abhi saved nahi hai.", "इस दिन का हिसाब अभी बंद नहीं हुआ।",
                         "warn", status="failed")
        card = close_card(ctx, current)
        update = close_update(ctx, card, at)
        value = update["evidence"] if update else card["evidence"]
        text, say = close_message(value)
        if not update:
            return Reply(text, say, card=card)
        action = {"feature": self.name, "op": "close_correction", "close_id": current["id"],
                  "day": day, "evidence": value}
        return ctx.shop.confirm(action, f"{text} Sudhaar save karun?", f"{say} सुधार लिखूँ?",
                                {"type": "galla.close_saved", "business_date": day, "kind": "correction",
                                 "evidence": value, "original": close_card(ctx, current)["original"] or _public_close(current),
                                 "preview": True})

    def _count_card(self, ctx, at, report, count, estimate_first=False):
        estimate = sales_estimate(ctx.db, ctx.shop_id, at, drawer=report, count=count)
        has_bills = ctx.db.one("""SELECT 1 FROM bills
            WHERE shop_id = ? AND status = 'closed' AND created_at BETWEEN ? AND ? LIMIT 1
        """, (ctx.shop_id, report["start"], report["end"])) is not None
        show_estimate = estimate_first or not has_bills
        return {"type": "galla.count", **report, "counted_paise": count["amount_paise"],
                "difference_paise": count["amount_paise"] - report["expected_paise"],
                "sales_estimate": estimate, "show_estimate": show_estimate}

    def _review(self, ctx, action):
        from ..engine import Reply

        amount, kind = action["amount_paise"], action["op"]
        if amount is None or (kind == "payout" and amount == 0):
            return ctx.shop.ask(self.name, "amount", "Kitne rupaye?", "कितने रुपये?", action)
        card = None
        if kind == "opening":
            if any(row["kind"] == "opening" for row in _active_entries(ctx.db, ctx.shop_id, ctx.now())):
                return Reply("Aaj ka galla pehle hi shuru ho gaya.", "आज का गल्ला पहले ही शुरू हो गया।",
                             "warn", status="failed")
            text, say = f"{fmt.money(amount)} se galla shuru karun?", f"{fmt.money_say(amount)} से गल्ला शुरू करूँ?"
        elif kind == "payout":
            recipient = action.get("recipient")
            to, to_hi = (f" {recipient} ko", f" {recipient} को") if recipient else ("", "")
            text = f"Galle se {fmt.money(amount)}{to} diye, likhun?"
            say = f"गल्ले से {fmt.money_say(amount)}{to_hi} दिए, लिखूँ?"
        else:
            at = ctx.now()
            report = drawer_report(ctx.db, ctx.shop_id, at)
            count = {"id": None, "amount_paise": amount, "created_at": iso(at), "lines": report["lines"]}
            card = self._count_card(ctx, at, report, count, action.get("estimate_first", False))
            if card["show_estimate"] and card["sales_estimate"]["shortfall_paise"]:
                from .. import counter_batch

                return counter_batch.review(ctx.shop, {"type": "counter_batch", "day": day_start(at).date().isoformat(),
                                                       "rows": [self._close_row(1, "count", amount)],
                                                       "unresolved": [], "close": True})
            result, result_hi = (estimate_message(card["sales_estimate"]) if card["show_estimate"] else
                                 count_message(card["difference_paise"]))
            text = f"Galle mein {fmt.money(amount)} gine. {result} Likhun?"
            say = f"गल्ले में {fmt.money_say(amount)} गिने। {result_hi} लिखूँ?"
        return ctx.shop.confirm(action, text, say, card)

    def answer(self, ctx, pending, p):
        if pending["feature_kind"] == "prior_balance":
            from ..engine import Reply

            pending_id = pending["data"]["pending_balance_id"]
            answer = parse_close_answer(p.transcript or p.heard, p.extra.get("batch_language"))
            if answer and answer.kind == "unknown":
                return Reply("Theek hai. Yeh hisaab abhi baaki rahega.", "ठीक है। यह हिसाब अभी बाकी रहेगा।")
            return resolve_balance(ctx, pending_id, answer.amount_paise if answer else None)
        if "." in p.intent and not p.intent.startswith("galla."):
            return None
        action = {**pending["data"], "amount_paise": spoken_amount(tokenize(p.heard), standalone=True)}
        if action["amount_paise"] is None and p.intent not in ("unknown", "confirm", "choose"):
            return None
        return self._review(ctx, action)

    def confirmed(self, ctx, action):
        from ..engine import Reply

        at, kind = ctx.now(), action["op"]
        if kind == "resolve_balance":
            row = close_balances.active_balance(ctx, action["pending_balance_id"])
            amount = action["prior_balance_paise"]
            if not row:
                return resolve_balance(ctx, action["pending_balance_id"], amount)
            try:
                basis = _opening_basis(ctx, row)
                if basis != action["basis"]:
                    return resolve_balance(ctx, row["id"], amount)
                customer_id = basis["customer_id"] or credit.add_customer(ctx, row["customer_name"], row["customer_name_hi"])
                ledger_id = close_balances.resolve(ctx, row, customer_id, amount,
                                                   add_opening=basis["historical_paise"] is None)
                if row["inbox_id"] is not None:
                    link_close_repayment(ctx, row["inbox_id"], ledger_id)
            except (ValueError, MissingRecord):
                return Reply("Hisaab badal gaya. Dobara milaiye.", "हिसाब बदल गया। दोबारा मिलाइए।", "warn", status="failed")
            ctx.shop.push_undo({"feature": "galla", "label": "Pehle ka baaki", "pending_balance_id": row["id"]})
            return Reply("Pehle ka hisaab aur jama likh diya.", "पहले का हिसाब और जमा लिख दिया।")
        if kind == "close_correction":
            current = close_today.latest_close(ctx.db, ctx.shop_id, action["day"])
            value = action["evidence"]
            if (not current or current["id"] != action["close_id"] or
                    value != close_today.evidence(ctx, action["day"], at, value["cash_lines"],
                                                  value["udhaar_given_paise"], value["cash_checked"])):
                return Reply("Hisaab badal gaya. Dobara milaiye.", "हिसाब बदल गया। दोबारा मिलाइए।",
                             "warn", status="failed")
            record_id = close_today.append_close(ctx.db, ctx.shop_id, at, action["day"], "correction", value,
                                                previous=current["id"])
            ctx.shop.push_undo({"feature": self.name, "label": "Close ka sudhaar", "correction_id": record_id})
            text, say = close_message(value)
            return Reply(text, say, card=close_card(ctx, close_today.close_history(ctx.db, ctx.shop_id, record_id)[-1]))
        if kind in close_today.CASH_ADDITIONS:
            entry_id = close_today.add_cash(ctx.db, ctx.shop_id, at, kind, action["amount_paise"], action["note"])
            ctx.shop.push_undo({"feature": self.name, "label": close_today.CASH_ADDITIONS[kind], "added_cash_id": entry_id})
            return Reply("Nakad likh diya.", "नकद लिख दिया।")
        entry_id = register_cash(ctx.db, ctx.shop_id, at, kind, action["amount_paise"], action["note"])
        if entry_id is None:
            return Reply("Aaj ka galla pehle hi shuru ho gaya.", "आज का गल्ला पहले ही शुरू हो गया।",
                         "warn", status="failed")
        ctx.shop.push_undo({"feature": self.name, "label": "galla", "id": entry_id})
        report = drawer_report(ctx.db, ctx.shop_id, at)
        if kind == "count":
            count = report["latest_count"]
            card = self._count_card(ctx, at, report, count, action.get("estimate_first", False))
            result, result_hi = (estimate_message(card["sales_estimate"]) if card["show_estimate"] else
                                 count_message(card["difference_paise"]))
            ctx.shop.emit("drawer_counted", entry_id=entry_id, counted_paise=count["amount_paise"],
                          difference_paise=count["difference_paise"])
            return Reply(f"Ginti likh di. {result}", f"गिनती लिख दी। {result_hi}", card=card)
        return Reply("Galle mein likh diya.", "गल्ले में लिख दिया।", card={"type": "galla.drawer", **report})

    def undo(self, ctx, entry):
        from ..engine import Reply

        if pending_id := entry.get("pending_balance_id"):
            try:
                with ctx.shop._batch_transaction():
                    close_balances.undo_resolution(ctx, pending_id)
            except InvalidRecord:
                ctx.shop.push_undo(entry)
                return Reply("Hisaab badal gaya. Wapas nahi liya.", "हिसाब बदल गया। वापस नहीं लिया।", "warn", status="failed")
            return Reply("Pehle ka hisaab wapas liya. Pehle ka baaki phir darj kar sakte hain.",
                         "पहले का हिसाब वापस लिया। पहले का बाकी फिर दर्ज कर सकते हैं।")
        if entry.get("close_id"):
            try:
                with ctx.shop._batch_transaction():
                    undo_close(ctx, entry["close_id"])
            except ValueError:
                ctx.shop.push_undo(entry)
                return Reply("Entries badal gayi hain. Close radd nahi hua.", "एंट्रियाँ बदल गई हैं। हिसाब रद्द नहीं हुआ।",
                             "warn", status="failed")
            return Reply("Close radd kiya.", "आज का बंद हिसाब रद्द किया।")
        if entry.get("correction_id"):
            history = close_today.close_history(ctx.db, ctx.shop_id, entry["correction_id"])
            revision = next(i for i, value in enumerate(history) if value["id"] == entry["correction_id"])
            previous, current = history[revision - 1], history[-1]
            record_id = close_today.append_close(ctx.db, ctx.shop_id, ctx.now(), current["business_date"],
                                                "correction", previous["evidence"], previous=current["id"])
            return Reply("Close ka sudhaar wapas liya.", "बंद हिसाब का सुधार वापस लिया।",
                         card=close_card(ctx, close_today.close_history(ctx.db, ctx.shop_id, record_id)[-1]))
        if entry.get("added_cash_id") and close_today.reverse_added_cash(
                ctx.db, ctx.shop_id, entry["added_cash_id"], ctx.now()):
            return Reply("Nakad ki entry radd ki.", "नकद की एंट्री रद्द की।")
        if entry.get("added_cash_id"):
            return Reply("Nakad ki entry pehle hi radd hai.", "नकद की एंट्री पहले ही रद्द है।",
                         "warn", status="failed")
        undo_id = reverse_cash(ctx.db, ctx.shop_id, entry["id"], ctx.now())
        if undo_id:
            original = ctx.db.one("SELECT kind FROM drawer_entries WHERE shop_id = ? AND id = ?",
                                  (ctx.shop_id, entry["id"]))
            if original["kind"] == "count":
                ctx.shop.emit("drawer_count_reversed", entry_id=undo_id, reverses_id=entry["id"])
            return Reply("Galle ki entry hata di.", "गल्ले की एंट्री हटा दी।")
        return super().undo(ctx, entry)

    def seed(self, ctx, t0):
        register_cash(ctx.db, ctx.shop_id, day_start(t0), "opening", 50000)
        register_cash(ctx.db, ctx.shop_id, t0, "payout", 20000, "Doodh wale ko")

    def state(self, ctx):
        at = ctx.now()
        report = drawer_report(ctx.db, ctx.shop_id, at)
        estimate = sales_estimate(ctx.db, ctx.shop_id, at, drawer=report)
        day = day_start(at).date()
        record = close_today.latest_close(ctx.db, ctx.shop_id, day.isoformat())
        yesterday = close_today.latest_close(ctx.db, ctx.shop_id, (day - timedelta(days=1)).isoformat())
        closing = {"day": day.isoformat(), "draft": None, "record": None, "updated_evidence": None,
                   "yesterday_draft": yesterday["id"] if yesterday and yesterday["kind"] == "draft" else None,
                   "yesterday": close_card(ctx, yesterday) if yesterday and yesterday["kind"] != "draft" else None}
        if closing["yesterday"]:
            closing["yesterday"]["update"] = close_update(ctx, closing["yesterday"], at)
        live_close = None
        if record and record["kind"] == "draft":
            action = record["evidence"]["action"]
            value = close_evidence(ctx, day.isoformat(), at, action["rows"], action.get("cash_checked", ()),
                                   shortfall=action.get("shortfall"))
            closing["draft"] = {"id": record["id"], "evidence": value, "estimate": close_estimate(value)}
        elif record:
            closing["record"] = close_card(ctx, record)
            update = close_update(ctx, closing["record"], at)
            live_close = closing["record"]["evidence"]
            if update:
                closing["record"]["update"] = update
                closing["updated_evidence"] = update["evidence"]
                live_close = update["evidence"]
        return {**report, "sales_estimate": estimate, "today": today_summary(ctx, at, report, estimate, close=live_close),
                "close_today": closing, "pending_balances": pending_balances(ctx)}


FEATURE = GallaFeature()
