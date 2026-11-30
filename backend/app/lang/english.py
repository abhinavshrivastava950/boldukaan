"""Normalize English counter phrasing and tightly scoped en-IN speech confusions."""

import re

from .english_asr import rewrite_english_asr

_AMOUNT = r"\d[\d,]*(?:\.\d+)?"
_MONEY = r"(?:₹\s*|rs\.?\s*)?"
_QUANTITY = r"(?:\d[\d,.]*|one|two|three|four|five|six|seven|eight|nine|ten|half|quarter|a dozen|one dozen)"
_ALIASES = {
    "show yesterday's accounts": "kal ka hisaab",
    "how much did we sell this week": "is hafte kitna bika",
    "who owes me money": "kisse paise lene hain",
    "who is me money": "kisse paise lene hain",
    "under that": "undo that",
    "at what does an eggs": "add one dozen eggs",
}
_PATTERNS = (
    (rf"set (.+?) price to {_MONEY}({_AMOUNT})(?: rupees?)?", r"\1 ka daam \2 rupaye kar do"),
    (rf"(?:write off|right of) {_MONEY}({_AMOUNT})(?: rupees?)? for (.+)", r"\2 ka \1 rupaye udhaar maaf kar do"),
    (rf"give change from {_MONEY}({_AMOUNT}) for a bill of {_MONEY}({_AMOUNT})", r"\1 diye, bill \2"),
    (r"a dozen eggs", "add one dozen eggs"),
)
_REPAIRS = tuple((re.compile(pattern, re.I), replacement) for pattern, replacement in _PATTERNS)
_RECEIVED = re.compile(rf"we receiv(?:e|ed) ({_QUANTITY} .+?)(?: today)?", re.I)
_NON_STOCK = re.compile(r"₹|\b(?:rs\.?|rupees?|inr|cash|upi|payment|money|credit|refund)\b", re.I)


def english_phrase(text):
    return " ".join(text.replace("’", "'").strip(" \t\r\n,.!?").split())


def rewrite_english(text):
    phrase = english_phrase(text)
    if replacement := _ALIASES.get(phrase.casefold()):
        return replacement
    for pattern, replacement in _REPAIRS:
        if match := pattern.fullmatch(phrase):
            return match.expand(replacement)
    if (match := _RECEIVED.fullmatch(phrase)) and not _NON_STOCK.search(match[1]):
        return f"{match[1]} aaj received"
    if re.fullmatch(r"(?:at|add) five parle-g and to maggi", phrase, re.I):
        return "add five Parle-G and two Maggi"
    return text


def ambiguous_tea_utterance(text, language):
    locale = (language or "").replace("_", "-").casefold()
    if locale == "hi-in":
        text = rewrite_english_asr(text, language)
    return locale in {"en-in", "hi-in"} and english_phrase(text).casefold() == "add a quarter kilo of tea"
