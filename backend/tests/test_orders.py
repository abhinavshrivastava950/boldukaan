"""Voice-driven customer delivery orders and stock reservations."""

import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    db = Database(":memory:")
    instance = Shop(db)
    yield instance
    db.conn.close()


ORDER = "Sharma ji ka order: 2 kilo atta, 1 litre tel, shaam 6 baje delivery"


def test_order_readback_saves_delivery_and_reserves_stock_only_after_haan(shop):
    aata = next(row for row in shop.products() if row["name"] == "Aata")
    before = aata["stock"]
    review = shop.handle(ORDER)
    assert review["intent"] == "orders.create"
    assert review["status"] == "asked"
    assert "2 kg Aata" in review["reply"]["text"]
    assert "shaam 6 baje" in review["reply"]["text"]
    assert shop.state()["features"]["orders"]["open"] == []
    assert shop.product(aata["id"])["stock"] == before

    saved = shop.handle("haan")
    order = saved["card"]["order"]
    assert order["customer_name"] == "Sharma"
    assert order["delivery_text"] == "shaam 6 baje delivery"
    assert [(item["name"], item["qty"]) for item in order["items"]] == [
        ("Aata", 2), ("Sarson Tel", 1),
    ]
    assert shop.state()["features"]["orders"]["reserved"] == {
        item["product_id"]: item["qty"] for item in order["items"]
    }
    assert shop.product(aata["id"])["stock"] == before


def test_assign_helper_and_cancel_release_reservation(shop):
    shop.handle(ORDER)
    shop.handle("haan")
    review = shop.handle("Raju deliver karega")
    assert review["status"] == "asked"
    assert shop.state()["features"]["orders"]["open"][0]["helper_name"] is None
    assigned = shop.handle("haan")
    assert assigned["card"]["helper_name"] == "Raju"
    assert shop.state()["features"]["orders"]["open"][0]["helper_name"] == "Raju"

    assert shop.handle("Sharma ji ka order cancel")["status"] == "asked"
    cancelled = shop.handle("haan")
    assert cancelled["status"] == "done"
    assert shop.state()["features"]["orders"] == {"open": [], "reserved": {}}


def test_order_bill_opens_normal_bill_and_releases_reservation(shop):
    shop.handle(ORDER)
    shop.handle("haan")
    review = shop.handle("Sharma ji ka order bill karo")
    assert review["intent"] == "orders.bill"
    assert review["status"] == "asked"
    assert shop.state()["features"]["orders"]["reserved"]

    billed = shop.handle("haan")
    assert billed["card"]["type"] == "orders.billed"
    assert billed["card"]["total_paise"] > 0
    assert shop.state()["features"]["orders"]["reserved"] == {}
    assert billed["state"]["bill"]["count"] == 2
    assert billed["state"]["bill"]["total"] == billed["card"]["total_paise"] / 100


def test_orders_cannot_reserve_more_than_unreserved_stock(shop):
    stock = next(row["stock"] for row in shop.products() if row["name"] == "Aata")
    reserved = int(stock) - 1
    shop.handle(f"Sharma ji ka order: {reserved} kilo atta, shaam 6 baje delivery")
    assert shop.handle("haan")["status"] == "done"
    result = shop.handle("Mohan ji ka order: 2 kilo atta, shaam 7 baje delivery")
    assert result["status"] == "failed"
    assert "1 kg" in result["reply"]["text"]
    assert len(shop.state()["features"]["orders"]["open"]) == 1


def test_english_order_and_cancel_are_confirmed(shop):
    review = shop.handle("Order for Sharma: 2 kilo atta, delivery at 6 pm", language="en-IN")
    assert review["intent"] == "orders.create"
    assert review["status"] == "asked"
    assert shop.handle("yes", language="en-IN")["status"] == "done"
    assert shop.state()["features"]["orders"]["open"][0]["delivery_text"] == "delivery at 6 pm"
    assert shop.handle("cancel Sharma's order", language="en-IN")["status"] == "asked"
