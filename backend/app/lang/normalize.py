"""Turn a raw transcript into tokens the parser can match.

Two ideas make mixed Hindi / Hinglish / English speech matchable:

1. Everything becomes Roman (see translit.py), so "चीनी", "cheeni" and "chini"
   are all Roman strings.
2. Each token gets a phonetic *key* that forgives the usual spelling drift in
   Roman Hindi: long vowels (aa/a, ee/i, oo/u), doubled letters, w/v, z/j,
   ai/e, au/o and a trailing h. So "cheeni", "chini" and "चीनी" share one key.
   Aspirates are kept apart on purpose: "saat" (7) and "saath" (60) must stay
   different numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .translit import has_devanagari, transliterate

# Separators between items: punctuation and the words for "and".
SEPARATOR_WORDS = {"aur", "and", "or", "plus", "phir", "fir", "tatha", "evam"}

_FRACTION_CHARS = {"½": " 0.5 ", "¼": " 0.25 ", "¾": " 0.75 "}


@dataclass
class Token:
    raw: str            # the token as spoken (may be Devanagari)
    roman: str          # Roman form, lower case
    key: str            # phonetic key
    is_number: bool = False
    value: float | None = None
    sep: bool = False   # an item separator ("," or "aur")
    tags: set[str] = field(default_factory=set)

    def __repr__(self) -> str:  # compact for test output
        return f"<{self.roman}>"


def pkey(word: str) -> str:
    """Phonetic key of one Roman word."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return ""
    # Digraphs first, so "ch" is not split into c + h.
    for src, dst in (
        ("chh", "C"), ("ch", "C"), ("sh", "S"), ("kh", "K"), ("gh", "G"),
        ("jh", "J"), ("th", "T"), ("dh", "D"), ("ph", "f"), ("bh", "B"),
    ):
        w = w.replace(src, dst)
    for src, dst in (("ck", "k"), ("q", "k"), ("c", "k"), ("x", "ks"), ("w", "v"), ("z", "j")):
        w = w.replace(src, dst)
    for src, dst in (
        ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
        ("ai", "e"), ("ei", "e"), ("ay", "e"), ("au", "o"), ("ou", "o"),
    ):
        w = w.replace(src, dst)
    w = re.sub(r"(.)\1+", r"\1", w)          # doubled letters
    if len(w) > 2 and w.endswith("h"):       # trailing h: "barah" ~ "bara"
        w = w[:-1]
    if len(w) > 2 and w.endswith("y"):       # "sunny" ~ "suni"
        w = w[:-1] + "i"
    return w


def _prepare(text: str) -> str:
    """Script and punctuation clean-up before splitting into words."""
    for ch, rep in _FRACTION_CHARS.items():
        text = text.replace(ch, rep)
    # "₹50", "Rs.50", "rs 50" -> "50 rupaye": the currency word goes after the
    # number, the way it is spoken, so "₹50 ka tel" stays an amount.
    text = re.sub(r"(?:₹|\b[Rr][Ss]\.?)\s*(\d(?:[\d,]*\d)?(?:\.\d+)?)", r" \1 rupaye ", text)
    text = text.replace("₹", " rupaye ")
    if has_devanagari(text):
        text = transliterate(text)
    text = text.lower()
    # "1,200" -> "1200" (Indian grouping too: "1,20,000")
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)
    text = re.sub(r"(?<=\d),(?=\d{2}(,\d{2})*,\d{3}\b)", "", text)
    # "1/2" -> "0.5", "1/4" -> "0.25"
    text = re.sub(r"\b1/2\b", " 0.5 ", text)
    text = re.sub(r"\b1/4\b", " 0.25 ", text)
    text = re.sub(r"\b3/4\b", " 0.75 ", text)
    # "500rs", "200/-", "2kg" -> split number from unit
    text = re.sub(r"(\d)(/-)", r"\1 ", text)
    text = re.sub(r"(\d)([a-z])", r"\1 \2", text)
    text = re.sub(r"([a-z])(\d)", r"\1 \2", text)
    # Hyphenated brand names are one word ("parle-g" -> "parleg"), other
    # punctuation separates words.
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", "", text)
    text = re.sub(r"[,;\n]+", " , ", text)
    text = re.sub(r"(?<!\d)\.(?!\d)", " , ", text)
    text = re.sub(r"[!?\"'()\[\]{}:|*#@&+]", " ", text)
    return text


def tokenize(text: str) -> list[Token]:
    """Split a transcript into Tokens (Roman form, key, numeric value)."""
    tokens: list[Token] = []
    for raw_word in text.split():
        words = _prepare(raw_word).split()
        made: list[Token] = []
        for word in words:
            if word == ",":
                if (tokens or made) and not (made or tokens)[-1].sep:
                    made.append(Token(",", ",", ",", sep=True))
                continue
            if re.fullmatch(r"\d+(\.\d+)?", word):
                made.append(Token(word, word, word, is_number=True, value=float(word)))
                continue
            word = word.strip("-.")
            if not word:
                continue
            tok = Token(word, word, pkey(word))
            if word in SEPARATOR_WORDS:
                tok.sep = True
            made.append(tok)
        # Keep the spoken (often Devanagari) spelling, so a new customer's
        # name can be stored and read aloud in their own script.
        words_only = [t for t in made if not t.sep]
        if len(words_only) == 1:
            words_only[0].raw = raw_word.strip(",.।?!")
        tokens.extend(made)
    while tokens and tokens[-1].sep:
        tokens.pop()
    while tokens and tokens[0].sep:
        tokens.pop(0)
    return tokens


def canonical(text: str) -> str:
    """Roman, lower-case, single-spaced form of a transcript (for logs/tests)."""
    return " ".join(t.roman for t in tokenize(text) if not (t.sep and t.roman == ","))
