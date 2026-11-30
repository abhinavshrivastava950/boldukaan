from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features import galla
from app.services import credit, shops


NOW = datetime(2026, 11, 30, 18, tzinfo=IST)
DAY_CLOSE = ("Subah ₹500 the, doodh wale ko ₹260 diye, "
             "Ramesh ne ₹150 purana udhaar cash diya, aur ab galle mein ₹4,200 hain")


@pytest.fixture
def counter(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    Shop(db)
    shop = Shop(db, shops.create(db, "Test Shop", "Owner"))
    customer_id = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, customer_id, "credit", 50000, "Purana udhaar", at=NOW - timedelta(days=1))
    yield shop, customer_id
    db.conn.close()


def drawer(shop):
    return galla.drawer_report(shop.db, shop.shop_id, NOW)


def test_multi_entry_close_reviews_commits_and_undoes_the_whole_day(counter):
    shop, customer_id = counter
    proposal = shop.handle(DAY_CLOSE, source="flow")
    card = proposal["card"]
    assert proposal["status"] == "asked" and card["type"] == "galla.batch" and card["ready"]
    assert [(row["id"], row["kind"], row["amount_paise"]) for row in card["rows"]] == [
        (1, "opening", 50000), (2, "payout", 26000), (3, "repayment", 15000), (4, "count", 420000),
    ]
    assert card["rows"][2]["customer_name"] == "Ramesh Kumar"
    assert proposal["state"]["pending"]["card"] == card
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert proposal["events"] == []

    saved = shop.handle("haan", request_id="batch-review", pending_id=proposal["actions"][0]["pending_id"])
    assert saved["status"] == "done" and saved["card"]["type"] == "galla.count"
    assert saved["card"]["expected_paise"] == 39000
    assert saved["card"]["counted_paise"] == 420000
    assert [event["type"] for event in saved["events"]] == ["payment_recorded", "drawer_counted"]
    assert shop.handle("haan", request_id="batch-review") == saved
    assert shop.balance(customer_id) == 35000
    assert len(shop.db.get_kv("undo", [], shop_id=shop.shop_id)) == 1
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert drawer(shop)["expected_paise"] == 0
    assert shop.db.get_kv("undo", [], shop_id=shop.shop_id) == []


def test_missing_opening_keeps_all_entries_in_review(counter):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye aur ab galle mein 4200 hain")
    assert proposal["card"]["rows"][-1]["kind"] == "opening"
    assert proposal["card"]["rows"][-1]["missing"] == ["amount_paise"]
    assert not proposal["card"]["ready"]
    assert shop.handle("haan")["status"] == "asked"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None


def test_batch_failure_rolls_back_earlier_entries_and_events(counter):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye, " + DAY_CLOSE.split(", ", 2)[0] + ", galle mein 4200 hain")
    assert proposal["card"]["ready"]
    galla.register_cash(shop.db, shop.shop_id, NOW, "opening", 49999)
    rejected = shop.handle("haan")
    assert rejected["status"] == "failed"
    assert rejected["events"] == []
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["expected_paise"] == 49999
    assert not shop.db.get_kv("undo", [], shop_id=shop.shop_id)


def test_batch_does_not_use_a_fuzzy_customer_or_post_unknown_fragments(counter):
    shop, customer_id = counter
    proposal = shop.handle(DAY_CLOSE.replace("Ramesh", "Rames") + ", kuch karna")
    card = proposal["card"]
    assert not card["ready"]
    assert card["unresolved"] == ["kuch karna"]
    assert card["rows"][2]["customer_id"] is None
    assert card["rows"][2]["customers"] == ["Ramesh Kumar"]
    assert shop.handle("haan")["card"]["ready"] is False
    assert shop.balance(customer_id) == 50000


def test_batch_is_protected_by_the_shop_pin(counter):
    shop, _ = counter
    assert shop.handle(DAY_CLOSE)["card"]["ready"]
    assert shop.handle("galla kholo", request_id="nav-during-close")["state"]["pending"]["card"]["ready"]
    locked = Shop(shop.db, shop.shop_id, khata_unlocked=False)
    assert locked.handle("galla kholo", request_id="nav-during-close")["state"]["pending"] is None
    assert locked.handle("haan")["status"] == "failed"
    assert locked.handle(DAY_CLOSE)["card"] is None
    assert drawer(shop)["latest_count"] is None


def test_voice_corrections_change_only_the_draft_and_require_new_confirmation(counter):
    shop, ramesh = counter
    mohan = credit.add_customer(shop.ctx, "Mohan Lal", "मोहन लाल")
    original = shop.handle(DAY_CLOSE)
    payout = shop.handle("260 nahi 250")
    assert payout["intent"] == "counter_batch_edit"
    assert payout["card"]["rows"][1]["amount_paise"] == 25000
    repayment = shop.handle("Ramesh nahi Mohan")
    assert repayment["card"]["rows"][2]["customer_name"] == "Mohan Lal"
    assert "Mohan Lal" in repayment["reply"]["text"]
    assert "cash" in repayment["reply"]["text"]
    numbered = shop.handle("dusri entry 240 karo")
    assert numbered["card"]["rows"][1]["amount_paise"] == 24000
    assert shop.handle("haan", pending_id=original["actions"][0]["pending_id"])["intent"] == "stale_confirmation"
    assert shop.balance(ramesh) == 50000
    assert shop.balance(mohan) == 0
    assert not drawer(shop)["latest_count"]
    assert shop.handle("haan", pending_id=numbered["actions"][0]["pending_id"])["status"] == "done"
    assert shop.balance(ramesh) == 50000
    assert shop.balance(mohan) == -15000
    assert drawer(shop)["lines"]["payouts"]["amount_paise"] == 24000


def test_an_ambiguous_edit_leaves_the_review_open(counter):
    shop, _ = counter
    original = shop.handle(DAY_CLOSE.replace("₹260", "₹150"))
    correction = shop.handle("150 nahi 200")
    assert correction["status"] == "asked"
    assert correction["card"] == original["card"]
    assert correction["actions"] == original["actions"]
    assert "Kaunsi entry" in correction["reply"]["text"]
    assert not drawer(shop)["latest_count"]


def test_missing_opening_and_suggested_customer_can_be_resolved_in_place(counter):
    shop, customer_id = counter
    review = shop.handle("Rames ne 150 rupaye diye aur ab galle mein 4200 hain")
    assert not review["card"]["ready"]
    choice = next(action for action in review["actions"] if action["label"] == "Ramesh Kumar")
    picked = shop.handle(choice["send"], source="button", pending_id=choice["pending_id"])
    assert picked["card"]["rows"][0]["customer_id"] == customer_id
    assert not picked["card"]["ready"]
    opening = shop.handle("badal do 500")
    assert opening["card"]["ready"]
    assert shop.handle("haan")["status"] == "done"
    assert drawer(shop)["lines"]["opening"]["amount_paise"] == 50000
    assert shop.balance(customer_id) == 35000


def test_chained_navigation_preserves_a_single_batch_review(counter):
    shop, customer_id = counter
    result = shop.handle("galla kholo, " + DAY_CLOSE)
    assert result["intent"] == "command_chain"
    assert result["reply"]["navigate"] == "galla"
    assert result["card"]["type"] == "galla.batch"
    assert result["card"]["ready"]
    assert len(result["card"]["rows"]) == 4
    assert shop.balance(customer_id) == 50000
