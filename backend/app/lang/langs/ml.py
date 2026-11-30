from ._pack import decimal_cardinals

NUMBERS = decimal_cardinals(
    "പൂജ്യം|poojyam ഒന്ന്|onnu രണ്ട്|randu മൂന്ന്|moonnu നാല്|naalu അഞ്ച്|anchu ആറ്|aaru ഏഴ്|ezhu എട്ട്|ettu ഒൻപത്|onpathu",
    "പത്ത്|pathu ഇരുപത്|irupathu മുപ്പത്|muppathu നാൽപ്പത്|naalppathu അൻപത്|anpathu അറുപത്|arupathu എഴുപത്|ezhupathu എൺപത്|enpathu തൊണ്ണൂറ്|thonnooru",
    "പതി|pathi ഇരുപത്തി|irupathi_ മുപ്പത്തി|muppathi_ നാൽപ്പത്തി|naalppathi_ അൻപത്തി|anpathi_ അറുപത്തി|arupathi_ എഴുപത്തി|ezhupathi_ എൺപത്തി|enpathi_ തൊണ്ണൂറ്റി|thonnootti_",
    "നൂറ്|nooru",
    eleven=("പതിനൊന്ന്|pathinonnu പന്ത്രണ്ട്|panthrandu പതിമൂന്ന്|pathimoonnu പതിനാല്|pathinaalu "
            "പതിനഞ്ച്|pathinanchu പതിനാറ്|pathinaaru പതിനേഴ്|pathinezhu പതിനെട്ട്|pathinettu പത്തൊൻപത്|pathonpathu"),
)
_STEMS = "ഇരുപത്ത മുപ്പത്ത നാൽപ്പത്ത അൻപത്ത അറുപത്ത എഴുപത്ത എൺപത്ത തൊണ്ണൂറ്റ".split()
_ENDINGS = "ിയൊന്ന് ിരണ്ട് ിമൂന്ന് ിനാല് ിയഞ്ച് ിയാറ് ിയേഴ് ിയെട്ട് ിയൊൻപത്".split()
_ROMAN_STEMS = "irupath muppath naalppath anpath arupath ezhupath enpath thonnoott".split()
for decade, (stem, roman) in enumerate(zip(_STEMS, _ROMAN_STEMS), 2):
    for one, (ending, spoken) in enumerate(zip(_ENDINGS, (
        "iyonnu", "irandu", "imoonnu", "inaalu", "iyanchu", "iyaaru", "iyezhu", "iyettu", "iyonpathu",
    )), 1):
        NUMBERS[stem + ending] = str(decade * 10 + one)
        NUMBERS[roman + spoken] = str(decade * 10 + one)

CLOSE_WORDS = {
    "subah": "രാവിലെ|raavile|ravile",
    "doodh wale ko": "പാൽക്കാരന്|പാൽക്കാരന്‌|paalkkaaranu|paalkkaranu",
    "purana udhaar": "പഴയ കടത്തിന്റെ|pazhaya kadathinte|pazhaya kadattinte",
    "cash": "പണമായി|panamaayi|panamayi",
    "diye": "കൊടുത്തു|koduthu",
    "ab": "ഇപ്പോൾ|ippol",
    "galle mein": "പണപ്പെട്ടിയിൽ|panappettiyil",
    "hai": "ഉണ്ടായിരുന്നു|undaayirunnu|ഉണ്ട്|undu",
}
CLOSE_JOINERS = "പിന്നെ|pinne|എന്നിട്ട്|ennittu"

WORDS = {
    "please": "ദയവായി|dayavaayi|dayavayi|വേണം|venam|തരാമോ|tharaamo|എടുത്തോളൂ|edutholoo",
    "daam": "വില|vila",
    "1": "ഒരു|oru", "9": "ഒമ്പത്|ombathu", "50": "അമ്പത്|ambathu",
    "sau": "നൂറ്റി|nootti", "hazaar": "ആയിരം|ആയിരത്തി|aayiram|ayiram|aayirathi",
    "2 sau": "ഇരുനൂറ്|ഇരുനൂറ്റി|irunooru|irunootti", "3 sau": "മുന്നൂറ്|munnooru",
    "4 sau": "നാനൂറ്|naanooru", "5 sau": "അഞ്ഞൂറ്|anjooru", "6 sau": "അറുനൂറ്|arunooru",
    "7 sau": "എഴുനൂറ്|ezhunooru", "8 sau": "എണ്ണൂറ്|ennooru", "9 sau": "തൊള്ളായിരം|thollaayiram",
    "0.5": "അര|ara|പകുതി|pakuthi", "0.25": "കാൽ|kaal", "0.75": "മുക്കാൽ|mukkaal",
    "1.25": "ഒന്നേകാൽ|onnekaal", "1.5": "ഒന്നര|onnara", "2.5": "രണ്ടര|randara",
    "rupaye": "രൂപ|roopa|rupa", "kg": "കിലോ|കെജി|കിലോഗ്രാം|kilo|keji", "gram": "ഗ്രാം|graam",
    "litre": "ലിറ്റർ|ലീട്ടർ|littar|leeter", "ml": "എംഎൽ|എം എൽ|മില്ലിലിറ്റർ|മില്ലി ലിറ്റർ|millilittar", "packet": "പാക്കറ്റ്|paakkattu|paakket", "dozen": "ഡസൻ|dasan",
    "de do": "തരൂ|തരണം|tharoo|tharanam", "khata mein likho": "കണക്കിൽ എഴുതൂ|കടത്തിൽ എഴുതൂ|kanakkil ezhuthoo|kadathil ezhuthoo",
    "chuka diya": "അടച്ചു|തീർത്തു|adachu|theerthu", "paid": "പണം കൊടുത്തു|panam koduthu",
    "kitna": "എത്ര|ethra", "baaki": "ബാക്കി|baakki|ബാക്കിയുണ്ട്|baakkiyundu", "remind": "ഓർമ്മിപ്പിക്കൂ|ഓർമിപ്പിക്കൂ|ormippikkoo",
    "hatao": "നീക്കം ചെയ്യൂ|എടുത്തുകളയൂ|neekkam cheyyoo|eduthukalayoo",
    "aaj ki bikri": "ഇന്നത്തെ വിൽപ്പന|ഇന്നത്തെ വില്പന|innathe vilppana", "undo": "റദ്ദാക്കൂ|raddaakkoo",
    "haan": "അതെ|athe|ശരി|shari", "nahi": "ഇല്ല|വേണ്ട|illa|venda", "aur": "കൂടാതെ|koodathe",
}

ITEM_NAMES = {
    "Aloo": "ഉരുളക്കിഴങ്ങ്|urulakizhangu|urulakkizhangu",
    "Pyaaz": "സവാള|savaala|savala",
    "Tamatar": "തക്കാളി|thakkaali|thakkali",
    "Gajar": "കാരറ്റ്|kaarattu",
    "Bhindi": "വെണ്ടയ്ക്ക|വെണ്ടക്ക|vendakka|vendaykka",
    "Baingan": "വഴുതന|vazhuthana",
    "Matar": "പച്ചപ്പട്ടാണി|pachappataani",
    "Kheera": "വെള്ളരിക്ക|vellarikka",
    "Adrak": "ഇഞ്ചി|inji",
    "Lahsun": "വെളുത്തുള്ളി|veluthulli",
    "Nimbu": "നാരങ്ങ|naaranga|naranga",
    "Kela": "വാഴപ്പഴം|പഴം|vaazhappazham|vazhappazham",
    "Seb": "ആപ്പിൾ|aappil",
    "Aam": "മാമ്പഴം|maambazham|mambazham",
    "Angoor": "മുന്തിരി|munthiri",
    "Chawal": "അരി|ari",
    "Aata": "ഗോതമ്പുപൊടി|ഗോതമ്പ് പൊടി|gothambupodi|gothambu podi",
    "Toor Dal": "തുവരപ്പരിപ്പ്|thuvarapparippu",
    "Namak": "ഉപ്പ്|uppu",
    "Cheeni": "പഞ്ചസാര|panchasaara|panchasara",
    "Doodh": "പാൽ|paal",
    "Sooji": "റവ|rava",
}

NAVIGATION = {
    "show": "കാണിക്കൂ|കാണിക്കണം|kaanikkuka|kaanikkoo|kaanikkane",
    "open": "തുറക്കൂ|തുറക്കുക|thurakkoo|thurakkuka",
    "counter": "കൗണ്ടർ|kauntar|kounter|പിന്നോട്ട് പോകൂ|തിരിച്ചു പോകൂ|ഹോമിലേക്ക് പോകൂ|pinnottu pokoo|thirichu pokoo|homilekku pokoo",
    "requests": "ഉപഭോക്താക്കളുടെ അഭ്യർത്ഥനകൾ|അഭ്യർത്ഥനകൾ|abhyarthanakal",
    "bills": "ബില്ലുകൾ|ബില്ലുകളുടെ പട്ടിക|billukal|billukalude pattika",
    "activity": "പ്രവർത്തനങ്ങൾ|pravarthanangal",
    "khata": "കണക്ക്|കണക്കുപുസ്തകം|ഖാതാ|ഖാതെ|ഖാതേ|kanakku|kanakkupusthakam",
    "stock": "സ്റ്റോക്ക്|ശേഖരം|stokk|shekharam",
    "galla": "പണപ്പെട്ടി|panappetti",
    "suppliers": "സപ്ലയർ|വിതരണക്കാരൻ|saplayar|vitharanakkaran",
    "upi": "യുപിഐ|യു.പി.ഐ|yupiai",
    "online": "ഓൺലൈൻ|onlain",
    "settings": "സെറ്റിങ്സ്|ക്രമീകരണങ്ങൾ|kramikaranangal",
}

PRODUCTS = {
    "Chawal": "അരി|ari", "Cheeni": "പഞ്ചസാര|panchasaara", "Doodh": "പാൽ|paal",
    "Namak": "ഉപ്പ്|uppu", "Ande": "മുട്ട|mutta|മുട്ടകൾ|muttakal", "Sabun": "സോപ്പ്|soppu|soappu",
    "Sarson Tel": "കടുകെണ്ണ|kadukenna|കടുക് എണ്ണ|kaduku enna",
    "Toor Dal": "തുവരപ്പരിപ്പ്|thuvarapparippu", "Moong Dal": "ചെറുപയർ പരിപ്പ്|cherupayar parippu",
    "Aata": "ഗോതമ്പുപൊടി|gothambupodi|ഗോതമ്പ് പൊടി|gothambu podi", "Ghee": "നെയ്യ്|neyy|neyyu",
}
