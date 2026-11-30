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
