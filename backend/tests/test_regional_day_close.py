from contextlib import closing
from datetime import timedelta

import pytest

from app.db import Database
from app.engine import Shop
from app.lang.langs import close_clause_joiners, rewrite
from app.services import credit, shops


REGIONAL_CLOSE = {
    "kn": (
        "ಬೆಳಿಗ್ಗೆ 500 ರೂಪಾಯಿ ಇತ್ತು, ಹಾಲಿನವನಿಗೆ 260 ರೂಪಾಯಿ ಕೊಟ್ಟೆ, ರಮೇಶ್ ಹಳೆಯ ಬಾಕಿಗೆ 150 ರೂಪಾಯಿ ನಗದಾಗಿ ಕೊಟ್ಟರು, ಮತ್ತು ಈಗ ಗಲ್ಲಾದಲ್ಲಿ 4200 ರೂಪಾಯಿ ಇದೆ.",
        "Beligge 500 roopayi ittu, haalinavanige 260 roopayi kotte, Ramesh haleya baakige 150 roopayi nagadagi kottaru, mattu eega gallaadalli 4200 roopayi ide.",
    ),
    "ta": (
        "காலையில் 500 ரூபாய் இருந்தது, பால்காரருக்கு 260 ரூபாய் கொடுத்தேன், ரமேஷ் பழைய பாக்கிக்கு 150 ரூபாய் ரொக்கமாகக் கட்டினார், இப்போது கல்லாவில் 4200 ரூபாய் இருக்கு.",
        "Kaalaiyil 500 roobai irundhadhu, paalkaararukku 260 roobai kodutthen, Ramesh pazhaiya baakkikku 150 roobai rokkamaaga kattinaar, ippo kallaavil 4200 roobai irukku.",
    ),
    "te": (
        "పొద్దున 500 రూపాయలు ఉన్నాయి, పాలవాడికి 260 రూపాయలు ఇచ్చాను, రమేష్ పాత బాకీకి 150 రూపాయలు నగదుగా చెల్లించారు, ఇప్పుడు గల్లాలో 4200 రూపాయలు ఉన్నాయి.",
        "Podduna 500 roopaayalu unnaayi, paalavaadiki 260 roopaayalu ichchaanu, Ramesh paata baakeeki 150 roopaayalu nagadugaa chellinchaaru, ippudu gallaalo 4200 roopaayalu unnaayi.",
    ),
    "mr": (
        "सकाळी 500 रुपये होते, दूधवाल्याला 260 रुपये दिले, रमेशने जुनी उधारी 150 रुपये रोख भरली, आणि आता गल्ल्यात 4200 रुपये आहेत.",
        "Sakaali 500 rupaye hote, doodhwaalyala 260 rupaye dile, Ramesh ne juni udhaari 150 rupaye rokh bharli, aani aata gallyaat 4200 rupaye aahet.",
    ),
    "bn": (
        "সকালে ৫০০ টাকা ছিল, দুধওয়ালাকে ২৬০ টাকা দিয়েছি, রমেশ পুরনো বাকির ১৫০ টাকা নগদে মিটিয়েছে, আর এখন ক্যাশবাক্সে ৪২০০ টাকা আছে।",
        "Sokale 500 taka chhilo, dudhwalake 260 taka diyechhi, Ramesh purono bakir 150 taka nogode mitiyeche, ar ekhon cashbakshe 4200 taka achhe.",
    ),
    "gu": (
        "સવારે 500 રૂપિયા હતા, દૂધવાળાને 260 રૂપિયા આપ્યા, રમેશે જૂના ઉધારના 150 રૂપિયા રોકડા ચૂકવ્યા, અને હવે ગલ્લામાં 4200 રૂપિયા છે.",
        "Savaare 500 rupiya hata, dudhvaalaane 260 rupiya aapya, Ramesh ne juna udhaarna 150 rupiya rokda chukavya, ane have gallaama 4200 rupiya chhe.",
    ),
    "pa": (
        "ਸਵੇਰੇ 500 ਰੁਪਏ ਸਨ, ਦੁੱਧ ਵਾਲੇ ਨੂੰ 260 ਰੁਪਏ ਦਿੱਤੇ, ਰਮੇਸ਼ ਨੇ ਪੁਰਾਣੇ ਉਧਾਰ ਦੇ 150 ਰੁਪਏ ਨਕਦ ਮੋੜ ਦਿੱਤੇ, ਤੇ ਹੁਣ ਗੱਲੇ ਵਿੱਚ 4200 ਰੁਪਏ ਹਨ।",
        "Savere 500 rupaye san, duddh wale nu 260 rupaye ditte, Ramesh ne puraane udhaar de 150 rupaye nakad mor ditte, pher hun galle vich 4200 rupaye han.",
    ),
    "ml": (
        "രാവിലെ 500 രൂപ ഉണ്ടായിരുന്നു, പാൽക്കാരന് 260 രൂപ കൊടുത്തു, രമേശ് പഴയ കടത്തിന്റെ 150 രൂപ പണമായി അടച്ചു, ഇപ്പോൾ പണപ്പെട്ടിയിൽ 4200 രൂപ ഉണ്ട്.",
        "Raavile 500 roopa undaayirunnu, paalkkaaranu 260 roopa koduthu, Ramesh pazhaya kadathinte 150 roopa panamaayi adachu, ippol panappettiyil 4200 roopa undu.",
    ),
    "sd": (
        "सुबुह 500 रुपिया हुआ, खीर वारे खे 260 रुपिया ॾिना, रमेश पुराणे उधार जा 150 रुपिया नक़द जमा कया, ऐं हाणे गल्ले में 4200 रुपिया आहिन।",
        "Subuh 500 rupia hua, kheer waare khe 260 rupia dina, Ramesh purane udhaar ja 150 rupia nakad jama kaya, ain haane galle mein 4200 rupia aahin.",
    ),
    "mwr": (
        "सवेरै 500 रुपिया था, दूधवाळै नै 260 रुपिया दिया, रमेश नै पुराणो उधार 150 रुपिया नकद चुका दियो, अर अब गल्लै मांय 4200 रुपिया है।",
        "Saverai 500 rupiya tha, doodhwalai nai 260 rupiya diya, Ramesh ne puraano udhaar 150 rupiya nakad chuka diyo, ar ab gallai maay 4200 rupiya hai.",
    ),
}
MIXED_CLOSE = (
    "Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.",
    "સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.",
    "सवेरै 500 cash tha, दूधवाळै नै 260 rupees दिया, Ramesh ne 150 पुराणो उधार cash चुका दियो, aur अब गल्लै मांय 4200 rupees है.",
    "Subah 500 rupees the, doodhwalai nai 260 cash diya, Ramesh ने पुराणो उधार 150 cash चुकाया, aur ab गल्लै मांय 4200 cash hai.",
    "Subuh 500 cash hua, खीर वारे खे 260 rupees ॾिना, Ramesh ne पुराणे उधार जा 150 cash जमा कया, aur हाणे गल्ले में 4200 rupees आहिन.",
    "सुबुह 500 rupia cash the, kheer waare khe 260 rupees diye, Ramesh ने 150 purana udhaar cash jama kaya, aur haane galle mein 4200 rupees hain.",
    "સવારે 500 cash હતા, दूधवाळै नै 260 rupees दिया, Ramesh ne पुराणे उधार जा 150 cash जमा कया and अब गल्लै मांय 4200 rupees hai.",
    "सवेरै 500 cash था, દૂધવાળાને 260 rupees આપ્યા, Ramesh ne 150 જૂના ઉધારના cash चुका दियो aur હવે ગલ્લામાં 4200 rupees છે.",
    "Subuh 500 rupees the phir દૂધવાળાને 260 cash આપ્યા phir Ramesh ne 150 पुराणो उधार cash चुका दियो aur ab galle mein 4,200 rupees hain.",
    "Savaare 500 cash hata, kheer waare khe 260 cash dina, Ramesh ne purano udhaar 150 rupees cash चुका दियो, aur have gallaama 4200 rupees chhe.",
)

# These cover automatic detection and the matching picker choice.
CLOSE_CASES = [
    pytest.param(transcript, language, id=f"{code}-{script}-{label}")
    for code, scripts in REGIONAL_CLOSE.items()
    for script, transcript in zip(("native", "roman"), scripts, strict=True)
    for label, language in (("auto", None), ("picker", f"{code}-IN"))
] + [
    pytest.param(transcript, None, id=f"mixed-{number}")
    for number, transcript in enumerate(MIXED_CLOSE, 1)
]


@pytest.mark.parametrize(("transcript", "language"), CLOSE_CASES)
def test_regional_day_close_review(transcript, language):
    db = Database(":memory:")
    with closing(db.conn):
        Shop(db)
        shop = Shop(db, shops.create(db, "Test Shop", "Owner"))
        customer_id = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
        credit.record(shop.ctx, customer_id, "credit", 50000, "Purana udhaar",
                      at=shop.ctx.now() - timedelta(days=1))

        response = shop.handle(transcript, source="flow", language=language)

        card = response["card"]
        assert response["status"] == "asked" and card["type"] == "galla.close_review"
        assert card["ready"] and card["unresolved"] == []
        assert [(row["kind"], row["amount_paise"], row["customer_id"]) for row in card["rows"]] == [
            ("opening", 50000, None), ("payout", 26000, None),
            ("cash_repayment", 15000, customer_id), ("count", 420000, None),
        ]
        assert card["rows"][2]["customer_name"] == "Ramesh Kumar"
        assert shop.balance(customer_id) == 50000
        assert db.one("SELECT id FROM drawer_entries WHERE shop_id = ?", (shop.shop_id,)) is None
        assert response["events"] == []


def test_close_joiners_keep_ambiguous_short_roman_forms_scoped():
    automatic = close_clause_joiners()
    assert {"ಮತ್ತು", "mattu", "tarvata", "અને", "പിന്നെ", "पाछै"} <= set(automatic)
    assert "ar" not in automatic
    assert "ar" in close_clause_joiners("mwr-IN")
    assert "mattu" in close_clause_joiners("gu-IN")


@pytest.mark.parametrize("code", ("kn", "ta", "te", "bn", "ml"))
def test_roman_opening_normalizes_currency_without_picker_hint(code):
    opening = REGIONAL_CLOSE[code][1].split(",", 1)[0]
    assert rewrite(opening) == "subah 500 rupaye hai"
