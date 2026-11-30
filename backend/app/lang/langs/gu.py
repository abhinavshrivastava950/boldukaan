from ._pack import cardinals

NUMBERS = cardinals("""
શૂન્ય|shunya એક|ek બે|be ત્રણ|tran ચાર|chaar પાંચ|panch છ|chh સાત|saat આઠ|aath નવ|nav
દસ|das અગિયાર|agiyar બાર|baar તેર|ter ચૌદ|chaud પંદર|pandar સોળ|sol સત્તર|sattar અઢાર|adhaar ઓગણીસ|oganis
વીસ|vees એકવીસ|ekvis બાવીસ|bavis તેવીસ|tevis ચોવીસ|chovis પચ્ચીસ|pachis છવ્વીસ|chhavvis સત્તાવીસ|sattavis અઠ્ઠાવીસ|atthavis ઓગણત્રીસ|ogantris
ત્રીસ|tris એકત્રીસ બત્રીસ તેત્રીસ ચોત્રીસ પાંત્રીસ છત્રીસ સાડત્રીસ આડત્રીસ ઓગણચાલીસ
ચાલીસ|chalis એકતાલીસ બેતાલીસ ત્રેતાલીસ ચુંમાલીસ પિસ્તાલીસ છેતાલીસ સુડતાલીસ અડતાલીસ ઓગણપચાસ
પચાસ|pachas એકાવન બાવન ત્રેપન ચોપન પંચાવન છપ્પન સત્તાવન અઠ્ઠાવન ઓગણસાઠ
સાઠ|saath એકસઠ બાસઠ ત્રેસઠ ચોસઠ પાંસઠ છાસઠ સડસઠ અડસઠ ઓગણસિત્તેર
સિત્તેર|sitter એકોતેર બોતેર તોતેર ચુમોતેર પંચોતેર છોતેર સિત્યોતેર ઇઠ્યોતેર ઓગણએંસી
એંસી|ensi એક્યાસી બ્યાસી ત્ર્યાસી ચોર્યાસી પંચ્યાસી છ્યાસી સિત્યાસી ઇઠ્યાસી નેવ્યાસી
નેવું|nevu એકાણું બાણું ત્રાણું ચોરાણું પંચાણું છન્નું સત્તાણું અઠ્ઠાણું નવ્વાણું
સો|so
""")

CLOSE_WORDS = {
    "subah": "સવારે|savaare|savare",
    "doodh wale ko": "દૂધવાળાને|dudhvaalaane|dudhvalane",
    "purana udhaar": "જૂના ઉધારના|juna udhaarna",
    "cash": "રોકડા|rokda|રોકડમાં|rokadma",
    "diye": "આપ્યા|aapya",
    "ab": "હવે|have|havae",
    "galle mein": "ગલ્લામાં|gallaama|gallama",
    "hai": "હતા|hata|છે|chhe",
}
CLOSE_JOINERS = "અને|ane|પછી|pachhi"

WORDS = {
    "1.5": "દોઢ|dodh", "2.5": "અઢી|addhi", "0.75": "પોણો|પોણું|pono|ponu",
    "paune": "પોણા|pona", "sawa": "સવા|sava",
    "please": "કૃપા કરીને|krupa karine|જોઈએ|joie|joiye|લઈ લો|lai lo|આપશો|aapsho",
    "daam": "ભાવ|bhaav|કિંમત|kimat",
    "sau": "એકસો|ekso", "hazaar": "હજાર|hajaar|hajar", "0.5": "અડધું|અડધો|અડધી|adadhu|adadho|adadhi",
    "2 sau": "બસો|baso", "3 sau": "ત્રણસો|transo", "4 sau": "ચારસો|chaarso",
    "5 sau": "પાંચસો|panchso", "6 sau": "છસો|chhaso", "7 sau": "સાતસો|saatso",
    "8 sau": "આઠસો|aathso", "9 sau": "નવસો|navso",
    "0.25": "પા|paa", "rupaye": "રૂપિયા|રૂપિયો|રૂપિયાનું|rupiya|rupiyo",
    "kg": "કિલો|કિલોગ્રામ|કેજી|keji", "gram": "ગ્રામ|graam", "litre": "લિટર|લીટર|litar",
    "ml": "એમએલ|એમ એલ|મિલિલિટર|મિલીલીટર|મિલી લિટર|mililitar", "packet": "પેકેટ|પૅકેટ|peket", "dozen": "ડઝન|dazan",
    "de do": "આપો|આપી દો|aapo|aapi do", "khata mein likho": "ખાતામાં લખો|ખાતામાં નાખો|khatama lakho|khatama nakho|ઉધારમાં લખો",
    "chuka diya": "ચૂકવ્યા|ભર્યા|chukavya|bharya", "paid": "પૈસા આપ્યા|paisa aapya",
    "aaye": "આવ્યા|aavyaa|aavya", "aaya": "આવ્યો|આવી|આવ્યું|aavyo|aavyun",
    "khatam": "ખલાસ|ખૂટી ગયા|ખૂટી ગયું|khalaas|khuti gaya|khuti gayu",
    "kitna": "કેટલું|કેટલા|કેટલી|ketlu|ketla|ketli", "baaki": "બાકી|baaki",
    "ka kitna baaki hai": "નું કેટલું બાકી છે|nu ketlu baki chhe|nu ketlu baaki chhe",
    "ka khata dikhao": "નું ઉધાર બતાવો|nu udhaar batavo",
    "aaj ka hisaab": "આજનો હિસાબ કેટલો|aaj no hisaab ketlo|aajno hisaab ketlo",
    "galle mein": "galla mein",
    "remind": "યાદ કરાવો|યાદ અપાવો|yaad karavo|yaad apavo", "hatao": "કાઢી નાખો|કાઢો|kaadhi nakho|kaadho",
    "aaj ki bikri": "આજનું વેચાણ|આજનું વેચાણ કેટલું|aajnu vechaan", "undo": "રદ કરો|પાછું લો|rad karo|paachhu lo",
    "haan": "હા|haa|બરાબર|barabar", "nahi": "ના|નહીં|nahi", "aur": "અને|ane",
}

ITEM_NAMES = {
    "Aloo": "બટાકા|બટાકું|bataka|bataku",
    "Pyaaz": "ડુંગળી|dungali|dungli",
    "Tamatar": "ટામેટાં|ટામેટા|tameta",
    "Gajar": "ગાજર|gajar",
    "Bhindi": "ભીંડા|bhinda",
    "Baingan": "રીંગણ|ringan|ringna",
    "Matar": "લીલા વટાણા|leela vatana",
    "Kheera": "કાકડી|kakdi|kakadi",
    "Adrak": "આદુ|aadu",
    "Lahsun": "લસણ|lasan",
    "Nimbu": "લીંબુ|limbu",
    "Kela": "કેળાં|kela",
    "Seb": "સફરજન|safarjan",
    "Aam": "કેરી|keri",
    "Angoor": "દ્રાક્ષ|draaks",
    "Chawal": "ચોખા|chokha",
    "Aata": "ઘઉંનો લોટ|ghauno lot|ghau no lot",
    "Toor Dal": "તુવેરની દાળ|tuverni daal|તુવેર દાળ|tuver dal",
    "Namak": "મીઠું|mithu",
    "Cheeni": "ખાંડ|khaand",
    "Doodh": "દૂધ|dudh",
    "Poha": "પૌંઆ|pauaa",
}

NAVIGATION = {
    "show": "બતાવો|દેખાડો|bataavo|batavo|dekhado",
    "open": "ખોલો|kholo",
    "counter": "કાઉન્ટર|kauntar|kounter|પાછા જાઓ|હોમ પર જાઓ|મુખ્ય પાનાં પર જાઓ|paachha jao|pachha jao|home par jao",
    "requests": "ગ્રાહકોની વિનંતીઓ|વિનંતીઓ|grahakoni vinantio|vinantio",
    "bills": "બિલો|બિલની યાદી|bilo|biloni yaadi|bilni yaadi",
    "activity": "પ્રવૃત્તિઓ|pravruttio|pravrutio",
    "khata": "ખાતું|ખાતા|ખાતે|ખાતાવહી|khaatu|khatavahi",
    "stock": "સ્ટોક|જથ્થો|jaththo",
    "galla": "ગલ્લો|રોકડ પેટી|gallo|rokad peti",
    "suppliers": "સપ્લાયર|પુરવઠાકાર|puravathakar",
    "upi": "યુપીઆઈ|યુપીઆઇ|yupiai",
    "online": "ઓનલાઇન|ઑનલાઇન|onlain",
    "settings": "સેટિંગ્સ|settingz",
}

PRODUCTS = {
    "Chawal": "ચોખા|chokha", "Cheeni": "ખાંડ|khaand", "Doodh": "દૂધ|dudh",
    "Namak": "મીઠું|mithu", "Ande": "ઈંડાં|ઇંડા|inda", "Sabun": "સાબુ|saabu",
    "Sarson Tel": "રાઈનું તેલ|rainu tel", "Toor Dal": "તુવેરની દાળ|tuverni daal", "Moong Dal": "મગની દાળ|magni daal",
    "Aata": "ઘઉંનો લોટ|ghauno lot", "Ghee": "ઘી|ghi",
}
