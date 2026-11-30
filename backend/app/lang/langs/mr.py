from ._pack import cardinals

NUMBERS = cardinals("""
शून्य|shunya एक|ek दोन|don तीन|teen चार|chaar पाच|paach सहा|saha सात|saat आठ|aath नऊ|nau
दहा|daha अकरा|akara बारा|bara तेरा|tera चौदा|chauda पंधरा|pandhara सोळा|sola सतरा|satara अठरा|athara एकोणीस|ekonis
वीस|vees एकवीस|ekvees बावीस|bavees तेवीस|tevees चोवीस|chovees पंचवीस|panchvees सव्वीस|savvis सत्तावीस|sattavis अठ्ठावीस|atthavis एकोणतीस|ekontis
तीस|tees एकतीस बत्तीस तेहतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस
चाळीस|chalis एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास
पन्नास|pannas एकावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ
साठ|saath एकसष्ट बासष्ट त्रेसष्ट चौसष्ट पासष्ट सहासष्ट सदुसष्ट अडुसष्ट एकोणसत्तर
सत्तर|sattar एकाहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी
ऐंशी|aishi एक्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद
नव्वद|navvad एक्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव नव्याण्णव
शंभर|shambhar
""")

CLOSE_WORDS = {
    "subah": "सकाळी|sakaali|sakali",
    "doodh wale ko": "दूधवाल्याला|doodhwaalyala|dudhvalyala",
    "purana udhaar": "जुनी उधारी|juni udhaari|जुन्या उधारीचे|junya udhariche",
    "cash": "रोख|rokh",
    "diye": "दिले|dile",
    "ab": "आता|aata",
    "galle mein": "गल्ल्यात|gallyaat|gallyat",
    "hai": "होते|hote|आहेत|aahet|ahet",
}
CLOSE_JOINERS = "आणि|aani|मग|mag"

WORDS = {
    "please": "कृपया|krupaya|पाहिजे|pahije|हवं|hava|घ्या|ghya|द्याल का|dyaal ka",
    "daam": "किंमत|kimat",
    "sau": "शे|she|एकशे|ekshe", "hazaar": "हजार|हजारांचे|hajaar",
    "2 sau": "दोनशे|donshe", "3 sau": "तीनशे|teenshe", "4 sau": "चारशे|chaarshe",
    "5 sau": "पाचशे|paachshe", "6 sau": "सहाशे|sahaashe", "7 sau": "सातशे|saatshe",
    "8 sau": "आठशे|aathshe", "9 sau": "नऊशे|naushe",
    "0.5": "अर्धा|अर्धी|अर्धे|ardha|ardhi|ardhe", "0.25": "पाव|paav|पावभर|paavbhar",
    "0.75": "पाऊण|paaun", "sawa": "सव्वा|savva", "1.5": "दीड|deed", "2.5": "अडीच|adeech",
    "rupaye": "रुपये|रुपया|रुपयांचे|रुपयाला|rupaye|rupaya",
    "kg": "किलो|केजी|किलोग्रॅम", "gram": "ग्रॅम|ग्राम", "litre": "लिटर|लीटर",
    "ml": "एमएल|एम एल|मिलिलिटर|मिलीलीटर|मिली लिटर|mililitar", "packet": "पाकीट|पॅकेट|paakit",
    "dozen": "डझन|dazan",
    "de do": "द्या|दे|dya", "khata mein likho": "खात्यात लिहा|खात्यात टाका|khatyat liha|khatyat taka|उधारीवर लिहा|udharivar liha",
    "udhaar likho": "उधार लिहा|udhaar liha|udhar liha",
    "chuka diya": "भरले|भरली|दिले|bharle|bharli|dile", "paid": "पैसे दिले|paise dile",
    "kitna": "किती|kiti", "baaki": "बाकी|शिल्लक|shillak", "remind": "आठवण करून द्या|aathavan karun dya",
    "hatao": "काढून टाका|काढा|kadhun taka|kaadha", "aaj ki bikri": "आजची विक्री|aajchi vikri",
    "undo": "रद्द करा|मागे घ्या|radda kara|rad kara|mage ghya",
    "haan": "हो|होय|ho|hoy", "nahi": "नको|nako|नाही|naahi", "aur": "आणि|aani",
}

ITEM_NAMES = {
    "Aloo": "बटाटा|बटाटे|batata|batate",
    "Pyaaz": "कांदा|कांदे|kanda|kaanda|kande",
    "Tamatar": "टोमॅटो|टोमाटो|tomato",
    "Gajar": "गाजर|gajar",
    "Bhindi": "भेंडी|bhendi",
    "Baingan": "वांगे|वांगी|vaange|vangi",
    "Matar": "मटार|mataar",
    "Kheera": "काकडी|kakadi|kakdi",
    "Adrak": "आले|aale",
    "Lahsun": "लसूण|lasoon|lasun",
    "Nimbu": "लिंबू|limbu",
    "Kela": "केळे|केळी|kele|keli",
    "Seb": "सफरचंद|safarchand|safar chand",
    "Aam": "आंबा|आंबे|aamba|amba|aambe",
    "Angoor": "द्राक्षे|draakshae|drakshe",
    "Chawal": "तांदूळ|तांदुळ|taandul",
    "Aata": "गव्हाचे पीठ|gavhache peeth|कणीक|kanik",
    "Toor Dal": "तूर डाळ|tur daal|tur dal",
    "Namak": "मीठ|meeth",
    "Cheeni": "साखर|saakhar|sakhar",
    "Doodh": "दूध|dudh",
    "Poha": "पोहे|pohe",
}

NAVIGATION = {
    "show": "दाखवा|daakhava|dakhva|dakhawa",
    "open": "उघडा|ughada|ughda",
    "counter": "काउंटर|kaauntar|kounter|मागे जा|मुख्य पान|मुख्य पानावर जा|mage ja|maage ja|mukhya paan",
    "requests": "ग्राहकांच्या मागण्या|मागण्या|grahakanchya maaganya|maaganya|magnya",
    "bills": "बिले|बिलांची यादी|bile|bilanchi yaadi",
    "activity": "हालचाली|अलीकडील घडामोडी|haalchaali|halchali",
    "khata": "खाते|खाता|खातं|खातेवही|khaate|khatevahi",
    "stock": "साठा|स्टॉक|saatha|satha",
    "galla": "गल्ला|रोकड पेटी|gallaa|rokad peti",
    "suppliers": "पुरवठादार|सप्लायर|puravathadaar|puravthadar",
    "upi": "यूपीआय|युपीआय|yupiaay",
    "online": "ऑनलाइन|ऑनलाईन|onlain",
    "settings": "सेटिंग्ज|सेटिंग्स|settingz",
}

PRODUCTS = {
    "Chawal": ITEM_NAMES["Chawal"], "Cheeni": "साखर|saakhar", "Doodh": "दूध|dudh",
    "Namak": "मीठ|meeth", "Ande": "अंडी|अंडे|andi", "Sabun": "साबण|saaban",
    "Sarson Tel": "मोहरीचे तेल|mohariche tel", "Toor Dal": "तूर डाळ|tur daal", "Moong Dal": "मूग डाळ|moog daal",
    "Aata": "गव्हाचे पीठ|gavhache peeth|कणीक|kanik", "Ghee": "तूप|toop",
}
