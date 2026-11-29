import json
from datetime import datetime

import pytest
from fastapi import HTTPException

from app import api, engine, features, seed
from app.db import Database, IST, iso
from app.engine import Shop


def test_tour_demo_reset_preserves_examples_and_starts_without_todays_bills(monkeypatch):
    evening = datetime(2026, 11, 29, 19, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: evening)
    monkeypatch.setattr(features, "now", lambda: evening)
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
    monkeypatch.setattr(engine, "now", lambda: evening)
    monkeypatch.setattr(features, "now", lambda: evening)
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
