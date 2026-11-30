from ._pack import cardinals

NUMBERS = cardinals("""
ਸਿਫ਼ਰ|sifar ਇੱਕ|ikk ਦੋ|do ਤਿੰਨ|tinn ਚਾਰ|chaar ਪੰਜ|panj ਛੇ|chhe ਸੱਤ|satt ਅੱਠ|atth ਨੌਂ|naun
ਦਸ|das ਗਿਆਰਾਂ|giaaran ਬਾਰਾਂ|baaran ਤੇਰਾਂ|teran ਚੌਦਾਂ|chaudan ਪੰਦਰਾਂ|pandran ਸੋਲਾਂ|solan ਸਤਾਰਾਂ|sataraan ਅਠਾਰਾਂ|atharaan ਉੱਨੀ|unni
ਵੀਹ|veeh ਇੱਕੀ|ikki ਬਾਈ|bai ਤੇਈ|tei ਚੌਵੀ|chauvi ਪੱਚੀ|pacchi ਛੱਬੀ|chhabbi ਸਤਾਈ|satai ਅਠਾਈ|athai ਉਣੱਤੀ|unatti
ਤੀਹ|teeh ਇਕੱਤੀ ਬੱਤੀ ਤੇਤੀ ਚੌਂਤੀ ਪੈਂਤੀ ਛੱਤੀ ਸੈਂਤੀ ਅਠੱਤੀ ਉਣਤਾਲੀ
ਚਾਲੀ|chaali ਇਕਤਾਲੀ ਬਤਾਲੀ ਤਰਤਾਲੀ ਚੁਤਾਲੀ ਪੰਤਾਲੀ ਛਿਆਲੀ ਸੰਤਾਲੀ ਅਠਤਾਲੀ ਉਣੰਜਾ
ਪੰਜਾਹ|panjaah ਇਕਵੰਜਾ ਬਵੰਜਾ ਤਰਵੰਜਾ ਚੁਰੰਜਾ ਪਚਵੰਜਾ ਛਪੰਜਾ ਸਤਵੰਜਾ ਅਠਵੰਜਾ ਉਣਾਹਠ
ਸੱਠ|satth ਇਕਾਹਠ ਬਾਹਠ ਤਰੇਹਠ ਚੌਂਹਠ ਪੈਂਹਠ ਛਿਆਹਠ ਸਤਾਹਠ ਅਠਾਹਠ ਉਣੱਤਰ
ਸੱਤਰ|sattar ਇਕੱਤਰ ਬਹੱਤਰ ਤਿਹੱਤਰ ਚੁਹੱਤਰ ਪੰਝੱਤਰ ਛਿਹੱਤਰ ਸਤੱਤਰ ਅਠੱਤਰ ਉਣਾਸੀ
ਅੱਸੀ|assi ਇਕਾਸੀ ਬਿਆਸੀ ਤਿਰਾਸੀ ਚੁਰਾਸੀ ਪਚਾਸੀ ਛਿਆਸੀ ਸਤਾਸੀ ਅਠਾਸੀ ਉਣਾਨਵੇਂ
ਨੱਬੇ|nabbe ਇਕਾਨਵੇਂ ਬਾਨਵੇਂ ਤਿਰਾਨਵੇਂ ਚੁਰਾਨਵੇਂ ਪਚਾਨਵੇਂ ਛਿਆਨਵੇਂ ਸਤਾਨਵੇਂ ਅਠਾਨਵੇਂ ਨੜਿੰਨਵੇਂ
ਸੌ|sau
""")

CLOSE_WORDS = {
    "subah": "ਸਵੇਰੇ|savere|sawere",
    "doodh wale ko": "ਦੁੱਧ ਵਾਲੇ ਨੂੰ|duddh wale nu|dudh waale nu",
    "purana udhaar": "ਪੁਰਾਣੇ ਉਧਾਰ ਦੇ|puraane udhaar de",
    "cash": "ਨਕਦ|nakad",
    "diye": "ਦਿੱਤੇ|ditte",
    "ab": "ਹੁਣ|hun",
    "galle mein": "ਗੱਲੇ ਵਿੱਚ|galle vich|ਗੱਲੇ ਵਿਚ",
    "hai": "ਸਨ|san|ਹਨ|han",
}
CLOSE_JOINERS = "ਫਿਰ|pher|ਅਤੇ|ate|ਤੇ"

WORDS = {
    "please": "ਕਿਰਪਾ ਕਰਕੇ|kirpa karke|ਮਿਹਰਬਾਨੀ ਕਰਕੇ|meharbani karke|ਲੈ ਲਓ|lai lao|ਚਾਹੀਦਾ ਹੈ|chahida hai|ਚਾਹੀਦੇ ਨੇ|chahide ne|ਦੇਣਾ|dena",
    "daam": "ਕੀਮਤ|keemat|ਮੁੱਲ|mull",
    "hazaar": "ਹਜ਼ਾਰ|ਹਜ਼ਾਰ|hazaar|hajaar", "0.5": "ਅੱਧਾ|ਅੱਧੀ|ਅੱਧੇ|addha|addhi|addhe", "0.25": "ਚੌਥਾਈ|chauthai|ਪਾ|paa",
    "0.75": "ਪੌਣਾ|pauna", "sawa": "ਸਵਾ|sava", "1.5": "ਡੇਢ|ਡੇੜ੍ਹ|dedh", "2.5": "ਢਾਈ|dhai",
    "rupaye": "ਰੁਪਏ|ਰੁਪਇਆ|rupaye|rupaiye", "kg": "ਕਿਲੋ|ਕੇਜੀ|ਕਿਲੋਗ੍ਰਾਮ|keji", "gram": "ਗ੍ਰਾਮ|ਗਰਾਮ|graam",
    "litre": "ਲੀਟਰ|ਲੀਟਰਾ|leetar", "ml": "ਐਮਐਲ|ਐੱਮ ਐੱਲ|ਮਿਲੀਲੀਟਰ|ਮਿਲੀ ਲੀਟਰ|milileetar", "packet": "ਪੈਕੇਟ|ਪੈਕਟ|paiket", "dozen": "ਦਰਜਨ|darjan",
    "de do": "ਦਿਓ|ਦੇ ਦਿਓ|deo|de deo", "khata mein likho": "ਖਾਤੇ ਵਿੱਚ ਲਿਖੋ|ਖਾਤੇ ਵਿਚ ਪਾਓ|khate vich likho|khate vich pao|ਉਧਾਰ ਲਿਖੋ",
    "chuka diya": "ਭਰ ਦਿੱਤੇ|ਮੋੜ ਦਿੱਤੇ|bhar ditte|mor ditte", "paid": "ਪੈਸੇ ਦੇ ਦਿੱਤੇ|paise de ditte",
    "kitna": "ਕਿੰਨਾ|ਕਿੰਨੇ|ਕਿੰਨੀ|kinna|kinne|kinni", "baaki": "ਬਾਕੀ|ਬਕਾਇਆ|baaki|bakaya",
    "remind": "ਯਾਦ ਕਰਾਓ|ਯਾਦ ਕਰਵਾਓ|yaad karao|yaad karvao", "hatao": "ਕੱਢ ਦਿਓ|ਹਟਾ ਦਿਓ|kadd deo|hata deo",
    "aaj ki bikri": "ਅੱਜ ਦੀ ਵਿਕਰੀ|ajj di vikri", "undo": "ਰੱਦ ਕਰੋ|ਵਾਪਸ ਲਓ|radd karo|wapas lao",
    "haan": "ਹਾਂ|hanji|ਹਾਂਜੀ", "nahi": "ਨਹੀਂ|ਨਹੀ|nahi", "aur": "ਅਤੇ|ate",
}

ITEM_NAMES = {
    "Aloo": "ਆਲੂ|aaloo|aloo",
    "Pyaaz": "ਪਿਆਜ਼|ਪਿਆਜ|piaaz|pyaaz",
    "Tamatar": "ਟਮਾਟਰ|tamaatar",
    "Gajar": "ਗਾਜਰ|gajar",
    "Bhindi": "ਭਿੰਡੀ|bhindi",
    "Baingan": "ਬੈਂਗਣ|baingan",
    "Matar": "ਮਟਰ|matar",
    "Kheera": "ਖੀਰਾ|kheera",
    "Adrak": "ਅਦਰਕ|adrak",
    "Lahsun": "ਲਸਣ|lasan",
    "Nimbu": "ਨਿੰਬੂ|nimbu",
    "Kela": "ਕੇਲਾ|kela",
    "Seb": "ਸੇਬ|seb",
    "Aam": "ਅੰਬ|amb|ਅੰਬਾਂ|amban",
    "Angoor": "ਅੰਗੂਰ|angoor",
    "Chawal": "ਚੌਲ|ਚਾਵਲ|chaul|chawal",
    "Aata": "ਕਣਕ ਦਾ ਆਟਾ|kanak da atta|ਆਟਾ",
    "Toor Dal": "ਅਰਹਰ ਦੀ ਦਾਲ|arhar di daal",
    "Namak": "ਲੂਣ|loon|ਨਮਕ",
    "Cheeni": "ਖੰਡ|khand|ਚੀਨੀ",
    "Doodh": "ਦੁੱਧ|duddh",
    "Gud": "ਗੁੜ|gur",
}

NAVIGATION = {
    "show": "ਦਿਖਾਓ|ਵਿਖਾਓ|dikhao|vikhao",
    "open": "ਖੋਲ੍ਹੋ|ਖੋਲੋ|kholho|kholo",
    "counter": "ਕਾਊਂਟਰ|kauntar|kounter|ਪਿੱਛੇ ਜਾਓ|ਵਾਪਸ ਜਾਓ|ਮੁੱਖ ਸਫ਼ੇ ਤੇ ਜਾਓ|pichhe jao|wapas jao|mukh safe te jao",
    "requests": "ਗਾਹਕਾਂ ਦੀਆਂ ਬੇਨਤੀਆਂ|ਬੇਨਤੀਆਂ|gahakan dian benatian|benatian",
    "bills": "ਬਿੱਲਾਂ ਦੀ ਸੂਚੀ|billan di soochi",
    "activity": "ਸਰਗਰਮੀਆਂ|sargarmian",
    "khata": "ਖਾਤਾ|ਖਾਤੇ|ਖਾਤਾ ਬਹੀ|khaata|khata bahi",
    "stock": "ਸਟਾਕ|ਭੰਡਾਰ|staak|bhandaar",
    "galla": "ਗੱਲਾ|ਨਕਦੀ ਦਾ ਡੱਬਾ|gallaa|nakdi da dabba",
    "suppliers": "ਸਪਲਾਇਰ|ਸਪਲਾਇਰਾਂ|saplaair",
    "upi": "ਯੂਪੀਆਈ|yupiai",
    "online": "ਆਨਲਾਈਨ|aanlain",
    "settings": "ਸੈਟਿੰਗਾਂ|ਸੈਟਿੰਗਜ਼|settingan|settingz",
}

PRODUCTS = {
    "Chawal": "ਚੌਲ|chaul|ਚਾਵਲ|chawal", "Cheeni": "ਖੰਡ|khand|ਚੀਨੀ|chini", "Doodh": "ਦੁੱਧ|dudh|duddh",
    "Namak": "ਲੂਣ|loon|ਨਮਕ|namak", "Ande": "ਅੰਡੇ|ande", "Sabun": "ਸਾਬਣ|saban",
    "Sarson Tel": "ਸਰ੍ਹੋਂ ਦਾ ਤੇਲ|sarhon da tel|ਸਰੋਂ ਦਾ ਤੇਲ|saron da tel", "Toor Dal": "ਅਰਹਰ ਦੀ ਦਾਲ|arhar di daal",
    "Moong Dal": "ਮੂੰਗ ਦੀ ਦਾਲ|moong di daal", "Aata": "ਕਣਕ ਦਾ ਆਟਾ|kanak da atta|ਆਟਾ|atta", "Ghee": "ਘਿਓ|ghio",
}
