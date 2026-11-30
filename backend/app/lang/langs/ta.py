from ._pack import decimal_cardinals

NUMBERS = decimal_cardinals(
    "பூஜ்ஜியம்|poojiyam ஒன்று|ondru இரண்டு|irandu மூன்று|moondru நான்கு|naangu ஐந்து|aindhu ஆறு|aaru ஏழு|ezhu எட்டு|ettu ஒன்பது|onbadhu",
    "பத்து|pathu இருபது|irubadhu முப்பது|muppadhu நாற்பது|naarbadhu ஐம்பது|aimbadhu அறுபது|arubadhu எழுபது|ezhubadhu எண்பது|enbadhu தொண்ணூறு|thonnooru",
    "பதின்|pathin_ இருபத்து|irubaththu_ முப்பத்து|muppaththu_ நாற்பத்து|naarpaththu_ ஐம்பத்து|aimbaththu_ அறுபத்து|arubaththu_ எழுபத்து|ezhubaththu_ எண்பத்து|enbaththu_ தொண்ணூற்று|thonnootru_",
    "நூறு|nooru",
    eleven=("பதினொன்று|pathinonru பன்னிரண்டு|pannirandu பதின்மூன்று|pathinmoondru பதினான்கு|pathinaangu "
            "பதினைந்து|pathinaindhu பதினாறு|pathinaaru பதினேழு|pathinezhu பதினெட்டு|pathinettu பத்தொன்பது|pathonbadhu"),
)
_STEMS = "இருபத்த முப்பத்த நாற்பத்த ஐம்பத்த அறுபத்த எழுபத்த எண்பத்த தொண்ணூற்ற".split()
_ENDINGS = "ொன்று ிரண்டு ுமூன்று ுநான்கு ைந்து ாறு ேழு ெட்டு ொன்பது".split()
_ROMAN_STEMS = "irubathth muppathth naarpathth aimbathth arubathth ezhubathth enbathth thonnootr".split()
for decade, (stem, roman) in enumerate(zip(_STEMS, _ROMAN_STEMS), 2):
    for one, (ending, spoken) in enumerate(zip(_ENDINGS, (
        "ondru", "irandu", "umoondru", "unaangu", "aindhu", "aaru", "ezhu", "ettu", "onbadhu",
    )), 1):
        NUMBERS[stem + ending] = str(decade * 10 + one)
        NUMBERS[roman + spoken] = str(decade * 10 + one)

CLOSE_WORDS = {
    "subah": "காலையில்|kaalaiyil",
    "doodh wale ko": "பால்காரருக்கு|paalkaararukku|paalkararukku",
    "purana udhaar": "பழைய பாக்கிக்கு|pazhaiya baakkikku",
    "cash": "ரொக்கமாகக்|ரொக்கமாக|rokkamaaga|பணமாக|panamaaga",
    "diye": "கொடுத்தேன்|kodutthen|koduthen",
    "ab": "இப்போது|ippodhu|ippo",
    "galle mein": "கல்லாவில்|kallaavil|kallavil|பணப்பெட்டியில்|panappettiyil",
    "hai": "இருந்தது|irundhadhu|இருக்கு|irukku",
}
CLOSE_JOINERS = "அப்புறம்|appuram|பிறகு|piragu"

WORDS = {
    "please": "தயவுசெய்து|தயவு செய்து|dayavuseidhu|தாருங்கள்|thaarungal|தாருங்க|thaarunga|வேண்டும்|vendum|வேணும்|venum|எடுத்துக்கொள்ளுங்கள்|eduthukkollungal|தரவும்|tharavum",
    "daam": "விலை|vilai",
    "1": "ஒரு|oru|onnu", "2": "ரெண்டு|rendu", "3": "மூணு|moonu", "4": "நாலு|naalu",
    "5": "அஞ்சு|anju", "7": "elu", "9": "onpathu", "10": "paththu",
    "sau": "நூற்று|nootru", "hazaar": "ஆயிரம்|ஆயிரத்து|aayiram|ayiram|aayirathu",
    "2 sau": "இருநூறு|இருநூற்று|irunooru|irunootru", "3 sau": "முந்நூறு|munnooru",
    "4 sau": "நானூறு|naanooru", "5 sau": "ஐந்நூறு|ainnooru", "6 sau": "அறுநூறு|arunooru",
    "7 sau": "எழுநூறு|ezhunooru", "8 sau": "எண்ணூறு|ennooru", "9 sau": "தொள்ளாயிரம்|thollaayiram",
    "0.5": "அரை|arai", "0.25": "கால்|kaal", "0.75": "முக்கால்|mukkaal",
    "1.25": "ஒன்றே கால்|ondre kaal", "1.5": "ஒன்றரை|ondrarai", "2.5": "இரண்டரை|irandarai", "rupaye": "ரூபாய்|ரூபாய்க்கு|roobai|roopai|rubai",
    "kg": "கிலோ|கேஜி|கிலோகிராம்|kilo|keji", "gram": "கிராம்|kiraam|giraam", "litre": "லிட்டர்|லீட்டர்|littar|leeter",
    "ml": "எம்எல்|எம் எல்|மில்லிலிட்டர்|மில்லி லிட்டர்|millilittar",
    "packet": "பாக்கெட்|பாக்கெட்டுகள்|paakket", "dozen": "டஜன்|dajan",
    "de do": "கொடுங்கள்|கொடு|குடுங்க|கொடுங்க|kodungal|kodu|kudunga|kodunga",
    "khata mein likho": "கணக்கில் போடுங்க|கணக்கில் எழுதுங்கள்|kanakkil podunga|kanakkil ezhuthungal|கடனில் போடுங்க|kadanil podunga",
    "chuka diya": "கட்டினார்|செலுத்தினார்|kattinaar|seluthinaar", "paid": "பணம் கொடுத்தாச்சு|panam koduthaachu",
    "kitna": "எவ்வளவு|evvalavu|evlo|எவ்ளோ", "baaki": "பாக்கி|baakki|மீதி|meethi",
    "remind": "நினைவூட்டுங்கள்|நினைவூட்டுங்க|ninaivoottungal|ninaivoottunga",
    "hatao": "நீக்குங்கள்|எடுத்துடுங்க|neekkungal|eduthudunga",
    "aaj ki bikri": "இன்றைய விற்பனை|இன்னைக்கு விற்பனை|indraiya virpanai|innaikku virpanai",
    "undo": "ரத்து செய்யுங்கள்|ரத்து பண்ணுங்க|rathu seiyungal|rathu pannunga",
    "haan": "ஆம்|ஆமாம்|aam|aamaam", "nahi": "இல்லை|வேண்டாம்|illai|vendaam", "aur": "மற்றும்|matrum",
}

ITEM_NAMES = {
    "Aloo": "உருளைக்கிழங்கு|urulaikizhangu|urulai kilangu",
    "Pyaaz": "வெங்காயம்|vengaayam|vengayam",
    "Tamatar": "தக்காளி|thakkaali|thakkali",
    "Gajar": "கேரட்|kerat",
    "Bhindi": "வெண்டைக்காய்|vendaikkai|vendakkai",
    "Baingan": "கத்தரிக்காய்|katharikkai",
    "Matar": "பட்டாணி|pattani",
    "Kheera": "வெள்ளரிக்காய்|vellarikkai",
    "Adrak": "இஞ்சி|inji",
    "Lahsun": "பூண்டு|poondu",
    "Nimbu": "எலுமிச்சை|elumichai",
    "Kela": "வாழைப்பழம்|vaazhaipazham|vazhaipazham",
    "Seb": "ஆப்பிள்|aappil",
    "Aam": "மாம்பழம்|maambazham|mampazham",
    "Angoor": "திராட்சை|thiraatchai",
    "Chawal": "அரிசி|arisi",
    "Aata": "கோதுமை மாவு|gothumai maavu",
    "Toor Dal": "துவரம் பருப்பு|thuvaram paruppu",
    "Namak": "உப்பு|uppu",
    "Cheeni": "சர்க்கரை|sarkkarai|சீனி|seeni",
    "Doodh": "பால்|paal",
    "Sooji": "ரவை|ravai",
}

NAVIGATION = {
    "show": "காட்டுங்கள்|காட்டுங்க|காட்டு|kaattungal|kaattunga|kaattu",
    "open": "திறக்கவும்|திறங்க|thirakkavum|thiranga",
    "counter": "கவுண்டர்|kavuntar|kavunder|முகப்புக்குச் செல்லுங்கள்|முகப்பு|பின்னால் போ|mugappukku sellungal|mugappu|pinnaal po",
    "requests": "வாடிக்கையாளர் கோரிக்கைகள்|கோரிக்கைகள்|korikkaigal",
    "bills": "பில்கள்|பில்களின் பட்டியல்|bilgal|pilgal",
    "activity": "செயல்பாடு|செயல்பாடுகள்|seyalpaadu|seyalpaadugal",
    "khata": "கணக்கு|கணக்குப் புத்தகம்|காதா|காதே|காத்தா|காத்தே|kanakku|kanakku puthagam",
    "stock": "இருப்பு|ஸ்டாக்|iruppu|staak",
    "galla": "கல்லா|பணப்பெட்டி|kallaa|panappetti",
    "suppliers": "சப்ளையர்|விநியோகஸ்தர்|saplayar|viniyogasthar",
    "upi": "யுபிஐ|யூபிஐ|yupiai",
    "online": "ஆன்லைன்|aanlain",
    "settings": "அமைப்புகள்|செட்டிங்ஸ்|amaippugal|settingz",
}

PRODUCTS = {
    "Chawal": "அரிசி|arisi", "Cheeni": "சர்க்கரை|sarkkarai|சீனி|seeni", "Doodh": "பால்|paal",
    "Namak": "உப்பு|uppu", "Ande": "முட்டை|muttai|முட்டைகள்|muttaigal",
    "Sabun": "சோப்பு|soappu|soppu|soapppu", "Sarson Tel": "கடுகு எண்ணெய்|kadugu ennai",
    "Toor Dal": "துவரம் பருப்பு|thuvaram paruppu", "Moong Dal": "பாசிப்பருப்பு|paasipparuppu",
    "Aata": "கோதுமை மாவு|gothumai maavu", "Ghee": "நெய்|nei|ney",
}
