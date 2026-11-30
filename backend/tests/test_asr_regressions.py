"""Command-tail regressions from Google Web Speech on the 20 seeded audio clips."""

import csv
from contextlib import closing
from pathlib import Path

import pytest

from app.counter_batch import propose
from app.db import Database
from app.engine import Shop
from app.lang.langs import rewrite
from app.lang.parse import Matcher


def captured_cases():
    source = Path(__file__).with_name("phrases_asr.tsv")
    with source.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            marks = []
            if not row["transcript"]:
                marks.append(pytest.mark.skip(reason=row["known_gap"]))
            elif row["known_gap"] != "-":
                marks.append(pytest.mark.xfail(reason=row["known_gap"], strict=True, raises=AssertionError))
            yield pytest.param(row, id=f"{row['clip'][:2]}-{row['locale']}", marks=marks)


@pytest.fixture(scope="module")
def recognition_shop():
    # Keep the seeded catalog and named customers available for exact resolution.
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        yield shop, Matcher(shop.products(), shop.customers())


@pytest.mark.parametrize("case", list(captured_cases()))
def test_asr_transcript(case, recognition_shop):
    shop, matcher = recognition_shop
    raw, wake, command = case["transcript"], case["wake_prefix"], case["command"]
    assert " ".join(part for part in (wake, command) if part) == raw
    if case["intent"] == "counter_batch":
        plan = propose(shop, command, matcher, case["locale"])
        assert plan and not plan["unresolved"]
        assert [(row["kind"], row["amount_paise"]) for row in plan["rows"]] == [
            ("opening", None), ("payout", 26000), ("cash_repayment", 15000), ("count", 420000),
        ]
        ramesh = plan["rows"][2]["customer_id"]
        assert matcher.customers[ramesh]["name"] == "Ramesh Kumar"
        return

    parsed = shop.parse_command(command, matcher, case["locale"])
    assert parsed.intent == case["intent"]
    if case["customer"]:
        assert parsed.customer and len(parsed.customer.ids) == 1
        [customer_id] = parsed.customer.ids
        assert case["customer"] in matcher.customers[customer_id]["name"].split()
    if case["clip"].startswith("11_"):
        assert parsed.amount == 10050
        result = shop.handle(command, source="stt", language=case["locale"])
        assert result["intent"] == "record_payment"
        assert [action["label"] for action in result["actions"]] == ["₹10,050", "₹150"]
        assert not result["events"]
        assert shop.handle("haan")["actions"] == result["actions"]
        selected = shop.handle(result["actions"][1]["send"])
        assert selected["state"]["pending"]["kind"] == "confirm"
        assert "₹150" in selected["reply"]["text"]
        assert not selected["events"]
        shop.handle("nahi")
    elif case["rupees"]:
        assert parsed.amount == int(case["rupees"])
    if case["intent"] == "stock.receive":
        assert parsed.extra["qty"] == 10
        assert parsed.extra["unit"] == "kg"
        result = shop.handle(command, source="stt", language=case["locale"])
        assert result["status"] == "asked" and not result["events"]
        card = result["card"]
        assert (card["type"], card["item"], card["qty"], card["unit"]) == ("stock.confirm", "Chawal", 10, "kg")
        shop.handle("nahi")


@pytest.mark.parametrize(("utterance", "language", "intent"), [
    ("रमेशला ₹200 उधार लिहा", None, "credit_amount"),
    ("रमेशने ₹200 भरले", "mr-IN", "record_payment"),
    ("रमेशचा किती शिल्लक", "mr-IN", "balance_query"),
    ("रमेशची किती शिल्लक", "mr-IN", "balance_query"),
    ("रमेशचे किती शिल्लक", "mr-IN", "balance_query"),
])
def test_marathi_customer_endings(utterance, language, intent, recognition_shop):
    shop, matcher = recognition_shop
    parsed = shop.parse_command(utterance, matcher, language)
    assert parsed.intent == intent
    assert [matcher.customers[cid]["name"] for cid in parsed.customer.ids] == ["Ramesh Kumar"]
    if "₹" in utterance:
        assert parsed.amount == 200


def test_money_and_drawer_corrections_are_scoped(recognition_shop):
    shop, matcher = recognition_shop
    assert rewrite("उधर देखो") == "उधर देखो"
    assert rewrite("गले में दर्द है") == "गले में दर्द है"
    assert rewrite("आईएस स्कूल") == "आईएस स्कूल"
    for utterance in ("गले में 4200 है", "Gale mein 4200 hai"):
        parsed = shop.parse_command(utterance, matcher)
        assert parsed.intent == "galla.count"
        assert parsed.extra["amount_paise"] == 420000


@pytest.mark.parametrize(("answer", "expected"), [("dedh sau", 15000), ("pehla wala", 1005000)])
def test_merged_repayment_needs_a_selection_then_a_separate_yes(answer, expected):
    db = Database(":memory:")
    with closing(db.conn):
        shop = Shop(db)
        sita = next(customer for customer in shop.customers() if customer["name"] == "Sita Devi")
        opening_balance = shop.balance(sita["id"])
        choices = shop.handle("Sita ne 10050 diye", source="stt")
        assert choices["state"]["pending"]["kind"] == "amount_choice"
        assert len(choices["actions"]) == 2
        selected = shop.handle(answer)
        assert selected["state"]["pending"]["kind"] == "confirm"
        assert shop.balance(sita["id"]) == opening_balance
        if expected >= 1000000:
            assert "hazaar" in selected["reply"]["text"]
        saved = shop.handle("haan")
        assert any(event["type"] == "payment_recorded" and event["amount_paise"] == expected
                   for event in saved["events"])
        assert shop.balance(sita["id"]) == opening_balance - expected


def test_explicit_grouped_repayment_still_gets_the_high_amount_readback(recognition_shop):
    shop, _ = recognition_shop
    result = shop.handle("Sita ne 10,050 rupaye diye")
    assert result["state"]["pending"]["kind"] == "confirm"
    assert "hazaar" in result["reply"]["text"]
    assert "ya ₹150" not in result["reply"]["text"]
    shop.handle("nahi")
