import pytest

from app.lang.clauses import split_clauses


@pytest.mark.parametrize("joiner", ["matte", "mattu", "ಮತ್ತು", "piragu", "tarvata", "pachhi", "പിന്നെ", "पाछै"])
def test_regional_clause_joiners_preserve_money_and_corrections(joiner):
    assert split_clauses(f"Subah Rs. 500 the {joiner} doodh wale ko 260, nahi 250 diye {joiner} galle mein ₹4,200.50 hain") == [
        "Subah Rs. 500 the", "doodh wale ko 260, nahi 250 diye", "galle mein ₹4,200.50 hain",
    ]


def test_short_regional_joiner_requires_a_language_hint():
    text = "open khata ar Ramesh ka hisaab dikhao"
    assert split_clauses(text) == [text]
    assert split_clauses(text, "mwr-IN") == ["open khata", "Ramesh ka hisaab dikhao"]


def test_regional_joiner_after_punctuation_is_removed():
    assert split_clauses("Subah 500 the, અને ab galle mein 4,200 hain", "gu-IN") == [
        "Subah 500 the", "ab galle mein 4,200 hain",
    ]
