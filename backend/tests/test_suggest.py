import pytest

from app import suggest
from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


def test_similar_unknown_yields_three_explicit_choices_without_doing_anything(shop):
    before = shop.state()
    result = shop.handle("stok dikhav")
    assert result["intent"] == "unknown"
    assert result["reply"]["text"] == "Shayad aap ye keh rahe the:"
    assert len(result["actions"]) == 3
    assert result["actions"][0] == {"label": "stock dikhao", "send": "stock dikhao"}
    assert result["events"] == []
    assert result["state"]["bill"] == before["bill"]
    assert shop.handle("haan")["state"]["pending"]["kind"] == "suggestion"
    assert shop.state()["bill"] == before["bill"]


def test_devanagari_and_roman_rank_the_same_commands():
    assert suggest.closest("स्टोक दिखाव") == suggest.closest("stok dikhav")
    assert suggest.closest("स्टोक दिखाव")[0] == "stock dikhao"


def test_explicit_ordinal_or_option_text_dispatches_normally(shop):
    for choice in ("pehla", "दूसरा", "teesra", "stock dikhao"):
        shop.handle("stok dikhav")
        result = shop.handle(choice)
        assert result["intent"] == "nav.stock"
        assert result["reply"]["navigate"] == "stock"
        assert result["state"]["pending"] is None
        assert result["events"] == []


def test_unrelated_text_keeps_the_existing_unknown_reply(shop):
    result = shop.handle("zzzx qqqw vvvj zzzq")
    assert "samajh nahi aaya" in result["reply"]["text"]
    assert result["state"]["pending"]["kind"] == "fallback"
