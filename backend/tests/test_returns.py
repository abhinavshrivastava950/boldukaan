from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.services import credit, inventory, sales, shops


NOW = datetime(2026, 11, 30, 18, tzinfo=IST)
FOUNDER_EXCHANGES = (
    "वो शर्मा ने वापस कर दिया उसके बदले गेहूं ले गया",
    "voh Sharma ne wapas kar diya, uske badle gehu le gaya",
)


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
    *FOUNDER_EXCHANGES,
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


@pytest.mark.parametrize("phrase", FOUNDER_EXCHANGES)
def test_founder_exchange_recognizes_whole_wheat_in_demo(phrase):
    db = Database(":memory:")
    try:
        shop = Shop(db)
        response = shop.handle(phrase)
        assert response["intent"] == "returns.exchange"
        assert response["reply"]["text"] == "Kitna Gehu liya?"
        assert "गेहूँ" in response["reply"]["say"]
        purchase = shop.handle("do kilo")
        assert purchase["reply"]["text"] == "Kaunse bill ka saamaan wapas aaya?"
        assert any("Chawal" in button["label"] for button in purchase["actions"])
        assert purchase["state"]["bill"]["items"] == []
    finally:
        db.conn.close()


@pytest.mark.parametrize("phrase", [
    "Sharma ne 1 Surf wapas kiya uske badle mein 2 kilo gehun liya",
    "शर्मा ने 1 सर्फ वापस किया उसके बदले में 2 किलो गेहूं ले गया",
])
def test_named_return_and_explicit_replacement_quantity_get_one_read_back(counter, phrase):
    shop, customer, products = counter
    bill_id = purchase(shop, products["Surf"], 1, "udhaar", customer)
    reply = shop.handle(phrase)
    assert reply["card"]["type"] == "returns.review"
    assert reply["card"]["bill_id"] == bill_id
    assert reply["card"]["replacement"]["product_id"] == products["Wheat"]
    assert reply["card"]["replacement"]["qty"] == 2
    assert shop.balance(customer) == 6500


def test_unlisted_replacement_keeps_its_name_without_substituting_flour(counter):
    shop, customer, products = counter
    purchase(shop, products["Surf"], 1, "udhaar", customer)
    shop.db.run("UPDATE products SET archived = 1 WHERE shop_id = ? AND id = ?", (shop.shop_id, products["Wheat"]))
    inventory.add_product(shop.ctx, name="Aata", name_hi="आटा", unit="kg", price_paise=4500,
                          aliases=["gehun ka aata"])
    for phrase in FOUNDER_EXCHANGES:
        reply = shop.handle(phrase)
        assert reply["reply"]["text"] == "Badle mein Gehu liya. Pehle iska daam rakh dijiye."
    assert shop.balance(customer) == 6500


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


@pytest.mark.parametrize("phrase", [
    "ek kilo aaloo customer ne wapas kiya, 30 rupaye cash wapas do",
    "customer e એક kilo બટાકા return karya, 30 rupiya cash refund",
    "customer ಒಂದು kilo ಆಲೂಗಡ್ಡೆ return maadidru, cash refund 30 rupees",
])
def test_spoken_cash_refund_with_no_customer_gets_one_review(counter, phrase):
    shop, customer, products = counter
    aloo = shop.product(products["Aloo"])
    # Two anonymous/matching-looking sales, including a same-second posting.
    with shop.db.transaction():
        sales.close(shop.ctx, [(aloo, 2)], customer, [{"mode": "udhaar", "amount_paise": 6000}], at=NOW)
        sales.close(shop.ctx, [(dict(aloo, price_paise=4500), 3)], None,
                    [{"mode": "cash", "amount_paise": 13500}], at=NOW)
    before = shelf(shop, products, "Aloo")
    before_cash = sales.summary(shop.ctx)["payments_paise"]["cash"]
    before_due = shop.balance(customer)
    proposal = shop.handle(phrase, source="voice")
    assert proposal["intent"] == "returns.return" and proposal["status"] == "asked"
    assert proposal["card"]["returned"] == {"name": "Aloo", "qty": 1, "unit": "kg"}
    assert (proposal["card"]["mode"], proposal["card"]["returned_paise"], proposal["card"]["bill_id"]) == (
        "cash", 3000, None,
    )
    assert "1 kg Aloo" in proposal["reply"]["text"] and "₹30 cash wapas doon?" in proposal["reply"]["text"]
    assert shelf(shop, products, "Aloo") == before
    assert sales.summary(shop.ctx)["payments_paise"]["cash"] == before_cash
    assert not proposal["state"]["bill"]["items"]

    saved = shop.handle("haan", source="voice")
    assert saved["card"]["type"] == "returns.saved"
    assert shelf(shop, products, "Aloo") == [before[0] + 1]
    assert shop.balance(customer) == before_due
    entries = sales.payment_entries(shop.db, shop.shop_id, NOW - timedelta(hours=1), NOW)
    assert [(row["bill_id"], row["amount_paise"]) for row in entries if row.get("return_id")] == [(None, -3000)]
    assert sales.summary(shop.ctx)["payments_paise"]["cash"] == before_cash - 3000
    assert shop.handle("hafte ka hisaab")["card"]["days"][-1]["bill_count"] == 2
    assert shop.handle("galat ho gaya", source="voice")["status"] == "done"
    assert shelf(shop, products, "Aloo") == before
    assert sales.summary(shop.ctx)["payments_paise"]["cash"] == before_cash


@pytest.mark.parametrize("phrase", [
    "ek packet Parle-G wapas leke ek packet naya do, paise wahi",
    "એક packet Parle-G exchange karo, paise same",
    "ಒಂದು packet Parle-G exchange maadi, same price",
])
def test_like_for_like_exchange_logs_without_moving_stock_or_money(counter, phrase):
    shop, _, products = counter
    products["Parle-G"] = inventory.add_product(
        shop.ctx, name="Parle-G", name_hi="पारले जी", unit="packet", price_paise=1000, opening_stock=10,
    )
    purchase(shop, products["Parle-G"], 1, "cash")
    before = shelf(shop, products, "Parle-G")
    counted_tables = ("bills", "bill_payments", "ledger", "stock_movements")
    counts = {table: len(shop.db.q(f"SELECT id FROM {table}")) for table in counted_tables}
    proposal = shop.handle(phrase, source="voice")
    assert proposal["intent"] == "returns.exchange" and proposal["status"] == "asked"
    assert proposal["card"]["returned"] == {"name": "Parle-G", "qty": 1, "unit": "packet"}
    assert proposal["card"]["stock_neutral"] is True
    assert proposal["card"]["difference_paise"] == 0
    assert "Parle-G badla, paise wahi. Likhun?" in proposal["reply"]["text"]
    assert not proposal["state"]["bill"]["items"]
    assert not shop.db.q("SELECT id FROM counter_returns")

    saved = shop.handle("haan", source="voice", request_id="like-for-like")
    assert saved["card"]["type"] == "returns.saved"
    assert saved["card"]["exchange_bill_id"] is None
    assert shop.handle("haan", request_id="like-for-like") == saved
    assert shelf(shop, products, "Parle-G") == before
    assert {table: len(shop.db.q(f"SELECT id FROM {table}")) for table in counted_tables} == counts
    rows = shop.db.q("SELECT stock_neutral, amount_paise, reverses_id FROM counter_returns ORDER BY id")
    assert [tuple(row) for row in rows] == [(1, 0, None)]

    assert shop.handle("galat ho gaya", source="voice")["status"] == "done"
    assert shelf(shop, products, "Parle-G") == before
    assert {table: len(shop.db.q(f"SELECT id FROM {table}")) for table in counted_tables} == counts
    rows = shop.db.q("SELECT stock_neutral, amount_paise, reverses_id FROM counter_returns ORDER BY id")
    assert [tuple(row) for row in rows] == [(1, 0, None), (1, 0, saved["card"]["return_id"])]
    assert not shop.open_bill_state()[0]["items"]
