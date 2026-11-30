from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features.expenses import record_expense, reverse_expense
from app.services import inventory, sales, shops


AT = datetime(2026, 12, 2, 19, 0, tzinfo=IST)


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: AT)
    db = Database(":memory:")
    instance = Shop(db, shops.create(db, "Profit test shop", "Meena"))
    inventory.add_product(instance.ctx, name="Maggi", name_hi="मैगी", unit="packet", price_paise=1800,
                          opening_stock=20)
    inventory.add_product(instance.ctx, name="Cheeni", name_hi="चीनी", unit="kg", price_paise=4600,
                          opening_stock=20)
    try:
        yield instance
    finally:
        db.conn.close()


def product(shop, name="Maggi"):
    return next(item for item in shop.products() if item["name"] == name)


@pytest.mark.parametrize("phrase", [
    "Maggi ka kharid 12 hai",
    "Maggi 12 mein aata hai",
    "cost of Maggi is 12",
    "set purchase price of Maggi to twelve rupees",
    "मैगी की ख़रीद 12 रुपये है",
])
def test_purchase_price_requires_readback_and_confirmation(shop, phrase):
    item = product(shop)
    review = shop.handle(phrase, "voice")
    assert review["intent"] == "profit.cost" and review["status"] == "asked"
    assert review["card"]["cost_paise"] == 1200
    assert "Maggi" in review["reply"]["text"] and "₹12 per packet" in review["reply"]["text"]
    assert "12 रुपये" in review["reply"]["say"]
    assert product(shop) == item and review["state"]["bill"]["items"] == []
    shop.handle("haan")
    assert product(shop) == dict(item, cost_paise=1200)
    shop.handle("galat ho gaya")
    assert product(shop) == item


@pytest.mark.parametrize("phrase", [
    "cost of Maggi is -12",
    "cost of Maggi is 10 or 12",
    "Maggi 10 or 12 mein aata hai",
    "cost of Maggi is 12 per kg",
    "cost of Unknown Item is 12",
])
def test_invalid_cost_never_changes_bill_or_product(shop, phrase):
    result = shop.handle(phrase, "voice")
    assert result["intent"] == "profit.cost" and result["status"] == "failed"
    assert result["state"]["bill"]["items"] == [] and result["state"]["pending"] is None
    assert product(shop)["cost_paise"] is None


def test_stale_cost_readback_never_overwrites_newer_cost(shop):
    review = shop.handle("cost of Maggi is 12", "voice")
    assert review["status"] == "asked"
    shop.db.run("UPDATE products SET cost_paise = 1000 WHERE id = ?", (product(shop)["id"],))
    assert shop.handle("haan")["status"] == "failed"
    assert product(shop)["cost_paise"] == 1000


@pytest.mark.parametrize("bill", ["bill 144 rupaye", "12 rupaye per packet"])
def test_supplier_bill_cost_is_reviewed_and_undoable(shop, bill):
    first = shop.handle(f"Sharma Traders said 12 Maggi, {bill}, but only 10 came", "voice")
    assert first["intent"] == "supplier.report" and first["status"] == "asked"
    assert product(shop)["cost_paise"] is None
    review = shop.handle("haan")
    assert review["status"] == "asked"
    assert review["card"]["quoted_unit_paise"] == 1200
    assert "Kharid daam ₹12 per packet" in review["reply"]["text"]
    assert product(shop)["cost_paise"] is None
    saved = shop.handle("haan")
    assert saved["status"] == "done" and product(shop)["cost_paise"] == 1200
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert product(shop)["cost_paise"] is None


def test_stock_invoice_rate_is_used_only_after_confirming(shop):
    review = shop.handle("Sharma se 12 Maggi aaye, 12 rupaye per packet", "voice")
    assert review["intent"] == "stock.receive" and review["status"] == "asked"
    assert review["card"]["amount_paise"] == 14400
    assert "Rate ₹12 per packet" in review["reply"]["text"]
    assert product(shop)["cost_paise"] is None and product(shop)["stock"] == 20
    assert shop.handle("haan")["status"] == "done"
    assert (product(shop)["cost_paise"], product(shop)["stock"]) == (1200, 32)


def sell(shop, name, qty, at):
    lines = [(product(shop, name), qty)]
    sales.close(shop.ctx, lines, None, [{"mode": "cash", "amount_paise": sales.total_for(lines)}], at)


def test_profit_uses_only_known_costs_and_subtracts_active_expenses(shop):
    shop.handle("Maggi ka kharid 12 hai", "voice")
    shop.handle("haan")
    sell(shop, "Maggi", 3, AT)
    sell(shop, "Cheeni", 1.5, AT)
    sell(shop, "Maggi", 2, AT - timedelta(days=1))
    sell(shop, "Maggi", 10, AT - timedelta(days=7))
    record_expense(shop.db, shop.shop_id, AT, "transport", 500, "cash")
    reversed_id = record_expense(shop.db, shop.shop_id, AT, "transport", 600, "cash")
    reverse_expense(shop.db, shop.shop_id, reversed_id, AT)
    record_expense(shop.db, shop.shop_id, AT - timedelta(days=1), "safai", 100, "upi")

    for phrase in ("aaj ka munafa kitna", "what is my profit today", "आज का मुनाफ़ा कितना"):
        report = shop.handle(phrase, "voice")
        assert report["intent"] == "stock.profit" and report["status"] == "done"
        assert report["events"] == []
        card = report["card"]
        assert (card["gross_profit_paise"], card["net_profit_paise"], card["expenses_paise"]) == (1800, 1300, 500)
        assert (card["sale_lines"], card["missing_cost_lines"]) == (2, 1)
        assert "1 bikri" in report["reply"]["text"]
        assert "लागत मालूम" in report["reply"]["say"]
    weekly = shop.handle("is hafte ka profit", "voice")["card"]
    assert weekly["period"] == "Is hafte"
    assert (weekly["gross_profit_paise"], weekly["net_profit_paise"]) == (3000, 2400)


def test_return_reverses_the_known_margin_until_undone(shop):
    shop.handle("cost of Maggi is 12", "voice")
    shop.handle("haan")
    sell(shop, "Maggi", 2, AT)
    phrase = "ek Maggi customer ne wapas kiya, 18 rupaye cash wapas do"
    assert shop.handle(phrase, "voice")["intent"] == "returns.return"
    assert shop.handle("haan")["status"] == "done"
    assert shop.handle("aaj ka munafa kitna")["card"]["gross_profit_paise"] == 600
    shop.handle("galat ho gaya")
    assert shop.handle("aaj ka munafa kitna")["card"]["gross_profit_paise"] == 1200
