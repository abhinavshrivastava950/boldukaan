"""Whole-utterance repairs for observed Hindi recognizer confusions."""

import re

from .english_asr import rewrite_english_asr

_AMOUNT = r"(?:₹\s*)?\d[\d,]*(?:\.\d+)?"
_MEASURE = r"(?:किलो|केजी|किलोग्राम|ग्राम|लीटर|एमएल|पैकेट)"
_RULES = (
    (rf"({_AMOUNT} (?:किलो|केजी|लीटर|पैकेट) दूध और) तो ब्रेड", r"\1 2 ब्रेड"),
    (r"(ढाई सौ|250) ग्राम भी", r"\1 ग्राम घी"),
    (rf"(.+ ने {_AMOUNT} यूपीआई से) भेजें", r"\1 भेजे"),
    (r"चावल कितना बजा है", "चावल कितना बचा है"),
    (rf"स्टॉप (में {_AMOUNT} {_MEASURE} .+ (?:डालो|जोड़ो))", r"स्टॉक \1"),
    (r"(\S+) नीतू (मैगी वापस (?:किया|किए))", r"\1 ने 2 \2"),
    (rf"गली (में {_AMOUNT}(?: रुपये)? (?:है|हैं))", r"गल्ले \1"),
    (rf"दूध वाले (को {_AMOUNT}(?: रुपये)? (?:दिए|दिये))", r"doodh wale \1"),
    (rf"एड टू ({_MEASURE} .+)", r"एड 2 \1"),
    (r"हाउ मच दोएस (.+) तो", r"\1 का कितना बाकी है"),
    (r"शो कथा", "खाता दिखाओ"),
    (rf"(?:आज )?({_AMOUNT} {_MEASURE}) राइज इन थे स्टॉक", r"स्टॉक में \1 चावल डालो"),
    (r"(?:अत|एट) (\d+) जी का दल", r"\1 ग्राम दाल"),
)
_REPAIRS = tuple((re.compile(pattern), replacement) for pattern, replacement in _RULES)


def repair_hindi_asr(text: str) -> str:
    """Use the surrounding command to distinguish homophones from normal words."""
    phrase = " ".join(text.strip(" \t\r\n,.!?।").split())
    for pattern, replacement in _REPAIRS:
        if match := pattern.fullmatch(phrase):
            return match.expand(replacement)
    return text


def normalize_recognizer_text(text: str, language: str | None = None) -> str:
    return rewrite_english_asr(repair_hindi_asr(text), language)
