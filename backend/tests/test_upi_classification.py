from fastapi import Request

from app.db import Database, IST, iso
from app.engine import Shop
from app.features.upi import _ClassificationBody, _classifications, _propose_classification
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
