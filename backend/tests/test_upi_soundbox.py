from datetime import datetime

import pytest
from fastapi import Request

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features.upi import _StatementBody, _post_statement
from app.main import app
from app.services.shops import create


@pytest.fixture
def counter(monkeypatch, set_app_shop):
    monkeypatch.setattr(features, "now", lambda: datetime(2026, 11, 30, 18, tzinfo=IST))
    db = Database(":memory:")
    shop = Shop(db, create(db, "Soundbox test", "Test owner"))
    set_app_shop(shop)
    assert shop.handle("You received Rs 500 from Ramesh on 30/11/2026 at 4:15 PM. UPI Ref CLAIM500")
    assert shop.handle("You received Rs 800 on 29/11/2026. UPI Ref CLAIM800")
    return shop


@pytest.mark.parametrize("phrase", [
    "Ramesh keh raha hai 500 bheje, aaya kya?",
    "kya 500 ka UPI aaya?",
    "क्या ५०० का यूपीआई आया?",
    "रमेश कह रहा है 500 भेजे, आया क्या?",
    "Did we receive Rs 500 via UPI?",
    "Did a ₹500 UPI payment arrive?",
])
def test_payment_claim_answers_amount_time_and_reference_without_posting(counter, phrase):
    reply = counter.handle(phrase, "voice")
    assert reply["intent"] == "upi.claim"
    assert "Haan" in reply["reply"]["text"] and "4:15" in reply["reply"]["text"]
    assert "CLAIM500" in reply["reply"]["text"] and "4:15 बजे" in reply["reply"]["say"]
    assert counter.state()["features"]["upi"]["today"]["received_paise"] == 50000
    assert not counter.db.q("SELECT id FROM ledger WHERE shop_id = ?", (counter.shop_id,))
    assert not counter.db.q("SELECT id FROM upi_receipt_classifications")


def test_claims_exact_day_and_amount_and_does_not_verify_another_payer(counter):
    missing = counter.handle("kya 800 ka UPI aaya?")
    assert "Aaj ₹800 ka koi UPI nahi aaya" in missing["reply"]["text"]
    other_payer = counter.handle("Sita says she sent ₹500, did it arrive?")
    assert "Sita ke naam se pakka nahi hua" in other_payer["reply"]["text"]
    for phrase in ("aaj UPI kitna aaya", "aaj UPI se kitna aaya", "आज यूपीआई कितना आया", "Today's UPI total"):
        total = counter.handle(phrase)
        assert total["intent"] == "upi.today" and total["card"]["received_paise"] == 50000


def test_lists_equal_receipts_including_statements_and_announces_latest(counter):
    _post_statement(Request({"type": "http", "app": app}), _StatementBody(
        csv="timestamp,amount,reference\n2026-11-30T17:12:00+05:30,500,CLAIM501"
    ))
    ambiguous = counter.handle("kya 500 ka UPI aaya?")["reply"]["text"]
    assert "2 UPI payments mile" in ambiguous and "CLAIM500" in ambiguous and "CLAIM501" in ambiguous
    for phrase in ("aakhri payment kitna aaya", "आख़िरी पेमेंट कितना आया", "What was the last UPI payment?"):
        latest = counter.handle(phrase)
        assert latest["intent"] == "upi.latest"
        assert "5:12" in latest["reply"]["text"] and "CLAIM501" in latest["reply"]["text"]
