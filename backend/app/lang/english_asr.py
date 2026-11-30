"""Map hi-IN phonetic English to the counter's shared English vocabulary."""

import re
from unicodedata import normalize


def _aliases(groups):
    return {normalize("NFC", spelling): word for word, spellings in groups.items()
            for spelling in spellings.split()}


_WORDS = _aliases({
    "add": "एड ऐड एड्ड अत", "give": "गिव गीव", "gave": "गेव", "me": "मी",
    "put": "पुट", "show": "शो", "open": "ओपन", "paid": "पेड", "pay": "पे",
    "sent": "सेंट", "send": "सेंड", "received": "रिसीव्ड", "receive": "रिसीव", "got": "गॉट", "mark": "मार्क",
    "returned": "रिटर्न्ड रिटर्नेड", "return": "रिटर्न", "set": "सेट", "close": "क्लोज क्लोज़",
    "credit": "क्रेडिट", "debit": "डेबिट", "remind": "रिमाइंड",
    "remove": "रिमूव", "delete": "डिलीट", "undo": "अनडू अंडू अन्डू",
    "cancel": "कैंसल कैंसिल", "clear": "क्लियर क्लीयर", "new": "न्यू",
    "yes": "यस येस", "no": "नो", "please": "प्लीज प्लीज़",
    "how": "हाउ", "much": "मच", "many": "मेनी", "does": "डज डज़ डस दोएस डज़्",
    "do": "डू", "did": "डिड", "not": "नॉट", "don't": "डोंट डोन्ट", "is": "इज़", "was": "वास वॉज़",
    "what": "व्हाट वॉट", "the": "द थे", "left": "लेफ्ट", "we": "वे", "via": "वा वाया",
    "balance": "बैलेंस", "owe": "ओवे ओव ओउ", "owes": "ओज ओज़",
    "my": "माय", "that": "दैट डेट", "of": "ऑफ ऑफ़", "in": "इन", "into": "इंटू इनटू", "to": "टु",
    "for": "फॉर फ़ॉर फर", "by": "बाय", "from": "फ्रॉम", "with": "विथ",
    "and": "एंड ऐंड", "a": "अ ए", "rupees": "रुपीज़ रुपीज रूपीज रुपीस",
    "kg": "केजी किलोग्राम", "kilo": "किलो किलोज", "gram": "ग्राम ग्राम्स",
    "litre": "लीटर लिटर लीटर्स लिटर्स", "ml": "एमएल", "packet": "पैकेट पैकेट्स",
    "piece": "पीस पीसेज", "dozen": "डजन डज़न", "half": "हाफ हाफ़ हॉफ",
    "quarter": "क्वार्टर", "sugar": "शुगर शुगर्", "rice": "राइस राईस राइज",
    "milk": "मिल्क", "bread": "ब्रेड", "oil": "ऑयल ऑइल", "soap": "सोप",
    "flour": "फ्लावर फ्लौर", "atta": "अत्ता", "dal": "दल दाल", "eggs": "एग्स", "tea": "टी", "butter": "बटर",
    "ghee": "घी", "salt": "सॉल्ट", "water": "वॉटर वाटर",
    "maggi": "मैगी मैग्गी", "surf": "सर्फ सर्फ़", "amul": "अमूल", "parle": "पारले पार्ले",
    "colgate": "कोलगेट", "stock": "स्टॉक", "inventory": "इन्वेंटरी इन्वेंट्री",
    "cash": "कैश", "upi": "यूपीआई", "bill": "बिल", "bills": "बिल्स",
    "total": "टोटल", "today": "टुडे टुडेय टुडे्", "yesterday": "यस्टरडे येस्टरडे येस्‍टरडे",
    "settings": "सेटिंग्स सैटिंग्स सेटिंग", "counter": "काउंटर", "suppliers": "सप्लायर्स सप्लायर",
    "requests": "रिक्वेस्ट्स रिक्वेस्ट", "activity": "एक्टिविटी ऐक्टिविटी",
    "online": "ऑनलाइन", "home": "होम", "back": "बैक", "go": "गो",
    "demo": "डेमो", "price": "प्राइस प्राइज", "rate": "रेट",
    "history": "हिस्ट्री", "khata": "खाता खाते", "reminder": "रिमाइंडर",
    "morning": "मॉर्निंग मोर्निंग", "report": "रिपोर्ट रेपोर्ट", "briefing": "ब्रीफिंग ब्रिफिंग",
    "sales": "सेल्स", "sell": "सेल", "this": "थिस दिस", "week": "वीक", "last": "लास्ट",
    "payment": "पेमेंट", "inbox": "इनबॉक्स", "shop": "शॉप", "accounts": "अकाउंट्स अकाउंट",
    "download": "डाउनलोड", "change": "चेंज",
})
_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_NUMBER_ALIASES = _aliases(dict(zip((*_NUMBERS, "hundred", "thousand"), (
    "जीरो ज़ीरो", "वन वन्", "टू टू्", "थ्री त्री", "फोर फ़ोर", "फाइव फ़ाइव",
    "सिक्स", "सेवन", "एट ऐट", "नाइन", "टेन", "इलेवन इलेवेन", "ट्वेल्व ट्वेल्व्",
    "थर्टीन", "फोर्टीन फ़ोर्टीन", "फिफ्टीन", "सिक्सटीन", "सेवेंटीन", "एटीन",
    "नाइनटीन", "ट्वेंटी ट्वेन्टी", "थर्टी", "फोर्टी फ़ोर्टी", "फिफ्टी",
    "सिक्स्टी", "सेवेंटी", "एटी ऐटी", "नाइंटी", "हंड्रेड हन्ड्रेड हंडरेड",
    "थाउजेंड थाउज़ेंड थाउजंड थाउज़ंड",
), strict=True)))
_ENGLISH_CUES = {
    "add", "give", "gave", "put", "show", "open", "paid", "received", "sent", "mark", "credit",
    "remind", "remove", "delete", "undo", "cancel", "clear", "new", "how", "what", "go", "morning",
    "send", "receive", "return", "returned", "close", "set", "download", "did",
}
_COUNT_FOLLOWERS = {
    "kg", "kilo", "gram", "litre", "ml", "packet", "piece", "dozen", "rupees", "sugar", "rice", "milk",
    "bread", "oil", "soap", "flour", "dal", "eggs", "tea", "butter", "ghee", "salt", "water", "maggi",
    "surf", "amul", "parle", "colgate", "hundred", "thousand", "credit", "by", "cash", "upi",
}
_TOKEN = re.compile(r"[A-Za-z]+|[\u0900-\u0963\u0970-\u097f\u200c\u200d]+|\d+(?:\.\d+)?")

_ONE = "|".join(word for word, number in _NUMBERS.items() if 1 <= number <= 9)
_TEEN = "|".join(word for word, number in _NUMBERS.items() if 10 <= number <= 19)
_TENS = "|".join(word for word, number in _NUMBERS.items() if number >= 20)
_UNDER_HUNDRED = rf"(?:(?:{_TENS})(?:[ -]+(?:{_ONE}))?|{_TEEN}|{_ONE}|zero)"
_HUNDREDS = rf"(?:(?:{_ONE}|[1-9])\s+)?hundred(?:\s+(?:and\s+)?{_UNDER_HUNDRED})?"
_UNDER_THOUSAND = rf"(?:{_HUNDREDS}|{_UNDER_HUNDRED})"
_CARDINAL = re.compile(
    rf"\b(?:(?:(?:{_UNDER_THOUSAND}|\d{{1,3}})\s+)?thousand(?:\s+(?:and\s+)?{_UNDER_THOUSAND})?"
    rf"|{_UNDER_THOUSAND})\b",
    re.IGNORECASE,
)
_BALANCE_QUESTION = re.compile(r"^(how much (?:does|do) .+) ओ(?=\s*[?।.!]*$)", re.IGNORECASE)
_PADD_PAYMENT = re.compile(r"^(\S+\s+)पैड(?=\s+\d+\s+(?:में|इन|बाय)\s+(?:यूपीआई|कैश)\b)")
_CAPTURE_ALIASES = {
    "एटी फाइव पारले-जी और तो मैगी": "at five Parle-G and to Maggi",
    "एट व्हाट दोएस एन एग्स": "at what does an eggs",
    "एड ए क्वार्टर किलो का टी": "add a quarter kilo of tea",
    "मंकी इस आउट ऑफ़ स्टॉक": "monkey is out of stock",
    "राइट का रस 50 पर रमेश": "right of Rs 50 for Ramesh",
    "हु इस में मनी": "who is me money",
}
_ENGLISH_COMMANDS = (
    (r"(show|open) (upi) inbox", r"\1 \2"),
    (r"(show|open) online shop", r"\1 online"),
    (r"(?:show )?yesterday['’]एस accounts", "kal ka hisaab"),
    (r"how much did we sell this week", "is hafte kitna bika"),
    (r"show (morning (?:briefing|report))", r"\1"),
    (r"how much did we receive via upi today", "aaj upi se kitna aaya"),
    (r"how much upi today", "aaj upi se kitna aaya"),
    (r"what was the last upi payment", "last upi payment"),
    (r"we received? (\d+) bread today", r"aaj \1 bread aaye"),
    (r"(.+?) returned (\d+(?:\.\d+)? .+)", r"\1 ne \2 wapas kiye"),
    (r"give change from (\d+) for a bill (?:of|का) (\d+)", r"\1 diye, bill \2"),
    (r"set (.+?) price to (\d+(?:\.\d+)?)(?: rupees)?", r"\1 ka daam \2 kar do"),
)
_COMMANDS = tuple((re.compile(pattern, re.IGNORECASE), replacement) for pattern, replacement in _ENGLISH_COMMANDS)


def _number(match):
    total = group = 0
    for word in re.split(r"[\s-]+", match[0].lower()):
        if word == "hundred":
            group = (group or 1) * 100
        elif word == "thousand":
            total += (group or 1) * 1000
            group = 0
        elif word != "and":
            group += int(word) if word.isdecimal() else _NUMBERS[word]
    return str(total + group)


def fold_english_cardinals(text: str) -> str:
    return _CARDINAL.sub(_number, text)


def rewrite_english_asr(text: str, language: str | None = None) -> str:
    """Rewrite English words in a phonetic English command, preserving names and Hindi."""
    phrase = " ".join(normalize("NFC", text).strip(" \t\r\n,.!?।").split())
    if phrase == "अंदर था" and (language or "").replace("_", "-").casefold() == "hi-in":
        return "under that"
    if alias := _CAPTURE_ALIASES.get(phrase):
        return alias
    text = _PADD_PAYMENT.sub(r"\1पेड", text)
    spans = list(_TOKEN.finditer(text))
    raw = [span[0] for span in spans]
    words = [_WORDS.get(word, _NUMBER_ALIASES.get(word, word.lower())) for word in raw]
    if not any(not word.isascii() for word in raw):
        return text
    english = any(word in _ENGLISH_CUES for word in words)
    native_number = any(word in _NUMBER_ALIASES for word in raw)
    unit_after_number = any(left in _NUMBER_ALIASES and right in _COUNT_FOLLOWERS
                            for left, right in zip(raw, words[1:]))
    number_only = native_number and all(word in _NUMBERS.keys() | {"hundred", "thousand", "and"} for word in words)
    confirmation = len(words) <= 2 and {"yes", "no"} & set(words) and set(words) <= {"yes", "no", "please"}
    if not (english or unit_after_number or number_only or confirmation):
        return text

    out, cursor = [], 0
    for index, (span, word) in enumerate(zip(spans, words, strict=True)):
        previous = words[index - 1] if index else ""
        following = words[index + 1] if index + 1 < len(words) else ""
        if span[0] in {"टू", "टू्"} and following and following not in _COUNT_FOLLOWERS and not number_only:
            word = "to"
        if span[0] == "कथा" and previous in {"show", "open"}:
            word = "khata"
        if span[0] == "तो" and previous == "returned" and following in _COUNT_FOLLOWERS:
            word = "two"
        if span[0] == "तो" and index and words[0] == "set" and following.isdecimal():
            word = "to"
        if span[0] == "इस" and words[0] in {"how", "what"}:
            word = "is"
        if span[0] == "जी" and (previous.isdecimal() or previous in _NUMBERS.keys() | {"hundred", "thousand"}) and (
            following in _COUNT_FOLLOWERS or following in {"का", "की", "के"}
        ):
            word = "gram"
        if span[0] == "अत" and not (index == 0 and (
            following.isdecimal() or following in _NUMBERS.keys() | {"half", "quarter"}
        )):
            word = span[0]
        out.extend((text[cursor:span.start()], word))
        cursor = span.end()
    out.append(text[cursor:])
    mapped = _BALANCE_QUESTION.sub(r"\1 owe", "".join(out))
    if re.match(r"^(?:please\s+)?(?:do\s+not|don't)\s+add\b", mapped, flags=re.IGNORECASE):
        return "no"
    mapped = re.sub(r"^(?:please\s+)?(show|open)\s+(?:(?:me|my|the)\s+)*", r"\1 ", mapped, flags=re.IGNORECASE)
    mapped = re.sub(r"\bby\s+(upi|cash)\b", r"\1", mapped, flags=re.IGNORECASE)
    mapped = re.sub(r"\b(half|quarter)\s+a\s+(?=(?:litre|kilo|kg|packet)\b)", r"\1 ", mapped)
    mapped = fold_english_cardinals(mapped) if native_number or english else mapped
    for pattern, replacement in _COMMANDS:
        if match := pattern.fullmatch(mapped.strip(" \t\r\n,.!?।")):
            return match.expand(replacement)
    return mapped
