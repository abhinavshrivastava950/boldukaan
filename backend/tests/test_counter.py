"""End-to-end counter flows against a fresh in-memory shop."""

import pytest

from app.db import Database
from app.engine import Shop
from app.services import credit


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


@pytest.mark.parametrize("phrase", [
    "Sunita bhabhi ko do packet tel aur paanch kilo chawal udhaar likho",
    "सुनीता भाभी को दो पैकेट तेल और पाँच किलो चावल उधार लिखो",
])
def test_fuzzy_bill_customer_can_choose_a_new_khata(shop, phrase):
    before = balance(shop, "Sita Devi")
    result = say(shop, phrase)
    assert result["state"]["pending"]["kind"] == "choose"
    assert result["reply"]["text"] == "Sunita naam ka khata nahi mila. Sita Devi? Ya naya khata Sunita?"
    assert [option["send"] for option in result["actions"]] == ["Sita Devi", "Naya khata Sunita"]
    assert say(shop, "haan")["state"]["pending"] == result["state"]["pending"]
    quote = say(shop, result["actions"][1]["send"])
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert "₹630 Sunita ke khaate mein" in quote["reply"]["text"]
    assert all(row["name"] != "Sunita" for row in shop.customers())
    assert balance(shop, "Sita Devi") == before
    assert say(shop, "haan")["card"]["payment"] == "udhaar"
    assert balance(shop, "Sunita") == 63000
    assert balance(shop, "Sita Devi") == before
    say(shop, "galat ho gaya")
    assert balance(shop, "Sunita") == 0
    assert balance(shop, "Sita Devi") == before


@pytest.mark.parametrize(("phrase", "heard_name", "candidate"), [
    ("Rames ne 150 rupaye diye", "Rames", "Ramesh Kumar"),
    ("Sohan se 150 mile", "Sohan", "Mohan Lal"),
    ("Sohan Lal paid 150", "Sohan Lal", "Mohan Lal"),
    ("Sohan Lal 150 diye", "Sohan Lal", "Mohan Lal"),
])
def test_fuzzy_payment_customer_requires_choice_and_a_money_readback(shop, phrase, heard_name, candidate):
    before = balance(shop, candidate)
    result = say(shop, phrase)
    assert result["intent"] == "record_payment"
    assert result["state"]["pending"]["kind"] == "choose"
    assert [option["send"] for option in result["actions"]] == [candidate, f"Naya khata {heard_name}"]
    assert say(shop, heard_name)["state"]["pending"] == result["state"]["pending"]
    quote = say(shop, result["actions"][0]["send"])
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert f"{candidate} se ₹150 jama karun?" in quote["reply"]["text"]
    assert balance(shop, candidate) == before
    say(shop, "haan")
    assert balance(shop, candidate) == before - 15000


def test_fuzzy_payment_customer_can_choose_a_new_khata_for_an_advance(shop):
    before = balance(shop, "Mohan Lal")
    options = say(shop, "Sohan ji se 150 rupaye mile")
    assert [option["send"] for option in options["actions"]] == ["Mohan Lal", "Naya khata Sohan"]
    quote = say(shop, options["actions"][1]["send"])
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert "Sohan ka naya khata kholkar ₹150 advance jama karun?" in quote["reply"]["text"]
    assert all(row["name"] != "Sohan" for row in shop.customers())
    say(shop, "haan")
    assert balance(shop, "Sohan") == -15000
    assert balance(shop, "Mohan Lal") == before


def test_fuzzy_answer_to_pending_customer_question_still_requires_choice(shop):
    say(shop, "do packet tel")
    assert say(shop, "udhaar likho")["state"]["pending"]["kind"] == "name"
    result = say(shop, "Sunita bhabhi")
    assert result["state"]["pending"]["kind"] == "choose"
    assert [option["send"] for option in result["actions"]] == ["Sita Devi", "Naya khata Sunita"]


def test_money_fallback_keeps_the_whole_customer_name(shop):
    fallback = say(shop, "Sohan Lal 150")
    result = say(shop, next(option["send"] for option in fallback["actions"] if option["label"] == "Jama"))
    assert result["state"]["pending"]["kind"] == "choose"
    assert [option["send"] for option in result["actions"]] == ["Mohan Lal", "Naya khata Sohan Lal"]


def test_exact_phonetic_key_reads_back_the_full_name(shop):
    quote = say(shop, "Raamesh ne 150 rupaye diye")
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert "Ramesh Kumar se ₹150 jama karun?" in quote["reply"]["text"]


def test_exact_surname_asks_when_two_customers_share_it(shop):
    credit.add_customer(shop.ctx, "Neha Sharma", "नेहा शर्मा")
    before = balance(shop, "Sunil Sharma")
    result = say(shop, "Sharma ji ko 100 udhaar likho")
    assert result["state"]["pending"]["kind"] == "choose"
    assert {option["send"] for option in result["actions"]} == {"Sunil Sharma", "Neha Sharma"}
    quote = say(shop, "Neha Sharma")
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert "Neha Sharma ke khaate mein ₹100" in quote["reply"]["text"]
    assert balance(shop, "Neha Sharma") == 0
    say(shop, "haan")
    assert balance(shop, "Neha Sharma") == 10000
    assert balance(shop, "Sunil Sharma") == before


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


@pytest.mark.parametrize("marker", [
    "nahi", "no wait", "matlab", "arre nahi", "sorry", "galti se",
    "नहीं", "नो वेट", "अरे नहीं", "मतलब", "सॉरी", "गलती से",
])
def test_inline_self_correction_reads_back_replacement_payment(shop, marker):
    fatima = credit.add_customer(shop.ctx, "Fatima Begum", "फ़ातिमा बेगम")
    result = say(shop, f"Fatima ne 1200 {marker} 1000 diye")
    assert result["intent"] == "record_payment"
    assert result["status"] == "asked"
    assert "Fatima Begum se ₹1,000 jama karun?" in result["reply"]["text"]
    assert "₹1,200" not in result["reply"]["text"]
    assert shop.balance(fatima) == 0
    assert say(shop, "haan")["status"] == "done"
    assert shop.balance(fatima) == -100000


def test_inline_self_correction_handles_quantity_money_and_names(shop):
    bill = say(shop, "do kilo, nahi teen kilo cheeni")["state"]["bill"]
    assert [(item["name"], item["qty"]) for item in bill["items"]] == [("Cheeni", 3)]
    total = bill["total_paise"]
    bill = say(shop, "tel 1500 nahi 140 ka")["state"]["bill"]
    assert bill["total_paise"] == total + 14000
    ramesh_before = balance(shop, "Ramesh Kumar")
    mohan_before = balance(shop, "Mohan Lal")
    result = say(shop, "Ramesh, nahi Mohan ko 200 udhaar")
    assert "Mohan Lal ke khaate mein ₹200" in result["reply"]["text"]
    assert balance(shop, "Mohan Lal") == mohan_before
    say(shop, "haan")
    assert balance(shop, "Mohan Lal") == mohan_before + 20000
    assert balance(shop, "Ramesh Kumar") == ramesh_before


def test_plain_negation_stays_an_item_removal(shop):
    say(shop, "ek bread")
    result = say(shop, "bread nahi chahiye")
    assert result["intent"] == "remove_item"
    assert not result["state"]["bill"]["items"]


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
    assert r["state"]["pending"]["kind"] == "confirm"
    assert shop.db.one("SELECT id FROM products WHERE name = 'Kurkure'") is None
    r = say(shop, "haan")
    assert r["state"]["bill"]["total"] == 40
    assert shop.db.one("SELECT price_paise FROM products WHERE name = 'Kurkure'")["price_paise"] == 2000


@pytest.mark.parametrize("request_word", [
    "लीजिए", "लीजिये", "लीजिएगा", "दीजिए", "दीजिये", "दे दो", "देना", "चाहिए", "दो ना",
    "please", "lijiye", "dijiye", "dena", "de do", "chahiye", "dedo",
])
def test_polite_request_does_not_extend_an_unknown_item_name(shop, request_word):
    result = say(shop, f"2 किलो आलू {request_word}")
    assert result["intent"] == "add_items" and result["state"]["pending"]["kind"] == "price"
    item = shop._pending()["item"]
    assert item["name"] == "Aloo" and item["name_hi"] == "आलू"
    assert "Aloo (आलू), kilo ka daam kya hai?" in result["reply"]["text"]
    assert item["price_unit"] == "kg" and item["value"] == 2


def test_voice_price_creation_update_and_append_only_undo(shop):
    result = say(shop, "आलू 30 रुपये किलो")
    assert result["intent"] == "set_price" and result["state"]["pending"]["kind"] == "confirm"
    assert "₹30" in result["reply"]["text"]
    assert shop.db.one("SELECT id FROM product_price_history WHERE shop_id = 1") is None
    assert say(shop, "nahi")["status"] == "done"
    say(shop, "aloo 30 rupaye kilo")
    assert say(shop, "haan")["status"] == "done"
    product = next(row for row in shop.products() if row["name"] == "Aloo")
    pid = product["id"]
    assert product["unit"] == "kg" and product["price_paise"] == 3000

    assert say(shop, "aloo ka rate 32.50 kar do")["status"] == "asked"
    assert shop.product(pid)["price_paise"] == 3000
    assert shop.handle("haan", request_id="voice-price")["status"] == "done"
    assert shop.handle("haan", request_id="voice-price")["status"] == "done"
    assert shop.product(pid)["price_paise"] == 3250
    assert say(shop, "galat ho gaya")["status"] == "done"
    assert shop.product(pid)["price_paise"] == 3000
    assert say(shop, "galat ho gaya")["status"] == "done"
    assert pid not in {row["id"] for row in shop.products()}
    changes = shop.db.q("SELECT id, before_paise, after_paise, reverses_id FROM product_price_history"
                        " WHERE shop_id = 1 AND product_id = ? ORDER BY id", (pid,))
    assert [tuple(row)[1:] for row in changes] == [
        (None, 3000, None), (3000, 3250, None), (3250, 3000, changes[1]["id"]),
        (3000, None, changes[0]["id"]),
    ]


def test_named_price_can_answer_pending_item_and_undo_both_writes(shop):
    say(shop, "2 किलो आलू लीजिए")
    assert say(shop, "आलू 30 रुपये किलो")["state"]["pending"]["kind"] == "confirm"
    result = say(shop, "haan")
    assert result["state"]["bill"]["total_paise"] == 6000
    assert result["state"]["bill"]["count"] == 1
    assert not say(shop, "galat ho gaya")["state"]["bill"]["items"]
    assert all(row["name"] != "Aloo" for row in shop.products())


@pytest.mark.parametrize(("order", "price", "yes"), [
    ("2 किलो आलू लीजिए", "30 रुपये किलो", "हाँ"),
    ("do kilo aloo lijiye", "30 rupaye kilo", "haan"),
    ("do kilo aloo", "tees rupaye", "haan"),
    ("2 kilo aloo", "30 ka kilo", "haan"),
    ("2 kilo aloo", "₹30 per kg", "haan"),
])
def test_pending_price_accepts_unit_and_reads_back_draft_total(shop, order, price, yes):
    original = say(shop, order)
    assert original["state"]["pending"]["kind"] == "price"
    assert say(shop, "shayad tees ya chalees")["state"]["pending"] == original["state"]["pending"]
    assert say(shop, yes)["state"]["pending"] == original["state"]["pending"]
    quote = say(shop, price)
    assert quote["state"]["pending"]["kind"] == "confirm"
    assert quote["reply"]["text"] == "Aloo ₹30 ek kilo, 2 kg = ₹60 bill mein jodun?"
    assert "60 रुपये" in quote["reply"]["say"]
    assert all(row["name"] != "Aloo" for row in shop.products())
    saved = say(shop, yes)
    assert saved["state"]["bill"]["total_paise"] == 6000
    assert saved["state"]["bill"]["items"][0]["qty"] == 2
    assert next(row for row in shop.products() if row["name"] == "Aloo")["price_paise"] == 3000


def test_pending_price_keeps_question_for_incompatible_unit(shop):
    pending = say(shop, "do kilo aloo")["state"]["pending"]
    result = say(shop, "30 rupaye litre")
    assert result["state"]["pending"] == pending
    assert "ek kilo" in result["reply"]["text"]
    assert all(row["name"] != "Aloo" for row in shop.products())


@pytest.mark.parametrize(("language", "text"), [
    ("kn-IN", "2 kilo ಆಲೂಗಡ್ಡೆ ಕೊಡಿ"),
    ("ta-IN", "2 kilo உருளைக்கிழங்கு கொடுங்கள்"),
    ("te-IN", "2 kilo బంగాళాదుంపలు ఇవ్వండి"),
    ("mr-IN", "2 kilo बटाटे द्या"),
    ("bn-IN", "2 kilo আলু দিন"),
    ("gu-IN", "2 kilo બટાકા આપો"),
    ("pa-IN", "2 kilo ਆਲੂ ਦਿਓ"),
    ("ml-IN", "2 kilo ഉരുളക്കിഴങ്ങ് തരൂ"),
])
def test_regional_request_words_and_item_aliases(shop, language, text):
    assert shop.handle(text, language=language)["state"]["pending"]["kind"] == "price"
    item = shop._pending()["item"]
    assert (item["name"], item["name_hi"], item["price_unit"], item["value"]) == ("Aloo", "आलू", "kg", 2)


def test_voice_price_builds_a_real_shops_catalog_and_reuses_aliases(shop):
    from app.services.shops import create

    new = Shop(shop.db, create(shop.db, "Test Shop", "Owner"))
    assert new.products() == []
    for phrase in ("aloo ka rate 30 kar do", "pyaaz 25 rupaye kilo", "Lux 40 rupaye piece", "Parle-G 10 rupaye packet"):
        result = new.handle(phrase)
        assert result["intent"] == "set_price" and result["status"] == "asked"
        assert new.handle("haan")["status"] == "done"
    assert [(row["name"], row["price_paise"]) for row in new.products()] == [
        ("Aloo", 3000), ("Pyaaz", 2500), ("Lux", 4000), ("Parle-G", 1000),
    ]
    assert new.handle("two kilos potatoes")["state"]["bill"]["total_paise"] == 6000
    assert shop.db.one("SELECT COUNT(*) FROM product_price_history WHERE shop_id = 1")[0] == 0


def test_fallback_reads_back_the_customer_and_amount_for_contextual_credit(shop):
    before = balance(shop, "Ramesh Kumar")
    result = say(shop, "Ramesh 200")
    assert result["reply"]["text"] == "Ramesh Kumar ke ₹200: udhaar likhun ya jama?"
    assert [action["label"] for action in result["actions"]] == ["Udhaar", "Jama"]
    prompt = say(shop, result["actions"][0]["send"])
    assert prompt["state"]["pending"]["kind"] == "confirm"
    assert "Ramesh Kumar" in prompt["reply"]["text"] and "₹200" in prompt["reply"]["text"]
    assert balance(shop, "Ramesh Kumar") == before
    say(shop, "haan")
    assert balance(shop, "Ramesh Kumar") == before + 20000


def test_fallback_at_an_empty_counter_asks_what_to_add(shop):
    result = say(shop, "yeh wala")
    assert result["state"]["pending"]["kind"] == "fallback"
    assert result["actions"][0]["label"] == "Saamaan"
    assert say(shop, result["actions"][0]["send"])["reply"]["text"] == "Kaunsa saamaan aur kitna?"
    assert say(shop, "ek Maggi")["state"]["bill"]["total_paise"] == 1400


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
    assert result["intent"] == "balance_query" and result["reply"]["navigate"] == "khata"
    assert result["highlight"]["type"] == "customer"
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
