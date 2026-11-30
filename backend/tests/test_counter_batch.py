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
FOUNDER_CLOSE = ("Subah 500 the, doodh wale ko 260 diye, "
                 "Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain")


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
    proposal = shop.handle(FOUNDER_CLOSE, source="flow")
    card = proposal["card"]
    assert proposal["status"] == "asked" and card["type"] == "galla.close_review" and card["ready"]
    assert card["pending_id"] == proposal["actions"][0]["pending_id"]
    assert [(row["id"], row["kind"], row["amount_paise"]) for row in card["rows"]] == [
        (1, "opening", 50000), (2, "payout", 26000), (3, "cash_repayment", 15000), (4, "count", 420000),
    ]
    assert set(card["rows"][0]) == {"id", "kind", "amount_paise", "note", "customer_id", "customer_name"}
    assert card["rows"][2]["customer_name"] == "Ramesh Kumar"
    assert proposal["state"]["pending"]["card"] == card
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert proposal["events"] == []

    saved = shop.handle("haan", request_id="batch-review", pending_id=proposal["actions"][0]["pending_id"])
    assert saved["status"] == "done" and saved["card"]["type"] == "galla.close_saved"
    assert saved["card"]["estimate"]["lines"]["counted"]["amount_paise"] == 420000
    assert drawer(shop)["expected_paise"] == 39000
    assert saved["card"]["business_date"] == NOW.date().isoformat()
    assert saved["state"]["features"]["galla"]["close_today"]["record"] == saved["card"]
    assert card["estimate"]["cash_paise"] == saved["card"]["estimate"]["cash_paise"]
    assert [event["type"] for event in saved["events"]] == ["payment_recorded", "drawer_counted"]
    assert shop.handle("haan", request_id="batch-review") == saved
    assert shop.balance(customer_id) == 35000
    assert shop.db.get_kv("undo", [], shop_id=shop.shop_id) == [
        {"feature": "galla", "label": "Aaj ka hisaab", "close_id": saved["card"]["close_id"]},
    ]
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert drawer(shop)["expected_paise"] == 0
    assert shop.state()["features"]["galla"]["close_today"]["record"] is None
    assert shop.db.get_kv("undo", [], shop_id=shop.shop_id) == []


def test_missing_opening_keeps_all_entries_in_review(counter):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye aur ab galle mein 4200 hain")
    assert proposal["card"]["rows"][-1]["kind"] == "opening"
    row_id = str(proposal["card"]["rows"][-1]["id"])
    assert proposal["card"]["row_meta"][row_id]["missing"] == ["amount_paise"]
    assert not proposal["card"]["ready"]
    assert shop.handle("haan")["status"] == "asked"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None


def test_batch_failure_rolls_back_earlier_entries_and_events(counter, monkeypatch):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye, " + DAY_CLOSE.split(", ", 2)[0] + ", galle mein 4200 hain")
    assert proposal["card"]["ready"]
    register_cash = galla.register_cash

    def reject_count(db, shop_id, at, kind, amount_paise, note="", **options):
        return None if kind == "count" else register_cash(db, shop_id, at, kind, amount_paise, note, **options)

    monkeypatch.setattr(galla, "register_cash", reject_count)
    rejected = shop.handle("haan")
    assert rejected["status"] == "failed"
    assert rejected["events"] == []
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["expected_paise"] == 0
    assert not shop.db.get_kv("undo", [], shop_id=shop.shop_id)


def test_batch_does_not_use_a_fuzzy_customer_or_post_unknown_fragments(counter):
    shop, customer_id = counter
    proposal = shop.handle(DAY_CLOSE.replace("Ramesh", "Rames") + ", kuch karna")
    card = proposal["card"]
    assert not card["ready"]
    assert card["unresolved"] == ["kuch karna"]
    assert card["rows"][2]["customer_id"] is None
    assert card["row_meta"]["3"]["customers"] == ["Ramesh Kumar"]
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
    assert result["card"]["type"] == "galla.close_review"
    assert result["card"]["ready"]
    assert len(result["card"]["rows"]) == 4
    assert shop.balance(customer_id) == 50000


@pytest.mark.parametrize("spoken", [500, 400])
def test_demo_opening_can_be_reused_or_corrected_in_one_confirmation(monkeypatch, spoken):
    monkeypatch.setattr(features, "now", lambda: NOW)
    monkeypatch.setattr("app.engine.now", lambda: NOW)
    db = Database(":memory:")
    shop = Shop(db)
    original, = drawer(shop)["lines"]["opening"]["entries"]
    customer_id = next(customer["id"] for customer in shop.customers() if customer["name"] == "Ramesh Kumar")
    balance = shop.balance(customer_id)
    result = shop.handle(FOUNDER_CLOSE.replace("500", str(spoken)))
    card = result["card"]
    assert card["ready"]
    assert card["row_meta"]["1"]["status"] == ("already_recorded" if spoken == 500 else "correction")
    assert ("pehle se likha hai" if spoken == 500 else "likha ₹500 tha") in result["reply"]["text"]
    assert shop.handle("haan")["status"] == "done"
    after, = drawer(shop)["lines"]["opening"]["entries"]
    assert after["amount_paise"] == spoken * 100
    assert (after["id"] == original["id"]) == (spoken == 500)
    assert after["supersedes_id"] == (None if spoken == 500 else original["id"])
    assert shop.balance(customer_id) == balance - 15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    restored, = drawer(shop)["lines"]["opening"]["entries"]
    assert restored["amount_paise"] == 50000
    assert restored["id"] == original["id"]
    assert shop.balance(customer_id) == balance
    db.conn.close()


def test_changed_opening_prompts_with_the_latest_amount_before_writing(counter):
    shop, customer_id = counter
    initial = shop.handle(DAY_CLOSE)
    galla.register_cash(shop.db, shop.shop_id, NOW, "opening", 45000)
    result = shop.handle("haan", pending_id=initial["card"]["pending_id"])
    assert result["status"] == "asked" and result["card"]["ready"]
    assert result["card"]["row_meta"]["1"]["existing_amount_paise"] == 45000
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None


def test_close_reads_back_an_inline_count_correction_in_the_same_row(counter):
    shop, _ = counter
    phrase = DAY_CLOSE.replace("₹4,200 hain", "₹5,000, nahi ₹4,200 hain")
    proposal = shop.handle(phrase)
    assert proposal["card"]["ready"]
    assert len(proposal["card"]["rows"]) == 4
    assert proposal["card"]["rows"][-1]["amount_paise"] == 420000
    assert "₹5,000" not in proposal["reply"]["text"]


def test_owner_cash_and_supplier_refund_are_distinct_close_rows(counter):
    from app.features.supplier import _ensure_supplier

    shop, _ = counter
    _ensure_supplier(shop.ctx, "Sharma Traders", "शर्मा ट्रेडर्स")
    phrase = DAY_CLOSE.replace("aur ab ", "maine galle mein 1000 daale, Sharma ne 96 wapas diye cash, aur ab ")
    result = shop.handle(phrase)
    assert result["card"]["ready"]
    assert [(row["kind"], row["amount_paise"]) for row in result["card"]["rows"]] == [
        ("opening", 50000), ("payout", 26000), ("cash_repayment", 15000),
        ("owner_cash", 100000), ("supplier_refund", 9600), ("count", 420000),
    ]
    saved = shop.handle("haan")
    assert saved["card"]["estimate"]["cash_paise"] == 271400
    assert saved["card"]["estimate"]["lines"]["owner_cash"]["amount_paise"] == 100000
    assert saved["card"]["estimate"]["lines"]["supplier_refund"]["amount_paise"] == 9600
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert drawer(shop)["expected_paise"] == 0
