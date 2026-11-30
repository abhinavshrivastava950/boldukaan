"""Read an amount or explicit uncertainty in a pending close question."""

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Literal

from .english_asr import fold_english_cardinals
from .indic import romanize
from .langs import rewrite
from .normalize import tokenize
from .numbers import read_number


@dataclass(frozen=True)
class CloseAnswer:
    kind: Literal["amount", "unknown"]
    amount_paise: int | None = None


_UNKNOWN = (
    "abhi pata nahi|pata nahi|pata nahi hai|nahi pata|mujhe pata nahi|yaad nahi|yaad nahi hai|maloom nahi"
    "|अभी पता नहीं|पता नहीं|पता नहीं है|नहीं पता|मुझे पता नहीं|याद नहीं|याद नहीं है|याद नहीं आ रहा|मालूम नहीं"
    "|don't know|dont know|i don't know|i do not know|not sure|i'm not sure|i am not sure|can't remember"
    "|dont remember|i don't remember|डोंट नो|नॉट श्योर"
    "|ખબર નથી|મને ખબર નથી|હમણાં ખબર નથી|યાદ નથી|khabar nathi|mane khabar nathi|yaad nathi"
    "|माहीत नाही|माहित नाही|आठवत नाही|मला माहीत नाही|mahit nahi|maahit naahi|aathavat nahi"
    "|ಗೊತ್ತಿಲ್ಲ|ನನಗೆ ಗೊತ್ತಿಲ್ಲ|ಈಗ ಗೊತ್ತಿಲ್ಲ|ನೆನಪಿಲ್ಲ|gottilla|nanage gottilla|nenapilla"
    "|खबर कोन्हे|मूंखे खबर कोन्हे|यादि कोन्हे|khabar konhe|munkhe khabar konhe|yaadi konhe"
    "|தெரியாது|தெரியவில்லை|எனக்குத் தெரியாது|இப்போ தெரியாது|ஞாபகம் இல்லை|theriyadhu|theriyaathu|nyaabagam illai"
    "|জানি না|এখন জানি না|মনে নেই|jani na|ekhon jani na|mone nei"
    "|తెలియదు|నాకు తెలియదు|ఇప్పుడు తెలియదు|గుర్తు లేదు|teliyadu|naaku teliyadu|gurtu ledu"
    "|ਪਤਾ ਨਹੀਂ|ਮੈਨੂੰ ਪਤਾ ਨਹੀਂ|ਯਾਦ ਨਹੀਂ|pata nahi|mainu pata nahi|yaad nahin"
    "|അറിയില്ല|എനിക്ക് അറിയില്ല|ഓർമ്മയില്ല|ariyilla|enikku ariyilla|ormayilla"
    "|पतो कोनी|म्हने पतो कोनी|याद कोनी|pato koni|mhane pato koni|yaad koni"
)

_QUALIFIERS = (
    "pehle pahle baaki baki bacha bache tha thi the hai hain uska uske paas rupaye rupees rs"
    " earlier before previous previously balance outstanding left was were he she they had"
    " पहले बाकी बाक़ी बाकीथा बचा बचे था थी थे है हैं उसके उसका पास रुपये रुपए"
    " પહેલાં પહેલા બાકી હતા હતું હતી રૂપિયા pehla pahela hata hatu hati rupiya"
    " पूर्वी आधीचे बाकी शिल्लक होते होता होती रुपये purvi shillak hote hota hoti"
    " ಮೊದಲು ಬಾಕಿ ಇತ್ತು ಉಳಿದಿತ್ತು ರೂಪಾಯಿ modalu baaki ittu ulidittu roopayi"
    " पहिरियां बाक़ी बाकी हुआ हुया हूआ रुपिया pahiriya huya hua"
    " முன்பு முன்னாடி பாக்கி மீதி இருந்தது ரூபாய் munbu munnaadi baakki meethi irundhadhu roobai"
    " আগে বাকি ছিল ছিলো টাকা aage age baki chhilo chilo taka"
    " ముందు బాకీ ఉంది ఉన్నాయి మిగిలింది రూపాయలు mundu baaki undi unnayi migilindi roopaayalu"
    " ਪਹਿਲਾਂ ਬਾਕੀ ਸਨ ਸੀ ਰੁਪਏ pehlaan pehlan san si rupaye"
    " മുമ്പ് ബാക്കി ഉണ്ടായിരുന്നു രൂപ mumpu munpu baakki undaayirunnu roopa"
    " पैलां पैला बाकी थो थी रुपिया pailaan paila tho thi"
)

_LOCAL_HUNDREDS = {
    "ನಾನೂರ": "4 sau", "ನಾನೂರಾ": "4 sau",
    "நானூற்று": "4 sau", "நானூத்தி": "4 sau",
    "നാനൂറ്റി": "4 sau", "naanootti": "4 sau",
}
_LOCAL_HUNDRED = re.compile(r"(?<!\S)(?:" + "|".join(_LOCAL_HUNDREDS) + r")(?!\S)")
_SIGNED_AMOUNT = re.compile(r"[-−–—]\s*[₹\d]")


def _variants(text: str):
    return {text, romanize(text), rewrite(text)}


_UNKNOWN_KEYS = {tuple(token.key for token in tokenize(variant))
                 for phrase in _UNKNOWN.split("|") for variant in _variants(phrase)}
_QUALIFIER_KEYS = {token.key for word in _QUALIFIERS.split() for variant in _variants(word)
                   for token in tokenize(variant) if not token.sep and not token.is_number}
# Hindi aadhi and Telugu/Marathi variants can be real fractions. Let the
# number parser see them instead of treating them as balance qualifiers.
_QUALIFIER_KEYS -= {token.key for token in tokenize("aadha aadhi aadhe half quarter")}


def parse_close_answer(text: str, language: str | None = None) -> CloseAnswer | None:
    """Require a complete answer. Reject foreign clauses and competing amounts."""
    cleaned = text.strip(" \t\r\n,.!?।").replace("’", "'")
    if _SIGNED_AMOUNT.search(cleaned):
        return None
    cleaned = _LOCAL_HUNDRED.sub(lambda match: _LOCAL_HUNDREDS[match[0]], cleaned)
    words = tokenize(fold_english_cardinals(rewrite(cleaned, language)))
    if not words or any(word.sep for word in words):
        return None
    if tuple(word.key for word in words) in _UNKNOWN_KEYS:
        return CloseAnswer("unknown")

    start = next((index for index, word in enumerate(words) if word.key not in _QUALIFIER_KEYS), len(words))
    if not (number := read_number(words, start)):
        return None
    value, end = number
    if any(word.key not in _QUALIFIER_KEYS for word in words[end:]):
        return None
    rupees = words[start].roman if end == start + 1 and words[start].is_number else str(value)
    paise = Decimal(rupees) * 100
    if not paise.is_finite() or not 0 <= paise <= 2**63 - 1 or paise % 1:
        return None
    return CloseAnswer("amount", int(paise))
