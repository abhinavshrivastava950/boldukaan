from datetime import timedelta

import pytest

from app import features
from app.db import Database, now
from app.engine import Shop


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


def customer_id(shop, first):
    return next(customer["id"] for customer in shop.customers() if customer["name"].startswith(first))


def test_lookup_and_navigation_resume_an_earlier_credit_question(shop):
    customer = customer_id(shop, "Ramesh")
    balance = shop.balance(customer)
    original = shop.handle("Ramesh ko 201 udhaar likho")
    assert original["status"] == "asked"

    lookup = shop.handle("Sita ka udhaar dikhao")
    assert lookup["intent"] == "balance_query"
    assert "Sita Devi" in lookup["reply"]["text"]
    assert "Aur pehle wala sawaal" in lookup["reply"]["text"]
    assert lookup["state"]["pending"] == original["state"]["pending"]
    assert shop.balance(customer) == balance

    navigation = shop.handle("stock kholo")
    assert navigation["reply"]["navigate"] == "stock"
    assert navigation["actions"] == original["actions"]
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer) == balance + 20100


def test_yes_answers_newest_and_chhodo_discards_the_resumed_question(shop):
    ramesh = customer_id(shop, "Ramesh")
    sita = customer_id(shop, "Sita")
    old_ramesh, old_sita = shop.balance(ramesh), shop.balance(sita)
    shop.handle("Ramesh ko 201 udhaar likho")
    second = shop.handle("Sita ko 75 udhaar likho")
    assert second["status"] == "asked"
    assert "Sita Devi" in second["reply"]["text"]
    assert "Ramesh" not in second["reply"]["text"]
    assert shop.balance(sita) == old_sita

    saved = shop.handle("haan")
    assert saved["events"][0]["type"] == "credit_written"
    assert "Aur pehle wala sawaal" in saved["reply"]["text"]
    assert "Ramesh Kumar" in saved["state"]["pending"]["prompt"]
    assert shop.balance(sita) == old_sita + 7500
    assert shop.handle("chhodo")["state"]["pending"] is None
    assert shop.balance(ramesh) == old_ramesh


def test_expiry_clears_an_active_and_a_suspended_question(shop, monkeypatch):
    current = now()
    monkeypatch.setattr(features, "now", lambda: current)
    shop.handle("Ramesh ko 201 udhaar likho")
    current += timedelta(seconds=30)
    shop.handle("Sita ko 75 udhaar likho")
    current += timedelta(seconds=100)
    saved = shop.handle("haan")
    assert saved["status"] == "done"
    assert saved["state"]["pending"] is None
    shop.handle("Ramesh ko 201 udhaar likho")
    current += timedelta(minutes=2, seconds=1)
    assert shop.handle("haan")["status"] == "failed"
    assert shop.handle("chhodo")["state"]["pending"] is None


def test_locked_navigation_and_replay_hide_the_private_question(shop):
    shop.handle("Ramesh ko 201 udhaar likho")
    shop.handle("stock kholo", request_id="nav-with-private-question")
    locked = Shop(shop.db, khata_unlocked=False)
    for request_id in ("nav-with-private-question", "fresh-navigation"):
        result = locked.handle("stock kholo", request_id=request_id)
        assert "Ramesh" not in result["reply"]["text"]
        assert result["state"]["pending"] is None
    result = shop.handle("counter kholo")
    assert "Ramesh Kumar" in result["state"]["pending"]["prompt"]


@pytest.mark.parametrize(("phrase", "kind", "amount"), [
    ("ACC8500 apna paisa hai", "owner_paise", 50000),
    ("500 wala UPI apna paisa hai", "owner_paise", 50000),
    ("Sita wala UPI bikri nahi", "owner_paise", 50000),
    ("yeh 500 wala purana udhaar hai", "old_udhaar_paise", 50000),
    ("ACC8500 aaj ki sale", "sale_paise", 50000),
    ("ACC8500 ₹150 aaj ki bikri aur ₹350 purana udhaar", "old_udhaar_paise", 35000),
])
def test_confirming_a_receipt_classification_discards_its_match_question(shop, phrase, kind, amount):
    original = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    second = shop.handle("You received ₹150. UPI Ref: DEMO0401")
    assert second["status"] == "asked"
    assert "Aur pehle wala sawaal" in second["reply"]["text"]
    assert second["state"]["pending"] == original["state"]["pending"]

    review = shop.handle(phrase, "voice")
    assert review["card"]["type"] == "upi.classification"
    assert review["card"][kind] == amount
    confirmed = shop.handle("haan")
    if kind == "old_udhaar_paise":
        assert "Kiska khata" in confirmed["reply"]["text"]
        shop.handle("Sita Devi")
        confirmed = shop.handle("haan")
    assert confirmed["status"] == "done"
    assert confirmed["state"]["pending"] is None
    assert "Aur pehle wala sawaal" not in confirmed["reply"]["text"]


def test_classifying_another_receipt_keeps_the_unassigned_match_question(shop):
    original = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    shop.handle("You received ₹150. UPI Ref: DEMO0401")
    shop.handle("DEMO0401 apna paisa hai")
    saved = shop.handle("haan")
    assert any(event["type"] == "upi_classified" for event in saved["events"])
    assert saved["state"]["pending"] == original["state"]["pending"]
    assert "Aur pehle wala sawaal" in saved["reply"]["text"]


def test_declining_a_classification_preserves_the_match_question(shop):
    original = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    shop.handle("ACC8500 apna paisa hai")
    cancelled = shop.handle("nahi")
    assert cancelled["state"]["pending"] == original["state"]["pending"]
    assert "Aur pehle wala sawaal" in cancelled["reply"]["text"]
