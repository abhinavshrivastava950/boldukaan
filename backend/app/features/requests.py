"""Unfilled customer demand, with append-only arrivals and cancellations."""

import json
from datetime import timedelta

from ..db import iso
from .stock import matching_products, name_key, product, whatsapp_draft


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
        " AND m.ref_type = 'stock_movement' AND m.ref_id = e.movement_id)) THEN 'ready'"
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
        " WHERE r.shop_id = m.shop_id AND r.type = 'reversal' AND r.ref_type = 'stock_movement' AND r.ref_id = m.id)",
        (shop_id, movement_id),
    )
    if incoming is None:
        return []
    pid = incoming["product_id"]
    catalog = [dict(p, aliases=json.loads(p["aliases"] or "[]")) for p in db.q(
        "SELECT id, name, name_hi, aliases FROM products WHERE shop_id = ?", (shop_id,),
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
