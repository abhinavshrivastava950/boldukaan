import pytest

from app.eval import run
from app.lang.normalize import pkey, tokenize
from app.lang.numbers import read_number
from app.lang.translit import transliterate


@pytest.mark.parametrize("deva, roman", [
    ("रमेश", "ramesh"), ("सीता", "seetaa"), ("कितना", "kitnaa"), ("सबसे", "sabse"),
    ("खाते", "khaate"), ("उधार", "udhaar"), ("पाँच", "paanch"), ("नमक", "namak"),
    ("समझना", "samajhnaa"), ("अदरक", "adrak"),
])
def test_transliteration_drops_schwa_like_speakers_do(deva, roman):
    assert transliterate(deva) == roman


def test_phonetic_key_forgives_spelling_but_keeps_aspirates():
    assert pkey("cheeni") == pkey("chini") == pkey(transliterate("चीनी"))
    assert pkey("udhaar") == pkey("udhar")
    assert pkey("saat") != pkey("saath")  # 7 and 60 must stay different


@pytest.mark.parametrize("words, value", [
    ("do", 2), ("250", 250), ("2.5", 2.5), ("dhai sau", 250), ("dedh sau", 150),
    ("saade teen", 3.5), ("sava do", 2.25), ("paune do sau", 175), ("sava sau", 125),
    ("do sau pachas", 250), ("ek hazaar do sau", 1200), ("aadha", 0.5), ("paav", 0.25),
    ("उनचास", 49), ("निन्यानवे", 99), ("पचहत्तर", 75), ("दो सौ", 200), ("साढ़े तीन", 3.5),
    ("two hundred", 200), ("1,200", 1200), ("1,20,000", 120000), ("sava", 1.25),
])
def test_spoken_numbers(words, value):
    got = read_number(tokenize(words), 0)
    assert got is not None and got[0] == pytest.approx(value)


def test_hindi_numbers_1_to_99_are_all_distinct():
    from app.lang.numbers import HINDI_1_TO_99
    values = [read_number(tokenize(w), 0)[0] for w in HINDI_1_TO_99]
    assert values == list(range(1, 100))


def test_counter_phrases_are_understood():
    passed, total, failures = run(verbose=False)
    assert not failures, "\n".join(failures)
    assert total >= 60
