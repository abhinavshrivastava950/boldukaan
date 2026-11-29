from pathlib import Path

import pytest

from app.lang.items import ITEMS, lookup
from app.lang.langs import rewrite
from app.lang.normalize import tokenize
from app.lang.parse import Matcher, parse


def _item_phrases():
    return [line.split("\t") for line in Path(__file__).with_name("phrases_items.tsv").read_text(
        encoding="utf-8"
    ).splitlines() if line and not line.startswith("#")]


@pytest.mark.parametrize("name", (
    "potatoes", "आलू", "aalugadde", "உருளைக்கிழங்கு", "బంగాళాదుంపలు",
    "बटाटे", "আলু", "બટાકા", "ਆਲੂ", "ഉരുളക്കിഴങ്ങ്",
))
def test_lookup_names_potatoes_in_supported_scripts(name):
    item = lookup(tokenize(name))
    assert (item.name, item.name_hi, item.unit) == ("Aloo", "आलू", "kg")


def test_lookup_distinguishes_exact_spellings_and_does_not_guess():
    assert lookup(tokenize("કેરી")).name == "Aam"
    assert lookup(tokenize("keree")).name == "Aam"
    assert lookup(tokenize("kairi")).name == "Kachcha Aam"
    assert lookup(tokenize("kakdi")) is None
    assert lookup(tokenize("Pyaaz aur Aloo")) is None
    assert lookup(tokenize("Aloo extra words")) is None
    assert lookup(tokenize("Aloo 30")) is None
    assert lookup(tokenize("kurkure")) is None


def test_pack_hints_are_specific_to_explicit_pack_sizes():
    milk = lookup(tokenize("milk"))
    assert (milk.unit, milk.pack_size, milk.pack_unit) == ("litre", None, None)
    pack = lookup(tokenize("500 ml milk pack"))
    assert (pack.unit, pack.pack_size, pack.pack_unit) == ("packet", 0.5, "litre")


def test_catalog_canonical_names_resolve():
    assert len(ITEMS) == len({item.name for item in ITEMS})
    for item in ITEMS:
        assert lookup(tokenize(item.name)) == item
        assert lookup(tokenize(item.name_hi)) == item


@pytest.mark.parametrize("phrase", (
    "ಎರಡು ಕಿಲೋ ಆಲೂಗಡ್ಡೆ ತೆಗೆದುಕೊಳ್ಳಿ",
    "2 kilo urulaikizhangu thaarungal",
    "రెండు కిలో బంగాళాదుంపలు తీసుకోండి",
    "2 kilo batate ghya",
    "দুই কেজি আলু নিন",
    "2 kilo bataka lai lo",
    "ਦੋ ਕਿਲੋ ਆਲੂ ਲੈ ਲਓ",
    "2 kilo urulakkizhangu edutholoo",
))
def test_regional_politeness_normalizes_to_a_filler(phrase):
    assert rewrite(phrase).endswith(" please")


def test_catalog_alias_can_disambiguate_roman_bengali_request():
    assert rewrite("2 kilo alu din") == "2 kg alu dedo"
    assert rewrite("Meena ko aloo aate hi batana") == "Meena ko aloo aate hi batana"


@pytest.mark.parametrize(("phrase", "name", "quantity", "unit", "language"), _item_phrases())
def test_request_names_an_item_in_an_empty_catalog(phrase, name, quantity, unit, language):
    # Language labels identify the cases. Leave the locale unset to exercise detection.
    result = parse(phrase, Matcher([], []))
    assert result.intent == "add_items", language
    request, = result.items
    item = lookup(tokenize(request.name_raw))
    assert request.product_id is None
    assert (item.name, request.value, request.unit) == (name, float(quantity), unit)
