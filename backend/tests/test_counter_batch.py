from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features import galla
from app.services import credit, shops


NOW = datetime(2026, 11, 30, 18, tzinfo=IST)
DAY_CLOSE = ("Subah ₹500 the, doodh wale ko ₹260 diye, "
             "Ramesh ne ₹150 purana udhaar cash diya, aur ab galle mein ₹4,200 hain")
FOUNDER_CLOSE = ("Subah 500 the, doodh wale ko 260 diye, "
                 "Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain")

OPENING = ("opening", 500)
PAYOUT = ("payout", 260)
REPAYMENT = ("cash_repayment", 150)
COUNT = ("count", 4200)
HERO = [OPENING, PAYOUT, REPAYMENT, COUNT]


@pytest.fixture
def counter(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    Shop(db)
    shop = Shop(db, shops.create(db, "Test Shop", "Owner"))
    customer_id = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, customer_id, "credit", 50000, "Purana udhaar", at=NOW - timedelta(days=1))
    yield shop, customer_id
    db.conn.close()


def drawer(shop):
    return galla.drawer_report(shop.db, shop.shop_id, NOW)


@pytest.mark.parametrize("language", [None, "kn-IN"])
def test_close_proposal_uses_regional_joiners_without_punctuation(counter, language):
    shop, customer_id = counter
    phrase = ("ಬೆಳಿಗ್ಗೆ 500 ರೂಪಾಯಿ ಇತ್ತು ಮತ್ತು ಹಾಲಿನವನಿಗೆ 260 ರೂಪಾಯಿ ಕೊಟ್ಟೆ ಮತ್ತು "
              "ರಮೇಶ್ ಹಳೆಯ ಬಾಕಿಗೆ 150 ರೂಪಾಯಿ ನಗದಾಗಿ ಕೊಟ್ಟರು ಮತ್ತೆ ಈಗ ಗಲ್ಲಾದಲ್ಲಿ 4,200 ರೂಪಾಯಿ ಇದೆ")
    response = shop.handle(phrase, source="flow", language=language)
    card = response["card"]
    assert card["type"] == "galla.close_review" and card["ready"]
    assert [(row["kind"], row["amount_paise"], row["customer_id"]) for row in card["rows"]] == [
        ("opening", 50000, None), ("payout", 26000, None),
        ("cash_repayment", 15000, customer_id), ("count", 420000, None),
    ]


@pytest.mark.parametrize(("sentence", "expected"), [
    (FOUNDER_CLOSE, HERO),
    (DAY_CLOSE, HERO),
    ("Doodh wale ko 260 diye, subah 500 the, ab galle mein 4200 hain, Ramesh ne 150 cash diye",
     [PAYOUT, OPENING, COUNT, REPAYMENT]),
    ("Ab galle mein 4200 hain; Ramesh ne 150 cash diye; doodh wale ko 260 diye; subah 500 the",
     [COUNT, REPAYMENT, PAYOUT, OPENING]),
    ("Ramesh ne 150 cash diye, doodh wale ko 260 diye, subah 500 the, galle mein 4200 hain",
     [REPAYMENT, PAYOUT, OPENING, COUNT]),
    ("Shuru mein 500 the, 260 doodh wale ko diye, Ramesh se 150 nakad mile, 4200 galle mein hain", HERO),
    ("500 subah galle mein the, doodh wale ko diye 260, Ramesh ne cash 150 diye, galle mein hain 4200", HERO),
    ("Galle mein 500 se shuru, galle se 260 doodh wale ko diye, Ramesh ne diye 150 nakad, ab 4200 galle mein hain", HERO),
    ("Subah 500 the aur doodh wale ko 260 diye aur Ramesh ne 150 nakad diye aur ab galle mein 4200 hain", HERO),
    ("Subah 500 the. Doodh wale ko 260 diye. Ramesh ne 150 nakad diye. Ab galle mein 4200 hain.", HERO),
    ("Subah 500 the\nDoodh wale ko 260 diye\nRamesh ne 150 cash diye\nAb galle mein 4200 hain", HERO),
    ("सुबह 500 थे, दूध वाले को 260 दिए, रमेश ने 150 पुराना उधार नकद दिया और अब गल्ले में 4200 हैं", HERO),
    ("सुबह ₹५०० थे। दूधवाले को ₹२६० दिए। रमेश ने ₹१५० नकद दिए। गल्ले में ₹४,२०० हैं।", HERO),
    ("पाँच सौ सुबह थे, दूध वाले को दो सौ साठ दिए, रमेश से डेढ़ सौ नकद मिले, अब गल्ले में चार हज़ार दो सौ हैं", HERO),
    ("सुबह पाँच सौ रुपये थे, दूधवाले को ढाई सौ दिए, रमेश ने डेढ़ सौ नकद दिए, गल्ले में साढ़े चार हजार हैं",
     [OPENING, ("payout", 250), REPAYMENT, ("count", 4500)]),
    ("अब गल्ले में ४२०० हैं, रमेश ने नकद १५० दिए, दूध वाले को २६० दिए, सुबह ५०० थे",
     [COUNT, REPAYMENT, PAYOUT, OPENING]),
    ("Subah 500 the, दूधवाले को 260 दिए, रमेश ने 150 cash दिए, ab गल्ले में 4200 हैं", HERO),
    ("Subah paanch sau the, doodh wale ko do sau saath diye, Ramesh ne dedh sau nakad diye, ab galle mein chaar hazaar do sau hain", HERO),
    ("Subah paanch sau the, doodh wale ko dhai sau diye, Ramesh se dedh sau mile aur galle mein saadhe chaar hazaar hain",
     [OPENING, ("payout", 250), REPAYMENT, ("count", 4500)]),
    ("Subah zero the, doodh wale ko dhai sau diye, Ramesh ne dedh sau rupaye diye, galle mein ek hazaar hai",
     [("opening", 0), ("payout", 250), REPAYMENT, ("count", 1000)]),
    ("Subah 500 rupaye the, doodh wale ko 260 rupaye diye, Ramesh ne 150 rupees diye, galle mein 4200 rupay hain", HERO),
    ("Subah Rs. 500 the, doodh wale ko Rs.260 diye, Ramesh ne Rs 150 cash diye, ab galle mein Rs. 4,200 hain", HERO),
    ("Subah INR 500 the, doodh wale ko ₹260.50 diye, Ramesh ne 150 rupaye diye, galle mein ₹4,200.25 hain",
     [OPENING, ("payout", 260.5), REPAYMENT, ("count", 4200.25)]),
    ("Subah ₹500.50 the, doodh wale ko 260 diye, Ramesh ne 150 cash diye, galle mein 4200 hain",
     [("opening", 500.5), PAYOUT, REPAYMENT, COUNT]),
    ("Subah 500 the, galle se 50 paise doodh wale ko diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, ("payout", 0.5), REPAYMENT, COUNT]),
    ("Opening was 500, paid the milkman 260, Ramesh paid 150 old dues in cash, drawer has 4200 now", HERO),
    ("Opening cash was five hundred, paid the milkman two hundred sixty, Ramesh paid one hundred fifty old dues in cash, drawer has four thousand two hundred now", HERO),
    ("Opening was five hundred, paid the milkman two hundred and sixty, Ramesh paid one hundred and fifty old dues in cash, drawer has four thousand and two hundred now", HERO),
    ("Opening cash: 500; I paid 260 to the milkman; Ramesh paid 150 cash; I counted 4200 in the drawer", HERO),
    ("Started with 500, paid the milkman 260, Ramesh paid 150 old dues in cash, there is 4200 in the drawer now", HERO),
    ("The opening balance was 500; paid out 260 for milk; Ramesh paid back 150 in cash; the till has 4200 now", HERO),
    ("Haan to subah 500 the, dekho doodh wale ko 260 diye, Ramesh ne 150 nakad diye, ab galle mein 4200 hain", HERO),
    ("देखो सुबह ५०० थे, दूध वाले को २६० दिए, रमेश ने १५० दिए, हाँ तो अब गल्ले में ४२०० हैं", HERO),
    ("Aaj subah 500 cash the, phir doodh wale ko 260 diye, phir Ramesh ne 150 diye, phir galle mein 4200 hain", HERO),
    ("Subah 500 the, doodh wale ko 260 nahi 250 diye, Ramesh ne 150 cash diye, galle mein 4200 hain",
     [OPENING, ("payout", 250), REPAYMENT, COUNT]),
    ("Subah 600 nahi 500 the, doodh wale ko 260 diye, Ramesh ne 150 diye, galle mein 4500 nahi 4200 hain", HERO),
    ("Subah 500 the, doodh wale ko 260, nahi 250 diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, ("payout", 250), REPAYMENT, COUNT]),
    ("Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 diye, maine apne 1000 daale, galle mein 4200 hain",
     [OPENING, PAYOUT, REPAYMENT, ("owner_cash", 1000), COUNT]),
    ("Subah 500 the, maine galle mein 1000 daale, doodh wale ko 260 diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, ("owner_cash", 1000), PAYOUT, REPAYMENT, COUNT]),
    ("सुबह ५०० थे, मैंने अपने १००० डाले, रमेश ने १५० दिए, गल्ले में ४२०० हैं",
     [OPENING, ("owner_cash", 1000), REPAYMENT, COUNT]),
    ("Opening was 500, I added 1000 of my own cash, paid the milkman 260, Ramesh paid 150 cash, drawer has 4200 now",
     [OPENING, ("owner_cash", 1000), PAYOUT, REPAYMENT, COUNT]),
    ("Subah 500 the, doodh wale ko 260 diye, Gupta supplier ne 200 wapas diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, PAYOUT, ("supplier_refund", 200), REPAYMENT, COUNT]),
    ("सुबह ५०० थे, सप्लायर गुप्ता ने २०० वापस दिए, रमेश ने १५० दिए, गल्ले में ४२०० हैं",
     [OPENING, ("supplier_refund", 200), REPAYMENT, COUNT]),
    ("Opening was 500, supplier Gupta refunded 200 cash, Ramesh paid 150 cash, drawer has 4200 now",
     [OPENING, ("supplier_refund", 200), REPAYMENT, COUNT]),
    ("Subah 500 the, doodh wale ko 260 diye aur chai wale ko 40 diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, PAYOUT, ("payout", 40), REPAYMENT, COUNT]),
    ("Subah 500 the, galle se chai wale ko 40 diye aur doodh wale ko 260 diye, Ramesh ne 150 diye, galle mein 4200 hain",
     [OPENING, ("payout", 40), PAYOUT, REPAYMENT, COUNT]),
    ("Doodh wale ko 260 diye, Ramesh ne 150 cash diye, ab galle mein 4200 hain",
     [PAYOUT, REPAYMENT, COUNT, ("opening", None)]),
    ("Ramesh ne 150 diye, ab galle mein 4200 bache",
     [REPAYMENT, COUNT, ("opening", None)]),
    ("Paid the milkman 260, Ramesh paid 150 old dues in cash, drawer has 4200 now",
     [PAYOUT, REPAYMENT, COUNT, ("opening", None)]),
])
def test_hero_close_wording_variants(counter, sentence, expected):
    shop, customer_id = counter
    result = shop.handle(sentence, source="flow")
    card = result["card"]
    assert result["status"] == "asked" and card and card["type"] == "galla.close_review", result["reply"]
    assert card["unresolved"] == [], card
    assert [row["id"] for row in card["rows"]] == list(range(1, len(expected) + 1))
    assert [(row["kind"], row["amount_paise"]) for row in card["rows"]] == [
        (kind, round(rupees * 100) if rupees is not None else None) for kind, rupees in expected
    ]
    assert card["ready"] is all(rupees is not None for _, rupees in expected)
    assert all(row["customer_id"] == customer_id for row in card["rows"] if row["kind"] == "cash_repayment")
    assert result["events"] == []
    assert drawer(shop)["latest_count"] is None
    assert shop.balance(customer_id) == 50000


@pytest.mark.parametrize("sentence", [
    "Ramesh ne 150 diye", "galle mein kitne hain?", "galle mein 4200 hain", "aaj ki bikri dikhao",
    "galla kholo", "galle se 260 doodh wale ko diye", "galle mein 500 se shuru", "Ramesh ka hisaab dikhao",
    "laptop drawer mein rakho", "ek Maggi aur do kilo cheeni", "paid the milkman 260",
    "drawer has a broken handle, Ramesh paid 150 cash", "drawer has two compartments, Ramesh paid 150 cash",
    "subah 5 kilo cheeni, Ramesh ne 150 diye", "galle mein kitne hain, Ramesh ne 150 diye",
])
def test_other_utterances_stay_out_of_close(counter, sentence):
    shop, customer_id = counter
    result = shop.handle(sentence, source="flow")
    assert result["intent"] != "counter_batch"
    assert (result["card"] or {}).get("type") != "galla.close_review"
    assert result["state"]["features"]["galla"]["close_today"]["draft"] is None
    assert shop.balance(customer_id) == 50000


def test_two_amounts_for_one_payout_leave_it_unresolved(counter):
    shop, _ = counter
    result = shop.handle("Subah 500 the, 300 doodh wale ko 260 diye, galle mein 4200 hain")
    card = result["card"]
    assert not card["ready"]
    assert card["rows"][1]["kind"] == "payout"
    assert card["row_meta"]["2"]["missing"] == ["amount_paise"]
    assert shop.handle("haan")["status"] == "asked"
    assert drawer(shop)["expected_paise"] == 0


def test_explicit_owner_drawer_deposit_can_anchor_a_batch_without_a_count(counter):
    shop, _ = counter
    result = shop.handle("Maine galle mein 1000 daale, doodh wale ko 260 diye")
    assert [(row["kind"], row["amount_paise"]) for row in result["card"]["rows"]] == [
        ("owner_cash", 100000), ("payout", 26000),
    ]


def test_multi_entry_close_reviews_commits_and_undoes_the_whole_day(counter):
    shop, customer_id = counter
    proposal = shop.handle(FOUNDER_CLOSE, source="flow")
    card = proposal["card"]
    assert proposal["status"] == "asked" and card["type"] == "galla.close_review" and card["ready"]
    assert card["pending_id"] == proposal["actions"][0]["pending_id"]
    assert [(row["id"], row["kind"], row["amount_paise"]) for row in card["rows"]] == [
        (1, "opening", 50000), (2, "payout", 26000), (3, "cash_repayment", 15000), (4, "count", 420000),
    ]
    assert set(card["rows"][0]) == {"id", "kind", "amount_paise", "note", "customer_id", "customer_name"}
    assert card["rows"][2]["customer_name"] == "Ramesh Kumar"
    assert proposal["state"]["pending"]["card"] == card
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert proposal["events"] == []

    saved = shop.handle("haan", request_id="batch-review", pending_id=proposal["actions"][0]["pending_id"])
    assert saved["status"] == "done" and saved["card"]["type"] == "galla.close_saved"
    assert saved["card"]["estimate"]["lines"]["counted"]["amount_paise"] == 420000
    assert drawer(shop)["expected_paise"] == 39000
    assert saved["card"]["business_date"] == NOW.date().isoformat()
    assert saved["state"]["features"]["galla"]["close_today"]["record"] == saved["card"]
    assert card["estimate"]["cash_paise"] == saved["card"]["estimate"]["cash_paise"]
    assert [event["type"] for event in saved["events"]] == ["payment_recorded", "drawer_counted"]
    assert shop.handle("haan", request_id="batch-review") == saved
    assert shop.balance(customer_id) == 35000
    assert saved["undo_available"] is True
    [undo] = shop.db.get_kv("undo", [], shop_id=shop.shop_id)
    assert undo["feature"] == "galla"
    assert undo["label"] == "Aaj ka hisaab"
    assert undo["close_id"] == saved["card"]["close_id"]
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None
    assert drawer(shop)["expected_paise"] == 0
    assert shop.state()["features"]["galla"]["close_today"]["record"] is None
    assert shop.db.get_kv("undo", [], shop_id=shop.shop_id) == []


def test_missing_opening_keeps_all_entries_in_review(counter):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye aur ab galle mein 4200 hain")
    assert proposal["card"]["rows"][-1]["kind"] == "opening"
    row_id = str(proposal["card"]["rows"][-1]["id"])
    assert proposal["card"]["row_meta"][row_id]["missing"] == ["amount_paise"]
    assert not proposal["card"]["ready"]
    assert shop.handle("haan")["status"] == "asked"
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None


@pytest.mark.parametrize("use_button", [False, True])
def test_unknown_close_repayment_can_open_a_khata_on_confirmation(counter, use_button):
    shop, _ = counter
    asked = shop.handle(FOUNDER_CLOSE.replace("Ramesh", "Fatima Begum").replace("purana udhaar ", ""))
    assert not asked["card"]["ready"]
    assert "Naya khata kholun?" in asked["reply"]["text"]
    option = next(a for a in asked["actions"] if "Naya khata" in a["label"])
    assert shop.handle("haan")["status"] == "asked"
    # A repeat of the review creates a new confirmation ID.
    picked = shop.handle(option["send"] if use_button else "naya khata khol do")
    assert picked["card"]["ready"]
    assert "Fatima Begum ka naya khata kholkar ₹150 advance jama karun?" in picked["reply"]["text"]
    assert picked["card"]["estimate"]["lines"]["cash_repayments"]["amount_paise"] == 15000
    assert all(c["name"] != "Fatima Begum" for c in shop.customers())
    saved = shop.handle("haan", pending_id=picked["card"]["pending_id"])
    assert saved["status"] == "done"
    fatima = next(c for c in shop.customers() if c["name"] == "Fatima Begum")
    assert shop.balance(fatima["id"]) == -15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(fatima["id"]) == 0


def test_failed_close_rolls_back_new_customer(counter, monkeypatch):
    shop, _ = counter
    shop.handle(FOUNDER_CLOSE.replace("Ramesh", "Fatima Begum").replace("purana udhaar ", ""))
    assert shop.handle("naya khata")["card"]["ready"]

    def reject(*args, **kwargs):
        raise ValueError("Could not close")

    monkeypatch.setattr(galla, "save_close", reject)
    assert shop.handle("haan")["status"] == "failed"
    assert all(c["name"] != "Fatima Begum" for c in shop.customers())


def test_batch_failure_rolls_back_earlier_entries_and_events(counter, monkeypatch):
    shop, customer_id = counter
    proposal = shop.handle("Ramesh ne 150 rupaye diye, " + DAY_CLOSE.split(", ", 2)[0] + ", galle mein 4200 hain")
    assert proposal["card"]["ready"]
    register_cash = galla.register_cash

    def reject_count(db, shop_id, at, kind, amount_paise, note="", **options):
        return None if kind == "count" else register_cash(db, shop_id, at, kind, amount_paise, note, **options)

    monkeypatch.setattr(galla, "register_cash", reject_count)
    rejected = shop.handle("haan")
    assert rejected["status"] == "failed"
    assert rejected["events"] == []
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["expected_paise"] == 0
    assert not shop.db.get_kv("undo", [], shop_id=shop.shop_id)


def test_batch_does_not_use_a_fuzzy_customer_or_post_unknown_fragments(counter):
    shop, customer_id = counter
    proposal = shop.handle(DAY_CLOSE.replace("Ramesh", "Rames") + ", kuch karna")
    card = proposal["card"]
    assert not card["ready"]
    assert card["unresolved"] == ["kuch karna"]
    assert card["rows"][2]["customer_id"] is None
    assert card["row_meta"]["3"]["customers"] == ["Ramesh Kumar"]
    assert shop.handle("haan")["card"]["ready"] is False
    assert shop.balance(customer_id) == 50000


def test_batch_is_protected_by_the_shop_pin(counter):
    shop, _ = counter
    assert shop.handle(DAY_CLOSE)["card"]["ready"]
    assert shop.handle("galla kholo", request_id="nav-during-close")["state"]["pending"]["card"]["ready"]
    locked = Shop(shop.db, shop.shop_id, khata_unlocked=False)
    assert locked.handle("galla kholo", request_id="nav-during-close")["state"]["pending"] is None
    assert locked.handle("haan")["status"] == "failed"
    assert locked.handle(DAY_CLOSE)["card"] is None
    assert drawer(shop)["latest_count"] is None


def test_voice_corrections_change_only_the_draft_and_require_new_confirmation(counter):
    shop, ramesh = counter
    mohan = credit.add_customer(shop.ctx, "Mohan Lal", "मोहन लाल")
    original = shop.handle(DAY_CLOSE)
    payout = shop.handle("260 nahi 250")
    assert payout["intent"] == "counter_batch_edit"
    assert payout["card"]["rows"][1]["amount_paise"] == 25000
    repayment = shop.handle("Ramesh nahi Mohan")
    assert repayment["card"]["rows"][2]["customer_name"] == "Mohan Lal"
    assert "Mohan Lal" in repayment["reply"]["text"]
    assert "cash" in repayment["reply"]["text"]
    numbered = shop.handle("dusri entry 240 karo")
    assert numbered["card"]["rows"][1]["amount_paise"] == 24000
    assert shop.handle("haan", pending_id=original["actions"][0]["pending_id"])["intent"] == "stale_confirmation"
    assert shop.balance(ramesh) == 50000
    assert shop.balance(mohan) == 0
    assert not drawer(shop)["latest_count"]
    confirm = numbered["actions"][0]
    assert confirm["send"] == "haan, advance"
    assert shop.handle(confirm["send"], pending_id=confirm["pending_id"])["status"] == "done"
    assert shop.balance(ramesh) == 50000
    assert shop.balance(mohan) == -15000
    assert drawer(shop)["lines"]["payouts"]["amount_paise"] == 24000


def test_an_ambiguous_edit_leaves_the_review_open(counter):
    shop, _ = counter
    original = shop.handle(DAY_CLOSE.replace("₹260", "₹150"))
    correction = shop.handle("150 nahi 200")
    assert correction["status"] == "asked"
    assert correction["card"] == original["card"]
    assert correction["actions"] == original["actions"]
    assert "Kaunsi entry" in correction["reply"]["text"]
    assert not drawer(shop)["latest_count"]


def test_missing_opening_and_suggested_customer_can_be_resolved_in_place(counter):
    shop, customer_id = counter
    review = shop.handle("Rames ne 150 rupaye diye aur ab galle mein 4200 hain")
    assert not review["card"]["ready"]
    choice = next(action for action in review["actions"] if action["label"] == "Ramesh Kumar")
    picked = shop.handle(choice["send"], source="button", pending_id=choice["pending_id"])
    assert picked["card"]["rows"][0]["customer_id"] == customer_id
    assert not picked["card"]["ready"]
    opening = shop.handle("badal do 500")
    assert opening["card"]["ready"]
    assert shop.handle("haan")["status"] == "done"
    assert drawer(shop)["lines"]["opening"]["amount_paise"] == 50000
    assert shop.balance(customer_id) == 35000


def test_chained_navigation_preserves_a_single_batch_review(counter):
    shop, customer_id = counter
    result = shop.handle("galla kholo, " + DAY_CLOSE)
    assert result["intent"] == "command_chain"
    assert result["reply"]["navigate"] == "galla"
    assert result["card"]["type"] == "galla.close_review"
    assert result["card"]["ready"]
    assert len(result["card"]["rows"]) == 4
    assert shop.balance(customer_id) == 50000


@pytest.mark.parametrize("spoken", [500, 400])
def test_demo_opening_can_be_reused_or_corrected_in_one_confirmation(monkeypatch, spoken):
    monkeypatch.setattr(features, "now", lambda: NOW)
    monkeypatch.setattr("app.engine.now", lambda: NOW)
    db = Database(":memory:")
    shop = Shop(db)
    original, = drawer(shop)["lines"]["opening"]["entries"]
    customer_id = next(customer["id"] for customer in shop.customers() if customer["name"] == "Ramesh Kumar")
    balance = shop.balance(customer_id)
    result = shop.handle(FOUNDER_CLOSE.replace("500", str(spoken)))
    card = result["card"]
    assert card["ready"]
    assert card["row_meta"]["1"]["status"] == ("already_recorded" if spoken == 500 else "correction")
    assert ("pehle se likha hai" if spoken == 500 else "likha ₹500 tha") in result["reply"]["text"]
    assert shop.handle("haan")["status"] == "done"
    after, = drawer(shop)["lines"]["opening"]["entries"]
    assert after["amount_paise"] == spoken * 100
    assert (after["id"] == original["id"]) == (spoken == 500)
    assert after["supersedes_id"] == (None if spoken == 500 else original["id"])
    assert shop.balance(customer_id) == balance - 15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    restored, = drawer(shop)["lines"]["opening"]["entries"]
    assert restored["amount_paise"] == 50000
    assert restored["id"] == original["id"]
    assert shop.balance(customer_id) == balance
    db.conn.close()


def test_changed_opening_prompts_with_the_latest_amount_before_writing(counter):
    shop, customer_id = counter
    initial = shop.handle(DAY_CLOSE)
    galla.register_cash(shop.db, shop.shop_id, NOW, "opening", 45000)
    result = shop.handle("haan", pending_id=initial["card"]["pending_id"])
    assert result["status"] == "asked" and result["card"]["ready"]
    assert result["card"]["row_meta"]["1"]["existing_amount_paise"] == 45000
    assert shop.balance(customer_id) == 50000
    assert drawer(shop)["latest_count"] is None


def test_close_reads_back_an_inline_count_correction_in_the_same_row(counter):
    shop, _ = counter
    phrase = DAY_CLOSE.replace("₹4,200 hain", "₹5,000, nahi ₹4,200 hain")
    proposal = shop.handle(phrase)
    assert proposal["card"]["ready"]
    assert len(proposal["card"]["rows"]) == 4
    assert proposal["card"]["rows"][-1]["amount_paise"] == 420000
    assert "₹5,000" not in proposal["reply"]["text"]


def test_owner_cash_and_supplier_refund_are_distinct_close_rows(counter):
    from app.features.supplier import _ensure_supplier

    shop, _ = counter
    _ensure_supplier(shop.ctx, "Sharma Traders", "शर्मा ट्रेडर्स")
    phrase = DAY_CLOSE.replace("aur ab ", "maine galle mein 1000 daale, Sharma ne 96 wapas diye cash, aur ab ")
    result = shop.handle(phrase)
    assert result["card"]["ready"]
    assert [(row["kind"], row["amount_paise"]) for row in result["card"]["rows"]] == [
        ("opening", 50000), ("payout", 26000), ("cash_repayment", 15000),
        ("owner_cash", 100000), ("supplier_refund", 9600), ("count", 420000),
    ]
    saved = shop.handle("haan")
    assert saved["card"]["estimate"]["cash_paise"] == 271400
    assert saved["card"]["estimate"]["lines"]["owner_cash"]["amount_paise"] == 100000
    assert saved["card"]["estimate"]["lines"]["supplier_refund"]["amount_paise"] == 9600
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert drawer(shop)["expected_paise"] == 0
