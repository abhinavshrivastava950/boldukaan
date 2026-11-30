from pathlib import Path

import pytest

from app.db import Database
from app.engine import Shop
from app.eval import load, run
from app.lang.indic import romanize
from app.lang.langs import PACKS, rewrite, rewrite_navigation
from app.lang.normalize import tokenize
from app.lang.numbers import read_number
from app.lang.parse import Matcher


@pytest.mark.parametrize(("native", "roman"), [
    ("দুই ০১", "dui 01"),
    ("ਕੱਤਾ ਫ਼ਲ ੨", "kattaa fal 2"),
    ("કિલો ૩", "kilo 3"),
    ("ଓଡ଼ିଆ ୪", "odiaa 4"),
    ("எ ஒ ழ ற ன ௫", "e o zha ra na 5"),
    ("ఎ ఒ ౬", "e o 6"),
    ("ಎ ಒ ೭", "e o 7"),
    ("അവർ പാൽ ൮", "avar paal 8"),
    ("क़ीमत ९", "qeemat 9"),
    ("੨kg അരി और rice", "2kg ari aur rice"),
])
def test_parallel_script_transliteration(native, roman):
    assert romanize(native) == roman


@pytest.mark.parametrize("code", PACKS)
def test_every_cardinal_has_native_and_roman_readings(code):
    native = set()
    roman = set()
    for spelling, number in PACKS[code].NUMBERS.items():
        value = int(number)
        if not spelling.isascii():
            tokens = tokenize(rewrite(spelling, code))
            assert read_number(tokens, 0) == (value, len(tokens)), (code, spelling)
            native.add(value)
        # The explicit Roman alternative can disambiguate a spelling shared
        # with a product name, such as Bengali aat (8) and aata (flour).
        variant = romanize(spelling)
        tokens = tokenize(rewrite(variant, code))
        result = read_number(tokens, 0)
        if result is not None:
            assert result == (value, len(tokens)), (code, variant)
            roman.add(value)
    expected = set(range(25)) | set(range(30, 101, 10)) if code == "mwr" else set(range(101))
    assert native == roman == expected


def test_multilingual_counter_phrases():
    passed, total, failures = run(Path(__file__).with_name("phrases_multilang.tsv"), verbose=False)
    assert passed == total, "\n".join(failures)


def test_localized_payment_waits_for_confirmation_and_can_be_undone():
    shop = Shop(Database(":memory:"))
    customer = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(customer["id"])
    payment = shop.handle("ರಮೇಶ್ ಇನ್ನೂರು ರೂಪಾಯಿ ಪಾವತಿಸಿದರು")
    assert payment["state"]["pending"]["kind"] == "confirm"
    assert shop.balance(customer["id"]) == before
    shop.handle("ಇಲ್ಲ")
    assert shop.balance(customer["id"]) == before
    shop.handle("ರಮೇಶ್ ಇನ್ನೂರು ರೂಪಾಯಿ ಪಾವತಿಸಿದರು")
    shop.handle("ಹೌದು", request_id="payment-confirm")
    shop.handle("ಹೌದು", request_id="payment-confirm")
    assert shop.balance(customer["id"]) == before - 20000  # paise: ₹200 paid
    shop.handle("ರದ್ದು ಮಾಡಿ")
    assert shop.balance(customer["id"]) == before


def test_ambiguous_localized_customer_still_requires_a_choice():
    shop = Shop(Database(":memory:"))
    result = shop.handle("ਸੁਨੀਲ ਤਿੰਨ ਸੌ ਰੁਪਏ ਉਧਾਰ ਲਿਖੋ")
    assert result["state"]["pending"]["kind"] == "choose"
    assert {action["send"] for action in result["actions"]} == {
        "Sunil Sharma", "Sunil Verma",
    }


def test_roman_hint_resolves_a_short_ambiguous_quantity():
    assert rewrite("be", "gu-IN") == "2"
    assert rewrite("be") == "be"
    assert rewrite("Maggi do") == "Maggi do"


def test_mixed_words_preserve_unrelated_english_and_hinglish():
    assert rewrite("please be ready") == "please be ready"
    assert rewrite("Meena ko aloo aate hi batana") == "Meena ko aloo aate hi batana"
    assert rewrite("Sharma se Surf aane the, das aaye") == "Sharma se Surf aane the, das aaye"


@pytest.mark.parametrize("language", (None, "hi-IN", "gu-IN", "sd-IN", "mwr-IN"))
def test_mixed_payment_requires_confirmation_with_any_picker_choice(language):
    shop = Shop(Database(":memory:"))
    customer = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(customer["id"])
    payment = shop.handle("Ramesh ने veeh rupees ચૂકવ્યા cash", language=language)
    assert payment["intent"] == "record_payment"
    assert payment["state"]["pending"]["kind"] == "confirm"
    assert shop.balance(customer["id"]) == before
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer["id"]) == before - 2000


@pytest.mark.parametrize(("phrase", "command"), [
    ("show ಖಾತೆ?", "khata"),
    ("thiranga இருப்பு", "stock"),
    ("UPI చూపండి", "upi"),
    ("सेटिंग्ज", "settings"),
    ("পিছনে যান।", "counter"),
    ("ખોલો રોકડ પેટી", "galla"),
    ("ਸਪਲਾਇਰ show", "suppliers"),
    ("ഓൺലൈൻ തുറക്കൂ!", "dukaan online"),
])
def test_navigation_rewrite_accepts_mixed_scripts_and_word_orders(phrase, command):
    assert rewrite_navigation(phrase) == command


@pytest.mark.parametrize("phrase", [
    "Ramesh ka khata dikhao",
    "dukaan online karo",
    "UPI se aa gaye",
    "stock dikhao 2",
    "stock iruppu thiranga",
])
def test_navigation_rewrite_leaves_longer_workflows_to_the_parser(phrase):
    assert rewrite_navigation(phrase) is None


def test_regional_navigation_preserves_a_pending_confirmation():
    shop = Shop(Database(":memory:"))
    credit = shop.handle("Ramesh ko 200 udhaar likho")
    moved = shop.handle("ಖಾತೆ ತೋರಿಸಿ")
    assert moved["intent"] == "nav.khata"
    assert moved["reply"]["navigate"] == "khata"
    assert moved["state"]["pending"] == credit["state"]["pending"]
    assert shop.handle("ಹೌದು")["status"] == "done"
    named = shop.handle("Ramesh ka khata dikhao")
    assert named["intent"] == "balance_query"
    assert named["reply"]["navigate"] == "khata"
    assert named["highlight"]["type"] == "customer"


@pytest.mark.parametrize("has_items", (False, True), ids=("empty-bill", "nonempty-bill"))
def test_regional_khata_navigation_with_open_bill(has_items):
    shop = Shop(Database(":memory:"))
    if has_items:
        shop.handle("ek Maggi")
    bill = shop.state()["bill"]
    assert bool(bill["items"]) == has_items
    matcher = Matcher(shop.products(), shop.customers())
    cases = load(Path(__file__).with_name("phrases_multilang.tsv"))

    for case in cases:
        if case["intent"] != "nav.khata":
            continue
        phrase = case["phrase"]
        result = shop.handle(phrase)
        assert result["intent"] == "nav.khata", phrase
        assert result["reply"]["navigate"] == "khata", phrase
        assert result["state"]["bill"] == bill, phrase
        assert result["state"]["pending"] is None, phrase
        for qualified in (f"Ramesh {phrase}", f"{phrase} 200"):
            parsed = shop.parse_command(qualified, matcher)
            assert not parsed.intent.startswith("nav."), qualified
