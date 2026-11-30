"""Recognize amount-only khata commands while preserving the full spoken name."""

import re
from dataclasses import replace

from . import Feature
from ..lang.english_asr import fold_english_cardinals
from ..lang.lexicon import CONCEPTS, FUNCTION_KEYS, UNIT_KEYS, tags_for
from ..lang.normalize import tokenize
from ..lang.numbers import FRACTION_WORDS, MODIFIER_WORDS, SCALE_WORDS, UNIT_WORDS, is_numberish, read_number
from ..lang.parse import CustomerRef, Parse, pretty_name


def _terms(*phrases: str) -> str:
    return "(?:" + "|".join(re.escape(" ".join(token.key for token in tokenize(phrase))) for phrase in phrases) + ")"


_NAME = r"(?P<name>[a-zA-Z]+(?: [a-zA-Z]+){0,4}?)"
_NUMBERS = "|".join(sorted(UNIT_WORDS.keys() | SCALE_WORDS.keys() | FRACTION_WORDS.keys() | MODIFIER_WORDS.keys()))
_NUMBER = rf"(?:\d+(?:\.\d+)?|{_NUMBERS})"
_AMOUNT = rf"(?P<amount>{_NUMBER}(?: {_NUMBER}){{0,5}}(?: {_terms(*CONCEPTS['MONEY'])})?)"
_RECIPIENT = _terms("ko", "ka", "ke liye", "khe", "खे", "ge", "ಗೆ")
_ACCOUNT = _terms("ke naam", "ke khate mein", "ke khaate mein", "ke account mein", "ke upar")
_ACCOUNT_WRITE = _terms("khata mein", "khate mein", "khaate mein", "account mein")
_CREDIT = _terms("udhaar", "udhar", "udhaari", "credit")
_WRITE = _terms("likho", "likh do", "likhiye", "likh dena", "daal do", "dalo", "darj karo", "jod do",
                "jodo", "add karo", "chadha do", "chadhao", "darj kijiye")
_GIVE = _terms("diya", "diye", "de do", "diya tha")
_GOODS = _terms("ka saaman", "ka samaan", "ka maal")
_COLLECT = _terms("lene hain", "lene hai", "lene baaki hain")
_ADD_EN = _terms("add", "put", "write", "charge", "record")
_ACCOUNT_EN = _terms("account", "tab", "khata")
_DUE_EN = _terms("owe", "owes")
_COURTESY = {token.key for token in tokenize("please plz zara प्लीज कृपया")}
_NOT_A_NAME = {token.key for token in tokenize("on owes more extra pehle prior purana naya naam khata balance khe खे ge")}

_PATTERNS = tuple(re.compile(pattern) for pattern in (
    rf"{_NAME}(?: {_RECIPIENT})? {_AMOUNT} {_CREDIT}(?: (?:{_WRITE}|{_GIVE}))?",
    rf"{_NAME}(?: {_RECIPIENT})? {_AMOUNT} {_ACCOUNT_WRITE} {_WRITE}",
    rf"{_NAME} {_ACCOUNT} {_AMOUNT}(?: {_WRITE})?",
    rf"{_AMOUNT} {_NAME} {_ACCOUNT}(?: {_WRITE})?",
    rf"{_AMOUNT} {_NAME}(?: {_RECIPIENT})? {_CREDIT}(?: {_WRITE})?",
    rf"{_AMOUNT} {_NAME}(?: {_RECIPIENT})? {_ACCOUNT_WRITE} {_WRITE}",
    rf"{_NAME} {_RECIPIENT} {_CREDIT} {_AMOUNT}(?: {_WRITE})?",
    rf"{_NAME} {_terms('ka', 'ke naam')} {_AMOUNT} {_terms('chadha do', 'chadhao')}",
    rf"{_NAME} {_terms('se')} {_AMOUNT} {_COLLECT}",
    rf"{_NAME} {_terms('ko')} {_AMOUNT} {_GOODS} {_CREDIT} {_GIVE}",
    rf"{_ADD_EN} {_AMOUNT} {_terms('on', 'to', 'in')} {_NAME} {_terms('s')} {_ACCOUNT_EN}",
    rf"{_ADD_EN} {_AMOUNT} {_terms('credit to')} {_NAME}",
    rf"{_NAME} {_DUE_EN} {_AMOUNT} {_terms('more', 'extra')}",
))


def _span(match, group: str, tokens):
    start = match.string[:match.start(group)].count(" ")
    end = start + match[group].count(" ") + 1
    return tokens[start:end]


class EverydayUdhaarFeature(Feature):
    name = "everyday_udhaar"

    def detect(self, u):
        literal = self._parse(u, u.text)
        if not u.normalized or u.normalized == u.text:
            return literal
        normalized = self._parse(u, u.normalized)
        if literal and (normalized is None or literal.amount == normalized.amount):
            # Preserve the spoken name unless regional number normalization changes the amount.
            return literal
        return normalized

    def _parse(self, u, text):
        text = re.sub(r"(?<=[A-Za-z])['’]s\b", " s", text, flags=re.IGNORECASE)
        words = tokenize(fold_english_cardinals(text))
        if any(word.sep for word in words) or not words:
            return None
        while words and words[0].key in _COURTESY:
            words.pop(0)
        while words and words[-1].key in _COURTESY:
            words.pop()
        sentence = " ".join(word.key for word in words)
        for pattern in _PATTERNS:
            if not (match := pattern.fullmatch(sentence)):
                continue
            amount_words = _span(match, "amount", words)
            if "MONEY" in tags_for(amount_words[-1].key):
                amount_words.pop()
            amount = read_number(amount_words, 0)
            if amount is None or amount[1] != len(amount_words):
                continue
            named = _span(match, "name", words)
            ids, name = u.m.spoken_customer(" ".join(word.raw for word in named))
            if not name or (not ids and any(
                word.key in FUNCTION_KEYS or word.key in UNIT_KEYS or word.key in _NOT_A_NAME
                or is_numberish(word) for word in name
            )):
                continue
            ref = CustomerRef(ids, pretty_name(name), " ".join(word.raw for word in name))
            return replace(u.core, intent="credit_amount", confidence=1, items=[], product_ids=[],
                           customer=ref if ids else None, new_name=None if ids else ref,
                           amount=amount[0], extra={"strong": True})
        return None


FEATURE = EverydayUdhaarFeature()
