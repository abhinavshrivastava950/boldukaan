import pytest

from app.lang.items import ITEMS, lookup
from app.lang.normalize import tokenize


@pytest.mark.parametrize("name", (
    "potatoes", "आलू", "aalugadde", "உருளைக்கிழங்கு", "బంగాళాదుంపలు",
    "बटाटे", "আলু", "બટાકા", "ਆਲੂ", "ഉരുളക്കിഴങ്ങ്",
))
def test_lookup_names_potatoes_in_supported_scripts(name):
    item = lookup(tokenize(name))
    assert (item.name, item.name_hi, item.unit) == ("Aloo", "आलू", "kg")


def test_lookup_distinguishes_exact_spellings_and_does_not_guess():
    assert lookup(tokenize("કેરી")).name == "Aam"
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
