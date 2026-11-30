from fastapi import Request

from app.db import Database, IST, iso
from app.engine import Shop
from app.features.upi import _ClassificationBody, _classifications, _propose_classification
from app.main import app
from app.services.shops import create


def _receipt(shop, ref="DEMO0401"):
    assert shop.handle(f"You received ₹150. UPI Ref: {ref}")["status"] == "done"
    return shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = ?", (shop.shop_id, ref))["id"]


def test_sale_and_old_udhaar_allocations_are_read_back_and_do_not_change_khata(monkeypatch):
    shop = Shop(Database(":memory:"))
    inbox_id = _receipt(shop)
    monkeypatch.setattr(app.state, "shop", shop)
    request = Request({"type": "http", "app": app})
    day = shop.ctx.now().astimezone(IST).date()
    ledger_before = len(shop.db.q("SELECT id FROM ledger WHERE shop_id = ?", (shop.shop_id,)))
    assert _classifications(request, day)["unclassified_paise"] == 15000
    preview = _propose_classification(request, inbox_id, _ClassificationBody(kind="old_udhaar"), "review-old")
    assert preview["status"] == "asked" and preview["card"]["old_udhaar_paise"] == 15000
    assert _classifications(request, day)["unclassified_paise"] == 15000
    assert shop.handle("haan", request_id="confirm-old")["events"][0]["type"] == "upi_classified"
    old = _classifications(request, day)
    assert (old["sale_paise"], old["old_udhaar_paise"], old["unclassified_paise"]) == (0, 15000, 0)
    assert len(shop.db.q("SELECT id FROM ledger WHERE shop_id = ?", (shop.shop_id,))) == ledger_before

    assert shop.handle(f"UPI {inbox_id} aaj ki sale")["status"] == "asked"
    shop.handle("haan")
    assert _classifications(request, day)["sale_paise"] == 15000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert _classifications(request, day) == old
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert _classifications(request, day)["unclassified_paise"] == 15000
    assert len(shop.db.q("SELECT id FROM upi_receipt_classifications")) == 4


def test_split_requires_exact_amounts_and_explicit_receipt_when_ambiguous(monkeypatch):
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
    assert shop.handle("haan")["status"] == "done"
    monkeypatch.setattr(app.state, "shop", shop)
    result = _classifications(Request({"type": "http", "app": app}))
    assert (result["sale_paise"], result["old_udhaar_paise"], result["unclassified_paise"]) == (3000, 12000, 15000)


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
