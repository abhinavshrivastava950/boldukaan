"""Devanagari -> Roman transliteration for shop speech.

Chrome's hi-IN recogniser returns Hindi words in Devanagari ("दो किलो आटा") and
English or brand words in either script ("सर्फ", "Surf"). The parser works on
one Roman form, so everything is converted here first.

This is a phonetic, matching-oriented transliteration, not a scholarly one:
  * the inherent vowel is written as "a" and dropped where Hindi speakers drop it
    (schwa deletion), so "रमेश" -> "ramesh", "कितना" -> "kitnaa", "सबसे" -> "sabse";
  * nasal marks become "n" ("पाँच" -> "paanch").
"""

from __future__ import annotations

VIRAMA = "्"
NUKTA = "़"

INDEPENDENT_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ऎ": "e", "ए": "e", "ऐ": "ai", "ऒ": "o", "ओ": "o",
    "औ": "au", "ऑ": "o", "ऍ": "e",
}

MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ॉ": "o", "ॅ": "e", "ॆ": "e", "ॊ": "o",
}

CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ऱ": "r", "ल": "l", "ळ": "l", "ऴ": "zh", "व": "v", "ऩ": "n",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "ॻ": "g", "ॼ": "j", "ॾ": "d", "ॿ": "b",  # Sindhi implosives
}

# Consonant + nukta, both precomposed and as base + combining nukta.
NUKTA_FORMS = {
    "क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f", "य": "y",
}
PRECOMPOSED_NUKTA = {
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z",
    "ड़": "d", "ढ़": "dh", "फ़": "f", "य़": "y",
}

SIGNS = {"ं": "n", "ँ": "n", "ः": "h"}  # anusvara, chandrabindu, visarga
DIGITS = {chr(0x0966 + i): str(i) for i in range(10)}
PUNCT = {"।": ".", "॥": "."}  # danda, double danda
LOANWORDS = {"कस्टमर": "customer", "ऑटो": "auto"}


def is_devanagari(ch: str) -> bool:
    return "ऀ" <= ch <= "ॿ"


def has_devanagari(text: str) -> bool:
    return any(is_devanagari(c) for c in text)


def _word_units(word: str) -> list[list[str]]:
    """Split one Devanagari word into syllable units [consonants, vowel, kind].

    kind is "inherent" (an unwritten "a"), "explicit" (a written vowel) or
    "none" (a dead consonant before a virama / at the end of a cluster).
    """
    units: list[list[str]] = []
    i, n = 0, len(word)
    while i < n:
        ch = word[i]
        if ch in PRECOMPOSED_NUKTA or ch in CONSONANTS:
            if ch in PRECOMPOSED_NUKTA:
                cons = PRECOMPOSED_NUKTA[ch]
            elif i + 1 < n and word[i + 1] == NUKTA and ch in NUKTA_FORMS:
                cons = NUKTA_FORMS[ch]
                i += 1
            else:
                cons = CONSONANTS[ch]
            i += 1
            nxt = word[i] if i < n else ""
            if nxt == NUKTA:  # stray nukta on a letter we do not special-case
                i += 1
                nxt = word[i] if i < n else ""
            if nxt == VIRAMA:
                i += 1
                units.append([cons, "", "none"])
            elif nxt in MATRAS:
                i += 1
                units.append([cons, MATRAS[nxt], "explicit"])
            else:
                units.append([cons, "a", "inherent"])
        elif ch in INDEPENDENT_VOWELS:
            units.append(["", INDEPENDENT_VOWELS[ch], "explicit"])
            i += 1
        elif ch in SIGNS:
            if units:
                units[-1][1] += SIGNS[ch]
            i += 1
        elif ch in DIGITS:
            units.append([DIGITS[ch], "", "none"])
            i += 1
        else:
            i += 1  # zero-width joiners and other marks
    return units


def _delete_schwas(units: list[list[str]]) -> None:
    """Hindi schwa deletion, simplified.

    The word-final inherent "a" is dropped in words of two or more syllables.
    A medial inherent "a" is dropped when it sits between two pronounced
    vowels (V C a C V), scanning right to left so two neighbours are never
    both dropped.
    """
    if len(units) >= 2 and units[-1][2] == "inherent" and units[-1][1] == "a":
        units[-1][1] = ""
        units[-1][2] = "none"
    for i in range(len(units) - 2, 0, -1):
        cur, prev, nxt = units[i], units[i - 1], units[i + 1]
        if cur[2] == "inherent" and cur[1] == "a" and prev[1] != "" and nxt[1] != "":
            cur[1] = ""
            cur[2] = "none"


def _translit_word(word: str, drop_schwas: bool) -> str:
    if word in LOANWORDS:
        return LOANWORDS[word]
    units = _word_units(word)
    if drop_schwas:
        _delete_schwas(units)
    return "".join(c + v for c, v, _ in units)


def transliterate(text: str, *, drop_schwas: bool = True) -> str:
    """Convert every Devanagari run in `text` to Roman; leave the rest as is."""
    out: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            out.append(_translit_word("".join(buf), drop_schwas))
            buf.clear()

    for ch in text:
        if ch in PUNCT:
            flush()
            out.append(PUNCT[ch])
        elif is_devanagari(ch) or ch in ("‌", "‍"):
            buf.append(ch)
        else:
            flush()
            out.append(ch)
    flush()
    return "".join(out)
