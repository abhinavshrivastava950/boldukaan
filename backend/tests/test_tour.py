import json
from datetime import datetime

import pytest
from fastapi import HTTPException

from app import api, engine
from app.db import Database, IST, iso
from app.engine import Shop


def test_tour_demo_reset_preserves_examples_and_starts_without_todays_bills(monkeypatch):
    evening = datetime(2026, 11, 29, 19, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: evening)
    db = Database(":memory:")
    try:
        shop = Shop(db)
        assert shop.state()["today"]["bills_count"] > 0
        db.run("INSERT INTO shops (id, name, owner, slug, created_at) VALUES (2, 'Other', 'Owner', 'other', ?)",
               (iso(evening),))
        other = Shop(db, 2)
        with pytest.raises(HTTPException) as error:
            api.reset(other, tour=True)
        assert error.value.status_code == 409

        first = api.reset(shop, key="tour-start", tour=True)
        state = json.loads(first.body)
        assert state["today"]["bills_count"] == 0
        assert state["bill"]["items"] == []
        assert state["pending"] is None
        assert any(item["name"] == "Surf" for item in shop.products())
        assert any(row["name"] == "Ramesh Kumar" for row in state["khata"]["customers"])
        assert any(row["name"] == "Sharma Traders" for row in state["features"]["supplier"]["suppliers"])
        assert db.one("SELECT name FROM shops WHERE id = ?", (2,))["name"] == "Other"

        shop.handle("help")
        assert api.reset(shop, key="tour-start", tour=True).body == first.body
        assert shop.state()["activity"][0]["intent"] == "help"
        assert json.loads(api.reset(shop, key="tour-start").body)["today"]["bills_count"] > 0
    finally:
        db.conn.close()
