import json
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request

from app import api, features
from app.api_context import SHOP_COOKIE, get_shop, require_khata
from app.db import IST, Database
from app.engine import Shop
from app.services import InvalidRecord, MissingRecord, shops


class Counter:
    def __init__(self, db, client="192.0.2.1"):
        self.app = SimpleNamespace(state=SimpleNamespace(db=db))
        self.cookies = SimpleCookie()
        self.client = client

    def request(self):
        cookie = "; ".join(f"{name}={value.value}" for name, value in self.cookies.items())
        return Request({"type": "http", "scheme": "http", "path": "/", "headers": [(b"cookie", cookie.encode())],
                        "app": self.app, "client": (self.client, 24680)})

    def selected(self):
        return get_shop(self.request())

    def accept(self, response):
        for header in response.headers.getlist("set-cookie"):
            self.cookies.load(header)
        return json.loads(response.body)


@pytest.fixture
def counter():
    db = Database(":memory:")
    Shop(db)
    yield Counter(db)
    db.conn.close()


def test_inventory_writes_are_scoped_replayable_and_reversible(counter, monkeypatch):
    at = datetime(2026, 11, 29, 19, tzinfo=IST)
    monkeypatch.setattr(features, "now", lambda: at)
    demo = counter.selected()
    assert api.add_shop(api.ShopInput(name="Test Shop", owner="Test Owner"), counter.request(), demo,
                        key="shop").status_code == 201
    response = api.add_shop(api.ShopInput(name="Test Shop", owner="Test Owner"), counter.request(), demo, key="shop")
    created = counter.accept(response)
    assert created["features"]["galla"]["end"] == at.isoformat()
    other = counter.selected()
    assert other.shop_id == created["shop"]["id"] != demo.shop_id
    at += timedelta(seconds=1)
    replay = counter.accept(api.add_shop(api.ShopInput(name="Test Shop", owner="Test Owner"),
                                       counter.request(), other, key="shop"))
    assert replay["shop"] == created["shop"]
    assert replay["features"]["galla"]["end"] == at.isoformat()
    assert len(api.list_shops(other)["shops"]) == 2
    assert api.products(other) == {"products": []}
    assert api.customers(other) == {"customers": []}
    body = api.ProductInput(name="Sample", unit="piece", price_paise=1425, stock=2)
    first = api.add_product(body, other, key="product")
    assert first.body == api.add_product(body, other, key="product").body
    product = json.loads(first.body)
    movement = api.MovementInput(product_id=product["id"], type="stock_in", qty=3)
    original = api.add_movement(movement, other, key="stock")
    assert original.body == api.add_movement(movement, other, key="stock").body
    assert other.product(product["id"])["stock"] == 5
    with pytest.raises(MissingRecord):
        api.add_movement(movement, demo)
    with pytest.raises(InvalidRecord):
        api.add_movement(api.MovementInput(product_id=product["id"], type="adjust", qty=-10), other)
    other.handle("galat ho gaya")
    assert other.product(product["id"])["stock"] == 2
    rows = other.db.q("SELECT type, qty FROM stock_movements WHERE shop_id = ? AND product_id = ? ORDER BY id",
                      (other.shop_id, product["id"]))
    assert [tuple(row) for row in rows] == [("stock_in", 2), ("stock_in", 3), ("reversal", -3)]
    assert api.dashboard(other)["product_count"] == 1


def test_rest_credit_requires_readback_and_replays_only_one_write(counter):
    shop = counter.selected()
    cid = shop.customers()[0]["id"]
    balance = shop.balance(cid)
    body = api.CreditInput(customer_id=cid, type="payment", amount_paise=1575, pay_mode="upi")
    pending = api.record_credit(body, shop, key="credit")
    assert pending.status_code == 202
    assert pending.body == api.record_credit(body, shop, key="credit").body
    assert shop.balance(cid) == balance
    data = json.loads(pending.body)
    assert "₹15.75" in data["reply"]["text"]
    confirm = api.CreditInput(confirmation_id=data["confirmation_id"])
    applied = api.record_credit(confirm, shop, key="credit")
    assert applied.status_code == 201
    assert api.record_credit(confirm, shop, key="credit").body == applied.body
    assert shop.balance(cid) == balance - 1575
    with pytest.raises(HTTPException) as reused:
        api.record_credit(confirm, shop)
    assert reused.value.status_code == 410
    assert api.customer(cid, shop)["entries"][0]["pay_mode"] == "upi"
    shop.handle("galat ho gaya")
    assert shop.balance(cid) == balance


def test_shop_pin_protects_state_commands_and_the_original_replay(counter):
    shop = counter.selected()
    response = api.add_shop(api.ShopInput(name="Private Shop", owner="Test Owner"), counter.request(), shop)
    counter.accept(response)
    shop = counter.selected()
    cid = shop.db.run("INSERT INTO customers (shop_id, name, name_hi, created_at) VALUES (?, 'Ramesh', 'रमेश', ?)",
                      (shop.shop_id, "2026-11-01T09:00:00+05:30"))
    shop.handle("Ramesh ko 200 udhaar likho")
    shop.handle("haan")
    shop.handle("Ramesh ka bill")
    shop.handle("Ramesh ka kitna baaki hai", request_id="private-balance")
    shop.handle("Ramesh ko 50 udhaar likho")
    response = api.change_pin(api.PinInput(pin="3187"), counter.request(), shop)
    assert counter.accept(response)["shop"]["pin_set"]
    stored = shops.pin_hash(shop.db, shop.shop_id)
    assert stored.startswith("pbkdf2_sha256$") and "3187" != stored

    guest = Counter(shop.db)
    guest.accept(api.use_shop(shop.shop_id, guest.request()))
    locked = guest.selected()
    state = locked.state()
    assert state["shop"]["locked"] and state["pending"] is None
    assert state["khata"] == {"locked": True, "customers": []}
    assert state["bill"]["label"] == "Bill 1" and state["bill"]["customer_id"] is None
    assert not locked.handle("Ramesh ka kitna baaki hai", request_id="private-balance")["ok"]
    assert not locked.handle("haan")["ok"]
    assert shop.balance(cid) == 20000
    with pytest.raises(HTTPException) as denied:
        require_khata(locked)
    assert denied.value.status_code == 423
    with pytest.raises(HTTPException) as incorrect:
        api.unlock(api.PinInput(pin="1234"), guest.request(), locked)
    assert incorrect.value.status_code == 403
    guest.accept(api.unlock(api.PinInput(pin="3187"), guest.request(), locked))
    assert not guest.selected().state()["shop"]["locked"]
    assert guest.selected().handle("haan")["ok"]
    assert shop.balance(cid) == 25000
    counter.accept(api.change_pin(api.PinInput(pin=None), counter.request(), counter.selected()))
    assert shops.pin_hash(shop.db, shop.shop_id) is None


def test_open_bill_buttons_split_card_and_sales_by_day(counter):
    shop = counter.selected()
    first = shop.state()["bill"]["id"]
    shop.handle("teen kilo aata")
    opened = api.open_bill(shop, key="new bill button")
    result = json.loads(opened.body)
    assert result["bills"]["active"] != first and len(result["bills"]["list"]) == 2
    assert api.open_bill(shop, key="new bill button").body == opened.body
    assert json.loads(api.activate_bill(first, shop).body)["bill"]["id"] == first
    result = shop.handle("sau cash baaki UPI")
    assert result["card"] == {
        "type": "bill.split", "bill_id": first, "total_paise": 13500,
        "payments": [{"mode": "cash", "amount_paise": 10000}, {"mode": "upi", "amount_paise": 3500}],
    }
    shop.handle("haan")
    today = api.sales_summary(shop, days=7)["days"]
    assert len(today) == 7
    assert today[-1]["upi_paise"] == 3500
    assert today == sorted(today, key=lambda entry: entry["date"])
    assert any(row["bills"] == 0 for row in today)
    history = api.bills(shop, limit=1)["bills"]
    assert history[0]["total_paise"] == 13500
    assert [payment["mode"] for payment in history[0]["payments"]] == ["cash", "upi"]


def test_locked_sales_keep_counter_totals_and_hide_payment_breakdowns(counter):
    shop = counter.selected()
    shop.handle("teen kilo aata")
    shop.handle("sau cash baaki Ramesh ke khaate mein")
    assert shop.handle("haan")["status"] == "done"
    assert api.bills(shop, limit=1)["bills"][0]["payments"][1]["mode"] == "udhaar"
    assert api.sales_summary(shop, days=1)["days"][0]["udhaar_paise"] >= 3500
    assert api.sales_summary(shop)["payments_paise"]["udhaar"] >= 3500
    counter.accept(api.change_pin(api.PinInput(pin="3187"), counter.request(), shop))
    locked = Counter(shop.db).selected()
    bill = api.bills(locked, limit=1)["bills"][0]
    assert bill["total_paise"] == 13500 and bill["customer_id"] is None
    assert "payments" not in bill
    daily = api.sales_summary(locked, days=1)["days"][0]
    period = api.sales_summary(locked)
    assert daily.keys() == {"date", "total_paise", "bills"}
    assert period.keys() == {"sales_total_paise", "bills_count"}
    assert daily["total_paise"] >= 13500


def test_shop_selection_rejects_unsigned_and_tampered_cookies(counter):
    demo = counter.selected()
    counter.accept(api.add_shop(api.ShopInput(name="First Shop", owner="First Owner"), counter.request(), demo))
    first_id = counter.selected().shop_id
    value = counter.cookies[SHOP_COOKIE].value
    counter.accept(api.add_shop(api.ShopInput(name="Second Shop", owner="Second Owner"), counter.request(), demo))
    second_id = counter.selected().shop_id
    assert counter.cookies[SHOP_COOKIE]["httponly"]
    assert first_id != second_id
    for tampered in (str(second_id), f"{second_id}.{value.partition('.')[2]}", value + "0"):
        counter.cookies[SHOP_COOKIE] = tampered
        assert counter.selected().shop_id == demo.shop_id
    counter.cookies[SHOP_COOKIE] = value
    assert counter.selected().shop_id == first_id


def test_unlock_throttles_by_shop_and_client_and_success_resets_failures(counter, monkeypatch):
    current = 10_000
    monkeypatch.setattr(shops, "time", SimpleNamespace(time=lambda: current))
    shop = counter.selected()
    api.change_pin(api.PinInput(pin="3187"), counter.request(), shop)
    alternate = Counter(shop.db, client="192.0.2.2")

    def fail(client, selected, pin="0", expected=403):
        with pytest.raises(HTTPException) as error:
            api.unlock(api.PinInput(pin=pin), client.request(), selected)
        assert error.value.status_code == expected
        return error.value

    for _ in range(4):
        fail(counter, shop)
    api.unlock(api.PinInput(pin="3187"), counter.request(), shop)
    for _ in range(5):
        fail(counter, shop)
    assert fail(counter, shop, pin="3187", expected=429).headers == {"Retry-After": "60"}
    fail(alternate, shop)
    alternate_shop = shops.create(shop.db, "Second Shop", "Second Owner")
    shops.set_pin(shop.db, alternate_shop, "3187")
    fail(counter, Shop(shop.db, alternate_shop))
    current += 30
    assert fail(counter, shop, expected=429).headers == {"Retry-After": "30"}
    current += 30
    api.unlock(api.PinInput(pin="3187"), counter.request(), shop)
    fail(counter, shop)
