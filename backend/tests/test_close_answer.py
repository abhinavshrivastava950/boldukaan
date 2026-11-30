import pytest

from app.lang.close_answer import CloseAnswer, parse_close_answer


@pytest.mark.parametrize(("text", "locale", "expected"), (
    ("0 baaki tha", None, CloseAnswer("amount", 0)),
    ("he had ₹450.25", "en-IN", CloseAnswer("amount", 45025)),
    ("९२२३३७२०३६८५४७७५८.०७ बाकी था", "hi-IN", CloseAnswer("amount", 2**63 - 1)),
    ("92233720368547758.08", None, None),
    ("₹1000000000000000000000", None, None),
    ("₹450.005 baaki", None, None),
    ("abhi pata nahi", None, CloseAnswer("unknown")),
    ("450 ya 500", None, None),
    ("450, nahi 500", "hi-IN", None),
    ("−450 बाकी था", "hi-IN", None),
    ("500 g rice", "en-IN", None),
    ("record 450 rupees", "en-IN", None),
))
def test_close_answer_reads_only_a_complete_amount_or_explicit_uncertainty(text, locale, expected):
    assert parse_close_answer(text, locale) == expected
