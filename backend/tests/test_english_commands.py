import pytest

from app.db import Database
from app.engine import Shop
from app.services import inventory


@pytest.fixture
def shop():
    db = Database(":memory:")
    try:
        yield Shop(db)
    finally:
        db.conn.close()


@pytest.mark.parametrize(("answer", "intent", "due"), [
    ("yes", "confirm", 65000), ("yeah", "confirm", 65000),
    ("okay", "confirm", 65000), ("no", "deny", 45000),
])
def test_english_answers_apply_or_decline_credit(shop, answer, intent, due):
    customer = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    original = shop.handle("Ramesh ko 200 udhaar likho")
    assert original["status"] == "asked"
    result = shop.handle(answer, source="voice", language="en-IN")
    assert (result["intent"], result["status"]) == (intent, "done")
    assert shop.balance(customer["id"]) == due
    assert result["state"]["pending"] is None


@pytest.mark.parametrize(("item", "readback"), [
    ("tea", "Chai Patti"), ("ghee", "¼ litre Ghee"),
])
def test_ambiguous_speech_asks_before_billing_either_ingredient(shop, item, readback):
    prompt = shop.handle("add a quarter kilo of tea", source="voice", language="en-IN")
    assert prompt["status"] == "asked"
    assert {action["send"] for action in prompt["actions"]} == {"tea", "ghee"}
    assert not prompt["state"]["bill"]["items"]
    declined_choice = shop.handle("yes", source="voice", language="en-IN")
    assert declined_choice["status"] == "asked"
    assert not declined_choice["state"]["bill"]["items"]
    chosen = shop.handle(item, source="voice", language="en-IN")
    assert chosen["status"] == "done"
    assert readback in chosen["reply"]["text"]
    assert len(chosen["state"]["bill"]["items"]) == 1


def test_typed_tea_remains_tea(shop):
    result = shop.handle("add a quarter kilo of tea", source="text", language="en-IN")
    assert result["status"] == "done"
    assert "Chai Patti" in result["reply"]["text"]


def test_literal_monkey_product_is_not_reinterpreted_as_maggi(shop):
    inventory.add_product(shop.ctx, name="Monkey", name_hi="Monkey", unit="piece", price_paise=100,
                          opening_stock=20)
    result = shop.handle("monkey is out of stock", source="voice", language="en-IN")
    assert result["card"]["item"] == "Monkey"
    assert result["card"]["qty"] == 0


def test_english_receipt_question_does_not_trigger_stock_in(shop):
    result = shop.handle("did we receive 500 rupees via UPI", source="voice", language="en-IN")
    assert result["intent"] == "upi.claim"
    assert not result["events"]


def test_english_open_inbox_does_not_steal_the_bare_inbox_report(shop):
    assert shop.handle("show the UPI inbox")["reply"]["navigate"] == "upi"
    assert shop.handle("UPI inbox")["intent"] == "upi.inbox"


def test_english_write_off_without_rupees_still_reads_back_amount(shop):
    result = shop.handle("write off 50 for Ramesh", source="text")
    assert result["intent"] == "insights.write_off"
    assert result["status"] == "asked"
    assert "Ramesh Kumar" in result["reply"]["text"] and "₹50" in result["reply"]["text"]
