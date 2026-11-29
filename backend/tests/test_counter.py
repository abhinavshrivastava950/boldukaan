"""End-to-end counter flows against a fresh in-memory shop."""

import pytest

from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    return Shop(Database(":memory:"))


def say(shop, text):
    return shop.handle(text, "text")


def balance(shop, name):
    row = shop.db.one("SELECT id FROM customers WHERE name = ?", (name,))
    return shop.balance(row["id"])


def stock(shop, name):
    return shop.db.one("SELECT stock FROM products WHERE name = ?", (name,))["stock"]


def test_bill_by_voice_then_udhaar_after_read_back(shop):
    before = balance(shop, "Ramesh Kumar")
    aata_before = stock(shop, "Aata")
    r = say(shop, "do kilo aata, ek Surf aur aadha kilo cheeni")
    assert r["state"]["bill"]["total"] == 90 + 65 + 22
    r = say(shop, "Ramesh ke khaate mein daal do")
    assert r["reply"]["tone"] == "ask" and r["state"]["pending"]["kind"] == "confirm"
    assert r["card"] is None
    assert balance(shop, "Ramesh Kumar") == before  # nothing written before "haan"
    r = say(shop, "haan")
    assert r["card"]["payment"] == "udhaar"
    assert balance(shop, "Ramesh Kumar") == before + 17700
    assert r["state"]["bill"]["items"] == []
    assert stock(shop, "Aata") == aata_before - 2


def test_saying_no_writes_nothing(shop):
    before = balance(shop, "Ramesh Kumar")
    say(shop, "ek Maggi")
    say(shop, "Ramesh ke khaate mein daal do")
    r = say(shop, "nahi")
    assert balance(shop, "Ramesh Kumar") == before
    assert r["state"]["bill"]["count"] == 1  # the bill is still open


def test_two_sunils_are_never_guessed(shop):
    r = say(shop, "Sunil ko 300 udhaar likho")
    assert r["state"]["pending"]["kind"] == "choose"
    assert {a["send"] for a in r["actions"]} == {"Sunil Sharma", "Sunil Verma"}
    before = balance(shop, "Sunil Verma")
    r = say(shop, "Sunil Verma")
    assert r["state"]["pending"]["kind"] == "confirm"  # money is still read back
    assert balance(shop, "Sunil Verma") == before
    say(shop, "haan")
    assert balance(shop, "Sunil Verma") == before + 30000


def test_payment_and_undo_are_append_only(shop):
    before = balance(shop, "Ramesh Kumar")
    say(shop, "Ramesh ne 200 diye")
    say(shop, "haan")
    assert balance(shop, "Ramesh Kumar") == before - 20000
    say(shop, "galat ho gaya")
    assert balance(shop, "Ramesh Kumar") == before
    types = [r["type"] for r in shop.db.q(
        "SELECT type FROM ledger WHERE customer_id = (SELECT id FROM customers WHERE name = 'Ramesh Kumar') ORDER BY id")]
    assert types[-2:] == ["payment", "reversal"]  # corrected, not erased


def test_undo_paid_bill_puts_goods_back_on_counter(shop):
    sales_before = shop.today()["sales_total_paise"]
    say(shop, "do kilo cheeni aur ek Maggi")
    assert say(shop, "paise mil gaye")["status"] == "asked"
    assert shop.today()["sales_total_paise"] == sales_before
    paid = say(shop, "haan")
    bill_id = shop.db.one("SELECT MAX(id) FROM bills WHERE shop_id = 1")[0]
    assert paid["card"] == {"type": "bill.closed", "bill_id": bill_id, "payment": "paid"}
    assert shop.today()["sales_total_paise"] == sales_before + 10200
    r = say(shop, "galat ho gaya")
    assert shop.today()["sales_total_paise"] == sales_before
    assert r["state"]["bill"]["total"] == 102


def test_unknown_product_asks_price_and_is_saved(shop):
    r = say(shop, "do kurkure")
    assert r["state"]["pending"]["kind"] == "price"
    r = say(shop, "bees rupaye")
    # A new item has no counted stock yet, so it goes straight onto the bill (no stock warning).
    assert r["state"]["bill"]["total"] == 40
    assert shop.db.one("SELECT price_paise FROM products WHERE name = 'Kurkure'")["price_paise"] == 2000


def test_new_customer_gets_a_khata_after_confirmation(shop):
    say(shop, "ek Parle-G")
    r = say(shop, "Raju ke khaate mein daal do")
    assert "naya khata" in r["reply"]["text"].lower()
    say(shop, "haan")
    assert balance(shop, "Raju") == 1000


def test_reminder_link_never_targets_a_made_up_number(shop):
    r = say(shop, "Ramesh ko reminder bhej do")
    assert r["link"]["url"].startswith("https://wa.me/?text=")
    assert "450" in r["link"]["url"]


def test_retried_request_is_applied_once(shop):
    say(shop, "ek Maggi")
    say(shop, "Ramesh ke khaate mein daal do")
    before = balance(shop, "Ramesh Kumar")
    shop.handle("haan", "button", request_id="abc-1")
    shop.handle("haan", "button", request_id="abc-1")
    assert balance(shop, "Ramesh Kumar") == before + 1400


def test_devanagari_speech_end_to_end(shop):
    say(shop, "दो किलो चीनी और एक मैगी")
    r = say(shop, "रमेश के खाते में डाल दो")
    assert "रमेश कुमार" in r["reply"]["say"]
    r = say(shop, "हाँ")
    assert "लिख दिया" in r["reply"]["say"]


def test_optional_ai_only_rewrites_text_and_still_goes_through_checks(shop, monkeypatch):
    from app import ai
    monkeypatch.setattr(ai, "enabled", lambda: True)
    monkeypatch.setattr(ai, "rewrite", lambda text, products, customers: "do kilo aata")
    r = say(shop, "ಅಂಗಡಿಯ ಲೆಕ್ಕದ ವಿಚಾರ")  # Outside the built-in counter vocabulary
    assert r["intent"] == "add_items" and r["state"]["bill"]["total"] == 90
    assert "AI se samjha" in r["reply"]["text"]
    monkeypatch.setattr(ai, "rewrite", lambda text, products, customers: None)
    r = say(shop, "xyz abc")
    assert r["intent"] == "unknown" and r["state"]["bill"]["total"] == 90


def test_reset_restores_demo(shop):
    say(shop, "Sita ko 500 udhaar likho")
    say(shop, "haan")
    shop.reset()
    assert balance(shop, "Sita Devi") == 12000


@pytest.mark.parametrize(("text", "view"), [
    ("khata dikhao", "khata"), ("stock dikhao", "stock"), ("galla kholo", "galla"),
    ("supplier dikhao", "suppliers"), ("UPI dikhao", "upi"), ("dukaan online", "online"),
    ("online dikhao", "online"),
    ("settings", "settings"), ("wapas", "counter"), ("requests", "requests"),
    ("bills", "bills"), ("activity", "activity"), ("खाता खोलो", "khata"),
])
def test_bare_navigation_returns_the_screen_id(shop, text, view):
    result = say(shop, text)
    assert result["intent"] == f"nav.{view}"
    assert result["reply"]["navigate"] == view
    assert result["status"] == "done" and result["events"] == []


def test_navigation_preserves_pending_confirmation_and_keeps_specific_queries(shop):
    pending = say(shop, "Ramesh ko 200 udhaar likho")["state"]["pending"]
    assert pending["kind"] == "confirm"
    moved = say(shop, "stock dikhao")
    assert moved["reply"]["navigate"] == "stock"
    assert moved["state"]["pending"] == pending
    assert say(shop, "haan")["status"] == "done"
    result = say(shop, "Ramesh ka khata dikhao")
    assert result["intent"] == "balance_query" and "navigate" not in result["reply"]
    for text in ("dukaan online karo", "dukaan ka link do"):
        share = say(shop, text)
        assert share["intent"] == "online.share" and "navigate" not in share["reply"]
        assert share["card"]["type"] == "online.share"
    locked = Shop(shop.db, khata_unlocked=False)
    assert locked.handle("khata kholo")["reply"]["navigate"] == "khata"
    assert locked.handle("khata kholo")["state"]["khata"]["locked"]


@pytest.mark.parametrize("answer", ["हाँ, लिख दो।", "haan kar do", "ji haan daal do", "likh do", "OK",
                                    "हाँ भैया जल्दी लिखो"])
def test_natural_spoken_yes_confirms_the_read_back(shop, answer):
    before = balance(shop, "Ramesh Kumar")
    say(shop, "Ramesh ko 200 udhaar likho")
    r = say(shop, answer)
    assert r["intent"] == "confirm"
    assert balance(shop, "Ramesh Kumar") == before + 20000  # paise
    assert r["state"]["bill"]["items"] == []  # "jaldi" is not "haldi"


def test_unclear_answer_keeps_the_question_open(shop):
    before = balance(shop, "Ramesh Kumar")
    say(shop, "Ramesh ko 200 udhaar likho")
    r = say(shop, "kuch aur bolo")
    assert r["reply"]["tone"] == "ask" and r["state"]["pending"]["kind"] == "confirm"
    say(shop, "haan")
    assert balance(shop, "Ramesh Kumar") == before + 20000  # paise
