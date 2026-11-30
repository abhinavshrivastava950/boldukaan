import pytest

from app import ai
from app.db import Database
from app.engine import Shop
from app.lang.chatter import split_chatter
from app.services import credit


FIRST = ("Ramesh bhai ko wo do rupee ki he dudh aab 40 ka ho gaya he ha kaha tha me "
         "do kilo cheeni aur ek tel ka packet udhaar likh do")
SECOND = ("Sunita bhabhi ko wo do rupee ki he dudh 40 ka ho gaya chhotu packet de de "
          "do packet tel aur paanch kilo chawal udhaar likho")
NOISE = "Chhotu baraf le aa jaldi are Sunita bhabhi kal aana doodh khatam ho gaya"


@pytest.mark.parametrize(("heard", "command", "filtered"), [
    (FIRST, "Ramesh bhai ko do kilo cheeni aur ek tel ka packet udhaar likh do",
     ["wo do rupee ki he", "dudh aab 40 ka ho gaya he", "ha kaha tha me"]),
    (SECOND, "Sunita bhabhi ko do packet tel aur paanch kilo chawal udhaar likho",
     ["wo do rupee ki he", "dudh 40 ka ho gaya", "chhotu packet de de"]),
    ("Rames ko dedh sau rupaye jama karo are bhai khulle nahi hai abhi kal le lena ha dedh sau jama",
     "Rames ko dedh sau rupaye jama karo", ["are bhai khulle nahi hai abhi", "kal le lena", "ha dedh sau jama"]),
    ("Sharma ji ko aadha kilo cheeni aur pav kilo dal udhaar likho chhotu dhyan kidhar hai tera",
     "Sharma ji ko aadha kilo cheeni aur pav kilo dal udhaar likho", ["chhotu dhyan kidhar hai tera"]),
    ("Pintu auto ko 1 packet tel udhaar likh do are ruko 140 ka hai",
     "Pintu auto ko 1 packet tel udhaar likh do", ["are ruko 140 ka hai"]),
    ("Ramesh ko bhaiya doodh kitne ka hai do kilo cheeni udhaar likho",
     "Ramesh ko do kilo cheeni udhaar likho", ["bhaiya doodh kitne ka hai"]),
    ("रमेश को दूध अब ४० का हो गया हाँ तो दो किलो चीनी उधार लिखो",
     "रमेश को दो किलो चीनी उधार लिखो", ["दूध अब ४० का हो गया", "हाँ तो"]),
    ("छोटू थैली दे दे दो किलो चीनी", "दो किलो चीनी", ["छोटू थैली दे दे"]),
    ("sun thaili la de aaj ka hisaab dikhao", "aaj ka hisaab dikhao", ["sun thaili la de"]),
    ("Ramesh ko are thaili utha le do kilo cheeni udhaar likho",
     "Ramesh ko do kilo cheeni udhaar likho", ["are thaili utha le"]),
    ("chhotu thaili le aa, ek Maggi", "ek Maggi", ["chhotu thaili le aa"]),
    ("are sun do Parle-G aur ek doodh", "do Parle-G aur ek doodh", ["are sun"]),
    ("are sun ek packet Maggi", "ek packet Maggi", ["are sun"]),
    ("chhotu jaldi kar, aadha kilo cheeni", "aadha kilo cheeni", ["chhotu jaldi kar"]),
    ("chhotu thaili le aa, Maggi", "Maggi", ["chhotu thaili le aa"]),
    ("छोटू थैली ले आ, एक मैगी", "एक मैगी", ["छोटू थैली ले आ"]),
])
def test_contextual_asides_preserve_quantities_and_exact_text(heard, command, filtered):
    assert split_chatter(heard) == (command, filtered, False)


@pytest.mark.parametrize("heard", [
    NOISE, "chhotu thaili le aa", "kal aana", "छोटू बर्फ़ ले आ जल्दी",
    "Chhotu baraf le aa jaldi are Sunita bhabhi kal aana do kilo cheeni khatam ho gaya",
    "chhotu thaili le aa, ek minute",
])
def test_conversation_only(heard):
    assert split_chatter(heard) == ("", [heard], True)


@pytest.mark.parametrize("heard", [
    "bhaiya doodh kitne ka hai", "Chhotu ne 150 rupaye jama karo", "haan", "aloo 30 rupaye kilo",
    "are do packet tel de do", "Chhotu ko do Cheeni de do", "doodh ka stock dikhao", "Kal ka hisaab dikhao",
    "Pintu auto ko 1 packet tel 1500 rupaye udhaar likh do are ruko 140 ka hai",
    "You received ₹40 from Demo Payer",
])
def test_intent_without_chatter_stays_intact(heard):
    assert split_chatter(heard) == (heard, [], False)


@pytest.mark.parametrize(("heard", "quantities"), [
    ("chhotu thaili le aa, ek Maggi", {"Maggi": 1}),
    ("are sun do Parle-G aur ek doodh", {"Parle-G": 2, "Doodh": 1}),
    ("chhotu jaldi kar, aadha kilo cheeni", {"Cheeni": 0.5}),
])
def test_orders_after_helpers_reach_the_open_bill(heard, quantities):
    shop = Shop(Database(":memory:"))
    result = shop.handle(heard, source="voice")
    assert result["intent"] == "add_items" and result["status"] == "done"
    assert {row["name"]: row["qty"] for row in result["state"]["bill"]["items"]} == quantities
    assert result["filtered"] == split_chatter(heard)[1]


@pytest.mark.parametrize(("heard", "name", "items"), [
    (FIRST, "Ramesh Kumar", {"Cheeni": 2, "Sarson Tel": 1}),
    (SECOND, "Sunita Bhabhi", {"Sarson Tel": 2, "Chawal": 5}),
])
def test_noisy_credit_reads_back_the_correct_customer_and_items(heard, name, items):
    shop = Shop(Database(":memory:"))
    with shop.db.transaction():
        credit.add_customer(shop.ctx, "Sunita Bhabhi", "सुनीता भाभी")
    customer = next(row for row in shop.customers() if row["name"] == name)
    before = shop.balance(customer["id"])
    review = shop.handle(heard, source="voice", request_id="review")
    assert review["intent"] == "checkout_udhaar" and review["status"] == "asked"
    assert name in review["reply"]["text"]
    assert review["heard"] == heard and review["filtered"] == split_chatter(heard)[1]
    assert {row["name"]: row["qty"] for row in review["state"]["bill"]["items"]} == items
    assert shop.balance(customer["id"]) == before and shop.handle(heard, request_id="review") == review
    saved = shop.handle("haan")
    assert saved["status"] == "done"
    assert shop.balance(customer["id"]) == before + review["state"]["bill"]["total_paise"]


def test_noise_never_calls_ai_or_commits_or_clears_pending_confirmation(monkeypatch):
    shop = Shop(Database(":memory:"))
    review = shop.handle("Ramesh ne 150 diye")
    assert review["status"] == "asked"
    before = [dict(row) for row in shop.db.q("SELECT * FROM ledger WHERE shop_id = ? ORDER BY id", (shop.shop_id,))]
    command_count = shop.db.one("SELECT COUNT(*) FROM voice_commands WHERE shop_id = ?", (shop.shop_id,))[0]

    def fail(*args, **kwargs):
        pytest.fail("Counter noise must not be sent to AI")

    monkeypatch.setattr(ai, "enabled", lambda: True)
    monkeypatch.setattr(ai, "rewrite", fail)
    result = shop.handle(NOISE, source="voice")
    assert result["intent"] == "chatter_noise"
    assert result["reply"]["text"] == "Yeh baat-cheet lagi, kuch nahi likha."
    assert result["filtered"] == [NOISE] and result["events"] == []
    assert result["state"]["pending"] == review["state"]["pending"]
    assert [dict(row) for row in shop.db.q("SELECT * FROM ledger WHERE shop_id = ? ORDER BY id", (shop.shop_id,))] == before
    assert shop.db.one("SELECT COUNT(*) FROM voice_commands WHERE shop_id = ?", (shop.shop_id,))[0] == command_count
