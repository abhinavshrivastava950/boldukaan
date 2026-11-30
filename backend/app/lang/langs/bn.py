from ._pack import cardinals

NUMBERS = cardinals("""
শূন্য|shunyo এক|ek দুই|dui তিন|tin চার|char পাঁচ|panch ছয়|chhoy সাত|saat আট|aat নয়|noy
দশ|dosh এগারো|egaro বারো|baro তেরো|tero চৌদ্দ|chouddo পনেরো|ponero ষোলো|sholo সতেরো|shotero আঠারো|atharo উনিশ|unish
বিশ|bish একুশ|ekush বাইশ|baish তেইশ|teish চব্বিশ|chobbish পঁচিশ|ponchish ছাব্বিশ|chhabbish সাতাশ|shatash আটাশ|atash ঊনত্রিশ|unotrish
ত্রিশ|trish একত্রিশ বত্রিশ তেত্রিশ চৌত্রিশ পঁয়ত্রিশ ছত্রিশ সাঁইত্রিশ আটত্রিশ ঊনচল্লিশ
চল্লিশ|chollish একচল্লিশ বিয়াল্লিশ তেতাল্লিশ চুয়াল্লিশ পঁয়তাল্লিশ ছেচল্লিশ সাতচল্লিশ আটচল্লিশ ঊনপঞ্চাশ
পঞ্চাশ|ponchash একান্ন বাহান্ন তিপ্পান্ন চুয়ান্ন পঞ্চান্ন ছাপ্পান্ন সাতান্ন আটান্ন ঊনষাট
ষাট|shaat একষট্টি|ekshotti বাষট্টি|bashotti তেষট্টি চৌষট্টি পঁয়ষট্টি ছেষট্টি সাতষট্টি আটষট্টি ঊনসত্তর
সত্তর|shottor একাত্তর বাহাত্তর তিয়াত্তর চুয়াত্তর পঁচাত্তর ছিয়াত্তর সাতাত্তর আটাত্তর ঊনআশি
আশি|ashi একাশি বিরাশি তিরাশি চুরাশি পঁচাশি ছিয়াশি সাতাশি আটাশি ঊননব্বই
নব্বই|nobboi একানব্বই বিরানব্বই তিরানব্বই চুরানব্বই পঁচানব্বই ছিয়ানব্বই সাতানব্বই আটানব্বই নিরানব্বই
একশো|eksho|একশ|eksho
""")

CLOSE_WORDS = {
    "subah": "সকালে|sokale|shokale",
    "doodh wale ko": "দুধওয়ালাকে|dudhwalake",
    "purana udhaar": "পুরনো বাকির|purono bakir",
    "cash": "নগদে|nogode|নগদ|nogod",
    "diye": "দিয়েছি|diyechhi|diyechi",
    "ab": "এখন|ekhon",
    "galle mein": "ক্যাশবাক্সে|cashbakshe|cashbakse",
    "hai": "ছিল|chhilo|আছে|achhe",
}
CLOSE_JOINERS = "তারপর|tarpor|আর|ar"

WORDS = {
    "please": "দয়া করে|doya kore|অনুগ্রহ করে|onugroho kore|লাগবে|lagbe|নিন|nin|দেবেন|deben",
    "daam": "দাম|daam|দর|dor",
    "1": "একটা|ekta", "2": "দু|du|দুটো|duto", "3": "তিনটে|tinte",
    "sau": "শো|sho|শত|shoto", "hazaar": "হাজার|hajar|hazar",
    "2 sau": "দুশো|দুইশো|dusho|duisho", "3 sau": "তিনশো|tinsho", "4 sau": "চারশো|charsho",
    "5 sau": "পাঁচশো|panchsho", "6 sau": "ছয়শো|chhoysho", "7 sau": "সাতশো|saatsho",
    "8 sau": "আটশো|aatsho", "9 sau": "নয়শো|noysho",
    "0.5": "আধা|adha|অর্ধেক|ordhek|আধ|aadh", "0.25": "চার ভাগের এক ভাগ|char bhager ek bhag|এক পোয়া|ek poya",
    "paune": "পৌনে|পোনে|poune", "sawa": "সওয়া|সোয়া|sowa", "1.5": "দেড়|দেড়|derh", "2.5": "আড়াই|আড়াই",
    "rupaye": "রুপি|রুপির|rupi|টাকা|টাকার|taka|takar",
    "kg": "কেজি|কিলো|কিলোগ্রাম|keji|kilo", "gram": "গ্রাম|graam", "litre": "লিটার|লিটারের|litar",
    "ml": "এমএল|এম এল|মিলিলিটার|মিলি লিটার|mililitar",
    "packet": "প্যাকেট|প্যাকেটের|pyaket", "dozen": "ডজন|dojon",
    "de do": "দিন|দাও|din|dao", "khata mein likho": "খাতায় লিখুন|খাতায় লিখে দিন|khatay likhun|khatay likhe din|বাকিতে দিন|bakite din",
    "chuka diya": "মিটিয়েছে|পরিশোধ করেছেন|mitiyeche|porishodh korechhen", "paid": "টাকা দেওয়া হয়েছে|taka dewa hoyeche",
    "kitna": "কত|koto", "baaki": "বাকি|বকেয়া|baki|bokeya", "remind": "মনে করিয়ে দিন|mone koriye din",
    "hatao": "বাদ দিন|সরিয়ে দিন|bad din|shoriye din", "aaj ki bikri": "আজকের বিক্রি|ajker bikri",
    "undo": "বাতিল করুন|batil korun", "haan": "হ্যাঁ|হাঁ|hyan", "nahi": "না|না লাগবে|na lagbe",
    "aur": "এবং|ebong|ও",
}

ITEM_NAMES = {
    "Aloo": "আলু|aalu|alu",
    "Pyaaz": "পেঁয়াজ|পিঁয়াজ|peyaj|piyaj",
    "Tamatar": "টমেটো|tomato",
    "Gajar": "গাজর|gajor|gajar",
    "Bhindi": "ঢেঁড়স|dherosh",
    "Baingan": "বেগুন|begun",
    "Matar": "মটরশুঁটি|motorshuti",
    "Kheera": "শসা|shosha|shosa",
    "Adrak": "আদা|aada",
    "Lahsun": "রসুন|roshun|rosun",
    "Nimbu": "লেবু|lebu",
    "Kela": "কলা|kola",
    "Seb": "আপেল|apel",
    "Aam": "আম|aam",
    "Angoor": "আঙুর|angur",
    "Chawal": "চাল|chaal",
    "Aata": "আটা|ata",
    "Toor Dal": "অড়হর ডাল|orohor dal",
    "Namak": "লবণ|lobon|নুন|nun",
    "Cheeni": "চিনি|chini",
    "Doodh": "দুধ|dudh",
    "Poha": "চিঁড়ে|chire",
}

NAVIGATION = {
    "show": "দেখান|dekhaan|dekhan",
    "open": "খুলুন|khulun",
    "counter": "কাউন্টার|kauntar|kounter|পিছনে যান|পেছনে যান|মূল পাতায় যান|হোমে যান|pichhone jaan|pechhone jaan|home jaan",
    "requests": "গ্রাহকের অনুরোধ|অনুরোধ|grahoker onurodh|onurodh",
    "bills": "বিলের তালিকা|বিলগুলো|biler talika|billgulo",
    "activity": "কার্যকলাপ|karjokolap|karyakalap",
    "khata": "খাতা|খাতে|হিসাবের খাতা|khaata|hisaber khata",
    "stock": "স্টক|মজুত|mojut|majoot",
    "galla": "ক্যাশবাক্স|নগদের বাক্স|cashbaksho|nogoder baksho",
    "suppliers": "সরবরাহকারী|সাপ্লায়ার|shorborahokari|sorborahokari",
    "upi": "ইউপিআই|iupiai",
    "online": "অনলাইন|onlain",
    "settings": "সেটিংস|settingz",
}

PRODUCTS = {
    "Chawal": "চাল|চালের|chaal|chaler", "Cheeni": "চিনি|chini", "Doodh": "দুধ|dudh",
    "Namak": "লবণ|lobon|নুন|nun", "Ande": "ডিম|dim", "Sabun": "সাবান|saban",
    "Sarson Tel": "সরিষার তেল|shorishar tel|সরষের তেল|shorsher tel", "Toor Dal": "অড়হর ডাল|orohor dal",
    "Moong Dal": "মুগ ডাল|mug dal", "Aata": "আটা|ata", "Ghee": "ঘি|ghi",
}
