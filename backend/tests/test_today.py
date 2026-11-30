from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Request

from app import engine, features
from app.api_context import select_shop
from app.db import Database, IST
from app.engine import Shop
from app.services import sales, shops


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
