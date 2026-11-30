from datetime import datetime

import pytest

from app import engine, features
from app.db import Database, IST
from app.engine import Shop


@pytest.fixture
def shop(monkeypatch):
    now = datetime(2026, 11, 30, 19, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: now)
    monkeypatch.setattr(features, "now", lambda: now)
    db = Database(":memory:")
    try:
        yield Shop(db)
    finally:
        db.conn.close()


@pytest.mark.parametrize(("phrase", "intent", "name", "delta", "mode", "note"), [
    ("Lakshmi ne 100 UPI se bheje", "record_payment", "Lakshmi Rao", -10000, "upi", "Paise jama"),
    ("kal Ramesh ne 300 diye the", "record_payment", "Ramesh Kumar", -30000, "cash", "Kal ki jama"),
    ("teen sau ka saaman Mohan ke khaate mein likho", "credit_amount", "Mohan Lal", 30000, "udhaar", "Udhaar likha"),
])
def test_named_ledger_commands_use_existing_customers(shop, phrase, intent, name, delta, mode, note):
    ids = {row["name"]: row["id"] for row in shop.customers()}
    customer = ids[name]
    before = shop.balance(customer)
    review = shop.handle(phrase)
    assert (review["intent"], review["status"]) == (intent, "asked")
    assert name in review["reply"]["text"] and f"₹{abs(delta) // 100}" in review["reply"]["text"]
    if note == "Kal ki jama":
        assert "kal ki jama" in review["reply"]["text"]
    assert shop.balance(customer) == before
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer) == before + delta
    assert {row["name"]: row["id"] for row in shop.customers()} == ids
    entry = shop.db.one("SELECT * FROM ledger WHERE shop_id = ? AND customer_id = ? ORDER BY id DESC LIMIT 1",
                        (shop.shop_id, customer))
    assert (entry["delta_paise"], entry["pay_mode"], entry["note"]) == (delta, mode, note)


def test_write_off_is_a_non_cash_adjustment_with_undo(shop):
    customer = next(row["id"] for row in shop.customers() if row["name"] == "Ramesh Kumar")
    before = shop.balance(customer)
    collected = shop.handle("din ka hisaab")["card"]["collected_paise"]
    expected = shop.state()["features"]["galla"]["expected_paise"]
    phrase = "Ramesh ka 50 maaf kar do"
    review = shop.handle(phrase)
    assert (review["intent"], review["status"]) == ("insights.write_off", "asked")
    assert review["reply"]["text"] == "Ramesh Kumar ke khaate se ₹50 maaf karun?"
    assert shop.balance(customer) == before
    assert review["state"]["bill"]["items"] == []
    shop.handle("nahi")
    assert shop.balance(customer) == before
    shop.handle(phrase)
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer) == before - 5000
    assert shop.handle("din ka hisaab")["card"]["collected_paise"] == collected
    assert shop.state()["features"]["galla"]["expected_paise"] == expected
    entry = shop.db.one("SELECT * FROM ledger WHERE shop_id = ? AND note = 'Udhaar maaf'", (shop.shop_id,))
    assert (entry["amount_paise"], entry["delta_paise"], entry["pay_mode"]) == (5000, -5000, "udhaar")

    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer) == before
    reversal = shop.db.one("SELECT * FROM ledger WHERE shop_id = ? AND reverses_id = ?", (shop.shop_id, entry["id"]))
    assert (reversal["type"], reversal["delta_paise"]) == ("reversal", 5000)


def test_write_off_cannot_create_an_advance(shop):
    review = shop.handle("Ramesh ka 900 maaf kar do")
    assert review["status"] == "failed"
    assert "sirf ₹450" in review["reply"]["text"]
    assert not shop.db.one("SELECT id FROM ledger WHERE shop_id = ? AND note = 'Udhaar maaf'", (shop.shop_id,))
