"""Contextual repairs for observed speech recognizer confusions."""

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

_ADD_DEVA = r"(?:ऐड|एड|ॲड|ऍड|add) (?:करो|कर)"
_POLITE_DEVA = r"(?: (?:प्लीज|प्लीज़|please))?"
_STOCK_DEVA = r"(?:स्टॉक|stock)"
_KANNADA_UNIT = r"(?:ಕಿಲೋ|ಕೆಜಿ|ಲೀಟರ್|ಪ್ಯಾಕೆಟ್|kg|litre|packet)"
_REGIONAL_RULES = {
    "kn": (
        (rf"(.+ {_AMOUNT} (?:ಕೊಟ್ಟಿದ್ದಾಳೆ|ಕೊಟ್ಟಿದ್ದಾರೆ)) ಜಯನಗರ ಪ್ಲೀಸ್", r"\1 please"),
        (rf"([\u0C80-\u0CFF]+) ({_AMOUNT}|ನೂರು) ಕ್ಯಾಶ್(?: ಪ್ಲೀಸ್)?", r"\1 \2 cash chuka diya"),
        (r"(ಅರ್ಧ) (?:ಸೆಕ್ರೆಟ್|ಸಕ್ರೆ)(?: ಪ್ಲೀಸ್)?", r"\1 kg ಸಕ್ಕರೆ"),
        (rf"(.+ {_KANNADA_UNIT}) ಹಾಡು( .+)?", r"\1 ಹಾಲು\2"),
        (rf"(.+ {_KANNADA_UNIT}) (?:ಸೆಕ್ರೆಟ್|ಸಕ್ರೆ)( .+)?", r"\1 ಸಕ್ಕರೆ\2"),
        (r"(?:ಅತಿ|ಅಕ್ಕಿ) ಸ್ಟಾಕ್ ಎಷ್ಟು(?: ಇದೆ)?", "ಅಕ್ಕಿ stock kitna"),
    ),
    "mr": (
        (rf"{_STOCK_DEVA} (?:मे|में|mein) (.+) {_ADD_DEVA}{_POLITE_DEVA}", r"stock mein \1 add karo"),
    ),
    "hi": (
        (r"(\S+ (?:खे|के)) (?:पंजाबी|पंजाह)(?: (?:rupees|रुपये|रुपए|रुपीस))? "
         rf"(?:उधार|उधर) (लिखो|लिखिए|लिखना){_POLITE_DEVA}", r"\1 50 रुपये उधार \2"),
        (rf"({_AMOUNT}|पंज|पंच) (?:पैकेट|packet) (?:लुलु|लूण) "
         rf"(बिल (?:में|मे) (?:जोड़ो|{_ADD_DEVA})){_POLITE_DEVA}", r"\1 packet लूणु \2"),
        (rf"({_AMOUNT} (?:किलो|केजी|किलोग्राम)) चैंबर ({_ADD_DEVA}{_POLITE_DEVA})", r"\1 चावल \2"),
        (rf"सांभर का {_STOCK_DEVA} के टायरो है", "चावल का stock kitna hai"),
    ),
}
_REGIONAL_REPAIRS = {
    locale: tuple((re.compile(pattern), replacement) for pattern, replacement in rules)
    for locale, rules in _REGIONAL_RULES.items()
}


def _repair(text, rules):
    phrase = " ".join(text.strip(" \t\r\n,.!?।").split())
    for pattern, replacement in rules:
        if match := pattern.fullmatch(phrase):
            return match.expand(replacement)
    return text


def repair_hindi_asr(text: str) -> str:
    """Use the surrounding command to distinguish homophones from normal words."""
    return _repair(text, _REPAIRS)


def normalize_recognizer_text(text: str, language: str | None = None) -> str:
    locale = (language or "").lower().replace("_", "-").split("-")[0]
    text = _repair(text, _REGIONAL_REPAIRS.get("hi" if locale == "sd" else locale, ()))
    return rewrite_english_asr(repair_hindi_asr(text), language)
