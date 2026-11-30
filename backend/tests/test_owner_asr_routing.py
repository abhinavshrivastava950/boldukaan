from contextlib import closing

import pytest

from app.db import Database
from app.engine import Shop
from app.services import credit


def test_capture_before_upi_offers_the_head_amount_first():
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        result = shop.handle("सीता पेड़ 10022 यूपीआई", source="stt", language="hi-IN")
        assert result["intent"] == "record_payment" and result["events"] == []
        assert [option["label"] for option in result["actions"]] == ["₹100", "₹10,022", "₹122"]
        quote = shop.handle(result["actions"][0]["send"])
        assert "₹100" in quote["reply"]["text"] and quote["events"] == []
        assert shop.handle("haan")["events"][0]["amount_paise"] == 10000


def test_vendor_capture_reaches_supplier_shortfall_without_a_khata_payment():
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        result = shop.handle("शर्मा वाले ने 10 सब दिए 12 बोलेगा", source="stt", language="hi-IN")
        assert result["intent"] == "supplier.report" and result["events"] == []
        card = result["card"]
        assert (card["supplier_name"], card["item"], card["unit"]) == ("Sharma Traders", "Surf", "packet")
        assert (card["promised_qty"], card["received_qty"], card["pending_qty"]) == (12, 10, 2)


def test_captured_demo_spelling_includes_the_duration():
    db = Database(":memory:")
    with closing(db.conn):
        result = Shop(db).handle("60 सेकंड्स का डेमो दिखाइए", source="stt", language="hi-IN")
        assert result["intent"] == "nav.tour" and result["reply"]["navigate"] == "tour"


@pytest.mark.parametrize("text, expected", [
    ("ಒಂದು ಕಿಲೋ ಹಾಡು ಪ್ಲೀಸ್", ("Doodh", 2, "packet")),
    ("ಅರ್ಧ ಕಿಲೋ ಸಕ್ರೆ ಆ್ಯಡ್ ಮಾಡಿ", ("Cheeni", 0.5, "kg")),
    ("ಎರಡು ಕಿಲೋ ಅಕ್ಕಿ ಆಡ್ ಮಾಡಿ", ("Chawal", 2, "kg")),
])
def test_kannada_grocery_context_resolves_items(text, expected):
    db = Database(":memory:")
    with closing(db.conn):
        result = Shop(db).handle(text, "voice", language="kn-IN")
        assert result["intent"] == "add_items"
        assert [(item["name"], item["qty"], item["unit"]) for item in result["state"]["bill"]["items"]] == [expected]


@pytest.mark.parametrize("text, intent", [
    ("ಒಂದು ಹಾಡು ಪ್ಲೀಸ್", "add_items"),
    ("ಸ್ಟಾಕ್ ಎಂದು", "nav.stock"),
    ("ಮೋಹನ್ ಗೆ 200 ಮ್ಯಾಗಿ", "add_items"),
])
def test_kannada_does_not_invent_missing_details(text, intent):
    db = Database(":memory:")
    with closing(db.conn):
        result = Shop(db).handle(text, "voice", language="kn-IN")
        assert result["intent"] == intent
        assert all(item["name"] != "Doodh" for item in result["state"]["bill"]["items"])
        assert result["events"] == []


def test_marathi_credit_prefers_an_existing_exact_customer():
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        sitara = credit.add_customer(shop.ctx, "Sitara Shah", "सितारा शाह")
        result = shop.handle("सितारा 50 रुपीस खाते मे लिखो", "voice", language="mr-IN")
        assert result["intent"] == "credit_amount" and result["events"] == []
        assert shop._pending()["action"]["customer_id"] == sitara


def test_sindhi_payment_preserves_an_existing_khan_surname():
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        imran = credit.add_customer(shop.ctx, "Imran Khan", "इमरान खान")
        result = shop.handle("इमरान खान 150 आया ऐड करो", "voice", language="hi-IN")
        assert result["intent"] == "record_payment" and result["events"] == []
        action = shop._pending()["action"]
        assert (action["customer_id"], action["amount_paise"], action["pay_mode"]) == (imran, 15000, "cash")
