from contextlib import closing
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app import engine, features
from app.db import IST, Database
from app.engine import Shop
from app.features import upi


DEMO_VPA = "demo@example"


@pytest.fixture
def demo_shop(monkeypatch):
    evening = datetime(2026, 11, 29, 19, tzinfo=IST)
    monkeypatch.setattr(engine, "now", lambda: evening)
    monkeypatch.setattr(features, "now", lambda: evening)
    monkeypatch.setattr(upi, "_DEMO_VPA", DEMO_VPA)
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db)


def test_demo_story(demo_shop):
    shop = demo_shop

    def say(phrase, intent, text, *, status="done", card=None, source="voice", language=None):
        reply = shop.handle(phrase, source=source, language=language)
        assert (reply["intent"], reply["status"]) == (intent, status), reply["reply"]["text"]
        assert text in reply["reply"]["text"]
        assert reply["reply"]["say"]
        if card:
            assert reply["card"]["type"] == card
        return reply

    initial = shop.state()
    ramesh = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    sita = next(c for c in shop.customers() if c["name"] == "Sita Devi")
    surf = next(p for p in shop.products() if p["name"] == "Surf")
    assert shop.balance(ramesh["id"]) == 45000
    assert shop.balance(sita["id"]) == 12000
    assert initial["bill"]["total_paise"] == 0

    # Report the shortfall, draft the follow-up, then record a partial delivery.
    review = say("Sharma Traders ne Surf ke das ke saath do free bole the. "
                 "Nau sau saath rupaye ka bill hai, lekin das hi aaye.",
                 "supplier.report", "2 packet baaki", status="asked", card="supplier.review", source="flow")
    offer = review["card"]
    assert (offer["promised_qty"], offer["received_qty"], offer["pending_qty"]) == (12, 10, 2)
    assert offer["total_paise"] == 96000
    assert "₹80" in review["reply"]["text"] and "₹96" in review["reply"]["text"]
    assert review["state"]["features"]["supplier"] == initial["features"]["supplier"]
    saved = say("haan", "confirm", "Likh liya", card="supplier.saved")["card"]["issue"]
    assert saved["pending_qty"] == 2
    assert saved["item"] == "Surf" and saved["supplier_name"] == "Sharma Traders"

    follow_up = say("Sharma ko message bhejo", "supplier.follow_up", "WhatsApp draft", card="supplier.pending")
    assert follow_up["card"]["issues"][0]["id"] == saved["id"]
    draft = urlsplit(follow_up["link"]["url"])
    assert draft.netloc == "wa.me"
    assert "Surf: 2 packet baaki" in parse_qs(draft.query)["text"][0]
    say("Sharma ne ek packet de diya", "supplier.replacement", "1 packet aur mila", status="asked")
    assert shop.product(surf["id"])["stock"] == surf["stock"]
    replacement = say("haan", "confirm", "Likh liya", card="supplier.saved")["card"]["issue"]
    assert (replacement["id"], replacement["pending_qty"]) == (saved["id"], 1)
    assert shop.product(surf["id"])["stock"] == surf["stock"] + 1
    outstanding = say("Sharma se kya lena baaki hai", "supplier.pending", "Surf 1 packet baaki",
                      card="supplier.pending")
    assert outstanding["card"]["issues"] == [replacement]

    # Revise the running bill, then close it with two payment modes.
    bill = say("do kilo aata, ek Surf aur aadha kilo cheeni", "add_items", "Total ₹177")["state"]["bill"]
    assert bill["total_paise"] == 17700
    assert [(line["name"], line["qty"]) for line in bill["items"]] == [
        ("Aata", 2), ("Surf", 1), ("Cheeni", 0.5),
    ]
    first_bill = bill["id"]
    added = say("do Maggi", "add_items", "Total ₹205")
    assert added["state"]["bill"]["total_paise"] == 20500
    edited = say("Maggi do se ek kar do", "edit_line", "Maggi ab 1 packet")
    assert edited["state"]["bill"]["total_paise"] == 19100
    assert edited["state"]["bill"]["items"][-1]["qty"] == 1
    split = say("dedh sau UPI, baaki Ramesh ke khaate mein", "checkout_split", "₹150 UPI",
                status="asked", card="bill.split")
    assert "₹41 Ramesh Kumar" in split["reply"]["text"]
    assert split["card"]["total_paise"] == 19100
    assert [(part["mode"], part["amount_paise"]) for part in split["card"]["payments"]] == [
        ("upi", 15000), ("udhaar", 4100),
    ]
    assert shop.balance(ramesh["id"]) == 45000
    closed = say("haan", "confirm", "₹491 baaki")
    assert shop.balance(ramesh["id"]) == 49100
    assert closed["state"]["bill"]["id"] != first_bill
    assert closed["state"]["bill"]["total_paise"] == 0
    assert shop.product(surf["id"])["stock"] == surf["stock"]

    # A payer-free SMS leaves the ₹14 bill as the only eligible target.
    second = say("Sita ka bill", "open_customer_bill", "Sita Devi khula")["state"]["bill"]
    assert second["customer_id"] == sita["id"]
    assert second["id"] != first_bill
    goods = say("ek Maggi", "add_items", "Total ₹14")
    assert goods["state"]["bill"]["total_paise"] == 1400
    qr = say("QR dikhao", "upi.qr", "₹14 ka UPI QR", card="upi.qr")["card"]
    assert qr["amount_paise"] == 1400 and qr["svg_url"].startswith("/api/upi/qr.svg?")
    qr_payment = parse_qs(urlsplit(qr["upi_url"]).query)
    assert qr_payment["pa"] == [DEMO_VPA] and qr_payment["am"] == ["14.00"]
    sms = say("You received ₹14.00. UPI Ref: DEMO0005", "upi.incoming", "Sita Devi band karun?",
              status="asked", source="text")
    assert sms["state"]["bill"]["total_paise"] == 1400
    assert sms["state"]["features"]["upi"]["inbox"][0]["matched"] is False
    paid = say("haan", "confirm", "₹14 ka bill band")
    inbox = paid["state"]["features"]["upi"]["inbox"][0]
    assert (inbox["reference"], inbox["amount_paise"], inbox["matched"]) == ("DEMO0005", 1400, True)
    assert paid["state"]["bill"]["total_paise"] == 0
    assert shop.balance(sita["id"]) == 12000

    warning = say("Ramesh ko 1600 udhaar likho", "credit_amount", "₹2,091 ho jayega", status="asked")
    assert "₹2,000" in warning["reply"]["text"]
    assert shop.balance(ramesh["id"]) == 49100
    say("nahi", "deny", "kuch nahi likha")
    reminder = say("Ramesh ko reminder bhej do", "send_reminder", "₹491 ka reminder")
    chat = urlsplit(reminder["link"]["url"])
    assert chat.netloc == "wa.me"
    message = parse_qs(chat.query)["text"][0]
    assert "₹491 baaki" in message and "Aapka khata:" in message
    upi_url = urlsplit(message.split("UPI se ₹491: ", 1)[1])
    assert (upi_url.scheme, upi_url.netloc) == ("upi", "pay")
    reminder_payment = parse_qs(upi_url.query)
    assert reminder_payment["pa"] == [DEMO_VPA] and reminder_payment["am"] == ["491.00"]

    count = say("galle mein 900 hai, hisaab milao", "galla.count", "₹605 kam hai",
                status="asked", card="galla.count")
    assert count["state"]["features"]["galla"]["latest_count"] is None
    assert count["card"]["counted_paise"] == 90000
    assert count["card"]["expected_paise"] == 150500
    assert count["card"]["difference_paise"] == -60500
    counted = say("haan", "confirm", "Ginti likh di", card="galla.count")
    assert counted["state"]["features"]["galla"]["latest_count"]["amount_paise"] == 90000
    day = say("din ka hisaab", "insights.day", "Aaj shaam 7 baje tak 7 bill", card="insights.day")["card"]
    assert day["sales_paise"] == {"cash": 126500, "upi": 16400, "udhaar": 4100}
    assert day["bill_count"] == 7 and day["total_sales_paise"] == 147000
    assert day["expenses_paise"] == 156000
    assert day["drawer"]["latest_count"]["difference_paise"] == -60500

    kannada = say("ಎರಡು ಕಿಲೋ ಅಕ್ಕಿ ಕೊಡಿ", "add_items", "2 kg Chawal", language="kn-IN")
    assert kannada["state"]["bill"]["total_paise"] == 12000
    tamil = say("அரை கிலோ சர்க்கரை கொடு", "add_items", "½ kg Cheeni", language="ta-IN")
    assert tamil["state"]["bill"]["total_paise"] == 14200
    undone = say("galat ho gaya", "undo", "Hata diya: ½ kg Cheeni")
    assert undone["state"]["bill"] == kannada["state"]["bill"]
    assert undone["state"]["features"]["galla"]["latest_count"]["amount_paise"] == 90000
    assert shop.balance(ramesh["id"]) == 49100 and shop.balance(sita["id"]) == 12000
