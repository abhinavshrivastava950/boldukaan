from fastapi import Request

from app.db import Database
from app.engine import Shop
from app.features.online import _catalog_api, _storefront
from app.features.upi import _parse_bulk, _stage_bulk
from app.main import app
from app.services.shops import create


def test_empty_shop_guides_upi_online_and_score_without_demo_data(monkeypatch):
    db = Database(":memory:")
    Shop(db)
    counter = Shop(db, create(db, "Empty Test Shop", "Test Owner"))
    monkeypatch.setattr(app.state, "shop", counter)
    request = Request({"type": "http", "app": app})

    assert not counter.products() and not counter.customers()
    upi = counter.handle("aaj UPI se kitna aaya")
    assert upi["card"]["received_paise"] == 0 and "SMS" in upi["reply"]["text"]
    assert not upi["state"]["features"]["upi"]["configured"]
    assert "SMS" in counter.handle("UPI inbox")["reply"]["text"]
    assert counter.handle("UPI milao")["card"]["needs_statement"]
    assert counter.handle("UPI QR dikhao")["intent"] == "upi.qr"
    paid = counter.handle("UPI se aa gaye")
    assert paid["status"] == "failed" and "SMS" in paid["reply"]["text"]
    assert paid["card"]["type"] == "upi.inbox" and paid["card"]["no_bill"]

    listing = counter.handle("दुकान का लिंक दो", source="voice", language="hi-IN")
    assert listing["card"]["type"] == "online.share"
    online = listing["state"]["features"]["online"]
    assert not online["has_items"] and online["customers"] == []
    assert _catalog_api(request)["providers"][0]["items"] == []
    body = _storefront(request, listing["state"]["shop"]["slug"]).body.decode()
    assert "Baad mein phir dekhein" in body and "Demo QR" not in body

    score = counter.handle("aaj ka score")
    assert score["card"]["today_points"] == 0 and "Galla" in score["reply"]["text"]
    assert "Pehle grahak ka udhaar" in counter.handle("Ramesh ko reminder bhej diya")["reply"]["text"]

    text = "You received ₹150 from New Payer. UPI Ref: DEMOREAL01"
    received = counter.handle(text)
    assert received["intent"] == "upi.incoming" and received["status"] == "done"
    assert "Koi khata ya bill nahi mila" in received["reply"]["text"]
    bulk = "You received ₹35 from First Payer. UPI Ref: DEMOREAL02\nYou received ₹50 from Second Payer. UPI Ref: DEMOREAL03"
    review = _stage_bulk(counter, bulk, *_parse_bulk(bulk), None)
    assert review["status"] == "asked" and review["card"]["total_paise"] == 8500
    assert "Sirf UPI hisaab" in review["reply"]["text"]
    total = counter.handle("haan")["state"]["features"]["upi"]["today"]
    assert total == {"received_paise": 23500, "khata_paise": 0, "unassigned_paise": 23500}
    assert not counter.db.q("SELECT id FROM bills WHERE shop_id = ?", (counter.shop_id,))
    assert not counter.db.q("SELECT id FROM ledger WHERE shop_id = ?", (counter.shop_id,))


def test_khata_state_distinguishes_new_shop_from_repaid_customers():
    db = Database(":memory:")
    Shop(db)
    counter = Shop(db, create(db, "Khata Count Shop", "Test Owner"))
    assert counter.state()["khata"]["customer_count"] == 0

    counter.handle("Ramesh ko 200 udhaar likho")
    created = counter.handle("haan")["state"]["khata"]
    assert created["customer_count"] == 1
    assert len(created["customers"]) == 1

    counter.handle("Ramesh ne 200 diye")
    repaid = counter.handle("haan")["state"]["khata"]
    assert repaid["customer_count"] == 1
    assert repaid["customers"] == []
