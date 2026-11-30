from ._pack import cardinals

NUMBERS = cardinals("""
सून्य|soonya एक|ek|इक|ik दो|दोय|doy|doi तीन|tin|तीण|teen चार|च्यार|chyaar
पांच|पाँच|paanch छै|chhai|छः सात|saat आठ|aath नौ|nau दस|das
इग्यारा|igyara|ग्यारा|gyara बारा|bara तेरा|tera चौदा|chauda पंद्रा|pandra
सोळा|sola सतरा|satra अठारा|athara उन्नीस|unnis बीस|bees
""")
NUMBERS.update({
    word: str(value)
    for value, variants in (
        (21, "इक्कीस|ikkis"), (22, "बाईस|bais"), (23, "तेईस|teis"), (24, "चौबीस|chaubis"),
        (30, "तीस|tees"), (40, "चालीस|chalis"), (50, "पचास|pachas"),
        (60, "साठ|saath"), (70, "सत्तर|sattar"), (80, "अस्सी|assi"),
        (90, "नब्बै|nabbai|nabbe"), (100, "सौ|sau"),
    )
    for word in variants.split("|")
})

CLOSE_WORDS = {
    "subah": "सवेरै|सवेर|saverai|saver",
    "doodh wale ko": "दूधवाळै नै|doodhwalai nai|doodhwaalai nai",
    "purana udhaar": "पुराणो उधार|puraano udhaar|purano udhaar",
    "cash": "नकद|nakad",
    "diye": "दिया|diya",
    "ab": "अब|ab",
    "galle mein": "गल्लै मांय|gallai maay|gallai maan",
    "hai": "था|tha|है|hai",
}
CLOSE_JOINERS = "अर|ar|पाछै|paachai"

WORDS = {
    "kg": "किलो|केजी|किलोग्राम", "gram": "ग्राम|गराम|garaam", "litre": "लीटर|लिटर|litar",
    "ml": "एमएल|एम एल|मिलीलीटर|मिली लिटर|mililitar",
    "packet": "पैकिट|paikit", "dozen": "दरजन|darjan",
    "rupaye": "रुपिया|रुपया|रुप्या|rupiya|rupya",
    "hazaar": "हजार|hajaar",
    "0.5": "आधो|आधी|आधा|aadho|aadha|aadhi", "0.25": "पाव|paav",
    "0.75": "पौणो|pauno", "sawa": "सवा|sava", "1.5": "डेढ़|डेढ|dedh", "2.5": "ढाई|dhai",
    "de do": "द्यौ|द्यो|देओ|deo|dyo|dyau|दे द्यो|de dyo",
    "please": "चाइजै|chaijai|लीज्यो|leejyo|लेवो|levo",
    "khata mein likho": "खातै में लिखो|khatai mein likho|खाते में लिख द्यो|khate mein likh dyo",
    "chuka diya": "चुका दियो|chuka diyo|जमा कर दियो|jama kar diyo",
    "aaya": "आयो|आयौ|aayo|aayau",
    "khatam": "खूट गयो|खूट गई|खूट गया|khoot gayo|khoot gayi|khoot gaya",
    "kitna": "कितरो|कितरी|कितरा|kitro|kitari|kitra|कितणो|kitano",
    "baaki": "बाकी|baaki", "remind": "याद दिलावो|yaad dilaavo", "hatao": "काढ द्यो|kaadh dyo",
    "aaj ki bikri": "आज री बिक्री|aaj ri bikri", "haan": "हां|हाँ|हौ", "nahi": "कोनी|koni",
    "aur": "अर|ar",
}

PRODUCTS = {
    "Chawal": "चावळ|चांवल|chaaval|chaanval",
    "Cheeni": "खांड|खाँड|khaand",
    "Doodh": "दूध|doodh",
}

ITEM_NAMES = {
    "Aloo": "आलू|alu", "Pyaaz": "कांदो|कांदा|kaando|kando",
    "Chawal": PRODUCTS["Chawal"], "Cheeni": PRODUCTS["Cheeni"],
    "Doodh": PRODUCTS["Doodh"], "Moong Dal": "मूंग री दाळ|moong ri daal",
    "Toor Dal": "तूर री दाळ|toor ri daal", "Aata": "गेहूं रो आटो|gehun ro aato",
    "Ghee": "घी|ghee", "Bajra": "बाजरो|bajro", "Gud": "गुड़|gud",
}

NAVIGATION = {
    "show": "दिखावो|dikhaavo|dikhavo", "open": "खोलो|kholo|खोलो सा|kholo sa",
    "counter": "पाछो जावो|paacho jaavo|पाछै जाओ|paachai jao",
    "khata": "खातो|खातै|khaato|khatai",
}
