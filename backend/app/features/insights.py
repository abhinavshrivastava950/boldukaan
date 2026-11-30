"""Daily trading summary, bill trace, and khata extras."""

from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

from .. import fmt
from ..db import IST, iso
from ..lang.lexicon import UNIT_KEYS
from ..lang.normalize import tokenize
from ..lang.numbers import word_value
from ..services import InvalidRecord, credit
from . import Feature
from .close_today import latest_close
from .expenses import expense_entries, has_phrase, spoken_amount
from .galla import (
    close_card, close_message, close_update, count_message, credit_given, day_start, drawer_report, estimate_message,
    repayments, sale_payments, sales_estimate,
)
from .upi import upi_totals


DEFAULT_LIMIT_PAISE = 200000
SCHEMA = """
CREATE TABLE IF NOT EXISTS khata_settings (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    customer_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('limit', 'phone')),
    previous_value TEXT,
    value TEXT,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, customer_id) REFERENCES customers(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES khata_settings(shop_id, id)
);
CREATE INDEX IF NOT EXISTS khata_settings_customer ON khata_settings(shop_id, customer_id, kind, id);
"""


def phone_number(text):
    """Read Indian mobile digits in one block, pairs, or individual digits."""
    text = text.strip().rstrip(".।?!")
    if re.fullmatch(r"\+?\d+(?:[ -]+\d+)*", text):
        digits = "".join(str(unicodedata.decimal(char)) for char in text if char.isdecimal())
    else:
        groups = []
        for token in tokenize(text):
            if token.is_number:
                if not token.roman.isdecimal():
                    return None
                groups.append(token.roman)
                continue
            value = 0 if token.roman in {"zero", "shunya", "shoony", "shoonya"} else word_value(token)
            if value is None or value not in range(10):
                return None
            groups.append(str(int(value)))
        digits = "".join(groups)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits if re.fullmatch(r"[6-9][0-9]{9}", digits) else None


def credit_projection(limit_paise, balance_paise, amount_paise):
    limit = DEFAULT_LIMIT_PAISE if limit_paise is None else limit_paise
    projected = balance_paise + amount_paise
    return (limit, projected) if projected > limit else None


SETTING_COLUMNS = {"limit": "credit_limit_paise", "phone": "phone"}


def change_setting(db, shop_id, customer_id, at, kind, value):
    """Append the change and keep the core customer profile in sync."""
    column = SETTING_COLUMNS.get(kind)
    if not column or (kind == "limit" and (type(value) is not int or not 0 <= value <= 2**63 - 1)):
        raise ValueError("Enter a valid limit or phone number")
    if kind == "phone":
        value = phone_number(value) if isinstance(value, str) else None
        if not value:
            raise ValueError("Enter one Indian mobile number")
    with db.transaction():
        customer = db.one(f"SELECT {column} FROM customers WHERE shop_id = ? AND id = ?",
                          (shop_id, customer_id))
        if customer is None:
            raise ValueError("Customer not found")
        entry_id = db.run("""INSERT INTO khata_settings
            (shop_id, customer_id, kind, previous_value, value, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
            (shop_id, customer_id, kind, customer[column], value, iso(at)))
        db.run(f"UPDATE customers SET {column} = ? WHERE shop_id = ? AND id = ?",
               (value, shop_id, customer_id))
    return entry_id


def reverse_setting(db, shop_id, entry_id, at):
    with db.transaction():
        entry = db.one("""SELECT e.* FROM khata_settings e
            WHERE e.shop_id = ? AND e.id = ? AND e.reverses_id IS NULL AND e.created_at <= ?
            AND NOT EXISTS (SELECT 1 FROM khata_settings r WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id)
            AND NOT EXISTS (SELECT 1 FROM khata_settings n WHERE n.shop_id = e.shop_id
                AND n.customer_id = e.customer_id AND n.kind = e.kind AND n.id > e.id
                AND n.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM khata_settings r
                    WHERE r.shop_id = n.shop_id AND r.reverses_id = n.id))""", (shop_id, entry_id, iso(at)))
        if not entry:
            return None
        reversal = db.run("""INSERT INTO khata_settings
            (shop_id, customer_id, kind, previous_value, value, created_at, reverses_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", (shop_id, entry["customer_id"], entry["kind"],
                                                entry["value"], entry["previous_value"], iso(at), entry_id))
        column = SETTING_COLUMNS[entry["kind"]]
        db.run(f"UPDATE customers SET {column} = ? WHERE shop_id = ? AND id = ?",
               (entry["previous_value"], shop_id, entry["customer_id"]))
    return reversal


def _bills_during(db, shop_id, start, end):
    return db.q("""SELECT * FROM bills WHERE shop_id = ? AND created_at BETWEEN ? AND ?
        AND (status = 'closed' OR voided_at > ?) ORDER BY created_at DESC, id DESC""",
        (shop_id, iso(start), iso(end), iso(end)))


def day_summary(db, shop_id, at):
    start = day_start(at)
    bills = _bills_during(db, shop_id, start, at)
    sales = dict.fromkeys(("cash", "upi", "udhaar"), 0)
    for payment in sale_payments(db, shop_id, start, at):
        sales[payment["mode"]] += payment["amount_paise"]

    lines = db.q("""SELECT p.id, p.name, p.name_hi, p.unit,
        CASE WHEN i.quantity_known THEN p.cost_paise END AS cost_paise,
        CASE WHEN i.quantity_known THEN i.qty ELSE 0 END AS qty, i.line_paise
        FROM bills b JOIN bill_items i ON i.bill_id = b.id AND i.shop_id = b.shop_id
        JOIN products p ON p.id = i.product_id AND p.shop_id = b.shop_id
        WHERE b.shop_id = ? AND b.created_at BETWEEN ? AND ?
        AND (b.status = 'closed' OR b.voided_at > ?)""", (shop_id, iso(start), iso(at), iso(at)))
    items = {}
    missing_costs = set()
    gross_profit = Decimal(0)
    for line in lines:
        item = items.setdefault(line["id"], {"id": line["id"], "name": line["name"],
                                "name_hi": line["name_hi"], "unit": line["unit"], "qty": Decimal(0),
                                "sales_paise": 0})
        qty = Decimal(str(line["qty"]))
        item["qty"] += qty
        item["sales_paise"] += line["line_paise"]
        if line["cost_paise"] is None:
            missing_costs.add(line["id"])
        else:
            gross_profit += line["line_paise"] - qty * line["cost_paise"]
    top = sorted(items.values(), key=lambda item: (-item["sales_paise"], item["name"], item["id"]))[:3]
    expenses = expense_entries(db, shop_id, start, at)
    expense_total = sum(entry["amount_paise"] for entry in expenses)
    gross_profit_paise = (int(gross_profit.quantize(Decimal(1), rounding=ROUND_HALF_UP))
                          if lines and not missing_costs else None)
    low_stock = [dict(row) for row in db.q("""SELECT id, name, name_hi, unit, stock, reorder_level
        FROM products WHERE shop_id = ? AND archived = 0 AND stock <= reorder_level ORDER BY name, id""", (shop_id,))]
    drawer = drawer_report(db, shop_id, at)
    return {"start": iso(start), "end": iso(at), "sales_paise": sales,
            "total_sales_paise": sum(bill["total_paise"] for bill in bills), "bill_count": len(bills),
            "bill_ids": [bill["id"] for bill in bills],
            "udhaar_given_paise": credit_given(db, shop_id, start, at),
            "collected_paise": sum(row["amount_paise"] for row in repayments(db, shop_id, start, at)),
            "expenses_paise": expense_total, "expenses": expenses,
            "gross_profit_paise": gross_profit_paise,
            "net_profit_paise": None if gross_profit_paise is None else gross_profit_paise - expense_total,
            "missing_cost_product_ids": sorted(missing_costs), "low_stock": low_stock,
            "top_items": [{**item, "qty": float(item["qty"])} for item in top],
            "drawer": drawer, "sales_estimate": sales_estimate(db, shop_id, at, drawer=drawer)}


def weekly_sales(db, shop_id, at):
    start = day_start(at) - timedelta(days=6)
    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        end = min(at, day + timedelta(days=1, seconds=-1))
        estimate = sales_estimate(db, shop_id, end, classified_at=at)
        payments = sale_payments(db, shop_id, day, end)
        days.append({"date": day.date().isoformat(), "sales_estimate": estimate,
                     "billed_paise": sum(part["amount_paise"] for part in payments),
                     "billed_cash_paise": sum(part["amount_paise"] for part in payments if part["mode"] == "cash"),
                     "bill_count": len({part["bill_id"] for part in payments if part["bill_id"] is not None}),
                     "udhaar_given_paise": credit_given(db, shop_id, day, end),
                     "collected_paise": sum(row["amount_paise"] for row in repayments(db, shop_id, day, end))})
    known = [day["sales_estimate"]["total_paise"] for day in days
             if day["sales_estimate"]["total_paise"] is not None]
    return {"start": iso(start), "end": iso(at), "days": days, "closed_days": len(known),
            "estimated_total_paise": sum(known) if known else None}


def bill_by_total(db, shop_id, day, at, total_paise):
    start = day_start(day)
    end = min(at, start + timedelta(days=1, seconds=-1))
    return [dict(row) for row in db.q("""SELECT id, created_at, status, total_paise FROM bills
        WHERE shop_id = ? AND created_at BETWEEN ? AND ? AND total_paise = ?
        ORDER BY created_at DESC, id DESC""", (shop_id, iso(start), iso(end), total_paise))]


def latest_bill_id(db, shop_id, customer_id):
    row = db.one("""SELECT id FROM bills WHERE shop_id = ? AND customer_id = ?
        ORDER BY created_at DESC, id DESC LIMIT 1""", (shop_id, customer_id))
    return row["id"] if row else None


def bill_trace(db, shop_id, bill_id):
    bill = db.one("""SELECT b.*, c.name AS customer_name, c.name_hi AS customer_name_hi FROM bills b
        LEFT JOIN customers c ON c.id = b.customer_id AND c.shop_id = b.shop_id
        WHERE b.shop_id = ? AND b.id = ?""", (shop_id, bill_id))
    if bill is None:
        return None
    lines = db.q("""SELECT i.*, p.name, p.name_hi, p.unit FROM bill_items i
        JOIN products p ON p.id = i.product_id AND p.shop_id = i.shop_id
        WHERE i.shop_id = ? AND i.bill_id = ? ORDER BY i.id""",
        (shop_id, bill_id))
    ledger = db.q("""SELECT e.* FROM ledger e WHERE e.shop_id = ? AND
        (e.bill_id = ? OR e.reverses_id IN (SELECT id FROM ledger WHERE shop_id = ? AND bill_id = ?))
        ORDER BY e.created_at, e.id""", (shop_id, bill_id, shop_id, bill_id))
    stock = db.q("""SELECT s.*, p.name, p.unit FROM stock_movements s
        JOIN products p ON p.id = s.product_id AND p.shop_id = s.shop_id
        WHERE s.shop_id = ? AND s.ref_type = 'bill' AND s.ref_id = ? ORDER BY s.created_at, s.id""",
        (shop_id, bill_id))
    payments = db.q("SELECT * FROM bill_payments WHERE shop_id = ? AND bill_id = ? ORDER BY mode", (shop_id, bill_id))
    return {"bill": dict(bill), "lines": list(map(dict, lines)), "payments": list(map(dict, payments)),
            "ledger": list(map(dict, ledger)), "stock": list(map(dict, stock))}


def aged_dues(db, shop_id, at):
    entries = db.q("""SELECT e.customer_id, e.delta_paise, e.created_at, c.name, c.name_hi FROM ledger e
        JOIN customers c ON c.id = e.customer_id AND c.shop_id = e.shop_id
        WHERE e.shop_id = ? AND e.created_at <= ? AND e.type IN ('credit', 'payment')
        AND NOT EXISTS (SELECT 1 FROM ledger r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.customer_id, e.created_at, e.id""", (shop_id, iso(at), iso(at)))
    customers = {}
    for entry in entries:
        account = customers.setdefault(entry["customer_id"], {
            "customer_id": entry["customer_id"], "name": entry["name"], "name_hi": entry["name_hi"],
            "credits": deque(), "advance": 0,
        })
        amount = entry["delta_paise"]
        if amount > 0:
            applied = min(account["advance"], amount)
            account["advance"] -= applied
            if amount > applied:
                account["credits"].append([entry["created_at"], amount - applied])
        else:
            remaining = -amount
            while remaining and account["credits"]:
                credit = account["credits"][0]
                applied = min(credit[1], remaining)
                credit[1] -= applied
                remaining -= applied
                if credit[1] == 0:
                    account["credits"].popleft()
            account["advance"] += remaining
    today = at.astimezone(IST).date()
    due = []
    for account in customers.values():
        credits = account.pop("credits")
        account.pop("advance")
        if not credits:
            continue
        buckets = dict.fromkeys(("0_30", "31_60", "61_plus"), 0)
        oldest_days = 0
        for created_at, amount in credits:
            age = (today - datetime.fromisoformat(created_at).astimezone(IST).date()).days
            oldest_days = max(oldest_days, age)
            bucket = "0_30" if age <= 30 else "31_60" if age <= 60 else "61_plus"
            buckets[bucket] += amount
        due.append({**account, "buckets_paise": buckets, "total_paise": sum(buckets.values()), "oldest_days": oldest_days})
    return sorted(due, key=lambda row: (-row["total_paise"], row["name"], row["customer_id"]))


_NUMBER_MARKER = re.compile(r"\b(?:phone\s+number|number|phone)\b|न[ंम्]बर|फ़ोन|फोन", re.IGNORECASE)
_PHONE_END = re.compile(r"\s+(?:kar do|likh do|save karo|कर दो|लिख दो)\s*$", re.IGNORECASE)
_YESTERDAY_SUMMARY = tuple(token.key for token in tokenize("kal ka hisaab"))


def parse_insight(text, tokens):
    if any(has_phrase(tokens, phrase) for phrase in ("maaf kar do", "maaf karo", "माफ़ कर दो", "माफ़ करो")):
        if any(has_phrase(tokens, marker) for marker in ("ka", "ki", "ke", "khata", "udhaar")):
            return {"op": "write_off", "amount_paise": spoken_amount(tokens)}
    if any(has_phrase(tokens, phrase) for phrase in ("hafte ka hisaab", "is hafte kitna bika", "pichhle saat din ki bikri", "हफ़्ते का हिसाब")):
        return {"op": "week"}
    if any(has_phrase(tokens, phrase) for phrase in ("aaj ki bikri kitni hui", "आज की बिक्री कितनी हुई")):
        return {"op": "sales"}
    if any(has_phrase(tokens, phrase) for phrase in ("aaj ka hisaab", "din ka hisaab", "aaj ka poora hisaab")):
        return {"op": "day"}
    if tuple(token.key for token in tokens if not token.sep) == _YESTERDAY_SUMMARY:
        return {"op": "day", "yesterday": True}
    if any(has_phrase(tokens, phrase) for phrase in ("kisse paise lene hain", "kis se paise lene hai",
                                                    "kisko kitna dena hai", "kisse kitna lena hai")):
        return {"op": "dues"}
    if any(has_phrase(tokens, phrase) for phrase in ("aakhiri sale", "aakhri sale", "last sale", "आखिरी सेल", "आख़िरी बिक्री")):
        return {"op": "latest"}
    if (any(has_phrase(tokens, phrase) for phrase in ("bill number", "bill no", "बिल नंबर"))
            and any(has_phrase(tokens, word) for word in ("dikhao", "दिखाओ", "show"))):
        amount = spoken_amount(tokens)
        return {"op": "bill", "id": amount // 100 if amount and amount % 100 == 0 else None}
    if has_phrase(tokens, "bill") and any(has_phrase(tokens, phrase) for phrase in ("kal ka", "aaj ka")):
        return {"op": "total", "total_paise": spoken_amount(tokens), "yesterday": has_phrase(tokens, "kal ka")}
    if any(has_phrase(tokens, phrase) for phrase in ("ki limit", "ka limit", "credit limit")):
        if any(token.key in UNIT_KEYS for token in tokens):
            return None
        return {"op": "limit", "value": spoken_amount(tokens)}
    phone = _NUMBER_MARKER.search(text)
    if phone and phone.start() > 0 and any(has_phrase(tokens, word) for word in ("ka", "ki", "का", "की")):
        number = _PHONE_END.sub("", text[phone.end():])
        return {"op": "phone", "value": phone_number(number)}
    return None


def summary_message(report, at):
    hour = at.hour % 12 or 12
    clock = f"{hour}:{at.minute:02d}" if at.minute else str(hour)
    if at.hour < 5:
        part, part_hi = "raat", "रात"
    elif at.hour < 12:
        part, part_hi = "subah", "सुबह"
    elif at.hour < 17:
        part, part_hi = "dopahar", "दोपहर"
    elif at.hour < 21:
        part, part_hi = "shaam", "शाम"
    else:
        part, part_hi = "raat", "रात"
    estimate = report["sales_estimate"]
    gross_upi = report.get("upi_received_paise")
    yesterday = report.get("yesterday")
    lead, lead_hi = ("Kal ka hisaab", "कल का हिसाब") if yesterday else (
        f"Aaj {part} {clock} baje tak", f"आज {part_hi} {clock} बजे तक")
    if saved := report.get("saved_close"):
        evidence = saved["update"]["evidence"] if "update" in saved else saved["evidence"]
        text, say = close_message(evidence)
        if yesterday:
            text, say = f"{lead}. {text}", f"{lead_hi}। {say}"
        return (f"{text} Nakad {fmt.money(evidence['cash_paise'])}, UPI {fmt.money(gross_upi)}.",
                f"{say} नकद {fmt.money_say(evidence['cash_paise'])}, यूपीआई {fmt.money_say(gross_upi)}।")
    has_estimate = estimate["total_paise"] is not None
    if not report["bill_count"] and not has_estimate:
        text, say = estimate_message(estimate)
        upi = estimate["upi_paise"] if gross_upi is None else gross_upi
        return (f"{lead}. {text} UPI aaye {fmt.money(upi)}, "
                f"jama {fmt.money(report['collected_paise'])}, kharcha {fmt.money(report['expenses_paise'])}.",
                f"{lead_hi}। {say} यूपीआई आए {fmt.money_say(upi)}, "
                f"जमा {fmt.money_say(report['collected_paise'])}, खर्च {fmt.money_say(report['expenses_paise'])}।")
    separator, separator_hi = (". ", "। ") if yesterday else (" ", " ")
    text = f"{lead}{separator}{report['bill_count']} bill."
    say = f"{lead_hi}{separator_hi}{report['bill_count']} बिल।"
    if has_estimate:
        total, cash, upi = (estimate[key] for key in ("total_paise", "cash_paise", "upi_paise"))
        text += f" Andaazi bikri {fmt.money(total)}."
        say += f" अंदाज़ी बिक्री {fmt.money_say(total)}।"
    else:
        cash, upi = report["sales_paise"]["cash"], report["sales_paise"]["upi"]
    if gross_upi is not None:
        upi = gross_upi
    udhaar = report["udhaar_given_paise"]
    text += (f" Nakad {fmt.money(cash)}, UPI {fmt.money(upi)}. Udhaar diya {fmt.money(udhaar)}, "
             f"jama {fmt.money(report['collected_paise'])}, kharcha {fmt.money(report['expenses_paise'])}.")
    say += (f" नकद {fmt.money_say(cash)}, यूपीआई {fmt.money_say(upi)}। उधार दिया {fmt.money_say(udhaar)}, "
            f"जमा {fmt.money_say(report['collected_paise'])}, खर्च {fmt.money_say(report['expenses_paise'])}।")
    if not report["bill_count"]:
        return text, say
    profit = report["gross_profit_paise"]
    if profit is not None:
        text += f" Andaazi munafa {fmt.money(profit)}."
        say += f" अंदाज़ी मुनाफ़ा {fmt.money_say(profit)}।"
    if report["top_items"]:
        text += f" Sabse zyada bike {fmt.join_en([item['name'] for item in report['top_items']])}."
        say += f" सबसे ज़्यादा बिके {fmt.join_hi([item['name_hi'] for item in report['top_items']])}।"
    text += f" {len(report['low_stock'])} cheezein kam."
    say += f" {len(report['low_stock'])} चीज़ें कम।"
    drawer = report["drawer"]
    if drawer["latest_count"]:
        result, result_hi = count_message(drawer["latest_count"]["difference_paise"])
        return f"{text} Galle ki aakhiri ginti. {result}", f"{say} गल्ले की आख़िरी गिनती। {result_hi}"
    return f"{text} Galla ginna baaki.", f"{say} गल्ला गिनना बाकी।"


class InsightsFeature(Feature):
    name = "insights"
    schema = SCHEMA
    priority = 85

    def detect(self, u):
        data = parse_insight(u.text, u.tokens)
        if data is None:
            return None
        if data["op"] == "limit" and not u.core.customer:
            for i, word in enumerate(u.words):
                if word.key == "limit":
                    break
                if u.m.product_at(u.words, i, allow_verbish=True, fuzzy=False):
                    return None
        return replace(u.core, intent=f"insights.{data['op']}", confidence=1, extra={**data, "strong": True})

    def handle(self, ctx, p):
        from ..engine import Reply

        at = ctx.now()
        action = {"feature": self.name, **{key: value for key, value in p.extra.items() if key != "strong"}}
        op = action["op"]
        if op == "write_off":
            if not p.customer or not p.customer.ids:
                return Reply("Jis khate se udhaar maaf karna hai, uska poora naam boliye.",
                             "जिस खाते से उधार माफ़ करना है, उसका पूरा नाम बोलिए।", "ask", status="asked")
            if not action["amount_paise"]:
                return Reply("Kitne rupaye maaf karne hain? Naam aur rakam boliye.",
                             "कितने रुपये माफ़ करने हैं? नाम और रकम बोलिए।", "ask", status="asked")
            return ctx.shop.resolve_customer(p, {**action, "op": "review_write_off"}, confirm=False)
        if op in ("day", "sales"):
            yesterday = action.get("yesterday", False)
            end = day_start(at) - timedelta(seconds=1) if yesterday else at
            start = day_start(end)
            report = day_summary(ctx.db, ctx.shop_id, end)
            if yesterday:
                report["yesterday"] = True
                report["upi_received_paise"] = upi_totals(ctx, start, end, classified_at=at)["received_paise"]
            else:
                report["upi_received_paise"] = ctx.shop.today().get("upi_received_paise", report["sales_paise"]["upi"])
            record = latest_close(ctx.db, ctx.shop_id, start.date().isoformat())
            if record and record["kind"] != "draft":
                saved = close_card(ctx, record)
                if update := close_update(ctx, saved, at):
                    saved["update"] = update
                report["saved_close"] = saved
            estimate = report["sales_estimate"]
            text, say = (estimate_message(estimate) if op == "sales" and not report.get("saved_close")
                         and estimate["total_paise"] is not None
                         else summary_message(report, end))
            return Reply(text, say, card={"type": "insights.day", **report})
        if op == "week":
            report = weekly_sales(ctx.db, ctx.shop_id, at)
            count, total = report["closed_days"], report["estimated_total_paise"]
            if count:
                text = f"Pichhle 7 din mein {count} din ki andaazi bikri {fmt.money(total)}."
                say = f"पिछले 7 दिन में {count} दिन की अंदाज़ी बिक्री {fmt.money_say(total)}।"
            else:
                billed = sum(day["billed_paise"] for day in report["days"])
                text = f"Pichhle 7 din ke billon ki bikri {fmt.money(billed)}."
                say = f"पिछले 7 दिन के बिलों की बिक्री {fmt.money_say(billed)}।"
            return Reply(text, say, card={"type": "insights.week", **report})
        if op == "dues":
            rows = aged_dues(ctx.db, ctx.shop_id, at)[:5]
            names = [f"{row['name']} {fmt.money(row['total_paise'])}, sabse purana {row['oldest_days']} din" for row in rows]
            names_hi = [f"{row['name_hi']} {fmt.money_say(row['total_paise'])}, सबसे पुराना {row['oldest_days']} दिन" for row in rows]
            return Reply(f"Lene hain {fmt.join_en(names)}." if rows else "Kisi se paise nahi lene.",
                         f"लेने हैं {fmt.join_hi(names_hi)}।" if rows else "किसी से पैसे नहीं लेने।",
                         card={"type": "insights.dues", "as_of": iso(at), "customers": rows})
        if op == "bill":
            if not action["id"]:
                return ctx.shop.ask(self.name, "bill", "Bill ka number boliye.", "बिल का नंबर बोलिए।", action)
            return self._trace(ctx, action["id"])
        if op == "total":
            if action["total_paise"] is None:
                return ctx.shop.ask(self.name, "total", "Bill kitne rupaye ka tha?", "बिल कितने रुपये का था?", action)
            return self._by_total(ctx, action, at)
        return self._for_customer(ctx, p, action)

    def _for_customer(self, ctx, p, action):
        if not p.customer or not p.customer.ids:
            return ctx.shop.ask(self.name, "customer", "Kis grahak ka? Naam boliye.",
                                "किस ग्राहक का? नाम बोलिए।", action)
        op = action["op"]
        if op == "latest":
            return ctx.shop.resolve_customer(p, action, confirm=False)
        if action["value"] is None:
            prompt = (("Nayi limit kitne rupaye ki?", "नई लिमिट कितने रुपये की?") if op == "limit" else
                      ("Das ankon ka mobile number boliye.", "दस अंकों का मोबाइल नंबर बोलिए।"))
            return ctx.shop.ask(self.name, op, *prompt, {**action, "customer_ids": p.customer.ids})
        if op == "limit":
            text = f"Limit {fmt.money(action['value'])} karun?"
            say = f"लिमिट {fmt.money_say(action['value'])} करूँ?"
        else:
            value = action["value"]
            pairs = " ".join(value[i:i + 2] for i in range(0, len(value), 2))
            groups = ", ".join(" ".join(value[i:i + 2]) for i in range(0, len(value), 2))
            text = f"Number {pairs} likhun?"
            say = f"नंबर {groups} लिखूँ?"
        return ctx.shop.resolve_customer(p, {**action, "text": text, "say": say})

    def _by_total(self, ctx, action, at):
        from ..engine import Reply

        day = at - timedelta(days=int(action["yesterday"]))
        bills = bill_by_total(ctx.db, ctx.shop_id, day, at, action["total_paise"])
        if len(bills) == 1:
            return self._trace(ctx, bills[0]["id"])
        if not bills:
            return Reply("Us rakam ka bill nahi mila.", "उस रक़म का बिल नहीं मिला।", "warn", status="failed")
        options = [{"label": f"Bill {bill['id']} · {bill['created_at'][11:16]}", "send": f"bill number {bill['id']} dikhao"}
                   for bill in bills]
        return ctx.shop.ask(self.name, "bill_choice", "Is rakam ke kai bill hain. Kaunsa bill?",
                            "इस रक़म के कई बिल हैं। कौन सा बिल?", {"ids": [bill["id"] for bill in bills]}, options)

    def _trace(self, ctx, bill_id):
        from ..engine import Reply

        trace = bill_trace(ctx.db, ctx.shop_id, bill_id) if bill_id else None
        if trace is None:
            return Reply("Bill nahi mila.", "बिल नहीं मिला।", "warn", status="failed")
        bill = trace["bill"]
        text = f"Bill {bill_id}, {fmt.money(bill['total_paise'])}."
        say = f"बिल {bill_id}, {fmt.money_say(bill['total_paise'])}।"
        if bill["status"] == "void":
            text += " Bill radd hai."
            say += " बिल रद्द है।"
        return Reply(text, say, card={"type": "insights.bill", **trace})

    def answer(self, ctx, pending, p):
        from ..lang.parse import CustomerRef

        if "." in p.intent and not p.intent.startswith("insights.bill"):
            return None
        field = pending["feature_kind"]
        action = pending["data"].copy()
        if field == "customer":
            if p.customer or p.intent in ("unknown", "name", "confirm"):
                return self._for_customer(ctx, p, action)
            return None
        if field in ("phone", "limit"):
            action["value"] = (phone_number(p.heard) if field == "phone"
                               else spoken_amount(tokenize(p.heard), standalone=True))
            if action["value"] is None and p.intent not in ("unknown", "confirm", "choose"):
                return None
            ids = action.pop("customer_ids")
            return self._for_customer(ctx, replace(p, customer=CustomerRef(ids, "", ""), new_name=None), action)
        amount = spoken_amount(tokenize(p.heard), standalone=not p.intent.startswith("insights.bill"))
        if field == "total":
            if amount is not None:
                return self._by_total(ctx, {**action, "total_paise": amount}, ctx.now())
            return ctx.shop.ask(self.name, field, "Bill kitne rupaye ka tha?", "बिल कितने रुपये का था?", action)
        bill_id = amount // 100 if amount and amount % 100 == 0 else None
        if bill_id and (field == "bill" or bill_id in action["ids"]):
            return self._trace(ctx, bill_id)
        return ctx.shop.ask(self.name, field, "Bill ka number boliye.", "बिल का नंबर बोलिए।", action,
                            pending["options"])

    def confirmed(self, ctx, action):
        from ..engine import Reply

        cid, op = action["customer_id"], action["op"]
        if op in ("review_write_off", "write_off"):
            amount = action["amount_paise"]
            current = ctx.shop.customer(cid)
            balance = ctx.shop.balance(cid)
            if amount > balance:
                return Reply(f"{current['name']} ka sirf {fmt.money(max(balance, 0))} udhaar baaki hai.",
                             f"{current['name_hi']} का सिर्फ़ {fmt.money_say(max(balance, 0))} उधार बाकी है।",
                             "warn", status="failed")
            if op == "review_write_off":
                return ctx.shop.confirm(dict(action, op="write_off"),
                                        f"{current['name']} ke khaate se {fmt.money(amount)} maaf karun?",
                                        f"{current['name_hi']} के खाते से {fmt.money_say(amount)} माफ़ करूँ?")
            try:
                entry_id = credit.write_off(ctx, cid, amount)
            except InvalidRecord:
                return Reply("Udhaar badal gaya. Dobara boliye.", "उधार बदल गया। दोबारा बोलिए।", "warn", status="failed")
            ctx.shop.push_undo({"feature": self.name, "label": "Udhaar maaf", "write_off_id": entry_id})
            return Reply(f"{fmt.money(amount)} udhaar maaf kiya.", f"{fmt.money_say(amount)} उधार माफ़ किया।",
                         highlight={"type": "customer", "id": cid})
        if op == "latest":
            return self._trace(ctx, latest_bill_id(ctx.db, ctx.shop_id, cid))
        entry_id = change_setting(ctx.db, ctx.shop_id, cid, ctx.now(), op, action["value"])
        label, label_hi = ("Limit", "लिमिट") if op == "limit" else ("Number", "नंबर")
        ctx.shop.push_undo({"feature": self.name, "label": label, "id": entry_id})
        return Reply(f"{label} likh diya.", f"{label_hi} लिख दिया।", highlight={"type": "customer", "id": cid})

    def undo(self, ctx, entry):
        from ..engine import Reply

        if entry.get("write_off_id"):
            if credit.reverse(ctx, entry["write_off_id"], "Udhaar maafi radd"):
                return Reply("Maaf kiya udhaar wapas jod diya.", "माफ़ किया उधार वापस जोड़ दिया।")
            return super().undo(ctx, entry)
        if reverse_setting(ctx.db, ctx.shop_id, entry["id"], ctx.now()):
            return Reply("Pehli jaankari wapas aa gayi.", "पहली जानकारी वापस आ गई।")
        return super().undo(ctx, entry)

    def confirm_notes(self, ctx, action):
        cid = action.get("customer_id")
        customer = ctx.shop.customer(cid) if cid is not None else {}
        projection = credit_projection(customer.get("credit_limit_paise"),
                                       ctx.shop.balance(cid) if cid is not None else 0, action["amount_paise"])
        if not projection:
            return []
        limit, projected = projection
        name = customer.get("name") or action.get("new_name", "Grahak")
        name_hi = customer.get("name_hi") or action.get("new_name_hi", "ग्राहक")
        return [(f"{name} ki limit {fmt.money(limit)} hai, {fmt.money(projected)} ho jayega. Phir bhi likhun?",
                 f"{name_hi} की लिमिट {fmt.money_say(limit)} है, {fmt.money_say(projected)} हो जाएगा। फिर भी लिखूँ?")]


FEATURE = InsightsFeature()
