"""Conservatively remove distinct counter asides while preserving spoken commands."""

from __future__ import annotations

import re

from .corrections import has_checkout_price_correction
from .items import lookup
from .lexicon import FUNCTION_KEYS, UNIT_KEYS
from .normalize import pkey, tokenize
from .numbers import is_numberish, read_number


def _pattern(expression: str) -> re.Pattern[str]:
    # Unicode word boundaries split Devanagari combining marks. Anchor on the
    # full range so an aside can never match inside a Hindi word.
    return re.compile(rf"(?<![\w\u0900-\u097f])(?:{expression})(?![\w\u0900-\u097f])", re.I)


_NUMBER = r"(?:[₹]?[0-9०-९]+(?:[.,][0-9०-९]+)*|ek|do|teen|char|chaar|paanch|panch|das|bees|pachaas|sau|dedh|dhai|aadha|paav|pav|एक|दो|तीन|चार|पाँच|पांच|दस|बीस|पचास|सौ|डेढ़|ढाई|आधा|पाव)"
_RUPEES = r"(?:rupee(?:s)?|rup(?:a?ye|ya|e)|rs\.?|रुपये|रुपए|रुपया)"
_IS = r"(?:hai|he|hain|है|हैं)"
_PRODUCT = r"[a-z\u0900-\u097f][a-z\u0900-\u097f-]*"
_UNIT = r"(?:kilo|kg|packet|packets|lit(?:er|re)|gram|piece|किलो|पैकेट|लीटर|ग्राम|पीस)"
_DEPLETED = r"(?:khatam\s+ho\s+gay[ai]|(?:खत्म|ख़त्म)\s+हो\s+(?:गया|गई))"
_ACCOUNT = _pattern(r"udhaar|udhar|उधार|jama|जमा|(?:bill|बिल)\s+(?:banao|band|bana do|banaye|बनाओ|बंद|बना दो)|(?:paise|पैसे)\s+(?:diye|de diye|दिए|दिये)|(?:stock|स्टॉक)\s+(?:jodo|likho|जोड़ो|लिखो)")
_ORDER = _pattern(rf"{_NUMBER}\s+{_UNIT}")
_REQUEST = _pattern(r"hisaab|baaki|dikhao|khol(?:o|na)|stock|kitn[aei]|हिसाब|बाकी|दिखाओ|खोलो|स्टॉक|कितन[ाेी]")
_END_OF_COMMAND = _pattern(r"likh(?:\s+do|\s+lo|o)|jama\s+(?:karo|kar do)|bill\s+(?:banao|band karo)|लिख\s+दो|लिखो|जमा\s+करो|बिल\s+बनाओ")
_HELPER_NAME = r"(?:chhotu|chotu|छोटू|छोटु)"
_CALLOUT = r"(?:are|arre|sun|suno|अरे|सुन|सुनो)"
_NAMED_HELPER = _pattern(rf"(?:{_CALLOUT}\s+)?{_HELPER_NAME}(?!\s+(?:ko|ne|को|ने)\s)")
_DATIVE = _pattern(r"ko|ne|को|ने")
_ADDRESS = rf"(?:{_HELPER_NAME}|{_CALLOUT}(?:\s+{_HELPER_NAME})?)"
_HELPER = _pattern(rf"{_ADDRESS}\s+(?!(?:ko|ne|को|ने)\s)(?:{_PRODUCT}\s+){{0,4}}?(?:de\s+de|de\s+do|le\s+aa(?:o)?|la\s+de|laa\s+de|de\s+ja|utha\s+le|दे\s+दे|दे\s+दो|ले\s+आओ?|ला\s+दे|उठा\s+ले)(?:\s+(?:jaldi|abhi|जल्दी|अभी))?")
_ATTENTION = _pattern(rf"{_ADDRESS}\s+(?:dhyan\s+kidhar\s+hai(?:\s+tera)?|idhar\s+aa(?:o)?|dhyaan\s+do|jaldi\s+kar(?:o)?|ध्यान\s+किधर\s+है(?:\s+तेरा)?|इधर\s+आओ?|जल्दी\s+कर(?:ो)?)")
_DOUBLE_CALLOUT = _pattern(r"(?:are|arre|अरे)\s+(?:sun|suno|सुन|सुनो)")
_TIME = _pattern(rf"(?:kal|parso|कल|परसों)\s+(?:aana|aa jaana|le lena|ले लेना|आना|आ जाना)|{_DEPLETED}")
_STOCK_ASIDE = _pattern(rf"(?:{_NUMBER}\s+{_UNIT}\s+)?{_PRODUCT}\s+{_DEPLETED}")
_CHANGE = _pattern(rf"(?:wo|woh|vo|वो|वह)\s+{_NUMBER}\s+{_RUPEES}\s+(?:ki|ke|ka|की|के|का)\s+{_IS}")
_NO_CHANGE = _pattern(r"(?:(?:are|arre|अरे)\s+)?(?:(?:bhai|bhaiya|भाई|भैया)\s+)?(?:khulle|khule|chhutte|खुले|खुल्ले|छुट्टे)\s+(?:nahi|nahin|नहीं)\s+(?:hai|he|hain|है|हैं)(?:\s+(?:abhi|अभी))?")
_PRICE_QUOTE = _pattern(rf"{_PRODUCT}\s+(?:(?:ab|aab|अब)\s+)?{_NUMBER}\s+(?:{_RUPEES}\s+)?(?:ka|ki|ke|का|की|के)\s+(?:ho\s+gay[aei]|हो\s+गया|हो\s+गई)(?:\s+{_IS})?")
_PRICE_QUESTION = _pattern(rf"(?:(?:bhaiya|bhaiyya|भैया)\s+)?{_PRODUCT}\s+(?:kitne|kitni|कितने|कितनी)\s+(?:ka|ki|का|की)\s+{_IS}")
_WAIT_PRICE = _pattern(rf"(?:are|arre|अरे)\s+(?:ruko|रुको)\s+{_NUMBER}\s+(?:ka|ki|का|की)\s+{_IS}")
_RESUME = _pattern(r"(?:ha|haan|han|हाँ|हां)\s+(?:to|तो|kaha\s+tha\s+(?:me|main|mein)|कहाँ\s+था\s+मैं)|(?:kaha\s+tha\s+(?:me|main|mein)|कहाँ\s+था\s+मैं)")
_REPEAT_JAMA = _pattern(rf"(?:ha|haan|han|हाँ|हां)\s+((?:{_NUMBER}\s+){{1,3}})(?:jama|जमा)\s*[.।!?]*$")
_TIME_WORDS = {pkey(word) for word in "minute minutes min second seconds din day days baje ghanta ghante hour hours hafta kal parso ab abhi".split()}


def _subtract(text: str, spans: list[tuple[int, int]]) -> tuple[str, list[str]]:
    pieces, fragments = [], []
    cursor = 0
    for start, end in sorted(spans):
        if start < cursor:
            continue
        pieces.append(text[cursor:start])
        fragments.append(text[start:end])
        cursor = end
    pieces.append(text[cursor:])
    clean = " ".join(" ".join(pieces).split())
    clean = re.sub(r"(?:[.,।;!?]\s*){2,}", ", ", clean).strip(" ,.;!?।")
    return clean, fragments


def _starts_with_item(text: str) -> bool:
    tokens = tokenize(text.strip(" ,.;!?।"))
    clause = tokens[:next((i for i, token in enumerate(tokens) if token.sep), len(tokens))]
    if not clause:
        return False
    if lookup(clause):
        return True
    quantity = read_number(clause, 0)
    if quantity is None or quantity[0] <= 0 or quantity[1] >= len(clause):
        return False
    index = quantity[1]
    if clause[index].key in UNIT_KEYS:
        index += 1
    if index == len(clause):
        return False
    item = clause[index]
    return bool(item.key and not is_numberish(item) and item.key not in FUNCTION_KEYS
                and item.key not in UNIT_KEYS and item.key not in _TIME_WORDS)


def split_chatter(text: str) -> tuple[str, list[str], bool]:
    """Return the remaining command, exact removed fragments, and a noise flag."""
    helpers = [match for match in _HELPER.finditer(text)
               if _NAMED_HELPER.match(match[0])
               or not (_ACCOUNT.search(match[0]) or _ORDER.search(match[0]) or _DATIVE.search(match[0]))]
    helpers += list(_ATTENTION.finditer(text))
    helpers += [match for match in _DOUBLE_CALLOUT.finditer(text)
                if _starts_with_item(text[match.end():])
                and not any(other.start() <= match.start() < other.end() for other in helpers)]
    quotes = list(_PRICE_QUOTE.finditer(text))
    resuming = list(_RESUME.finditer(text))
    accounting = bool(_ACCOUNT.search(text))

    # A standalone price enquiry stays a command. A clear price change report
    # or helper instruction only counts as conversation when nothing remains
    # that resembles a separate accounting command or item order.
    asides = helpers + quotes
    if accounting or helpers or quotes or resuming:
        asides += list(_CHANGE.finditer(text)) + list(_NO_CHANGE.finditer(text))
        asides += list(_STOCK_ASIDE.finditer(text))
    if accounting or resuming:
        asides += list(_PRICE_QUESTION.finditer(text))
        if wait_quotes := list(_WAIT_PRICE.finditer(text)):
            asides += wait_quotes[:-1] if has_checkout_price_correction(text) else wait_quotes
    if not asides:
        if _TIME.fullmatch(text.strip(" .!।?")):
            return "", [text.strip()], True
        return text, [], False

    spans = [match.span() for match in asides + resuming]
    for aside in _TIME.finditer(text):
        if any(match.end() <= aside.start() for match in asides):
            spans.append(aside.span())
    repeat = _REPEAT_JAMA.search(text)
    payment_end = _END_OF_COMMAND.search(text)
    if repeat and payment_end and payment_end.end() < repeat.start():
        amount = " ".join(repeat[1].split())
        if _pattern(rf"{re.escape(amount)}\s+(?:{_RUPEES}\s+)?(?:jama|जमा)").search(text[:payment_end.end()]):
            spans.append(repeat.span())

    clean, fragments = _subtract(text, spans)
    has_command = _ACCOUNT.search(clean) or _ORDER.search(clean) or _REQUEST.search(clean) or (helpers and _starts_with_item(clean))
    if not clean or ((helpers or quotes) and not has_command):
        return "", [text.strip()] if text.strip() else [], True
    return clean, fragments, False
