import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    return Shop(Database(":memory:"))


@pytest.mark.parametrize(("spoken", "intent"), [
    ("upi aaj", "upi.today"),
    ("upi kitna aaya", "upi.today"),
    ("aaj ka upi", "upi.today"),
    ("आज का यूपीआई", "upi.today"),
    ("khata Ramesh", "balance_query"),
    ("Ramesh ka khata", "balance_query"),
    ("udhaar Ramesh", "balance_query"),
    ("Ramesh khata dikhao", "balance_query"),
    ("खाता रमेश", "balance_query"),
    ("udhaar kitna", "nav.khata"),
    ("khata total", "nav.khata"),
    ("UPI se", "nav.upi"),
    ("khate mein likho", "unknown"),
])
def test_empty_bill_routes_to_reads_or_fallback(shop, spoken, intent):
    result = shop.handle(spoken)
    assert result["intent"] == intent
    assert "Bill khaali hai" not in result["reply"]["text"]
    assert result["events"] == [] and result["state"]["bill"]["total_paise"] == 0
    if intent == "balance_query":
        assert "Ramesh Kumar" in result["reply"]["text"]
        assert result["reply"]["navigate"] == "khata"


@pytest.mark.parametrize(("spoken", "intent"), [
    ("UPI se", "checkout_paid"),
    ("Ramesh ke khate mein likho", "checkout_udhaar"),
])
def test_an_open_bill_can_still_be_checked_out(shop, spoken, intent):
    shop.handle("ek Maggi")
    result = shop.handle(spoken)
    assert result["intent"] == intent
    assert result["status"] == "asked" and result["events"] == []


def test_inline_items_supply_the_bill_before_review(shop):
    result = shop.handle("Ramesh ko ek kilo cheeni udhaar")
    assert result["intent"] == "checkout_udhaar"
    assert result["state"]["bill"]["total_paise"] == 4400
    assert result["state"]["pending"]["kind"] == "confirm"
