from contextlib import closing

from app.db import Database
from app.engine import Shop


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
