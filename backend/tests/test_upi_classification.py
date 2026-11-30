from fastapi import Request
import pytest

from app.db import Database, IST, iso
from app.engine import Shop
from app.features import upi_classification
from app.features.upi import _ClassificationBody, _StatementBody, _classifications, _post_statement, _propose_classification
from app.main import app
from app.services.shops import create


def _receipt(shop, ref="DEMO0401"):
    assert shop.handle(f"You received ₹150. UPI Ref: {ref}")["status"] == "done"
    return shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = ?", (shop.shop_id, ref))["id"]


def test_old_udhaar_readback_posts_khata_and_undo_restores_both_views(set_app_shop):
    shop = Shop(Database(":memory:"))
    inbox_id = _receipt(shop)
    set_app_shop(shop)
    request = Request({"type": "http", "app": app})
    day = shop.ctx.now().astimezone(IST).date()
    cid = next(row["id"] for row in shop.customers() if row["name"] == "Ramesh Kumar")
    balance_before = shop.balance(cid)
    assert _classifications(request, day)["unclassified_paise"] == 15000
    preview = _propose_classification(request, inbox_id, _ClassificationBody(kind="old_udhaar"), "review-old")
    assert preview["status"] == "asked" and preview["card"]["old_udhaar_paise"] == 15000
    assert "Kiska khata?" in preview["reply"]["text"]
    assert shop.handle("haan")["state"]["pending"]["kind"] == "feature"
    readback = shop.handle("रमेश कुमार")
    assert "Ramesh Kumar" in readback["reply"]["text"] and "₹150" in readback["reply"]["text"]
    assert shop.balance(cid) == balance_before
    assert _classifications(request, day)["unclassified_paise"] == 15000
    saved = shop.handle("haan", request_id="confirm-old")
    assert {event["type"] for event in saved["events"]} >= {"upi_classified", "payment_recorded"}
    old = _classifications(request, day)
    assert (old["sale_paise"], old["old_udhaar_paise"], old["unclassified_paise"]) == (0, 15000, 0)
    assert len(old["entries"]) == 1 and old["entries"][0]["customer_id"] == cid
    assert shop.balance(cid) == balance_before - 15000

    assert shop.handle(f"UPI {inbox_id} aaj ki sale")["status"] == "asked"
    shop.handle("haan")
    assert _classifications(request, day)["sale_paise"] == 15000
    assert shop.balance(cid) == balance_before
    assert shop.handle("galat ho gaya")["status"] == "done"
    restored = _classifications(request, day)
    assert restored["old_udhaar_paise"] == 15000
    assert len(restored["entries"]) == 1
    assert restored["entries"][0]["classification_id"] == old["entries"][0]["classification_id"]
    assert shop.balance(cid) == balance_before - 15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert _classifications(request, day)["unclassified_paise"] == 15000
    assert shop.balance(cid) == balance_before
    assert len(shop.db.q("SELECT id FROM upi_receipt_classifications")) == 4


def test_split_requires_exact_amounts_and_explicit_receipt_when_ambiguous(monkeypatch, set_app_shop):
    shop = Shop(Database(":memory:"))
    receipt = _receipt(shop)
    _receipt(shop, "DEMO0402")
    assert shop.handle("₹120 purana udhaar, ₹30 aaj ki sale")["state"]["pending"] is None
    assert shop.handle(f"UPI classify {receipt} split 3100 12000")["status"] == "failed"
    preview = shop.handle(f"यूपीआई {receipt} ₹120 पुराना उधार, ₹30 आज की बिक्री")
    assert preview["status"] == "asked"
    assert (preview["card"]["sale_paise"], preview["card"]["old_udhaar_paise"]) == (3000, 12000)
    shop.handle("nahi")
    assert not shop.db.q("SELECT id FROM upi_receipt_classifications")
    shop.handle(f"UPI {receipt} ₹120 purana udhaar, ₹30 aaj ki sale")
    ambiguous = shop.handle("Sunil")
    assert ambiguous["state"]["pending"]["kind"] == "feature"
    assert len(ambiguous["actions"]) == 2
    shop.handle(ambiguous["actions"][0]["send"])
    assert shop.handle("haan")["status"] == "done"
    set_app_shop(shop)
    result = _classifications(Request({"type": "http", "app": app}))
    assert (result["sale_paise"], result["old_udhaar_paise"], result["unclassified_paise"]) == (3000, 12000, 15000)
    assert len(result["entries"]) == 2


def test_owner_transfer_is_gross_upi_but_excluded_from_sales_and_open_amount(set_app_shop):
    shop = Shop(Database(":memory:"))
    receipt = _receipt(shop)
    set_app_shop(shop)
    request = Request({"type": "http", "app": app})
    draft = shop.handle(f"यूपीआई {receipt} अपना पैसा")
    assert draft["status"] == "asked" and draft["card"]["owner_paise"] == 15000
    assert "bikri nahi" in draft["reply"]["text"]
    assert _classifications(request)["owner_paise"] == 0
    assert shop.handle("haan")["status"] == "done"
    result = _classifications(request)
    assert (result["sale_paise"], result["unclassified_paise"], result["owner_paise"]) == (0, 0, 15000)
    assert shop.state()["features"]["upi"]["today"]["received_paise"] == 15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert _classifications(request)["unclassified_paise"] == 15000


def test_statement_only_credit_can_be_classified_through_api_and_undone(set_app_shop):
    shop = Shop(Database(":memory:"))
    set_app_shop(shop)
    cid = next(row["id"] for row in shop.customers() if row["name"] == "Ramesh Kumar")
    balance = shop.balance(cid)
    csv = f"timestamp,amount,reference\n{iso(shop.ctx.now())},125,WAVE6901"
    request = Request({"type": "http", "app": app})
    receipt = _post_statement(request, _StatementBody(csv=csv))["statement_only"][0]
    assert receipt["classifiable"]
    rid = receipt["receipt_id"]
    current = _classifications(request)
    assert current["entries"][0]["receipt_id"] == rid
    assert current["unclassified_paise"] == 12500
    assert not shop.db.q("SELECT id FROM upi_inbox")

    draft = _propose_classification(request, rid, _ClassificationBody(kind="old_udhaar"))
    assert "Kiska khata?" in draft["reply"]["text"]
    assert shop.handle("Ramesh Kumar")["state"]["pending"]["kind"] == "confirm"
    assert shop.balance(cid) == balance
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(cid) == balance - 12500
    assert shop.handle("You received Rs 125 from Ramesh Kumar. UPI Ref WAVE6901")["status"] == "done"
    current = _classifications(request)
    assert [row["receipt_id"] for row in current["entries"]] == [rid]
    assert current["old_udhaar_paise"] == 12500
    assert shop.state()["features"]["upi"]["today"]["received_paise"] == 12500
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(cid) == balance
    assert _classifications(request)["unclassified_paise"] == 12500
    assert _propose_classification(request, rid, _ClassificationBody(kind="sale"))["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"
    assert _classifications(request)["sale_paise"] == 12500


def test_statement_reference_conflict_does_not_double_count_or_offer_classification(set_app_shop):
    shop = Shop(Database(":memory:"))
    set_app_shop(shop)
    shop.handle("You received Rs 125. UPI Ref WAVE6902")
    csv = f"timestamp,amount,reference\n{iso(shop.ctx.now())},135,WAVE6902"
    request = Request({"type": "http", "app": app})
    receipt = _post_statement(request, _StatementBody(csv=csv))["statement_only"][0]
    assert not receipt["classifiable"]
    assert shop.state()["features"]["upi"]["today"]["received_paise"] == 12500
    assert _propose_classification(request, receipt["receipt_id"], _ClassificationBody(kind="sale"))["status"] == "failed"


def test_legacy_udhaar_allocation_without_ledger_payment_needs_customer(set_app_shop):
    shop = Shop(Database(":memory:"))
    set_app_shop(shop)
    rid = _receipt(shop)
    upi_classification.append_classification(shop.ctx, rid, 3000, 12000)
    amounts = _classifications(Request({"type": "http", "app": app}))
    assert (amounts["sale_paise"], amounts["old_udhaar_paise"], amounts["unclassified_paise"]) == (3000, 0, 12000)
    assert shop.handle(f"UPI {rid} ₹120 purana udhaar, ₹30 aaj ki sale")["state"]["pending"]["kind"] == "feature"


def test_classification_reuses_payment_duplicate_readback():
    shop = Shop(Database(":memory:"))
    customer = next(row for row in shop.customers() if row["name"] == "Ramesh Kumar")
    shop.record_confirmed_payment(customer["id"], 15000, "upi", "Recent separate payment")
    balance = shop.balance(customer["id"])
    rid = _receipt(shop)
    shop.handle(f"UPI classify {rid} old_udhaar")
    reviewed = shop.handle("Ramesh Kumar")
    assert "Phir se likhun?" in reviewed["reply"]["text"]
    assert shop.balance(customer["id"]) == balance
    shop.handle("nahi")
    assert shop.balance(customer["id"]) == balance


@pytest.mark.parametrize(("phrase", "kind", "amount"), [
    ("ACC8500 apna paisa hai", "owner_paise", 50000),
    ("500 wala UPI apna paisa hai", "owner_paise", 50000),
    ("Sita wala UPI bikri nahi", "owner_paise", 50000),
    ("yeh 500 wala purana udhaar hai", "old_udhaar_paise", 50000),
    ("ACC8500 aaj ki sale", "sale_paise", 50000),
    ("ACC8500 ₹150 aaj ki bikri aur ₹350 purana udhaar", "old_udhaar_paise", 35000),
])
def test_classification_uses_spoken_amount_reference_or_payer(phrase, kind, amount):
    shop = Shop(Database(":memory:"))
    previous = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    second = shop.handle("You received ₹150. UPI Ref: DEMO0401")
    assert second["status"] == "asked"
    assert "Aur pehle wala sawaal" in second["reply"]["text"]
    assert second["state"]["pending"] == previous["state"]["pending"]
    assert shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = 'DEMO0401'", (shop.shop_id,))
    review = shop.handle(phrase, "voice")
    assert review["status"] == "asked"
    assert review["card"]["type"] == "upi.classification"
    assert review["card"][kind] == amount
    confirmed = shop.handle("haan")
    if kind == "old_udhaar_paise":
        assert confirmed["state"]["pending"]["kind"] == "feature"
        assert "Kiska khata" in confirmed["reply"]["text"]
        shop.handle("Sita Devi")
        confirmed = shop.handle("haan")
    assert confirmed["status"] == "done"
    assert confirmed["state"]["pending"] is None
    assert "Aur pehle wala sawaal" not in confirmed["reply"]["text"]


def test_classifying_another_receipt_keeps_the_unassigned_match_question():
    shop = Shop(Database(":memory:"))
    original = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    shop.handle("You received ₹150. UPI Ref: DEMO0401")
    shop.handle("DEMO0401 apna paisa hai")
    saved = shop.handle("haan")
    assert any(event["type"] == "upi_classified" for event in saved["events"])
    assert saved["state"]["pending"] == original["state"]["pending"]
    assert "Aur pehle wala sawaal" in saved["reply"]["text"]


def test_declining_a_classification_preserves_the_match_question():
    shop = Shop(Database(":memory:"))
    original = shop.handle("You received ₹500 from Sita. UPI Ref ACC8500")
    shop.handle("ACC8500 apna paisa hai")
    cancelled = shop.handle("nahi")
    assert cancelled["state"]["pending"] == original["state"]["pending"]
    assert "Aur pehle wala sawaal" in cancelled["reply"]["text"]


def test_ambiguous_spoken_amount_needs_an_explicit_receipt():
    shop = Shop(Database(":memory:"))
    _receipt(shop)
    _receipt(shop, "DEMO0402")
    choices = shop.handle("150 wala UPI apna paisa hai")
    assert len(choices["actions"]) == 2
    assert choices["state"]["pending"] is None
    assert not shop.db.q("SELECT id FROM upi_receipt_classifications")


@pytest.mark.parametrize("stale", [False, True])
def test_new_customer_is_created_only_after_confirming_a_current_receipt(stale):
    db = Database(":memory:")
    shop = Shop(db, create(db, "First-time UPI shop", "Test owner"))
    receipt = _receipt(shop)
    ask = shop.handle(f"UPI classify {receipt} old_udhaar")
    assert "Kiska khata" in ask["reply"]["text"]
    review = shop.handle("Mohan Sharma", "voice")
    assert "Mohan Sharma ka naya khata" in review["reply"]["text"]
    assert "₹150 advance" in review["reply"]["text"]
    assert not shop.customers()
    if stale:
        upi_classification.append_classification(shop.ctx, receipt, 15000, 0)
    confirmed = shop.handle("haan")
    if stale:
        assert confirmed["status"] == "failed"
        assert not shop.customers()
        return
    assert confirmed["status"] == "done"
    customer = shop.customers()[0]
    assert customer["name"] == "Mohan Sharma"
    assert shop.balance(customer["id"]) == -15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(customer["id"]) == 0


def test_new_customer_and_allocation_roll_back_if_payment_fails(monkeypatch):
    db = Database(":memory:")
    shop = Shop(db, create(db, "UPI rollback shop", "Test owner"))
    receipt = _receipt(shop)
    shop.handle(f"UPI classify {receipt} old_udhaar")
    shop.handle("Mohan Sharma", "voice")

    def failed_payment(*args):
        raise RuntimeError("payment write failed")

    monkeypatch.setattr(upi_classification, "post_payment", failed_payment)
    with pytest.raises(RuntimeError, match="payment write failed"):
        shop.handle("haan")
    assert not shop.customers()
    assert not db.q("SELECT id FROM upi_receipt_classifications")


def test_classification_is_shop_scoped_and_booked_receipt_cannot_be_reallocated():
    db = Database(":memory:")
    demo = Shop(db)
    other = Shop(db, create(db, "Classification Test Shop", "Demo Owner"))
    assert other.handle(f"UPI classify {_receipt(demo)} sale")["status"] == "failed"
    customer = next(row for row in demo.customers() if row["name"] == "Ramesh Kumar")
    demo.record_confirmed_payment(customer["id"], 15000, "upi", "Test", ref="DEMO0401")
    entry = db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND created_at <= ?", (demo.shop_id, iso(demo.ctx.now())))
    assert demo.handle(f"UPI classify {entry['id']} sale")["status"] == "failed"
    assert not db.q("SELECT id FROM upi_receipt_classifications")
