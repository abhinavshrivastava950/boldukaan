from ._pack import decimal_cardinals

NUMBERS = decimal_cardinals(
    "ಸೊನ್ನೆ|sonne ಒಂದು|ondu ಎರಡು|eradu ಮೂರು|mooru ನಾಲ್ಕು|naalku ಐದು|aidu ಆರು|aaru ಏಳು|elu ಎಂಟು|entu ಒಂಬತ್ತು|ombattu",
    "ಹತ್ತು|hattu ಇಪ್ಪತ್ತು|ippattu ಮೂವತ್ತು|moovattu ನಲವತ್ತು|nalavattu ಐವತ್ತು|aivattu ಅರವತ್ತು|aravattu ಎಪ್ಪತ್ತು|eppattu ಎಂಬತ್ತು|embattu ತೊಂಬತ್ತು|tombattu",
    "ಹತ್ತ|hatt ಇಪ್ಪತ್ತ|ippatt_ ಮೂವತ್ತ|moovatt_ ನಲವತ್ತ|nalavatt_ ಐವತ್ತ|aivatt_ ಅರವತ್ತ|aravatt_ ಎಪ್ಪತ್ತ|eppatt_ ಎಂಬತ್ತ|embatt_ ತೊಂಬತ್ತ|tombatt_",
    "ನೂರು|nooru",
    eleven=("ಹನ್ನೊಂದು|hannondu ಹನ್ನೆರಡು|hanneradu ಹದಿಮೂರು|hadimooru ಹದಿನಾಲ್ಕು|hadinaalku "
            "ಹದಿನೈದು|hadinaidu ಹದಿನಾರು|hadinaaru ಹದಿನೇಳು|hadinelu ಹದಿನೆಂಟು|hadinentu ಹತ್ತೊಂಬತ್ತು|hattombattu"),
)
# Compound tens use the linker -a-, which contracts before some vowels.
_TENS = "ಇಪ್ಪತ್ತ ಮೂವತ್ತ ನಲವತ್ತ ಐವತ್ತ ಅರವತ್ತ ಎಪ್ಪತ್ತ ಎಂಬತ್ತ ತೊಂಬತ್ತ".split()
_ROMAN_TENS = "ippatta moovatta nalavatta aivatta aravatta eppatta embatta tombatta".split()
_ENDINGS = "ೊಂದು ೆರಡು ಮೂರು ನಾಲ್ಕು ೈದು ಾರು ೇಳು ೆಂಟು ೊಂಬತ್ತು".split()
_ROMAN_ENDINGS = "ondu eradu mooru naalku aidu aaru elu entu ombattu".split()
for decade, (stem, roman) in enumerate(zip(_TENS, _ROMAN_TENS), 2):
    for one, (ending, spoken) in enumerate(zip(_ENDINGS, _ROMAN_ENDINGS), 1):
        NUMBERS[stem + ending] = str(decade * 10 + one)
        NUMBERS[roman + spoken if one in {3, 4} else roman[:-1] + spoken] = str(decade * 10 + one)

CLOSE_WORDS = {
    "subah": "ಬೆಳಿಗ್ಗೆ|beligge",
    "doodh wale ko": "ಹಾಲಿನವನಿಗೆ|haalinavanige|haalina vanige",
    "purana udhaar": "ಹಳೆಯ ಬಾಕಿಗೆ|haleya baakige",
    "cash": "ನಗದಾಗಿ|nagadagi",
    "diye": "ಕೊಟ್ಟೆ|kotte",
    "ab": "ಈಗ|eega|iga",
    "galle mein": "ಗಲ್ಲಾದಲ್ಲಿ|gallaadalli|galladalli",
    "hai": "ಇತ್ತು|ittu|ಇದೆ|ide",
}
CLOSE_JOINERS = "ಮತ್ತು|mattu|ಮತ್ತೆ|matte"

WORDS = {
    "please": "ದಯವಿಟ್ಟು|dayavittu|dayavitu|ಬೇಕು|beku|ಬೇಕಿದೆ|bekide|ತೆಗೆದುಕೊಳ್ಳಿ|tegedukolli|ಕೊಡಿರಿ|kodiri|ನೀಡಿ|needi|ಪ್ಲೀಸ್",
    "cash": "ಕ್ಯಾಶ್", "stock": "ಸ್ಟಾಕ್", "add": "ಆಡ್|ಆ್ಯಡ್",
    "daam": "ಬೆಲೆ|bele|ಬೆಲೆ ಎಷ್ಟು|bele eshtu",
    "sau": "ನೂರ|ನೂರಾ|noora", "hazaar": "ಸಾವಿರ|saavira|savira",
    "2 sau": "ಇನ್ನೂರು|ಇನ್ನೂರ|innooru|innoora", "3 sau": "ಮುನ್ನೂರು|ಮುನ್ನೂರ|munnooru|munnoora",
    "4 sau": "ನಾನೂರು|naanooru",
    "0.5": "ಅರ್ಧ|ardha|ardhaa", "0.25": "ಕಾಲು|kaalu", "0.75": "ಮುಕ್ಕಾಲು|mukkaalu",
    "1.25": "ಒಂದೂಕಾಲು|ondukaalu", "1.5": "ಒಂದೂವರೆ|onduvare|onduuvare", "2.5": "ಎರಡೂವರೆ|eraduvare|eraduuvare",
    "rupaye": "ರೂಪಾಯಿ|ರೂಪಾಯಿಗಳು|ರೂಪಾಯಿಗೆ|roopayi|rupayi|roopaayi",
    "kg": "ಕಿಲೋ|ಕೆಜಿ|ಕಿಲೋಗ್ರಾಂ|kilo|keji", "gram": "ಗ್ರಾಂ|ಗ್ರಾಮ್|graam", "litre": "ಲೀಟರ್|leeter|liter",
    "ml": "ಎಂಎಲ್|ಎಂ ಎಲ್|ಮಿಲಿಲೀಟರ್|ಮಿಲಿ ಲೀಟರ್|milileeter",
    "packet": "ಪ್ಯಾಕೆಟ್|pyaaket", "dozen": "ಡಜನ್|dajan",
    "de do": "ಕೊಡಿ|ಕೊಡು|kodi|kodu", "khata mein likho": "ಖಾತೆಗೆ ಹಾಕಿ|ಖಾತೆಗೆ ಬರೆಯಿರಿ|khatege haaki|khaatege bareyiri|ಉಧಾರಕ್ಕೆ ಹಾಕಿ|udharakke haaki",
    "chuka diya": "ಕೊಟ್ಟರು|kottaru|ಕೊಟ್ಟಿದಾಳೆ|kottidaale|ಕೊಟ್ಟಿದ್ದಾಳೆ|ಕೊಟ್ಟಿದ್ದಾರೆ|ಪಾವತಿಸಿದರು|paavatisidaru",
    "paid": "ಪಾವತಿಯಾಯಿತು|paavatiyaayitu",
    "aaye": "stock ge bantu|ಸ್ಟಾಕಿಗೆ ಬಂತು",
    "aaya": "ಬಂತು|ಬಂದಿದೆ|ಬಂದವು|bantu|bandide|bandavu",
    "khatam": "ಖಾಲಿಯಾಗಿದೆ|ಮುಗಿದಿದೆ|ಮುಗಿದು ಹೋಯಿತು|khaaliyaagide|mugidide|mugidu hoyitu",
    "kitna": "ಎಷ್ಟು|eshtu|estu", "baaki": "ಬಾಕಿ|baaki|ಉಳಿದಿದೆ|ulidide",
    "remind": "ನೆನಪಿಸಿ|nenapisi", "hatao": "ತೆಗೆದು ಹಾಕಿ|ತೆಗೆದುಹಾಕಿ|tegedu haaki|ತೆಗೆದುಹಾಕು|ತೆಗೆದುಬಿಡಿ",
    "aaj ki bikri": "ಇವತ್ತಿನ ಮಾರಾಟ|ಇಂದಿನ ಮಾರಾಟ|ivattina maaraata|indina maarata",
    "aaj ka hisaab": "ivattu day total eshtu",
    "undo": "ರದ್ದು ಮಾಡಿ|raddu maadi", "haan": "ಹೌದು|haudu|howdu", "nahi": "ಇಲ್ಲ|illa|ಬೇಡ|beda",
    "aur": "ಮತ್ತು|mattu",
}

ITEM_NAMES = {
    "Aloo": "ಆಲೂಗಡ್ಡೆ|aalugadde",
    "Pyaaz": "ಈರುಳ್ಳಿ|eerulli|irulli",
    "Tamatar": "ಟೊಮೇಟೊ|tometo",
    "Gajar": "ಕ್ಯಾರೆಟ್|carret",
    "Bhindi": "ಬೆಂಡೆಕಾಯಿ|bendekayi",
    "Baingan": "ಬದನೆಕಾಯಿ|badanekayi",
    "Matar": "ಬಟಾಣಿ|bataani",
    "Kheera": "ಸೌತೆಕಾಯಿ|soutekayi",
    "Adrak": "ಶುಂಠಿ|shunti",
    "Lahsun": "ಬೆಳ್ಳುಳ್ಳಿ|bellulli",
    "Palak": "ಪಾಲಕ್ ಸೊಪ್ಪು|palak soppu",
    "Nimbu": "ನಿಂಬೆಹಣ್ಣು|nimbehannu",
    "Kela": "ಬಾಳೆಹಣ್ಣು|baalehannu",
    "Seb": "ಸೇಬು|sebu",
    "Aam": "ಮಾವಿನಹಣ್ಣು|maavinahannu",
    "Angoor": "ದ್ರಾಕ್ಷಿ|draakshe",
    "Chawal": "ಅಕ್ಕಿ|akki",
    "Aata": "ಗೋಧಿ ಹಿಟ್ಟು|godhi hittu",
    "Toor Dal": "ತೊಗರಿ ಬೇಳೆ|togari bele",
    "Namak": "ಉಪ್ಪು|uppu",
    "Cheeni": "ಸಕ್ಕರೆ|sakkare",
    "Doodh": "ಹಾಲು|haalu",
    "Ragi": "ರಾಗಿ",
}

NAVIGATION = {
    "show": "ತೋರಿಸಿ|torisi|thorisi",
    "open": "ತೆರೆಯಿರಿ|ತೆರೆಯಿ|tereyiri|tereyi|open maadi|ಓಪನ್ ಮಾಡಿ",
    "counter": "ಕೌಂಟರ್|kauntar|kounter|ಹಿಂದೆ ಹೋಗಿ|ಮುಖ್ಯ ಪುಟ|ಮುಖಪುಟಕ್ಕೆ ಹೋಗಿ|hinde hogi|mukhaputakke hogi",
    "requests": "ಗ್ರಾಹಕರ ಬೇಡಿಕೆಗಳು|ಬೇಡಿಕೆಗಳು|graahakara bedikegalu|bedikegalu",
    "bills": "ಬಿಲ್‌ಗಳು|ಬಿಲ್‌ಗಳ ಪಟ್ಟಿ|billgalu|billgala patti",
    "activity": "ಚಟುವಟಿಕೆ|ಚಟುವಟಿಕೆಗಳು|chatuvatike|chatuvatikegalu",
    "khata": "ಖಾತೆ|ಖಾತಾ|ಖಾತಾಪುಸ್ತಕ|khaate|khate",
    "stock": "ದಾಸ್ತಾನು|ಸ್ಟಾಕ್|dastaanu|staak",
    "galla": "ಗಲ್ಲಾ|ನಗದು ಪೆಟ್ಟಿಗೆ|gallaa|nagadu pettige",
    "suppliers": "ಪೂರೈಕೆದಾರ|ಸಪ್ಲೈಯರ್|ಸಪ್ಲಯರ್|pooraikedara|saplaiyar|saplayar",
    "upi": "ಯುಪಿಐ|ಯುಪಿಐ ಪುಟ|yupi ai",
    "online": "ಆನ್‌ಲೈನ್|aanlain",
    "settings": "ಸೆಟ್ಟಿಂಗ್‌ಗಳು|ಸೆಟ್ಟಿಂಗ್ಸ್|settingsgalu",
}

PRODUCTS = {
    "Chawal": "ಅಕ್ಕಿ|akki", "Cheeni": "ಸಕ್ಕರೆ|sakkare", "Sarson Tel": "ಸಾಸಿವೆ ಎಣ್ಣೆ|saasive enne|ಎಣ್ಣೆ|enne",
    "Doodh": "ಹಾಲು|haalu|halu", "Namak": "ಉಪ್ಪು|uppu", "Ande": "ಮೊಟ್ಟೆ|motte|ಮೊಟ್ಟೆಗಳು|mottegalu",
    "Sabun": "ಸಾಬೂನು|saaboonu", "Toor Dal": "ತೊಗರಿ ಬೇಳೆ|togari bele", "Moong Dal": "ಹೆಸರು ಬೇಳೆ|hesaru bele",
    "Aata": "ಗೋಧಿ ಹಿಟ್ಟು|godhi hittu", "Ghee": "ತುಪ್ಪ|tuppa",
}
