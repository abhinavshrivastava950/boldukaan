"""Price-free product naming hints for an owner's own catalog.

Lookup is exact on the parser's normalized name span. A missing or ambiguous
match leaves the name and unit for the owner to supply.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from unicodedata import normalize

from .indic import romanize
from .langs import PACKS
from .normalize import Token, tokenize


@dataclass(frozen=True)
class Item:
    name: str
    name_hi: str
    unit: str
    aliases: tuple[str, ...]
    pack_size: float | None = None
    pack_unit: str | None = None


# Row format: Roman name | Devanagari name | alternate names
# Vegetables, fruit, grains, pulses, bulk spices and dairy.
_KG = """
Aloo|आलू|alu|potato|potatoes|batata
Pyaaz|प्याज़|pyaz|piyaz|pyaaj|onion|onions|कांदा
Tamatar|टमाटर|tomato|tomatoes
Gajar|गाजर|carrot|carrots
Mooli|मूली|radish|radishes
Chukandar|चुकंदर|beetroot|beets
Shakarkand|शकरकंद|sweet potato|sweet potatoes
Arbi|अरबी|arvi|taro|colocasia
Adrak|अदरक|ginger
Lahsun|लहसुन|lehsun|lasun|garlic
Hara Pyaaz|हरा प्याज़|spring onion|green onion
Bhindi|भिंडी|okra|lady finger|ladyfinger
Baingan|बैंगन|brinjal|eggplant|aubergine
Phool Gobhi|फूल गोभी|phool gobi|cauliflower
Patta Gobhi|पत्ता गोभी|patta gobi|band gobhi|cabbage
Broccoli|ब्रोकली|hari phool gobhi
Shimla Mirch|शिमला मिर्च|capsicum|bell pepper
Hari Mirch|हरी मिर्च|green chilli|green chili|हरी मिरची
Matar|मटर|peas|green peas
Sem|सेम|flat beans|broad beans
French Beans|फ्रेंच बीन्स|green beans
Gawar Phali|गवार फली|cluster beans|guar beans
Kheera|खीरा|khira|cucumber
Kakri|ककड़ी|kakdi|long melon
Lauki|लौकी|doodhi|ghiya|bottle gourd
Tori|तोरी|turai|ridge gourd
Karela|करेला|bitter gourd|bitter melon
Kaddu|कद्दू|pumpkin|sitaphal sabzi
Petha|पेठा|ash gourd|winter melon|safed kaddu
Tinda|टिंडा|apple gourd|round gourd
Parwal|परवल|pointed gourd
Kundru|कुंदरू|tindora|ivy gourd
Sahjan|सहजन|moringa pods|drumstick vegetable
Kachcha Kela|कच्चा केला|raw banana|plantain
Kathal|कटहल|jackfruit
Kachcha Papita|कच्चा पपीता|raw papaya|green papaya
Kachcha Aam|कच्चा आम|raw mango|kairi
Palak|पालक|spinach
Methi Patta|मेथी पत्ता|methi leaves|fenugreek leaves|fresh methi
Sarson Saag|सरसों साग|mustard greens|sarson ka saag
Hara Dhaniya|हरा धनिया|fresh coriander|coriander leaves|cilantro
Pudina|पुदीना|mint|mint leaves
Curry Patta|करी पत्ता|curry leaves|kadi patta|meetha neem
Mushroom|मशरूम|mushrooms|khumb
Seb|सेब|apple|apples
Aam|आम|mango|mangoes
Santra|संतरा|orange|oranges
Mosambi|मौसंबी|mausambi|sweet lime
Amrood|अमरूद|amrud|guava
Angoor|अंगूर|angur|grapes|grape
Anar|अनार|pomegranate
Papita|पपीता|papaya
Tarbooz|तरबूज़|tarbuj|watermelon
Kharbooja|खरबूजा|kharbuja|muskmelon|cantaloupe
Ananas|अनानास|pineapple
Chikoo|चीकू|chiku|sapota|sapodilla
Jamun|जामुन|java plum|black plum
Ber|बेर|jujube|indian jujube
Nashpati|नाशपाती|pear|pears
Sharifa|शरीफ़ा|custard apple|sitafal|sitaphal
Litchi|लीची|lychee|lichee
Amla|आंवला|aavla|anwla|indian gooseberry
Strawberry|स्ट्रॉबेरी|strawberries
Aadoo|आड़ू|aadu|peach|peaches
Gehu|गेहूँ|gehun|whole wheat|wheat
Aata|आटा|atta|gehun ka aata|whole wheat flour|wheat flour|flour
Maida|मैदा|refined flour|all purpose flour|plain flour
Sooji|सूजी|suji|rava|rawa|semolina
Dalia|दलिया|daliya|broken wheat|cracked wheat
Chawal|चावल|chaawal|rice
Basmati Chawal|बासमती चावल|basmati|basmati rice
Brown Rice|ब्राउन राइस|brown chawal|भूरा चावल
Matta Chawal|मट्टा चावल|matta rice|kerala red rice
Poha|पोहा|flattened rice|rice flakes|chivda
Murmura|मुरमुरा|murmure|puffed rice|lai
Sabudana|साबूदाना|sabu dana|sago|tapioca pearls
Jowar|ज्वार|jwar|sorghum
Jowar Aata|ज्वार का आटा|sorghum flour
Bajra|बाजरा|pearl millet
Bajra Aata|बाजरे का आटा|pearl millet flour
Ragi|रागी|nachni|finger millet|mandua
Ragi Aata|रागी का आटा|ragi flour|finger millet flour
Makka Aata|मक्के का आटा|makki atta|maize flour|cornmeal
Cornflour|कॉर्नफ्लोर|corn starch|cornstarch
Besan|बेसन|gram flour|chickpea flour|chana atta
Kuttu Aata|कुट्टू का आटा|buckwheat flour|kuttu flour
Singhara Aata|सिंघाड़े का आटा|water chestnut flour|singhara flour
Rajgira|राजगीरा|rajgira dana|amaranth grain
Toor Dal|तूर दाल|toor daal|arhar|arhar dal|arhar daal|tuvar dal|pigeon pea dal|अरहर दाल
Moong Dal|मूंग दाल|moong daal|mung dal|yellow moong|split mung beans
Sabut Moong|साबुत मूंग|whole moong|whole mung|hari moong|green gram
Masoor Dal|मसूर दाल|masur dal|red lentils|split masoor
Sabut Masoor|साबुत मसूर|whole masoor|whole red lentils
Chana Dal|चना दाल|chana daal|split chickpeas|bengal gram dal
Urad Dal|उड़द दाल|urad daal|udad dal|split black gram
Sabut Urad|साबुत उड़द|whole urad|whole black gram
Rajma|राजमा|kidney beans
Kabuli Chana|काबुली चना|chhole|chole|white chickpeas|garbanzo beans
Kala Chana|काला चना|black chickpeas|desi chana|brown chickpeas
Lobia|लोबिया|black eyed peas|cowpeas|chawli
Vatana|वटाणा|white peas|dried white peas|safed matar
Matki|मटकी|moth beans|moth dal
Moongfali|मूंगफली|mungfali|peanuts|groundnuts
Bhuna Chana|भुना चना|roasted chickpeas|roasted gram
Til|तिल|sesame|sesame seeds
Alsi|अलसी|flaxseed|flax seeds
Makhana|मखाना|fox nuts
Kaju|काजू|cashews|cashew nuts
Badam|बादाम|almonds|almond
Pista|पिस्ता|pistachios|pistachio
Kishmish|किशमिश|raisins|sultanas
Akhrot|अखरोट|walnuts|walnut
Anjeer|अंजीर|dried figs|dry figs
Khajoor|खजूर|khajur|dates
Copra|सूखा नारियल|dry coconut|sukha nariyal
Cheeni|चीनी|chini|shakkar|sugar
Gud|गुड़|gur|gurr|jaggery
Mishri|मिश्री|rock sugar|sugar candy
Dhaniya Dana|धनिया दाना|whole coriander|coriander seeds|sabut dhaniya
Jeera|जीरा|jira|cumin|cumin seeds
Rai|राई|mustard seeds|sarson dana
Ajwain|अजवाइन|carom seeds
Saunf|सौंफ|fennel|fennel seeds
Methi Dana|मेथी दाना|fenugreek seeds|methi seeds
Kalonji|कलौंजी|nigella seeds
Sukhi Lal Mirch|सूखी लाल मिर्च|whole dried red chilli|dried red chillies|sabut lal mirch
Tej Patta|तेज पत्ता|bay leaf|bay leaves
Dalchini|दालचीनी|cinnamon|cinnamon sticks
Laung|लौंग|cloves
Kali Mirch|काली मिर्च|black pepper|peppercorns
Chhoti Elaichi|छोटी इलायची|green cardamom|small cardamom
Badi Elaichi|बड़ी इलायची|black cardamom|large cardamom
Imli|इमली|tamarind
Paneer|पनीर|indian cottage cheese|cottage cheese
Khoya|खोया|mawa|mava
Dahi|दही|curd|yogurt|yoghurt
Makhan|मक्खन|butter
Chana Sattu|चना सत्तू|sattu|roasted gram flour
"""

# Milk, edible oils and other liquids.
_LITRE = """
Doodh|दूध|dudh|milk
Ghee|घी|desi ghee|clarified butter
Chhach|छाछ|chaas|chhachh|mattha|buttermilk
Lassi|लस्सी
Sarson Tel|सरसों तेल|sarson ka tel|sarso tel|mustard oil
Moongfali Tel|मूंगफली का तेल|groundnut oil|peanut oil
Surajmukhi Tel|सूरजमुखी का तेल|sunflower oil
Soyabean Tel|सोयाबीन का तेल|soybean oil|soya oil
Nariyal Tel|नारियल तेल|coconut oil
Til Tel|तिल का तेल|sesame oil|gingelly oil
Rice Bran Tel|राइस ब्रान तेल|rice bran oil
Jaitoon Tel|जैतून का तेल|olive oil
Cooking Oil|खाने का तेल|edible oil|refined oil|refined tel
Sirka|सिरका|vinegar
Fruit Juice|फलों का रस|juice
Paani|पानी|water|mineral water
"""

# Packaged groceries and supplies.
_PACKET = """
Namak|नमक|salt|table salt
Sendha Namak|सेंधा नमक|rock salt
Kala Namak|काला नमक|black salt
Haldi|हल्दी|turmeric|turmeric powder
Lal Mirch|लाल मिर्च|red chilli powder|chilli powder|mirchi powder
Dhaniya Powder|धनिया पाउडर|coriander powder|ground coriander
Garam Masala|गरम मसाला|warm spice blend
Hing|हींग|heeng|asafoetida
Amchur|अमचूर|amchoor|dry mango powder
Kasuri Methi|कसूरी मेथी|kasoori methi|dried fenugreek leaves
Chaat Masala|चाट मसाला|chat masala|chaat spice blend
Chai Patti|चाय पत्ती|chai patti|chaipatti|tea leaves|loose tea|tea
Coffee|कॉफ़ी|coffee powder|instant coffee
Oats|ओट्स|rolled oats|porridge oats
Cornflakes|कॉर्नफ्लेक्स|corn flakes
Soya Chunks|सोया चंक्स|soy chunks|soya nuggets|soy nuggets
Sevai|सेवई|seviyan|vermicelli
Pasta|पास्ता
Noodles|नूडल्स|plain noodles
Maggi|मैगी|maggie|maggi noodles|मैग्गी
Bread|ब्रेड|double roti|bread loaf
Pav|पाव ब्रेड|pav bread|pao bread
Rusk|रस्क|toast biscuit
Biscuit|बिस्कुट|biskut|biscuits
Parle-G|पारले जी|parle g|parle ji|parleg
Chips|चिप्स|potato chips|crisps
Namkeen|नमकीन|savory snack|savoury snack
Bhujia|भुजिया|bhujiya
Sev|सेव|besan sev
Papad|पापड़|papadum|poppadom
Achar|अचार|achaar|pickle|pickles
Ketchup|केचप|tomato ketchup|tomato sauce
Jam|जैम|fruit jam
Shahad|शहद|honey|madhu
Baking Soda|बेकिंग सोडा|meetha soda|sodium bicarbonate
Baking Powder|बेकिंग पाउडर
Yeast|यीस्ट|khameer
Surf|सर्फ|surf excel
Kapde Ka Powder|कपड़े का पाउडर|washing powder|detergent powder|laundry powder
Tissue|टिशू|tissue paper|paper tissues
Sanitary Pads|सैनिटरी पैड|sanitary napkins|period pads
Diaper|डायपर|diapers|nappy
"""

# Items sold individually.
_PIECE = """
Nimbu|नींबू|neembu|lemon|lemons
Nariyal|नारियल|coconut
Hara Nariyal|हरा नारियल|tender coconut
Ande|अंडे|anda|egg|eggs|अंडा
Sabun|साबुन|soap|soap bar|bath soap
Lux|लक्स|lux sabun|lux soap
Rin|रिन|rin bar|rin sabun
Kapde Ka Sabun|कपड़े का साबुन|laundry soap|washing bar|detergent bar
Bartan Bar|बर्तन बार|dishwashing bar|dish wash bar
Bartan Liquid|बर्तन लिक्विड|dishwashing liquid|dish soap
Colgate|कोलगेट|colgate paste
Toothpaste|टूथपेस्ट|tooth paste|manjan
Toothbrush|टूथब्रश|tooth brush
Shampoo|शैम्पू|shampoo bottle
Hair Oil|बालों का तेल|baalon ka tel
Comb|कंघी|kanghi|hair comb
Maachis|माचिस|machis|matchbox|matches
Mombatti|मोमबत्ती|candle|candles
Agarbatti|अगरबत्ती|agarbathi|incense sticks
Kapoor|कपूर|camphor
Jhaadu|झाड़ू|jhadu|broom
Scrubber|स्क्रबर|scouring pad|scrub pad
Phenyl|फिनाइल|phinail|floor disinfectant
Toilet Cleaner|टॉयलेट क्लीनर|toilet cleaning liquid
Garbage Bag|कचरे का थैला|trash bag|bin bag
Aluminium Foil|एल्युमिनियम फ़ॉइल|aluminum foil|kitchen foil
Battery|बैटरी|dry cell|cell battery
"""

# Items commonly sold by the dozen.
_DOZEN = """
Kela|केला|kele|banana|bananas
"""


def _items():
    regional = defaultdict(list)
    for pack in PACKS.values():
        for name, variants in pack.ITEM_NAMES.items():
            regional[name].extend(variants.split("|"))
    for unit, rows in (("kg", _KG), ("litre", _LITRE), ("packet", _PACKET),
                       ("piece", _PIECE), ("dozen", _DOZEN)):
        for line in rows.strip().splitlines():
            name, name_hi, *aliases = line.split("|")
            yield Item(name, name_hi, unit, tuple(dict.fromkeys((*aliases, *regional[name]))))
    # Sizes are hints only for specifically named packs.
    yield Item("Doodh 500 ml Pack", "दूध 500 मिली पैकेट", "packet",
               ("500 ml milk pack",), 0.5, "litre")
    yield Item("Chai Patti 250 g Pack", "चाय पत्ती 250 ग्राम पैकेट", "packet",
               ("250 g tea pack",), 0.25, "kg")
    yield Item("Namak 1 kg Pack", "नमक 1 किलो पैकेट", "packet",
               ("1 kg salt pack",), 1.0, "kg")


ITEMS = tuple(_items())


def _key(tokens: Sequence[Token]) -> tuple[str, ...]:
    return tuple(token.key for token in tokens) if all(token.key and not token.sep for token in tokens) else ()


def _name_tokens(name: str) -> list[Token]:
    return tokenize(romanize(name, devanagari=False))


def _literal(tokens: Sequence[Token]) -> tuple[str, ...]:
    return tuple(normalize("NFC", token.raw).casefold() for token in tokens)


def _unique(candidates):
    return {key: next(iter(items)) for key, items in candidates.items() if len(items) == 1}


def _index():
    literal = defaultdict(set)
    transliterated = defaultdict(set)
    phonetic = defaultdict(set)
    for item in ITEMS:
        for name in (item.name, item.name_hi, *item.aliases):
            literal[_literal(tokenize(name))].add(item)
            tokens = _name_tokens(name)
            if not name.isascii():
                transliterated[_literal(tokens)].add(item)
            key = _key(tokens)
            if key:
                phonetic[key].add(item)
    # The language packs may supply a Romanized transcript. Keep exact
    # spellings authoritative and retain only unique generated variants.
    by_spelling = _unique(literal)
    by_spelling.update(_unique({key: items for key, items in transliterated.items() if key not in literal}))
    return by_spelling, _unique(phonetic)


_BY_SPELLING, _BY_NAME = _index()


def lookup(tokens: Sequence[Token]) -> Item | None:
    """Look up a whole item-name token span, including native-script input."""
    if any(token.sep for token in tokens):
        return None
    if item := _BY_SPELLING.get(_literal(tokens)) or _BY_NAME.get(_key(tokens)):
        return item
    return _BY_NAME.get(_key(_name_tokens(" ".join(token.raw for token in tokens))))
