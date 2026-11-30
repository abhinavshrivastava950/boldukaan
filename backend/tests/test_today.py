from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Request

from app import engine, features
from app.api_context import select_shop
from app.db import Database, IST
from app.engine import Shop
from app.services import credit, sales, shops


@pytest.fixture
def demo(monkeypatch):
    at = datetime(2026, 11, 29, 17, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: at)
    monkeypatch.setattr(features, "now", lambda: at)
    db = Database(":memory:")
    yield Shop(db), at
    db.conn.close()


def test_fresh_demo_and_empty_shop_have_distinct_today_totals(demo):
    shop, _ = demo
    today = shop.state()["today"]
    assert (today["sales_total_paise"], today["cash_total_paise"], today["upi_total_paise"],
            today["upi_received_paise"], today["bills_count"]) == (126500, 126500, 0, 0, 5)
    empty = Shop(shop.db, shops.create(shop.db, "Empty shop", "Owner")).state()["today"]
    assert (empty["sales_total_paise"], empty["cash_total_paise"], empty["upi_received_paise"],
            empty["bills_count"]) == (0, 0, 0, 0)


def test_today_upi_counts_billed_and_unmatched_receipts_once(demo):
    shop, at = demo
    product = next(row for row in shop.products() if row["name"] == "Maggi")
    shop.handle("You received ₹14. UPI Ref: MATCH14")
    shop.handle("You received ₹30. UPI Ref: OTHER30")
    sales.close(shop.ctx, [(product, 1)], None, [{"mode": "upi", "amount_paise": 1400, "ref": "MATCH14"}], at)
    sales.close(shop.ctx, [(product, 2)], None, [{"mode": "upi", "amount_paise": 2800}], at)
    today = shop.state()["today"]
    assert (today["sales_total_paise"], today["cash_total_paise"]) == (130700, 126500)
    assert (today["upi_total_paise"], today["upi_received_paise"]) == (4200, 7200)
    locked = Shop(shop.db, khata_unlocked=False).state()["today"]
    assert locked["upi_total_paise"] == 4200
    assert "upi_received_paise" not in locked


def test_direct_upi_khata_payment_is_in_home_and_day_readback(demo):
    shop, _ = demo
    sita = next(customer for customer in shop.customers() if customer["name"] == "Sita Devi")
    shop.record_confirmed_payment(sita["id"], 7500, "upi", "Khata payment")
    result = shop.handle("aaj ka hisaab")
    assert result["state"]["today"]["upi_total_paise"] == 0
    assert result["state"]["today"]["upi_received_paise"] == 7500
    assert result["state"]["features"]["upi"]["today"]["received_paise"] == 7500
    assert result["card"]["upi_received_paise"] == 7500
    assert "UPI ₹75" in result["reply"]["text"]


def test_day_readback_uses_saved_close_without_counting_unclassified_upi_as_sales(demo):
    demo_shop, at = demo
    shop = Shop(demo_shop.db, shops.create(demo_shop.db, "Close shop", "Owner"))
    cid = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, cid, "credit", 20000, "Purana udhaar", at=at - timedelta(days=1))
    shop.record_confirmed_payment(cid, 15000, "upi", "Khata payment")
    shop.handle("You received ₹350. UPI Ref: WAIT350")
    proposal = shop.handle("Subah 500 the, ab galle mein 4570 hain")
    assert proposal["card"]["ready"]
    assert shop.handle("haan")["status"] == "done"

    result = shop.handle("aaj ka hisaab")
    assert result["card"]["sales_estimate"]["total_paise"] == 407000
    assert result["card"]["saved_close"]["estimate"]["estimated_paid_sales_paise"] == 407000
    assert result["card"]["upi_received_paise"] == 50000
    text = result["reply"]["text"]
    assert "₹4,070 estimated paid sales" in text and "₹350 UPI ka hisaab baaki" in text
    assert "UPI ₹500" in text and "₹4,420" not in text
    receipt = shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = 'WAIT350'", (shop.shop_id,))
    assert shop.handle(f"UPI classify {receipt['id']} sale")["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"
    revised = shop.handle("aaj ka hisaab")
    assert revised["card"]["saved_close"]["estimate"]["estimated_paid_sales_paise"] == 407000
    assert revised["card"]["saved_close"]["update"]["evidence"]["estimated_paid_sales_paise"] == 442000
    assert revised["state"]["features"]["galla"]["today"]["sales_paise"] == 442000
    assert "₹4,420 estimated paid sales" in revised["reply"]["text"] and "UPI ₹500" in revised["reply"]["text"]


def test_opening_yesterdays_demo_refreshes_only_the_demo_and_only_once(demo, monkeypatch):
    shop, at = demo
    db = shop.db
    new_id = shops.create(db, "Real shop", "Owner")
    request = Request({"type": "http", "app": SimpleNamespace(state=SimpleNamespace(db=db))})
    tomorrow = at + timedelta(days=1)
    monkeypatch.setattr(engine, "now", lambda: tomorrow)
    monkeypatch.setattr(features, "now", lambda: tomorrow)
    historical = db.one("SELECT COUNT(*) FROM bills WHERE shop_id = 1")[0]
    assert select_shop(request, new_id).state()["today"]["bills_count"] == 0
    assert shop.state()["today"]["bills_count"] == 0
    for _ in range(2):
        today = select_shop(request, shop.shop_id).state()["today"]
        assert (today["bills_count"], today["sales_total_paise"], today["cash_total_paise"]) == (5, 126500, 126500)
    assert db.one("SELECT COUNT(*) FROM bills WHERE shop_id = 1")[0] == historical + 5
    assert db.one("SELECT COUNT(*) FROM bills WHERE shop_id = ?", (new_id,))[0] == 0


def test_tour_reset_keeps_the_demo_empty_for_its_day(demo, monkeypatch):
    shop, at = demo
    shop.reset(mode="no_bills")
    shop.refresh_demo_day()
    assert shop.state()["today"]["bills_count"] == 0
    tomorrow = at + timedelta(days=1)
    monkeypatch.setattr(engine, "now", lambda: tomorrow)
    monkeypatch.setattr(features, "now", lambda: tomorrow)
    shop.refresh_demo_day()
    assert shop.state()["today"]["bills_count"] == 5
