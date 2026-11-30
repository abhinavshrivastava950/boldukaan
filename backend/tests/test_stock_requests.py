import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.db import Database, IST, iso
from app.engine import Shop
from app.features import Utterance
from app.features import requests, stock
from app.lang.lexicon import tags_for
from app.lang.normalize import tokenize
from app.lang.parse import Matcher, parse
from app.services import inventory, sales, shops


AT = datetime(2026, 11, 29, 16, tzinfo=IST)


@pytest.fixture
def db():
    # The standalone functions use the architecture's v2 schema contract.
    db = Database.__new__(Database)
    db.conn = sqlite3.connect(":memory:")
    db.conn.row_factory = sqlite3.Row
    db.conn.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE shops (id INTEGER PRIMARY KEY);
        CREATE TABLE products (
            id INTEGER PRIMARY KEY, shop_id INTEGER, name TEXT, name_hi TEXT, unit TEXT,
            price_paise INTEGER, cost_paise INTEGER, stock REAL, reorder_level REAL,
            pack_size REAL, pack_unit TEXT, aliases TEXT DEFAULT '[]', archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE customers (id INTEGER PRIMARY KEY, shop_id INTEGER, name TEXT, phone TEXT);
        CREATE TABLE bills (id INTEGER PRIMARY KEY, shop_id INTEGER, status TEXT, created_at TEXT);
        CREATE TABLE bill_items (
            shop_id INTEGER, bill_id INTEGER, product_id INTEGER, qty REAL, unit_price_paise INTEGER, line_paise INTEGER,
            quantity_known INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE stock_movements (
            id INTEGER PRIMARY KEY, shop_id INTEGER, product_id INTEGER, type TEXT, qty REAL,
            ref_type TEXT, ref_id INTEGER, note TEXT, created_at TEXT
        );
        INSERT INTO shops VALUES (1), (2), (3);
        INSERT INTO products (id, shop_id, name, name_hi, unit, price_paise, cost_paise, stock, reorder_level,
                              pack_size, pack_unit, aliases) VALUES
            (1, 1, 'Aata', 'आटा', 'kg', 5000, 4000, 10, 10, NULL, NULL, '["flour"]'),
            (2, 1, 'Ande', 'अंडे', 'piece', 700, NULL, 20, 3, NULL, NULL, '["eggs"]'),
            (3, 2, 'Aata', 'आटा', 'kg', 5000, 4400, 30, 10, NULL, NULL, '["flour"]');
        INSERT INTO customers VALUES (1, 1, 'Seema', NULL), (2, 2, 'Seema', NULL);
    """ + stock.SCHEMA + requests.SCHEMA)
    try:
        yield db
    finally:
        db.conn.close()


def test_stock_in_cost_sack_and_append_only_undo(db):
    row = stock.product(db, 1, 1)
    assert stock.in_product_unit(row, 2, "bori") is None
    assert stock.in_product_unit(row, 2, "bori", 5) == 10
    movement = stock.receive_stock(db, 1, 1, 10, AT, total_paise=30000, supplier="Mandi", sack_size=5)
    row = stock.product(db, 1, 1)
    assert (row["stock"], row["cost_paise"]) == (20, 3500)
    assert stock.in_product_unit(row, 3, "bori") == 15
    stock.reverse_movement(db, 1, movement, AT)
    assert stock.reverse_movement(db, 1, movement, AT) is None
    row = stock.product(db, 1, 1)
    assert (row["stock"], row["cost_paise"], row["pack_size"]) == (10, 4000, None)
    assert [tuple(r) for r in db.q("SELECT type, qty FROM stock_movements ORDER BY id")] == [
        ("stock_in", 10), ("reversal", -10),
    ]
    assert [tuple(r) for r in db.q("SELECT qty, total_paise, unit_cost_paise FROM purchases ORDER BY id")] == [
        (10, 30000, 3000), (-10, -30000, 3000),
    ]


def test_receiving_without_cost_and_validation(db):
    stock.receive_stock(db, 1, 1, 20, AT)
    assert stock.product(db, 1, 1)["cost_paise"] == 4000
    assert db.one("SELECT total_paise FROM purchases")["total_paise"] is None
    with pytest.raises(ValueError, match="unknown product"):
        stock.receive_stock(db, 1, 3, 1, AT)
    for qty in (0, -1, float("inf")):
        with pytest.raises(ValueError, match="quantity"):
            stock.receive_stock(db, 1, 1, qty, AT)
    with pytest.raises(ValueError, match="amount"):
        stock.receive_stock(db, 1, 1, 2, AT, total_paise=2.50)
    with pytest.raises(ValueError, match="unit"):
        stock.in_product_unit(stock.product(db, 1, 2), 2, "bori")
    assert db.one("SELECT COUNT(*) AS n FROM purchases")["n"] == 1


def test_damage_count_and_replacement_undo(db):
    damage = stock.adjust_stock(db, 1, 2, 2, AT, damage=True)
    correction = stock.adjust_stock(db, 1, 1, 30, AT)
    arrival = stock.record_replacement(db, 1, 2, 3, AT, 42)
    assert stock.record_replacement(db, 1, 2, 3, AT, 42) is None
    assert stock.product(db, 1, 2)["stock"] == 21
    assert stock.product(db, 1, 1)["stock"] == 30
    with pytest.raises(ValueError, match="damage exceeds"):
        stock.adjust_stock(db, 1, 2, 22, AT, damage=True)
    for entry in (arrival, correction, damage):
        stock.reverse_movement(db, 1, entry, AT)
    assert stock.product(db, 1, 2)["stock"] == 20
    assert stock.product(db, 1, 1)["stock"] == 10


def test_billing_stock_check_and_ambiguity(db):
    products = [{"id": 1, "name": "Aata", "aliases": ["flour"]},
                {"id": 2, "name": "Besan", "aliases": ["flour"]}]
    assert stock.matching_products(products, "flour") == [1, 2]
    assert stock.matching_products(products, "gluten-free aata") == []
    ctx = SimpleNamespace(db=db, shop_id=1)
    assert stock.stock_check(ctx, dict(stock.product(db, 1, 1)), 11) is None
    adjustment = stock.adjust_stock(db, 1, 1, 1, AT)
    row = dict(stock.product(db, 1, 1))
    assert stock.stock_check(ctx, row, 1) is None
    assert stock.stock_check(ctx, row, 2) == (
        "Stock mein sirf 1 kg Aata hai.",
        "स्टॉक में सिर्फ़ एक किलो आटा है।",
    )
    stock.reverse_movement(db, 1, adjustment, AT)
    assert stock.stock_check(ctx, dict(stock.product(db, 1, 1)), 11) is None


def test_reorder_profit_and_product_sales(db):
    stock.receive_stock(db, 1, 1, 5, AT, supplier="Sharma")
    stock.adjust_stock(db, 1, 1, 5, AT)
    level = stock.set_reorder_level(db, 1, 1, 5, AT)
    for bill_id, shop, status, days, qty in (
        (1, 1, "closed", 1, 20), (2, 1, "closed", 8, 10), (3, 1, "closed", 15, 100),
        (4, 1, "void", 1, 100), (5, 2, "closed", 1, 100),
    ):
        db.run("INSERT INTO bills VALUES (?, ?, ?, ?)", (bill_id, shop, status, iso(AT - timedelta(days=days))))
        db.run("INSERT INTO bill_items (shop_id, bill_id, product_id, qty, unit_price_paise, line_paise)"
               " VALUES (?, ?, 1, ?, 5000, ?)", (shop, bill_id, qty, qty * 5000))
    db.run("INSERT INTO bill_items (shop_id, bill_id, product_id, qty, unit_price_paise, line_paise)"
           " VALUES (1, 1, 2, 3, 700, 2100)")
    groups = stock.reorder_groups(db, 1, AT, lambda name: {"name": name})
    assert groups[0]["supplier"] == "Sharma"
    assert groups[0]["items"][0]["suggested_qty"] == 10
    assert "Aata" in parse_qs(urlsplit(groups[0]["draft"]).query)["text"][0]
    assert stock.reorder_groups(db, 1, AT)[0]["supplier"] == "Default supplier"
    stock.reverse_reorder_level(db, 1, level, AT)
    assert stock.reverse_reorder_level(db, 1, level, AT) is None
    assert stock.product(db, 1, 1)["reorder_level"] == 10
    start = AT - timedelta(days=7)
    assert stock.estimate_profit(db, 1, start, AT) == {"profit_paise": 20000, "sale_lines": 2, "missing_cost_lines": 1}
    assert [r["qty"] for r in stock.sales_by_product(db, 1, start, AT)] == [20, 3]
    assert stock.sales_by_product(db, 1, start - timedelta(days=7), start)[0]["qty"] == 10
    assert stock.reorder_groups(db, 3, AT) == []
    assert stock.sales_by_product(db, 3, start, AT) == []
    assert stock.estimate_profit(db, 3, start, AT) == {"profit_paise": 0, "sale_lines": 0, "missing_cost_lines": 0}


def test_request_exact_arrival_draft_and_undo(db):
    wanted = requests.add_request(db, 1, "Seema", "Gluten-free aata", AT, customer_id=1)
    regular = stock.receive_stock(db, 1, 1, 2, AT)
    assert requests.record_arrival(db, 1, regular) == []
    db.run("INSERT INTO products (id, shop_id, name, unit, stock) VALUES (4, 1, 'Gluten-free aata', 'kg', 0)")
    first = stock.receive_stock(db, 1, 4, 2, AT)
    assert requests.record_arrival(db, 2, first) == []
    assert requests.record_arrival(db, 1, first) == [wanted]
    assert requests.record_arrival(db, 1, first) == []
    second = stock.record_replacement(db, 1, 4, 4, AT, 10)
    assert requests.record_arrival(db, 1, second) == []
    assert requests.list_requests(db, 1, "open") == []
    draft = requests.list_requests(db, 1, "ready")[0]["draft"]
    assert "Seema, aapka Gluten-free aata aa gaya hai" in parse_qs(urlsplit(draft).query)["text"][0]
    stock.reverse_movement(db, 1, first, AT)
    assert len(requests.list_requests(db, 1, "ready")) == 1
    stock.reverse_movement(db, 1, second, AT)
    assert requests.list_requests(db, 1, "open")[0]["id"] == wanted
    requests.cancel_request(db, 1, wanted, AT)
    assert requests.cancel_request(db, 1, wanted, AT) is None
    assert requests.list_requests(db, 1, "cancelled")[0]["id"] == wanted
    assert requests.list_requests(db, 2) == []


def test_request_validation_and_demo_seed(db):
    with pytest.raises(ValueError, match="unknown customer"):
        requests.add_request(db, 1, "Seema", "Aata", AT, customer_id=2)
    with pytest.raises(ValueError, match="required"):
        requests.add_request(db, 1, "Seema", "", AT)
    assert requests.list_requests(db, 3) == []
    stock.seed_stock(db, 1, AT)
    requests.seed_requests(db, 1, AT)
    assert db.one("SELECT COUNT(*) AS n FROM purchases WHERE shop_id = 1")["n"] == 4
    assert stock.product(db, 1, 1)["cost_paise"] == 4000
    assert len(requests.list_requests(db, 1, "open")) == 2


@pytest.mark.parametrize(("line", "intent", "extra"), [
    ("aaj 20 bread aaye", "stock.receive", {"qty": 20, "item": "bread"}),
    ("Sharma se 12 Surf aaye, 780 ka bill", "stock.receive", {"qty": 12, "amount_paise": 78000}),
    ("mandi se das bori aata aaya, bara sau ka", "stock.receive",
     {"qty": 10, "unit": "bori", "amount_paise": 120000}),
    ("मंडी से दस बोरी आटा आया, बारह सौ का", "stock.receive", {"qty": 10, "unit": "bori", "amount_paise": 120000}),
    ("दो अंडे टूट गए", "stock.damage", {"qty": 2, "item": "अंडे"}),
    ("aata ka stock 30 kilo kar do", "stock.count", {"qty": 30, "unit": "kg"}),
    ("aata ka limit 10 kilo rakho", "stock.limit", {"qty": 10, "unit": "kg"}),
    ("kal kya mangwana hai", "stock.reorder", {}),
    ("aaj ka munafa", "stock.profit", {"week": False}),
    ("is hafte kitna kamaya", "stock.profit", {"week": True}),
    ("sabse zyada kya bik raha hai", "stock.best", {}),
    ("is hafte vs pichhle hafte", "stock.trend", {}),
    ("Seema ko gluten-free aata aate hi batana", "requests.add", {"customer": "Seema"}),
    ("सीमा को ग्लूटेन-फ्री आटा आते ही बताना", "requests.add", {"customer_raw": "सीमा"}),
    ("customers ke liye kya mangwana hai", "requests.list", {}),
    ("ग्राहकों के लिए क्या मँगवाना है", "requests.list", {}),
])
def test_voice_detection(line, intent, extra):
    matcher = Matcher([], [])
    tokens = tokenize(line)
    words = [t for t in tokens if not t.sep]
    tags = set().union(*(tags_for(t.key) for t in words))
    utterance = Utterance(line, tokens, words, tags, parse(line, matcher), matcher)
    feature = stock.FEATURE if intent.startswith("stock.") else requests.FEATURE
    result = feature.detect(utterance)
    assert result.intent == intent
    assert all(result.extra[key] == value for key, value in extra.items())


@pytest.fixture
def counter():
    db = Database(":memory:")
    try:
        yield Shop(db)
    finally:
        db.conn.close()


def shelf(shop, name):
    return next(row for row in shop.products() if row["name"] == name)


@pytest.mark.parametrize(("phrase", "language", "item", "qty", "unit", "op"), [
    ("add 10 kg rice in the stock", None, "Chawal", 10, "kg", "receive"),
    ("at 10 kg rice in the stock", "en-IN", "Chawal", 10, "kg", "receive"),
    ("एट 10 केजी राइस इन थे स्टॉक", "hi-IN", "Chawal", 10, "kg", "receive"),
    ("ad 10 kg rice into stock", None, "Chawal", 10, "kg", "receive"),
    ("stock mein 10 kilo chawal add karo", None, "Chawal", 10, "kg", "receive"),
    ("stock mein 5 kilo dal daalo", None, "Toor Dal", 5, "kg", "receive"),
    ("stock mein 5 kilo daal daal do", None, "Toor Dal", 5, "kg", "receive"),
    ("स्टॉक में पाँच किलो दाल डालो", None, "Toor Dal", 5, "kg", "receive"),
    ("stock mein 5 kilo Moong Dal add karo", None, "Moong Dal", 5, "kg", "receive"),
    ("10 kilo chawal aaya", None, "Chawal", 10, "kg", "receive"),
    ("Maggi khatam", None, "Maggi", 0, "packet", "count"),
    ("aaj 20 bread aaye", None, "Bread", 20, "packet", "receive"),
    ("स्टॉक में दस किलो चावल जोड़ो", None, "Chawal", 10, "kg", "receive"),
    ("stock mein एक किलो rice डाल दो", None, "Chawal", 1, "kg", "receive"),
    ("मैगी ख़त्म हो गई", None, "Maggi", 0, "packet", "count"),
    ("आज बीस ब्रेड आये", None, "Bread", 20, "packet", "receive"),
    ("add દસ કિલો ચોખા in the stock", None, "Chawal", 10, "kg", "receive"),
    ("stock mein ಹತ್ತು ಕಿಲೋ ಅಕ್ಕಿ add karo", None, "Chawal", 10, "kg", "receive"),
    ("stock mein das kilo chokha add karo", "gu-IN", "Chawal", 10, "kg", "receive"),
    ("add hattu kilo akki in the stock", "kn-IN", "Chawal", 10, "kg", "receive"),
    ("20 bread aaj received", None, "Bread", 20, "packet", "receive"),
])
def test_stock_voice_reads_back_then_writes_and_undoes(counter, phrase, language, item, qty, unit, op):
    before = shelf(counter, item)
    proposed = counter.handle(phrase, source="voice", language=language)
    assert proposed["intent"] == f"stock.{op}"
    assert proposed["status"] == "asked"
    assert proposed["card"] == {
        "type": "stock.confirm", "op": op, "item": item, "qty": qty, "unit": unit,
        "amount_paise": None, "supplier": None,
    }
    assert f"{qty} {unit}" in proposed["reply"]["text"]
    assert before["name_hi"] in proposed["reply"]["say"]
    assert shelf(counter, item)["stock"] == before["stock"]
    assert not proposed["events"]

    response = counter.handle("haan", source="voice")
    assert response["status"] == "done"
    expected = before["stock"] + qty if op == "receive" else qty
    assert shelf(counter, item)["stock"] == expected
    movements = [event for event in response["events"] if event["type"] == "stock_changed"]
    assert [event["qty"] for event in movements] == [expected - before["stock"]]
    assert counter.handle("galat ho gaya", source="voice")["status"] == "done"
    assert shelf(counter, item)["stock"] == before["stock"]


@pytest.mark.parametrize("phrase", [
    "chawal kitna bacha hai", "चावल कितना बचा है", "how much rice is left",
    "how much rice in the stock",
    "ચોખા કેટલા બાકી", "ಅಕ್ಕಿ ಎಷ್ಟು ಉಳಿದಿದೆ",
])
def test_stock_voice_query_reads_shelf_without_writing(counter, phrase):
    result = counter.handle(phrase, source="voice")
    assert result["intent"] == "stock_query"
    assert result["reply"]["text"] == "Chawal: 30 kg bacha hai."
    assert result["reply"]["say"] == "चावल 30 किलो बचा है।"
    assert not result["events"]


@pytest.mark.parametrize("phrase", ["aaj 20 bread nahi aaye", "stock mein 20 bread add mat karo"])
def test_denied_stock_receipt_does_not_start_a_bill(counter, phrase):
    result = counter.handle(phrase, source="voice")
    assert result["intent"] == "stock.unchanged"
    assert not result["events"]
    assert not result["state"]["bill"]["items"]
    assert shelf(counter, "Bread")["stock"] == 6


def test_stock_confirmation_can_be_declined(counter):
    counter.handle("Maggi khatam", source="voice")
    assert counter.handle("nahi", source="voice")["status"] == "done"
    assert shelf(counter, "Maggi")["stock"] == 40


@pytest.mark.parametrize("phrase", ["kya mangwana hai", "restock list"])
def test_restock_drafts_supplier_order_even_without_recent_sales(counter, phrase):
    row = shelf(counter, "Chawal")
    at = counter.ctx.now()
    with counter.db.transaction():
        counter.db.run(
            "INSERT INTO suppliers (shop_id, name, phone, created_at) VALUES (?, ?, ?, ?)",
            (counter.shop_id, "Anaj Depot", "9876543210", iso(at)),
        )
        stock.receive_stock(counter.db, counter.shop_id, row["id"], 1, at, supplier="Anaj Depot")
        stock.adjust_stock(counter.db, counter.shop_id, row["id"], 0, at)

    result = counter.handle(phrase, source="voice")
    assert result["intent"] == "stock.reorder"
    assert "Chawal" in result["reply"]["text"]
    assert "चावल" in result["reply"]["say"]
    group = next(group for group in result["card"]["groups"] if group["supplier"] == "Anaj Depot")
    assert group["items"][0]["suggested_qty"] >= row["reorder_level"]
    url = urlsplit(group["draft"])
    assert (url.netloc, url.path) == ("wa.me", "/919876543210")
    assert "Chawal" in parse_qs(url.query)["text"][0]
    assert not result["events"]


@pytest.mark.parametrize(("phrase", "name", "qty"), [
    ("aaj 20 kilo બટાકા આવ્યા", "Aloo", 20),
    ("20 kilo ಆಲೂಗಡ್ಡೆ stock ge bantu", "Aloo", 20),
    ("12 kilo ಈರುಳ್ಳಿ stock ge bantu", "Pyaaz", 12),
])
def test_owner_day_arrivals_match_canonical_catalog_without_touching_bill(counter, phrase, name, qty):
    inventory.add_product(counter.ctx, name=name, name_hi=name, unit="kg", price_paise=3000)
    counter.handle("1 bread", source="voice")
    proposed = counter.handle(phrase, source="voice")
    assert proposed["card"]["item"] == name
    assert proposed["card"]["qty"] == qty
    assert proposed["state"]["bill"]["total_paise"] == 4500
    saved = counter.handle("haan", source="voice")
    assert shelf(counter, name)["stock"] == qty
    assert saved["state"]["bill"]["total_paise"] == 4500


@pytest.mark.parametrize("phrase", [
    "Amul doodh 3 din mein expire", "Amul doodh 3 din mein expire hoga",
    "अमूल दूध तीन दिन में एक्सपायर होगा", "Milk expires in 3 days",
])
def test_expiry_voice_confirmation_alerts_and_undo(counter, frozen_clock, phrase):
    expires_on = (frozen_clock.date() + timedelta(days=3)).isoformat()
    review = counter.handle(phrase, source="voice")
    assert review["status"] == "asked"
    assert review["card"] == {"type": "stock.expiry_confirm", "name": "Doodh", "expires_on": expires_on}
    assert "Doodh ki expiry" in review["reply"]["text"]
    assert not review["state"]["features"]["stock"]["expiry_alerts"]
    assert not review["state"]["bill"]["items"]

    saved = counter.handle("haan", source="voice")
    alerts = saved["state"]["features"]["stock"]["expiry_alerts"]
    assert [(item["name"], item["days_left"]) for item in alerts] == [("Doodh", 3)]
    listed = counter.handle("kya expire ho raha hai", source="voice")
    assert listed["card"]["items"] == alerts
    assert "दूध" in listed["reply"]["say"]
    assert not listed["events"]
    assert shelf(counter, "Doodh")["stock"] == 14

    counter.handle(phrase, source="voice")
    assert "pehle se" in counter.handle("haan", source="voice")["reply"]["text"]
    undone = counter.handle("galat ho gaya", source="voice")
    assert not undone["state"]["features"]["stock"]["expiry_alerts"]
    assert [row["reverses_id"] for row in counter.db.q("SELECT reverses_id FROM stock_expiries ORDER BY id")] == [
        None, alerts[0]["id"],
    ]


def test_expiry_alert_horizon_and_shop_isolation(counter, frozen_clock):
    counter.handle("Milk expires in 8 days", source="voice")
    counter.handle("nahi", source="voice")
    assert not counter.db.q("SELECT id FROM stock_expiries")
    counter.handle("Milk expires in 8 days", source="voice")
    assert not counter.handle("haan", source="voice")["state"]["features"]["stock"]["expiry_alerts"]
    counter.handle("Milk expires in 7 days", source="voice")
    assert [row["days_left"] for row in counter.handle("haan", source="voice")["state"]["features"]["stock"]["expiry_alerts"]] == [7]
    other = Shop(counter.db, shops.create(counter.db, "Other Stock Shop", "Other Owner"))
    inventory.add_product(other.ctx, name="Doodh", name_hi="दूध", unit="packet", price_paise=3000)
    assert not other.state()["features"]["stock"]["expiry_alerts"]


def test_dead_stock_uses_only_closed_sales_in_last_30_days(counter, frozen_clock):
    shop = Shop(counter.db, shops.create(counter.db, "Dead Stock Shop", "Shop Owner"))
    with shop.db.transaction():
        for name, age, balance, void in (
            ("Old", 31, 3, False), ("Boundary", 30, 2, False), ("Recent", 1, 1, False),
            ("Voided", 1, 3, True), ("Empty", 31, 0, False), ("Never Sold", None, 2, False),
            ("New", None, 1, False),
        ):
            pid = inventory.add_product(shop.ctx, name=name, name_hi=name, unit="piece",
                                        price_paise=100, opening_stock=balance)
            if name in ("Voided", "Never Sold"):
                stock.receive_stock(shop.db, shop.shop_id, pid, 1, frozen_clock - timedelta(days=31))
            if age is not None:
                bill = sales.close(shop.ctx, [(shop.product(pid), 1)], None, [{"mode": "cash", "amount_paise": 100}],
                                   at=frozen_clock - timedelta(days=age), adjust_stock=False)
                if void:
                    sales.void(shop.ctx, bill)

    result = shop.handle("dead stock list", source="voice")
    names = [row["name"] for row in result["card"]["items"]]
    assert names == ["Never Sold", "Old", "Voided"]
    assert result["card"]["items"] == result["state"]["features"]["stock"]["dead_stock"]
    assert all(name in result["reply"]["text"] for name in names)
    assert not result["events"]


def test_customer_return_movements_do_not_mark_uncounted_inventory(counter):
    before = shelf(counter, "Maggi")
    pid = before["id"]
    with counter.db.transaction():
        incoming = inventory.move(counter.ctx, pid, "reversal", 2, ref_type="customer_return", ref_id=1)
        outgoing = inventory.move(counter.ctx, pid, "sale", -1, ref_type="customer_return", ref_id=1)
    item = shelf(counter, "Maggi")
    assert item["stock"] == before["stock"] + 1
    assert stock.stock_check(counter.ctx, item, item["stock"] + 1) is None
    with counter.db.transaction():
        for entry in (outgoing, incoming):
            inventory.move(counter.ctx, pid, "reversal", -entry["qty"],
                           ref_type="customer_return_undo", ref_id=1)
    assert shelf(counter, "Maggi")["stock"] == before["stock"]


@pytest.mark.parametrize(("phrase", "received", "bill", "change", "short", "readback"), [
    ("500 diye, bill 340", 50000, 34000, 16000, 0, "₹160 wapas dijiye"),
    ("पाँच सौ रुपये दिए, बिल तीन सौ चालीस", 50000, 34000, 16000, 0, "₹160 wapas dijiye"),
    ("gave ₹500, bill is ₹340.50", 50000, 34050, 15950, 0, "₹159.50 wapas dijiye"),
    ("320 diye bill 340", 32000, 34000, 0, 2000, "₹20 aur chahiye"),
    ("340 diye bill 340", 34000, 34000, 0, 0, "Poore paise mil gaye"),
])
def test_change_readback_is_read_only(counter, phrase, received, bill, change, short, readback):
    counter.handle("1 bread", source="voice")
    counts = {table: len(counter.db.q(f"SELECT id FROM {table}"))
              for table in ("bills", "bill_payments", "ledger", "stock_movements")}
    result = counter.handle(phrase, source="voice")
    assert result["status"] == "done"
    assert result["intent"] == "stock.change"
    assert result["card"] == {"type": "stock.change", "received_paise": received, "bill_paise": bill,
                              "change_paise": change, "short_paise": short}
    assert readback in result["reply"]["text"]
    assert "दिए, बिल" in result["reply"]["say"]
    assert result["state"]["bill"]["total_paise"] == 4500
    assert not result["events"]
    assert all(len(counter.db.q(f"SELECT id FROM {table}")) == count for table, count in counts.items())
