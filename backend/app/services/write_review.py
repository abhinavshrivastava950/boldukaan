"""Financial warnings shared by command and REST write reviews."""

from datetime import timedelta

from ..db import IST, iso, parse_iso
from ..fmt import money, money_say
from ..lang.numbers import HINDI_1_TO_99
from ..lang.translit import transliterate


HIGH_AMOUNT = 1_000_000
OVERDUE_DAYS = 30
_SCALES = (
    (10**17, "शंख"), (10**15, "पद्म"), (10**13, "नील"), (10**11, "खरब"), (10**9, "अरब"),
    (10**7, "करोड़"), (10**5, "लाख"), (1000, "हज़ार"), (100, "सौ"),
)


def _number_words(value: int) -> str:
    parts = []
    for scale, label in _SCALES:
        count, value = divmod(value, scale)
        if count:
            parts.append(f"{_number_words(count)} {label}")
    if value:
        parts.append(HINDI_1_TO_99[value - 1])
    return " ".join(parts) or "शून्य"


def amount_words(paise: int) -> tuple[str, str]:
    rupees, change = divmod(paise, 100)
    hindi = f"{_number_words(rupees)} रुपये"
    if change:
        hindi += f" और {_number_words(change)} पैसे"
    return transliterate(hindi), hindi


def ledger_entries(action: dict) -> list[dict]:
    kind, feature, op = action.get("type"), action.get("feature"), action.get("op")
    if kind in {"credit", "payment"}:
        return [action]
    if kind in {"udhaar_bill", "split_bill"} and action.get("amount_paise"):
        return [dict(action, type="credit")]
    if kind == "counter_batch":
        return [dict(row, type="payment") for row in action["rows"]
                if row["kind"] in {"cash_repayment", "upi_repayment"} and not row.get("already_recorded")]
    if feature == "importer" and op == "write":
        return [dict(row, type="credit") for row in action["rows"]]
    if feature == "upi" and op == "payment":
        return [dict(action, type="payment")]
    if feature == "upi" and op == "classify" and action.get("old_udhaar_paise"):
        return [dict(action, type="payment", amount_paise=action["old_udhaar_paise"])]
    if feature == "upi" and op == "bulk":
        return [dict(row, type="payment") for row in action["plan"]["rows"] if not row["needs_choice"]]
    if action.get("ledger_type") in {"credit", "payment"}:
        return [dict(action, type=action["ledger_type"])]
    return action.get("ledger_review", [])


def _largest_amount(action: dict, card: dict | None) -> int:
    card = card or {}
    candidates = [action, card, card.get("receipt"), action.get("bill", {}), action.get("plan", {}), action.get("report", {})]
    keys = ("amount_paise", "total_paise", "price_paise", "unit_price_paise",
            "sale_paise", "old_udhaar_paise", "returned_paise")
    amounts = [obj[key] for obj in candidates if isinstance(obj, dict) for key in keys
               if type(obj.get(key)) is int]
    amounts.extend(row[key] for row in action.get("rows", []) if not row.get("already_recorded")
                   for key in ("amount_paise", "prior_balance_paise") if type(row.get(key)) is int)
    return max([0, *amounts])


def oldest_due_days(ctx, customer_id: int, at) -> int:
    """Return the age of the oldest outstanding credit, applying payments oldest first."""
    entries = ctx.db.q("""SELECT delta_paise, created_at FROM ledger
        WHERE shop_id = ? AND customer_id = ? AND reversed = 0
          AND type IN ('credit', 'payment') AND created_at <= ? ORDER BY created_at, id""",
        (ctx.shop_id, customer_id, iso(at)))
    applied = sum(-row["delta_paise"] for row in entries if row["delta_paise"] < 0)
    for row in entries:
        delta = row["delta_paise"]
        if delta <= 0:
            continue
        if delta > applied:
            return (at.astimezone(IST).date() - parse_iso(row["created_at"]).astimezone(IST).date()).days
        applied -= delta
    return 0


def assess(ctx, action: dict, card: dict | None = None) -> tuple[list[str], list[tuple[str, str]], bool]:
    """Return durable warning keys, read-back notes and whether an explicit yes is needed."""
    at = ctx.now()
    keys, notes = [], []

    def add(key: str, text: str, say: str) -> None:
        if key not in keys:
            keys.append(key)
            notes.append((text, say))

    large = _largest_amount(action, card)
    if large >= HIGH_AMOUNT:
        text, say = amount_words(large)
        add(f"large:{large}", f"Badi rakam hai. {money(large)}, yani {text}. Haan boliye.",
            f"बड़ी रकम है। {say}। हाँ बोलिए।")

    def duplicate(row, table: str) -> None:
        if row:
            minutes = int((at - parse_iso(row["created_at"])).total_seconds() // 60)
            ago = f"{minutes} min pehle" if minutes else "abhi"
            ago_hi = f"{minutes} मिनट पहले" if minutes else "अभी"
            add(f"duplicate:{table}:{row['id']}", f"Yeh {ago} likha tha. Phir se likhun?",
                f"यह {ago_hi} लिखा था। फिर से लिखूँ?")

    cutoff = iso(at - timedelta(minutes=10)), iso(at)
    if action.get("type") == "paid_bill" or (action.get("feature"), action.get("op")) == ("upi", "bill"):
        bill = action.get("bill", action)
        if bill.get("customer_id"):
            duplicate(ctx.db.one("""SELECT b.id, b.created_at FROM bills b
                WHERE b.shop_id = ? AND b.customer_id = ? AND b.total_paise = ? AND b.status = 'closed'
                  AND b.created_at BETWEEN ? AND ? AND NOT EXISTS (
                    SELECT 1 FROM bill_payments p WHERE p.shop_id = b.shop_id AND p.bill_id = b.id AND p.mode = 'udhaar'
                  ) ORDER BY b.created_at DESC, b.id DESC LIMIT 1""",
                (ctx.shop_id, bill["customer_id"], bill["total_paise"], *cutoff)), "bill")
    if action.get("feature") == "returns" and action.get("customer_id") and card and card.get("returned_paise"):
        duplicate(ctx.db.one("""SELECT r.id, r.created_at FROM counter_returns r
            JOIN bills b ON b.shop_id = r.shop_id AND b.id = r.source_bill_id
            WHERE r.shop_id = ? AND b.customer_id = ? AND r.amount_paise = ? AND r.mode = ?
              AND r.reverses_id IS NULL AND r.created_at BETWEEN ? AND ? AND NOT EXISTS (
                SELECT 1 FROM counter_returns x WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id
              ) ORDER BY r.created_at DESC, r.id DESC LIMIT 1""",
            (ctx.shop_id, action["customer_id"], card["returned_paise"], card["mode"], *cutoff)), "return")
    for entry in ledger_entries(action):
        cid, amount, kind = entry.get("customer_id"), entry.get("amount_paise"), entry["type"]
        if not cid or type(amount) is not int or amount <= 0:
            continue
        # The UPI bulk planner rechecks and removes rows whose receipt was already posted.
        if action.get("op") == "bulk" and (ref := entry.get("reference")) and ctx.db.one(
            "SELECT 1 FROM ledger WHERE shop_id = ? AND ref = ? AND reversed = 0", (ctx.shop_id, ref)
        ):
            continue
        prior_ledger = ((card or {}).get("receipt") or {}).get("ledger_id") if action.get("op") == "classify" else None
        duplicate(ctx.db.one("""SELECT id, created_at FROM ledger
            WHERE shop_id = ? AND customer_id = ? AND type = ? AND amount_paise = ?
              AND (type != 'payment' OR COALESCE(pay_mode, 'cash') != 'udhaar')
              AND (? IS NULL OR id != ?)
              AND reversed = 0 AND created_at BETWEEN ? AND ? ORDER BY created_at DESC, id DESC LIMIT 1""",
            (ctx.shop_id, cid, kind, amount, prior_ledger, prior_ledger, *cutoff)), "ledger")
        if kind == "credit" and (age := oldest_due_days(ctx, cid, at)) > OVERDUE_DAYS:
            customer = ctx.shop.customer(cid)
            add(f"overdue:{cid}:{age}", f"{customer['name']} ka {age} din purana udhaar baaki hai. Phir bhi likhun?",
                f"{customer['name_hi']} का {age} दिन पुराना उधार बाकी है। फिर भी लिखूँ?")
        if (kind == "payment" and action.get("type") != "payment" and action.get("op") != "payment"
                and not (action.get("type") == "counter_batch" and action.get("close"))
                and (action.get("op") != "classify" or action.get("ledger_review"))):
            advance = amount - max(0, ctx.shop.balance(cid))
            if advance > 0:
                add(f"advance:{cid}:{advance}", f"{ctx.shop.customer(cid)['name']} ke {money(advance)} advance jama honge.",
                    f"{ctx.shop.customer(cid)['name_hi']} के {money_say(advance)} एडवांस जमा होंगे।")
    return keys, notes, large >= HIGH_AMOUNT or any(key.startswith("duplicate:") for key in keys)


def append_notes(text: str, say: str, notes: list[tuple[str, str]]) -> tuple[str, str]:
    return (" ".join([text, *(line[0] for line in notes)]),
            " ".join([say, *(line[1] for line in notes)]))
