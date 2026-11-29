"""The counter: turns a parsed command into a checked, recorded shop action.

Rules this file keeps:
  * The parser only proposes. Every product, customer, amount and quantity is
    checked here against the shop's own records before anything is written.
  * Money is read back before it is written ("Ramesh ke khaate mein ₹196
    likhun?"). A paid cash bill closes at once, and "galat ho gaya" undoes it.
  * History is never edited: a correction is a new reversal entry.
  * Each reply has a screen form (Roman) and a spoken form (Devanagari).
"""

from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass, field

from . import ai, features, seed
from .db import Database, iso, now, parse_iso
from .fmt import (days_ago_say, days_ago_text, join_en, join_hi, line_amount, money, money_say,
                  qty_label, qty_say, to_paise)
from .lang.normalize import tokenize
from .lang.lexicon import tags_for
from .lang.translit import has_devanagari
from .lang.parse import CustomerRef, ItemReq, Matcher, Parse, parse, pretty_name

VERSION = "0.1.0"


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


YES_NO = [{"label": "Haan ✓", "send": "haan"}, {"label": "Nahi", "send": "nahi"}]


class Shop:
    def __init__(self, db: Database, shop_id: int = 1):
        self.db = db
        self.shop_id = shop_id
        if shop_id == 1:
            with db.lock, db.transaction():
                if db.is_empty():
                    self.reset()
        elif not db.one("SELECT id FROM shops WHERE id = ?", (shop_id,)):
            raise ValueError("Unknown shop")

    @property
    def ctx(self) -> features.Ctx:
        return features.Ctx(self, self.db, self.shop_id)

    def reset(self) -> None:
        if self.shop_id != 1:
            raise ValueError("Only the demo shop can be reset")
        db = self.db
        with db.lock, db.transaction():
            db.wipe(self.shop_id)
            t0 = now()
            db.run("INSERT INTO shops (id, name, owner, slug, is_demo, created_at)"
                   " VALUES (?, ?, ?, 'demo', 1, ?) ON CONFLICT(id) DO UPDATE SET"
                   " name = excluded.name, owner = excluded.owner, slug = excluded.slug,"
                   " upi_id = NULL, upi_name = NULL, pin_hash = NULL, language = 'hi-IN', is_demo = 1",
                   (self.shop_id, seed.SHOP["name"], seed.SHOP["owner"], iso(t0)))
            for name, name_hi, unit, price, stock, reorder, pack, pack_unit, aliases in seed.PRODUCTS:
                db.run(
                    "INSERT INTO products (shop_id, name, name_hi, aliases, unit, price_paise, stock,"
                    " reorder_level, pack_size, pack_unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.shop_id, name, name_hi, json.dumps(aliases, ensure_ascii=False), unit,
                     to_paise(price), stock, reorder, pack, pack_unit),
                )
            cust_ids = [self._create_customer(name, name_hi, phone, t0 - _days(60))
                        for name, name_hi, phone in seed.CUSTOMERS]
            by_name = {product["name"]: product for product in self.products()}
            for ci, days, hour, kind, what in seed.HISTORY:
                at = t0.replace(hour=hour, minute=(ci * 7) % 60, second=0) - _days(days)
                cid = cust_ids[ci]
                if kind == "bill":
                    lines = [(by_name[name], qty) for name, qty in what]
                    self._write_bill(lines, cid, "udhaar", at, adjust_stock=False)
                else:
                    self._ledger(cid, "payment", to_paise(what), "Cash diya", None, at, pay_mode="cash")
            for hour, what in seed.TODAY_CASH:
                at = t0.replace(hour=hour, minute=12, second=0)
                if at < t0:
                    lines = [(by_name[name], qty) for name, qty in what]
                    self._write_bill(lines, None, "cash", at, adjust_stock=False)
            for feature in features.FEATURES:
                feature.seed(self.ctx, t0)

    # =====================================================================
    # Reading
    # =====================================================================
    def products(self) -> list[dict]:
        rows = self.db.q("SELECT * FROM products WHERE shop_id = ? ORDER BY id", (self.shop_id,))
        return [dict(row, aliases=json.loads(row["aliases"])) for row in rows]

    def product(self, pid: int) -> dict:
        row = self.db.one("SELECT * FROM products WHERE shop_id = ? AND id = ?", (self.shop_id, pid))
        return dict(row, aliases=json.loads(row["aliases"]))

    def customers(self) -> list[dict]:
        return [dict(row) for row in self.db.q("SELECT * FROM customers WHERE shop_id = ? ORDER BY id", (self.shop_id,))]

    def customer(self, cid: int) -> dict:
        return dict(self.db.one("SELECT * FROM customers WHERE shop_id = ? AND id = ?", (self.shop_id, cid)))

    def balance(self, cid: int) -> int:
        return self.db.one(
            "SELECT COALESCE(SUM(delta_paise), 0) AS balance FROM ledger WHERE shop_id = ? AND customer_id = ?",
            (self.shop_id, cid),
        )["balance"]

    def last_activity(self, cid: int) -> str | None:
        return self.db.one("SELECT MAX(created_at) AS t FROM ledger WHERE shop_id = ? AND customer_id = ?",
                           (self.shop_id, cid))["t"]

    def _days_since(self, at: str | None) -> int | None:
        if not at:
            return None
        return (now().date() - parse_iso(at).date()).days

    def customer_row(self, cid: int) -> dict:
        customer = self.customer(cid)
        last = self.last_activity(cid)
        balance = self.balance(cid)
        return {"id": cid, "name": customer["name"], "name_hi": customer["name_hi"],
                "balance_paise": balance, "balance": balance / 100,
                "last_activity": last, "days_since": self._days_since(last)}

    def bill_lines(self) -> list[dict]:
        out = []
        for line in self._bill()["lines"]:
            product = self.product(line["product_id"])
            price = product["price_paise"]
            total = line_amount(line["qty"], price)
            out.append({"id": line["id"], "product_id": product["id"], "name": product["name"],
                        "name_hi": product["name_hi"], "qty": line["qty"], "unit": product["unit"],
                        "qty_label": qty_label(line["qty"], product["unit"]),
                        "unit_price_paise": price, "line_paise": total,
                        "unit_price": price / 100, "line_total": total / 100})
        return out

    def today_start(self) -> str:
        return iso(now().replace(hour=0, minute=0, second=0, microsecond=0))

    def today(self) -> dict:
        args = (self.shop_id, self.today_start())
        bills = self.db.one(
            "SELECT COALESCE(SUM(total_paise), 0) AS sales_total, COUNT(*) AS bills_count"
            " FROM bills WHERE shop_id = ? AND status = 'closed' AND created_at >= ?", args)
        paid = self.db.one(
            "SELECT COALESCE(SUM(p.amount_paise), 0) AS cash_total FROM bill_payments p"
            " JOIN bills b ON b.shop_id = p.shop_id AND b.id = p.bill_id"
            " WHERE b.shop_id = ? AND b.status = 'closed' AND b.created_at >= ? AND p.mode IN ('cash', 'upi')", args)
        ledger = self.db.one(
            "SELECT COALESCE(SUM(CASE WHEN type = 'credit' THEN amount_paise END), 0) AS udhaar_given,"
            " COALESCE(SUM(CASE WHEN type = 'payment' THEN amount_paise END), 0) AS collected"
            " FROM ledger WHERE shop_id = ? AND reversed = 0 AND created_at >= ?", args)
        amounts = {"sales_total": bills["sales_total"], "cash_total": paid["cash_total"], **dict(ledger)}
        return {**{f"{key}_paise": value for key, value in amounts.items()},
                **{key: value / 100 for key, value in amounts.items()}, "bills_count": bills["bills_count"]}

    def state(self) -> dict:
        shop = self.db.one("SELECT id, name, owner, language, is_demo FROM shops WHERE id = ?", (self.shop_id,))
        lines = self.bill_lines()
        total = sum(line["line_paise"] for line in lines)
        owing = [self.customer_row(customer["id"]) for customer in self.customers()]
        owing = sorted((row for row in owing if row["balance_paise"]), key=lambda row: -row["balance_paise"])
        outstanding = sum(row["balance_paise"] for row in owing if row["balance_paise"] > 0)
        low = [dict(row) for row in self.db.q(
            "SELECT id, name, stock, unit, reorder_level FROM products WHERE shop_id = ?"
            " AND stock <= reorder_level ORDER BY stock / MAX(reorder_level, 1)", (self.shop_id,))]
        activity = [dict(row) for row in self.db.q(
            "SELECT id, created_at AS at, heard, source, language, intent, confidence, reply, status"
            " FROM voice_commands WHERE shop_id = ? ORDER BY id DESC LIMIT 15", (self.shop_id,))]
        return {
            "shop": dict(shop),
            "bill": {"items": lines, "total_paise": total, "total": total / 100, "count": len(lines)},
            "pending": self._pending_public(),
            "today": self.today(),
            "khata": {"total_outstanding_paise": outstanding, "total_outstanding": outstanding / 100,
                      "customers": owing},
            "low_stock": low,
            "activity": activity,
            "features": {feature.name: value for feature in features.FEATURES
                         if (value := feature.state(self.ctx)) is not None},
        }

    def customer_detail(self, cid: int) -> dict | None:
        if not self.db.one("SELECT id FROM customers WHERE shop_id = ? AND id = ?", (self.shop_id, cid)):
            return None
        customer = self.customer(cid)
        entries, running = [], 0
        for row in self.db.q("SELECT * FROM ledger WHERE shop_id = ? AND customer_id = ? ORDER BY created_at, id",
                             (self.shop_id, cid)):
            running += row["delta_paise"]
            entries.append({"id": row["id"], "at": row["created_at"], "type": row["type"], "amount_paise": row["amount_paise"],
                            "amount": row["amount_paise"] / 100, "pay_mode": row["pay_mode"], "note": row["note"],
                            "running_balance_paise": running, "running_balance": running / 100})
        entries.reverse()
        return {"customer": dict(self.customer_row(cid), phone=customer["phone"]), "entries": entries}

    def config(self) -> dict:
        shop = self.db.one("SELECT name, language FROM shops WHERE id = ?", (self.shop_id,))
        return {"shop_name": shop["name"], "language": shop["language"], "version": VERSION, "speech": {"browser": True},
                "ai_fallback_key_set": ai.enabled()}

    # =====================================================================
    # Writing (always inside a transaction)
    # =====================================================================
    def _create_customer(self, name: str, name_hi: str, phone: str | None = None, at=None) -> int:
        return self.db.run(
            "INSERT INTO customers (shop_id, name, name_hi, phone, created_at) VALUES (?, ?, ?, ?, ?)",
            (self.shop_id, name, name_hi, phone, iso(at or now())),
        )

    def _ledger(self, cid: int, typ: str, amount_paise: int, note: str, bill_id: int | None, at=None,
                reverses: int | None = None, delta: int | None = None, pay_mode: str | None = None) -> int:
        if delta is None:
            delta = amount_paise if typ == "credit" else -amount_paise
        return self.db.run(
            "INSERT INTO ledger (shop_id, customer_id, type, amount_paise, delta_paise, pay_mode, bill_id,"
            " note, reverses_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.shop_id, cid, typ, amount_paise, delta, pay_mode, bill_id, note, reverses, iso(at or now())),
        )

    def _stock_movement(self, pid: int, kind: str, qty: float, bill_id: int, at: str) -> None:
        self.db.run("INSERT INTO stock_movements (shop_id, product_id, type, qty, ref_type, ref_id, created_at)"
                    " VALUES (?, ?, ?, ?, 'bill', ?, ?)", (self.shop_id, pid, kind, qty, bill_id, at))
        self.db.run("UPDATE products SET stock = ROUND(stock + ?, 4) WHERE shop_id = ? AND id = ?",
                    (qty, self.shop_id, pid))

    def _write_bill(self, lines: list[tuple[dict, float]], cid: int | None,
                    mode: str, at=None, adjust_stock: bool = True) -> tuple[int, int | None]:
        at = at or now()
        amounts = [line_amount(qty, product["price_paise"]) for product, qty in lines]
        total = sum(amounts)
        bill_id = self.db.run(
            "INSERT INTO bills (shop_id, customer_id, status, total_paise, created_at) VALUES (?, ?, 'closed', ?, ?)",
            (self.shop_id, cid, total, iso(at)),
        )
        for (product, qty), amount in zip(lines, amounts):
            self.db.run(
                "INSERT INTO bill_items (shop_id, bill_id, product_id, qty, unit_price_paise, line_paise)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (self.shop_id, bill_id, product["id"], qty, product["price_paise"], amount))
            if adjust_stock:
                self._stock_movement(product["id"], "sale", -qty, bill_id, iso(at))
        self.db.run("INSERT INTO bill_payments (shop_id, bill_id, mode, amount_paise) VALUES (?, ?, ?, ?)",
                    (self.shop_id, bill_id, mode, total))
        ledger_id = None
        if mode == "udhaar" and cid is not None:
            note = ", ".join(f"{qty_label(qty, product['unit'])} {product['name']}" for product, qty in lines)
            ledger_id = self._ledger(cid, "credit", total, note, bill_id, at, pay_mode="udhaar")
        return bill_id, ledger_id

    def _reverse(self, entry_id: int, note: str) -> None:
        row = self.db.one("SELECT * FROM ledger WHERE shop_id = ? AND id = ?", (self.shop_id, entry_id))
        if row is None or row["reversed"]:
            return
        self._ledger(row["customer_id"], "reversal", row["amount_paise"], note, row["bill_id"],
                     reverses=entry_id, delta=-row["delta_paise"], pay_mode=row["pay_mode"])
        self.db.run("UPDATE ledger SET reversed = 1 WHERE shop_id = ? AND id = ?", (self.shop_id, entry_id))

    def _void_bill(self, bill_id: int) -> list[dict]:
        """Void a bill, reverse the original stock movements, and return its lines."""
        args = (self.shop_id, bill_id)
        if not self.db.one("SELECT id FROM bills WHERE shop_id = ? AND id = ? AND status = 'closed'", args):
            return []
        at = iso(now())
        movements = self.db.q(
            "SELECT product_id, qty FROM stock_movements WHERE shop_id = ? AND ref_id = ?"
            " AND ref_type = 'bill' AND type = 'sale'", args)
        for row in movements:
            self._stock_movement(row["product_id"], "reversal", -row["qty"], bill_id, at)
        self.db.run("UPDATE bills SET status = 'void', voided_at = ? WHERE shop_id = ? AND id = ?", (at, *args))
        return [dict(row) for row in self.db.q("SELECT * FROM bill_items WHERE shop_id = ? AND bill_id = ?", args)]

    # -- session (the open bill, the pending question, the undo stack) ----------
    def _bill(self) -> dict:
        return self.db.get_kv("bill", {"lines": [], "next_id": 1}, shop_id=self.shop_id)

    def _save_bill(self, bill: dict) -> None:
        self.db.set_kv("bill", bill, shop_id=self.shop_id)

    def _pending(self) -> dict | None:
        return self.db.get_kv("pending", shop_id=self.shop_id)

    def _set_pending(self, pending: dict | None) -> None:
        self.db.set_kv("pending", pending, shop_id=self.shop_id)

    def _pending_public(self) -> dict | None:
        p = self._pending()
        if not p:
            return None
        return {"kind": p["kind"], "prompt": p["prompt"], "options": p.get("options", [])}

    def push_undo(self, entry: dict) -> None:
        stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
        stack.append(entry)
        self.db.set_kv("undo", stack[-10:], shop_id=self.shop_id)

    def _pop_undo(self) -> dict | None:
        stack = self.db.get_kv("undo", [], shop_id=self.shop_id)
        if not stack:
            return None
        entry = stack.pop()
        self.db.set_kv("undo", stack, shop_id=self.shop_id)
        return entry

    def ask(self, feature: str, kind: str, text: str, say: str, data: dict,
            options: list[dict] | None = None) -> Reply:
        self._set_pending({"kind": "feature", "feature": feature, "feature_kind": kind,
                           "data": data, "prompt": text, "options": options or []})
        return Reply(text, say, "ask", actions=options or [], status="asked")

    def confirm(self, action: dict, text: str, say: str, card: dict | None = None) -> Reply:
        self._set_pending({"kind": "confirm", "action": action, "prompt": text, "options": YES_NO})
        hl = {"type": "customer", "id": action["customer_id"]} if action.get("customer_id") else None
        return Reply(text, say, "ask", actions=YES_NO, highlight=hl, status="asked", card=card)

    def emit(self, event: str, **data) -> None:
        for feature in features.FEATURES:
            feature.on_event(self.ctx, event, data)

    # =====================================================================
    # The command entry point
    # =====================================================================
    def parse_command(self, text: str, matcher: Matcher, language: str | None = None) -> Parse:
        core = parse(text, matcher)
        tokens = tokenize(text)
        words = [token for token in tokens if not token.sep]
        tags = set().union(*(tags_for(token.key) for token in words))
        utterance = features.Utterance(text, tokens, words, tags, core, matcher, language)
        for feature in features.FEATURES:
            claim = feature.detect(utterance)
            if claim is not None and (claim.extra.get("strong") is True or core.intent == "unknown"):
                return claim
        return core

    def handle(self, text: str, source: str = "text", request_id: str | None = None,
               language: str | None = None) -> dict:
        with self.db.lock, self.db.transaction():
            if request_id is not None:
                prior = self.db.one("SELECT result_json FROM voice_commands WHERE shop_id = ? AND request_id = ?",
                                    (self.shop_id, request_id))
                if prior is not None:
                    return json.loads(prior["result_json"])
            text = (text or "").strip()[:500]
            matcher = Matcher(self.products(), self.customers())
            p = self.parse_command(text, matcher, language)
            used_ai = False
            if p.intent == "unknown" and ai.enabled():
                rewritten = ai.rewrite(text, self.products(), self.customers())
                if rewritten:
                    p2 = parse(rewritten, matcher)
                    if p2.intent != "unknown":
                        p, used_ai = p2, True
                        p.confidence = round(min(p.confidence, 0.8), 2)
            reply = self._respond(p)
            if used_ai and reply.status != "failed":
                reply.text += "  (AI se samjha)"
            command_id = self.db.run(
                "INSERT INTO voice_commands (shop_id, request_id, heard, source, language, intent, confidence,"
                " status, reply, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.shop_id, request_id, text or "?", source, language, p.intent, p.confidence,
                 reply.status, reply.text, iso(now())),
            )
            result = {
                "ok": reply.status != "failed",
                "intent": p.intent,
                "confidence": p.confidence,
                "heard": text,
                "status": reply.status,
                "reply": {"text": reply.text, "say": reply.say, "tone": reply.tone},
                "actions": reply.actions,
                "link": reply.link,
                "highlight": reply.highlight,
                "card": reply.card,
                "state": self.state(),
            }
            if request_id is not None:
                self.db.run("UPDATE voice_commands SET result_json = ? WHERE shop_id = ? AND id = ?",
                            (json.dumps(result, ensure_ascii=False), self.shop_id, command_id))
            return result

    def _respond(self, p: Parse) -> Reply:
        pending = self._pending()
        if pending:
            answer = self._answer_pending(p, pending)
            if answer is not None:
                if p.intent in ("unknown", "add_items", "empty") and pending["kind"] != "confirm":
                    # log it as what it was: an answer to our question
                    p.intent = {"choose": "choose", "name": "name", "price": "price"}.get(pending["kind"], p.intent)
                    p.confidence = max(p.confidence, 0.85)
                return answer
            self._set_pending(None)  # the shopkeeper moved on; drop the question
        if "." in p.intent or p.extra.get("reply_feature"):
            feature = features.get(p.extra.get("reply_feature") or p.intent.partition(".")[0])
            if feature is not None:
                reply = feature.handle(self.ctx, p)
                if reply is not None:
                    return reply
            return self._do_unknown(p)
        handler = getattr(self, f"_do_{p.intent}", None)
        if handler is None:
            return self._do_unknown(p)
        return handler(p)

    # =====================================================================
    # Answering a question we asked
    # =====================================================================
    def _answer_pending(self, p: Parse, pending: dict) -> Reply | None:
        kind = pending["kind"]
        if p.intent in ("deny", "cancel", "undo"):
            self._set_pending(None)
            return Reply("Theek hai, kuch nahi likha.", "ठीक है, कुछ नहीं लिखा।", "ok")
        if kind == "feature":
            feature = features.get(pending["feature"])
            self._set_pending(None)
            return feature.answer(self.ctx, pending, p) if feature else None
        if kind == "confirm":
            if p.intent == "confirm":
                self._set_pending(None)
                return self._run_action(pending["action"])
            return None
        if kind == "choose":
            cid = self._pick(p, pending["candidates"])
            if cid is None:
                if p.customer and set(p.customer.ids) & set(pending["candidates"]):
                    return self._ask_choose(pending["action"], sorted(set(p.customer.ids) & set(pending["candidates"])))
                return None
            self._set_pending(None)
            return self._proceed(dict(pending["action"], customer_id=cid))
        if kind == "name":
            if p.intent == "confirm":
                return Reply(f"{pending['prompt']} Naam boliye.", "नाम बोलिए।", "ask", status="asked")
            if p.customer and len(p.customer.ids) == 1:
                self._set_pending(None)
                return self._proceed(dict(pending["action"], customer_id=p.customer.ids[0]))
            if p.customer and len(p.customer.ids) > 1:
                return self._ask_choose(pending["action"], p.customer.ids)
            # A name we do not know, said on its own ("Raju"): offer a new khata.
            words = [t for t in tokenize(p.heard) if not t.sep]
            if ((pending["action"].get("type") in ("udhaar_bill", "credit") or "feature" in pending["action"])
                    and p.intent == "unknown"
                    and 1 <= len(words) <= 2 and all(t.roman.isalpha() for t in words)):
                ref = CustomerRef([], pretty_name(words), p.heard, 0.7)
                self._set_pending(None)
                return self._with_customer(Parse("name", 0.7, p.heard, new_name=ref), pending["action"])
            return None
        if kind == "price":
            price = p.amount
            if price is None and p.items and p.items[0].product_id is None and p.items[0].value is not None:
                price = p.items[0].value  # "das" parsed as a bare quantity
            if price is None or to_paise(price) <= 0:
                if p.intent == "unknown":
                    return Reply("Daam samajh nahi aaya. Sirf rupaye boliye, jaise 'das rupaye'.",
                                 "दाम समझ नहीं आया। सिर्फ़ रुपये बोलिए, जैसे दस रुपये।", "ask", status="asked")
                return None
            self._set_pending(None)
            return self._create_product_and_add(pending["item"], to_paise(price))
        return None

    def _proceed(self, action: dict) -> Reply:
        """The customer is now known: money is read back first, questions are answered."""
        if "feature" in action:
            if action.get("confirm_customer", True):
                return self._confirm_feature_customer(action)
            return self._run_action(action)
        if action["type"] in ("udhaar_bill", "credit", "payment"):
            if action.get("full"):
                action = dict(action, amount_paise=self.balance(action["customer_id"]))
                if action["amount_paise"] <= 0:
                    return self._say_balance(action["customer_id"])
            return self._confirm(action)
        return self._run_action(action)

    def _pick(self, p: Parse, candidates: list[int]) -> int | None:
        if p.ordinal and 1 <= p.ordinal <= len(candidates):
            return candidates[p.ordinal - 1]
        if p.customer:
            ids = [c for c in p.customer.ids if c in candidates]
            if len(ids) == 1:
                return ids[0]
        # a surname alone: "Sharma wale"
        words = {w.lower() for w in p.heard.split()}
        hits = [c for c in candidates
                if self.customer(c)["name"].split()[-1].lower() in words]
        return hits[0] if len(hits) == 1 else None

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

    def _with_customer(self, p: Parse, action: dict, confirm: bool = True) -> Reply:
        """Resolve the customer for `action`, asking if needed, then confirm or run it."""
        ref: CustomerRef | None = p.customer
        if ref and len(ref.ids) > 1:
            return self._ask_choose(action, ref.ids)
        if ref and len(ref.ids) == 1:
            return self._proceed(dict(action, customer_id=ref.ids[0]))
        if p.new_name and (action.get("type") in ("udhaar_bill", "credit") or "feature" in action):
            action = dict(action, new_name=p.new_name.name, new_name_hi=p.new_name.name_raw or p.new_name.name)
            if "feature" in action:
                return self._confirm_feature_customer(action)
            return self._confirm(action)
        if p.new_name:
            return Reply(f"'{p.new_name.name}' naam ka koi khata nahi mila.",
                         f"{p.new_name.name_raw or p.new_name.name} नाम का कोई खाता नहीं मिला।", "warn", status="failed")
        prompt = {"udhaar_bill": ("Kiske khaate mein likhun?", "किसके खाते में लिखूँ?"),
                  "credit": ("Kiske naam udhaar likhun?", "किसके नाम उधार लिखूँ?"),
                  "payment": ("Kisne paise diye?", "किसने पैसे दिए?"),
                  "balance": ("Kiska hisaab dekhun?", "किसका हिसाब देखूँ?"),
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
        amt = action.get("amount_paise", 0)
        if "new_name" in action:
            name, name_hi = action["new_name"], action["new_name_hi"]
            text = f"{name} ka khata nahi hai. Naya khata kholkar {money(amt)} udhaar likhun?"
            say = f"{name_hi} का खाता नहीं है। नया खाता खोलकर {money_say(amt)} उधार लिखूँ?"
        else:
            c = self.customer(action["customer_id"])
            bal = self.balance(c["id"])
            if action["type"] in ("udhaar_bill", "credit"):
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
        if action["type"] in ("udhaar_bill", "credit"):
            for feature in features.FEATURES:
                for note, note_hi in feature.confirm_notes(self.ctx, action):
                    text += f"\n{note}"
                    say += f"\n{note_hi}"
        return self.confirm(action, text, say)

    def _run_action(self, action: dict) -> Reply:
        if "new_name" in action and not action.get("customer_id"):
            cid = self._create_customer(action["new_name"], action["new_name_hi"])
            action = dict(action, customer_id=cid)
        if "feature" in action:
            feature = features.get(action["feature"])
            if feature:
                return feature.confirmed(self.ctx, action)
            return self._do_unknown(Parse("unknown", 0, ""))
        kind = action["type"]
        cid = action["customer_id"]
        c = self.customer(cid)
        if kind == "udhaar_bill":
            return self._close_bill_udhaar(cid)
        if kind == "credit":
            amt = action["amount_paise"]
            lid = self._ledger(cid, "credit", amt, "Udhaar likha", None, pay_mode="udhaar")
            self.push_undo({"type": "ledger", "ledger_id": lid, "label": f"{money(amt)} udhaar ({c['name']})"})
            bal = self.balance(cid)
            return Reply(f"Likh diya: {c['name']} ke khaate mein {money(amt)}. Ab kul {money(bal)} baaki.",
                         f"लिख दिया। {c['name_hi']} का अब कुल {money_say(bal)} बाकी है।",
                         highlight={"type": "customer", "id": cid})
        if kind == "payment":
            amt = action["amount_paise"]
            lid = self._ledger(cid, "payment", amt, "Paise jama", None, pay_mode=action.get("pay_mode", "cash"))
            self.push_undo({"type": "ledger", "ledger_id": lid, "label": f"{money(amt)} jama ({c['name']})"})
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
            return self._say_balance(cid)
        if kind == "reminder":
            return self._reminder(cid)
        return Reply("Ye kaam abhi nahi hota.", "यह काम अभी नहीं होता।", "error", status="failed")

    # =====================================================================
    # Intents
    # =====================================================================
    def _qty_for(self, item: ItemReq, prod: dict) -> float:
        """Spoken quantity -> quantity in the product's own unit."""
        v = item.value if item.value is not None else 1.0
        unit, factor, pu = item.unit, item.factor, prod["unit"]
        if unit == "rs":
            # "pachaas rupaye ka tel": as much as that money buys
            if not prod["price_paise"]:
                return 1.0
            q = to_paise(v) / prod["price_paise"]
            return round(q, 4) if pu in ("kg", "litre") else float(max(1, round(q)))
        if unit is None:
            q = v
        elif pu in ("kg", "litre"):
            q = v * factor if unit == pu else v
        elif unit in ("packet", "piece"):
            q = v * factor
        elif prod["pack_size"] and prod["pack_unit"] == unit:
            q = max(1.0, round(v * factor / prod["pack_size"]))
        else:
            q = v if (factor == 1 and v <= 20) else 1.0
        return round(q, 3)

    def _add_lines(self, items: list[ItemReq]) -> tuple[list[tuple[dict, float]], list[dict]]:
        bill = self._bill()
        added, undo_lines = [], []
        for item in items:
            if item.product_id is None:
                continue
            prod = self.product(item.product_id)
            q = self._qty_for(item, prod)
            if q <= 0:
                continue
            line = next((l for l in bill["lines"] if l["product_id"] == prod["id"]), None)
            if line:
                line["qty"] = round(line["qty"] + q, 3)
            else:
                line = {"id": bill["next_id"], "product_id": prod["id"], "qty": q}
                bill["next_id"] += 1
                bill["lines"].append(line)
            added.append((prod, q))
            undo_lines.append({"product_id": prod["id"], "qty": q})
        self._save_bill(bill)
        return added, undo_lines

    def _bill_total(self) -> int:
        return sum(line["line_paise"] for line in self.bill_lines())

    def _do_add_items(self, p: Parse) -> Reply:
        added, undo_lines = self._add_lines(p.items)
        unknown = next((i for i in p.items if i.product_id is None), None)
        merged: dict[int, tuple[dict, float]] = {}
        for pr, q in added:  # "ek Maggi ... aur ek Maggi" is said once in the reply
            prev = merged.get(pr["id"])
            merged[pr["id"]] = (pr, round((prev[1] if prev else 0) + q, 4))
        parts_en = [f"{qty_label(q, pr['unit'])} {pr['name']}" for pr, q in merged.values()]
        parts_hi = [f"{qty_say(q, pr['unit'])} {pr['name_hi']}" for pr, q in merged.values()]
        if added:
            self.push_undo({"type": "add", "lines": undo_lines, "label": join_en(parts_en)})
        total = self._bill_total()
        text = say = ""
        tone = "ok"
        if added:
            text = f"{join_en(parts_en)} jod diya. Total {money(total)}."
            say = f"{join_hi(parts_hi)} जोड़ दिया। कुल {money_say(total)}।"
            # Never block a sale, but say so when the bill asks for more than the shelf has.
            on_bill = {l["product_id"]: l["qty"] for l in self._bill()["lines"]}
            short = [pr for pr, _ in merged.values() if on_bill.get(pr["id"], 0) > pr["stock"] + 1e-6]
            if short:
                pr = short[0]
                text += f" Dhyan dein: {pr['name']} stock mein sirf {qty_label(pr['stock'], pr['unit'])} hai."
                say += f" ध्यान दें: {pr['name_hi']} स्टॉक में सिर्फ़ {qty_say(pr['stock'], pr['unit'])} है।"
                tone = "warn"
        if unknown:
            spoken = unknown.name_raw if has_devanagari(unknown.name_raw or "") else unknown.name
            unknown.name_raw = spoken
            self._set_pending({"kind": "price", "item": {"name": unknown.name, "name_hi": spoken,
                                                          "value": unknown.value, "unit": unknown.unit, "factor": unknown.factor},
                               "prompt": f"{unknown.name} ka daam?", "options": []})
            text += f" '{unknown.name}' list mein nahi hai. Iska daam kya hai?"
            say += f" {unknown.name_raw or unknown.name} लिस्ट में नहीं है। इसका दाम क्या है?"
            return Reply(text.strip(), say.strip(), "ask", highlight={"type": "bill"}, status="asked")
        return Reply(text, say, tone, highlight={"type": "bill"})

    def _create_product_and_add(self, item: dict, price: int) -> Reply:
        unit = item.get("unit") or "piece"
        if unit not in ("kg", "litre", "packet", "piece"):
            unit = "piece"
        pid = self.db.run(
            "INSERT INTO products (shop_id, name, name_hi, aliases, unit, price_paise, stock, reorder_level)"
            " VALUES (?, ?, ?, '[]', ?, ?, 0, 0)",
            (self.shop_id, item["name"], item["name_hi"], unit, price))
        req = ItemReq(pid, item["name"], item["name_hi"], item.get("value"), item.get("unit"), item.get("factor") or 1.0)
        added, undo_lines = self._add_lines([req])
        self.push_undo({"type": "add", "lines": undo_lines, "label": item["name"]})
        total = self._bill_total()
        q = added[0][1] if added else 1
        return Reply(f"{item['name']} {money(price)}/{unit} list mein save kiya, aur {qty_label(q, unit)} bill mein jod diya. Total {money(total)}.",
                     f"{item['name_hi']} {money_say(price)} का लिस्ट में जोड़ दिया। कुल {money_say(total)}।",
                     highlight={"type": "bill"})

    def _do_remove_item(self, p: Parse) -> Reply:
        bill = self._bill()
        removed = [l for l in bill["lines"] if l["product_id"] in p.product_ids]
        if not removed:
            names = ", ".join(self.product(pid)["name"] for pid in p.product_ids)
            return Reply(f"{names} bill mein nahi hai.", f"{names} बिल में नहीं है।", "warn", status="failed")
        bill["lines"] = [l for l in bill["lines"] if l["product_id"] not in p.product_ids]
        self._save_bill(bill)
        self.push_undo({"type": "restore", "lines": [{"product_id": l["product_id"], "qty": l["qty"]} for l in removed]})
        names = [self.product(l["product_id"]) for l in removed]
        total = self._bill_total()
        return Reply(f"{join_en([n['name'] for n in names])} hata diya. Total {money(total)}.",
                     f"{join_hi([n['name_hi'] for n in names])} हटा दिया। कुल {money_say(total)}।",
                     highlight={"type": "bill"})

    def _do_clear_bill(self, p: Parse) -> Reply:
        bill = self._bill()
        if not bill["lines"]:
            return Reply("Bill pehle se khaali hai.", "बिल पहले से खाली है।")
        self.push_undo({"type": "restore", "lines": [{"product_id": l["product_id"], "qty": l["qty"]} for l in bill["lines"]]})
        bill["lines"] = []
        self._save_bill(bill)
        return Reply("Naya bill shuru. Saamaan boliye.", "नया बिल शुरू। सामान बोलिए।", highlight={"type": "bill"})

    def _empty_bill_reply(self) -> Reply:
        return Reply("Bill khaali hai. Pehle saamaan boliye, jaise 'do kilo aata'.",
                     "बिल खाली है। पहले सामान बोलिए, जैसे दो किलो आटा।", "warn", status="failed")

    def _do_checkout_udhaar(self, p: Parse) -> Reply:
        if p.items:
            added, undo_lines = self._add_lines(p.items)
            if undo_lines:
                self.push_undo({"type": "add", "lines": undo_lines, "label": "saamaan"})
        total = self._bill_total()
        if total <= 0:
            return self._empty_bill_reply()
        return self._with_customer(p, {"type": "udhaar_bill", "amount_paise": total}, confirm=True)

    def _close_bill_udhaar(self, cid: int) -> Reply:
        lines = self._bill()["lines"]
        if not lines:
            return self._empty_bill_reply()
        prods = [(self.product(l["product_id"]), l["qty"]) for l in lines]
        bill_id, lid = self._write_bill(prods, cid, "udhaar")
        self._save_bill({"lines": [], "next_id": self._bill()["next_id"]})
        c = self.customer(cid)
        total = sum(line_amount(q, pr["price_paise"]) for pr, q in prods)
        self.push_undo({"type": "bill", "bill_id": bill_id, "ledger_id": lid, "label": f"{money(total)} udhaar ({c['name']})"})
        bal = self.balance(cid)
        return Reply(f"Likh diya: {money(total)} {c['name']} ke khaate mein. Ab kul {money(bal)} baaki.",
                     f"लिख दिया। {c['name_hi']} का अब कुल {money_say(bal)} बाकी है।",
                     highlight={"type": "customer", "id": cid})

    def _do_checkout_paid(self, p: Parse) -> Reply:
        lines = self._bill()["lines"]
        if not lines:
            return self._empty_bill_reply()
        mode = p.pay_mode or "cash"
        prods = [(self.product(l["product_id"]), l["qty"]) for l in lines]
        bill_id, _ = self._write_bill(prods, None, mode)
        self._save_bill({"lines": [], "next_id": self._bill()["next_id"]})
        total = sum(line_amount(q, pr["price_paise"]) for pr, q in prods)
        self.push_undo({"type": "bill", "bill_id": bill_id, "ledger_id": None, "label": f"{money(total)} bill"})
        how = "UPI se" if mode == "upi" else "cash"
        return Reply(f"{money(total)} {how} mil gaye. Bill band.", f"{money_say(total)} मिल गए। बिल बंद।",
                     highlight={"type": "today"})

    def _do_credit_amount(self, p: Parse) -> Reply:
        if p.amount is None or to_paise(p.amount) <= 0:
            return Reply("Kitne rupaye likhun?", "कितने रुपये लिखूँ?", "ask", status="asked")
        return self._with_customer(p, {"type": "credit", "amount_paise": to_paise(p.amount)}, confirm=True)

    def _do_record_payment(self, p: Parse) -> Reply:
        if p.full:
            return self._with_customer(p, {"type": "payment", "full": True, "amount_paise": 0}, confirm=True)
        if p.amount is None or to_paise(p.amount) <= 0:
            return Reply("Kitne rupaye mile?", "कितने रुपये मिले?", "ask", status="asked")
        return self._with_customer(p, {"type": "payment", "amount_paise": to_paise(p.amount)}, confirm=True)

    def _do_balance_query(self, p: Parse) -> Reply:
        return self._with_customer(p, {"type": "balance"}, confirm=False)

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
        return self._with_customer(p, {"type": "reminder"}, confirm=False)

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
            extras = feature.reminder_extras(self.ctx, c, self.balance(cid))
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
        udhaar_bills = t["sales_total_paise"] - t["cash_total_paise"]
        text = (f"Aaj {money(t['sales_total_paise'])} ki bikri, {t['bills_count']} bill: {money(t['cash_total_paise'])} cash/UPI, "
                f"{money(udhaar_bills)} udhaar.")
        say = (f"आज {money_say(t['sales_total_paise'])} की बिक्री हुई। {money_say(t['cash_total_paise'])} नकद, "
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
        if "feature" in entry:
            feature = features.get(entry["feature"])
            if feature:
                return feature.undo(self.ctx, entry)
            return self._do_unknown(p)
        bill = self._bill()
        kind = entry["type"]
        if kind == "add":
            for u in entry["lines"]:
                line = next((l for l in bill["lines"] if l["product_id"] == u["product_id"]), None)
                if line:
                    line["qty"] = round(line["qty"] - u["qty"], 3)
            bill["lines"] = [l for l in bill["lines"] if l["qty"] > 0.0001]
            self._save_bill(bill)
            total = self._bill_total()
            return Reply(f"Hata diya: {entry.get('label', 'aakhri saamaan')}. Total {money(total)}.",
                         f"आख़िरी सामान हटा दिया। कुल {money_say(total)}।", highlight={"type": "bill"})
        if kind == "restore":
            for u in entry["lines"]:
                bill["lines"].append({"id": bill["next_id"], "product_id": u["product_id"], "qty": u["qty"]})
                bill["next_id"] += 1
            self._save_bill(bill)
            return Reply("Saamaan wapas bill mein daal diya.", "सामान वापस बिल में डाल दिया।", highlight={"type": "bill"})
        if kind == "bill":
            if entry.get("ledger_id"):
                self._reverse(entry["ledger_id"], "Galti sudhaari: bill radd")
            lines = self._void_bill(entry["bill_id"])
            bill["lines"] = []
            for r in lines:
                bill["lines"].append({"id": bill["next_id"], "product_id": r["product_id"], "qty": r["qty"]})
                bill["next_id"] += 1
            self._save_bill(bill)
            return Reply(f"Radd kiya: {entry['label']}. Saamaan wapas counter par hai.",
                         "बिल रद्द किया। सामान वापस काउंटर पर है।", highlight={"type": "bill"})
        if kind == "ledger":
            self._reverse(entry["ledger_id"], "Galti sudhaari")
            return Reply(f"Radd kiya: {entry['label']}.", "आख़िरी एंट्री रद्द कर दी।")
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

    def _do_unknown(self, p: Parse) -> Reply:
        return Reply("Samajh nahi aaya. Aise boliye: 'do kilo aata' ya 'Ramesh ka kitna baaki hai'.",
                     "समझ नहीं आया। ऐसे बोलिए: दो किलो आटा, या रमेश का कितना बाकी है।", "error", status="failed")


def _days(n: int):
    from datetime import timedelta
    return timedelta(days=n)
