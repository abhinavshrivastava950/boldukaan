"""Expense detection and append-only expense records, in paise."""

from dataclasses import replace
from decimal import Decimal

from ..db import iso
from ..lang.normalize import tokenize
from ..lang.numbers import AMBIGUOUS, read_number


CATEGORIES = {
    "bijli": ("Bijli", "बिजली", "electricity"),
    "kiraya": ("Kiraya", "किराया", "rent"),
    "transport": ("Transport", "आना-जाना", "auto", "rickshaw", "bus", "taxi", "bhaada"),
    "salary": ("Pagaar", "पगार", "salary", "tankhwa"),
    "chai_nashta": ("Chai nashta", "चाय नाश्ता", "chai-nashta", "tea snacks"),
    "safai": ("Safai", "सफ़ाई", "cleaning"),
    "recharge": ("Recharge", "रिचार्ज"),
    "other": ("Doosra kharcha", "दूसरा खर्चा", "kharcha", "kharch", "expense"),
}
PAYMENT_MODES = {"cash": ("cash", "nakad", "नकद"), "upi": ("upi", "यूपीआई", "यू पी आई")}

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


def spoken_amount(tokens):
    """Return one unambiguous amount in paise, or None to ask for it again."""
    amounts = []
    i = 0
    while i < len(tokens):
        hit = read_number(tokens, i)
        if not hit:
            i += 1
            continue
        value, end = hit
        # A final "kar do" is a verb. "do rupaye" is an amount.
        if not (end == i + 1 and tokens[i].key in AMBIGUOUS and not tokens[i].is_number
                and end == len(tokens) and tokens[i].roman == "do"):
            paise = Decimal(str(value)) * 100
            if not paise.is_finite() or not 0 <= paise <= 2**63 - 1 or paise % 1:
                return None
            amounts.append(int(paise))
        i = end
    return amounts[0] if len(amounts) == 1 else None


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
