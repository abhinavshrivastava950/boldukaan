"""Customer delivery orders, with stock reserved until a bill or cancellation."""

from __future__ import annotations

import re
from . import Feature
from ..db import iso
from ..fmt import money, money_say, qty_label, qty_say
from ..lang.normalize import tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse
from .stock import name_key, product


SCHEMA = """
CREATE TABLE IF NOT EXISTS customer_orders (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    customer_id INTEGER,
    customer_name TEXT NOT NULL,
    delivery_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, customer_id) REFERENCES customers(shop_id, id)
);
CREATE INDEX IF NOT EXISTS customer_orders_shop ON customer_orders(shop_id, id);
CREATE TABLE IF NOT EXISTS customer_order_items (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty REAL NOT NULL CHECK (qty > 0),
    price_paise INTEGER NOT NULL CHECK (typeof(price_paise) = 'integer' AND price_paise >= 0),
    UNIQUE (shop_id, order_id, product_id),
    FOREIGN KEY (shop_id, order_id) REFERENCES customer_orders(shop_id, id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id)
);
CREATE TABLE IF NOT EXISTS customer_order_events (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('assigned', 'cancelled', 'billed', 'reopened')),
    helper_name TEXT,
    bill_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (shop_id, order_id) REFERENCES customer_orders(shop_id, id)
);
CREATE INDEX IF NOT EXISTS customer_order_events_order ON customer_order_events(shop_id, order_id, id);
"""


_CREATE_HI = re.compile(r"^\s*(?P<customer>.+?)\s+(?:ji\s+)?ka\s+order\s*[:,-]?\s*(?P<body>.*)$", re.I)
_CREATE_EN = re.compile(r"^\s*order\s+for\s+(?P<customer>[^:,]+)\s*[:,]\s*(?P<body>.*)$", re.I)
_DELIVERY = re.compile(
    r"(?P<when>(?:(?:delivery|deliver)\s+(?:at|by)\s+)?"
    r"(?:(?:subah|dopahar|shaam|raat|morning|afternoon|evening|night)\s+)?"
    r"\d{1,2}(?::\d{2})?\s*(?:baje|am|pm)(?:\s+delivery)?)\s*$", re.I,
)
_ACTION_HI = re.compile(r"^\s*(?P<customer>.+?)\s+(?:ji\s+)?ka\s+order\s+(?P<action>bill\s+karo|cancel(?:\s+karo)?|radd\s+karo)\s*[.!]?\s*$", re.I)
_ACTION_EN = re.compile(r"^\s*(?P<action>bill|cancel)\s+(?P<customer>.+?)['’]?s\s+order\s*[.!]?\s*$", re.I)
_ASSIGN_HI = re.compile(r"^\s*(?P<helper>.+?)\s+deliver\s+karega\s*[.!]?\s*$", re.I)
_ASSIGN_EN = re.compile(r"^\s*(?P<helper>.+?)\s+will\s+deliver\s*[.!]?\s*$", re.I)


def _clean_name(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip(" \t:,-."))
    return re.sub(r"\s+ji$", "", value, flags=re.I).strip()


def _delivery(text: str) -> tuple[str, str] | None:
    match = _DELIVERY.search(text.strip())
    if not match:
        return None
    return text[:match.start()].rstrip(" ,;"), match.group("when").strip()


def _status(ctx, order_id: int) -> tuple[str, str | None, str | None]:
    events = ctx.db.q("SELECT kind, helper_name, bill_id FROM customer_order_events"
                      " WHERE shop_id = ? AND order_id = ? ORDER BY id", (ctx.shop_id, order_id))
    status, bill_id, helper = "open", None, None
    for event in events:
        if event["kind"] in {"cancelled", "billed", "reopened"}:
            status = "open" if event["kind"] == "reopened" else event["kind"]
            bill_id = event["bill_id"]
        elif event["kind"] == "assigned":
            helper = event["helper_name"] or None
    return status, helper, bill_id


def list_orders(ctx, *, open_only: bool = True) -> list[dict]:
    orders = []
    for row in ctx.db.q("SELECT * FROM customer_orders WHERE shop_id = ? ORDER BY id DESC", (ctx.shop_id,)):
        status, helper, bill_id = _status(ctx, row["id"])
        if open_only and status != "open":
            continue
        items = [dict(item) for item in ctx.db.q(
            "SELECT i.product_id, i.qty, i.price_paise, p.name, p.name_hi, p.unit"
            " FROM customer_order_items i JOIN products p ON p.shop_id = i.shop_id AND p.id = i.product_id"
            " WHERE i.shop_id = ? AND i.order_id = ? ORDER BY i.id", (ctx.shop_id, row["id"]))]
        orders.append({**dict(row), "status": status, "helper_name": helper, "bill_id": bill_id,
                       "items": items, "reserved": status == "open"})
    return orders


def reserved_qty(ctx, product_id: int) -> float:
    active = [order["id"] for order in list_orders(ctx) if order["status"] == "open"]
    if not active:
        return 0
    placeholders = ",".join("?" for _ in active)
    return ctx.db.one(
        f"SELECT COALESCE(SUM(qty), 0) AS qty FROM customer_order_items"
        f" WHERE shop_id = ? AND product_id = ? AND order_id IN ({placeholders})",
        (ctx.shop_id, product_id, *active),
    )["qty"]


def _active_order(ctx, order_id: int) -> dict | None:
    row = ctx.db.one("SELECT * FROM customer_orders WHERE shop_id = ? AND id = ?", (ctx.shop_id, order_id))
    if row is None or _status(ctx, order_id)[0] != "open":
        return None
    return dict(row)


def _record_event(ctx, order_id: int, kind: str, *, helper_name=None, bill_id=None) -> int:
    return ctx.db.run(
        "INSERT INTO customer_order_events (shop_id, order_id, kind, helper_name, bill_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (ctx.shop_id, order_id, kind, helper_name, bill_id, iso(ctx.now())),
    )


class OrdersFeature(Feature):
    name = "orders"
    schema = SCHEMA
    priority = 65

    def detect(self, u):
        raw = (u.text or "").strip()
        if match := _ACTION_HI.match(raw):
            action = "bill" if match.group("action").casefold().startswith("bill") else "cancel"
            return Parse(f"orders.{action}", 1, raw,
                         extra={"strong": True, "customer_name": _clean_name(match.group("customer"))})
        if match := _ACTION_EN.match(raw):
            return Parse(f"orders.{match.group('action').casefold()}", 1, raw,
                         extra={"strong": True, "customer_name": _clean_name(match.group("customer"))})
        if match := _CREATE_HI.match(raw):
            customer = _clean_name(match.group("customer"))
            body = match.group("body")
            delivery = _delivery(body)
            item_text = delivery[0] if delivery else body
            items = [item for item in u.core.items if item.product_id is not None]
            unknown = [item for item in u.core.items if item.product_id is None
                       and name_key(item.name) != name_key(customer)
                       and not set(item.name.casefold().split()) <= {
                           "deliver", "delivery", "baje", "am", "pm", "at", "by",
                           "morning", "evening", "night", "afternoon", "shaam", "subah",
                       }]
            return Parse("orders.create", 1, raw, items=items, extra={
                "strong": True, "customer_name": customer, "delivery_text": delivery[1] if delivery else "",
                "item_text": item_text, "items_error": bool(unknown) or not items,
                "language": u.language,
            })
        if match := _CREATE_EN.match(raw):
            customer = _clean_name(match.group("customer"))
            body = match.group("body")
            delivery = _delivery(body)
            item_text = delivery[0] if delivery else body
            items = [item for item in u.core.items if item.product_id is not None]
            unknown = [item for item in u.core.items if item.product_id is None
                       and name_key(item.name) != name_key(customer)
                       and not set(item.name.casefold().split()) <= {
                           "deliver", "delivery", "baje", "am", "pm", "at", "by",
                           "morning", "evening", "night", "afternoon", "shaam", "subah",
                       }]
            return Parse("orders.create", 1, raw, items=items, extra={
                "strong": True, "customer_name": customer, "delivery_text": delivery[1] if delivery else "",
                "item_text": item_text, "items_error": bool(unknown) or not items,
                "language": u.language,
            })
        if match := _ASSIGN_HI.match(raw) or _ASSIGN_EN.match(raw):
            helper = _clean_name(match.group("helper"))
            if helper:
                return Parse("orders.assign", 1, raw, extra={"strong": True, "helper_name": helper})
        return None

    def handle(self, ctx, p):
        if p.intent == "orders.create":
            return self.prepare_create(ctx, p)
        if p.intent == "orders.assign":
            open_orders = list_orders(ctx)
            if len(open_orders) == 1:
                return self.prepare_assign(ctx, open_orders[0]["id"], p.extra["helper_name"])
            if not open_orders:
                return self.empty_reply()
            return ctx.shop.ask(self.name, "order", "Kis customer ka order?", "किस ग्राहक का ऑर्डर?", {
                "op": "select_assign", "helper_name": p.extra["helper_name"],
                "order_ids": [order["id"] for order in open_orders],
            }, options=[{"label": order["customer_name"], "send": str(i)}
                        for i, order in enumerate(open_orders, 1)])
        customer = p.extra["customer_name"]
        matches = [order for order in list_orders(ctx) if name_key(order["customer_name"]) == name_key(customer)]
        if len(matches) != 1:
            return self.empty_reply() if not matches else ctx.shop.ask(
                self.name, "order", "Us customer ke kai orders hain. Kaunsa?", "उस ग्राहक के कई ऑर्डर हैं। कौन सा?",
                {"op": "select_customer_order", "target_op": p.intent.removeprefix("orders."),
                 "customer_name": customer,
                 "order_ids": [order["id"] for order in matches]},
                options=[{"label": f"Order {order['id']} · {order['delivery_text']}", "send": str(i)}
                         for i, order in enumerate(matches, 1)])
        order = matches[0]
        return self.prepare_bill(ctx, order) if p.intent == "orders.bill" else self.prepare_cancel(ctx, order)

    def prepare_create(self, ctx, p):
        from ..engine import Reply

        if "lines" in p.extra:
            action = p.extra.copy()
            if problem := self._reserve_error(ctx, action["lines"]):
                return Reply(problem[0], problem[1], "warn", status="failed")
            return self._confirm_create(ctx, action)
        if p.extra.get("items_error"):
            return Reply("Order ke items samajh nahi aaye. Har item aur quantity saaf boliye.",
                         "ऑर्डर का सामान समझ नहीं आया। हर सामान और मात्रा साफ़ बोलिए।", "warn", status="failed")
        action = {"op": "create", "customer_name": p.extra["customer_name"],
                  "customer_id": None, "delivery_text": p.extra["delivery_text"],
                  "lines": [], "language": p.extra.get("language")}
        candidates = [customer for customer in ctx.shop.customers()
                      if name_key(customer["name"]) == name_key(action["customer_name"])
                      or name_key(customer.get("name_hi") or "") == name_key(action["customer_name"])]
        if len(candidates) == 1:
            action["customer_id"] = candidates[0]["id"]
            action["customer_name"] = candidates[0]["name"]
        for item in p.items:
            product_row = product(ctx.db, ctx.shop_id, item.product_id)
            qty = ctx.shop._qty_for(item, product_row)
            if qty <= 0:
                return Reply("Har item ki quantity saaf boliye.", "हर सामान की मात्रा साफ़ बोलिए।", "warn", status="failed")
            action["lines"].append({"product_id": product_row["id"], "qty": qty,
                                    "name": product_row["name"], "name_hi": product_row["name_hi"],
                                    "unit": product_row["unit"], "price_paise": product_row["price_paise"]})
        if not action["delivery_text"]:
            return ctx.shop.ask(self.name, "delivery", "Delivery ka time kya hai?", "डिलीवरी का समय क्या है?", action)
        return self._confirm_create(ctx, action)

    def _confirm_create(self, ctx, action):
        from ..engine import Reply

        if problem := self._reserve_error(ctx, action["lines"]):
            return Reply(problem[0], problem[1], "warn", status="failed")
        text_lines = ", ".join(f"{qty_label(line['qty'], line['unit'])} {line['name']}" for line in action["lines"])
        say_lines = ", ".join(f"{qty_say(line['qty'], line['unit'])} {line['name_hi']}" for line in action["lines"])
        if action.get("language") == "en-IN":
            text = f"Order for {action['customer_name']}: {text_lines}, delivery {action['delivery_text']}. Save?"
            say = f"Order for {action['customer_name']}: {say_lines}, delivery {action['delivery_text']}. Save?"
        else:
            text = f"{action['customer_name']} ke liye {text_lines}, delivery {action['delivery_text']}. Order likhun?"
            say = f"{action['customer_name']} ke liye {say_lines}, delivery {action['delivery_text']}. Order likhun?"
        card = {"type": "orders.review", "customer_name": action["customer_name"],
                "delivery_text": action["delivery_text"], "items": action["lines"]}
        return ctx.shop.confirm(dict(action, feature=self.name), text, say, card=card)

    def _reserve_error(self, ctx, lines):
        requested = {}
        for line in lines:
            requested[line["product_id"]] = requested.get(line["product_id"], 0) + line["qty"]
        for product_id, qty in requested.items():
            row = product(ctx.db, ctx.shop_id, product_id)
            available = max(0, row["stock"] - reserved_qty(ctx, product_id))
            if qty > available + 1e-9:
                label = qty_label(available, row["unit"])
                spoken = qty_say(available, row["unit"])
                return (f"{row['name']} ka {label} hi unreserved stock hai; order nahi liya.",
                        f"{row['name_hi']} का {spoken} ही बिना रिज़र्व स्टॉक है। ऑर्डर नहीं लिया।")
        return None

    def prepare_assign(self, ctx, order_id, helper):
        from ..engine import Reply

        order = _active_order(ctx, order_id)
        if not order:
            return self.empty_reply()
        return ctx.shop.confirm({"feature": self.name, "op": "assign", "order_id": order_id,
                                 "helper_name": helper},
                                f"{helper} {order['customer_name']} ka order deliver karega. Likhun?",
                                f"{helper} {order['customer_name']} का ऑर्डर पहुँचाएगा। लिखूँ?",
                                card={"type": "orders.assign_review", "customer_name": order["customer_name"],
                                      "helper_name": helper})

    def prepare_cancel(self, ctx, order):
        return ctx.shop.confirm({"feature": self.name, "op": "cancel", "order_id": order["id"]},
                                f"{order['customer_name']} ka order cancel karke stock chhodun?",
                                f"{order['customer_name']} का ऑर्डर रद्द करके स्टॉक छोड़ूँ?",
                                card={"type": "orders.cancel_review", "customer_name": order["customer_name"],
                                      "items": order["items"]})

    def prepare_bill(self, ctx, order):
        return ctx.shop.confirm({"feature": self.name, "op": "bill", "order_id": order["id"]},
                                f"{order['customer_name']} ka order bill mein badalun aur stock reservation chhodun?",
                                f"{order['customer_name']} का ऑर्डर बिल में बदलकर रिज़र्व स्टॉक छोड़ूँ?",
                                card={"type": "orders.bill_review", "customer_name": order["customer_name"],
                                      "items": order["items"], "delivery_text": order["delivery_text"]})

    def answer(self, ctx, pending, p):
        if pending["feature_kind"] == "delivery":
            action = pending["data"].copy()
            parsed = _delivery(p.transcript or p.heard)
            if not parsed:
                return ctx.shop.ask(self.name, "delivery", "Delivery ka time kya hai?", "डिलीवरी का समय क्या है?", action)
            action["delivery_text"] = parsed[1]
            if problem := self._reserve_error(ctx, action["lines"]):
                from ..engine import Reply
                return Reply(problem[0], problem[1], "warn", status="failed")
            return self._confirm_create(ctx, action)
        if pending["feature_kind"] == "order":
            action = pending["data"]
            tokens = [token for token in tokenize(p.heard) if not token.sep]
            number = read_number(tokens, 0)
            index = p.ordinal or (number[0] if number and number[1] == len(tokens) else None)
            if index is None or not 1 <= index <= len(action["order_ids"]):
                from ..engine import Reply
                return Reply(pending["prompt"], pending["say"], "ask", actions=pending["options"], status="asked")
            order_id = action["order_ids"][int(index) - 1]
            if action["op"] == "select_assign":
                return self.prepare_assign(ctx, order_id, action["helper_name"])
            selected = next((order for order in list_orders(ctx) if order["id"] == order_id), None)
            if selected is None:
                return self.empty_reply()
            return self.prepare_bill(ctx, selected) if action["target_op"] == "bill" else self.prepare_cancel(ctx, selected)
        return None

    def confirmed(self, ctx, action):
        from ..engine import Reply
        op = action["op"]
        if op == "create":
            if problem := self._reserve_error(ctx, action["lines"]):
                return Reply(problem[0], problem[1], "warn", status="failed")
            order_id = ctx.db.run(
                "INSERT INTO customer_orders (shop_id, customer_id, customer_name, delivery_text, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (ctx.shop_id, action["customer_id"], action["customer_name"], action["delivery_text"], iso(ctx.now())),
            )
            for line in action["lines"]:
                ctx.db.run("INSERT INTO customer_order_items"
                           " (shop_id, order_id, product_id, qty, price_paise) VALUES (?, ?, ?, ?, ?)",
                           (ctx.shop_id, order_id, line["product_id"], line["qty"], line["price_paise"]))
            ctx.shop.push_undo({"feature": self.name, "op": "create", "order_id": order_id,
                                "label": f"Order {action['customer_name']}"})
            row = next(order for order in list_orders(ctx) if order["id"] == order_id)
            ctx.shop.emit("order_created", order_id=order_id, customer_name=row["customer_name"])
            return Reply(f"Order {order_id} likh liya. {action['customer_name']} ke liye {len(row['items'])} items,"
                         f" delivery {action['delivery_text']}.",
                         f"ऑर्डर लिख लिया। {action['customer_name']} के लिए {len(row['items'])} सामान,"
                         f" डिलीवरी {action['delivery_text']}।",
                         card={"type": "orders.saved", "order": row})
        order = _active_order(ctx, action["order_id"])
        if not order:
            return Reply("Yeh order ab khula nahi hai.", "यह ऑर्डर अब खुला नहीं है।", "warn", status="failed")
        if op == "assign":
            previous_helper = _status(ctx, order["id"])[1]
            _record_event(ctx, order["id"], "assigned", helper_name=action["helper_name"])
            ctx.shop.push_undo({"feature": self.name, "op": "restore_helper", "order_id": order["id"],
                                "helper_name": previous_helper, "label": "delivery helper"})
            return Reply(f"{action['helper_name']} deliver karega.",
                         f"{action['helper_name']} डिलीवरी करेगा।",
                         card={"type": "orders.assigned", "customer_name": order["customer_name"],
                               "helper_name": action["helper_name"]})
        if op == "cancel":
            _record_event(ctx, order["id"], "cancelled")
            ctx.shop.push_undo({"feature": self.name, "op": "reopen", "order_id": order["id"],
                                "label": f"Order {order['customer_name']}"})
            return Reply("Order cancel. Stock reservation chhod di.", "ऑर्डर रद्द। रिज़र्व स्टॉक छोड़ दिया।",
                         card={"type": "orders.cancelled", "customer_name": order["customer_name"]})
        if op == "bill":
            lines = [dict(row) for row in ctx.db.q(
                "SELECT product_id, qty FROM customer_order_items WHERE shop_id = ? AND order_id = ? ORDER BY id",
                (ctx.shop_id, order["id"]))]
            for line in lines:
                product(ctx.db, ctx.shop_id, line["product_id"])
            session = ctx.shop._session()
            bill = ctx.shop._new_open_bill(session, order["customer_id"])
            if order["customer_id"] is None:
                bill["label"] = f"{order['customer_name']} · Order {order['id']}"
            for line in lines:
                bill["lines"].append({"id": bill["next_id"], "product_id": line["product_id"], "qty": line["qty"]})
                bill["next_id"] += 1
            ctx.shop._save_session(session)
            total = sum(row["line_paise"] for row in ctx.shop.bill_lines(bill))
            _record_event(ctx, order["id"], "billed", bill_id=bill["id"])
            return Reply(f"Order bill khul gaya, total {money(total)}. Cash, UPI ya udhaar boliye.",
                         f"ऑर्डर का बिल खुल गया। कुल {money_say(total)}। नकद, यूपीआई या उधार बोलिए।",
                         card={"type": "orders.billed", "order_id": order["id"], "bill_id": bill["id"],
                               "customer_name": order["customer_name"], "total_paise": total},
                         highlight={"type": "bill", "id": bill["id"]}, navigate="counter")
        return Reply("Order ka kaam samajh nahi aaya.", "ऑर्डर का काम समझ नहीं आया।", "warn", status="failed")

    def undo(self, ctx, entry):
        from ..engine import Reply

        order_id = entry["order_id"]
        if entry["op"] == "create":
            if _active_order(ctx, order_id):
                _record_event(ctx, order_id, "cancelled")
                return Reply("Order hata diya, stock chhod diya.", "ऑर्डर हटा दिया, स्टॉक छोड़ दिया।")
        elif entry["op"] == "restore_helper" and _active_order(ctx, order_id):
            _record_event(ctx, order_id, "assigned", helper_name=entry.get("helper_name") or "")
            return Reply("Delivery helper ka badlaav wapas liya.", "डिलीवरी सहायक का बदलाव वापस लिया।")
        elif entry["op"] == "reopen":
            _record_event(ctx, order_id, "reopened")
            return Reply("Order phir se khol diya, stock reserve hai.", "ऑर्डर फिर खोल दिया, स्टॉक रिज़र्व है।")
        return Reply("Order ab badal chuka hai; undo nahi hua.", "ऑर्डर बदल चुका है; वापस नहीं हुआ।", "warn", status="failed")

    def state(self, ctx):
        return {"open": list_orders(ctx), "reserved": self._reservation_state(ctx)}

    def _reservation_state(self, ctx):
        totals = {}
        for order in list_orders(ctx):
            if order["status"] == "open":
                for line in order["items"]:
                    totals[line["product_id"]] = totals.get(line["product_id"], 0) + line["qty"]
        return totals

    def line_check(self, ctx, product_row, qty):
        reserved = reserved_qty(ctx, product_row["id"])
        if reserved <= 0 or qty <= max(0, product_row["stock"] - reserved) + 1e-9:
            return None
        available = max(0, product_row["stock"] - reserved)
        return (f"{qty_label(reserved, product_row['unit'])} {product_row['name']} customer order ke liye reserved hai;"
                f" sirf {qty_label(available, product_row['unit'])} khula stock hai.",
                f"{qty_say(reserved, product_row['unit'])} {product_row['name_hi']} ग्राहक के ऑर्डर के लिए रिज़र्व है;"
                f" सिर्फ़ {qty_say(available, product_row['unit'])} खुला स्टॉक है।")

    @staticmethod
    def empty_reply():
        from ..engine import Reply
        return Reply("Koi khula customer order nahi mila.", "कोई खुला ग्राहक ऑर्डर नहीं मिला।", "warn", status="failed")

FEATURE = OrdersFeature()
