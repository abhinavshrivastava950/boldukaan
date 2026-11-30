"""Expense detection and append-only expense records, in paise."""

from dataclasses import replace
from decimal import Decimal

from .. import fmt
from ..db import iso
from ..lang.normalize import tokenize
from ..lang.numbers import AMBIGUOUS, read_number
from . import Feature


CATEGORIES = {
    "bijli": ("Bijli", "बिजली", "electricity"),
    "kiraya": ("Kiraya", "किराया", "rent", "kiraye", "किराये", "किराए"),
    "transport": ("Transport", "आना-जाना", "auto", "rickshaw", "bus", "taxi", "bhaada"),
    "salary": ("Pagaar", "पगार", "salary", "tankhwa"),
    "chai_nashta": ("Chai nashta", "चाय नाश्ता", "chai-nashta", "tea snacks"),
    "safai": ("Safai", "सफ़ाई", "cleaning"),
    "recharge": ("Recharge", "रिचार्ज"),
    "other": ("Doosra kharcha", "दूसरा खर्चा", "kharcha", "kharch", "expense"),
}
PAYMENT_MODES = {"cash": ("cash", "nakad", "नकद"), "upi": ("upi", "यूपीआई", "यू पी आई")}
_RUPEES = {token.key for token in tokenize("rupaye rupiya rupees rs रुपए रुपये")}
_PAISE = {token.key for token in tokenize("paisa paise पैसे पैसा")}
_MODE_WORDS = {token.key for names in PAYMENT_MODES.values() for name in names for token in tokenize(name)}

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    category TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    pay_mode TEXT NOT NULL CHECK (pay_mode IN ('cash', 'upi')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES expenses(shop_id, id)
);
CREATE INDEX IF NOT EXISTS expenses_shop_time ON expenses(shop_id, created_at);
"""


def _phrase_positions(tokens, phrase):
    keys = [token.key for token in tokens]
    target = [token.key for token in tokenize(phrase)]
    return {position for i in range(len(keys)) if keys[i:i + len(target)] == target
            for position in range(i, i + len(target))}


def has_phrase(tokens, phrase):
    return bool(_phrase_positions(tokens, phrase))


def spoken_amount(tokens, *, standalone=False):
    """Return one unambiguous amount in paise, or None to ask for it again."""
    if any(token.roman in {"minus", "negative", "mainas"} for token in tokens):
        return None
    amounts = []
    i = 0
    while i < len(tokens):
        hit = read_number(tokens, i)
        if not hit:
            if standalone and tokens[i].key not in _MODE_WORDS:
                return None
            i += 1
            continue
        value, end = hit
        # A final "kar do" is a verb. "do rupaye" is an amount.
        if not (i > 0 and end == i + 1 and tokens[i].key in AMBIGUOUS and tokens[i].roman == "do"
                and end == len(tokens) and tokens[i - 1].roman in {"kar", "likh", "de", "daal", "dal"}):
            suffix = tokens[end].key if end < len(tokens) else None
            unit = "paise" if suffix in _PAISE else "rupees" if suffix in _RUPEES else None
            paise = Decimal(str(value)) * (1 if unit == "paise" else 100)
            if not paise.is_finite() or not 0 <= paise <= 2**63 - 1 or paise % 1:
                return None
            next_index = end + int(unit is not None)
            if amounts and amounts[-1][1:] == ("rupees", i) and unit == "paise" and paise < 100:
                rupees, _, _ = amounts.pop()
                paise += rupees
                if paise > 2**63 - 1:
                    return None
            amounts.append((int(paise), unit, next_index))
            end = next_index
        i = end
    return amounts[0][0] if len(amounts) == 1 else None


def payment_mode(tokens):
    matches = [mode for mode, names in PAYMENT_MODES.items()
               if any(has_phrase(tokens, name) for name in names)]
    return matches[0] if len(matches) == 1 else None


def parse_expense(tokens):
    """Detect an expense phrase and leave unclear fields for a follow-up."""
    matches = {}
    for category, names in CATEGORIES.items():
        positions = set().union(*(_phrase_positions(tokens, name) for name in names))
        if positions:
            matches[category] = positions
    if not matches:
        return None
    positions = set().union(*matches.values())
    amount_tokens = [replace(token, sep=True) if i in positions else token
                     for i, token in enumerate(tokens)]
    if len(matches) > 1:
        matches.pop("other", None)
    if "transport" in matches:
        matches.pop("kiraya", None)
    return {"category": next(iter(matches)) if len(matches) == 1 else None,
            "amount_paise": spoken_amount(amount_tokens), "pay_mode": payment_mode(tokens)}


def record_expense(db, shop_id, at, category, amount_paise, pay_mode, note=""):
    if category not in CATEGORIES or pay_mode not in PAYMENT_MODES:
        raise ValueError("Choose one expense category and payment mode")
    if type(amount_paise) is not int or not 0 < amount_paise <= 2**63 - 1:
        raise ValueError("Enter a positive expense amount in paise")
    return db.run("""INSERT INTO expenses
        (shop_id, category, amount_paise, pay_mode, note, created_at)
        VALUES (?, ?, ?, ?, ?, ?)""", (shop_id, category, amount_paise, pay_mode, note, iso(at)))


def reverse_expense(db, shop_id, entry_id, at):
    row = db.one("""INSERT INTO expenses
        (shop_id, category, amount_paise, pay_mode, note, created_at, reverses_id)
        SELECT shop_id, category, amount_paise, pay_mode, note, ?, id FROM expenses
        WHERE shop_id = ? AND id = ? AND reverses_id IS NULL AND created_at <= ?
        ON CONFLICT (shop_id, reverses_id) DO NOTHING RETURNING id""",
        (iso(at), shop_id, entry_id, iso(at)))
    return row["id"] if row else None


def expense_entries(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT e.* FROM expenses e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM expenses r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(start), iso(end), iso(end)))]


class ExpensesFeature(Feature):
    name = "expenses"
    schema = SCHEMA
    priority = 75

    def detect(self, u):
        data = parse_expense(u.tokens)
        if data is None:
            return None
        # An item like "auto" is only a transport expense in context.
        strong = data["category"] not in (None, "transport") or any(
            has_phrase(u.tokens, phrase) for phrase in ("auto ka kiraya", "transport kharcha", "bhaada")
        )
        return replace(u.core, intent="expenses.record", confidence=1, extra={**data, "strong": strong})

    def handle(self, ctx, p):
        action = {key: p.extra[key] for key in ("category", "amount_paise", "pay_mode")}
        return self._review(ctx, {**action, "feature": self.name, "op": "record"})

    def _review(self, ctx, action):
        category, amount, mode = (action[key] for key in ("category", "amount_paise", "pay_mode"))
        if not category:
            return ctx.shop.ask(self.name, "category", "Kis cheez ka kharcha?", "किस चीज़ का खर्चा?", action,
                                [{"label": names[0], "send": names[0]} for names in CATEGORIES.values()])
        if not amount:
            return ctx.shop.ask(self.name, "amount", "Kitne rupaye ka kharcha?", "कितने रुपये का खर्चा?", action)
        if not mode:
            return ctx.shop.ask(self.name, "pay_mode", "Nakad ya UPI?", "नकद या यूपीआई?", action,
                                [{"label": "Nakad", "send": "nakad"}, {"label": "UPI", "send": "upi"}])
        label, label_hi, *_ = CATEGORIES[category]
        mode_text, mode_hi = ("nakad", "नकद") if mode == "cash" else ("UPI", "यूपीआई")
        return ctx.shop.confirm(action, f"{label} ka {fmt.money(amount)} {mode_text} kharcha likhun?",
                                f"{label_hi} का {fmt.money_say(amount)} {mode_hi} खर्चा लिखूँ?",
                                {"type": "expenses.entry", "category": category,
                                 "amount_paise": amount, "pay_mode": mode})

    def answer(self, ctx, pending, p):
        if "." in p.intent and not p.intent.startswith("expenses."):
            return None
        action = pending["data"].copy()
        tokens = tokenize(p.heard)
        field = pending["feature_kind"]
        if field == "category":
            expense = parse_expense(tokens)
            if expense:
                action.update({key: value for key, value in expense.items() if value is not None})
        elif field == "amount":
            action["amount_paise"] = spoken_amount(tokens, standalone=True)
            if action["amount_paise"] is None and p.intent not in ("unknown", "confirm", "choose"):
                return None
            action["pay_mode"] = payment_mode(tokens) or action["pay_mode"]
        else:
            action["pay_mode"] = payment_mode(tokens)
            if not action["pay_mode"] and p.intent not in ("unknown", "checkout_paid", "confirm"):
                return None
        return self._review(ctx, action)

    def confirmed(self, ctx, action):
        from ..engine import Reply

        entry_id = record_expense(ctx.db, ctx.shop_id, ctx.now(), action["category"],
                                  action["amount_paise"], action["pay_mode"])
        ctx.shop.push_undo({"feature": self.name, "label": "kharcha", "id": entry_id})
        return Reply("Kharcha likh diya.", "खर्चा लिख दिया।",
                     card={"type": "expenses.entry", "id": entry_id, "category": action["category"],
                           "amount_paise": action["amount_paise"], "pay_mode": action["pay_mode"]})

    def undo(self, ctx, entry):
        from ..engine import Reply

        if reverse_expense(ctx.db, ctx.shop_id, entry["id"], ctx.now()):
            return Reply("Kharcha hata diya.", "खर्चा हटा दिया।")
        return super().undo(ctx, entry)

    def seed(self, ctx, t0):
        record_expense(ctx.db, ctx.shop_id, t0, "chai_nashta", 6000, "cash")
        record_expense(ctx.db, ctx.shop_id, t0, "bijli", 150000, "upi")

    def state(self, ctx):
        from .galla import day_start

        at = ctx.now()
        entries = expense_entries(ctx.db, ctx.shop_id, day_start(at), at)
        return {"entries": entries, "total_paise": sum(row["amount_paise"] for row in entries)}


FEATURE = ExpensesFeature()
