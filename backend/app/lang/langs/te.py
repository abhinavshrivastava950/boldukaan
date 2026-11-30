from ._pack import decimal_cardinals

NUMBERS = decimal_cardinals(
    "సున్నా|sunna ఒకటి|okati రెండు|rendu మూడు|moodu నాలుగు|naalugu ఐదు|aidu ఆరు|aaru ఏడు|edu ఎనిమిది|enimidi తొమ్మిది|tommidi",
    "పది|padi ఇరవై|iravai ముప్పై|muppai నలభై|nalabhai యాభై|yaabhai అరవై|aravai డెబ్బై|debbai ఎనభై|enabhai తొంభై|tombhai",
    "పది|padi ఇరవై|iravai_ ముప్పై|muppai_ నలభై|nalabhai_ యాభై|yaabhai_ అరవై|aravai_ డెబ్బై|debbai_ ఎనభై|enabhai_ తొంభై|tombhai_",
    "వంద|vanda",
    eleven=("పదకొండు|padakondu పన్నెండు|pannendu పదమూడు|padamoodu పద్నాలుగు|padnaalugu పదిహేను|padihenu "
            "పదహారు|padahaaru పదిహేడు|padihedu పద్దెనిమిది|paddenimidi పంతొమ్మిది|pantommidi"),
)
for word, number in tuple(NUMBERS.items()):
    if 21 <= int(number) < 100:
        if " " in word:
            NUMBERS[word.replace(" ", "")] = number
        elif word[-1].isascii() is False:
            # Telugu speakers also dictate the tens and ones separately.
            tens = next(stem for stem in (
                "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై",
            ) if word.startswith(stem)) if int(number) % 10 else ""
            if tens:
                NUMBERS[tens + " " + word[len(tens):]] = number

CLOSE_WORDS = {
    "subah": "పొద్దున|podduna|ఉదయం|udayam",
    "doodh wale ko": "పాలవాడికి|paalavaadiki|palavadiki",
    "purana udhaar": "పాత బాకీకి|paata baakeeki",
    "cash": "నగదుగా|nagadugaa|నగదు|nagadu",
    "diye": "ఇచ్చాను|ichchaanu|ichanu",
    "ab": "ఇప్పుడు|ippudu",
    "galle mein": "గల్లాలో|gallaalo|gallalo",
    "hai": "ఉన్నాయి|unnaayi|unnayi",
}
CLOSE_JOINERS = "తర్వాత|tarvaata|tarvata|మరియు|mariyu"

WORDS = {
    "please": "దయచేసి|dayachesi|కావాలి|kaavaali|kavali|తీసుకోండి|teesukondi|ఇయ్యండి|iyyandi",
    "daam": "ధర|dhara",
    "1": "ఒక|oka", "sau": "వందల|vandala", "hazaar": "వెయ్యి|వేల|veyyi|veyi|vela",
    "0.5": "అర|ara|సగం|sagam", "0.25": "పావు|paavu", "0.75": "ముప్పావు|muppaavu",
    "1.5": "ఒకటిన్నర|okatinnara", "2.5": "రెండున్నర|rendunnara",
    "rupaye": "రూపాయి|రూపాయలు|రూపాయలకు|roopaayi|roopaayalu|rupayalu",
    "kg": "కిలో|కిలోలు|కేజీ|కిలోగ్రాము|kilo|keji", "gram": "గ్రామ్|గ్రాము|గ్రాములు|graamu|graamulu",
    "litre": "లీటర్|లీటరు|లీటర్లు|leetaru|leetarlu",
    "ml": "ఎంఎల్|ఎం ఎల్|మిల్లీలీటర్|మిల్లీ లీటరు|millileetaru", "packet": "ప్యాకెట్|ప్యాకెట్లు|pyaaket|packetlu",
    "dozen": "డజను|dazanu",
    "de do": "ఇవ్వండి|ఇవ్వు|ivvandi|ivvu", "khata mein likho": "ఖాతాలో రాయండి|ఖాతాలో వేయండి|khaataalo raayandi|khatalo veyandi",
    "chuka diya": "చెల్లించారు|chellinchaaru|chellincharu", "paid": "డబ్బు ఇచ్చారు|dabbu ichchaaru",
    "kitna": "ఎంత|entha|enta", "baaki": "బాకీ|baaki|మిగిలింది|migilindi",
    "remind": "గుర్తు చేయండి|గుర్తుచేయండి|gurtu cheyandi",
    "hatao": "తీసేయండి|తొలగించండి|teeseyandi|tolaginchandi",
    "aaj ki bikri": "ఈరోజు అమ్మకాలు|ఈ రోజు అమ్మకాలు|eeroju ammakaalu|ee roju ammakaalu",
    "undo": "రద్దు చేయండి|raddu cheyandi", "haan": "అవును|avunu", "nahi": "కాదు|వద్దు|kaadu|vaddu", "aur": "మరియు|mariyu",
}

ITEM_NAMES = {
    "Aloo": "బంగాళాదుంప|bangaladumpa|bangaaladumpa|బంగాళాదుంపలు|bangaladumpalu",
    "Pyaaz": "ఉల్లిపాయ|ullipaaya|ఉల్లిపాయలు|ullipayalu",
    "Tamatar": "టమాటా|టమోటా|tamaata|tamota",
    "Gajar": "క్యారెట్|kyaret",
    "Bhindi": "బెండకాయ|bendakaaya",
    "Baingan": "వంకాయ|vankaaya",
    "Matar": "బఠాణీలు|bataaneelu",
    "Kheera": "కీరదోసకాయ|keera dosakaaya",
    "Adrak": "అల్లం|allam",
    "Lahsun": "వెల్లుల్లి|vellulli",
    "Nimbu": "నిమ్మకాయ|nimmakaaya",
    "Kela": "అరటిపండు|aratipandu",
    "Seb": "ఆపిల్|aapil",
    "Aam": "మామిడిపండు|maamidipandu|mamidipandu",
    "Angoor": "ద్రాక్ష|draaksha",
    "Chawal": "బియ్యం|biyyam",
    "Aata": "గోధుమ పిండి|godhuma pindi",
    "Toor Dal": "కందిపప్పు|కంది పప్పు|kandi pappu|kandipappu",
    "Namak": "ఉప్పు|uppu",
    "Cheeni": "చక్కెర|పంచదార|chakkera|panchadaara",
    "Doodh": "పాలు|paalu",
    "Sooji": "రవ్వ|ravva",
}

NAVIGATION = {
    "show": "చూపించండి|చూపండి|choopinchandi|chupinchandi|choopandi",
    "open": "తెరవండి|teravandi|theravandi",
    "counter": "కౌంటర్|kauntar|kounter|వెనక్కి వెళ్లండి|వెనక్కి వెళ్ళండి|ముఖ్య పేజీ|venakki vellandi|mukhya peji",
    "requests": "వినియోగదారుల అభ్యర్థనలు|అభ్యర్థనలు|abhyarthanalu",
    "bills": "బిల్లులు|బిల్లుల జాబితా|billulu|billula jaabita",
    "activity": "కార్యకలాపాలు|kaaryakalaapaalu|karyakalapalu",
    "khata": "ఖాతా|ఖాతె|ఖాతే|లెక్కల పుస్తకం|khaata|lekkala pustakam",
    "stock": "స్టాక్|నిల్వలు|staak|nilvalu",
    "galla": "గల్లా|నగదు పెట్టె|gallaa|nagadu pette",
    "suppliers": "సరఫరాదారు|సప్లయర్|sarapharadaaru|sarafaradaaru|saplayar",
    "upi": "యూపీఐ|యుపిఐ|yupiai",
    "online": "ఆన్‌లైన్|ఆన్లైన్|aanlain",
    "settings": "సెట్టింగ్స్|అమరికలు|amarikalu",
}

PRODUCTS = {
    "Chawal": "బియ్యం|biyyam", "Cheeni": "చక్కెర|chakkera|పంచదార|panchadaara",
    "Doodh": "పాలు|paalu", "Namak": "ఉప్పు|uppu", "Ande": "గుడ్డు|గుడ్లు|guddu|gudlu",
    "Sabun": "సబ్బు|sabbu", "Sarson Tel": "ఆవ నూనె|aava noone|ఆవాల నూనె|aavaala noone",
    "Toor Dal": "కందిపప్పు|kandipappu|కంది పప్పు|kandi pappu", "Moong Dal": "పెసరపప్పు|pesarapappu",
    "Aata": "గోధుమ పిండి|godhuma pindi", "Ghee": "నెయ్యి|neyyi",
}
