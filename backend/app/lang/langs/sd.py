from ._pack import cardinals

NUMBERS = cardinals("""
सिफ़र|sifar हिकु|हिक|hik|hiku ॿ|ब॒|बा|ba टे|ट्रे|te|tre चारि|चार|chaar पंज|panj छ|छह|chha सत|sat अठ|ath नवं|नँवँ|navan
ॾह|ड॒ह|dah यारहं|yarahan ॿारहं|बारहं|barahan तेरहं|terahan चोॾहं|chodahan पंद्रहं|pandrah सोरहं|sorahan सत्रहं|satrahan अड़हं|arahan ऊणीह|uneeh
वीह|veeh एकीह ॿावीह टेवीह चोवीह पंजवीह छवीह सतावीह अठावीह उणटीह
टीह|teeh एकटीह ॿटीह टेटीह चोटीह पंजटीह छटीह सतटीह अठटीह उणेतालीह
चालीह|chaaleeh एकेतालीह ॿाएतालीह टेतालीह चोएतालीह पंजेतालीह छाएतालीह सतेतालीह अठेतालीह उणवंजाह
पंजाह|panjaah|panjah एकवंजाह ॿावंजाह टेवंजाह चोवंजाह पंजवंजाह छावंजाह सतवंजाह अठवंजाह उणहठि
सठि|sathi एकहठि ॿाहठि टेहठि चोहठि पंजहठि छाहठि सतहठि अठहठि उणहतरि
सतरि|satari एकहतरि ॿाहतरि टेहतरि चोहतरि पंजहतरि छाहतरि सतहतरि अठहतरि उणासी
असी|asee एकासी ॿिआसी टिआसी चोरासी पंजासी छहासी सतासी अठासी उणानवे
नवे|nave एकानवे ॿिआनवे टिआनवे चोरानवे पंजानवे छहानवे सतानवे अठानवे नवानवे
सउ|sao
""")

CLOSE_WORDS = {
    "subah": "सुबुह|subuh|सुबह",
    "doodh wale ko": "खीर वारे खे|kheer waare khe|kheer vare khe",
    "purana udhaar": "पुराणे उधार जा|purane udhaar ja",
    "cash": "नक़द|नकद|nakad",
    "diye": "ॾिना|डिना|dina",
    "ab": "हाणे|haane",
    "galle mein": "गल्ले में|galle mein",
    "hai": "हुआ|hua|आहिन|aahin",
}
CLOSE_JOINERS = "ऐं|ain|पोइ|poi"

WORDS = {
    "kg": "किलो|केजी|किलोग्राम", "gram": "ग्राम|graam", "litre": "लीटर|लीटरु|litaru",
    "ml": "एमएल|एम एल|मिलीलीटर|मिली लीटर|mililitaru",
    "packet": "पैकेट|पैकेटु|paiketu", "dozen": "दर्जन",
    "rupaye": "रुपिया|रुपयो|रुपये|रुपयनि|rupia|rupiyo|rupeya",
    "hazaar": "हज़ारु|हजारु|hazaaru", "lakh": "लखु|lakhu",
    "2 sau": "बा सौ|ॿ सउ|ba sau|ba sao",
    "0.5": "अधु|अधो|अध|adhu|adho|adh", "0.25": "पाउ|paau",
    "1.5": "डेढ़ु|dedhu", "2.5": "अढाई|अढ़ाई|adhai",
    "de do": "ॾियो|डियो|डि॒यो|diyo|दियो",
    "please": "महिरबानी|मेहिरबानी|meherbani",
    "khata mein likho": "खाते में लिखो|खाते में लिखियो|khate mein likhiyo", "baaki": "बाक़ी|बाकी",
    "chuka diya": "जमा कया|jama kaya", "kitna": "केतिरो|केतरौ|ketiro|ketro|kitro|केतिरी|ketiri",
    "daam": "अघु|aghu", "remind": "याद करायो|yaad karaayo", "hatao": "कढो|kadho",
    "aaj ki bikri": "अॼु जी विक्री|अजु जी विक्री|aju ji vikri",
    "haan": "हा|हाँ", "nahi": "न|ना", "aur": "ऐं|ain",
}

PRODUCTS = {
    "Chawal": "चांवर|चाँवर|चांवरु|chanwar|chaanwar",
    "Namak": "लूणु|लूण|loonu",
    "Doodh": "खीरु|kheeru",
}

ITEM_NAMES = {
    "Aloo": "पटाटा|पटाटो|patata|patato",
    "Pyaaz": "बसर|बसरु|basar|basal",
    "Baingan": "वांगण|vaangan|vangan",
    "Tamatar": "टमाटा|tamata",
    "Bhindi": "भिंडियूं|bhindyoon",
    "Chawal": PRODUCTS["Chawal"],
    "Namak": PRODUCTS["Namak"],
    "Doodh": PRODUCTS["Doodh"],
    "Seb": "सूफ़|soof",
    "Ande": "आना|aana",
}

NAVIGATION = {
    "show": "ॾेखारियो|देखारियो|dekhaariyo", "open": "खोलियो|kholiyo",
    "counter": "वापस वञो|wapas vanjo", "khata": "खातो|खाते|khaato",
}
