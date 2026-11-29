"""Cash drawer entries and traceable daily reconciliation."""

import json
from dataclasses import replace
from datetime import timedelta

from .. import fmt
from ..db import IST, iso
from ..lang.normalize import tokenize
from . import Feature
from .expenses import expense_entries, has_phrase, spoken_amount


SCHEMA = """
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
"""


def day_start(at):
    return at.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)


def parse_drawer(tokens):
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


def _active_entries(db, shop_id, at):
    return [dict(row) for row in db.q("""SELECT e.* FROM drawer_entries e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.reverses_id IS NULL
        AND NOT EXISTS (SELECT 1 FROM drawer_entries r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(day_start(at)), iso(at), iso(at)))]


def sale_payments(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT p.*, b.created_at FROM bills b
        JOIN bill_payments p ON p.bill_id = b.id AND p.shop_id = b.shop_id
        WHERE b.shop_id = ? AND b.created_at BETWEEN ? AND ?
        AND (b.status = 'closed' OR b.voided_at > ?)
        ORDER BY b.created_at, b.id, p.mode""", (shop_id, iso(start), iso(end), iso(end)))]


def repayments(db, shop_id, start, end):
    return [dict(row) for row in db.q("""SELECT e.* FROM ledger e
        WHERE e.shop_id = ? AND e.created_at BETWEEN ? AND ? AND e.type = 'payment'
        AND NOT EXISTS (SELECT 1 FROM ledger r
            WHERE r.shop_id = e.shop_id AND r.reverses_id = e.id AND r.created_at <= ?)
        ORDER BY e.created_at, e.id""", (shop_id, iso(start), iso(end), iso(end)))]


def _inbox_records(db, shop_id, cutoff):
    # Bulk review stores separate acceptance and reversal rows. Single receipts need no bulk batch.
    has_bulk = db.one("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'upi_bulk_receipts'")
    bulk_join, accepted, received_at = "", "", "i.created_at"
    if has_bulk:
        bulk_join = """LEFT JOIN (
            SELECT r.inbox_id, MIN(CASE WHEN u.batch_id IS NULL THEN r.created_at END) AS accepted_at
            FROM upi_bulk_receipts r LEFT JOIN upi_bulk_reversals u
                ON u.shop_id = r.shop_id AND u.batch_id = r.batch_id AND u.created_at <= :cutoff
            WHERE r.shop_id = :shop AND r.created_at <= :cutoff GROUP BY r.inbox_id
        ) bulk ON bulk.inbox_id = i.id"""
        accepted = "AND (bulk.inbox_id IS NULL OR bulk.accepted_at IS NOT NULL)"
        received_at = "COALESCE(bulk.accepted_at, i.created_at)"
    return db.q(f"""
        SELECT i.id, i.amount_paise, i.reference, {received_at} AS created_at, m.bill_id, m.ledger_id
        FROM upi_inbox i {bulk_join}
        LEFT JOIN upi_inbox_matches m ON m.shop_id = i.shop_id AND m.inbox_id = i.id
        WHERE i.shop_id = :shop AND i.created_at <= :cutoff {accepted}
        ORDER BY created_at, i.id
    """, {"shop": shop_id, "cutoff": iso(cutoff)})


def _upi_inputs(db, shop_id, start, end, classified_at):
    """Use bank notifications and book entries once, with khata kept separate."""
    start_iso, end_iso = iso(start), iso(end)
    links = _inbox_records(db, shop_id, classified_at)
    inbox = {row["id"]: {"id": row["id"], "source": "upi_inbox", "amount_paise": row["amount_paise"],
                         "reference": row["reference"], "created_at": row["created_at"]}
             for row in links if start_iso <= row["created_at"] <= end_iso}
    receipts = list(inbox.values())
    # A linked inbox receipt already includes the UPI part of a bill or a khata payment.
    # The reference also catches imports from before inbox matching was available.
    by_bill = {row["bill_id"]: row["id"] for row in links if row["bill_id"] is not None}
    by_ledger = {row["ledger_id"]: row["id"] for row in links if row["ledger_id"] is not None}
    by_ref = {row["reference"].upper(): row["id"] for row in links if row["reference"]}
    for payment in sale_payments(db, shop_id, start, end):
        if (payment["mode"] == "upi" and payment["bill_id"] not in by_bill
                and (payment["ref"] or "").upper() not in by_ref):
            receipts.append(dict(payment, source="bill_payment"))
    payments = db.q("""SELECT l.* FROM ledger l
        WHERE l.shop_id = ? AND l.type = 'payment' AND l.pay_mode = 'upi' AND l.created_at <= ?
        AND (l.created_at BETWEEN ? AND ? OR EXISTS (
            SELECT 1 FROM upi_inbox i LEFT JOIN upi_inbox_matches m
                ON m.shop_id = i.shop_id AND m.inbox_id = i.id
            WHERE i.shop_id = l.shop_id AND i.created_at BETWEEN ? AND ?
            AND (m.ledger_id = l.id OR i.reference = UPPER(l.ref))
        ))
        AND NOT EXISTS (SELECT 1 FROM ledger r
            WHERE r.shop_id = l.shop_id AND r.reverses_id = l.id AND r.created_at <= ?)
        ORDER BY l.created_at, l.id
    """, (shop_id, iso(classified_at), iso(start), iso(end), iso(start), iso(end), iso(classified_at)))
    collected = []
    for payment in payments:
        inbox_id = by_ledger.get(payment["id"]) or by_ref.get((payment["ref"] or "").upper())
        entry = dict(payment, source="ledger", inbox_id=inbox_id)
        if not inbox_id and start_iso <= payment["created_at"] <= end_iso:
            receipts.append(entry)
        elif inbox_id not in inbox:
            # Its cash arrival belongs to a different day from this khata posting.
            continue
        collected.append(entry)
    return receipts, collected


def sales_estimate(db, shop_id, at, *, drawer=None, count=None, classified_at=None):
    """Estimate paid sales with one cash count and the day's UPI receipts."""
    drawer = drawer if drawer is not None else drawer_report(db, shop_id, at)
    count = count if count is not None else drawer["latest_count"]
    cash_lines = count["lines"] if count else drawer["lines"]
    receipts, upi_collected = _upi_inputs(db, shop_id, day_start(at), at, classified_at or at)
    count_entries = [{key: count[key] for key in ("id", "created_at", "amount_paise")}] if count else []
    lines = {
        "counted": {"entries": count_entries, "amount_paise": count["amount_paise"] if count else None},
        "opening": cash_lines["opening"],
        "payouts": cash_lines["payouts"],
        "cash_repayments": cash_lines["cash_repayments"],
        "upi_received": {"entries": receipts, "amount_paise": sum(row["amount_paise"] for row in receipts)},
        "upi_repayments": {"entries": upi_collected,
                           "amount_paise": sum(row["amount_paise"] for row in upi_collected)},
    }
    opening = lines["opening"]
    cash = None if not count or not opening["entries"] else (
        count["amount_paise"] - opening["amount_paise"] + lines["payouts"]["amount_paise"]
        - lines["cash_repayments"]["amount_paise"]
    )
    upi = lines["upi_received"]["amount_paise"] - lines["upi_repayments"]["amount_paise"]
    return {"estimated": True, "start": drawer["start"], "end": drawer["end"], "lines": lines,
            "cash_paise": cash, "upi_paise": upi, "total_paise": None if cash is None else cash + upi}


def estimate_message(estimate):
    if estimate["total_paise"] is not None:
        return (f"Aaj ki andaazi bikri {fmt.money(estimate['total_paise'])}.",
                f"आज की अंदाज़ी बिक्री {fmt.money_say(estimate['total_paise'])}।")
    if not estimate["lines"]["opening"]["entries"]:
        return ("Andaaze ke liye galle ki shuru ki rakam chahiye.", "अंदाज़े के लिए गल्ले की शुरू की रक़म चाहिए।")
    return ("Bikri ka andaaza lagane ke liye galla giniye.", "बिक्री का अंदाज़ा लगाने के लिए गल्ला गिनिए।")


def register_cash(db, shop_id, at, kind, amount_paise, note=""):
    """Record a confirmed opening, payout or count in the caller's transaction."""
    if kind not in ("opening", "payout", "count"):
        raise ValueError("Unknown drawer entry")
    if type(amount_paise) is not int or not int(kind == "payout") <= amount_paise <= 2**63 - 1:
        raise ValueError("Enter a valid cash amount in paise")
    if kind == "opening":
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
        report = drawer_report(db, shop_id, at)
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


def drawer_report(db, shop_id, at):
    start = day_start(at)
    entries = _active_entries(db, shop_id, at)
    opening = [row for row in entries if row["kind"] == "opening"]
    payouts = [{"source": "drawer", **row} for row in entries if row["kind"] == "payout"]
    payouts.extend({"source": "expense", **row} for row in expense_entries(db, shop_id, start, at)
                   if row["pay_mode"] == "cash")
    payouts.sort(key=lambda row: (row["created_at"], row["source"], row["id"]))
    groups = {
        "opening": opening,
        "cash_sales": [r for r in sale_payments(db, shop_id, start, at) if r["mode"] == "cash"],
        "cash_repayments": [r for r in repayments(db, shop_id, start, at) if r["pay_mode"] == "cash"],
        "payouts": payouts,
    }
    lines = {key: {"entries": rows, "amount_paise": sum(row["amount_paise"] for row in rows)}
             for key, rows in groups.items()}
    expected = (lines["opening"]["amount_paise"] + lines["cash_sales"]["amount_paise"]
                + lines["cash_repayments"]["amount_paise"] - lines["payouts"]["amount_paise"])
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


class GallaFeature(Feature):
    name = "galla"
    schema = SCHEMA
    priority = 65

    def detect(self, u):
        data = parse_drawer(u.tokens)
        if data is None:
            return None
        return replace(u.core, intent=f"galla.{data['kind']}", confidence=1, extra={**data, "strong": True})

    def handle(self, ctx, p):
        kind = p.extra["kind"]
        return self._review(ctx, {"feature": self.name, "op": kind, "amount_paise": p.extra["amount_paise"],
                                  "estimate_first": any(has_phrase(tokenize(p.heard), phrase)
                                                        for phrase in ("aaj galle mein", "आज गल्ले में")),
                                  "note": p.heard if kind == "payout" else ""})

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
            text, say = f"Galle se {fmt.money(amount)} diye, likhun?", f"गल्ले से {fmt.money_say(amount)} दिए, लिखूँ?"
        else:
            at = ctx.now()
            report = drawer_report(ctx.db, ctx.shop_id, at)
            count = {"id": None, "amount_paise": amount, "created_at": iso(at), "lines": report["lines"]}
            card = self._count_card(ctx, at, report, count, action.get("estimate_first", False))
            result, result_hi = (estimate_message(card["sales_estimate"]) if card["show_estimate"] else
                                 count_message(card["difference_paise"]))
            text = f"Galle mein {fmt.money(amount)} gine. {result} Likhun?"
            say = f"गल्ले में {fmt.money_say(amount)} गिने। {result_hi} लिखूँ?"
        return ctx.shop.confirm(action, text, say, card)

    def answer(self, ctx, pending, p):
        if "." in p.intent and not p.intent.startswith("galla."):
            return None
        action = {**pending["data"], "amount_paise": spoken_amount(tokenize(p.heard), standalone=True)}
        if action["amount_paise"] is None and p.intent not in ("unknown", "confirm", "choose"):
            return None
        return self._review(ctx, action)

    def confirmed(self, ctx, action):
        from ..engine import Reply

        at, kind = ctx.now(), action["op"]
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
        return {**report, "sales_estimate": sales_estimate(ctx.db, ctx.shop_id, at, drawer=report)}


FEATURE = GallaFeature()
