from contextlib import closing
from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features import close_today, galla, upi_classification
from app.services import credit, inventory, shops


TODAY = datetime(2026, 11, 30, 8, tzinfo=IST)
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def briefing_shop(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: TODAY)
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db, shops.create(db, "Nayi Kirana", "Nayi Owner"))


@pytest.mark.parametrize("utterance", [
    "aaj ka hisaab shuru", "subah ki report", "aaj kya karna hai", "morning briefing",
    "आज का हिसाब शुरू", "सुबह की रिपोर्ट", "आज क्या करना है",
])
def test_briefing_aliases_on_a_fresh_shop(briefing_shop, utterance):
    reply = briefing_shop.handle(utterance, source="voice")
    assert reply["status"] == "done"
    assert reply["card"] == {
        "type": "briefing.morning", "overdue_dues": [], "low_stock": [],
        "unclassified_upi": {"count": 0, "amount_paise": 0},
        "yesterday_close": {"date": YESTERDAY.date().isoformat(), "status": "missing",
                            "estimated_paid_sales_paise": None, "difference_paise": None},
    }
    assert "कल का हिसाब दर्ज नहीं है" in reply["reply"]["say"]
    assert reply["state"]["pending"] is None and not reply["events"]


def test_briefing_reports_oldest_unpaid_age_and_leaves_the_pending_review_untouched(briefing_shop, monkeypatch):
    shop = briefing_shop
    asha = credit.add_customer(shop.ctx, "Asha", "आशा")
    ravi = credit.add_customer(shop.ctx, "Ravi", "रवि")
    credit.record(shop.ctx, asha, "credit", 10000, "Oldest", at=TODAY - timedelta(days=80))
    credit.record(shop.ctx, asha, "credit", 16000, "Older", at=TODAY - timedelta(days=40))
    credit.record(shop.ctx, asha, "payment", 11000, "Paid", at=YESTERDAY)
    credit.record(shop.ctx, ravi, "credit", 9000, "Recent", at=TODAY - timedelta(days=30))
    inventory.add_product(shop.ctx, name="Chawal", name_hi="चावल", unit="kg",
                          price_paise=6000, reorder_level=5, opening_stock=2)
    inventory.add_product(shop.ctx, name="Aloo", name_hi="आलू", unit="kg",
                          price_paise=3500, reorder_level=5, opening_stock=9)

    monkeypatch.setattr(features, "now", lambda: YESTERDAY)
    shop.handle("You received ₹125.00. UPI Ref: BRIEF125", source="share")
    classified = shop.handle("You received ₹63.00. UPI Ref: BRIEF063", source="share")
    inbox_id = classified["state"]["features"]["upi"]["inbox"][0]["id"]
    upi_classification.append_classification(shop.ctx, inbox_id, 6300, 0)
    galla.register_cash(shop.db, shop.shop_id, YESTERDAY, "opening", 50000)
    galla.register_cash(shop.db, shop.shop_id, YESTERDAY, "count", 75000)
    day = YESTERDAY.date().isoformat()
    close_today.append_close(shop.db, shop.shop_id, YESTERDAY, day, "close",
                             galla.close_evidence(shop.ctx, day, YESTERDAY))
    monkeypatch.setattr(features, "now", lambda: TODAY)

    shop.handle("galle mein 500 se shuru", source="voice")
    before = shop.state()
    result = shop.handle("subah ki report", source="voice")
    card = result["card"]
    assert {key: value for key, value in result["state"].items() if key != "activity"} == {
        key: value for key, value in before.items() if key != "activity"
    }
    assert not result["events"]
    assert [(due["name"], due["balance_paise"], due["age_days"]) for due in card["overdue_dues"]] == [
        ("Asha", 15000, 40),
    ]
    assert [product["name"] for product in card["low_stock"]] == ["Chawal"]
    assert card["unclassified_upi"] == {"count": 1, "amount_paise": 12500}
    assert card["yesterday_close"] == {
        "date": day, "status": "saved", "estimated_paid_sales_paise": 20300, "difference_paise": 14000,
    }
    assert "आशा" in result["reply"]["say"] and "40 दिन" in result["reply"]["say"]
    assert "125 रुपये" in result["reply"]["say"]
    assert shop.handle("haan")["card"]["type"] == "galla.drawer"


def test_briefing_obeys_the_khata_lock(briefing_shop):
    shop = briefing_shop
    cid = credit.add_customer(shop.ctx, "Asha", "आशा")
    credit.record(shop.ctx, cid, "credit", 10000, "Old", at=TODAY - timedelta(days=80))
    locked = Shop(shop.db, shop.shop_id, khata_unlocked=False)
    result = locked.handle("subah ki report", source="voice")
    assert result["status"] == "failed"
    assert (result.get("card") or {}).get("type") != "briefing.morning"
    assert "Asha" not in result["reply"]["text"] and "आशा" not in result["reply"]["say"]
