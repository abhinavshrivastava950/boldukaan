import json
from datetime import datetime

import pytest
from fastapi import HTTPException

from app import api, engine, seed
from app.db import Database, IST, iso
from app.engine import Shop


def _freeze_clock(monkeypatch, moment):
    """Pin every app module's now() to one moment, so the test does not depend on the real date."""
    import sys
    from app import db as db_module

    original = db_module.now
    for name, module in list(sys.modules.items()):
        if (name == "app" or name.startswith("app.")) and getattr(module, "now", None) is original:
            monkeypatch.setattr(module, "now", lambda: moment)


def test_tour_demo_reset_preserves_examples_and_starts_without_todays_bills(monkeypatch):
    evening = datetime(2026, 11, 29, 19, tzinfo=IST)
    _freeze_clock(monkeypatch, evening)
    db = Database(":memory:")
    try:
        shop = Shop(db)
        assert shop.state()["today"]["bills_count"] > 0
        db.run("INSERT INTO shops (id, name, owner, slug, created_at) VALUES (2, 'Other', 'Owner', 'other', ?)",
               (iso(evening),))
        other = Shop(db, 2)
        with pytest.raises(HTTPException) as error:
            api.reset(other, mode="no_bills")
        assert error.value.status_code == 409

        first = api.reset(shop, key="tour-start", mode="no_bills")
        state = json.loads(first.body)
        assert state["today"]["bills_count"] == 0
        assert state["bill"]["items"] == []
        assert state["pending"] is None
        assert any(item["name"] == "Surf" for item in shop.products())
        assert any(row["name"] == "Ramesh Kumar" for row in state["khata"]["customers"])
        assert any(row["name"] == "Sharma Traders" for row in state["features"]["supplier"]["suppliers"])
        assert state["features"]["galla"]["lines"]["opening"]["entries"] == []
        assert state["features"]["galla"]["lines"]["payouts"]["entries"] == []
        assert state["features"]["expenses"]["entries"] == []
        assert db.one("SELECT name FROM shops WHERE id = ?", (2,))["name"] == "Other"

        shop.handle("help")
        assert api.reset(shop, key="tour-start", mode="no_bills").body == first.body
        assert shop.state()["activity"][0]["intent"] == "help"
        state = json.loads(api.reset(shop, key="tour-start").body)
        assert state["today"]["bills_count"] == len(seed.TODAY_CASH)
    finally:
        db.conn.close()


def test_default_reset_reseeds_the_same_demo_sales(monkeypatch):
    evening = datetime(2026, 11, 29, 19, tzinfo=IST)
    _freeze_clock(monkeypatch, evening)
    db = Database(":memory:")
    try:
        shop = Shop(db)
        baseline = shop.state()["today"]
        assert baseline["bills_count"] == len(seed.TODAY_CASH)
        shop.reset(mode="no_bills")
        assert shop.state()["today"]["bills_count"] == 0
        assert json.loads(api.reset(shop, mode="default").body)["today"] == baseline
    finally:
        db.conn.close()
