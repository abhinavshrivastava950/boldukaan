import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    return Shop(Database(":memory:"))


@pytest.mark.parametrize(("spoken", "intent", "readback"), [
    ("मुझे खाते प्लीज", "nav.khata", "8 khaate"),
    ("actually stock please", "nav.stock", "Stock"),
    ("galla please", "nav.galla", "Galla"),
    ("uh suppliers please", "nav.suppliers", "Suppliers"),
    ("settings वाला page", "nav.settings", "Settings"),
    ("actually bills please", "nav.bills", "Bills"),
    ("स्टॉक वाला screen", "nav.stock", "Stock"),
    ("मुझे आज बस", "sales_today", "bikri"),
    ("बस summary please", "sales_today", "bikri"),
    ("random Maggi kitna xyz", "stock_query", "bacha hai"),
    ("Ramesh ka कितना owe", "balance_query", "Ramesh Kumar"),
    ("anything nowhere", "unknown", "samajh nahi aaya"),
])
def test_messy_read_commands(shop, spoken, intent, readback):
    result = shop.handle(spoken)
    assert result["intent"] == intent
    assert readback.casefold() in result["reply"]["text"].casefold()
    assert result["events"] == [] and result["state"]["bill"]["total_paise"] == 0


def test_messy_credit_or_payment_keeps_the_name_and_amount_until_confirmed(shop):
    customer = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(customer["id"])
    result = shop.handle("ठीक अरे रमेश २००")
    assert result["reply"]["text"] == "Ramesh Kumar ke ₹200: udhaar likhun ya jama?"
    result = shop.handle("paise jama karo")
    assert result["state"]["pending"]["kind"] == "confirm" and result["events"] == []
    assert shop.balance(customer["id"]) == before
    shop.handle("haan")
    assert shop.balance(customer["id"]) == before - 20000


@pytest.mark.parametrize(("spoken", "locale", "answer", "change"), [
    ("Ramesh khe ba sau please", None, "हा हाँ please", 20000),
    ("ಅರೆ ರಮೇಶ್ ಇನ್ನೂರು please", "kn-IN", "ಇಲ್ಲ नहीं please", 0),
    ("अरे रमेश पन्नास please", None, "होय हाँ please", 5000),
])
def test_mixed_language_money_fallback_and_confirmation(shop, spoken, locale, answer, change):
    customer = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(customer["id"])
    choice = shop.handle(spoken, language=locale)
    assert [action["label"] for action in choice["actions"]] == ["Udhaar", "Jama"]
    review = shop.handle(choice["actions"][0]["send"], language=locale)
    assert review["state"]["pending"]["kind"] == "confirm" and review["events"] == []
    assert shop.balance(customer["id"]) == before
    shop.handle(answer, language=locale)
    assert shop.balance(customer["id"]) == before + change


@pytest.mark.parametrize(("spoken", "language"), [
    ("we received 20 bread today", "en-IN"),
    ("we received 20 bread today", "hi-IN"),
    ("we receive 20 bread today", "en-IN"),
    ("got 20 bread today", "en-IN"),
    ("वे रिसीव 20 ब्रेड टुडे", "hi-IN"),
    ("आज 20 ब्रेड आए", "hi-IN"),
    ("आज 20 ब्रेड मिले", "hi-IN"),
])
def test_received_goods_wait_for_confirmation_without_adding_sale_lines(shop, spoken, language):
    bread = next(product for product in shop.products() if product["name"] == "Bread")
    result = shop.handle(spoken, language=language)
    assert result["intent"] == "stock.receive"
    assert "20 packet Bread stock mein jodun?" in result["reply"]["text"]
    assert result["events"] == [] and result["state"]["bill"]["total_paise"] == 0
    assert shop.product(bread["id"])["stock"] == bread["stock"]
    shop.handle("haan", language=language)
    assert shop.product(bread["id"])["stock"] == bread["stock"] + 20


def test_mile_with_a_customer_and_an_amount_remains_a_payment(shop):
    result = shop.handle("सीता से 150 मिले")
    assert result["intent"] == "record_payment"
    assert "Sita Devi" in result["reply"]["text"] and "₹150" in result["reply"]["text"]
    assert result["events"] == [] and result["state"]["pending"]["kind"] == "confirm"


@pytest.mark.parametrize(("spoken", "intent"), [
    ("show UPI inbox", "nav.upi"),
    ("how much UPI today", "upi.today"),
    ("latest UPI", "upi.latest"),
    ("did Ramesh’s 500 come", "upi.claim"),
    ("शो द यूपीआई इनबॉक्स", "nav.upi"),
    ("हाउ मच डिड वे रिसीव वा यूपीआई टुडे", "upi.today"),
    ("व्हाट वास द लास्ट यूपीआई पेमेंट", "upi.latest"),
    ("डिड वे रिसीव आईएस 500 वा यूपीआई", "upi.claim"),
])
def test_upi_queries_leave_an_open_bill_unchanged(shop, spoken, intent):
    before = shop.handle("ek Maggi")["state"]["bill"]
    result = shop.handle(spoken, language="hi-IN")
    assert result["intent"] == intent
    if intent == "nav.upi":
        assert result["reply"]["navigate"] == "upi"
    assert result["state"]["bill"] == before
    assert result["state"]["pending"] is None and result["events"] == []
