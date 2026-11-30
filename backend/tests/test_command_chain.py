import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


def test_chained_navigation_balance_and_reminder_uses_the_named_account(shop):
    text = "khata kholo, Ramesh ka hisaab dikhao, reminder bhejo"
    result = shop.handle(text, source="flow", request_id="chain-1")
    assert result["status"] == "done" and result["intent"] == "command_chain"
    assert result["reply"]["navigate"] == "khata"
    assert "baaki" in result["reply"]["text"]
    assert "Ramesh Kumar ke liye" in result["reply"]["text"]
    assert result["link"]["url"].startswith("https://wa.me/")
    assert shop.handle(text, source="flow", request_id="chain-1") == result


def test_command_chain_uses_the_picked_language_for_raw_joiners(shop):
    result = shop.handle("khata kholo ar Ramesh ka hisaab dikhao ar reminder bhejo",
                         source="flow", language="mwr-IN")
    assert result["status"] == "done" and result["intent"] == "command_chain"
    assert result["reply"]["navigate"] == "khata"
    assert "Ramesh Kumar ke liye" in result["reply"]["text"]
    assert result["link"]["url"].startswith("https://wa.me/")


def test_chain_stops_at_readback_and_requires_a_separate_confirmation(shop):
    customer_id = shop.customers()[0]["id"]
    before = shop.balance(customer_id)
    result = shop.handle("khata kholo, Ramesh ko 150 udhaar likho, haan")
    assert result["status"] == "asked"
    assert result["reply"]["navigate"] == "khata"
    assert "Ramesh Kumar ke khaate mein" in result["reply"]["text"]
    assert result["state"]["pending"]["kind"] == "confirm"
    assert result["events"] == []
    assert shop.balance(customer_id) == before
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer_id) == before + 15000


def test_chain_preserves_open_reviews_and_stops_after_ambiguous_name(shop):
    result = shop.handle("khata kholo, Sunil ka hisaab dikhao, reminder bhejo")
    assert result["state"]["pending"]["kind"] == "choose"
    assert result["status"] == "asked"
    assert result["link"] is None
    expected = result["state"]["pending"]
    result = shop.handle("counter kholo, pehla wala")
    assert result["reply"]["navigate"] == "counter"
    assert result["state"]["pending"] == expected


def test_chain_keeps_navigation_when_pin_blocks_private_step(shop):
    locked = Shop(shop.db, khata_unlocked=False)
    result = locked.handle("khata kholo, Ramesh ka hisaab dikhao, reminder bhejo")
    assert result["status"] == "failed"
    assert result["reply"]["navigate"] == "khata"
    assert "PIN" in result["reply"]["text"]
    assert "Ramesh" not in result["reply"]["text"]
    assert not result["events"] and result["link"] is None


def test_undo_availability_tracks_the_confirmed_write_and_replay(shop):
    assert shop.handle("Ramesh ko 200 udhaar likho")["undo_available"] is False
    written = shop.handle("haan", request_id="credit")
    assert written["undo_available"] is True
    assert shop.handle("Ramesh ka hisaab dikhao")["undo_available"] is False
    assert shop.handle("haan", request_id="credit")["undo_available"] is True
    assert shop.handle("ek Maggi")["undo_available"] is True
    assert shop.handle("haan", request_id="credit")["undo_available"] is False
    assert shop.handle("galat ho gaya")["undo_available"] is False
    assert shop.handle("haan", request_id="credit")["undo_available"] is True


def test_undo_availability_marks_writing_chains_and_respects_an_open_question(shop):
    chain = shop.handle("counter kholo, ek Maggi")
    assert chain["intent"] == "command_chain"
    assert chain["undo_available"] is True
    preview = shop.handle("khata kholo, Ramesh ko 200 udhaar likho")
    assert preview["intent"] == "command_chain"
    assert preview["undo_available"] is False
    assert shop.handle("Sita ko 75 udhaar likho")["undo_available"] is False
    saved = shop.handle("haan")
    assert saved["events"][0]["type"] == "credit_written"
    assert saved["state"]["pending"]["kind"] == "confirm"
    assert saved["undo_available"] is False  # Undo currently dismisses the resumed question.
