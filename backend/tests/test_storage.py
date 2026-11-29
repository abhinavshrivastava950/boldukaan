import sqlite3

import pytest

from app.db import Database, iso, now
from app.engine import Shop
from app.fmt import money, money_say, to_paise
from app.services import InvalidRecord


def test_rebuilds_v1_with_demo_and_keeps_current_version(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as legacy:
        legacy.execute("PRAGMA foreign_keys = ON")
        legacy.executescript("""
            CREATE TABLE shop (id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price REAL);
            CREATE TABLE bill_items (product_id INTEGER REFERENCES products(id));
            INSERT INTO shop VALUES (1, 'Old shop');
            INSERT INTO products VALUES (1, 'Old product', 2.5);
            INSERT INTO bill_items VALUES (1);
        """)
    legacy.close()
    db = Database(path)
    shop = Shop(db)
    assert shop.state()["shop"]["id"] == 1
    assert db.one("SELECT value FROM meta WHERE key = 'schema_version'")["value"] == "2"
    assert db.one("PRAGMA foreign_keys")[0] == 1
    assert not db.q("PRAGMA foreign_key_check")
    assert "Old product" not in {product["name"] for product in shop.products()}
    shop.handle("ek Maggi")
    db.conn.close()
    reopened = Database(path)
    assert Shop(reopened).state()["bill"]["total_paise"] == 1400
    reopened.conn.close()


def test_request_replay_survives_reopen_and_is_shop_scoped(tmp_path):
    path = tmp_path / "replay.db"
    db = Database(path)
    demo = Shop(db)
    demo.handle("ek Maggi")
    assert demo.handle("Ramesh ke khaate mein daal do")["status"] == "asked"
    original = demo.handle("haan", "button", "same-id", "hi-IN")
    db.conn.close()

    db = Database(path)
    demo = Shop(db)
    assert demo.handle("haan", request_id="same-id") == original
    db.run("INSERT INTO shops (id, name, owner, slug, created_at) VALUES (2, 'Other', 'Owner', 'other', ?)",
           (iso(now()),))
    other = Shop(db, 2)
    assert other.products() == [] and other.customers() == []
    assert other.customer_detail(demo.customers()[0]["id"]) is None
    assert other.handle("help", request_id="same-id")["intent"] == "help"
    assert other.state()["activity"][0]["heard"] == "help"
    assert demo.state()["activity"][0]["language"] == "hi-IN"
    demo.reset()
    assert other.state()["activity"][0]["heard"] == "help"
    db.conn.close()


def test_sale_and_void_keep_signed_movements_and_original_payment():
    db = Database(":memory:")
    shop = Shop(db)
    product = next(product for product in shop.products() if product["name"] == "Maggi")
    shop.handle("ek Maggi")
    shop.handle("UPI mil gaya")
    shop.handle("haan")
    bill = db.one("SELECT id, status, total_paise FROM bills WHERE shop_id = 1 ORDER BY id DESC")
    assert (bill["status"], bill["total_paise"]) == ("closed", 1400)
    payment = db.one("SELECT mode, amount_paise FROM bill_payments WHERE shop_id = 1 AND bill_id = ?", (bill["id"],))
    assert tuple(payment) == ("upi", 1400)
    assert shop.product(product["id"])["stock"] == product["stock"] - 1
    shop.handle("galat ho gaya")
    rows = db.q("SELECT type, qty FROM stock_movements WHERE shop_id = 1 AND ref_id = ? ORDER BY id", (bill["id"],))
    assert [tuple(row) for row in rows] == [("sale", -1), ("reversal", 1)]
    assert shop.product(product["id"])["stock"] == product["stock"]
    assert db.one("SELECT status FROM bills WHERE shop_id = 1 AND id = ?", (bill["id"],))["status"] == "void"
    assert db.one("SELECT amount_paise FROM bill_payments WHERE shop_id = 1 AND bill_id = ?", (bill["id"],))[0] == 1400


def test_money_formats_exact_paise():
    assert to_paise("1.005") == 101
    assert money(12345678) == "₹1,23,456.78"
    assert money_say(-105) == "माइनस 1 रुपये 5 पैसे"


def test_adds_ledger_references_to_an_existing_v2_database(tmp_path):
    path = tmp_path / "pre-reference.db"
    first = Shop(Database(path))
    cid = first.customers()[0]["id"]
    balance = first.balance(cid)
    first.db.run("ALTER TABLE ledger DROP COLUMN ref")
    first.db.conn.close()

    second = Shop(Database(path))
    assert second.balance(cid) == balance
    entry_id = second.record_payment(cid, 1234, "upi", "Payment received", ref="DEMO1234")
    assert second.db.one("SELECT ref FROM ledger WHERE shop_id = 1 AND id = ?", (entry_id,))[0] == "DEMO1234"
    assert second.balance(cid) == balance - 1234
    second.db.conn.close()


def test_confirmed_payment_batch_retains_order_and_undoes_once():
    shop = Shop(Database(":memory:"))
    first, second = [row["id"] for row in shop.customers()[:2]]
    balances = [shop.balance(cid) for cid in (first, second)]
    payments = [
        {"customer_id": second, "amount_paise": 500, "pay_mode": "upi", "ref": "DEMO1001"},
        {"customer_id": first, "amount_paise": 700, "pay_mode": "cash", "note": "Counter"},
    ]
    with shop.db.transaction():
        with pytest.raises(InvalidRecord):
            shop.record_confirmed_payments([payments[0], dict(payments[1], amount_paise=0)])
        assert [shop.balance(cid) for cid in (first, second)] == balances
        assert shop.db.get_kv("undo", []) == []
        ids = shop.record_confirmed_payments(payments)
    assert ids == sorted(ids) and len(ids) == 2
    rows = shop.db.q("SELECT id, customer_id, ref FROM ledger WHERE shop_id = 1 AND id IN (?, ?) ORDER BY id", tuple(ids))
    assert [tuple(row) for row in rows] == [(ids[0], second, "DEMO1001"), (ids[1], first, None)]
    assert [shop.balance(cid) for cid in (first, second)] == [balances[0] - 700, balances[1] - 500]
    assert len(shop.db.get_kv("undo")) == 1
    locked = Shop(shop.db, khata_unlocked=False)
    assert not locked.handle("galat ho gaya")["ok"]
    assert shop.handle("galat ho gaya")["ok"]
    assert shop.db.get_kv("undo") == []
    assert [shop.balance(cid) for cid in (first, second)] == balances
