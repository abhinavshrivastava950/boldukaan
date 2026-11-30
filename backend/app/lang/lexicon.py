"""The shop vocabulary: words that signal what the shopkeeper wants.

Each concept lists the ways people say it, in Roman Hindi, English and
Devanagari. Every entry goes through the same transliterate + phonetic-key
pipeline as live speech, so a Devanagari spelling here also covers the Roman
spellings that share its sound, and the other way round.
"""

from __future__ import annotations

from .normalize import pkey, tokenize

CONCEPTS: dict[str, list[str]] = {
    # khata / credit
    "KHATA": ["khaata", "khaate", "khata", "khate", "khaatey", "khatey", "account",
              "खाता", "खाते", "खातें"],
    "UDHAAR": ["udhaar", "udhar", "udhaari", "udhari", "credit", "baad", "उधार", "उधारी"],
    "NAAM": ["naam", "nam", "नाम"],
    "BAAKI": ["baaki", "baki", "baqi", "bakaya", "bakaaya", "baqaya", "outstanding", "due",
              "dues", "pending", "balance", "owe", "owes", "बाकी", "बाक़ी", "बकाया", "बैलेंस"],
    "SHOW": ["dikhao", "dikha", "dikhaiye", "dikhayein", "dikhaye", "dikhana", "show", "open", "dekho", "dekhna",
             "kholo", "kholiye", "batao", "bataiye", "batayein",
             "दिखाओ", "दिखा", "दिखाइए", "दिखाएं", "दिखाएँ", "दिखाइये", "देखो",
             "खोलो", "खोलिए", "खोलिये", "बताओ", "बताइए", "बताएं"],
    "HISAAB": ["hisaab", "hisab", "hishab", "हिसाब"],
    "KITNA": ["kitna", "kitni", "kitne", "kitnaa", "kitney", "how", "much", "कितना", "कितनी", "कितने"],
    # money moving
    "PAY_VERB": ["diye", "diya", "die", "di", "de", "dediye", "dediya", "dedia", "chukaye",
                 "chukaya", "chuka", "chukaa", "jama", "wapas", "vapas", "lautaye", "lautaya",
                 "lauta", "bhare", "bhara", "paid", "pay", "payment", "returned", "gave",
                 "दिए", "दिये", "दिया", "दी", "दे", "चुकाए", "चुकाया", "चुका", "जमा", "वापस",
                 "लौटाए", "लौटाया", "भरे", "भरा"],
    "STRONG_PAY": ["chukaye", "chukaya", "chuka", "chukaa", "jama", "wapas", "vapas", "lautaye",
                   "lautaya", "lauta", "returned", "चुकाए", "चुकाया", "चुका", "जमा", "वापस",
                   "लौटाए", "लौटाया"],
    "GOT": ["mil", "mile", "mila", "mili", "milgaye", "milgaya", "aaye", "aaya", "aa", "aagaye",
            "received", "got", "मिल", "मिले", "मिला", "मिली", "आए", "आये", "आया", "आ"],
    "MONEY": ["paise", "paisa", "paisaa", "pese", "rupaye", "rupaiye", "rupay", "rupees", "rupee",
              "rs", "rupe", "ruppe", "rupya", "rupiya", "rupiye", "inr",
              "रुपये", "रुपए", "रूपये", "रुपया", "पैसे", "पैसा"],
    "PAYMODE": ["cash", "kesh", "nakad", "nagad", "nakd", "upi", "gpay", "googlepay", "phonepe",
                "paytm", "online", "scan", "qr", "card", "नकद", "नगद", "कैश", "यूपीआई", "ऑनलाइन",
                "पेटीएम", "फोनपे"],
    # grammar markers
    "NE": ["ne", "ने"],
    "SE": ["se", "से"],
    "KO": ["ko", "को"],
    "KA": ["ka", "ki", "ke", "of", "का", "की", "के"],
    "MEIN": ["mein", "me", "main", "mai", "mei", "में", "मे", "मैं"],
    # asking / doing
    "REMIND": ["reminder", "remind", "yaad", "message", "msg", "whatsapp", "watsapp", "sms",
               "याद", "रिमाइंडर", "मैसेज", "व्हाट्सएप", "वॉट्सऐप"],
    "SALE": ["sale", "sales", "sell", "bikri", "bikree", "bikri", "kamai", "kamaai", "galla",
             "collection", "dhanda", "dhandha", "business", "बिक्री", "सेल", "कमाई", "गल्ला", "धंधा"],
    "AAJ": ["aaj", "aj", "today", "आज"],
    "PRICE": ["daam", "dam", "rate", "bhav", "bhaav", "price", "kimat", "keemat", "mrp",
              "दाम", "रेट", "भाव", "कीमत", "प्राइस"],
    "STOCK": ["stock", "stok", "bacha", "bachi", "bache", "bachaa", "maal", "inventory", "left",
              "remaining", "स्टॉक", "बचा", "बची", "बचे", "माल"],
    "DIGITAL": ["upi", "gpay", "googlepay", "phonepe", "paytm", "online", "scan", "qr", "card",
                "यूपीआई", "ऑनलाइन", "पेटीएम", "फोनपे", "गूगलपे"],
    "REMOVE": ["hata", "hatao", "hatado", "hataa", "hatana", "hatade", "nikal", "nikalo",
               "nikaal", "remove", "delete", "kaat", "kaato", "kato", "minus",
               "हटा", "हटाओ", "हटाना", "हटाइए", "निकालो", "निकाल", "काटो", "काट"],
    "UNDO": ["galat", "galti", "ghalat", "undo", "mistake", "wrong", "गलत", "ग़लत", "गलती"],
    "CANCEL": ["cancel", "cancle", "कैंसल", "कैंसिल"],
    "NEW": ["naya", "nayi", "naye", "new", "नया", "नई", "नए"],
    "BILL": ["bill", "बिल"],
    "CLEAR": ["saaf", "clear", "khaali", "khali", "khatam", "reset", "साफ", "साफ़", "खाली", "खत्म"],
    "ALL": ["sab", "saara", "sara", "sabhi", "poora", "pura", "all", "total", "kul",
            "सब", "सारा", "सभी", "पूरा", "टोटल", "कुल"],
    "WHO": ["kiska", "kiske", "kis", "kaun", "kinka", "kinke", "kinhone", "who", "किसका", "किसके",
            "किस", "कौन", "किन"],
    "CONFIRM": ["haan", "ha", "han", "haa", "haanji", "hanji", "haji", "yes", "yeah", "yep", "ok",
                "okay", "okey", "theek", "thik", "sahi", "bilkul", "correct", "done", "chalega",
                "हाँ", "हां", "हा", "ठीक", "सही", "बिल्कुल", "ओके"],
    "DENY": ["nahi", "nahin", "nhi", "nai", "na", "no", "nope", "mat", "ruko", "rukiye", "ruk",
             "rehne", "rahne", "chhodo", "chodo", "नहीं", "नही", "ना", "मत", "रुको", "रुकिए", "छोड़ो"],
    "HELP": ["help", "madad", "sahayta", "मदद", "सहायता"],
    "WRITE": ["likho", "likh", "likhna", "likhdo", "likhiye", "daalo", "dalo", "add", "jod",
              "jodo", "chadha", "chadhao", "लिखो", "लिख", "लिखिए", "डालो", "जोड़", "जोड़ो", "चढ़ा", "चढ़ाओ"],
    "ORDINAL1": ["pehla", "pehle", "pahla", "pahle", "first", "पहला", "पहले"],
    "ORDINAL2": ["doosra", "dusra", "doosre", "dusre", "second", "दूसरा", "दूसरे"],
}

# Words that carry no item information ("de do", "dijiye", "bhaiya").
FILLERS = [
    "de", "dena", "dijiye", "dijie", "dedo", "dedena", "chahiye", "chaiye", "bhi", "wala", "wali",
    "wale", "vala", "vali", "please", "plz", "प्लीज", "प्लीज़", "bhaiya", "bhaiyya", "bhai", "bhabhi", "ji", "jee", "zara",
    "jara", "lo", "le", "lena", "lijiye", "hai", "hain", "tha", "the", "kar", "karo", "kardo",
    "kariye", "sirf", "bas", "total", "to", "toh", "ye", "yeh", "wo", "woh", "isko", "usko",
    "is", "us", "abhi", "aur", "bhej", "bhejo", "bhejdo", "dila", "dilao", "dilado", "batao",
    "bata", "bataiye", "batado", "hua", "hui", "hue", "gaya", "gaye", "gayi", "raha", "rahi",
    "dete", "deti", "dun", "doon", "dunga", "bolo", "boliye", "sab", "kuch", "kiye", "kiya",
    "kie", "liya", "liye", "lie", "diye", "किए", "किये", "किया", "लिया", "लिए",
    "jaldi", "jaldi se", "जल्दी", "fatafat", "फटाफट",
    "the", "a", "an", "some", "give", "me", "for", "is", "what", "does", "want", "need", "i", "it",
    "put", "in", "my", "his", "her", "s",
    "दे", "देना", "दीजिए", "दीजिये", "चाहिए", "भी", "वाला", "वाली", "वाले", "जी", "भैया", "भाई", "भाभी",
    "है", "हैं", "था", "थे", "कर", "करो", "करें", "करिए", "सिर्फ", "बस", "तो", "ये", "यह", "वो",
    "वह", "अभी", "और", "भेज", "भेजो", "दिला", "दिलाओ", "बताओ", "बता", "बताइए", "हुआ", "हुई",
    "गया", "गए", "गई", "रहा", "रही", "दूं", "दूँ", "बोलो", "कुछ",
]


def _keys(words: list[str]) -> set[str]:
    keys: set[str] = set()
    for w in words:
        for tok in tokenize(w):
            if tok.key:
                keys.add(tok.key)
    return keys


CONCEPT_KEYS: dict[str, set[str]] = {name: _keys(words) for name, words in CONCEPTS.items()}
FILLER_KEYS: set[str] = _keys(FILLERS)
REQUEST_KEYS = _keys([
    "lijiye", "lijie", "lijiyega", "leejiye", "dijiye", "dijie", "dijiyega", "de", "dena",
    "dedo", "chahiye", "chaiye", "please", "plz", "प्लीज", "प्लीज़", "लीजिए", "लीजिये", "लीजिएगा", "लीजियेगा",
    "दीजिए", "दीजिये", "दीजिएगा", "दीजियेगा", "दे", "देना", "चाहिए", "चाहिये",
])
FILLER_KEYS.update(REQUEST_KEYS)

# Every word that has a grammatical or intent meaning. Such words are never
# taken as a (new) customer name or an unknown product name.
FUNCTION_KEYS: set[str] = set().union(*CONCEPT_KEYS.values()) | FILLER_KEYS


def tags_for(key: str) -> set[str]:
    return {name for name, keys in CONCEPT_KEYS.items() if key in keys}


def register_concepts(concepts: dict[str, list[str]]) -> None:
    for name, words in concepts.items():
        keys = _keys(words)
        CONCEPT_KEYS.setdefault(name, set()).update(keys)
        FUNCTION_KEYS.update(keys)


# Spoken units. factor converts to the base unit (kg, litre or count).
UNITS: list[tuple[list[str], str, float]] = [
    (["kilo", "kilos", "kg", "kgs", "kilogram", "kilograms", "kilu", "किलो", "केजी"], "kg", 1.0),
    (["gram", "grams", "gm", "gms", "g", "gr", "ग्राम"], "kg", 0.001),
    (["litre", "liter", "litres", "liters", "ltr", "lit", "l", "लीटर"], "litre", 1.0),
    (["ml", "millilitre", "milliliter", "millilitres", "milliliters", "mili", "milli", "मिली", "मिलीलीटर", "एमएल"], "litre", 0.001),
    (["packet", "packets", "paket", "pack", "pkt", "packat", "pudiya", "पैकेट", "पैकेट्स", "पैकेट्स", "पुड़िया"], "packet", 1.0),
    (["piece", "pieces", "pcs", "pc", "peece", "nag", "पीस", "नग"], "piece", 1.0),
    (["darjan", "dozen", "darjen", "दर्जन"], "piece", 12.0),
    (["bottle", "botal", "बोतल"], "packet", 1.0),
    (["dabba", "dibba", "box", "डब्बा", "डिब्बा"], "packet", 1.0),
]

UNIT_KEYS: dict[str, tuple[str, float]] = {}
for _words, _base, _factor in UNITS:
    for _k in _keys(_words):
        UNIT_KEYS.setdefault(_k, (_base, _factor))
