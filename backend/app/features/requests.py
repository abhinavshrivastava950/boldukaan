"""Unfilled customer demand, with append-only arrivals and cancellations."""

import json
from datetime import timedelta

from . import Feature
from ..db import iso
from ..lang.normalize import pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Parse, pretty_name
from ..lang.translit import has_devanagari
from .stock import keys, matching_products, name_key, product, whatsapp_draft


SCHEMA = """
CREATE TABLE IF NOT EXISTS customer_requests (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    customer_id INTEGER REFERENCES customers(id),
    customer_name TEXT NOT NULL,
    item_name TEXT NOT NULL,
    product_id INTEGER REFERENCES products(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS requests_shop ON customer_requests(shop_id, id);
CREATE TABLE IF NOT EXISTS customer_request_events (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    request_id INTEGER NOT NULL REFERENCES customer_requests(id),
    kind TEXT NOT NULL CHECK (kind IN ('ready', 'cancel')),
    movement_id INTEGER REFERENCES stock_movements(id),
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, request_id, movement_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS request_cancel_once
    ON customer_request_events(shop_id, request_id) WHERE kind = 'cancel';
"""


def add_request(db, shop_id, customer_name, item_name, at, *, customer_id=None, product_id=None):
    customer_name = customer_name.strip()
    item_name = item_name.strip()
    if customer_id is not None:
        customer = db.one("SELECT name FROM customers WHERE shop_id = ? AND id = ?", (shop_id, customer_id))
        if customer is None:
            raise ValueError("unknown customer")
        customer_name = customer["name"]
    if product_id is not None:
        item_name = product(db, shop_id, product_id)["name"]
    if not name_key(customer_name) or not name_key(item_name):
        raise ValueError("customer and item are required")
    return db.run(
        "INSERT INTO customer_requests (shop_id, customer_id, customer_name, item_name, product_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)", (shop_id, customer_id, customer_name, item_name, product_id, iso(at)),
    )


def cancel_request(db, shop_id, request_id, at):
    if db.one("SELECT id FROM customer_requests WHERE shop_id = ? AND id = ?", (shop_id, request_id)) is None:
        raise ValueError("unknown request")
    if db.one("SELECT id FROM customer_request_events WHERE shop_id = ? AND request_id = ? AND kind = 'cancel'",
              (shop_id, request_id)):
        return None
    return db.run(
        "INSERT INTO customer_request_events (shop_id, request_id, kind, created_at) VALUES (?, ?, 'cancel', ?)",
        (shop_id, request_id, iso(at)),
    )


def list_requests(db, shop_id, status=None):
    """A request stays ready while at least one matching arrival remains active."""
    if status not in (None, "open", "ready", "cancelled"):
        raise ValueError("unknown request status")
    rows = db.q(
        "SELECT q.*, c.phone, CASE"
        " WHEN EXISTS (SELECT 1 FROM customer_request_events e WHERE e.shop_id = q.shop_id"
        " AND e.request_id = q.id AND e.kind = 'cancel') THEN 'cancelled'"
        " WHEN EXISTS (SELECT 1 FROM customer_request_events e WHERE e.shop_id = q.shop_id"
        " AND e.request_id = q.id AND e.kind = 'ready' AND NOT EXISTS"
        " (SELECT 1 FROM stock_movements m WHERE m.shop_id = e.shop_id AND m.type = 'reversal'"
        " AND m.ref_type IN ('stock_movement', 'movement') AND m.ref_id = e.movement_id)) THEN 'ready'"
        " ELSE 'open' END AS status"
        " FROM customer_requests q LEFT JOIN customers c ON c.id = q.customer_id AND c.shop_id = q.shop_id"
        " WHERE q.shop_id = ? ORDER BY q.created_at, q.id", (shop_id,),
    )
    result = []
    for row in rows:
        if status is not None and row["status"] != status:
            continue
        entry = dict(row)
        phone = entry.pop("phone")
        if entry["status"] == "ready":
            message = f"Namaste {entry['customer_name']}, aapka {entry['item_name']} aa gaya hai."
            entry["draft"] = whatsapp_draft(message, phone)
        result.append(entry)
    return result


def record_arrival(db, shop_id, movement_id):
    """Associate an incoming stock movement with the matching requests."""
    incoming = db.one(
        "SELECT m.* FROM stock_movements m WHERE m.shop_id = ? AND m.id = ? AND m.type = 'stock_in'"
        " AND m.qty > 0 AND NOT EXISTS (SELECT 1 FROM stock_movements r"
        " WHERE r.shop_id = m.shop_id AND r.type = 'reversal'"
        " AND r.ref_type IN ('stock_movement', 'movement') AND r.ref_id = m.id)",
        (shop_id, movement_id),
    )
    if incoming is None:
        return []
    pid = incoming["product_id"]
    catalog = [dict(p, aliases=json.loads(p["aliases"] or "[]")) for p in db.q(
        "SELECT id, name, name_hi, aliases FROM products WHERE shop_id = ? AND archived = 0", (shop_id,),
    )]
    newly_ready = []
    for request in list_requests(db, shop_id):
        if request["status"] == "cancelled" or request["created_at"] > incoming["created_at"]:
            continue
        ids = ([request["product_id"]] if request["product_id"] is not None
               else matching_products(catalog, request["item_name"]))
        if ids != [pid]:
            continue
        db.run(
            "INSERT INTO customer_request_events (shop_id, request_id, kind, movement_id, created_at)"
            " VALUES (?, ?, 'ready', ?, ?) ON CONFLICT (shop_id, request_id, movement_id) DO NOTHING",
            (shop_id, request["id"], movement_id, incoming["created_at"]),
        )
        if request["status"] == "open":
            newly_ready.append(request["id"])
    return newly_ready


def seed_requests(db, shop_id, at):
    add_request(db, shop_id, "Seema", "Gluten-free aata", at - timedelta(days=2))
    add_request(db, shop_id, "Raju", "Jowar ka aata", at - timedelta(days=1))


NOTIFY_KEYS = keys("batana batao batayein inform notify बताना बताओ बताएँ")
ARRIVING_KEYS = keys("aate aati aane aajaye aaye arrives arriving आते आती आने आए")
CUSTOMER_KEYS = keys("customer customers grahak grahakon ग्राहक ग्राहकों")
REQUEST_KEYS = keys("request requests रिक्वेस्ट")


def display_name(tokens):
    raw = " ".join(t.raw for t in tokens)
    return (pretty_name(tokens) if has_devanagari(raw) else raw), raw


def customer_matches(customers, spoken):
    key = name_key(spoken)
    if not key:
        return []
    full, first = [], []
    for customer in customers:
        names = [name_key(customer["name"]), name_key(customer.get("name_hi") or "")]
        if key in names:
            full.append(customer)
        elif len(key) == 1 and any(name[:1] == key for name in names):
            first.append(customer)
    return full or first


class RequestsFeature(Feature):
    name = "requests"
    schema = SCHEMA
    priority = 79

    def detect(self, u):
        words = {t.key for t in u.words}
        if words & CUSTOMER_KEYS and words & keys("mangwana mangana order मँगवाना मंगवाना"):
            return Parse("requests.list", 1, u.text, extra={"strong": True})
        if words & REQUEST_KEYS and words & keys("ready taiyar tayyar तैयार"):
            return Parse("requests.ready", 1, u.text, extra={"strong": True})
        if not (words & NOTIFY_KEYS and words & ARRIVING_KEYS and pkey("ko") in words):
            return None
        tokens = u.words
        ko = next(i for i, t in enumerate(tokens) if t.key == pkey("ko"))
        arrival = next((i for i in range(ko + 1, len(tokens)) if tokens[i].key in ARRIVING_KEYS), None)
        if arrival is None or not any(t.key in NOTIFY_KEYS for t in tokens[arrival + 1:]):
            return None
        customer, customer_raw = display_name(tokens[:ko])
        item, item_raw = display_name(tokens[ko + 1:arrival])
        return Parse("requests.add", 1, u.text, extra={
            "strong": True, "customer": customer, "item": item,
            "customer_raw": customer_raw, "item_raw": item_raw,
        })

    def handle(self, ctx, p):
        if p.intent == "requests.add":
            action = {k: v for k, v in p.extra.items() if k != "strong"}
            return self.prepare(ctx, dict(action, feature=self.name, op="add"))
        return self.request_list(ctx, status="ready" if p.intent == "requests.ready" else "open")

    def prepare(self, ctx, action):
        if not name_key(action["customer_raw"]):
            return ctx.shop.ask(self.name, "customer", "Kisko batana hai?", "किसको बताना है?", action)
        if not name_key(action["item_raw"]):
            return ctx.shop.ask(self.name, "item", "Kaunsa saamaan chahiye?", "कौन सा सामान चाहिए?", action)
        if "customer_id" not in action:
            customers = customer_matches(ctx.shop.customers(), action["customer_raw"])
            if len(customers) > 1:
                action["customer_choices"] = [c["id"] for c in customers]
                return ctx.shop.ask(
                    self.name, "customer", "Kaun se grahak?", "कौन से ग्राहक?", action,
                    options=[{"label": c["name"], "send": str(i)} for i, c in enumerate(customers, 1)],
                )
            action["customer_id"] = customers[0]["id"] if customers else None
        if "product_id" not in action:
            products = ctx.shop.products()
            ids = matching_products(products, action["item_raw"])
            if len(ids) > 1:
                action["item_choices"] = ids
                return ctx.shop.ask(
                    self.name, "item", "Kaunsa saamaan chahiye?", "कौन सा सामान चाहिए?", action,
                    options=[{"label": p["name"], "send": str(ids.index(p["id"]) + 1)}
                             for p in products if p["id"] in ids],
                )
            action["product_id"] = ids[0] if ids else None
        customer = ctx.shop.customer(action["customer_id"]) if action["customer_id"] is not None else None
        row = (product(ctx.db, ctx.shop_id, action["product_id"]) if action["product_id"] is not None else None)
        name = customer["name"] if customer else action["customer"]
        item = row["name"] if row else action["item"]
        customer_hi = customer["name_hi"] if customer else action["customer_raw"]
        item_hi = row["name_hi"] if row else action["item_raw"]
        text = f"{name} ke liye {item} likhun?"
        say = f"{customer_hi} के लिए {item_hi} लिखूँ?"
        return ctx.shop.confirm(action, text, say, card={
            "type": "requests.confirm", "customer": name, "item": item,
        })

    def answer(self, ctx, pending, p):
        if "." in p.intent:
            return None
        kind = pending["feature_kind"]
        action = pending["data"].copy()
        choices = action.get(f"{kind}_choices")
        tokens = [t for t in tokenize(p.heard) if not t.sep]
        number = read_number(tokens, 0)
        index = p.ordinal or (number[0] if number and number[1] == len(tokens) else 0)
        if choices and index:
            if 1 <= index <= len(choices) and index == int(index):
                action["customer_id" if kind == "customer" else "product_id"] = choices[int(index) - 1]
        elif choices:
            if kind == "customer":
                labels = [c for c in ctx.shop.customers() if c["id"] in choices]
                matches = [c["id"] for c in customer_matches(labels, p.heard)]
            else:
                labels = [r for r in ctx.shop.products() if r["id"] in choices]
                matches = matching_products(labels, p.heard)
            if len(matches) == 1:
                action["customer_id" if kind == "customer" else "product_id"] = matches[0]
        else:
            action[kind], action[f"{kind}_raw"] = display_name(tokens)
        return self.prepare(ctx, action)

    def confirmed(self, ctx, action):
        from ..engine import Reply

        rid = add_request(ctx.db, ctx.shop_id, action["customer"], action["item"], ctx.now(),
                          customer_id=action["customer_id"], product_id=action["product_id"])
        ctx.shop.push_undo({"feature": self.name, "label": action["item"], "id": rid})
        return Reply("Likh liya. Saamaan aayega toh yaad dila denge.",
                     "लिख लिया। सामान आएगा तो याद दिला देंगे।")

    def undo(self, ctx, entry):
        from ..engine import Reply

        cancel_request(ctx.db, ctx.shop_id, entry["id"], ctx.now())
        return Reply("Grahak ki request hata di.", "ग्राहक की रिक्वेस्ट हटा दी।")

    def on_event(self, ctx, event, data):
        if event != "stock_changed" or data.get("type") != "stock_in":
            return
        mid = data.get("movement_id")
        if mid is None:
            movement = ctx.db.one(
                "SELECT id FROM stock_movements WHERE shop_id = ? AND product_id = ?"
                " AND type = 'stock_in' AND qty = ? ORDER BY id DESC LIMIT 1",
                (ctx.shop_id, data["product_id"], data["qty"]),
            )
            mid = movement["id"] if movement else None
        if mid is not None:
            record_arrival(ctx.db, ctx.shop_id, mid)

    def request_list(self, ctx, status):
        from ..engine import Reply

        entries = list_requests(ctx.db, ctx.shop_id, status)
        card = {"type": f"requests.{status}", "items": entries}
        if not entries:
            if status == "ready":
                return Reply("Abhi kisi grahak ka saamaan nahi aaya.",
                             "अभी किसी ग्राहक का सामान नहीं आया।", card=card)
            return Reply("Abhi koi request baaki nahi hai. Boliye, 'Meena ko aloo aate hi batana'.",
                         "अभी कोई रिक्वेस्ट बाक़ी नहीं है। बोलिए, 'मीना को आलू आते ही बताना'।", card=card)
        count = len(entries)
        if status == "ready":
            return Reply(f"{count} grahak ka saamaan aa gaya.", f"{count} ग्राहक का सामान आ गया।",
                         card=card, link={"label": "WhatsApp draft", "url": entries[0]["draft"]})
        labels = ", ".join(f"{r['item_name']} ({r['customer_name']})" for r in entries)
        return Reply(f"Grahakon ke liye mangwana hai: {labels}.",
                     f"{count} ग्राहकों के लिए सामान मँगवाना है।", card=card)

    def seed(self, ctx, t0):
        seed_requests(ctx.db, ctx.shop_id, t0)

    def state(self, ctx):
        entries = list_requests(ctx.db, ctx.shop_id)
        return {status: [r for r in entries if r["status"] == status] for status in ("open", "ready")}


FEATURE = RequestsFeature()
