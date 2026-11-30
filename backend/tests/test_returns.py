from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.services import credit, inventory, sales, shops


NOW = datetime(2026, 11, 30, 18, tzinfo=IST)


@pytest.fixture
def counter(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    shop = Shop(db, shops.create(db, "Return shop", "Owner"))
    customer = credit.add_customer(shop.ctx, "Vijay Sharma", "विजय शर्मा")
    products = {
        name: inventory.add_product(shop.ctx, name=name, name_hi=name, unit=unit, price_paise=price,
                                    opening_stock=10, aliases=aliases)
        for name, unit, price, aliases in [
            ("Surf", "packet", 6500, []), ("Ariel", "packet", 8000, []),
            ("Wheat", "kg", 4000, ["gehu", "gehun", "गेहूँ"]), ("Maggi", "packet", 1400, ["मैगी"]),
            ("Aloo", "kg", 3000, ["आलू", "bataakaa"]),
        ]
    }
    yield shop, customer, products
    db.conn.close()


def purchase(shop, pid, qty, mode, customer=None):
    product = shop.product(pid)
    lines = [(product, qty)]
    return sales.close(shop.ctx, lines, customer, [{"mode": mode, "amount_paise": sales.total_for(lines)}],
                       at=NOW - timedelta(days=1))


def shelf(shop, products, *names):
    return [shop.product(products[name])["stock"] for name in names]


@pytest.mark.parametrize("phrase", [
    "voh Sharma ne wapas kar diya, uske badle gehu le gaya",
    "शर्मा ने वह वापस कर दिया उसके बदले गेहूं ले गया",
    "Sharma Ne vah Wapas kar diya Uske Badle gehun Le Gaya",
])
def test_named_exchange_asks_quantity_then_posts_the_difference_and_one_undo(counter, phrase):
    shop, customer, products = counter
    original = purchase(shop, products["Surf"], 1, "udhaar", customer)
    question = shop.handle(phrase)
    assert question["intent"] == "returns.exchange" and question["status"] == "asked"
    assert "Kitna Wheat liya?" in question["reply"]["text"]
    quote = shop.handle("do kilo")
    assert quote["card"]["bill_id"] == original
    assert quote["card"]["difference_paise"] == 1500
    assert "Vijay Sharma ke khaate mein ₹15 aur likhun?" in quote["reply"]["text"]
    assert shop.balance(customer) == 6500
    assert shelf(shop, products, "Surf", "Wheat") == [9, 10]
    saved = shop.handle("haan", request_id="return-exchange")
    assert saved["card"]["type"] == "returns.saved"
    assert saved["card"]["exchange_bill_id"] is not None
    assert shop.handle("haan", request_id="return-exchange") == saved
    assert shop.balance(customer) == 8000
    assert shelf(shop, products, "Surf", "Wheat") == [10, 8]
    assert shop.today()["collected_paise"] == 0
    assert sales.summary(shop.ctx)["sales_total_paise"] == 8000
    assert len(shop.db.get_kv("undo", [], shop_id=shop.shop_id)) == 1
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer) == 6500
    assert shelf(shop, products, "Surf", "Wheat") == [9, 10]
    assert sales.summary(shop.ctx)["sales_total_paise"] == 6500


def test_two_maggi_return_uses_original_cash_price_and_restores_stock(counter):
    shop, _, products = counter
    original = purchase(shop, products["Maggi"], 3, "cash")
    inventory.record_price(shop.ctx, products["Maggi"], 2000, previous_paise=1400)
    review = shop.handle("2 Maggi wapas aayi")
    assert review["card"]["bill_id"] == original
    assert review["card"]["returned_paise"] == 2800
    assert "cash ₹28 wapas doon?" in review["reply"]["text"]
    assert shop.handle("haan")["status"] == "done"
    assert shelf(shop, products, "Maggi") == [9]
    assert sales.summary(shop.ctx)["payments_paise"]["cash"] == 1400
    assert sales.payment_entries(shop.db, shop.shop_id, NOW - timedelta(hours=1), NOW)[0]["amount_paise"] == -2800
    assert shop.handle("2 Maggi wapas aayi")["status"] == "failed"


def test_explicit_exchange_offers_review_after_replacement_quantity(counter):
    shop, _, products = counter
    purchase(shop, products["Surf"], 1, "cash")
    assert "Kitna Ariel" in shop.handle("Surf wapas karke Ariel le gaya")["reply"]["text"]
    quote = shop.handle("ek packet")
    assert quote["card"]["mode"] == "cash" and quote["card"]["difference_paise"] == 1500
    assert shop.handle("nahi")["status"] == "done"
    assert shelf(shop, products, "Surf", "Ariel") == [9, 10]


@pytest.mark.parametrize(("phrase", "customer_name", "name", "qty", "mode", "refund"), [
    ("Ramesh ne 2 Maggi wapas kiye", "Ramesh", "Maggi", 2, "udhaar", 2800),
    ("रमेश ने दो मैगी वापस किए", "Ramesh", "Maggi", 2, "udhaar", 2800),
    ("2 Maggi wapas aayi", None, "Maggi", 2, "cash", 2800),
    ("Sita ne Surf wapas kiya", "Sita", "Surf", 1, "cash", 6500),
])
def test_spoken_return_reviews_original_stock_and_refund(counter, phrase, customer_name, name, qty, mode, refund):
    shop, _, products = counter
    cid = credit.add_customer(shop.ctx, customer_name, customer_name) if customer_name else None
    bill = purchase(shop, products[name], qty, mode, cid)
    before_stock = shelf(shop, products, name)[0]
    before_due = shop.balance(cid) if cid else None

    proposal = shop.handle(phrase, source="voice")
    assert proposal["intent"] == "returns.return"
    assert proposal["status"] == "asked"
    assert proposal["card"]["type"] == "returns.review"
    assert proposal["card"]["returned"] == {"name": name, "qty": qty, "unit": "packet"}
    assert (proposal["card"]["bill_id"], proposal["card"]["mode"], proposal["card"]["returned_paise"]) == (
        bill, mode, refund,
    )
    assert "stock mein jodun?" in proposal["reply"]["text"]
    assert ("khaate mein" if mode == "udhaar" else "cash") in proposal["reply"]["text"]
    assert not proposal["state"]["bill"]["items"]
    assert shelf(shop, products, name) == [before_stock]
    if cid:
        assert shop.balance(cid) == before_due

    saved = shop.handle("haan", source="voice")
    assert saved["card"]["type"] == "returns.saved"
    assert shelf(shop, products, name) == [before_stock + qty]
    if cid:
        assert shop.balance(cid) == before_due - (refund if mode == "udhaar" else 0)


@pytest.mark.parametrize(("phrase", "item", "qty"), [
    ("Ramesh ne 2 Maggi wapas kiye", "Maggi", 2),
    ("Sita ne Surf wapas kiya", "Surf", 1),
])
def test_named_demo_return_does_not_refund_an_unrelated_bill(phrase, item, qty):
    db = Database(":memory:")
    try:
        result = Shop(db).handle(phrase, source="voice")
        assert result["intent"] == "returns.return"
        assert result["card"]["mode"] == "stock"
        assert result["card"]["returned"] == {"name": item, "qty": qty, "unit": "packet"}
        assert not result["state"]["bill"]["items"]
    finally:
        db.conn.close()


def test_exchange_asks_for_whole_packets_before_quoting_the_replacement(counter):
    shop, _, products = counter
    purchase(shop, products["Surf"], 1, "cash")
    milk = inventory.add_product(shop.ctx, name="Doodh", name_hi="दूध", unit="packet", price_paise=3000,
                                 opening_stock=10, aliases=["milk"], pack_size=.5, pack_unit="litre")
    preview = shop.handle("Surf wapas karke 250 ml doodh le gaya")
    assert "kitne poore packet chahiye?" in preview["reply"]["text"]
    assert shop.product(milk)["stock"] == 10
    quote = shop.handle("500 ml")
    assert quote["card"]["type"] == "returns.review"
    assert "500 ml Doodh (1 packet)" in quote["reply"]["text"]
    assert shop.handle("haan")["status"] == "done"
    assert shop.product(milk)["stock"] == 9


@pytest.mark.parametrize("phrase", ["2 Maggi wapas aayi", "दो मैगी वापस आई"])
def test_no_purchase_allows_stock_only_after_confirmation(counter, phrase):
    shop, _, products = counter
    quote = shop.handle(phrase)
    assert quote["card"]["mode"] == "stock"
    assert shelf(shop, products, "Maggi") == [10]
    assert shop.handle("haan")["status"] == "done"
    assert shelf(shop, products, "Maggi") == [12]
    assert sales.summary(shop.ctx)["sales_total_paise"] == 0
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shelf(shop, products, "Maggi") == [10]


def test_return_checks_the_original_line_and_exchange_price_again_before_posting(counter):
    shop, customer, products = counter
    purchase(shop, products["Surf"], 1, "udhaar", customer)
    quote = shop.handle("Surf wapas karke ek packet Ariel le gaya")
    assert quote["card"]["type"] == "returns.review"
    inventory.record_price(shop.ctx, products["Ariel"], 9000, previous_paise=8000)
    failed = shop.handle("haan")
    assert failed["status"] == "failed" and failed["events"] == []
    assert shop.balance(customer) == 6500
    assert shelf(shop, products, "Surf", "Ariel") == [9, 10]
    assert not shop.db.q("SELECT * FROM counter_returns WHERE shop_id = ?", (shop.shop_id,))


def test_return_of_a_partially_used_bill_line_asks_for_the_return_quantity(counter):
    shop, _, products = counter
    purchase(shop, products["Surf"], 3, "cash")
    assert "Kitna Surf wapas aaya?" in shop.handle("Surf wapas karke ek packet Ariel le gaya")["reply"]["text"]
    quote = shop.handle("ek packet")
    assert quote["card"]["returned"]["qty"] == 1
    assert quote["card"]["difference_paise"] == 1500
    assert shop.handle("haan")["status"] == "done"
    assert shelf(shop, products, "Surf", "Ariel") == [8, 9]


def test_two_candidate_bills_are_read_back_as_a_choice(counter):
    shop, _, products = counter
    purchase(shop, products["Maggi"], 2, "cash")
    latest = purchase(shop, products["Maggi"], 3, "cash")
    choices = shop.handle("2 Maggi wapas aayi")
    assert choices["status"] == "asked" and choices["card"] is None
    assert "Kaunse bill" in choices["reply"]["text"]
    assert shelf(shop, products, "Maggi") == [5]
    quote = shop.handle("pehla wala")
    assert quote["card"]["bill_id"] == latest
    assert shelf(shop, products, "Maggi") == [5]


def test_item_before_english_return_verb_keeps_quantity_after_it(counter):
    shop, _, products = counter
    purchase(shop, products["Aloo"], 2, "cash")
    preview = shop.handle("aloo return 1 kilo")
    assert preview["intent"] == "returns.return"
    assert preview["card"]["returned"]["qty"] == 1
    assert preview["card"]["returned_paise"] == 3000
    assert not shop.open_bill_state()[0]["items"]
