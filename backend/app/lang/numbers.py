"""Spoken Hindi / Hinglish / English numbers -> values.

Handles what people actually say at a shop counter:
  "do"           -> 2          "dhai sau"       -> 250
  "saade teen"   -> 3.5        "sava kilo"      -> 1.25
  "paune do sau" -> 175        "ek hazaar do sau" -> 1200
  "aadha"        -> 0.5        "paav"           -> 0.25
  "250", "2.5", "दो", "पचास" and English "two hundred" too.

Hindi numbers 1-99 are irregular (every one is its own word), so they are
listed in full, in Devanagari. Roman spellings are derived from the same list
through transliteration + phonetic keys, plus a few common variant spellings.
"""

from __future__ import annotations

from .normalize import Token, pkey
from .translit import transliterate

HINDI_1_TO_99 = (
    "एक दो तीन चार पाँच छह सात आठ नौ दस "
    "ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
    "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस "
    "इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस "
    "इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
    "इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ "
    "इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर "
    "इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी "
    "इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे "
    "इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()

# Roman spellings that the phonetic key alone does not reach.
ROMAN_VARIANTS = {
    1: ["ek", "ik", "one"], 2: ["do", "two"], 3: ["teen", "tin", "three"],
    4: ["char", "chaar", "four"], 5: ["panch", "paanch", "five"],
    6: ["chhe", "che", "chhah", "chah", "chhai", "chhah", "six"], 7: ["saat", "sat", "seven"],
    8: ["aath", "aat", "eight"], 9: ["nau", "nao", "nine"], 10: ["das", "dus", "ten"],
    11: ["gyarah", "gyara", "eleven"], 12: ["barah", "bara", "twelve"],
    13: ["terah", "tera", "thirteen"], 14: ["chaudah", "chauda", "fourteen"],
    15: ["pandrah", "pandra", "fifteen"], 16: ["solah", "sola", "sixteen"],
    17: ["satrah", "satra", "seventeen"], 18: ["atharah", "athara", "eighteen"],
    19: ["unnis", "unees", "nineteen"], 20: ["bees", "bis", "twenty"],
    25: ["pachchis", "pachis", "pacchis"], 30: ["tees", "tis", "thirty"],
    40: ["chalis", "chaalis", "forty"], 50: ["pachas", "pachaas", "fifty"],
    60: ["saath", "sixty"], 70: ["sattar", "seventy"], 80: ["assi", "eighty"],
    90: ["nabbe", "ninety"],
}

SCALES = {"sau": 100, "so": 100, "hundred": 100, "hajar": 1000, "hazar": 1000,
          "hazaar": 1000, "hajaar": 1000, "thousand": 1000, "lakh": 100000, "lac": 100000}
SCALES_HI = {"सौ": 100, "हज़ार": 1000, "हजार": 1000, "लाख": 100000}

# Words that are a quantity on their own.
FRACTIONS = {"aadha": 0.5, "aadhi": 0.5, "aadhe": 0.5, "adha": 0.5, "half": 0.5,
             "paav": 0.25, "pav": 0.25, "pau": 0.25, "quarter": 0.25,
             "pauna": 0.75, "dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "dhaee": 2.5}
FRACTIONS_HI = {"आधा": 0.5, "आधी": 0.5, "आधे": 0.5, "पाव": 0.25, "पौना": 0.75,
                "डेढ़": 1.5, "डेढ": 1.5, "ढाई": 2.5}

# Words that change the number after them: "saade teen" = 3.5.
MODIFIERS = {"sade": 0.5, "saade": 0.5, "saadhe": 0.5, "sadhe": 0.5,
             "sava": 0.25, "sawa": 0.25, "paune": -0.25}
MODIFIERS_HI = {"साढ़े": 0.5, "साढे": 0.5, "सवा": 0.25, "पौने": -0.25}

# Number words that are also everyday words ("daal do" = "put it", "saath" =
# "with", "so" = "so"). They only count as numbers when a quantity is expected.
AMBIGUOUS = {pkey("do"), pkey("saath"), pkey("so"), pkey("nau")}


def _build() -> tuple[dict[str, float], dict[str, float], dict[str, float], dict[str, float]]:
    units: dict[str, float] = {}
    for value, word in enumerate(HINDI_1_TO_99, start=1):
        units.setdefault(pkey(transliterate(word)), value)
    for value, spellings in ROMAN_VARIANTS.items():
        for s in spellings:
            units.setdefault(pkey(s), value)
    scales = {pkey(k): v for k, v in SCALES.items()}
    scales.update({pkey(transliterate(k)): v for k, v in SCALES_HI.items()})
    fractions = {pkey(k): v for k, v in FRACTIONS.items()}
    fractions.update({pkey(transliterate(k)): v for k, v in FRACTIONS_HI.items()})
    modifiers = {pkey(k): v for k, v in MODIFIERS.items()}
    modifiers.update({pkey(transliterate(k)): v for k, v in MODIFIERS_HI.items()})
    # "saath" (60) must not collide with "sat" (7): keys keep aspirates apart.
    return units, scales, fractions, modifiers


UNIT_WORDS, SCALE_WORDS, FRACTION_WORDS, MODIFIER_WORDS = _build()


def word_value(tok: Token) -> float | None:
    """Value of a single number-like token, ignoring context."""
    if tok.is_number:
        return tok.value
    for table in (UNIT_WORDS, FRACTION_WORDS):
        if tok.key in table:
            return table[tok.key]
    return None


def is_numberish(tok: Token) -> bool:
    return (
        tok.is_number
        or tok.key in UNIT_WORDS
        or tok.key in SCALE_WORDS
        or tok.key in FRACTION_WORDS
        or tok.key in MODIFIER_WORDS
    )


def read_number(tokens: list[Token], i: int) -> tuple[float, int] | None:
    """Read the number phrase starting at tokens[i].

    Returns (value, index after the phrase) or None if tokens[i] does not
    start a number. Grammar, roughly:
        number   := group (group)*            # summed: "do sau pachas" = 250
        group    := [modifier] base [scale]   # "saade teen sau" = 350
        base     := digits | unit-word | fraction-word
    """
    n = len(tokens)
    total = 0.0
    current: float | None = None
    j = i
    consumed_any = False
    while j < n:
        tok = tokens[j]
        if tok.sep:
            break
        if tok.key in MODIFIER_WORDS and not tok.is_number:
            delta = MODIFIER_WORDS[tok.key]
            if j + 1 < n and tokens[j + 1].key in SCALE_WORDS:
                # "sava sau" = 125, "dedh" style
                scale = SCALE_WORDS[tokens[j + 1].key]
                total += (1 + delta) * scale
                j += 2
                consumed_any = True
                current = None
                continue
            nxt = tokens[j + 1] if j + 1 < n else None
            base = word_value(nxt) if nxt is not None else None
            if current is not None:
                break
            if base is None:
                # "sava kilo" = 1.25, "paune kilo" = 0.75: the 1 is implied
                current = 1 + delta
                j += 1
                consumed_any = True
                continue
            current = base + delta
            j += 2
            consumed_any = True
            continue
        if tok.key in SCALE_WORDS and not tok.is_number:
            if not consumed_any and current is None:
                # a bare "sau" / "hazaar" means one hundred / one thousand
                current = 1.0
            if current is None:
                break
            total += current * SCALE_WORDS[tok.key]
            current = None
            j += 1
            consumed_any = True
            continue
        value = word_value(tok)
        if value is None:
            break
        if current is not None:
            # two bases in a row ("do teen") — stop at the first
            break
        if consumed_any and total and value >= total:
            # "hazaar 2000" style repetition; do not merge
            break
        current = value
        j += 1
        consumed_any = True
    if not consumed_any:
        return None
    if current is not None:
        total += current
    return total, j
