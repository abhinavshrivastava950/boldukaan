import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


@pytest.mark.parametrize("phrase", [
    "खाते का हिसाब दिखाएं",
    "khaate ka hisaab dikhaiye",
    "khaate ka hisaab",
    "खाते का हिसाब बताओ",
])
def test_account_overview_opens_khata_and_speaks_the_top_two_dues(shop, phrase):
    before = shop.state()
    result = shop.handle(phrase, source="stt", language="hi-IN")
    assert result["intent"] == "nav.khata"
    assert result["reply"]["navigate"] == "khata"
    assert "Kul ₹2,398 baaki. 8 khaate, 6 mein baaki." in result["reply"]["text"]
    assert "Sunil Sharma ₹800 aur Mohan Lal ₹643" in result["reply"]["text"]
    assert "सुनील शर्मा" in result["reply"]["say"] and "मोहन लाल" in result["reply"]["say"]
    assert "Ramesh" not in result["reply"]["text"]
    assert result["state"]["bill"] == before["bill"]


@pytest.mark.parametrize("phrase", ["Ramesh ka khata dikhao", "रमेश का हिसाब दिखाओ", "Ramesh ka khata kholo"])
def test_named_account_query_opens_the_statement(shop, phrase):
    owner = next(customer for customer in shop.customers() if customer["name"] == "Ramesh Kumar")
    result = shop.handle(phrase, source="stt", language="hi-IN")
    assert result["intent"] == "balance_query"
    assert result["reply"]["navigate"] == "khata"
    assert result["highlight"] == {"type": "customer", "id": owner["id"]}
    assert "Ramesh Kumar ka ₹450 baaki hai." in result["reply"]["text"]
    assert result["events"] == []


@pytest.mark.parametrize("phrase", ["बिल दिखाओ", "bill dikhao", "aaj ke bill"])
def test_bare_bill_display_phrases_open_bill_history(shop, phrase):
    original = shop.state()["bills"]
    result = shop.handle(phrase, source="stt", language="hi-IN")
    assert result["intent"] == "nav.bills" and result["reply"]["navigate"] == "bills"
    assert result["state"]["bills"] == original


@pytest.mark.parametrize("phrase", [
    "ek Maggi dikhao", "ek Maggi dikhaiye", "ek Maggi dikhayein", "एक मैगी दिखाओ",
    "एक मैगी दिखाएं", "एक मैगी दिखाइए", "ek Maggi kholo", "एक मैगी खोलो", "ek Maggi batao",
    "cash ka dibba dikhao", "20 rupaye ka tel dikhao",
])
def test_unknown_show_request_clarifies_without_adding_an_item_or_starting_checkout(shop, phrase):
    before = shop.handle("ek Surf")["state"]["bill"]
    result = shop.handle(phrase, source="stt", language="hi-IN")
    assert result["intent"] == "show_unknown"
    assert result["reply"]["text"] == "Kya dikhaun? Khata, stock, galla, UPI ya bills?"
    assert result["state"]["bill"] == before and result["state"]["pending"] is None
    assert result["events"] == []


@pytest.mark.parametrize("phrase", [
    "60 second ka demo dikhao",
    "60 seconds ka demo dikhaiye",
    "सेकेंड्स का डेमो दिखाएं",
    "डेमो दिखाओ",
    "डेमो दिखाइए",
    "demo dikhao",
    "demo chalao",
    "demo shuru karo",
    "show the demo",
    "tour",
])
def test_demo_voice_aliases_return_the_tour_intent(shop, phrase):
    result = shop.handle(phrase, source="stt", language="hi-IN")
    assert result["intent"] == "nav.tour" and result["reply"]["navigate"] == "tour"
    assert result["reply"]["text"] == "Demo shuru kar raha hoon."
    assert result["state"]["pending"] is None and result["events"] == []


def test_unknown_reply_does_not_resume_after_navigation(shop):
    result = shop.handle("anpehchani baat")
    assert "samajh nahi aaya" in result["reply"]["text"]
    assert result["state"]["pending"]["kind"] == "fallback"
    result = shop.handle("डेमो दिखाइए")
    assert result["intent"] == "nav.tour"
    assert result["reply"]["text"] == "Demo shuru kar raha hoon."
    assert result["state"]["pending"] is None
    assert shop.db.get_kv("pending_stack", []) == []


def test_locked_navigation_and_replay_do_not_reveal_account_summary(shop):
    command = "khaate ka hisaab dikhaiye"
    shop.handle(command, request_id="spoken-overview")
    shop.handle("khata kholo, stock kholo", request_id="spoken-overview-chain")
    locked = Shop(shop.db, khata_unlocked=False)
    for replay in (None, "spoken-overview", "spoken-overview-chain"):
        result = locked.handle(command, request_id=replay)
        assert "Sunil Sharma" not in result["reply"]["text"]
        assert "₹2,398" not in result["reply"]["text"]
    assert locked.handle(command)["reply"]["navigate"] == "khata"
