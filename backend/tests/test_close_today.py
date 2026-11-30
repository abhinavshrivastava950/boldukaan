from contextlib import closing
from datetime import datetime, timedelta

import pytest

from app.db import Database, IST
from app.engine import Shop
from app.features import close_today, galla
from app.services import shops


NOW = datetime(2026, 11, 30, 19, tzinfo=IST)


@pytest.fixture
def shop():
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db, shops.create(db, "Close test", "Demo owner"))


def test_close_draft_and_next_day_correction_preserve_original_evidence(shop):
    db, shop_id = shop.db, shop.shop_id
    day = NOW.date().isoformat()
    tomorrow = NOW + timedelta(days=1)
    draft = close_today.append_close(db, shop_id, NOW, day, "draft", {"missing": ["opening"]})
    original = {"paid_sales_paise": 416000, "unassigned_paise": 15000}
    close_id = close_today.append_close(db, shop_id, NOW, day, "close", original, previous=draft)
    revised = {"paid_sales_paise": 431000, "unassigned_paise": 0}
    revision = close_today.append_close(db, shop_id, tomorrow, day, "correction", revised, previous=close_id)

    history = close_today.close_history(db, shop_id, revision)
    assert [row["kind"] for row in history] == ["draft", "close", "correction"]
    assert [row["evidence"] for row in history] == [{"missing": ["opening"]}, original, revised]
    assert close_today.latest_close(db, shop_id, day)["id"] == revision
    assert close_today.latest_close(db, shop_id, tomorrow.date().isoformat()) is None
    assert close_today.close_history(db, shop_id + 1, revision) == []
    with pytest.raises(ValueError, match="after review"):
        close_today.append_close(db, shop_id, tomorrow, day, "correction", revised, previous=close_id)
    close_today.append_close(db, shop_id, tomorrow, day, "reversal", {}, previous=revision)
    assert close_today.latest_close(db, shop_id, day) is None
    assert close_today.close_history(db, shop_id, close_id)[1]["evidence"] == original


def test_owner_cash_and_supplier_refund_enter_drawer_without_becoming_sales(shop):
    db, shop_id = shop.db, shop.shop_id
    galla.register_cash(db, shop_id, NOW, "opening", 50000)
    owner = close_today.add_cash(db, shop_id, NOW, "owner_cash", 30000, "Owner top-up")
    refund = close_today.add_cash(db, shop_id, NOW, "supplier_refund", 5000, "Cash refund")
    with pytest.raises(ValueError, match="Invalid cash"):
        close_today.add_cash(db, shop_id, NOW, "owner_cash", -1)
    galla.register_cash(db, shop_id, NOW, "count", 185000)
    report = galla.drawer_report(db, shop_id, NOW)
    estimate = galla.sales_estimate(db, shop_id, NOW, drawer=report)
    assert report["expected_paise"] == 85000
    assert estimate["cash_paise"] == 100000
    assert estimate["lines"]["owner_cash"]["entries"][0]["id"] == owner
    assert estimate["lines"]["supplier_refund"]["entries"][0]["id"] == refund
    assert close_today.reverse_added_cash(db, shop_id, owner, NOW)
    assert close_today.reverse_added_cash(db, shop_id, owner, NOW) is None
    assert galla.drawer_report(db, shop_id, NOW)["expected_paise"] == 55000
    assert galla.sales_estimate(db, shop_id, NOW)["cash_paise"] == 100000
