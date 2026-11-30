from contextlib import closing
from datetime import datetime

from app import engine, features
from app.db import Database, IST
from app.engine import Shop
from app.services import shops


def test_real_shop_story(monkeypatch):
    evening = datetime(2026, 11, 30, 19, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: evening)
    monkeypatch.setattr(features, "now", lambda: evening)
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db, shops.create(db, "Nayi Kirana", "Demo Owner"))
        play_real_shop_day(shop)


def play_real_shop_day(shop):
    def say(phrase, text, *, status="done", card=None, language=None, source="voice"):
        reply = shop.handle(phrase, source=source, language=language)
        assert reply["status"] == status, (phrase, reply["reply"]["text"])
        assert text.casefold() in reply["reply"]["text"].casefold(), (phrase, reply["reply"]["text"])
        assert reply["reply"]["say"]
        if card:
            assert reply["card"]["type"] == card, phrase
        return reply

    state = shop.state()
    assert not state["shop"]["is_demo"]
    assert shop.products() == shop.customers() == []
    assert state["bill"]["items"] == [] and state["today"]["bills_count"] == 0
    assert state["features"]["supplier"]["suppliers"] == []
    assert state["features"]["upi"]["inbox"] == []
    assert state["features"]["galla"]["lines"]["opening"]["entries"] == []

    opening = say("galle mein 500 se shuru", "₹500", status="asked")
    assert opening["state"]["features"]["galla"]["lines"]["opening"]["entries"] == []
    say("haan", "Galle mein", card="galla.drawer")

    # A polite unknown item has a name and unit but no invented price.
    unknown = say("2 किलो आलू लीजिए", "Aloo", status="asked", language="hi-IN")
    assert "lijie" not in unknown["reply"]["text"].casefold()
    assert "lijiye" not in unknown["reply"]["text"].casefold()
    assert unknown["state"]["bill"]["total_paise"] == 0
    assert shop.products() == []
    say("nahi", "kuch nahi likha")

    for phrase, name, unit, rupees in (
        ("आलू 30 रुपये किलो", "Aloo", "kg", 30),
        ("pyaaz 40 rupaye kilo", "Pyaaz", "kg", 40),
        ("Lux 35 rupaye piece", "Lux", "piece", 35),
        ("Parle-G 10 rupaye packet", "Parle-G", "packet", 10),
    ):
        say(phrase, f"₹{rupees}", status="asked", language="hi-IN")
        assert not any(row["name"].casefold() == name.casefold() for row in shop.products())
        saved = say("haan", name)
        product = next(row for row in shop.products() if row["name"].casefold() == name.casefold())
        assert (product["unit"], product["price_paise"]) == (unit, rupees * 100)
        assert saved["state"]["bill"]["items"] == []

    for label, quantity in (("aloo", "10 kilo"), ("pyaaz", "10 kilo"),
                            ("Lux", "10 piece"), ("Parle-G", "10 packet")):
        say(f"{label} ka stock {quantity} kar do", label, status="asked", card="stock.confirm")
        say("haan", "Stock theek")
        assert next(product["stock"] for product in shop.products() if product["name"].casefold() == label.casefold()) == 10

    aloo = say("2 किलो आलू लीजिए", "Total ₹60", language="hi-IN")
    assert aloo["state"]["bill"]["items"][0]["name"].casefold() == "aloo"
    bill = say("ek kilo pyaaz, ek piece Lux aur ek packet Parle-G", "Total ₹145")
    assert bill["state"]["bill"]["total_paise"] == 14500
    say("paise mil gaye", "₹145 cash", status="asked")
    paid = say("haan", "₹145 ka bill band", card="bill.closed")
    assert paid["card"]["payment"] == "paid"

    say("do packet Parle-G", "Total ₹20")
    say("Meera ke khaate mein daal do", "Naya khata", status="asked")
    assert shop.customers() == []
    owed = say("haan", "₹20 baaki", card="bill.closed")
    assert owed["card"]["payment"] == "udhaar"
    [meera] = shop.customers()
    assert meera["name"] == "Meera" and shop.balance(meera["id"]) == 2000
    say("Meera ne 5 rupaye nakad diye", "₹5", status="asked")
    assert shop.balance(meera["id"]) == 2000
    say("haan", "₹15 baaki")
    assert shop.balance(meera["id"]) == 1500

    upi = say("You received ₹125.00. UPI Ref: DEMO-REAL1", "₹125 UPI", card="upi.inbox", source="text")
    assert upi["state"]["features"]["upi"]["today"] == {"received_paise": 12500, "khata_paise": 0,
                                                       "unassigned_paise": 12500}
    assert shop.balance(meera["id"]) == 1500

    say("Sharma Traders ne Lux ke das ke saath do free bole the. ₹300 ka bill hai, lekin das hi aaye.",
        "Naya supplier Sharma Traders", status="asked")
    review = say("haan", "2 piece baaki", status="asked", card="supplier.review")
    assert (review["card"]["promised_qty"], review["card"]["received_qty"]) == (12, 10)
    assert review["card"]["total_paise"] == 30000
    assert review["state"]["features"]["supplier"]["issues"] == []
    supplier = say("haan", "Likh liya", card="supplier.saved")
    assert supplier["card"]["issue"]["pending_qty"] == 2
    say("galle se 30 supplier ko diye", "₹30", status="asked")
    say("haan", "Galle mein", card="galla.drawer")

    close = say("aaj galle mein 620 hai", "andaazi bikri ₹145", status="asked", card="galla.count")
    assert close["state"]["features"]["galla"]["latest_count"] is None
    recorded = say("haan", "andaazi bikri ₹145", card="galla.count")
    today = recorded["state"]["features"]["galla"]["today"]
    assert today["basis"] == "count" and today["estimate"] is True
    assert (today["sales_paise"], today["cash_sales_paise"], today["upi_sales_paise"]) == (14500, 14500, 0)
    assert today["unclassified_upi_paise"] == 12500
    assert (today["counted_cash_paise"], today["expected_cash_paise"]) == (62000, 62000)
    assert (today["udhaar_given_paise"], today["collected_paise"], today["bills_count"]) == (2000, 500, 2)
    day = say("din ka hisaab", "Aaj", card="insights.day")
    estimate = day["card"]["sales_estimate"]
    assert (estimate["total_paise"], estimate["cash_paise"], estimate["upi_paise"]) == (14500, 14500, 0)
    assert day["state"]["features"]["galla"]["today"]["sales_paise"] == estimate["total_paise"]
    assert day["state"]["features"]["galla"]["today"]["upi_sales_paise"] == estimate["upi_paise"]
    text, spoken = day["reply"]["text"], day["reply"]["say"]
    assert "Andaazi bikri ₹145" in text and "Nakad ₹145, UPI ₹125" in text
    assert "अंदाज़ी बिक्री 145 रुपये" in spoken and "नकद 145 रुपये, यूपीआई 125 रुपये" in spoken
    assert estimate["unclassified_upi_paise"] == 12500
    assert day["card"]["bill_count"] == 2

    kannada = say("ಎರಡು ಕಿಲೋ ಆಲೂಗಡ್ಡೆ ಕೊಡಿ", "Total ₹60", language="kn-IN")
    assert kannada["state"]["bill"]["items"][0]["name"].casefold() == "aloo"
    tamil = say("ஒரு கிலோ வெங்காயம் கொடுங்க", "Total ₹100", language="ta-IN")
    assert tamil["state"]["bill"]["items"][-1]["name"].casefold() == "pyaaz"
    assert len(shop.products()) == 4
    undone = say("galat ho gaya", "Total ₹60")
    assert undone["state"]["bill"]["total_paise"] == 6000
    assert shop.balance(meera["id"]) == 1500
