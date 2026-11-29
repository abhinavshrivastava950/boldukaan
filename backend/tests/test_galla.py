import sqlite3
from datetime import datetime, timedelta

import pytest

from app.db import Database, IST, iso
from app.features import expenses, galla
from app.lang.normalize import tokenize


NOW = datetime(2026, 11, 29, 19, tzinfo=IST)
EARLIER = NOW - timedelta(hours=1)

# Minimal v2 core schema from docs/architecture.md until the registry merges.
CORE_SCHEMA = """
CREATE TABLE shops (id INTEGER PRIMARY KEY);
CREATE TABLE customers (id INTEGER PRIMARY KEY, shop_id INTEGER, name TEXT, name_hi TEXT,
    phone TEXT, credit_limit_paise INTEGER);
CREATE TABLE bills (id INTEGER PRIMARY KEY, shop_id INTEGER, customer_id INTEGER, status TEXT,
    total_paise INTEGER, label TEXT, created_at TEXT, voided_at TEXT);
CREATE TABLE bill_payments (id INTEGER PRIMARY KEY, bill_id INTEGER, mode TEXT,
    amount_paise INTEGER, ref TEXT);
CREATE TABLE ledger (id INTEGER PRIMARY KEY, shop_id INTEGER, customer_id INTEGER, type TEXT,
    amount_paise INTEGER, delta_paise INTEGER, pay_mode TEXT, bill_id INTEGER, note TEXT,
    reverses_id INTEGER, reversed INTEGER, created_at TEXT);
CREATE TABLE products (id INTEGER PRIMARY KEY, shop_id INTEGER, name TEXT, name_hi TEXT,
    cost_paise INTEGER, unit TEXT, stock REAL, reorder_level REAL);
CREATE TABLE bill_items (id INTEGER PRIMARY KEY, bill_id INTEGER, product_id INTEGER,
    qty REAL, unit_price_paise INTEGER, line_paise INTEGER);
CREATE TABLE stock_movements (id INTEGER PRIMARY KEY, shop_id INTEGER, product_id INTEGER,
    type TEXT, qty REAL, ref_type TEXT, ref_id INTEGER, note TEXT, created_at TEXT);
INSERT INTO shops VALUES (1), (2);
"""


@pytest.fixture
def db():
    db = Database.__new__(Database)
    db.conn = sqlite3.connect(":memory:", isolation_level=None)
    db.conn.row_factory = sqlite3.Row
    db.conn.execute("PRAGMA foreign_keys = ON")
    db.conn.executescript(CORE_SCHEMA + galla.SCHEMA + expenses.SCHEMA)
    yield db
    db.conn.close()


@pytest.mark.parametrize(("phrase", "category", "amount"), [
    ("bijli ka bill dedh hazaar", "bijli", 150000),
    ("auto ka kiraya do sau", "transport", 20000),
    ("chai nashta saath rupaye", "chai_nashta", 6000),
    ("सफ़ाई 25 रुपये नकद", "safai", 2500),
])
def test_expense_parsing(phrase, category, amount):
    action = expenses.parse_expense(tokenize(phrase))
    assert action["category"] == category
    assert action["amount_paise"] == amount


def test_expense_ambiguities_and_undo(db):
    action = expenses.parse_expense(tokenize("bijli 300 ya 400 cash aur upi"))
    assert action == {"category": "bijli", "amount_paise": None, "pay_mode": None}
    assert expenses.payment_mode(tokenize("UPI se bhara")) == "upi"
    with pytest.raises(ValueError):
        expenses.record_expense(db, 1, EARLIER, "bijli", 40000, action["pay_mode"])
    assert expenses.expense_entries(db, 1, EARLIER, NOW) == []
    entry_id = expenses.record_expense(db, 1, EARLIER, "bijli", 40000, "cash")
    assert expenses.reverse_expense(db, 2, entry_id, NOW) is None
    assert expenses.reverse_expense(db, 1, entry_id, NOW)
    assert expenses.reverse_expense(db, 1, entry_id, NOW) is None
    assert expenses.expense_entries(db, 1, EARLIER, EARLIER)[0]["id"] == entry_id
    assert expenses.expense_entries(db, 1, EARLIER, NOW) == []
    assert db.one("SELECT count(*) AS n FROM expenses")["n"] == 2


@pytest.mark.parametrize(("phrase", "kind", "amount"), [
    ("galle mein 500 se shuru", "opening", 50000),
    ("aaj ka galla 500", "opening", 50000),
    ("galle se 200 doodh wale ko diye", "payout", 20000),
    ("galle mein 900 rupaye hai, hisaab milao", "count", 90000),
    ("galle mein 900 ya 950 rupaye hai", "count", None),
    ("गल्ले में शून्य रुपये हैं, हिसाब मिलाओ 0", "count", 0),
])
def test_drawer_parsing(phrase, kind, amount):
    assert galla.parse_drawer(tokenize(phrase)) == {"kind": kind, "amount_paise": amount}


def test_drawer_reconciliation_traces_and_undo(db):
    opening = galla.register_cash(db, 1, EARLIER, "opening", 50000)
    assert galla.register_cash(db, 1, NOW, "opening", 100) is None
    assert galla.register_cash(db, 2, EARLIER, "opening", 100)
    assert galla.register_cash(db, 1, NOW + timedelta(days=1), "opening", 100)
    payout = galla.register_cash(db, 1, EARLIER, "payout", 20000, "Doodh wale ko")
    expense = expenses.record_expense(db, 1, EARLIER, "chai_nashta", 5000, "cash")
    expenses.record_expense(db, 1, EARLIER, "bijli", 8000, "upi")
    with pytest.raises(ValueError):
        galla.register_cash(db, 1, NOW, "count", None)
    db.run("INSERT INTO bills VALUES (1,1,NULL,'closed',70000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("INSERT INTO bill_payments VALUES (1,1,'cash',60000,NULL), (2,1,'upi',10000,NULL)")
    db.run("INSERT INTO ledger VALUES (1,1,1,'payment',10000,-10000,'cash',NULL,'',NULL,0,?)",
           (iso(EARLIER),))
    db.run("INSERT INTO ledger VALUES (2,1,1,'payment',1000,-1000,'upi',NULL,'',NULL,0,?)",
           (iso(EARLIER),))
    count = galla.register_cash(db, 1, NOW, "count", 90000)
    report = galla.drawer_report(db, 1, NOW)
    assert report["expected_paise"] == 95000
    assert report["latest_count"]["difference_paise"] == -5000
    assert report["lines"]["opening"]["entries"][0]["id"] == opening
    assert report["lines"]["cash_sales"]["entries"][0]["bill_id"] == 1
    assert report["lines"]["cash_repayments"]["entries"][0]["id"] == 1
    assert [(r["source"], r["id"]) for r in report["lines"]["payouts"]["entries"]] == [
        ("drawer", payout), ("expense", expense)]
    assert galla.reverse_cash(db, 2, payout, NOW) is None
    assert galla.reverse_cash(db, 1, payout, NOW)
    assert galla.drawer_report(db, 1, NOW)["expected_paise"] == 115000
    assert galla.drawer_report(db, 1, NOW)["latest_count"]["expected_paise"] == 95000
    assert galla.reverse_cash(db, 1, count, NOW)
    assert galla.drawer_report(db, 1, NOW)["latest_count"] is None
    assert galla.reverse_cash(db, 1, opening, NOW)
    assert galla.register_cash(db, 1, NOW, "opening", 40000)
    assert galla.reverse_cash(db, 1, opening, NOW) is None
