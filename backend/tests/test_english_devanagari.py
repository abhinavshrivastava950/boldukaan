from contextlib import closing

import pytest

from app.db import Database
from app.engine import Shop
from app.lang.parse import Matcher


@pytest.fixture
def counter():
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db)


def test_unknown_native_english_retries_roman_phrase_and_keeps_original_transcript(counter):
    raw = "मॉर्निंग् रेपोर्ट"
    matcher = Matcher(counter.products(), counter.customers())
    parsed = counter.parse_command(raw, matcher, "hi-IN")
    assert parsed.intent == "briefing.morning"
    assert parsed.transcript == raw
    assert counter.handle(raw, source="voice", language="hi-IN")["card"]["type"] == "briefing.morning"


def test_phonetic_english_payment_is_reviewed_as_upi(counter):
    raw = "सीता पेड हंड्रेड बाय यूपीआई"
    matcher = Matcher(counter.products(), counter.customers())
    parsed = counter.parse_command(raw, matcher, "hi-IN")
    assert (parsed.intent, parsed.amount, parsed.pay_mode) == ("record_payment", 100, "upi")
    before = counter.state()["khata"]["total_outstanding_paise"]
    reviewed = counter.handle(raw, source="voice", language="hi-IN")
    assert reviewed["status"] == "asked" and "Sita Devi" in reviewed["reply"]["text"]
    assert reviewed["state"]["khata"]["total_outstanding_paise"] == before
    assert not reviewed["events"]


def test_negative_english_add_request_leaves_cart_empty(counter):
    reply = counter.handle("डू नॉट ऐड मैगी", source="voice", language="hi-IN")
    assert reply["intent"] == "deny"
    assert not reply["state"]["bill"]["items"]
    assert not reply["events"]


@pytest.mark.parametrize(("raw", "intent"), (
    ("शो द यूपीआई इनबॉक्स", "nav.upi"),
    ("शो ऑनलाइन शॉप", "nav.online"),
    ("हाउ मच डिड वे रिसीव वा यूपीआई टुडे", "upi.today"),
    ("डिड वे रिसीव आईएस 500 वा यूपीआई", "upi.claim"),
    ("व्हाट वास द लास्ट यूपीआई पेमेंट", "upi.latest"),
))
def test_phonetic_read_only_commands_do_not_checkout_an_open_bill(counter, raw, intent):
    before = counter.handle("ek Maggi")["state"]["bill"]
    reply = counter.handle(raw, source="voice", language="hi-IN")
    assert reply["intent"] == intent
    assert reply["state"]["bill"] == before
    assert not reply["events"]
