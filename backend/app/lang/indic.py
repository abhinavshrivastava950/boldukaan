"""Fold parallel Indic blocks into Devanagari for phonetic transliteration."""

from itertools import groupby
from unicodedata import category, decimal, normalize

from .translit import transliterate

BLOCKS = {
    0x0900: "mr", 0x0980: "bn", 0x0A00: "pa", 0x0A80: "gu",
    0x0B00: "or", 0x0B80: "ta", 0x0C00: "te", 0x0C80: "kn", 0x0D00: "ml",
}

SPECIAL = {
    "ৎ": "त्", "ৰ": "र", "ৱ": "व",
    "ୟ": "य", "ୱ": "व",
    "ൺ": "ण्", "ൻ": "न्", "ർ": "र्", "ൽ": "ल्", "ൾ": "ळ्", "ൿ": "क्",
    "ൔ": "म्", "ൕ": "य्", "ൖ": "ऴ्",
    "ਁ": "ँ", "ੰ": "ं", "ਸ਼": "श",
}


def script(ch: str) -> str | None:
    return BLOCKS.get(ord(ch) & ~0x7F) if category(ch)[0] in "LMN" else None


def _deva(run: str) -> str:
    out = []
    geminate = False
    # Unicode leaves Gurmukhi sha decomposed as sa + nukta in NFC.
    for ch in normalize("NFC", run).replace("ਸ਼", "ਸ਼"):
        if ch == "ੱ":
            geminate = True
            continue
        mapped = SPECIAL.get(ch, chr(0x0900 + (ord(ch) & 0x7F)))
        if geminate:
            out.append(mapped + "्")
            geminate = False
        out.append(mapped)
    return "".join(out)


def romanize(text: str, *, devanagari: bool = True) -> str:
    """Romanize native runs and fold decimal digits, preserving mixed text."""
    parts = []
    text = "".join(str(decimal(ch, ch)) for ch in text)
    for code, chars in groupby(text, key=script):
        run = "".join(chars)
        if code is None or (code == "mr" and not devanagari):
            parts.append(run)
            continue
        if code != "mr":
            run = _deva(run)
        parts.append(transliterate(run, drop_schwas=code in {"mr", "gu", "pa", "bn"}))
    return "".join(parts)
