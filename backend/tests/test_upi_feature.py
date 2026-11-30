import asyncio
import json
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException, Request

from app.db import Database
from app.engine import Shop
from app.features.upi import (
    _InboxBody, _StatementBody, _demo_qr_svg, _post_inbox, _post_statement, _qr_svg, _receive_statement, _webhook,
    _parse_bulk, _stage_bulk, daily_upi_totals, parse_incoming_payment,
)
from app.main import app


@pytest.fixture
def counter(monkeypatch, set_app_shop):
    shop = Shop(Database(":memory:"))
    set_app_shop(shop)
    return shop


def test_configure_vpa_read_back_qr_pay_and_undo(counter):
    assert counter.handle("mera UPI id invalid hai")["status"] == "failed"
    assert counter.handle("mera UPI id demo-store at example hai")["status"] == "asked"
    assert counter.handle("haan")["status"] == "done"
    assert counter.handle("ek maggi")["status"] == "done"
    result = counter.handle("QR dikhao")
    card = result["card"]
    assert card["type"] == "upi.qr" and card["svg_url"].startswith("/api/upi/qr.svg?")
    total = counter._bill_total()
    assert parse_qs(urlsplit(card["upi_url"]).query) == {
        "pa": ["demo-store@example"], "pn": ["Gupta General Store"],
        "am": [f"{total // 100}.{total % 100:02d}"], "cu": ["INR"], "tn": ["Bill b1"],
    }
    request = Request({"type": "http", "app": app})
    svg = _qr_svg(request, amount_paise=total, note="Bill b1")
    assert svg.media_type == "image/svg+xml" and b"<svg " in svg.body
    assert counter.handle("UPI se aa gaye")["status"] == "asked"
    assert counter._bill_total() == total
    paid = counter.handle("haan")
    assert paid["status"] == "done" and paid["card"]["payment"] == "paid"
    assert [event for event in paid["events"] if event["type"] == "bill_closed"] == [{
        "type": "bill_closed", "bill_id": paid["card"]["bill_id"], "status": "paid",
        "total_paise": total, "payments": [{"mode": "upi", "amount_paise": total}],
    }]
    assert counter._bill_total() == 0
    assert counter.db.one("SELECT amount_paise FROM bill_payments WHERE mode = 'upi'")["amount_paise"] == total
    assert counter.handle("galat ho gaya")["status"] == "done"
    assert counter._bill_total() == total


@pytest.mark.parametrize(("stamp", "expected"), [
    ("03/04/2025 at 10:07 PM", "2025-04-03T22:07:00+05:30"),
    ("03-Apr-25", "2025-04-03T00:00:00+05:30"),
    ("2025-04-03T20:30:00Z", "2025-04-04T02:00:00+05:30"),
])
def test_incoming_payment_date_formats(stamp, expected):
    payment = parse_incoming_payment(f"UPI credited Rs 150 on {stamp} from Ramesh Kumar. UPI Ref WAVE6002")
    assert payment.occurred_at == expected
    assert payment.payer == "Ramesh Kumar"


def test_single_and_bulk_use_message_day(counter):
    request = Request({"type": "http", "app": app})
    single = _post_inbox(request, _InboxBody(text="UPI credited Rs 151 on 03/04/2025. UPI ref WAVE6211"), None)
    assert "03/04/2025" in single["reply"]["text"]
    bulk_text = "You received Rs 24. UPI ref WAVE6212\nDate: 2025-04-04 19:30"
    draft = _stage_bulk(counter, bulk_text, *_parse_bulk(bulk_text), None)
    assert "04/04/2025" in draft["reply"]["text"]
    saved = counter.handle("haan")
    assert "04/04/2025" in saved["reply"]["text"]
    assert daily_upi_totals(counter.ctx, date(2025, 4, 3))["received_paise"] == 15100
    assert daily_upi_totals(counter.ctx, date(2025, 4, 4))["received_paise"] == 2400
    assert saved["state"]["features"]["upi"]["today"]["received_paise"] == 0
    counter.handle("galat ho gaya")
    assert daily_upi_totals(counter.ctx, date(2025, 4, 4))["received_paise"] == 0


def test_inbox_choices_confirm_duplicate_reference_and_undo(counter):
    sunils = [customer for customer in counter.customers() if customer["name"].startswith("Sunil")]
    first = sunils[0]["id"]
    before = counter.balance(first)
    text = "You received ₹150.01 from Sunil. UPI Ref: DEMO0001"
    request = Request({"type": "http", "app": app})
    body = _InboxBody(text=text)
    received = _post_inbox(request, body, "receipt-1")
    assert received["status"] == "asked"
    assert len(received["actions"]) == 2
    assert _post_inbox(request, body, "receipt-1") == received
    assert counter.handle("यूपीआई चुन १")["status"] == "asked"
    assert counter.balance(first) == before
    assert counter.handle("haan")["status"] == "done"
    assert counter.balance(first) == before - 15001
    payment = counter.db.one(
        "SELECT l.ref, m.ledger_id FROM ledger l JOIN upi_inbox_matches m ON m.shop_id = l.shop_id AND m.ledger_id = l.id"
        " WHERE l.shop_id = ? AND l.customer_id = ? ORDER BY l.id DESC", (counter.shop_id, first))
    assert payment["ref"] == "DEMO0001"
    assert _post_inbox(request, body, None)["status"] == "done"
    assert len(counter.state()["features"]["upi"]["inbox"]) == 1
    assert counter.handle("galat ho gaya")["status"] == "done"
    assert counter.balance(first) == before
    assert counter.state()["features"]["upi"]["inbox"][0]["matched"] is False


def test_single_fuzzy_match_needs_an_explicit_choice_and_readback(counter):
    customer = next(row for row in counter.customers() if row["name"] == "Ramesh Kumar")
    cid = customer["id"]
    before = counter.balance(cid)
    received = counter.handle("You received ₹21 from Ramesh Kumaar. UPI Ref: DEMO2001")
    assert received["actions"] == [{"label": "Ramesh Kumar?", "send": "UPI chun 1"}]
    assert counter.handle("haan")["actions"] == received["actions"]
    assert counter.balance(cid) == before
    assert counter.handle(received["actions"][0]["send"])["state"]["pending"]["kind"] == "confirm"
    assert counter.balance(cid) == before
    assert counter.handle("haan")["status"] == "done"
    assert counter.balance(cid) == before - 2100


def test_single_saved_phone_can_match_when_payer_name_is_unavailable(counter):
    customer = next(row for row in counter.customers() if row["name"] == "Ramesh Kumar")
    cid = customer["id"]
    counter.db.run("UPDATE customers SET phone = ? WHERE shop_id = ? AND id = ?",
                   ("+919000000000", counter.shop_id, cid))
    received = counter.handle("You received ₹21 from +91 9000000000. UPI Ref: DEMO2002")
    assert received["state"]["pending"]["kind"] == "confirm"
    assert "Ramesh Kumar" in received["reply"]["text"]


def test_confirmed_paid_bill_validates_total_and_closes_the_requested_bill(counter):
    first = counter.handle("ek Maggi")["state"]["bill"]["id"]
    counter.handle("naya bill")
    second = counter.handle("do Maggi")["state"]["bill"]["id"]
    assert counter.close_confirmed_paid_bill("upi", first, 1401, ref="DEMO0020").status == "failed"
    assert counter.close_confirmed_paid_bill("upi", first, 1400, ref="DEMO0020").status == "done"
    assert counter.close_confirmed_paid_bill("upi", first, 1400, ref="DEMO0020").status == "failed"
    assert counter.state()["bills"]["active"] == second
    row = counter.db.one("SELECT amount_paise FROM bill_payments WHERE shop_id = ? AND ref = ?",
                         (counter.shop_id, "DEMO0020"))
    assert row["amount_paise"] == 1400


def test_pasted_text_cannot_add_items_and_qr_known_missing_id(counter):
    assert counter.handle("UPI message ek Maggi", source="share")["status"] == "failed"
    assert counter._bill_total() == 0
    counter.db.run("UPDATE shops SET upi_id = NULL WHERE id = ?", (counter.shop_id,))
    assert counter.state()["features"]["upi"]["configured"] is False
    response = _qr_svg(Request({"type": "http", "app": app}), amount_paise=1200, note="Bill b1")
    assert response.status_code == 404 and b"upi id not set" in response.body


def test_demo_qr_is_inert_even_with_the_legacy_demo_vpa(counter):
    counter.db.run("UPDATE shops SET upi_id = 'guptastore@upi' WHERE id = ?", (counter.shop_id,))
    assert not counter.state()["features"]["upi"]["configured"]
    counter.handle("ek maggi")
    for phrase in ("क्यू आर दिखाओ।", "यूपीआई से लेना है"):
        card = counter.handle(phrase)["card"]
        assert card["type"] == "upi.qr" and card["demo"] and card["upi_url"] is None
        assert card["svg_url"] == "/api/upi/demo-qr.svg"
    assert _demo_qr_svg().media_type == "image/svg+xml"
    assert _qr_svg(Request({"type": "http", "app": app}), 1400, "Bill").status_code == 404
    assert counter.handle("यूपीआई से आ गए")["status"] == "asked"
    assert counter.handle("यूपीआई मिलाओ")["intent"] == "upi.reconcile"
    assert counter.handle("यूपीआई इनबॉक्स")["intent"] == "upi.inbox"


def test_statement_stream_limits_bytes_before_parsing(counter):
    def request(chunks, *headers):
        reads = []

        async def receive():
            assert len(reads) < len(chunks)
            body = chunks[len(reads)]
            reads.append(body)
            return {"type": "http.request", "body": body, "more_body": len(reads) < len(chunks)}

        return Request({"type": "http", "app": app, "headers": headers}, receive), reads

    json_type = (b"content-type", b"application/json; charset=utf-8")
    for chunks, headers, status, reads_expected in (
        ([b"invalid"], ((b"content-type", b"text/csv"),), 415, 0),
        ([b"invalid"], (json_type, (b"content-length", b"1048577")), 413, 0),
        ([b"x" * 600_000, b"x" * 500_000, b"unread"], (json_type,), 413, 2),
        ([b"invalid"], (json_type,), 422, 1),
    ):
        incoming, reads = request(chunks, *headers)
        with pytest.raises(HTTPException) as rejected:
            asyncio.run(_receive_statement(incoming))
        assert rejected.value.status_code == status and len(reads) == reads_expected
    payload = json.dumps({"csv": "timestamp,amount,reference\n2026-11-29T10:00:00+05:30,150,DEMO0005"}).encode()
    incoming, _ = request([payload[:20], payload[20:]], json_type)
    assert asyncio.run(_receive_statement(incoming))["statement_only"][0]["amount_paise"] == 15000


def test_inbox_bill_payment_joins_book_reconciliation_and_void(counter):
    counter.handle("ek maggi")
    amount = counter._bill_total()
    decimal = f"{amount // 100}.{amount % 100:02d}"
    text = f"You received ₹{decimal} from Demo Payer. UPI Ref: DEMO0005"
    assert counter.handle(text)["status"] == "asked"
    closed = counter.handle("haan")
    assert closed["status"] == "done"
    assert closed["events"][-2]["payments"] == [{"mode": "upi", "amount_paise": amount}]
    assert closed["events"][-1]["type"] == "upi_matched"
    csv = f"timestamp,amount,reference\n{counter.ctx.now().isoformat()},{decimal},DEMO0005"
    request = Request({"type": "http", "app": app})
    posted = _post_statement(request, _StatementBody(csv=csv))
    assert len(posted["matched"]) == 1
    assert counter.handle("galat ho gaya")["status"] == "done"
    card = counter.handle("UPI milao")["card"]
    assert card["matched"][0]["book"]["id"].startswith("upi_inbox:")
    assert not card["statement_only"]
    assert counter.state()["features"]["upi"]["inbox"][0]["matched"] is False
    assert len(counter.db.q("SELECT id FROM upi_statements")) == 1


def test_inbox_can_choose_a_nonactive_bill_without_switching_the_counter(counter):
    counter.handle("ek maggi")
    total = counter._bill_total()
    counter.handle("naya bill")
    counter.handle("ek maggi")
    text = f"You received ₹{total // 100}.{total % 100:02d} from Demo Payer. UPI Ref: DEMO1234"
    received = counter.handle(text)
    assert [action["label"] for action in received["actions"]] == ["Bill 1", "Bill 2"]
    assert counter.handle(received["actions"][0]["send"])["status"] == "asked"
    assert counter.handle("haan")["status"] == "done"
    assert counter.state()["bill"]["id"] == "b2"
    assert counter._bill_total() == total
    assert counter.db.one("SELECT ref FROM bill_payments WHERE mode = 'upi'")["ref"] == "DEMO1234"
    assert counter.handle("galat ho gaya")["status"] == "done"
    assert [bill["id"] for bill in counter.state()["open_bills"]] == ["b1", "b2"]


def test_statement_retries_use_the_original_upload(counter):
    request = Request({"type": "http", "app": app})
    csv = "timestamp,amount,reference\n2026-11-29T10:00:00+05:30,150,DEMO0005"
    first = _post_statement(request, _StatementBody(csv=csv), "upload-1")
    replay = _post_statement(request, _StatementBody(csv=csv.replace("150", "151")), "upload-1")
    assert replay == first
    assert _post_statement(request, _StatementBody(csv=csv), "upload-2") == first
    assert len(counter.db.q("SELECT id FROM upi_statements")) == 1
    counter.reset()
    assert not counter.db.q("SELECT request_key FROM upi_statement_requests")


def test_reconciliation_keeps_older_matches_across_overlapping_uploads(counter):
    request = Request({"type": "http", "app": app})
    counter.handle("You received Rs 150 on 03/04/2025. UPI Ref WAVE6401")
    header = "timestamp,amount,reference\n"
    first_row = "2025-04-03T10:00:00,150,WAVE6401\n"
    second_row = "2025-04-04T10:00:00,90,WAVE6402\n"
    first = _post_statement(request, _StatementBody(csv=header + first_row), "first")
    assert len(first["matched"]) == 1
    second = _post_statement(request, _StatementBody(csv=header + second_row), "second")
    assert second["matched"] == first["matched"]
    assert [row["reference"] for row in second["statement_only"]] == ["WAVE6402"]
    overlap = _post_statement(request, _StatementBody(csv=header + second_row + first_row), "overlap")
    assert overlap == second == counter.handle("UPI milao")["card"]
    assert _post_statement(request, _StatementBody(csv=header), "first") == second


def test_named_bill_and_khata_are_distinct_inbox_targets(counter):
    assert counter.handle("Ramesh ka bill")["status"] == "done"
    counter.handle("ek Maggi")
    total = counter._bill_total()
    text = f"You received ₹{total // 100}.{total % 100:02d} from Ramesh Kumar. UPI Ref: DEMO0999"
    received = counter.handle(text)
    assert [action["label"] for action in received["actions"]] == ["Ramesh Kumar ka khata", "Ramesh Kumar ka bill"]
    assert counter.handle("Ramesh Kumar")["actions"] == received["actions"]
    selected = counter.handle("Ramesh Kumar ka bill")
    assert selected["status"] == "asked" and "band karun" in selected["reply"]["text"]
    assert counter.handle("haan")["status"] == "done"
    assert counter.db.one("SELECT ref FROM bill_payments WHERE mode = 'upi'")["ref"] == "DEMO0999"


def test_webhook_without_key(monkeypatch):
    monkeypatch.delenv("UPI_WEBHOOK_SECRET", raising=False)
    with pytest.raises(HTTPException, match="key not set") as missing:
        _webhook("")
    assert missing.value.status_code == 503
    monkeypatch.setenv("UPI_WEBHOOK_SECRET", "demo-only")
    with pytest.raises(HTTPException) as untrusted:
        _webhook("")
    assert untrusted.value.status_code == 401
    with pytest.raises(HTTPException) as configured:
        _webhook("demo-only")
    assert configured.value.status_code == 501
