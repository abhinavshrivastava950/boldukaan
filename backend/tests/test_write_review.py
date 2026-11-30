import json
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from app import api, features
from app.db import Database, IST
from app.engine import Shop
from app.services import credit, shops


NOW = datetime(2026, 11, 30, 18, tzinfo=IST)


@pytest.fixture
def account(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    shop = Shop(db, shops.create(db, "Review test", "Owner"))
    customer_id = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    yield shop, customer_id
    db.conn.close()


def test_duplicate_payment_warns_and_waits_for_explicit_yes(account):
    shop, cid = account
    credit.record(shop.ctx, cid, "credit", 20000, "Udhaar")
    credit.record(shop.ctx, cid, "payment", 15000, "Jama", at=NOW - timedelta(minutes=2))
    result = shop.handle("Ramesh ne 150 rupaye diye")
    assert "Yeh 2 min pehle likha tha. Phir se likhun?" in result["reply"]["text"]
    assert "₹100 advance jama hoga" in result["reply"]["text"]
    assert shop.handle("likh do")["status"] == "asked"
    assert shop.balance(cid) == 5000
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(cid) == -10000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(cid) == 5000


def test_duplicate_is_rechecked_on_confirmation(account):
    shop, cid = account
    assert "Phir se likhun" not in shop.handle("Ramesh ko 150 udhaar likho")["reply"]["text"]
    credit.record(shop.ctx, cid, "credit", 15000, "Another counter")
    result = shop.handle("haan")
    assert result["status"] == "asked" and "Phir se likhun" in result["reply"]["text"]
    assert shop.balance(cid) == 15000
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(cid) == 30000


def test_duplicate_ignores_reversals_other_entry_types_and_older_entries(account):
    shop, cid = account
    credit.record(shop.ctx, cid, "credit", 15000, "Old", at=NOW - timedelta(minutes=11))
    credit.record(shop.ctx, cid, "payment", 15000, "Different type")
    lid = credit.record(shop.ctx, cid, "credit", 15000, "Reversed")
    credit.reverse(shop.ctx, lid, "Undo")
    assert "Phir se likhun" not in shop.handle("Ramesh ko 150 udhaar likho")["reply"]["text"]


def test_large_credit_reads_amount_in_words_and_waits_for_yes(account):
    shop, cid = account
    result = shop.handle("Ramesh ko 10000 udhaar likho")
    assert "das" in result["reply"]["text"] and "दस हज़ार रुपये" in result["reply"]["say"]
    assert shop.handle("likh do")["status"] == "asked"
    assert shop.handle("theek")["status"] == "asked"
    assert shop.balance(cid) == 0
    assert shop.handle("हाँ")["status"] == "done"
    assert shop.balance(cid) == 1000000


@pytest.mark.parametrize(("days", "repayment", "warn"), [(30, 0, False), (31, 0, True), (45, 10000, False)])
def test_credit_warns_only_when_an_overdue_balance_remains(account, days, repayment, warn):
    shop, cid = account
    credit.record(shop.ctx, cid, "credit", 10000, "Past credit", at=NOW - timedelta(days=days))
    credit.record(shop.ctx, cid, "credit", 20000, "Recent credit")
    if repayment:
        credit.record(shop.ctx, cid, "payment", repayment, "Clears oldest credit")
    review = shop.handle("Ramesh ko 150 udhaar likho")
    assert (f"{days} din purana udhaar" in review["reply"]["text"]) is warn
    assert shop.balance(cid) == 30000 - repayment


def test_large_drawer_opening_also_requires_a_yes(account):
    shop, _ = account
    result = shop.handle("aaj ka galla 10000")
    assert "दस हज़ार रुपये" in result["reply"]["say"]
    assert shop.handle("likh do")["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"


def test_rest_credit_rejects_a_new_duplicate_until_it_is_reviewed(account):
    shop, cid = account
    entry = api.CreditInput(customer_id=cid, type="credit", amount_paise=15000)
    first = json.loads(api.record_credit(entry, shop).body)
    credit.record(shop.ctx, cid, "credit", 15000, "Other counter")
    with pytest.raises(HTTPException) as stale:
        api.record_credit(api.CreditInput(confirmation_id=first["confirmation_id"]), shop)
    assert stale.value.status_code == 409
    assert shop.balance(cid) == 15000
    second = json.loads(api.record_credit(entry, shop).body)
    assert "Phir se likhun?" in second["reply"]["text"]
    api.record_credit(api.CreditInput(confirmation_id=second["confirmation_id"]), shop)
    assert shop.balance(cid) == 30000


def test_unknown_first_customer_can_open_a_khata_during_payment_review(account):
    shop, _ = account
    result = shop.handle("Fatima Begum ne 150 rupaye diye")
    assert result["status"] == "asked"
    assert "Fatima Begum ka naya khata kholkar ₹150 advance jama karun?" in result["reply"]["text"]
    assert all(customer["name"] != "Fatima Begum" for customer in shop.customers())
    assert shop.handle("haan")["status"] == "done"
    fatima = next(customer for customer in shop.customers() if customer["name"] == "Fatima Begum")
    assert shop.balance(fatima["id"]) == -15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(fatima["id"]) == 0


def test_upi_old_udhaar_review_checks_recent_ledger_payments(account):
    shop, cid = account
    shop.handle("You received ₹150 from Ramesh Kumar. UPI Ref: DEMO7890")
    row = shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ?", (shop.shop_id,))
    credit.record(shop.ctx, cid, "payment", 15000, "Earlier cash collection")
    asked = shop.handle(f"UPI classify {row['id']} old_udhaar")
    assert "Kiska khata" in asked["reply"]["text"]
    review = shop.handle("Ramesh Kumar")
    assert "Phir se likhun?" in review["reply"]["text"]
    assert shop.handle("likh do")["status"] == "asked"
    assert shop.balance(cid) == -15000
