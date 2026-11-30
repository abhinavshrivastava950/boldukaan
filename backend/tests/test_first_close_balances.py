from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.services import credit, shops


NOW = datetime(2026, 11, 30, 19, tzinfo=IST)
CLOSE = ("Subah 500 the, doodh wale ko 260 diye, "
         "Ramesh ne 150 purana udhaar {mode} diya, aur ab galle mein 4200 hain")


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    yield Shop(db, shops.create(db, "Nayi dukaan", "Owner"))
    db.conn.close()


def galla(result):
    return result["state"]["features"]["galla"]


def collection_total(result, mode):
    if mode == "cash":
        record = galla(result)["close_today"]["record"]
        return record["evidence"]["cash_lines"]["cash_repayments"]["amount_paise"]
    return result["state"]["today"]["upi_received_paise"]


@pytest.mark.parametrize("mode", ["cash", "upi"])
def test_first_close_brings_forward_only_the_old_balance_and_undoes_as_one(shop, mode):
    asked = shop.handle(CLOSE.format(mode=mode))
    assert asked["reply"]["text"] == "₹150 dene se pehle Ramesh ka kitna baaki tha?"
    assert not asked["card"]["ready"]
    row = str(asked["card"]["prior_balance_row_id"])
    assert asked["card"]["row_meta"][row]["missing"] == ["prior_balance_paise"]
    review = shop.handle("450 baaki tha", pending_id=asked["card"]["pending_id"])
    assert "₹150 jama, ₹300 abhi baaki" in review["reply"]["text"]
    assert review["card"]["ready"] and not review["events"] and shop.customers() == []

    saved = shop.handle("haan", request_id="confirm-first-close", pending_id=review["card"]["pending_id"])
    assert saved["status"] == "done" and saved["undo_available"]
    assert collection_total(saved, mode) == 15000
    assert saved["card"]["evidence"]["udhaar_given_paise"] == 0
    [ramesh] = shop.customers()
    assert shop.balance(ramesh["id"]) == 30000
    entries = credit.history(shop.ctx, ramesh["id"])
    assert [(row["type"], row["amount_paise"], row["pay_mode"]) for row in entries] == [
        ("payment", 15000, mode), ("opening", 45000, "udhaar"),
    ]
    replay = shop.handle("haan", request_id="confirm-first-close", pending_id=review["card"]["pending_id"])
    assert replay["card"]["close_id"] == saved["card"]["close_id"]
    assert credit.history(shop.ctx, ramesh["id"]) == entries
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(ramesh["id"]) == 0
    assert all(row["reversed"] for row in credit.history(shop.ctx, ramesh["id"]) if row["type"] != "reversal")


@pytest.mark.parametrize(("mode", "voice"), [("cash", True), ("upi", False)])
def test_deferred_close_replays_once_and_resolves_from_morning_card(shop, monkeypatch, mode, voice):
    spoken = CLOSE.format(mode=mode)
    asked = shop.handle(spoken)
    unknown = next(option for option in asked["actions"] if option["send"] == "abhi pata nahi")
    review = shop.handle(unknown["send"], pending_id=unknown["pending_id"])
    assert review["card"]["ready"] and galla(review)["pending_balances"] == []
    assert shop.customers() == []
    saved = shop.handle("haan")
    assert saved["status"] == "done" and not any(event["type"] == "payment_recorded" for event in saved["events"])
    [pending] = galla(saved)["pending_balances"]
    assert pending == {"id": pending["id"], "close_date": NOW.date().isoformat(), "customer_name": "Ramesh",
                       "customer_name_hi": "Ramesh", "collected_paise": 15000, "method": mode}
    assert collection_total(saved, mode) == 15000

    again = shop.handle(spoken)
    assert again["card"]["ready"] and "Pehle se likha hai" in again["reply"]["text"]
    replay = shop.handle("haan")
    assert collection_total(replay, mode) == 15000 and galla(replay)["pending_balances"] == [pending]
    assert shop.customers() == []

    monkeypatch.setattr(features, "now", lambda: NOW + timedelta(days=1))
    morning = shop.handle("kal ka baaki kaam")
    assert morning["card"]["pending_balances"] == [pending]
    command = "Ramesh ka pehle 450 baaki tha" if voice else f"galla resolve balance {pending['id']} 45000"
    resolved = shop.handle(command)
    assert resolved["intent"] == "galla.resolve_balance"
    assert "₹150 jama, ₹300 abhi baaki" in resolved["reply"]["text"]
    assert not resolved["events"] and shop.customers() == []
    done = shop.handle("haan")
    assert done["status"] == "done" and not galla(done)["pending_balances"]
    [ramesh] = shop.customers()
    assert shop.balance(ramesh["id"]) == 30000
    assert shop.handle("galat ho gaya")["state"]["features"]["galla"]["pending_balances"] == [pending]
    assert shop.balance(ramesh["id"]) == 0


@pytest.mark.parametrize("answer", ["pata nahi", "450 baaki tha"])
def test_cancel_first_close_leaves_no_ledger_or_pending_collection(shop, answer):
    other = credit.add_customer(shop.ctx, "Mohan Lal", "मोहन लाल")
    original = credit.record(shop.ctx, other, "credit", 19000, "Purana")
    shop.handle(CLOSE.format(mode="cash"))
    shop.handle(answer)
    cancelled = shop.handle("nahi")
    assert cancelled["status"] == "done"
    assert [row["id"] for row in shop.customers()] == [other]
    assert galla(cancelled)["pending_balances"] == [] and galla(cancelled)["close_today"]["record"] is None
    assert [row["id"] for row in credit.history(shop.ctx, other)] == [original]


def test_a_real_advance_needs_an_explicit_advance_confirmation(shop):
    shop.handle(CLOSE.format(mode="cash"))
    review = shop.handle("100 baaki tha")
    assert "₹50 advance" in review["reply"]["text"]
    assert review["actions"][0]["send"] == "haan, advance"
    assert shop.handle("haan")["status"] == "asked" and shop.customers() == []
    result = shop.handle("haan, advance", pending_id=review["card"]["pending_id"])
    assert result["status"] == "done"
    [ramesh] = shop.customers()
    assert shop.balance(ramesh["id"]) == -5000


@pytest.mark.parametrize("answer", ["450 baaki tha", "abhi pata nahi"])
def test_upi_close_uses_an_existing_receipt_once(shop, answer):
    shop.handle("You received Rs 150 from Ramesh. UPI Ref CLOSEABC123")
    shop.handle(CLOSE.format(mode="upi"))
    shop.handle(answer)
    saved = shop.handle("haan")
    assert saved["status"] == "done"
    assert collection_total(saved, "upi") == 15000
    assert saved["card"]["evidence"]["old_udhaar_paise"] == 15000
    [receipt] = saved["card"]["evidence"]["receipts"]
    assert receipt["reference"] == "CLOSEABC123"
    if answer == "abhi pata nahi":
        [pending] = galla(saved)["pending_balances"]
        shop.handle(f"galla resolve balance {pending['id']} 45000")
        resolved = shop.handle("haan")
        assert resolved["status"] == "done" and collection_total(resolved, "upi") == 15000
