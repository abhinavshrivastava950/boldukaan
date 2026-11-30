from contextlib import closing
from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features import close_today, galla, supplier
from app.services import credit, shops


YESTERDAY = datetime(2026, 11, 30, 19, tzinfo=IST)
MORNING = YESTERDAY + timedelta(hours=14)


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: YESTERDAY)
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db, shops.create(db, "Morning test", "Owner"))


def approve(shop, reply):
    assert reply["status"] == "asked", reply
    new_reply = shop.handle("haan", pending_id=reply["actions"][0].get("pending_id"))
    assert new_reply["status"] == "done", new_reply
    return new_reply


def receive(shop, amount, reference):
    assert shop.handle(f"You received ₹{amount}. UPI Ref: {reference}")["status"] == "done"
    return shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = ?",
                       (shop.shop_id, reference))["id"]


def close(shop):
    review = shop.handle("Subah 500 the, doodh wale ko 260 diye, "
                         "Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain")
    return approve(shop, review)["card"]


def report_supplier(shop, request_id, name):
    event, _ = supplier.save_report(shop.ctx, request_id, supplier_name=name, item="Surf",
                                    unit="packet", promised_qty=12, received_qty=10)
    return event["issue_id"]


def followup(shop):
    return shop.state()["features"].get("morning_followup")


def test_next_morning_links_yesterdays_unclassified_receipt_to_a_dated_correction(shop, monkeypatch):
    ramesh = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, ramesh, "credit", 50000, "Purana udhaar", at=YESTERDAY - timedelta(days=1))
    known = receive(shop, 350, "MORN350X")
    approve(shop, shop.handle(f"UPI classify {known} sale"))
    waiting = receive(shop, 150, "MORN150X")
    saved = close(shop)
    assert saved["evidence"]["estimated_paid_sales_paise"] == 416000
    assert followup(shop) is None

    monkeypatch.setattr(features, "now", lambda: MORNING)
    receive(shop, 90, "MORN090X")
    for command in ("kal ka baaki kaam", "pending kya hai", "what is pending from yesterday", "कल का बाकी काम"):
        result = shop.handle(command)
        assert result["card"]["type"] == "morning_followup.yesterday"
        assert result["card"] == {**followup(shop), "pending_balances": []}
        assert [row["id"] for row in result["card"]["receipts"]] == [waiting]

    shop.handle(f"UPI classify {waiting} split 3000 12000")
    approve(shop, shop.handle("Ramesh Kumar"))
    resolved = followup(shop)
    assert resolved["receipts"] == []
    assert (resolved["before_paise"], resolved["after_paise"]) == (416000, 419000)
    assert resolved["close_update_available"]
    assert "₹4,160 → ₹4,190" in shop.handle("kal ka baaki kaam")["reply"]["text"]

    corrected = approve(shop, shop.handle("kal ka close update karo"))["card"]
    assert corrected["business_date"] == saved["business_date"]
    history = close_today.close_history(shop.db, shop.shop_id, corrected["id"])
    assert [row["kind"] for row in history][-2:] == ["close", "correction"]
    assert corrected["original"]["evidence"] == saved["evidence"]
    assert followup(shop)["before_paise"] == 416000
    assert followup(shop)["after_paise"] == 419000
    assert not followup(shop)["close_update_available"]


def test_supplier_card_prepares_draft_and_records_only_the_selected_replacement(shop, monkeypatch):
    ramesh = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, ramesh, "credit", 50000, "Purana udhaar", at=YESTERDAY)
    issue = report_supplier(shop, "prior", "Sharma Trading")
    close(shop)

    monkeypatch.setattr(features, "now", lambda: MORNING)
    today_issue = report_supplier(shop, "current", "Gupta Trading")
    assert [row["id"] for row in followup(shop)["supplier_issues"]] == [issue]
    assert "Sharma Trading se 2 packet Surf baaki" in shop.handle("pending kya hai")["reply"]["text"]
    assert shop.handle(f"yesterday supplier remind {issue}")["link"]["url"].startswith("https://wa.me/")
    assert supplier.get_issue(shop.ctx, issue)["status"] == "open"

    assert shop.handle(f"yesterday supplier received {today_issue}")["status"] == "done"
    assert supplier.get_issue(shop.ctx, today_issue)["status"] == "open"
    replacement = shop.handle(f"yesterday supplier received {issue}")
    assert "2 packet aur mila" in replacement["reply"]["text"]
    assert supplier.get_issue(shop.ctx, issue)["pending_qty"] == 2
    approve(shop, replacement)
    assert supplier.get_issue(shop.ctx, issue)["status"] == "resolved"
    assert followup(shop)["supplier_issues"] == []
    assert followup(shop)["before_paise"] == followup(shop)["after_paise"]


def test_missing_close_is_a_safe_read_and_shop_scoped(shop, monkeypatch):
    receive(shop, 150, "MORN150X")
    monkeypatch.setattr(features, "now", lambda: MORNING)
    other = Shop(shop.db, shops.create(shop.db, "Other shop", "Other owner"))
    for current in (shop, other):
        assert followup(current) is None
        assert current.handle("pending kya hai")["reply"]["text"] == "Kal ka close abhi darj nahi hai."


def test_voice_followup_reads_yesterdays_collection_balances_from_galla(shop, monkeypatch):
    ramesh = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, ramesh, "credit", 50000, "Purana udhaar", at=YESTERDAY)
    saved = close(shop)
    monkeypatch.setattr(features, "now", lambda: MORNING)
    row = {
        "id": 51, "customer_id": ramesh, "customer_name": "Ramesh Kumar", "collected_paise": 15000,
        "close_date": saved["business_date"], "close_id": saved["id"], "method": "cash",
        "created_at": saved["created_at"], "resolved_at": None, "opening_paise": None,
    }
    today = {**row, "id": 52, "close_date": MORNING.date().isoformat()}
    waiting = [row, today]
    existing_state = galla.FEATURE.state
    monkeypatch.setattr(galla.FEATURE, "state", lambda ctx: {
        **existing_state(ctx), "pending_balances": waiting,
    })
    reply = shop.handle("what is pending from yesterday")
    assert reply["card"]["pending_balances"] == [row]
    assert "Ramesh Kumar ne ₹150 jama kiye" in reply["reply"]["text"]
    waiting.remove(row)
    assert shop.handle("pending kya hai")["card"]["pending_balances"] == []
