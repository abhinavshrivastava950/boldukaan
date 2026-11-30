"""Staff attendance, salary and cash advances."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from .. import fmt
from ..db import iso
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse, pretty_name
from . import Ctx, Feature, Utterance
from .expenses import spoken_amount


SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    name_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, name_key)
);
CREATE TABLE IF NOT EXISTS staff_entries (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    staff_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('attendance', 'advance', 'salary')),
    work_date TEXT,
    status TEXT CHECK (status IS NULL OR status IN ('present', 'leave')),
    amount_paise INTEGER,
    drawer_entry_id INTEGER,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, staff_id) REFERENCES staff(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES staff_entries(shop_id, id)
);
CREATE INDEX IF NOT EXISTS staff_entries_month ON staff_entries(shop_id, staff_id, kind, created_at);
CREATE INDEX IF NOT EXISTS staff_entries_day ON staff_entries(shop_id, staff_id, work_date, id);
"""

_PRESENT = (
    ("aaj", "aaya"), ("aaj", "aayi"), ("aaj", "hazir"), ("aaj", "haazir"),
    ("came", "today"), ("came", "to", "work", "today"), ("present", "today"),
    ("was", "present", "today"), ("duty", "par", "aaya"), ("duty", "par", "aayi"),
)
_LEAVE = (
    ("aaj", "chhutti", "pe", "hai"), ("aaj", "chhutti", "par", "hai"),
    ("aaj", "chhutti"), ("aaj", "chutti", "pe", "hai"), ("aaj", "chutti", "par", "hai"),
    ("is", "off", "today"), ("off", "today"), ("took", "leave", "today"),
    ("on", "leave", "today"), ("is", "on", "leave", "today"),
)
_SALARY = {pkey(word) for word in ("salary", "pagaar", "pagar", "tankhwa", "tankhah", "tanakva", "wage")}
_ADVANCE = {pkey(word) for word in ("advance", "advaans", "edvans", "peshgi")}
_SUMMARY = (("ka", "hisaab"), ("ki", "hisaab"), ("ka", "hisab"), ("salary", "details"),
            ("payroll",), ("account",), ("hisab",))
_TRAIL = {pkey(word) for word in ("ka", "ki", "ke", "ko", "ne", "s", "aaj", "monthly")}
_LEADING = {pkey(word) for word in ("set", "give", "gave", "pay", "paid", "mark", "show", "check", "record")}
_FILLER = {pkey(word) for word in ("as", "an", "a", "of", "advance", "monthly", "salary")}
_GENERIC_NAMES = {pkey(word) for word in ("aaj", "din", "galle", "galla", "kal", "today", "day", "khata", "khaate", "khate", "hafte", "hafte", "week")}


def _keys(words):
    return tuple(word.key for word in words)


def _find(words, phrases):
    keys = _keys(words)
    for phrase in phrases:
        size = len(phrase)
        for start in range(len(keys) - size + 1):
            if keys[start:start + size] == tuple(pkey(word) for word in phrase):
                return start, start + size
    return None


def _name(words):
    words = list(words)
    while words and words[0].key in _LEADING:
        words.pop(0)
    while words and (words[0].key in _FILLER or words[-1].key in _TRAIL | _FILLER):
        if words and words[0].key in _FILLER:
            words.pop(0)
        if words and words[-1].key in _TRAIL | _FILLER:
            words.pop()
    if not words:
        return None
    name = pretty_name(words).strip()
    raw = " ".join(word.raw for word in words).strip()
    key = " ".join(word.key for word in words)
    if not name or len(name) > 80:
        return None
    return {"name": name, "name_hi": raw or name, "name_key": key}


def _amount_start(tokens):
    for index, token in enumerate(tokens):
        if read_number(tokens, index):
            return index
    return len(tokens)


def _active(ctx: Ctx, staff_id: int, kind: str, *, start: str | None = None, end: str | None = None):
    sql = """SELECT e.* FROM staff_entries e
        WHERE e.shop_id = ? AND e.staff_id = ? AND e.kind = ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM staff_entries r WHERE r.shop_id = e.shop_id
            AND r.reverses_id = e.id AND r.created_at <= ?)"""
    now = iso(ctx.now())
    args = [ctx.shop_id, staff_id, kind, now]
    if start is not None:
        sql += " AND e.created_at >= ?"
        args.append(start)
    if end is not None:
        sql += " AND e.created_at <= ?"
        args.append(end)
    sql += " ORDER BY e.created_at, e.id"
    return [dict(row) for row in ctx.db.q(sql, tuple(args))]


def _summary(ctx: Ctx, person: dict) -> dict:
    at = ctx.now()
    month_start = at.date().replace(day=1).isoformat()
    present = {}
    for row in _active(ctx, person["id"], "attendance", start=month_start):
        if row["work_date"]:
            present[row["work_date"]] = row["status"]
    advances = _active(ctx, person["id"], "advance", start=month_start)
    salary_rows = _active(ctx, person["id"], "salary")
    salary = salary_rows[-1]["amount_paise"] if salary_rows else None
    advanced = sum(row["amount_paise"] for row in advances)
    return {
        "id": person["id"], "name": person["name"], "name_hi": person["name_hi"],
        "month": at.date().strftime("%Y-%m"), "days_present": sum(status == "present" for status in present.values()),
        "days_leave": sum(status == "leave" for status in present.values()),
        "advances_paise": advanced, "monthly_salary_paise": salary,
        "salary_minus_advances_paise": salary - advanced if salary is not None else None,
    }


def advance_total_paise(ctx: Ctx, start: str, end: str) -> int:
    """Active staff cash advances created in [start, end), ISO timestamps.

    Reversal rows are excluded and advances later reversed are omitted. They
    are drawer payouts (galle se diye), not operating expenses, so callers may
    deduct this from profit without double-counting an expense entry.
    """
    rows = ctx.db.q("""SELECT e.amount_paise FROM staff_entries e
        WHERE e.shop_id = ? AND e.kind = 'advance' AND e.reverses_id IS NULL
          AND e.created_at >= ? AND e.created_at < ?
          AND NOT EXISTS (SELECT 1 FROM staff_entries r
              WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at < ?)
        """, (ctx.shop_id, start, end, end))
    return sum(row["amount_paise"] for row in rows)


def _person(ctx: Ctx, name: dict):
    return ctx.db.one("SELECT * FROM staff WHERE shop_id = ? AND name_key = ?", (ctx.shop_id, name["name_key"]))


class StaffFeature(Feature):
    name = "staff"
    schema = SCHEMA
    priority = 62

    def detect(self, u: Utterance) -> Parse | None:
        words = u.words
        for phrase in _LEAVE:
            found = _find(words, (phrase,))
            if found:
                employee = _name(words[:found[0]])
                return replace(u.core, intent="staff.attendance", confidence=1,
                               extra={"strong": True, "employee": employee, "status": "leave"})
        for phrase in _PRESENT:
            found = _find(words, (phrase,))
            if found:
                employee = _name(words[:found[0]])
                return replace(u.core, intent="staff.attendance", confidence=1,
                               extra={"strong": True, "employee": employee, "status": "present"})

        salary_at = next((index for index, word in enumerate(words) if word.key.casefold() in _SALARY), None)
        advance_at = next((index for index, word in enumerate(words) if word.key.casefold() in _ADVANCE), None)
        if advance_at is not None:
            amount = spoken_amount(u.tokens)
            employee = _name(words[:_amount_start(u.tokens)])
            if employee is None:
                employee = _name(words[:advance_at])
            return replace(u.core, intent="staff.advance", confidence=1,
                           extra={"strong": True, "employee": employee, "amount_paise": amount})
        if salary_at is not None and not any(word.key in {"diye", "diya", "paid", "expense"} for word in words):
            amount = spoken_amount(u.tokens)
            employee = _name(words[:salary_at])
            if employee and amount is not None:
                return replace(u.core, intent="staff.salary", confidence=1,
                               extra={"strong": True, "employee": employee, "amount_paise": amount})
        if found := _find(words, _SUMMARY):
            employee = _name(words[:found[0]])
            tail = {pkey("show"), pkey("batao"), pkey("dikhao"), pkey("dikhaiye")}
            prefix_keys = {word.key for word in words[:found[0]]}
            if (employee and not any(word.key in _GENERIC_NAMES for word in words[:found[0]])
                    and not prefix_keys.intersection({pkey("ne"), pkey("poora"), pkey("chuka")})
                    and all(word.key in tail for word in words[found[1]:])):
                return replace(u.core, intent="staff.summary", confidence=1,
                               extra={"strong": True, "employee": employee})
        return None

    def handle(self, ctx: Ctx, p: Parse):
        from ..engine import Reply

        employee = p.extra.get("employee")
        if not employee:
            return Reply("Staff ka naam boliye.", "कर्मचारी का नाम बताइए।", "warn", status="failed")
        person = _person(ctx, employee)
        if p.intent == "staff.summary":
            if not person:
                return Reply(f"{employee['name']} ka staff hisaab abhi nahi hai.",
                             f"{employee['name_hi']} का हिसाब अभी नहीं है।", "warn", status="failed")
            summary = _summary(ctx, dict(person))
            return self._summary_reply(summary)
        if p.intent == "staff.attendance":
            status = p.extra["status"]
            label = "aaj hazir" if status == "present" else "aaj chhutti par"
            say = "आज हाज़िर" if status == "present" else "आज छुट्टी पर"
            action = {"feature": self.name, "op": "attendance", "employee": employee,
                      "status": status, "work_date": ctx.now().date().isoformat()}
            return ctx.shop.confirm(action, f"{employee['name']} ko {label} mark karun?",
                                    f"{employee['name_hi']} को {say} दर्ज करूँ?",
                                    {"type": "staff.attendance_review", "name": employee["name"], "status": status,
                                     "work_date": action["work_date"]})
        op = "advance" if p.intent == "staff.advance" else "salary"
        amount = p.extra.get("amount_paise")
        action = {"feature": self.name, "op": op, "employee": employee, "amount_paise": amount}
        if amount is None or amount <= 0:
            return ctx.shop.ask(self.name, f"{op}_amount", f"{employee['name']} ke {('advance' if op == 'advance' else 'mahine ki salary')} kitne rupaye?",
                                f"{employee['name_hi']} के {('एडवांस' if op == 'advance' else 'महीने की तनख़्वाह')} कितने रुपये?", action)
        return self._review(ctx, action)

    def _review(self, ctx: Ctx, action: dict):
        from ..engine import Reply

        employee = action["employee"]
        amount = action["amount_paise"]
        rupees = fmt.money(amount)
        if action["op"] == "advance":
            text = f"{employee['name']} ko {rupees} cash advance doon? Galle se diye mein judega."
            say = f"{employee['name_hi']} को {fmt.money_say(amount)} नकद एडवांस दूँ? गल्ले से दिए में जुड़ेगा।"
            card = {"type": "staff.advance_review", "name": employee["name"], "amount_paise": amount,
                    "drawer_kind": "payout"}
        else:
            text = f"{employee['name']} ki mahine ki salary {rupees} rakhun?"
            say = f"{employee['name_hi']} की महीने की तनख़्वाह {fmt.money_say(amount)} रखूँ?"
            card = {"type": "staff.salary_review", "name": employee["name"], "amount_paise": amount}
        return ctx.shop.confirm(action, text, say, card)

    def answer(self, ctx: Ctx, pending: dict, p: Parse):
        if not pending["feature_kind"].endswith("_amount"):
            return None
        action = pending["data"].copy()
        amount = spoken_amount(tokenize(p.heard), standalone=True)
        if amount is None or amount <= 0:
            return self.handle(ctx, replace(p, intent=f"staff.{action['op']}", extra={**action, "strong": True}))
        action["amount_paise"] = amount
        return self._review(ctx, action)

    def confirmed(self, ctx: Ctx, action: dict):
        from ..engine import Reply
        from .galla import register_cash

        at = ctx.now()
        employee = action["employee"]
        with ctx.shop._batch_transaction():
            person = _person(ctx, employee)
            if person is None:
                staff_id = ctx.db.run("INSERT INTO staff (shop_id, name, name_hi, name_key, created_at) VALUES (?, ?, ?, ?, ?)",
                                      (ctx.shop_id, employee["name"], employee["name_hi"], employee["name_key"], iso(at)))
            else:
                staff_id = person["id"]
            op = action["op"]
            if op == "attendance":
                entry_id = ctx.db.run("""INSERT INTO staff_entries
                    (shop_id, staff_id, kind, work_date, status, created_at) VALUES (?, ?, 'attendance', ?, ?, ?)""",
                    (ctx.shop_id, staff_id, action["work_date"], action["status"], iso(at)))
                ctx.shop.push_undo({"feature": self.name, "label": "staff attendance", "entry_id": entry_id})
                attendance = "hazir" if action["status"] == "present" else "chhutti par"
                return Reply(f"{employee['name']} aaj {attendance} darj.",
                             f"{employee['name_hi']} आज {('हाज़िर' if action['status'] == 'present' else 'छुट्टी पर')} दर्ज।",
                             card={"type": "staff.attendance", "name": employee["name"], "status": action["status"],
                                   "work_date": action["work_date"]})
            amount = action["amount_paise"]
            if type(amount) is not int or amount <= 0:
                return Reply("Rakam sahi nahi hai.", "रकम सही नहीं है।", "warn", status="failed")
            if op == "salary":
                entry_id = ctx.db.run("""INSERT INTO staff_entries
                    (shop_id, staff_id, kind, amount_paise, created_at) VALUES (?, ?, 'salary', ?, ?)""",
                    (ctx.shop_id, staff_id, amount, iso(at)))
                ctx.shop.push_undo({"feature": self.name, "label": "staff salary", "entry_id": entry_id})
                return Reply(f"{employee['name']} ki mahine ki salary {fmt.money(amount)} darj.",
                             f"{employee['name_hi']} की महीने की तनख़्वाह {fmt.money_say(amount)} दर्ज।",
                             card={"type": "staff.salary", "name": employee["name"], "amount_paise": amount})
            drawer_id = register_cash(ctx.db, ctx.shop_id, at, "payout", amount,
                                      f"Staff advance · {employee['name']}")
            entry_id = ctx.db.run("""INSERT INTO staff_entries
                (shop_id, staff_id, kind, amount_paise, drawer_entry_id, created_at)
                VALUES (?, ?, 'advance', ?, ?, ?)""",
                (ctx.shop_id, staff_id, amount, drawer_id, iso(at)))
            ctx.shop.push_undo({"feature": self.name, "label": "staff advance", "entry_id": entry_id,
                                "drawer_entry_id": drawer_id})
        return Reply(f"{employee['name']} ko {fmt.money(amount)} advance diya; galle se diye mein darj.",
                     f"{employee['name_hi']} को {fmt.money_say(amount)} एडवांस दिया; गल्ले से दिए में दर्ज।",
                     card={"type": "staff.advance", "name": employee["name"], "amount_paise": amount})

    def undo(self, ctx: Ctx, entry: dict):
        from ..engine import Reply
        from .galla import reverse_cash

        original = ctx.db.one("SELECT * FROM staff_entries WHERE shop_id = ? AND id = ? AND reverses_id IS NULL",
                              (ctx.shop_id, entry.get("entry_id")))
        if not original:
            return Reply("Staff ki entry wapas nahi hui.", "स्टाफ़ की एंट्री वापस नहीं हुई।", "warn", status="failed")
        with ctx.shop._batch_transaction():
            if original["drawer_entry_id"] and not reverse_cash(ctx.db, ctx.shop_id, original["drawer_entry_id"], ctx.now()):
                ctx.shop.push_undo(entry)
                return Reply("Galle ka advance badal gaya; undo nahi hua.", "गल्ले का एडवांस बदल गया; वापस नहीं हुआ।", "warn", status="failed")
            ctx.db.run("""INSERT INTO staff_entries
                (shop_id, staff_id, kind, work_date, status, amount_paise, drawer_entry_id, created_at, reverses_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (ctx.shop_id, original["staff_id"], original["kind"], original["work_date"], original["status"],
                 original["amount_paise"], original["drawer_entry_id"], iso(ctx.now()), original["id"]))
        return Reply("Staff ki entry wapas li.", "स्टाफ़ की एंट्री वापस ली।")

    @staticmethod
    def _summary_reply(summary: dict):
        from ..engine import Reply

        salary = summary["monthly_salary_paise"]
        advances = summary["advances_paise"]
        text = (f"{summary['name']}: is mahine {summary['days_present']} din hazir, "
                f"{fmt.money(advances)} advance. ")
        say = (f"{summary['name_hi']}: इस महीने {summary['days_present']} दिन हाज़िर, "
               f"{fmt.money_say(advances)} एडवांस। ")
        if salary is None:
            text += "Mahine ki salary darj nahi."
            say += "महीने की तनख़्वाह दर्ज नहीं।"
        elif salary >= advances:
            due = salary - advances
            text += f"Salary {fmt.money(salary)}, advance ke baad {fmt.money(due)} baaki."
            say += f"तनख़्वाह {fmt.money_say(salary)}, एडवांस के बाद {fmt.money_say(due)} बाकी।"
        else:
            extra = advances - salary
            text += f"Salary {fmt.money(salary)}, advance salary se {fmt.money(extra)} zyada."
            say += f"तनख़्वाह {fmt.money_say(salary)}, एडवांस तनख़्वाह से {fmt.money_say(extra)} ज़्यादा।"
        return Reply(text, say, card={"type": "staff.summary", **summary})

    def state(self, ctx: Ctx) -> dict:
        people = ctx.db.q("SELECT * FROM staff WHERE shop_id = ? ORDER BY name_key", (ctx.shop_id,))
        return {"month": ctx.now().date().strftime("%Y-%m"),
                "employees": [_summary(ctx, dict(person)) for person in people]}


FEATURE = StaffFeature()
