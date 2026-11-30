"""The counter: turns a parsed command into a checked, recorded shop action.

Rules this file keeps:
  * The parser only proposes. Every product, customer, amount and quantity is
    checked here against the shop's own records before anything is written.
  * Money is read back before it is written ("Ramesh ke khaate mein ₹196
    likhun?"). "Galat ho gaya" undoes the last action.
  * History is never edited: a correction is a new reversal entry.
  * Each reply has a screen form (Roman) and a spoken form (Devanagari).
"""

from __future__ import annotations

import json
import math
import re
import urllib.parse
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from typing import Literal
from uuid import uuid4

from . import ai, counter_batch, features, rules, seed
from .db import Database, iso, now, parse_iso
from .fmt import (UNIT_SAY, days_ago_say, days_ago_text, join_en, join_hi, line_amount, money, money_say,
                  qty_label, qty_say, to_paise)
from .lang.asr import normalize_recognizer_text
from .lang.langs import rewrite
from .lang.chatter import split_chatter
from .lang.clauses import split_clauses
from .lang.close_answer import parse_close_answer
from .lang.corrections import correct_inline, has_checkout_price_correction
from .lang.english import ambiguous_tea_utterance
from .lang.normalize import Token, canonical, tokenize
from .lang.lexicon import UNIT_KEYS, tags_for
from .lang.navigation import SCREENS
from .lang.numbers import read_number
from .lang.translit import has_devanagari, transliterate
from .lang.parse import CustomerRef, ItemReq, Matcher, Parse, parse, parse_normalized, parse_price_answer, pretty_name
from .lang.parse import rewrite_customer_case
from .services import InvalidRecord, MissingRecord, analytics, credit, inventory, sales, write_review
from .services.inventory import MAX_PAISE, MAX_QTY

VERSION = "0.1.0"
ResetMode = Literal["default", "no_bills"]
MEASURE_UNITS = {"kg", "litre"}
LARGE_LINE_MEASURE = 50
_MERGED_RUPEES = re.compile(r"(?<!\w)(?<!\d[.,])([1-9][0-9]*00)([1-9][0-9])(?!\w|[.,]\d)")
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass
class Reply:
    text: str
    say: str
    tone: str = "ok"  # ok | ask | warn | error
    actions: list[dict] = field(default_factory=list)
    link: dict | None = None
    highlight: dict | None = None
    status: str = "done"  # done | asked | failed
    card: dict | None = None
    navigate: str | None = None


class _AbortBatch(Exception):
    def __init__(self, reply: Reply):
        self.reply = reply


YES_NO = [{"label": "Haan ✓", "send": "haan"}, {"label": "Nahi", "send": "nahi"}]
EXPLICIT_YES = {"haan", "ha", "han", "haa", "haanji", "hanji", "haji", "yes", "yeah", "yep"}
FALLBACK_OPTIONS = {
    "items": ("Saamaan", "saamaan bill mein jodo", "सामान बिल में जोड़ूँ"),
    "credit": ("Udhaar", "udhaar likho", "उधार लिखूँ"),
    "payment": ("Jama", "paise jama karo", "पैसे जमा करूँ"),
    "balance": ("Hisaab", "khata ka hisaab", "खाते का हिसाब दिखाऊँ"),
}


class Shop:
    def __init__(self, db: Database, shop_id: int = 1, *, khata_unlocked: bool = True):
        self.db = db
        self.shop_id = shop_id
        self.khata_unlocked = khata_unlocked
        self._command_events: list[dict] | None = None
        self._command_undo_id: str | None = None
        self._batch_undo: list[dict] | None = None
        if shop_id == 1:
            with db.lock:
                if db.is_empty():
                    with db.transaction():
                        if db.is_empty():
                            self.reset()
        elif not db.one("SELECT id FROM shops WHERE id = ?", (shop_id,)):
            raise ValueError("Unknown shop")

    @property
    def ctx(self) -> features.Ctx:
        return features.Ctx(self, self.db, self.shop_id)

    def reset(self, *, mode: ResetMode = "default") -> None:
        db = self.db
        with db.lock, db.transaction():
            visitor_demo = self.shop_id != 1
            if visitor_demo and not db.one(
                "SELECT 1 FROM shops WHERE id = ? AND is_demo = 1 AND visitor_session IS NOT NULL", (self.shop_id,)
            ):
                raise ValueError("Only the demo shop can be reset")
            db.wipe(self.shop_id)
            t0 = now()
            if visitor_demo:
                db.run("UPDATE shops SET upi_id = NULL, upi_name = NULL, pin_hash = NULL, language = 'hi-IN' WHERE id = ?",
                       (self.shop_id,))
            else:
                db.run("INSERT INTO shops (id, name, owner, slug, is_demo, created_at)"
                       " VALUES (?, ?, ?, 'demo', 1, ?) ON CONFLICT(id) DO UPDATE SET"
                       " name = excluded.name, owner = excluded.owner, slug = excluded.slug,"
                       " upi_id = NULL, upi_name = NULL, pin_hash = NULL, language = 'hi-IN', is_demo = 1",
                       (self.shop_id, seed.SHOP["name"], seed.SHOP["owner"], iso(t0)))
            for name, name_hi, unit, price, stock, reorder, pack, pack_unit, aliases in seed.PRODUCTS:
                inventory.add_product(self.ctx, name=name, name_hi=name_hi, unit=unit, price_paise=to_paise(price),
                                      opening_stock=stock, reorder_level=reorder, pack_size=pack, pack_unit=pack_unit,
                                      aliases=aliases)
            if visitor_demo and mode == "default":
                return
            cust_ids = [credit.add_customer(self.ctx, name, name_hi, phone, t0 - _days(60))
                        for name, name_hi, phone in seed.CUSTOMERS]
            by_name = {product["name"]: product for product in self.products()}
            for ci, days, hour, kind, what in seed.HISTORY:
                at = t0.replace(hour=hour, minute=(ci * 7) % 60, second=0) - _days(days)
                cid = cust_ids[ci]
                if kind == "bill":
                    lines = [(by_name[name], qty) for name, qty in what]
                    sales.close(self.ctx, lines, cid, [_payment("udhaar", sales.total_for(lines))], at, adjust_stock=False)
                else:
                    credit.record(self.ctx, cid, "payment", to_paise(what), "Cash diya", at=at, notify=False)
            if mode == "default":
                self._seed_demo_day(t0, by_name)
            if mode == "no_bills":
                db.set_kv("demo_no_bills_day", t0.date().isoformat(), shop_id=self.shop_id)
            for feature in features.FEATURES:
                # Keep the judge's no-bill drawer derivable from its spoken close
                # sentence; the regular demo can retain its seeded cash activity.
                if mode == "no_bills" and feature.name in {"galla", "expenses"}:
                    continue
                feature.seed(self.ctx, t0)

    def _seed_demo_day(self, at, products: dict) -> None:
        midnight = at.replace(hour=0, minute=0, second=0, microsecond=0)
        prices = {name: to_paise(price) for name, _, _, price, *_ in seed.PRODUCTS}
        for index, (hour, items) in enumerate(seed.TODAY_CASH):
            sold_at = at.replace(hour=hour, minute=12, second=0, microsecond=0)
            if sold_at >= at:
                sold_at = max(midnight, at - timedelta(minutes=5 * (len(seed.TODAY_CASH) - index)))
            lines = [(dict(products[name], price_paise=prices[name]), qty) for name, qty in items]
            sales.close(self.ctx, lines, None, [_payment("cash", sales.total_for(lines))],
                        sold_at, adjust_stock=False)

    def refresh_demo_day(self) -> None:
        """Add today's sample bills to a stale demo while preserving its history."""
        if self.shop_id != 1:
            return
        db = self.db
        with db.lock, db.transaction():
            if not db.one("SELECT id FROM shops WHERE id = ? AND is_demo = 1", (self.shop_id,)):
                return
            at = now()
            if db.get_kv("demo_no_bills_day", shop_id=self.shop_id) == at.date().isoformat():
                return
            midnight = iso(at.replace(hour=0, minute=0, second=0, microsecond=0))
            active = db.one("""
                SELECT 1 WHERE EXISTS (SELECT 1 FROM bills WHERE shop_id = :shop AND created_at >= :day)
                   OR EXISTS (SELECT 1 FROM ledger WHERE shop_id = :shop AND created_at >= :day)
                   OR EXISTS (SELECT 1 FROM voice_commands WHERE shop_id = :shop AND created_at >= :day)
                   OR EXISTS (SELECT 1 FROM stock_movements WHERE shop_id = :shop AND created_at >= :day)
                """, {"shop": self.shop_id, "day": midnight})
            if active is None:
                products = {row["name"]: row for row in self.products()}
                if all(name in products for _, items in seed.TODAY_CASH for name, _ in items):
                    self._seed_demo_day(at, products)

    # =====================================================================
    # Reading
    # =====================================================================
    def products(self) -> list[dict]:
        return inventory.products(self.ctx)

    def product(self, pid: int) -> dict:
        return inventory.product(self.ctx, pid)

    def customers(self) -> list[dict]:
        return credit.customers(self.ctx)

    def customer(self, cid: int) -> dict:
        return credit.customer(self.ctx, cid)

    def balance(self, cid: int) -> int:
        return credit.balance(self.ctx, cid)

    def _days_since(self, at: str | None) -> int | None:
        if not at:
            return None
        return (now().date() - parse_iso(at).date()).days

    def customer_row(self, cid: int) -> dict:
        return self._customer_public(credit.customer_row(self.ctx, cid))

    def _customer_public(self, row: dict) -> dict:
        return dict(row, balance=row["balance_paise"] / 100, days_since=self._days_since(row["last_activity"]))

    def customer_list(self) -> list[dict]:
        return [self._customer_public(row) for row in credit.customer_rows(self.ctx)]

    def bill_lines(self, bill: dict | None = None) -> list[dict]:
        out = []
        for line in (bill if bill is not None else self._bill())["lines"]:
            product, qty = self._priced_bill_line(line)
            price = product["price_paise"]
            total = sales.charge_for(product, qty)
            known = product.get("quantity_known", True)
            out.append({"id": line["id"], "product_id": product["id"], "name": product["name"],
                        "name_hi": product["name_hi"], "qty": qty, "unit": product["unit"],
                        "qty_label": qty_label(qty, product["unit"]) if known else money(total),
                        **({"quantity_known": False} if not known else {}),
                        "unit_price_paise": price, "line_paise": total,
                        "unit_price": price / 100, "line_total": total / 100})
        return out

    def _priced_bill_line(self, line: dict) -> tuple[dict, float]:
        product = self.product(line["product_id"])
        if "amount_paise" in line:
            product = dict(product, bill_line_paise=line["amount_paise"], quantity_known=line["quantity_known"])
        return product, line["qty"]

    def today(self) -> dict:
        totals = analytics.today(self.ctx)
        if self.khata_unlocked and features.get("upi") is not None:
            from .features.upi import daily_upi_totals

            totals["upi_received_paise"] = daily_upi_totals(self.ctx, self.ctx.now().date())["received_paise"]
        return {**totals, **{key.removesuffix("_paise"): amount / 100
                             for key, amount in totals.items() if key.endswith("_paise")}}

    def state(self) -> dict:
        shop = self.db.one(
            "SELECT id, name, owner, slug, language, is_demo, pin_hash IS NOT NULL AS pin_set FROM shops WHERE id = ?",
            (self.shop_id,))
        active, bills = self.open_bill_state()
        pending = self._pending()
        state = {
            "shop": dict(shop, pin_set=bool(shop["pin_set"]), locked=not self.khata_unlocked),
            "bill": active,
            "active_bill": active,
            "open_bills": bills,
            "bills": {"active": active["id"],
                      "list": [{key: bill[key] for key in
                                ("id", "label", "customer_id", "customer_name", "count", "total_paise")} for bill in bills]},
            "pending": self._pending_public(pending),
            "today": self.today(),
            "low_stock": inventory.low_stock(self.ctx),
        }
        if not self.khata_unlocked:
            if _protected_pending(pending):
                state["pending"] = None
            return _locked_state(state)
        customers = self.customer_list()
        owing = sorted((row for row in customers if row["balance_paise"]), key=lambda row: -row["balance_paise"])
        outstanding = sum(row["balance_paise"] for row in owing if row["balance_paise"] > 0)
        state.update(
            khata={"total_outstanding_paise": outstanding, "total_outstanding": outstanding / 100,
                   "customer_count": len(customers), "customers": owing},
            activity=analytics.activity(self.ctx),
            features={feature.name: value for feature in features.FEATURES
                      if (value := feature.state(self.ctx)) is not None},
        )
        return state

    def customer_detail(self, cid: int) -> dict | None:
        try:
            customer = self.customer(cid)
        except MissingRecord:
            return None
        entries = [
            dict(row, at=row["created_at"], amount=row["amount_paise"] / 100,
                 running_balance=row["running_balance_paise"] / 100)
            for row in credit.history(self.ctx, cid)
        ]
        return {"customer": dict(self.customer_row(cid), phone=customer["phone"]), "entries": entries}

    def config(self) -> dict:
        shop = self.db.one("SELECT name, language FROM shops WHERE id = ?", (self.shop_id,))
        return {"shop_name": shop["name"], "language": shop["language"], "version": VERSION, "speech": {"browser": True},
                "ai_fallback_key_set": ai.enabled()}

    # -- session (the open bill, the pending question, the undo stack) ----------
    def _session(self) -> dict:
        session = self.db.get_kv("open_bills", shop_id=self.shop_id)
        if session is not None:
            return session
        session = {"active": None, "order": [], "bills": {}, "next_id": 1}
        bill = self._new_open_bill(session)
        legacy = self.db.get_kv("bill", shop_id=self.shop_id)
        if legacy:
            bill.update(lines=legacy["lines"], next_id=legacy["next_id"])
        return session

    def _save_session(self, session: dict) -> None:
        self.db.set_kv("open_bills", session, shop_id=self.shop_id)

    def _new_open_bill(self, session: dict, customer_id: int | None = None) -> dict:
        number = session["next_id"]
        bid = f"b{number}"
        label = self.customer(customer_id)["name"] if customer_id else f"Bill {number}"
        bill = {"id": bid, "label": label, "customer_id": customer_id, "lines": [], "next_id": 1}
        session["next_id"] += 1
        session["active"] = bid
        session["order"].append(bid)
        session["bills"][bid] = bill
        return bill

    def _bill(self) -> dict:
        session = self._session()
        return session["bills"][session["active"]]

    def _save_bill(self, bill: dict) -> None:
        session = self._session()
        session["bills"][bill["id"]] = bill
        self._save_session(session)

    def _bill_public(self, bill: dict) -> dict:
        lines = self.bill_lines(bill)
        total = sum(line["line_paise"] for line in lines)
        cid = bill["customer_id"]
        return {"id": bill["id"], "label": bill["label"], "customer_id": bill["customer_id"],
                "customer_name": self.customer(cid)["name"] if cid and self.khata_unlocked else None,
                "items": lines, "total_paise": total, "total": total / 100, "count": len(lines)}

    def open_bill_state(self) -> tuple[dict, list[dict]]:
        """Return the active bill and ordered open bills for a feature read-back."""
        session = self._session()
        bills = [self._bill_public(session["bills"][bid]) for bid in session["order"]]
        return next(bill for bill in bills if bill["id"] == session["active"]), bills

    def _pending(self) -> dict | None:
        pending = self.db.get_kv("pending", shop_id=self.shop_id)
        return pending if self._question_is_current(pending) else None

    def _question_is_current(self, pending: dict | None) -> bool:
        return bool(pending and pending.get("opened_at")
                    and self.ctx.now() - parse_iso(pending["opened_at"]) < timedelta(minutes=2))

    def _set_pending(self, pending: dict | None) -> None:
        if pending is not None and "opened_at" not in pending:
            pending = dict(pending, opened_at=iso(self.ctx.now()))
        self.db.set_kv("pending", pending, shop_id=self.shop_id)

    def _suspended_questions(self) -> list[dict]:
        return [pending for pending in self.db.get_kv("pending_stack", [], shop_id=self.shop_id)
                if pending["kind"] != "fallback" and self._question_is_current(pending)]

    def _is_new_command(self, p: Parse, pending: dict) -> bool:
        if p.intent in {"unknown", "empty", "confirm", "deny", "cancel", "undo", "choose", "name"}:
            return False
        heard = canonical(p.transcript or p.heard)
        if any(heard == canonical(option[key]) for option in pending.get("options", [])
               for key in ("label", "send") if option.get(key)):
            return False
        if pending["kind"] == "price" and p.intent == "set_price":
            return p.items[0].name.casefold() != pending["item"]["name"].casefold()
        if pending["kind"] == "amount_choice" and self._selected_amount(p, pending) is not None:
            return False
        if pending["kind"] == "pack_quantity":
            pid = pending["product_id"]
            if p.intent == "add_items" and len(p.items) == 1 and p.items[0].product_id == pid:
                return False
        action = pending.get("action", {})
        if action.get("type") == "counter_batch":
            if action.get("prior_balance_row_id") and parse_close_answer(
                p.transcript or p.heard, p.extra.get("batch_language")
            ):
                return False
            if action.get("past_close") and p.intent == "counter_batch" and p.extra.get("close"):
                return False
            if action.get("close") and (p.intent.startswith("upi.") or p.intent in {
                "galla.opening", "galla.count", "galla.close", "galla.cash_addition", "galla.reconcile",
                "galla.close_update",
            }):
                return False
            if re.search(r"\b(?:entry|rakam chuno|naya khata)\b", heard) or (
                "DENY" in p.tags and p.intent not in {"command_chain", "counter_batch"}
            ):
                return False
        if pending["kind"] == "feature":
            question = pending["feature_kind"]
            if pending["feature"] == "galla" and question == "prior_balance" and parse_close_answer(
                p.transcript or p.heard, p.extra.get("batch_language")
            ):
                return False
            if (question in {"mode", "pay_mode"}
                    and re.fullmatch(r"(?:cash|nakad|nakd|upi|khata|khaata|udhaar)"
                                     r"(?: (?:se|mein|me))?(?: (?:bhara|diya|diye|paid))?", heard)):
                return False
            if pending["feature"] == "upi" and question == "target" and re.fullmatch(
                r"(?:यूपीआई|यू पी आई) चुन \d+", (p.transcript or p.heard).strip(" .!।?")
            ):
                return False
            if p.intent == "add_items" and question in {
                "customer", "classification_customer", "product", "item", "returned", "replacement",
            } and not p.tags & {"ADD", "WRITE"}:
                return False
        return True

    def _respond_in_dialogue(self, p: Parse) -> Reply:
        pending = self._pending()
        if pending and pending.get("action", {}).get("advances") and counter_batch.says_advance_yes(p.transcript or p.heard):
            p.intent = "confirm"
        stack = self._suspended_questions()
        if pending and self._is_new_command(p, pending):
            if pending["kind"] != "fallback":
                stack = [*stack, pending][-3:]
            self._set_pending(None)
        if p.intent == "cancel" and not pending and canonical(p.transcript or p.heard) in {"chhodo", "chodo"}:
            reply = Reply("Abhi koi sawaal nahi hai.", "अभी कोई सवाल नहीं है।")
        else:
            reply = self._respond(p)
        stack = [question for question in stack if self._question_still_relevant(question)]
        active = self._pending()
        if stack and active is None:
            previous = stack.pop()
            self._set_pending(previous)
            if self.khata_unlocked or not _protected_pending(previous):
                say = previous.get("say", previous["prompt"])
                reply = replace(reply, status="failed" if reply.status == "failed" else "asked", tone="ask",
                                text=f"{reply.text} Aur pehle wala sawaal: {previous['prompt']}",
                                say=f"{reply.say} और पहले वाला सवाल। {say}", actions=previous.get("options", []),
                                card=previous.get("card") or previous.get("write_review", {}).get("card") or reply.card)
        if stack != self.db.get_kv("pending_stack", [], shop_id=self.shop_id):
            self.db.set_kv("pending_stack", stack, shop_id=self.shop_id)
        return reply

    def _question_still_relevant(self, pending: dict) -> bool:
        name = pending.get("feature") or pending.get("action", {}).get("feature")
        feature = features.get(name) if name else None
        return feature.still_relevant(self.ctx, pending) if feature else True

    def _pending_public(self, p: dict | None) -> dict | None:
        if not p:
            return None
        public = {"kind": p["kind"], "prompt": p["prompt"], "options": p.get("options", [])}
        if "card" in p:
            public["card"] = p["card"]
        return public

    def push_undo(self, entry: dict) -> None:
        if self._batch_undo is not None:
            self._batch_undo.append(entry)
            return
        if self._command_undo_id is not None and "_command" not in entry:
            entry = dict(entry, _command=self._command_undo_id)
        stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
        stack.append(entry)
        self.db.set_kv("undo", stack[-10:], shop_id=self.shop_id)

    def _pop_undo(self) -> dict | None:
        stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
        if not stack:
            return None
        entry = stack.pop()
        self.db.set_kv("undo", stack, shop_id=self.shop_id)
        entry.setdefault("_command", None)
        return entry

    def _command_can_undo(self, owner: str | None) -> bool:
        if not owner or self._pending():
            return False
        stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
        return bool(stack and stack[-1].get("_command") == owner
                    and (self.khata_unlocked or not self._requires_khata(Parse("undo", 1, ""))))

    def _requires_khata(self, p: Parse) -> bool:
        if p.intent.startswith("nav."):
            return False
        if p.intent == "command_chain":
            return any(self._requires_khata(step) for step in p.extra["steps"])
        if "." in p.intent or p.extra.get("reply_feature") or p.intent in {
            "checkout_udhaar", "credit_amount", "record_payment", "balance_query", "all_dues", "send_reminder",
            "open_customer_bill", "sales_today", "counter_batch",
        }:
            return True
        if p.intent == "checkout_split" and any(part["mode"] == "udhaar" for part in p.extra["payments"]):
            return True
        if p.intent == "switch_bill":
            if p.ordinal is None:
                return True
            session = self._session()
            if 1 <= p.ordinal <= len(session["order"]):
                target = session["bills"][session["order"][p.ordinal - 1]]
                if target["customer_id"]:
                    return True
        pending = self._pending()
        if pending and not self._is_new_command(p, pending):
            if pending.get("action", {}).get("type") == "counter_batch":
                return True
            return p.intent not in {"deny", "cancel", "undo"} and _protected_pending(pending)
        if p.intent in {"undo", "cancel"}:
            stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
            if stack:
                entry = stack[-1]
                return bool("feature" in entry or entry.get("ledger_id") or entry.get("ledger_ids")
                            or entry.get("has_udhaar"))
        return False

    def ask(self, feature: str, kind: str, text: str, say: str, data: dict,
            options: list[dict] | None = None) -> Reply:
        self._set_pending({"kind": "feature", "feature": feature, "feature_kind": kind,
                           "data": data, "prompt": text, "say": say, "options": options or []})
        return Reply(text, say, "ask", actions=options or [], status="asked")

    def confirm(self, action: dict, text: str, say: str, card: dict | None = None) -> Reply:
        keys, notes, explicit = write_review.assess(self.ctx, action, card)
        readback = {"text": text, "say": say, "card": card, "keys": keys, "explicit": explicit}
        text, say = write_review.append_notes(text, say, notes)
        options = YES_NO
        if action.get("advances"):
            options = [dict(option, label="Haan, advance", send="haan, advance")
                       if option["send"] == "haan" else option for option in options]
        if confirmation_id := action.get("confirmation_id"):
            options = [dict(option, pending_id=confirmation_id) for option in options]
        self._set_pending({"kind": "confirm", "action": action, "prompt": text, "options": options,
                           "say": say, "write_review": readback})
        hl = {"type": "customer", "id": action["customer_id"]} if action.get("customer_id") else None
        return Reply(text, say, "ask", actions=options, highlight=hl, status="asked", card=card)

    def emit(self, event: str, **data) -> None:
        if self._command_events is not None:
            self._command_events.append(_public_event(event, data))
        for feature in features.FEATURES:
            feature.on_event(self.ctx, event, data)

    def _respond_with_events(self, p: Parse, events: list[dict], undo_owner: str) -> Reply:
        previous = self._command_events, self._command_undo_id
        self._command_events = events
        self._command_undo_id = undo_owner
        try:
            return self._respond_in_dialogue(p)
        finally:
            self._command_events, self._command_undo_id = previous

    # =====================================================================
    # The command entry point
    # =====================================================================
    def parse_command(self, text: str, matcher: Matcher, language: str | None = None) -> Parse:
        parsed = self._parse_command_once(text, matcher, language)
        if parsed.intent == "unknown" and not parsed.extra.get("clarify_money") and has_devanagari(text):
            roman = transliterate(rewrite(text, language))
            if roman != text:
                retry = self._parse_command_once(roman, matcher, language)
                if retry.intent != "unknown":
                    retry.transcript = text
                    return retry
        return parsed

    def _parse_command_once(self, text: str, matcher: Matcher, language: str | None) -> Parse:
        normalized = rewrite_customer_case(rewrite(text, language), matcher)
        corrected = correct_inline(normalized, matcher)
        core = parse_normalized(corrected, matcher)
        core.transcript = text
        if corrected != normalized and has_checkout_price_correction(normalized):
            core.extra["corrected_spoken_price"] = True
        if core.intent == "set_price":
            return core
        navigates = core.intent.startswith("nav.")
        if navigates and core.intent not in {"nav.online", "nav.khata"}:
            return core
        tokens = tokenize(corrected)
        words = [token for token in tokens if not token.sep]
        tags = set().union(*(tags_for(token.key) for token in words))
        feature_text = text if corrected == normalized and normalize_recognizer_text(text) == text else corrected
        utterance = features.Utterance(feature_text,
                                       tokens, words, tags, core, matcher, language, normalized=corrected)
        for feature in features.FEATURES:
            claim = feature.detect(utterance)
            if claim is None:
                continue
            if navigates:
                if claim.intent == "online.share" or (core.intent == "nav.khata"
                                                        and claim.intent == "staff.summary"
                                                        and claim.extra.get("strong") is True):
                    return claim
            elif claim.extra.get("strong") is True or core.intent in {"unknown", "show_unknown"}:
                if claim.intent == "staff.summary":
                    if core.intent == "record_payment" or (
                            core.intent == "balance_query" and core.customer and core.customer.ids):
                        continue
                return claim
        if core.intent in {"unknown", "show_unknown"} or (
            core.intent == "add_items" and "KITNA" in core.tags
            and all(item.value is None for item in core.items)
        ) or (
            core.intent == "checkout_udhaar" and core.tags == {"KHATA"}
            and not (core.customer or core.new_name or core.items or core.amount is not None)
        ):
            return rules.infer(core, words, matcher)
        return core

    def _parse_chain(self, text: str, matcher: Matcher, language: str | None) -> Parse | None:
        parts = split_clauses(text, language)
        if len(parts) < 2:
            return None
        first = self.parse_command(parts[0], matcher, language)
        if not first.intent.startswith("nav."):
            return None
        tail = ", ".join(parts[1:])
        if batch := counter_batch.propose(self, tail, matcher, language):
            steps = [first, Parse("counter_batch", 1, tail, extra=batch)]
        else:
            steps = [first, *(self.parse_command(part, matcher, language) for part in parts[1:])]
        return Parse("command_chain", min(step.confidence for step in steps), text, extra={"steps": steps})

    def handle(self, text: str, source: str = "text", request_id: str | None = None,
               language: str | None = None, *, pending_id: str | None = None) -> dict:
        with self.db.lock, self.db.transaction():
            if request_id is not None:
                prior = self.db.one("SELECT result_json FROM voice_commands WHERE shop_id = ? AND request_id = ?",
                                    (self.shop_id, request_id))
                if prior is not None:
                    result = json.loads(prior["result_json"])
                    protected = result.pop("_requires_khata", True)
                    result["undo_available"] = self._command_can_undo(result.pop("_undo_owner", None))
                    result.setdefault("events", [])
                    result.setdefault("filtered", [])
                    if not self.khata_unlocked:
                        if protected:
                            return self._result(Parse("locked", 1, ""), "", _locked_reply())
                        result["state"] = _locked_state(result["state"])
                        result["events"] = _locked_events(result["events"])
                    return result
            text = (text or "").strip()[:500]
            clean, filtered, noise_only = split_chatter(text)
            if noise_only:
                return self._result(Parse("chatter_noise", 1, clean), text, Reply(
                    "Yeh baat-cheet lagi, kuch nahi likha.", "यह बातचीत लगी, कुछ नहीं लिखा।", "warn", status="failed",
                ), filtered=filtered)
            events = []
            undo_owner = uuid4().hex
            pending = self._pending()
            if pending_id is not None and (pending or {}).get("action", {}).get("confirmation_id") != pending_id:
                protected = True
                p = Parse("stale_confirmation", 1, text)
                reply = Reply("Sawaal badal gaya. Naya sawaal dekh lijiye.",
                              "सवाल बदल गया। नया सवाल देख लीजिए।", "warn", status="failed")
            else:
                matcher = Matcher(self.products(), self.customers())
                batch_pending = (pending or {}).get("action", {}).get("type") == "counter_batch"
                chain = self._parse_chain(clean, matcher, language) if source != "share" else None
                batch = (counter_batch.propose(self, clean, matcher, language)
                         if not chain and source != "share" else None)
                if source in {"voice", "stt"} and ambiguous_tea_utterance(clean, language):
                    p = Parse("stock.tea_ghee", 1, clean)
                else:
                    p = chain or (Parse("counter_batch", 1, clean, extra=batch) if batch is not None
                                  else self.parse_command(clean, matcher, language))
                p = self._route_empty_checkout(p, matcher)
                if batch_pending or (pending or {}).get("feature_kind") == "prior_balance":
                    p.extra["batch_language"] = language
                used_ai = False
                if (p.intent == "unknown" and not p.extra.get("clarify_money")
                        and (pending or {}).get("kind") != "price" and not batch_pending
                        and self.khata_unlocked and ai.enabled()):
                    rewritten = ai.rewrite(clean, self.products(), self.customers())
                    if rewritten:
                        p2 = parse(rewritten, matcher)
                        if p2.intent != "unknown":
                            p, used_ai = self._route_empty_checkout(p2, matcher), True
                            p.confidence = round(min(p.confidence, 0.8), 2)
                p.transcript = clean
                protected = self._requires_khata(p)
                reply = (_locked_reply() if protected and not self.khata_unlocked and chain is None
                         else self._respond_with_events(p, events, undo_owner))
                protected = protected or (self.khata_unlocked and _protected_pending(self._pending()))
                if self.khata_unlocked and (p.intent == "nav.khata" or (
                    chain and any(step.intent == "nav.khata" for step in chain.extra["steps"])
                )):
                    protected = True  # The navigation reply includes private balances.
                if used_ai and reply.status != "failed":
                    reply.text += "  (AI se samjha)"
            command_id = self.db.run(
                "INSERT INTO voice_commands (shop_id, request_id, heard, source, language, intent, confidence,"
                " status, reply, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.shop_id, request_id, text or "—", source, language, p.intent, p.confidence,
                 reply.status, reply.text, iso(now())),
            )
            result = self._result(p, text, reply, events, filtered=filtered,
                                  undo_available=self._command_can_undo(undo_owner))
            if request_id is not None:
                self.db.run("UPDATE voice_commands SET result_json = ? WHERE shop_id = ? AND id = ?",
                            (json.dumps(dict(result, _requires_khata=protected, _undo_owner=undo_owner), ensure_ascii=False),
                             self.shop_id, command_id))
            return result

    def _result(self, p: Parse, text: str, reply: Reply, events: list[dict] | None = None, *,
                filtered: list[str] | None = None, undo_available: bool = False) -> dict:
        events = events or []
        public_reply = {"text": reply.text, "say": reply.say, "tone": reply.tone}
        if reply.navigate is not None:
            public_reply["navigate"] = reply.navigate
        return {
            "ok": reply.status != "failed", "intent": p.intent, "confidence": p.confidence, "heard": text,
            "status": reply.status, "reply": public_reply,
            "actions": reply.actions, "link": reply.link, "highlight": reply.highlight, "card": reply.card,
            "filtered": filtered or [],
            "events": events if self.khata_unlocked else _locked_events(events),
            "undo_available": undo_available,
            "state": self.state(),
        }

    def _respond(self, p: Parse) -> Reply:
        if p.intent == "command_chain":
            return self._respond_chain(p.extra["steps"])
        if p.intent.startswith("nav."):
            view = p.intent.removeprefix("nav.")
            if view == "tour":
                return Reply("Demo shuru kar raha hoon.", "डेमो शुरू कर रहा हूँ।", navigate="tour")
            if view == "khata" and self.khata_unlocked:
                return self._khata_overview()
            label, spoken, _ = SCREENS[view]
            return Reply(f"{label} khol diya.", f"{spoken} खोल दिया।", navigate=view)
        if p.intent == "briefing.morning":
            return features.get("briefing").handle(self.ctx, p)
        pending = self._pending()
        if p.intent == "counter_batch":
            previous = (pending or {}).get("action", {})
            if previous.get("past_close") and p.extra.get("close"):
                return counter_batch.review(self, dict(p.extra, day=previous["day"], past_close=True))
            return counter_batch.review(self, p.extra)
        if pending and pending.get("action", {}).get("type") == "counter_batch":
            action = pending["action"]
            if pending["card"]["type"] == "galla.batch":
                return counter_batch.review(self, action)
            if action.get("close") and p.intent in {"galla.opening", "galla.count"}:
                row = next((row for row in action["rows"] if row["kind"] == p.extra["kind"]), None)
                if row and p.extra["amount_paise"] is not None:
                    return counter_batch.review(self, dict(action, rows=[
                        dict(entry, amount_paise=p.extra["amount_paise"]) if entry is row else entry
                        for entry in action["rows"]
                    ]))
            if action.get("close") and (p.intent.startswith("upi.") or
                                       p.intent in {"galla.close", "galla.cash_addition", "galla.reconcile", "galla.close_update"}):
                return features.get(p.intent.partition(".")[0]).handle(self.ctx, p)
            if action.get("close") and pending["card"].get("shortfall"):
                from .features.galla import answer_close_shortfall

                if answer := answer_close_shortfall(self.ctx, pending, p):
                    return answer
            correction = counter_batch.edit(self, pending, p.transcript or p.heard, p.extra.get("batch_language"))
            if correction is not None:
                p.intent = "counter_batch_edit"
                return correction
            if p.intent in {"confirm", "deny", "cancel", "undo"}:
                answer = self._answer_pending(p, pending)
                if answer is not None:
                    return answer
            return Reply(pending["prompt"], "गल्ले की एंट्रियाँ देखिए।",
                         "ask", actions=pending["options"], status="asked", card=pending["card"])
        if pending:
            if (pending["kind"] == "confirm" and p.intent == "unknown"
                    and "CONFIRM" in p.tags and "DENY" not in p.tags
                    and not p.items and p.customer is None and p.amount is None):
                p.intent, p.confidence = "confirm", 0.8  # "haan bhaiya jaldi likho" is still a yes
            if pending["kind"] == "confirm" and p.intent in ("unknown", "empty"):
                # Not understood: keep the yes/no question open instead of silently dropping it.
                options = pending.get("options") or []
                return Reply(f"Samajh nahi aaya. {pending.get('prompt', '')} 'Haan' ya 'nahi' boliye.".replace("  ", " "),
                             "समझ नहीं आया। हाँ या नहीं बोलिए।", "ask", actions=options, status="asked")
            answer = self._answer_pending(p, pending)
            if answer is not None:
                if p.intent in ("unknown", "add_items", "empty") and pending["kind"] != "confirm":
                    # log it as what it was: an answer to our question
                    p.intent = {"choose": "choose", "name": "name", "price": "price"}.get(pending["kind"], p.intent)
                    p.confidence = max(p.confidence, 0.85)
                return answer
            self._set_pending(pending)
            return Reply(pending["prompt"], pending.get("say", pending["prompt"]), "ask",
                         actions=pending.get("options", []), status="asked",
                         card=pending.get("card") or pending.get("write_review", {}).get("card"))
        if choice := self._review_merged_amount(p):
            return choice
        if "." in p.intent:
            feature = features.get(p.intent.partition(".")[0])
            if feature is not None:
                reply = feature.handle(self.ctx, p)
                if reply is not None:
                    return reply
            return self._do_unknown(p)
        handler = getattr(self, f"_do_{p.intent}", None)
        if handler is None:
            return self._do_unknown(p)
        return handler(p)

    def _route_empty_checkout(self, p: Parse, matcher: Matcher | None = None) -> Parse:
        if p.intent not in {"checkout_paid", "checkout_udhaar", "all_dues"} or self._bill()["lines"]:
            return p
        if p.intent == "checkout_udhaar" and p.items:
            return p  # The same utterance supplies the items before check-out.
        pending = self._pending()
        if pending and not self._is_new_command(p, pending):
            return p
        words = [word for word in tokenize(p.heard) if not word.sep]
        if "KHATA" in p.tags or "UDHAAR" in p.tags:
            if p.customer and p.amount is None and not p.tags & {"WRITE", "PAY_VERB", "GOT", "STRONG_PAY"}:
                return replace(p, intent="balance_query", extra=dict(p.extra, open_statement=True))
            if not p.customer and canonical(p.heard) in {
                canonical("udhaar kitna"), canonical("khata total"), canonical("उधार कितना"), canonical("खाता टोटल"),
            }:
                return replace(p, intent="nav.khata")
        if p.intent == "all_dues":
            return p
        return rules.infer(replace(p, intent="unknown", items=[], product_ids=[]), words,
                           matcher or Matcher(self.products(), self.customers()))

    def _respond_chain(self, steps: list[Parse]) -> Reply:
        replies = [self._respond(steps[0])]
        if pending := self._pending():
            # A chain may change screens while a review is open. Answers are separate turns.
            if not self.khata_unlocked and _protected_pending(pending):
                replies.append(_locked_reply())
            else:
                replies.append(Reply(pending["prompt"], "पहले खुले सवाल का जवाब दीजिए।",
                                     "ask", actions=pending["options"], status="asked", card=pending.get("card")))
        else:
            customer = None
            for step in steps[1:]:
                step = self._route_empty_checkout(step)
                if step.intent in {"confirm", "deny", "cancel", "undo", "choose"}:
                    break
                if not self.khata_unlocked and self._requires_khata(step):
                    replies.append(_locked_reply())
                    break
                if step.intent == "send_reminder" and not step.customer and not step.new_name:
                    step = replace(step, customer=customer)
                reply = self._respond(step)
                replies.append(reply)
                if reply.status != "done" or reply.link:
                    break
                customer = step.customer if step.intent == "balance_query" and reply.highlight else None
        navigate = next(reply.navigate for reply in reversed(replies) if reply.navigate is not None)
        return replace(replies[-1], navigate=navigate,
                       text=" ".join(reply.text for reply in replies),
                       say=" ".join(reply.say for reply in replies))

    # =====================================================================
    # Answering a question we asked
    # =====================================================================
    def _review_merged_amount(self, p: Parse) -> Reply | None:
        if p.intent not in {"record_payment", "credit_amount"} or p.amount is None or p.full:
            return None
        transcript = (p.transcript or p.heard).translate(_DEVANAGARI_DIGITS)
        for match in _MERGED_RUPEES.finditer(transcript):
            if int(match[0]) != p.amount:
                continue
            whole = _positive_paise(p.amount)
            joined = _positive_paise(int(match[1]) + int(match[2]))
            if whole is None or joined is None:
                return None
            amounts = [whole, joined]
            following = next((token for token in tokenize(transcript[match.end():]) if not token.sep), None)
            if following and (tags_for(following.key) & {"PAYMODE", "STRONG_PAY"}
                              or following.roman in {"paid", "pay", "payment"}):
                head = _positive_paise(int(match[1]))
                if head is not None:
                    amounts.insert(0, head)
            text = f"Kaunsi rakam thi, {' ya '.join(money(amount) for amount in amounts)}?"
            say = f"कौन सी रकम थी, {' या '.join(money_say(amount) for amount in amounts)}?"
            options = [{"label": money(amount), "send": money(amount)} for amount in amounts]
            action = ({"type": "payment", "pay_mode": p.pay_mode or "cash"}
                      if p.intent == "record_payment" else {"type": "credit"})
            self._set_pending({"kind": "amount_choice", "action": action, "amounts": amounts,
                               "prompt": text, "say": say, "options": options,
                               "customer": asdict(p.customer) if p.customer else None,
                               "new_name": asdict(p.new_name) if p.new_name else None})
            return Reply(text, say, "ask", actions=options, status="asked")
        return None

    @staticmethod
    def _selected_amount(p: Parse, pending: dict) -> int | None:
        amounts = pending["amounts"]
        if p.ordinal and 1 <= p.ordinal <= len(amounts):
            return amounts[p.ordinal - 1]
        rupees = _spoken_price(p.transcript or p.heard)
        amount = _positive_paise(rupees)
        return amount if amount in amounts else None

    def _answer_pending(self, p: Parse, pending: dict) -> Reply | None:
        kind = pending["kind"]
        if (kind == "feature" and pending["feature"] == "galla" and pending["feature_kind"] == "prior_balance"
                and parse_close_answer(p.transcript or p.heard, p.extra.get("batch_language"))):
            self._set_pending(None)
            return features.get("galla").answer(self.ctx, pending, p)
        if p.intent in ("deny", "cancel", "undo"):
            if pending.get("action", {}).get("close"):
                from .features.galla import cancel_close

                cancel_close(self.ctx, pending["action"])
            self._set_pending(None)
            return Reply("Theek hai, kuch nahi likha.", "ठीक है, कुछ नहीं लिखा।", "ok")
        if kind == "amount_choice":
            amount = self._selected_amount(p, pending)
            if amount is None:
                return Reply(pending["prompt"], pending["say"], "ask", actions=pending["options"], status="asked")
            self._set_pending(None)
            p.intent, p.confidence = "amount_choice", 1.0
            p.customer = CustomerRef(**pending["customer"]) if pending["customer"] else None
            p.new_name = CustomerRef(**pending["new_name"]) if pending["new_name"] else None
            return self._with_customer(p, dict(pending["action"], amount_paise=amount))
        if kind == "pack_quantity":
            return self._answer_pack_quantity(p, pending)
        if kind == "feature":
            feature = features.get(pending["feature"])
            self._set_pending(None)
            return feature.answer(self.ctx, pending, p) if feature else None
        if kind == "fallback":
            heard = canonical(p.transcript or p.heard)
            choice = next((key for key in pending["choices"]
                           if heard in {FALLBACK_OPTIONS[key][0].lower(), FALLBACK_OPTIONS[key][1]}), None)
            if choice is not None:
                return self._follow_fallback(choice, pending)
            return None
        if kind == "fallback_amount":
            if p.intent == "unknown" and (amount := _spoken_price(p.heard)) is not None:
                return self._follow_fallback(pending["choice"], dict(pending, amount=amount))
            return None
        if kind == "confirm":
            if p.intent == "confirm":
                if pending["action"].get("type") == "counter_batch" and not pending["action"]["ready"]:
                    return counter_batch.review(self, pending["action"])
                action = pending["action"]
                if action.get("advances") and not counter_batch.says_advance_yes(p.transcript or p.heard):
                    return Reply(pending["prompt"], pending["say"], "ask", actions=pending["options"],
                                 status="asked", card=pending.get("card") or pending["write_review"]["card"])
                reviewed = pending.get("write_review", {})
                card = reviewed.get("card")
                keys, _, explicit = write_review.assess(self.ctx, action, card)
                if set(keys) - set(reviewed.get("keys", [])):
                    if action.get("close"):
                        return counter_batch.review(self, action)
                    if action.get("confirmation_id"):
                        action = dict(action, confirmation_id=uuid4().hex)
                        if card and "pending_id" in card:
                            card = dict(card, pending_id=action["confirmation_id"])
                    reply = self.confirm(action, reviewed.get("text", pending["prompt"]),
                                         reviewed.get("say", "क्या लिख दूँ?"), card)
                    if pending.get("card"):
                        self._set_pending(dict(self._pending(), card=reply.card))
                    return reply
                if (explicit or reviewed.get("explicit")) and not any(
                    token.roman in EXPLICIT_YES for token in tokenize(p.heard)
                ):
                    return Reply(f"{pending['prompt']} Haan boliye.", "लिखने के लिए हाँ बोलिए।", "ask",
                                 actions=pending["options"], status="asked", card=card)
                self._set_pending(None)
                if action.get("type") == "credit" and action.get("new_name"):
                    ids, _ = self._spoken_customer(action["new_name_hi"])
                    if ids:
                        checked = {key: value for key, value in action.items() if key not in {"new_name", "new_name_hi"}}
                        return (self._ask_choose(checked, ids) if len(ids) > 1
                                else self._proceed(dict(checked, customer_id=ids[0])))
                return self._run_action(action)
            return None
        if kind == "choose":
            option = pending.get("new_option")
            if option and canonical(p.transcript or p.heard) == canonical(option):
                return self._confirm_new_customer(pending["action"], CustomerRef(**pending["suggested_name"]))
            cid = self._pick(p, pending["candidates"])
            if cid is None:
                if "suggested_name" in pending:
                    return Reply(pending["prompt"], pending["say"], "ask",
                                 actions=pending["options"], status="asked")
                if p.customer and set(p.customer.ids) & set(pending["candidates"]):
                    return self._ask_choose(pending["action"], sorted(set(p.customer.ids) & set(pending["candidates"])))
                return None
            self._set_pending(None)
            return self._proceed(dict(pending["action"], customer_id=cid))
        if kind == "name":
            if p.intent == "confirm":
                return Reply(f"{pending['prompt']} Naam boliye.", "नाम बोलिए।", "ask", status="asked")
            # A name we do not know, said on its own ("Raju"): offer a new khata.
            if p.intent == "unknown":
                heard = p.transcript or p.heard
                ids, name_words = self._spoken_customer(heard)
                if ids:
                    self._set_pending(None)
                    return (self._ask_choose(pending["action"], ids) if len(ids) > 1
                            else self._proceed(dict(pending["action"], customer_id=ids[0])))
                if 1 <= len(name_words) <= 2 and all(t.roman.isalpha() for t in name_words):
                    ref = CustomerRef([], pretty_name(name_words), " ".join(t.raw for t in name_words), 0.7)
                    self._set_pending(None)
                    return self._with_customer(Parse("name", 0.7, heard, new_name=ref), pending["action"])
            return None
        if kind == "price":
            draft = pending["item"]
            if p.intent == "set_price":
                item = p.items[0]
                if item.name.casefold() == draft["name"].casefold():
                    return self._confirm_price(item, p.amount, draft=draft)
                return None
            if p.intent not in {"unknown", "confirm", "empty"}:
                return None
            quote = parse_price_answer(p.heard)
            if quote is None:
                return Reply(pending["prompt"], f"{draft['name_hi']} का दाम रुपये में बोलिए।",
                             "ask", status="asked")
            price, unit, factor = quote
            item = ItemReq(draft.get("product_id"), draft["name"], draft["name_hi"],
                           unit=unit or draft.get("price_unit") or draft.get("unit"), factor=factor,
                           catalog=draft.get("catalog"))
            return self._confirm_price(item, price, draft=draft)
        return None

    def _proceed(self, action: dict) -> Reply:
        """The customer is now known: money is read back first, questions are answered."""
        if "feature" in action:
            if action.get("confirm_customer", True):
                return self._confirm_feature_customer(action)
            return self._run_action(action)
        if action["type"] in {"udhaar_bill", "split_bill"}:
            return self._confirm_checkout(action)
        if action["type"] in ("credit", "payment"):
            if action.get("full"):
                action = dict(action, amount_paise=self.balance(action["customer_id"]))
                if action["amount_paise"] <= 0:
                    return self._say_balance(action["customer_id"])
            return self._confirm(action)
        return self._run_action(action)

    def _pick(self, p: Parse, candidates: list[int]) -> int | None:
        if p.ordinal and 1 <= p.ordinal <= len(candidates):
            return candidates[p.ordinal - 1]
        ids, _ = self._spoken_customer(p.transcript or p.heard)
        hits = [cid for cid in ids if cid in candidates]
        return hits[0] if len(hits) == 1 else None

    def _spoken_customer(self, heard: str) -> tuple[list[int], list[Token]]:
        return Matcher([], self.customers()).spoken_customer(heard)

    def _ask_choose(self, action: dict, ids: list[int]) -> Reply:
        names = [self.customer(c)["name"] for c in ids]
        names_hi = [self.customer(c)["name_hi"] for c in ids]
        first = names[0].split()[0]
        what, what_hi = self._action_phrase(action)
        options = [{"label": n, "send": n} for n in names]
        self._set_pending({"kind": "choose", "candidates": ids, "action": action,
                           "prompt": f"Kaun se {first}?", "options": options})
        return Reply(f"Kaun se {first} — {' ya '.join(names)}? {what}",
                     f"कौन से {names_hi[0].split()[0]}? {' या '.join(names_hi)}? {what_hi}",
                     "ask", actions=options, status="asked")

    def _action_phrase(self, action: dict) -> tuple[str, str]:
        kind = action.get("type")
        amt = action.get("amount_paise")
        if kind == "udhaar_bill":
            return f"({money(amt)} udhaar likhna hai)", f"({money_say(amt)} उधार लिखना है)"
        if kind == "split_bill":
            return f"({money(amt)} udhaar likhna hai)", f"({money_say(amt)} उधार लिखना है)"
        if kind == "credit":
            return f"({money(amt)} udhaar likhna hai)", f"({money_say(amt)} उधार लिखना है)"
        if kind == "payment" and action.get("full"):
            return "(poora hisaab jama karna hai)", "(पूरा हिसाब जमा करना है)"
        if kind == "payment":
            return f"({money(amt)} jama karna hai)", f"({money_say(amt)} जमा करना है)"
        return "", ""

    # =====================================================================
    # Who is the customer? (shared by every khata action)
    # =====================================================================
    def resolve_customer(self, p: Parse, action: dict, confirm: bool = True) -> Reply:
        return self._with_customer(p, dict(action, confirm_customer=confirm))

    def _confirm_new_customer(self, action: dict, ref: CustomerRef) -> Reply:
        action = dict(action, customer_id=None, new_name=ref.name, new_name_hi=ref.name_raw or ref.name)
        if "feature" in action:
            return self._confirm_feature_customer(action)
        if action["type"] == "open_customer_bill":
            return self.confirm(action, f"{ref.name} ka khata kholkar bill banaun?",
                                f"{action['new_name_hi']} का खाता खोलकर बिल बनाऊँ?")
        if action["type"] in {"udhaar_bill", "split_bill"}:
            return self._confirm_checkout(action)
        return self._confirm(action)

    def _ask_customer_suggestion(self, action: dict, ref: CustomerRef, ids: list[int]) -> Reply:
        names = [self.customer(cid)["name"] for cid in ids]
        names_hi = [self.customer(cid)["name_hi"] for cid in ids]
        options = [{"label": name, "send": name} for name in names]
        name_hi = ref.name_raw or ref.name
        prompt = f"{ref.name} naam ka khata nahi mila. {' ya '.join(names)}?"
        say = f"{name_hi} नाम का खाता नहीं मिला। {' या '.join(names_hi)}?"
        new_option = None
        if _allows_new_customer(action):
            new_option = f"Naya khata {ref.name}"
            options.append({"label": new_option, "send": new_option})
            prompt += f" Ya naya khata {ref.name}?"
            say += f" या नया खाता {name_hi}?"
        self._set_pending({"kind": "choose", "candidates": ids, "action": action,
                           "prompt": prompt, "say": say, "options": options,
                           "suggested_name": asdict(ref), "new_option": new_option})
        return Reply(prompt, say, "ask", actions=options, status="asked")

    def _with_customer(self, p: Parse, action: dict) -> Reply:
        """Resolve the customer for `action`, asking if needed, then confirm or run it."""
        ref: CustomerRef | None = p.customer
        if ref and len(ref.ids) > 1:
            return self._ask_choose(action, ref.ids)
        if ref and len(ref.ids) == 1:
            return self._proceed(dict(action, customer_id=ref.ids[0]))
        if p.new_name:
            ids = (Matcher([], self.customers()).customer_suggestions(p.new_name.name_raw or p.new_name.name)
                   if action.get("type") != "credit" else [])
            if ids:
                return self._ask_customer_suggestion(action, p.new_name, ids)
            if _allows_new_customer(action):
                return self._confirm_new_customer(action, p.new_name)
            return Reply(f"'{p.new_name.name}' naam ka koi khata nahi mila.",
                         f"{p.new_name.name_raw or p.new_name.name} नाम का कोई खाता नहीं मिला।", "warn", status="failed")
        if action.get("customer_id"):
            return self._proceed(action)
        prompt = {"udhaar_bill": ("Kiske khaate mein likhun?", "किसके खाते में लिखूँ?"),
                  "credit": ("Kiske naam udhaar likhun?", "किसके नाम उधार लिखूँ?"),
                  "payment": ("Kisne paise diye?", "किसने पैसे दिए?"),
                  "balance": ("Kiska hisaab dekhun?", "किसका हिसाब देखूँ?"),
                  "split_bill": ("Kiske khaate mein likhun?", "किसके खाते में लिखूँ?"),
                  "open_customer_bill": ("Kiska bill banaun?", "किसका बिल बनाऊँ?"),
                  "switch_bill": ("Kiska bill kholun?", "किसका बिल खोलूँ?"),
                  "reminder": ("Kisko reminder bhejun?", "किसको रिमाइंडर भेजूँ?")}.get(
                      action.get("type"), ("Kis grahak ke liye?", "किस ग्राहक के लिए?"))
        self._set_pending({"kind": "name", "action": action, "prompt": prompt[0], "options": []})
        return Reply(f"{prompt[0]} Naam boliye.", f"{prompt[1]} नाम बोलिए।", "ask", status="asked")

    def _confirm_feature_customer(self, action: dict) -> Reply:
        if "new_name" in action:
            text = f"{action['new_name']} ka naya khata kholun?"
            say = f"{action['new_name_hi']} का नया खाता खोलूँ?"
        else:
            c = self.customer(action["customer_id"])
            text = f"{c['name']} ke liye karun?"
            say = f"{c['name_hi']} के लिए करूँ?"
        if action.get("text") and action.get("say"):
            text += f" {action['text']}"
            say += f" {action['say']}"
        return self.confirm(action, text, say, action.get("card"))

    def _confirm(self, action: dict) -> Reply:
        text, say = self.credit_readback(action)
        if action.get("note") == "Kal ki jama":
            text += " Note: kal ki jama."
            say += " नोट: कल की जमा।"
        return self.confirm(action, text, say)

    def credit_readback(self, action: dict) -> tuple[str, str]:
        amt = action.get("amount_paise", 0)
        if "new_name" in action:
            name, name_hi = action["new_name"], action["new_name_hi"]
            if action["type"] == "payment":
                text = f"{name} ka naya khata kholkar {money(amt)} advance jama karun?"
                say = f"{name_hi} का नया खाता खोलकर {money_say(amt)} एडवांस जमा करूँ?"
            else:
                text = f"Naya khata {name}, {money(amt)} udhaar likhun?"
                say = f"नया खाता {name_hi}, {money_say(amt)} उधार लिखूँ?"
        else:
            c = self.customer(action["customer_id"])
            bal = self.balance(c["id"])
            if action["type"] == "credit":
                text = f"{c['name']} ke khaate mein {money(amt)} likhun?"
                say = f"{c['name_hi']} के खाते में {money_say(amt)} लिखूँ?"
                if bal > 0:
                    text += f" Pehle se {money(bal)} baaki hai."
                    say += f" पहले से {money_say(bal)} बाकी है।"
            else:  # payment
                text = f"{c['name']} se {money(amt)} jama karun?"
                say = f"{c['name_hi']} से {money_say(amt)} जमा करूँ?"
                if bal <= 0:
                    text += f" Unka kuch baaki nahi hai, poora {money(amt)} advance jama hoga."
                    say += f" उनका कुछ बाकी नहीं है, पूरा {money_say(amt)} एडवांस जमा होगा।"
                elif amt > bal:
                    text += f" Unka sirf {money(bal)} baaki hai; {money(amt - bal)} advance jama hoga."
                    say += f" उनका सिर्फ़ {money_say(bal)} बाकी है, {money_say(amt - bal)} एडवांस जमा होगा।"
                else:
                    text += f" Baaki {money(bal - amt)} bachega."
                    say += f" बाकी {money_say(bal - amt)} बचेगा।"
        if action["type"] == "credit":
            text, say = self._add_confirm_notes(action, text, say)
        return text, say

    def record_confirmed_credit(self, action: dict) -> Reply:
        if action.get("type") not in {"credit", "payment"}:
            raise InvalidRecord("unknown ledger entry type")
        return self._run_action(action)

    def record_confirmed_payment(self, customer_id: int, amount_paise: int, pay_mode: str,
                                 note: str, ref: str | None = None) -> int:
        """Record a payment after read-back and return its durable ledger ID."""
        with self.db.lock, self.db.transaction():
            customer = self.customer(customer_id)
            entry_id = credit.record(self.ctx, customer_id, "payment", amount_paise, note, pay_mode=pay_mode, ref=ref)
            self.push_undo({"type": "ledger", "ledger_id": entry_id,
                            "label": f"{money(amount_paise)} jama ({customer['name']})"})
            return entry_id

    record_payment = record_confirmed_payment

    def record_confirmed_payments(self, payments: list[dict]) -> list[int]:
        """Record reviewed khata payments together and return their IDs in input order."""
        if not payments:
            return []
        with self.db.lock:
            events = self._command_events
            start = len(events) if events is not None else 0
            try:
                with self.db.transaction(savepoint=True):
                    ctx = self.ctx
                    at = ctx.now()
                    ids = [
                        credit.record(ctx, payment["customer_id"], "payment", payment["amount_paise"],
                                      payment.get("note") or "Paise jama", at=at,
                                      pay_mode=payment["pay_mode"], ref=payment.get("ref"))
                        for payment in payments
                    ]
                    self.push_undo({"type": "ledger_batch", "ledger_ids": ids, "label": "Jama payments"})
                return ids
            except BaseException:
                if events is not None:
                    del events[start:]
                raise

    def _add_confirm_notes(self, action: dict, text: str, say: str) -> tuple[str, str]:
        for feature in features.FEATURES:
            for note, note_hi in feature.confirm_notes(self.ctx, action):
                text += f"\n{note}"
                say += f"\n{note_hi}"
        return text, say

    def _run_action(self, action: dict) -> Reply:
        if "feature" in action:
            feature = features.get(action["feature"])
            if feature is None:
                return self._do_unknown(Parse("unknown", 0, ""))
            if not action.get("new_name") or action.get("customer_id"):
                return feature.confirmed(self.ctx, action)
            try:
                with self._batch_transaction():
                    reply = feature.confirmed(self.ctx, self._with_new_customer(action))
                    if reply.status == "failed":
                        raise _AbortBatch(reply)
                    return reply
            except _AbortBatch as aborted:
                return aborted.reply
        kind = action.get("type")
        if kind == "counter_batch":
            return self._apply_counter_batch(action)
        if kind == "add_checked":
            if action.get("open_bill_id", self._bill()["id"]) != self._bill()["id"]:
                return self._changed_bill_reply()
            items = [ItemReq(**item) for item in action["items"]]
            if action.get("checkout"):
                p = Parse("checkout_udhaar", 1, "", items=items,
                          customer=CustomerRef(**action["customer"]) if action.get("customer") else None,
                          new_name=CustomerRef(**action["new_name_ref"]) if action.get("new_name_ref") else None,
                          extra={"corrected_spoken_price": action.get("corrected_spoken_price", False)})
                return self._start_udhaar_checkout(p, action.get("spoken_amount_paise"))
            return self._add_to_bill(items)
        if kind == "edit_checked":
            if action.get("open_bill_id", self._bill()["id"]) != self._bill()["id"]:
                return self._changed_bill_reply()
            return self._set_line_qty(action["product_id"], action["qty"], measured=action.get("measured", False))
        if kind == "set_price":
            return self._apply_price(action)
        if kind in {"udhaar_bill", "split_bill", "paid_bill"}:
            return self._finish_checkout(action)
        action = self._with_new_customer(action)
        cid = action.get("customer_id")
        if kind in {"open_customer_bill", "switch_bill"}:
            return self._select_customer_bill(cid, create=kind == "open_customer_bill")
        c = self.customer(cid)
        if kind == "credit":
            amt = action["amount_paise"]
            lid = credit.record(self.ctx, cid, "credit", amt, action.get("note") or "Udhaar likha")
            self.push_undo({"type": "ledger", "ledger_id": lid, "label": f"{money(amt)} udhaar ({c['name']})"})
            bal = self.balance(cid)
            return Reply(f"Likh diya: {c['name']} ke khaate mein {money(amt)}. Ab kul {money(bal)} baaki.",
                         f"लिख दिया। {c['name_hi']} का अब कुल {money_say(bal)} बाकी है।",
                         highlight={"type": "customer", "id": cid})
        if kind == "payment":
            amt = action["amount_paise"]
            self.record_confirmed_payment(cid, amt, action.get("pay_mode") or "cash",
                                          action.get("note") or "Paise jama", action.get("ref"))
            bal = self.balance(cid)
            if bal > 0:
                tail, tail_hi = f"Ab {money(bal)} baaki.", f"अब {money_say(bal)} बाकी है।"
            elif bal < 0:
                tail, tail_hi = (f"Khata saaf, aur {money(-bal)} advance jama hai.",
                                 f"खाता साफ़, और {money_say(-bal)} एडवांस जमा है।")
            else:
                tail, tail_hi = "Khata saaf ho gaya.", "खाता साफ़ हो गया।"
            return Reply(f"{money(amt)} jama kar liye. {tail}", f"{money_say(amt)} जमा कर लिए। {tail_hi}",
                         highlight={"type": "customer", "id": cid})
        if kind == "balance":
            reply = self._say_balance(cid)
            return replace(reply, navigate="khata") if action.get("open_statement") else reply
        if kind == "reminder":
            return self._reminder(cid)
        return Reply("Ye kaam abhi nahi hota.", "यह काम अभी नहीं होता।", "error", status="failed")

    def _apply_counter_batch(self, action: dict) -> Reply:
        from .features.galla import close_evidence, close_message, day_start, reverse_cash, save_close

        at = self.ctx.now()
        expected_day = day_start(at).date() - timedelta(days=1 if action.get("past_close") else 0)
        if action["day"] is not None and action["day"] != expected_day.isoformat():
            return Reply("Din badal gaya. Aaj ka hisaab phir boliye.", "दिन बदल गया। आज का हिसाब फिर बोलिए।",
                         "warn", status="failed")
        kinds = {row["kind"] for row in action["rows"]}
        opening = counter_batch.opening_snapshot(self, action["day"] if action.get("close") else None)
        if kinds & {"opening", "count"} and opening != action.get("opening"):
            return counter_batch.review(self, action)
        if action.get("close"):
            evidence = close_evidence(self.ctx, action["day"], at, action["rows"], action.get("cash_checked", ()),
                                      shortfall=action.get("shortfall"))
            if (evidence["receipts"] != action.get("reviewed_receipts")
                    or evidence["statement_only"] != action.get("reviewed_statement_only")
                    or evidence["recorded_rows"] != action.get("reviewed_recorded_rows", {})
                    or evidence["estimated_paid_sales_paise"] is None):
                return counter_batch.review(self, action)
            advances = {row_id: outcome["advance_paise"] for row_id, outcome in
                        counter_batch.repayment_outcomes(self, action["rows"], evidence["recorded_rows"]).items()
                        if outcome["advance_paise"]}
            if advances != action.get("advances", {}):
                return counter_batch.review(self, action)
            try:
                with self._batch_transaction():
                    rows = counter_batch.resolve_new_accounts(self, action["rows"])
                    saved = save_close(self.ctx, rows, action)
                    self.push_undo({"feature": "galla", "label": "Aaj ka hisaab", "close_id": saved["close_id"]})
            except (ValueError, MissingRecord):
                return Reply("Hisaab badal gaya. Entries phir boliye.", "हिसाब बदल गया। एंट्रियाँ फिर बोलिए।",
                             "warn", status="failed")
            text, say = close_message(saved["evidence"])
            return Reply(f"Hisaab save kiya. {text}", f"हिसाब लिख दिया। {say}", card=saved)
        rows = sorted(action["rows"], key=lambda row: row["kind"] == "count")
        entries = []
        count = None
        replaced_opening = None
        self._batch_undo = entries
        try:
            with self._batch_transaction():
                for row in counter_batch.resolve_new_accounts(self, rows):
                    if row["kind"] == "opening" and opening:
                        if opening["amount_paise"] == row["amount_paise"]:
                            continue
                        if not reverse_cash(self.db, self.shop_id, opening["id"], at):
                            raise InvalidRecord("opening changed")
                        replaced_opening = opening
                    reply = self._run_action(counter_batch.entry_action(row))
                    if reply.status != "done":
                        raise _AbortBatch(reply)
                    if row["kind"] == "count":
                        count = reply
        except _AbortBatch as aborted:
            return aborted.reply
        except (ValueError, MissingRecord):
            return Reply("Hisaab badal gaya. Entries phir boliye.", "हिसाब बदल गया। एंट्रियाँ फिर बोलिए।",
                         "warn", status="failed")
        finally:
            self._batch_undo = None
        self.push_undo({"type": "counter_batch", "entries": entries, "label": "Galle aur khaate ki entries",
                        "has_udhaar": True, "replaced_opening": replaced_opening})
        row_count = len(rows) - int("opening" in kinds and opening is not None and replaced_opening is None)
        text, say = f"{row_count} entries likh di.", f"{row_count} एंट्रियाँ लिख दीं।"
        if count:
            return Reply(f"{text} {count.text}", f"{say} {count.say}", card=count.card)
        return Reply(text, say)

    @contextmanager
    def _batch_transaction(self):
        events = self._command_events
        start = len(events) if events is not None else 0
        try:
            with self.db.transaction(savepoint=True):
                yield
        except BaseException:
            if events is not None:
                del events[start:]
            raise

    def _with_new_customer(self, action: dict) -> dict:
        if action.get("new_name") and not action.get("customer_id"):
            cid = credit.add_customer(self.ctx, action["new_name"], action["new_name_hi"])
            return dict(action, customer_id=cid)
        return action

    # =====================================================================
    # Intents
    # =====================================================================
    def _qty_for(self, item: ItemReq, prod: dict) -> float:
        """Spoken quantity -> quantity in the product's own unit."""
        v = item.value if item.value is not None else 1.0
        if not math.isfinite(v) or v < 0 or v > MAX_QTY:
            return -1.0
        unit, factor, pu = item.unit, item.factor, prod["unit"]
        if unit == "rs":
            # "pachaas rupaye ka tel": as much as that money buys
            if not prod["price_paise"]:
                return 1.0
            q = to_paise(v) / prod["price_paise"]
            return round(q, 4) if pu in MEASURE_UNITS else float(max(1, round(q)))
        if unit is None:
            q = v
        elif unit in MEASURE_UNITS:
            quantity = v * factor
            # At the counter, kilo and litre are interchangeable on a measured
            # item. The scale of a gram or millilitre still applies.
            if pu in MEASURE_UNITS:
                q = quantity
            elif prod["pack_size"] and prod["pack_unit"] in MEASURE_UNITS:
                return round(quantity / prod["pack_size"], 8)
            else:
                return -1.0
        elif pu in MEASURE_UNITS:
            q = v
        elif unit in ("packet", "piece"):
            q = v * factor
        else:
            q = v if (factor == 1 and v <= 20) else 1.0
        return round(q, 8 if pu == "packet" else 3)

    @staticmethod
    def _needs_pack_quantity(item: ItemReq, product: dict, qty: float) -> bool:
        return product["unit"] == "packet" and (qty > 0 and not float(qty).is_integer()
                                                or qty < 0 and item.unit in MEASURE_UNITS)

    def _ask_pack_quantity(self, item: ItemReq, product: dict, qty: float, action: dict,
                           index: int | None = None) -> Reply:
        name, name_hi = product["name"], product["name_hi"]
        text, say = f"{name} poore packet mein milta hai.", f"{name_hi} पूरे पैकेट में मिलता है।"
        basis, pack_size = _line_measure(product)
        if basis:
            size, size_hi = _measured_label(pack_size, basis)
            text, say = f"Ek {name} packet {size} ka hai.", f"{name_hi} का एक पैकेट {size_hi} का है।"
        if 0 < qty <= MAX_QTY:
            if basis:
                label, spoken = _item_quantity_labels(product, qty, measured=True)
                text += f" Aapne {label} bola."
                say += f" आपने {spoken} बोला।"
            else:
                text += f" Boli hui matra se {qty_label(qty, 'packet')} banta hai."
                say += f" बताई मात्रा से {qty_say(qty, 'packet')} बनता है।"
        text += " Kitne poore packet chahiye?"
        say += " कितने पूरे पैकेट चाहिए?"
        choices = []
        if 0 < qty <= MAX_QTY:
            choices = sorted(count for count in {math.floor(qty), math.ceil(qty)} if 0 < count <= MAX_QTY)
        options = [{"label": f"{count} packet {name}", "send": f"{count} packet"} for count in choices]
        options.append({"label": "Nahi", "send": "nahi"})
        self._set_pending({"kind": "pack_quantity", "product_id": product["id"], "item_index": index,
                           "action": dict(action, open_bill_id=self._bill()["id"]),
                           "prompt": text, "say": say, "options": options})
        return Reply(text, say, "ask", actions=options, status="asked")

    def _whole_pack_answer(self, p: Parse, product_id: int) -> int | None:
        if p.intent == "add_items" and len(p.items) == 1:
            item = p.items[0]
            if item.product_id != product_id or item.value is None:
                return None
            count = self._qty_for(item, self.product(product_id))
        else:
            tokens = tokenize(p.heard)
            number = read_number(tokens, 0)
            if not number:
                return None
            count, end = number
            if end != len(tokens):
                measure = UNIT_KEYS.get(tokens[end].key)
                if end + 1 != len(tokens) or not measure:
                    return None
                unit, factor = measure
                count = self._qty_for(ItemReq(product_id, "", value=count, unit=unit, factor=factor),
                                      self.product(product_id))
        return int(count) if 0 < count <= MAX_QTY and float(count).is_integer() else None

    def _answer_pack_quantity(self, p: Parse, pending: dict) -> Reply | None:
        pid = pending["product_id"]
        count = self._whole_pack_answer(p, pid)
        if count is None:
            return None
        action = pending["action"]
        self._set_pending(None)
        if action["open_bill_id"] != self._bill()["id"]:
            return self._changed_bill_reply()
        if action["type"] == "edit_checked":
            action = dict(action, qty=count)
            return self._check_lines({pid: count}, action) or self._run_action(action)
        items = [ItemReq(**item) for item in action["items"]]
        index = pending["item_index"]
        product = self.product(pid)
        measured = (items[index].unit in MEASURE_UNITS and product["pack_size"]
                    and product["pack_unit"] in MEASURE_UNITS)
        items[index] = replace(items[index], unit=product["pack_unit"] if measured else "packet",
                               value=count * product["pack_size"] if measured else count, factor=1)
        action = dict(action, items=[asdict(item) for item in items])
        return self._check_items(items, action) or self._run_action(action)

    def _add_lines(self, items: list[ItemReq]) -> tuple[list[tuple[dict, float]], list[dict]]:
        bill = self._bill()
        added, undo_lines = [], []
        for item in items:
            amount = _positive_paise(item.value) if item.unit == "rs" else item.line_paise
            if item.unit == "rs" and amount is None:
                continue
            if item.product_id is None:
                if amount is None or not 0 < len(item.name) <= 100 or len(item.name_raw) > 100:
                    continue
                prod = self._amount_product(item)
            else:
                prod = self.product(item.product_id)
            q = self._qty_for(item, prod)
            quantity_known = (item.unit != "rs" or q > 0 and prod["price_paise"] > 0
                              and (prod["unit"] in MEASURE_UNITS or line_amount(q, prod["price_paise"]) == amount))
            if not quantity_known:
                q = 1.0  # One amount-priced line, with no physical quantity inferred.
            if not 0 < q <= MAX_QTY or self._needs_pack_quantity(item, prod, q):
                continue
            if amount is None and prod.get("unpriced") and not prod["price_paise"]:
                continue
            line = next((l for l in bill["lines"] if l["product_id"] == prod["id"] and "amount_paise" not in l),
                        None) if amount is None else None
            if line:
                if line["qty"] + q > MAX_QTY:
                    continue
                line["qty"] = round(line["qty"] + q, 4)
            else:
                line = {"id": bill["next_id"], "product_id": prod["id"], "qty": q}
                bill["next_id"] += 1
                bill["lines"].append(line)
            if amount is not None:
                line.update(amount_paise=amount, quantity_known=quantity_known)
                prod = dict(prod, bill_line_paise=amount, quantity_known=quantity_known)
            added.append((prod, q))
            undo_lines.append({"product_id": prod["id"], "qty": q, "id": line["id"]})
        self._save_bill(bill)
        return added, undo_lines

    def _amount_product(self, item: ItemReq) -> dict:
        catalog = item.catalog or {}
        name = item.name.casefold()
        if match := next((row for row in self.products() if row["name"].casefold() == name), None):
            return match
        unit = catalog.get("unit")
        pid = inventory.add_product(self.ctx, name=item.name, name_hi=item.name_raw or item.name,
                                    unit=unit if unit in inventory.UNITS else "piece", price_paise=0,
                                    aliases=catalog.get("aliases", [])[:30], pack_size=catalog.get("pack_size"),
                                    pack_unit=catalog.get("pack_unit"), unpriced=True)
        return self.product(pid)

    def _bill_total(self) -> int:
        return sum(line["line_paise"] for line in self.bill_lines())

    def _do_add_items(self, p: Parse) -> Reply:
        action = {"type": "add_checked", "items": [asdict(item) for item in p.items]}
        if warning := self._check_items(p.items, action):
            return warning
        if p.extra.get("review_items"):
            labels = []
            for item in p.items:
                product = self.product(item.product_id)
                if item.unit == "rs":
                    amount = _positive_paise(item.value)
                    if amount is None:
                        return Reply("Sahi rakam boliye.", "सही रकम बोलिए।", "warn", status="failed")
                    labels.append((f"{money(amount)} ka {product['name']}",
                                   f"{money_say(amount)} का {product['name_hi']}"))
                else:
                    labels.append(_item_quantity_labels(product, self._qty_for(item, product), measured=True))
            text, say = zip(*labels)
            return self.confirm(dict(action, open_bill_id=self._bill()["id"]), f"{join_en(text)} bill mein jodun?",
                                f"{join_hi(say)} बिल में जोड़ूँ?")
        return self._add_to_bill(p.items)

    def _check_items(self, items: list[ItemReq], action: dict) -> Reply | None:
        quantities: dict[int, float] = {}
        for index, item in enumerate(items):
            if item.product_id is not None:
                product = self.product(item.product_id)
                qty = self._qty_for(item, product)
                if item.unit == "rs" and (not product["price_paise"] or (
                    product["unit"] not in MEASURE_UNITS
                    and line_amount(qty, product["price_paise"]) != _positive_paise(item.value)
                )):
                    continue
                if self._needs_pack_quantity(item, product, qty):
                    return self._ask_pack_quantity(item, product, qty, action, index)
                if qty > 0:
                    pid = product["id"]
                    quantities[pid] = round(quantities.get(pid, 0) + qty, 4)
        return self._check_lines(quantities, action)

    def _check_lines(self, quantities: dict[int, float], action: dict) -> Reply | None:
        warnings = []
        on_bill: dict[int, float] = {}
        for line in self._bill()["lines"]:
            if line.get("quantity_known", True):
                pid = line["product_id"]
                on_bill[pid] = on_bill.get(pid, 0) + line["qty"]
        for pid, qty in quantities.items():
            product = self.product(pid)
            line_qty = round(qty + (0 if action["type"] == "edit_checked" else on_bill.get(pid, 0)), 4)
            unit, size = _line_measure(product)
            if unit and line_qty * size > LARGE_LINE_MEASURE:
                text, say = _item_quantity_labels(product, line_qty, measured=True)
                amount = line_amount(line_qty, product["price_paise"])
                warnings.append((f"{text}, {money(amount)}, bahut zyada hai.",
                                 f"{say}, {money_say(amount)}, बहुत ज़्यादा है।"))
            for feature in features.FEATURES:
                warning = feature.line_check(self.ctx, product, line_qty)
                if warning is not None:
                    warnings.append(warning)
        if warnings:
            text = " ".join(text for text, _ in warnings)
            say = " ".join(say for _, say in warnings)
            action = dict(action, open_bill_id=self._bill()["id"])
            return self.confirm(action, f"{text} Phir bhi bill banaun?", f"{say} फिर भी बिल बनाऊँ?")
        return None

    def _add_to_bill(self, items: list[ItemReq]) -> Reply:
        added, undo_lines = self._add_lines(items)
        unknown = next((item for item in items if self._needs_unit_price(item)), None)
        merged: dict[int, tuple[dict, float]] = {}
        amount_labels = []
        for pr, q in added:  # "ek Maggi ... aur ek Maggi" is said once in the reply
            if "bill_line_paise" in pr:
                amount = pr["bill_line_paise"]
                amount_labels.append((f"{money(amount)} ka {pr['name']}", f"{money_say(amount)} का {pr['name_hi']}"))
                continue
            prev = merged.get(pr["id"])
            merged[pr["id"]] = (pr, round((prev[1] if prev else 0) + q, 4))
        measured = {item.product_id for item in items if item.unit in MEASURE_UNITS}
        labels = [_item_quantity_labels(pr, q, measured=pr["id"] in measured) for pr, q in merged.values()] + amount_labels
        parts_en = [text for text, _ in labels]
        parts_hi = [say for _, say in labels]
        if added:
            self.push_undo({"type": "add", "open_bill_id": self._bill()["id"],
                            "lines": undo_lines, "label": join_en(parts_en)})
        total = self._bill_total()
        text = say = ""
        if added:
            text = f"{join_en(parts_en)} jod diya. Total {money(total)}."
            say = f"{join_hi(parts_hi)} जोड़ दिया। कुल {money_say(total)}।"
        if unknown:
            catalog = unknown.catalog or {}
            spoken = catalog.get("name_hi") or unknown.name_raw or unknown.name
            price_unit = catalog.get("unit") or unknown.unit or "piece"
            price_unit = "piece" if price_unit == "dozen" else price_unit
            unit_en, unit_hi = _price_unit_labels(price_unit)
            display = f"{unknown.name} ({spoken})" if has_devanagari(spoken) else unknown.name
            prompt = f"{display}, {unit_en} ka daam kya hai?"
            if unknown.product_id is not None:
                price_unit = self.product(unknown.product_id)["unit"]
                unit_en, unit_hi = _price_unit_labels(price_unit)
                prompt = f"{display}, {unit_en} ka daam kya hai?"
            self._set_pending({"kind": "price", "item": {"name": unknown.name, "name_hi": spoken,
                                                          "product_id": unknown.product_id,
                                                          "value": unknown.value, "unit": unknown.unit,
                                                          "factor": unknown.factor, "price_unit": price_unit,
                                                          "catalog": unknown.catalog},
                               "prompt": prompt, "options": []})
            text += f" {prompt}"
            say += f" {spoken}, एक {unit_hi} का दाम क्या है?"
            return Reply(text.strip(), say.strip(), "ask", highlight={"type": "bill"}, status="asked")
        if not added:
            return Reply("Kitna saamaan jodun?", "कितना सामान जोड़ूँ?", "ask", status="asked")
        return Reply(text, say, highlight={"type": "bill"})

    def _needs_unit_price(self, item: ItemReq) -> bool:
        if item.unit == "rs":
            return False
        if item.product_id is None:
            return True
        product = self.product(item.product_id)
        return bool(product.get("unpriced") and not product["price_paise"])

    def _do_set_price(self, p: Parse) -> Reply:
        item = p.items[0]
        if quote := p.extra.get("inline_price"):
            return self._confirm_inline_price(item, p.amount, quote)
        return self._confirm_price(item, p.amount)

    def _confirm_inline_price(self, item: ItemReq, rupees: float, quote: dict) -> Reply:
        product = self.product(item.product_id) if item.product_id is not None else None
        catalog = item.catalog or {}
        unit = product["unit"] if product else catalog.get("unit", item.unit)
        if unit not in inventory.UNITS:
            unit = item.unit
        basis = {"pack_size": None, "pack_unit": None, **(product or catalog), "unit": unit}
        qty = self._qty_for(item, basis)
        if not 0 < qty <= MAX_QTY or self._needs_pack_quantity(item, basis, qty):
            return Reply("Pehle sahi matra boliye.", "पहले सही मात्रा बोलिए।", "ask", status="asked")
        price_unit = quote["unit"]
        if price_unit and not (price_unit == unit or price_unit in MEASURE_UNITS and unit in MEASURE_UNITS):
            expected, expected_hi = _price_unit_labels(unit)
            return Reply(f"Daam ek {expected} ka boliye.", f"दाम एक {expected_hi} का बोलिए।", "ask", status="asked")
        amount = _positive_paise(rupees) if price_unit is None else None
        price = rupees / (quote["factor"] if price_unit else qty)
        draft = {"name": item.name, "name_hi": item.name_raw, "value": item.value, "unit": item.unit,
                 "factor": item.factor, "price_unit": unit, "catalog": item.catalog, "line_paise": amount}
        return self._confirm_price(replace(item, unit=unit, factor=1), price, draft=draft)

    def _confirm_price(self, item: ItemReq, rupees: float | None, *, draft: dict | None = None) -> Reply:
        product = self.product(item.product_id) if item.product_id is not None else None
        catalog = item.catalog or {}
        unit = item.unit or (product["unit"] if product else catalog.get("unit"))
        factor = item.factor
        if unit == "dozen":
            unit, factor = "piece", 12
        price = _positive_paise(rupees / factor if rupees is not None else None)
        if price is None:
            return Reply("Sahi daam rupaye mein boliye.", "सही दाम रुपये में बोलिए।", "ask", status="asked")
        if unit not in inventory.UNITS:
            return Reply(f"{item.name} ka daam kilo, litre, packet ya piece ke hisaab se boliye.",
                         f"{item.name_raw} का दाम किलो, लीटर, पैकेट या पीस के हिसाब से बोलिए।", "ask", status="asked")
        if product and unit != product["unit"]:
            expected, expected_hi = _price_unit_labels(product["unit"])
            return Reply(f"{item.name} ka daam ek {expected} ke hisaab se boliye.",
                         f"{item.name_raw} का दाम एक {expected_hi} के हिसाब से बोलिए।", "ask", status="asked")
        if draft and draft.get("unit") in MEASURE_UNITS and draft["unit"] != unit:
            priced_measure = unit in MEASURE_UNITS and unit == draft.get("price_unit")
            priced_pack = unit == "packet" and catalog.get("pack_unit") in MEASURE_UNITS
            if not (priced_measure or priced_pack):
                expected, expected_hi = _price_unit_labels(draft.get("price_unit") or draft["unit"])
                return Reply(f"Is bill ke liye daam ek {expected} ka boliye.",
                             f"इस बिल के लिए दाम एक {expected_hi} का बोलिए।", "ask", status="asked")
        if len(item.name) > 100 or len(item.name_raw) > 100:
            return Reply("Saamaan ka chhota naam boliye.", "सामान का छोटा नाम बोलिए।", "ask", status="asked")
        unit_en, unit_hi = _price_unit_labels(unit)
        action = {"type": "set_price", "product_id": item.product_id, "name": item.name,
                  "name_hi": item.name_raw or item.name, "unit": unit, "amount_paise": price,
                  "previous_paise": product["price_paise"] if product else None, "catalog": catalog,
                  "draft": draft, "open_bill_id": self._bill()["id"] if draft else None}
        text = f"{item.name} ka daam {money(price)} ek {unit_en} rakhun?"
        say = f"{action['name_hi']} का दाम {money_say(price)} एक {unit_hi} रखूँ?"
        if draft:
            quoted_product = {"pack_size": None, "pack_unit": None,
                              **(product or (catalog if unit == "packet" else {})),
                              "unit": unit, "price_paise": price}
            req = ItemReq(item.product_id, draft["name"], draft["name_hi"], draft.get("value"),
                          draft.get("unit"), draft.get("factor") or 1.0)
            qty = self._qty_for(req, quoted_product)
            if self._needs_pack_quantity(req, quoted_product, qty):
                return self.confirm(action, text, say)
            if not 0 < qty <= MAX_QTY:
                return Reply("Bill mein kitna saamaan jodun?", "बिल में कितना सामान जोड़ूँ?", "ask", status="asked")
            total = draft.get("line_paise") or line_amount(qty, price)
            text = f"{item.name} {money(price)} ek {unit_en}, {qty_label(qty, unit)} = {money(total)} bill mein jodun?"
            say = (f"{action['name_hi']} {money_say(price)} एक {unit_hi}। {qty_say(qty, unit)}, "
                   f"{money_say(total)} बिल में जोड़ूँ?")
        return self.confirm(action, text, say)

    def _apply_price(self, action: dict) -> Reply:
        pid, price = action["product_id"], action["amount_paise"]
        draft = action["draft"]
        if draft and self._bill()["id"] != action["open_bill_id"]:
            return self._changed_bill_reply()
        if pid is None:
            catalog = action["catalog"]
            if any(row["name"].casefold() == action["name"].casefold() for row in self.products()):
                return self._changed_price_reply()
            pid = inventory.add_product(
                self.ctx, name=action["name"], name_hi=action["name_hi"], unit=action["unit"], price_paise=price,
                aliases=catalog.get("aliases", [])[:30],
                pack_size=catalog.get("pack_size") if action["unit"] == "packet" else None,
                pack_unit=catalog.get("pack_unit") if action["unit"] == "packet" else None,
            )
        else:
            try:
                if self.product(pid)["price_paise"] != action["previous_paise"]:
                    return self._changed_price_reply()
            except MissingRecord:
                return self._changed_price_reply()
        change_id = inventory.record_price(self.ctx, pid, price, previous_paise=action["previous_paise"])
        undo = {"type": "price", "change_id": change_id, "label": action["name"]}
        unit_en, unit_hi = _price_unit_labels(action["unit"])
        text = f"{action['name']} ka daam {money(price)} ek {unit_en} rakh diya."
        say = f"{action['name_hi']} का दाम {money_say(price)} एक {unit_hi} रख दिया।"
        if draft:
            req = ItemReq(pid, draft["name"], draft["name_hi"], draft.get("value"),
                          draft.get("unit"), draft.get("factor") or 1.0, line_paise=draft.get("line_paise"))
            warning = self._check_items([req], {"type": "add_checked", "items": [asdict(req)]})
            if warning is not None:
                self.push_undo(undo)
                warning.text = f"{text} {warning.text}"
                warning.say = f"{say} {warning.say}"
                return warning
            added, lines = self._add_lines([req])
            if added:
                undo.update(open_bill_id=action["open_bill_id"], lines=lines)
                total = self._bill_total()
                text += f" Bill mein jod diya. Total {money(total)}."
                say += f" बिल में जोड़ दिया। कुल {money_say(total)}।"
        self.push_undo(undo)
        return Reply(text, say, highlight={"type": "bill"} if draft else None)

    def _changed_price_reply(self) -> Reply:
        return Reply("Daam badal chuka hai. Naya daam bataiye.", "दाम बदल चुका है। नया दाम बताइए।",
                     "warn", status="failed")

    def _do_remove_item(self, p: Parse) -> Reply:
        bill = self._bill()
        removed = [l for l in bill["lines"] if l["product_id"] in p.product_ids]
        if not removed:
            names = ", ".join(self.product(pid)["name"] for pid in p.product_ids)
            return Reply(f"{names} bill mein nahi hai.", f"{names} बिल में नहीं है।", "warn", status="failed")
        bill["lines"] = [l for l in bill["lines"] if l["product_id"] not in p.product_ids]
        self._save_bill(bill)
        self.push_undo({"type": "restore", "open_bill_id": bill["id"], "lines": removed})
        names = [self.product(l["product_id"]) for l in removed]
        total = self._bill_total()
        return Reply(f"{join_en([n['name'] for n in names])} hata diya. Total {money(total)}.",
                     f"{join_hi([n['name_hi'] for n in names])} हटा दिया। कुल {money_say(total)}।",
                     highlight={"type": "bill"})

    def _do_clear_bill(self, p: Parse) -> Reply:
        bill = self._bill()
        if not bill["lines"]:
            return Reply("Bill pehle se khaali hai.", "बिल पहले से खाली है।")
        self.push_undo({"type": "restore", "open_bill_id": bill["id"], "lines": bill["lines"]})
        bill["lines"] = []
        self._save_bill(bill)
        return Reply("Naya bill shuru. Saamaan boliye.", "नया बिल शुरू। सामान बोलिए।", highlight={"type": "bill"})

    def _do_new_bill(self, p: Parse) -> Reply:
        bill = self.new_counter_bill()
        return Reply(f"{bill['label']} shuru. Saamaan boliye.", "नया बिल शुरू। सामान बोलिए।",
                     highlight={"type": "bill"})

    def new_counter_bill(self) -> dict:
        session = self._session()
        bill = self._new_open_bill(session)
        self._save_session(session)
        self._set_pending(None)
        return bill

    def activate_counter_bill(self, bid: str) -> None:
        session = self._session()
        if bid not in session["bills"]:
            raise MissingRecord("open bill not found")
        if session["active"] != bid:
            session["active"] = bid
            self._save_session(session)
            self._set_pending(None)

    def _do_open_customer_bill(self, p: Parse) -> Reply:
        return self._with_customer(p, {"type": "open_customer_bill"})

    def _do_switch_bill(self, p: Parse) -> Reply:
        if p.ordinal is None:
            return self._with_customer(p, {"type": "switch_bill"})
        session = self._session()
        if 1 <= p.ordinal <= len(session["order"]):
            return self._activate_bill(session, session["order"][p.ordinal - 1])
        return self._no_open_bill()

    def _select_customer_bill(self, cid: int, *, create: bool) -> Reply:
        session = self._session()
        bid = next((bid for bid, bill in session["bills"].items() if bill["customer_id"] == cid), None)
        if bid is None:
            if not create:
                return self._no_open_bill()
            active = session["bills"][session["active"]]
            if not active["lines"] and active["customer_id"] is None:
                active.update(customer_id=cid, label=self.customer(cid)["name"])
                bid = active["id"]
            else:
                bid = self._new_open_bill(session, cid)["id"]
        return self._activate_bill(session, bid)

    def _activate_bill(self, session: dict, bid: str) -> Reply:
        bill = session["bills"][bid]
        session["active"] = bid
        self._save_session(session)
        private = not self.khata_unlocked and bool(bill["customer_id"])
        label = f"Bill {bid[1:]}" if private else bill["label"]
        name_hi = self.customer(bill["customer_id"])["name_hi"] if bill["customer_id"] and not private else f"बिल {bid[1:]}"
        total = self._bill_total()
        return Reply(f"{label} khula. Total {money(total)}.",
                     f"{name_hi} खुला। कुल {money_say(total)}।", highlight={"type": "bill"})

    def _no_open_bill(self) -> Reply:
        return Reply("Woh bill khula nahi hai.", "वह बिल खुला नहीं है।", "warn", status="failed")

    def _do_bill_total(self, p: Parse) -> Reply:
        total = self._bill_total()
        return Reply(f"Abhi total {money(total)} hai.", f"अभी कुल {money_say(total)} है।",
                     highlight={"type": "bill"})

    def _do_edit_line(self, p: Parse) -> Reply:
        item = p.items[0]
        product = self.product(item.product_id)
        candidates = [line for line in self._bill()["lines"] if line["product_id"] == item.product_id]
        line = next((line for line in candidates if "amount_paise" not in line), None)
        if line is None:
            if candidates:
                return Reply("Yeh rakam ki entry hai. Ise hata kar nayi rakam boliye.",
                             "यह रकम की एंट्री है। इसे हटाकर नई रकम बोलिए।", "warn", status="failed")
            return Reply(f"{product['name']} bill mein nahi hai.", f"{product['name_hi']} बिल में नहीं है।",
                         "warn", status="failed")
        old_item = p.extra["old_item"]
        if old_item and self._qty_for(old_item, product) != line["qty"]:
            return Reply(f"Bill mein {qty_label(line['qty'], product['unit'])} {product['name']} hai. Kitna karun?",
                         f"बिल में {qty_say(line['qty'], product['unit'])} {product['name_hi']} है। कितना करूँ?",
                         "ask", status="asked")
        qty = self._qty_for(item, product)
        measured = item.unit in MEASURE_UNITS
        action = {"type": "edit_checked", "product_id": product["id"], "qty": qty, "measured": measured}
        if self._needs_pack_quantity(item, product, qty):
            return self._ask_pack_quantity(item, product, qty, action)
        if item.value is None or not math.isfinite(qty) or qty < 0 or qty > MAX_QTY:
            return Reply("Kitna karun?", "कितना करूँ?", "ask", status="asked")
        if qty > line["qty"]:
            warning = self._check_lines({product["id"]: qty}, action)
            if warning is not None:
                return warning
        return self._set_line_qty(product["id"], qty, measured=measured)

    def _set_line_qty(self, pid: int, qty: float, *, measured: bool = False) -> Reply:
        bill = self._bill()
        line = next((line for line in bill["lines"] if line["product_id"] == pid and "amount_paise" not in line), None)
        if line is None:
            return self._changed_bill_reply()
        self.push_undo({"type": "replace", "open_bill_id": bill["id"], "lines": [dict(line)]})
        if qty:
            line["qty"] = qty
        else:
            bill["lines"].remove(line)
        self._save_bill(bill)
        product = self.product(pid)
        total = self._bill_total()
        if measured and product["unit"] == "packet" and qty:
            label, speech = _item_quantity_labels(product, qty, measured=True)
            return Reply(f"{label} ab bill mein hai. Total {money(total)}.",
                         f"{speech} अब बिल में है। कुल {money_say(total)}।", highlight={"type": "bill"})
        return Reply(f"{product['name']} ab {qty_label(qty, product['unit'])}. Total {money(total)}.",
                     f"{product['name_hi']} अब {qty_say(qty, product['unit'])}। कुल {money_say(total)}।",
                     highlight={"type": "bill"})

    def _empty_bill_reply(self) -> Reply:
        return Reply("Bill khaali hai. Pehle saamaan boliye, jaise 'do kilo aata'.",
                     "बिल खाली है। पहले सामान बोलिए, जैसे दो किलो आटा।", "warn", status="failed")

    def _do_checkout_udhaar(self, p: Parse) -> Reply:
        spoken_amount_paise = _positive_paise(p.amount)
        action = {"type": "add_checked", "checkout": True, "items": [asdict(item) for item in p.items],
                  "spoken_amount_paise": spoken_amount_paise,
                  "corrected_spoken_price": p.extra.get("corrected_spoken_price", False),
                  "customer": asdict(p.customer) if p.customer else None,
                  "new_name_ref": asdict(p.new_name) if p.new_name else None}
        warning = self._check_items(p.items, action)
        return warning or self._start_udhaar_checkout(p, spoken_amount_paise)

    def _start_udhaar_checkout(self, p: Parse, spoken_amount_paise: int | None) -> Reply:
        if any(self._needs_unit_price(item) for item in p.items):
            return self._add_to_bill(p.items)
        added = []
        if p.items:
            added, undo_lines = self._add_lines(p.items)
            if undo_lines:
                self.push_undo({"type": "add", "open_bill_id": self._bill()["id"],
                                "lines": undo_lines, "label": "saamaan"})
        total = self._bill_total()
        if total <= 0:
            return self._empty_bill_reply()
        price_check = {}
        if spoken_amount_paise is not None and added and len(added) == len(p.items):
            price_check = {
                "spoken_amount_paise": spoken_amount_paise,
                "corrected_spoken_price": p.extra.get("corrected_spoken_price", False),
                "spoken_items": [{"product_id": product["id"], "qty": qty} for product, qty in added],
            }
        measured = {item.product_id for item in p.items if item.unit in MEASURE_UNITS}
        readback = [_item_quantity_labels(product, qty, measured=True) for product, qty in added
                    if product["id"] in measured and product["unit"] == "packet" and _line_measure(product)[0]]
        if readback:
            price_check["item_readback"] = [join_en([text for text, _ in readback]), join_hi([say for _, say in readback])]
        return self._start_checkout(p, "udhaar_bill", [_payment("udhaar", total)], total, price_check=price_check)

    def _do_checkout_paid(self, p: Parse) -> Reply:
        if not self._bill()["lines"]:
            return self._empty_bill_reply()
        total = self._bill_total()
        if p.amount is not None and _positive_paise(p.amount) != total:
            return Reply(f"Bill {money(total)} ka hai. Kitne paise mile?",
                         f"बिल {money_say(total)} का है। कितने पैसे मिले?", "ask", status="asked")
        return self._start_checkout(p, "paid_bill", [_payment(p.pay_mode or "cash", total)], total)

    def close_bill(self, bill_id_or_active: str | None = None, *, payments: list[dict]) -> int:
        """Close an already reviewed open bill and return its durable bill ID."""
        with self.db.lock, self.db.transaction():
            session = self._session()
            bid = session["active"] if bill_id_or_active in (None, "active") else bill_id_or_active
            if bid not in session["bills"]:
                raise MissingRecord("open bill not found")
            bill = session["bills"][bid]
            lines = [self._priced_bill_line(line) for line in bill["lines"]]
            return self._close_open_bill(session, bill, lines, bill["customer_id"], payments)

    def close_confirmed_paid_bill(self, mode: str, bill_id: str, total_paise: int,
                                  ref: str | None = None) -> Reply:
        """Close a cash or UPI bill after the caller completed its read-back."""
        if mode not in {"cash", "upi"}:
            raise InvalidRecord("a paid bill uses cash or UPI")
        with self.db.lock, self.db.transaction():
            bill = self._session()["bills"].get(bill_id)
            if (not bill or not bill["lines"] or type(total_paise) is not int
                    or sum(line["line_paise"] for line in self.bill_lines(bill)) != total_paise):
                return self._changed_bill_reply()
            payments = [dict(_payment(mode, total_paise), ref=ref)]
            closed_id = self.close_bill(bill_id, payments=payments)
        return self._paid_bill_reply(total_paise, bill_closed_card(closed_id, payments))

    def _do_checkout_split(self, p: Parse) -> Reply:
        total = self._bill_total()
        if total <= 0:
            return self._empty_bill_reply()
        parts = p.extra["payments"]
        kinds = [part["kind"] for part in parts]
        modes = [part["mode"] for part in parts]
        if len(set(modes)) != len(modes) or "missing" in kinds or kinds.count("remainder") > 1:
            return self._split_question(total)
        if kinds == ["half", "half"]:
            amounts = [total // 2, total - total // 2]
        else:
            amounts = []
            for part in parts:
                kind = part["kind"]
                if kind == "half":
                    amounts.append(total // 2)
                elif kind == "remainder":
                    amounts.append(0)
                else:
                    amount = _positive_paise(part["value"])
                    if amount is None:
                        return self._split_question(total)
                    amounts.append(amount)
            if "remainder" in kinds:
                amounts[kinds.index("remainder")] = total - sum(amounts)
        if sum(amounts) != total or min(amounts) <= 0:
            return self._split_question(total)
        return self._start_checkout(p, "split_bill", [_payment(mode, amount) for mode, amount in zip(modes, amounts)], total)

    def _split_question(self, total: int) -> Reply:
        return Reply(f"Bill {money(total)} ka hai. Har tareeke se kitne paise aaye?",
                     f"बिल {money_say(total)} का है। हर तरीके से कितने पैसे आए?", "ask", status="asked")

    def _start_checkout(self, p: Parse, kind: str, payments: list[dict], total: int, *,
                        price_check: dict | None = None) -> Reply:
        bill = self._bill()
        udhaar = next((part["amount_paise"] for part in payments if part["mode"] == "udhaar"), 0)
        action = {"type": kind, "payments": payments, "total_paise": total, "amount_paise": udhaar,
                  "open_bill_id": bill["id"], "customer_id": bill["customer_id"]}
        if price_check:
            action.update(price_check)
        if udhaar and (p.customer or p.new_name or not bill["customer_id"]):
            return self._with_customer(p, action)
        return self._confirm_checkout(action)

    def _confirm_checkout(self, action: dict) -> Reply:
        payments = _checkout_payments(action)
        total = sum(part["amount_paise"] for part in payments)
        customer_id = action.get("customer_id")
        if "new_name" in action:
            name, name_hi = action["new_name"], action["new_name_hi"]
            prefix = f"{name} ka khata nahi hai. Naya khata kholkar "
            prefix_hi = f"{name_hi} का खाता नहीं है। नया खाता खोलकर "
        else:
            customer = self.customer(customer_id) if customer_id else None
            name, name_hi = (customer["name"], customer["name_hi"]) if customer else ("", "")
            prefix = prefix_hi = ""
        english, hindi = [], []
        for part in payments:
            mode, amount = part["mode"], part["amount_paise"]
            en, hi = {
                "cash": ("cash", "नकद"),
                "upi": ("UPI", "यूपीआई"),
                "udhaar": (f"{name} ke khaate mein", f"{name_hi} के खाते में"),
            }[mode]
            english.append(f"{money(amount)} {en}")
            hindi.append(f"{money_say(amount)} {hi}")
        if action["type"] == "udhaar_bill":
            text = f"{prefix}{english[0]} likhun?"
            say = f"{prefix_hi}{hindi[0]} लिखूँ?"
        else:
            text = f"{prefix}{money(total)} ka bill band karun? {join_en(english)}."
            say = f"{prefix_hi}{money_say(total)} का बिल बंद करूँ? {join_hi(hindi)}।"
        if labels := action.get("item_readback"):
            text, say = f"{labels[0]}. {text}", f"{labels[1]}। {say}"
        if action.get("amount_paise"):
            if customer_id:
                balance = self.balance(customer_id)
                if balance > 0:
                    text += f" Pehle se {money(balance)} baaki hai."
                    say += f" पहले से {money_say(balance)} बाकी है।"
            text, say = self._add_confirm_notes(action, text, say)
        card = None
        if action["type"] == "split_bill":
            parts = [dict(part, customer_id=customer_id, customer_name=name) if part["mode"] == "udhaar" else part
                     for part in payments]
            card = {"type": "bill.split", "bill_id": action["open_bill_id"], "total_paise": total, "payments": parts}
        reply = self.confirm(action, text, say, card)
        if not action.get("amount_paise"):
            reply.highlight = {"type": "bill"}
        return reply

    def _finish_checkout(self, action: dict) -> Reply:
        session = self._session()
        bill = session["bills"][session["active"]]
        if not bill["lines"]:
            return self._empty_bill_reply()
        lines = [self._priced_bill_line(line) for line in bill["lines"]]
        payments = _checkout_payments(action)
        total = sales.total_for(lines)
        if bill["id"] != action.get("open_bill_id", bill["id"]) or total != sum(part["amount_paise"] for part in payments):
            return self._changed_bill_reply()
        cid = self._with_new_customer(action).get("customer_id")
        bill_id = self._close_open_bill(session, bill, lines, cid, payments)
        card = bill_closed_card(bill_id, payments)
        if action.get("amount_paise"):
            customer = self.customer(cid)
            balance = self.balance(cid)
            if len(payments) == 1:
                text = f"Likh diya: {money(total)} {customer['name']} ke khaate mein."
                say = "लिख दिया।"
            else:
                text, say = f"Bill band. {money(action['amount_paise'])} {customer['name']} ke khaate mein.", "बिल बंद।"
            return Reply(f"{text} Ab kul {money(balance)} baaki.",
                         f"{say} {customer['name_hi']} का अब कुल {money_say(balance)} बाकी है।",
                         highlight={"type": "customer", "id": cid}, card=card)
        return self._paid_bill_reply(total, card)

    def _close_open_bill(self, session: dict, bill: dict, lines: list[tuple[dict, float]],
                         cid: int | None, payments: list[dict]) -> int:
        label = self.customer(cid)["name"] if cid else bill["label"]
        bill_id = sales.close(self.ctx, lines, cid, payments, label=label)
        index = session["order"].index(bill["id"])
        session["order"].remove(bill["id"])
        del session["bills"][bill["id"]]
        blank = None
        if not session["order"]:
            blank = self._new_open_bill(session)["id"]
        elif session["active"] == bill["id"]:
            session["active"] = session["order"][min(index, len(session["order"]) - 1)]
        self._save_session(session)
        total = sum(part["amount_paise"] for part in payments)
        self.push_undo({"type": "bill", "bill_id": bill_id,
                        "has_udhaar": any(part["mode"] == "udhaar" for part in payments),
                        "bill": bill, "order_index": index, "auto_blank": blank, "label": f"{money(total)} bill"})
        return bill_id

    def _changed_bill_reply(self) -> Reply:
        return Reply("Bill badal gaya. Paise phir se batayein.", "बिल बदल गया। पैसे फिर से बताइए।",
                     "warn", status="failed")

    def _paid_bill_reply(self, total: int, card: dict) -> Reply:
        return Reply(f"{money(total)} ka bill band.", f"{money_say(total)} का बिल बंद।",
                     highlight={"type": "today"}, card=card)

    def _do_credit_amount(self, p: Parse) -> Reply:
        amount = _positive_paise(p.amount)
        if amount is None:
            return Reply("Kitne rupaye likhun?", "कितने रुपये लिखूँ?", "ask", status="asked")
        return self._with_customer(p, {"type": "credit", "amount_paise": amount})

    def _do_record_payment(self, p: Parse) -> Reply:
        action = {"type": "payment", "pay_mode": p.pay_mode or "cash"}
        if p.extra.get("payment_day_note") == "kal":
            action["note"] = "Kal ki jama"
        if p.full:
            return self._with_customer(p, dict(action, full=True, amount_paise=0))
        amount = _positive_paise(p.amount)
        if amount is None:
            return Reply("Kitne rupaye mile?", "कितने रुपये मिले?", "ask", status="asked")
        return self._with_customer(p, dict(action, amount_paise=amount))

    def _do_balance_query(self, p: Parse) -> Reply:
        return self._with_customer(p, {"type": "balance", "open_statement": p.extra.get("open_statement", False)})

    def _khata_overview(self) -> Reply:
        accounts = self.customer_list()
        owing = sorted((row for row in accounts if row["balance_paise"] > 0), key=lambda row: -row["balance_paise"])
        total = sum(row["balance_paise"] for row in owing)
        text = f"Khata khol diya. Kul {money(total)} baaki. {len(accounts)} khaate, {len(owing)} mein baaki."
        say = (f"खाता खोल दिया। कुल {money_say(total)} बाकी है। {len(accounts)} खाते हैं, "
               f"{len(owing)} में रकम बाकी है।")
        if owing:
            top = owing[:2]
            names = [f"{row['name']} {money(row['balance_paise'])}" for row in top]
            spoken = [f"{row['name_hi']} {money_say(row['balance_paise'])}" for row in top]
            text += f" Sabse zyada: {join_en(names)}."
            say += f" सबसे ज़्यादा {join_hi(spoken)}।"
        return Reply(text, say, navigate="khata")

    def _say_balance(self, cid: int) -> Reply:
        row = self.customer_row(cid)
        bal = row["balance_paise"]
        if bal < 0:
            return Reply(f"{row['name']} ka kuch baaki nahi; {money(-bal)} advance jama hai.",
                         f"{row['name_hi']} का कुछ बाकी नहीं, {money_say(-bal)} एडवांस जमा है।",
                         highlight={"type": "customer", "id": cid})
        if bal <= 0:
            return Reply(f"{row['name']} ka kuch baaki nahi hai.", f"{row['name_hi']} का कुछ बाकी नहीं है।",
                         highlight={"type": "customer", "id": cid})
        when = days_ago_text(row["days_since"])
        when_hi = days_ago_say(row["days_since"])
        return Reply(f"{row['name']} ka {money(bal)} baaki hai. Aakhri hisaab {when}.",
                     f"{row['name_hi']} का {money_say(bal)} बाकी है। आख़िरी हिसाब {when_hi}।",
                     highlight={"type": "customer", "id": cid})

    def _do_all_dues(self, p: Parse) -> Reply:
        rows = [r for r in self.state()["khata"]["customers"] if r["balance_paise"] > 0]
        if not rows:
            return Reply("Kisi ka kuch baaki nahi hai.", "किसी का कुछ बाकी नहीं है।")
        total = sum(r["balance_paise"] for r in rows)
        top = rows[:3]
        text = f"Kul {money(total)} baaki, {len(rows)} logon par. Sabse zyada: " + ", ".join(
            f"{r['name']} {money(r['balance_paise'])}" for r in top) + "."
        say = f"कुल {money_say(total)} बाकी है। सबसे ज़्यादा " + ", ".join(
            f"{r['name_hi']} {money_say(r['balance_paise'])}" for r in top) + "।"
        return Reply(text, say)

    def _do_send_reminder(self, p: Parse) -> Reply:
        return self._with_customer(p, {"type": "reminder"})

    def _reminder(self, cid: int) -> Reply:
        c = self.customer(cid)
        bal = self.balance(cid)
        if bal <= 0:
            return Reply(f"{c['name']} ka kuch baaki nahi hai, reminder ki zaroorat nahi.",
                         f"{c['name_hi']} का कुछ बाकी नहीं है।", highlight={"type": "customer", "id": cid})
        shop = self.db.one("SELECT name FROM shops WHERE id = ?", (self.shop_id,))["name"]
        first = c["name"].split()[0]
        msg = (f"Namaste {first} ji, {shop} mein aapka {money(bal)} baaki hai. "
               f"Jab suvidha ho, chuka dijiye. Dhanyavaad!")
        for feature in features.FEATURES:
            extras = feature.reminder_extras(self.ctx, c, bal)
            if extras.get("text"):
                msg += f"\n{extras['text']}"
            for link in extras.get("links", []):
                msg += f"\n{link['label']}: {link['url']}" if isinstance(link, dict) else f"\n{link}"
        phone = "".join(ch for ch in (c["phone"] or "") if ch.isdigit())
        if phone and len(phone) == 10:
            phone = "91" + phone
        url = f"https://wa.me/{phone}?text={urllib.parse.quote(msg)}" if phone else f"https://wa.me/?text={urllib.parse.quote(msg)}"
        return Reply(f"{c['name']} ke liye {money(bal)} ka reminder taiyaar hai. WhatsApp par bhejne ke liye button dabaiye.",
                     f"{c['name_hi']} के लिए {money_say(bal)} का रिमाइंडर तैयार है। व्हाट्सऐप पर भेजने के लिए बटन दबाइए।",
                     link={"label": f"WhatsApp: {c['name']} ko bhejein", "url": url},
                     highlight={"type": "customer", "id": cid})

    def _do_sales_today(self, p: Parse) -> Reply:
        t = self.today()
        if t["bills_count"] == 0 and t["collected_paise"] == 0:
            return Reply("Aaj abhi tak koi bikri nahi hui.", "आज अभी तक कोई बिक्री नहीं हुई।", highlight={"type": "today"})
        paid = t["cash_total_paise"] + t["upi_total_paise"]
        udhaar_bills = t["sales_total_paise"] - paid
        text = (f"Aaj {money(t['sales_total_paise'])} ki bikri, {t['bills_count']} bill: {money(paid)} cash/UPI, "
                f"{money(udhaar_bills)} udhaar.")
        say = (f"आज {money_say(t['sales_total_paise'])} की बिक्री हुई। {money_say(paid)} नकद और यूपीआई, "
               f"{money_say(udhaar_bills)} उधार।")
        if t["collected_paise"] > 0:
            text += f" {money(t['collected_paise'])} purana udhaar wapas aaya."
            say += f" {money_say(t['collected_paise'])} पुराना उधार वापस आया।"
        return Reply(text, say, highlight={"type": "today"})

    def _do_price_query(self, p: Parse) -> Reply:
        item = next(i for i in p.items if i.product_id is not None)
        prod = self.product(item.product_id)
        per = {"kg": "kilo", "litre": "litre", "packet": "packet", "piece": "piece"}[prod["unit"]]
        per_hi = {"kg": "किलो", "litre": "लीटर", "packet": "पैकेट", "piece": "पीस"}[prod["unit"]]
        if item.value is not None:
            q = self._qty_for(item, prod)
            cost = line_amount(q, prod["price_paise"])
            return Reply(f"{qty_label(q, prod['unit'])} {prod['name']}: {money(cost)} ({money(prod['price_paise'])}/{per}).",
                         f"{qty_say(q, prod['unit'])} {prod['name_hi']} {money_say(cost)} का।")
        return Reply(f"{prod['name']}: {money(prod['price_paise'])} ek {per}.",
                     f"{prod['name_hi']} {money_say(prod['price_paise'])} {per_hi}।")

    def _do_stock_query(self, p: Parse) -> Reply:
        prod = self.product(p.product_ids[0])
        text = f"{prod['name']}: {qty_label(prod['stock'], prod['unit'])} bacha hai."
        say = f"{prod['name_hi']} {qty_say(prod['stock'], prod['unit'])} बचा है।"
        if prod["stock"] <= prod["reorder_level"]:
            text += " Kam hai — mangwa lijiye."
            say += " कम है, मंगवा लीजिए।"
            return Reply(text, say, "warn")
        return Reply(text, say)

    def _do_undo(self, p: Parse) -> Reply:
        entry = self._pop_undo()
        if not entry:
            return Reply("Hatane ke liye kuch nahi hai.", "हटाने के लिए कुछ नहीं है।", "warn", status="failed")
        if entry.get("type") == "counter_batch":
            from .features.galla import day_start, register_cash

            try:
                with self._batch_transaction():
                    for item in reversed(entry["entries"]):
                        reply = self._undo_entry(p, item)
                        if reply.status != "done":
                            raise _AbortBatch(reply)
                    if old := entry.get("replaced_opening"):
                        at = self.ctx.now()
                        originally = parse_iso(old["created_at"])
                        restored = register_cash(self.db, self.shop_id, at if day_start(at) == day_start(originally) else originally,
                                                 "opening", old["amount_paise"], old["note"])
                        if restored is None:
                            raise _AbortBatch(Reply("Shuru ka galla badal gaya. Entries waapas nahi hui.",
                                                    "शुरू का गल्ला बदल गया। एंट्रियाँ वापस नहीं हुईं।",
                                                    "warn", status="failed"))
            except _AbortBatch as aborted:
                self.push_undo(entry)
                return aborted.reply
            return Reply("Saari entries radd ki.", "सभी एंट्रियाँ रद्द कर दीं।")
        return self._undo_entry(p, entry)

    def _undo_entry(self, p: Parse, entry: dict) -> Reply:
        if "feature" in entry:
            feature = features.get(entry["feature"])
            if feature:
                return feature.undo(self.ctx, entry)
            return self._do_unknown(p)
        kind = entry["type"]
        session = self._session()
        bid = entry.get("open_bill_id", session["active"])
        if kind in {"add", "restore", "replace"}:
            bill = session["bills"].get(bid)
            if bill is None:
                return self._no_open_bill()
            if kind == "add":
                _subtract_lines(bill, entry["lines"])
            else:
                legacy_products = {line["product_id"] for line in entry["lines"] if "id" not in line}
                saved_ids = {line["id"] for line in entry["lines"] if "id" in line}
                bill["lines"] = [line for line in bill["lines"]
                                 if line["id"] not in saved_ids and line["product_id"] not in legacy_products]
                for saved in entry["lines"]:
                    line = dict(saved)
                    if "id" not in line:
                        line["id"] = bill["next_id"]
                        bill["next_id"] += 1
                    bill["lines"].append(line)
                bill["lines"].sort(key=lambda line: line["id"])
            session["active"] = bid
            self._save_session(session)
            if kind == "add":
                total = self._bill_total()
                return Reply(f"Hata diya: {entry.get('label', 'aakhri saamaan')}. Total {money(total)}.",
                             f"आख़िरी सामान हटा दिया। कुल {money_say(total)}।", highlight={"type": "bill"})
            return Reply("Saamaan wapas bill mein daal diya.", "सामान वापस बिल में डाल दिया।",
                         highlight={"type": "bill"})
        if kind == "bill":
            lines = sales.void(self.ctx, entry["bill_id"])
            bill = entry.get("bill")
            if bill is None:
                bill = self._new_open_bill(session)
                for line in lines:
                    bill["lines"].append({"id": bill["next_id"], "product_id": line["product_id"], "qty": line["qty"]})
                    bill["next_id"] += 1
            else:
                blank = session["bills"].get(entry.get("auto_blank"))
                if blank and not blank["lines"] and blank["customer_id"] is None:
                    session["order"].remove(blank["id"])
                    del session["bills"][blank["id"]]
                session["order"].insert(entry["order_index"], bill["id"])
                session["bills"][bill["id"]] = bill
                session["active"] = bill["id"]
            self._save_session(session)
            return Reply(f"Radd kiya: {entry['label']}. Saamaan wapas counter par hai.",
                         "बिल रद्द किया। सामान वापस काउंटर पर है।", highlight={"type": "bill"})
        if kind == "ledger":
            credit.reverse(self.ctx, entry["ledger_id"], "Galti sudhaari")
            return Reply(f"Radd kiya: {entry['label']}.", "आख़िरी एंट्री रद्द कर दी।")
        if kind == "ledger_batch":
            for ledger_id in entry["ledger_ids"]:
                credit.reverse(self.ctx, ledger_id, "Galti sudhaari")
            return Reply("Saari jama entries radd ki.", "सभी जमा एंट्रियाँ रद्द कर दीं।")
        if kind == "stock_movement":
            inventory.reverse(self.ctx, entry["movement_id"])
            return Reply("Stock ki aakhiri entry radd ki.", "स्टॉक की आख़िरी एंट्री रद्द की।")
        if kind == "price":
            try:
                inventory.reverse_price(self.ctx, entry["change_id"])
            except InvalidRecord:
                self.push_undo(entry)
                return self._changed_price_reply()
            if entry.get("lines") and bid in session["bills"]:
                _subtract_lines(session["bills"][bid], entry["lines"])
                self._save_session(session)
            return Reply(f"{entry['label']} ka daam badalna radd kiya.", "दाम में किया बदलाव रद्द किया।")
        return Reply("Hatane ke liye kuch nahi hai.", "हटाने के लिए कुछ नहीं है।", "warn", status="failed")

    def _do_cancel(self, p: Parse) -> Reply:
        return self._do_undo(p)

    def _do_confirm(self, p: Parse) -> Reply:
        return Reply("Abhi koi sawaal nahi hai. Saamaan boliye.", "अभी कोई सवाल नहीं है। सामान बोलिए।", "warn", status="failed")

    def _do_deny(self, p: Parse) -> Reply:
        return Reply("Theek hai.", "ठीक है।")

    def _do_choose(self, p: Parse) -> Reply:
        return self._do_confirm(p)

    def _do_help(self, p: Parse) -> Reply:
        text = ("Aise boliye: 'do kilo aata, ek Surf' (bill banane ke liye) · 'Ramesh ke khaate mein daal do' · "
                "'paise mil gaye' · 'Ramesh ka kitna baaki hai' · 'Ramesh ne 200 diye' · 'Ramesh ko reminder bhej do' · "
                "'aaj kitni sale hui' · 'galat ho gaya'.")
        say = ("आप बोल सकते हैं: दो किलो आटा। रमेश के खाते में डाल दो। रमेश का कितना बाकी है। "
               "रमेश ने दो सौ दिए। आज कितनी बिक्री हुई। गलत हो गया।")
        return Reply(text, say)

    def _do_empty(self, p: Parse) -> Reply:
        return Reply("Kuch suna nahi. Phir se boliye.", "कुछ सुना नहीं। फिर से बोलिए।", "warn", status="failed")

    def _do_show_unknown(self, p: Parse) -> Reply:
        options = [{"label": label, "send": f"{label} dikhao"} for label in ("Khata", "Stock", "Galla", "UPI", "Bills")]
        return Reply("Kya dikhaun? Khata, stock, galla, UPI ya bills?",
                     "क्या दिखाऊँ? खाता, स्टॉक, गल्ला, यूपीआई या बिल?", "ask", actions=options, status="asked")

    def _do_unknown(self, p: Parse) -> Reply:
        heard = (p.transcript or p.heard)[:160]
        if not heard:
            return self._do_empty(p)
        amount = _positive_paise(p.amount)
        clarify_money = self.khata_unlocked and p.extra.get("clarify_money") and amount is not None
        choices = ["credit", "payment"] if clarify_money else self._fallback_choices(p)
        options = [{"label": FALLBACK_OPTIONS[key][0], "send": FALLBACK_OPTIONS[key][1]} for key in choices]
        questions = {"items": "Saamaan bill mein jodun", "credit": "udhaar likhun",
                     "payment": "paise jama karun", "balance": "hisaab dikhaun"}
        prompt = f"'{heard}' samajh nahi aaya. {' ya '.join(questions[key] for key in choices)}?"
        say = f"समझ नहीं आया। {' या '.join(FALLBACK_OPTIONS[key][2] for key in choices)}?"
        if clarify_money:
            name = self.customer(p.customer.ids[0]) if len(p.customer.ids) == 1 else None
            prompt = f"{name['name'] if name else p.customer.name} ke {money(amount)}: udhaar likhun ya jama?"
            say = f"{name['name_hi'] if name else p.customer.name_raw} के {money_say(amount)}: उधार लिखूँ या जमा करूँ?"
        self._set_pending({"kind": "fallback", "choices": choices, "prompt": prompt, "say": say,
                           "heard": heard, "options": options,
                           "customer": asdict(p.customer) if self.khata_unlocked and p.customer else None,
                           "new_name": asdict(p.new_name) if self.khata_unlocked and p.new_name else None,
                           "amount": p.amount if self.khata_unlocked and _positive_paise(p.amount) else None,
                           "items": [asdict(item) for item in p.items]})
        return Reply(prompt, say, "ask", actions=options, status="asked")

    def _fallback_choices(self, p: Parse) -> list[str]:
        if not self.khata_unlocked:
            return ["items"]
        if p.tags & {"HISAAB", "BAAKI", "KITNA"} or (p.customer and p.amount is None):
            return ["balance", "credit"]
        if p.tags & {"STRONG_PAY", "GOT", "PAY_VERB"}:
            return ["payment", "credit"]
        if p.customer or p.amount is not None:
            return ["credit", "payment"]
        if self._bill()["lines"] or p.product_ids:
            return ["items", "credit"]
        return ["items", "balance"]

    def _follow_fallback(self, choice: str, pending: dict) -> Reply:
        self._set_pending(None)
        if choice == "items":
            if pending.get("items"):
                return self._do_add_items(Parse("add_items", 1, "", items=[ItemReq(**item) for item in pending["items"]]))
            return Reply("Kaunsa saamaan aur kitna?", "कौन सा सामान और कितना?", "ask", status="asked")
        customer = CustomerRef(**pending["customer"]) if pending.get("customer") else None
        new_name = CustomerRef(**pending["new_name"]) if pending.get("new_name") else None
        intent = "credit_amount" if choice == "credit" else "record_payment"
        p = Parse(intent, 1, pending.get("heard", ""), customer=customer, new_name=new_name, amount=pending.get("amount"))
        if choice == "balance":
            return self._do_balance_query(p)
        if p.amount is None or _positive_paise(p.amount) is None:
            text, say = ("Kitne rupaye ka udhaar?", "कितने रुपये का उधार?") if choice == "credit" else (
                "Kitne rupaye jama hue?", "कितने रुपये जमा हुए?")
            self._set_pending({"kind": "fallback_amount", "choice": choice, "customer": pending.get("customer"),
                               "new_name": pending.get("new_name"), "prompt": text, "options": []})
            return Reply(text, say, "ask", status="asked")
        if review := self._review_merged_amount(p):
            return review
        return self._do_credit_amount(p) if choice == "credit" else self._do_record_payment(p)


def bill_closed_card(bill_id: int, payments: list[dict]) -> dict:
    return {"type": "bill.closed", "bill_id": bill_id, "payment": _bill_payment_status(payments)}


def _subtract_lines(bill: dict, changes: list[dict]) -> None:
    by_id = {line["id"]: line for line in bill["lines"]}
    measured = {line["product_id"]: line for line in bill["lines"] if "amount_paise" not in line}
    for change in changes:
        line = by_id.get(change["id"]) if "id" in change else measured.get(change["product_id"])
        if line:
            line["qty"] = round(line["qty"] - change["qty"], 4)
    bill["lines"] = [line for line in bill["lines"] if line["qty"] > 0]


def _price_unit_labels(unit: str) -> tuple[str, str]:
    return ("kilo" if unit == "kg" else unit), UNIT_SAY.get(unit, unit)


def _line_measure(product: dict) -> tuple[str | None, float]:
    if product["unit"] in MEASURE_UNITS:
        return product["unit"], 1
    if product["pack_size"] and product["pack_unit"] in MEASURE_UNITS:
        return product["pack_unit"], product["pack_size"]
    return None, 1


def _measured_label(qty: float, unit: str) -> tuple[str, str]:
    if qty < 1:
        small_qty = round(qty * 1000, 4)
        label, spoken = ("ml", "एमएल") if unit == "litre" else ("g", "ग्राम")
        return qty_label(small_qty, label), qty_say(small_qty, spoken)
    return qty_label(qty, unit), qty_say(qty, unit)


def _item_quantity_labels(product: dict, qty: float, *, measured: bool) -> tuple[str, str]:
    unit = product["unit"]
    label, spoken = qty_label(qty, unit), qty_say(qty, unit)
    basis, size = _line_measure(product)
    if measured and unit == "packet" and basis:
        measure, measurement_speech = _measured_label(qty * size, basis)
        return f"{measure} {product['name']} ({label})", f"{measurement_speech} {product['name_hi']}, यानी {spoken}"
    return f"{label} {product['name']}", f"{spoken} {product['name_hi']}"


def _spoken_price(heard: str) -> float | None:
    tokens = tokenize(heard)
    counted = read_number(tokens, 0)
    if counted:
        amount, end = counted
        if end == len(tokens) or (end + 1 == len(tokens) and "MONEY" in tags_for(tokens[end].key)):
            return amount
    return None


def _bill_payment_status(payments: list[dict]) -> str:
    if len(payments) > 1:
        return "split"
    return "udhaar" if payments[0]["mode"] == "udhaar" else "paid"


def _allows_new_customer(action: dict) -> bool:
    kind = action.get("type")
    return ("feature" in action or kind in {"udhaar_bill", "split_bill", "credit", "open_customer_bill"}
            or (kind == "payment" and not action.get("full")))


def _protected_pending(pending: dict | None) -> bool:
    if not pending:
        return False
    if pending["kind"] in {"fallback", "fallback_amount"}:
        return pending.get("choices") != ["items"]
    action = pending.get("action", {})
    return bool(pending["kind"] == "feature" or "feature" in action or action.get("type") in {
        "udhaar_bill", "credit", "payment", "balance", "reminder", "open_customer_bill", "switch_bill", "counter_batch",
    } or (action.get("type") == "split_bill" and action.get("amount_paise"))
        or (action.get("type") == "add_checked" and action.get("checkout")))


def _locked_reply() -> Reply:
    return Reply("Khata band hai. Pehle PIN daaliye.", "खाता बंद है। पहले पिन डालिए।", "warn", status="failed")


_PUBLIC_EVENT_IDS = ("bill_id", "ledger_id", "movement_id", "product_id", "event_id",
                     "entry_id", "reverses_id", "inbox_id", "issue_id", "supplier_id", "return_id")
_PAYMENT_MODES = {"cash", "upi", "udhaar"}


def _public_event(event: str, data: dict) -> dict:
    if event == "bill_closed":
        payments = [{"mode": part["mode"], "amount_paise": part["amount_paise"]} for part in data["payments"]]
        return {"type": event, "bill_id": data["bill_id"], "status": _bill_payment_status(payments),
                "total_paise": data["total_paise"], "payments": payments}
    public = {"type": event, **{key: data[key] for key in _PUBLIC_EVENT_IDS if type(data.get(key)) is int}}
    if event in {"credit_written", "payment_recorded"}:
        if type(data.get("amount_paise")) is int:
            public["amount_paise"] = data["amount_paise"]
        if data.get("pay_mode") in _PAYMENT_MODES:
            public["pay_mode"] = data["pay_mode"]
    if event == "stock_changed":
        if type(data.get("qty")) in (int, float) and math.isfinite(data["qty"]):
            public["qty"] = data["qty"]
        if data.get("type") in {"sale", "stock_in", "adjust", "reversal"}:
            public["movement_type"] = data["type"]
    return public


def _locked_events(events: list[dict]) -> list[dict]:
    return [event for event in events if event["type"] in {"stock_changed", "bill_voided"}
            or (event["type"] == "bill_closed" and all(part["mode"] != "udhaar" for part in event["payments"]))]


def _locked_state(state: dict) -> dict:
    def hide_customer(bill: dict) -> dict:
        if not bill.get("customer_id"):
            return bill
        return dict(bill, customer_id=None, customer_name=None, label=f"Bill {bill['id'][1:]}")

    pending = state["pending"]
    if pending and (pending.get("card") or {}).get("type") in {"galla.batch", "galla.close_review"}:
        pending = None
    return dict(
        state, shop=dict(state["shop"], pin_set=True, locked=True),
        bill=hide_customer(state["bill"]), active_bill=hide_customer(state["active_bill"]),
        open_bills=[hide_customer(bill) for bill in state["open_bills"]],
        bills=dict(state["bills"], list=[hide_customer(bill) for bill in state["bills"]["list"]]),
        khata={"locked": True, "customers": []}, activity=[], features={}, pending=pending,
        today={key: value for key, value in state["today"].items()
               if key not in {"udhaar_given", "udhaar_given_paise", "collected", "collected_paise",
                              "upi_received", "upi_received_paise"}},
    )


def _positive_paise(rupees: float | None) -> int | None:
    if rupees is None or not 0 < rupees <= MAX_PAISE / 100:
        return None
    return to_paise(rupees) or None


def _payment(mode: str, amount_paise: int) -> dict:
    return {"mode": mode, "amount_paise": amount_paise}


def _checkout_payments(action: dict) -> list[dict]:
    if "payments" in action:
        return action["payments"]
    return [_payment("udhaar", action["amount_paise"])]


def _days(n: int):
    from datetime import timedelta
    return timedelta(days=n)
