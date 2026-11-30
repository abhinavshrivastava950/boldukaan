import asyncio
from datetime import datetime
import json
from pathlib import Path

from starlette.requests import Request

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features.upi import _receive_statement, parse_statement_csv
from app.main import app


def test_merchant_bank_csv_reconciles_in_an_open_close(monkeypatch, set_app_shop):
    at = datetime(2026, 11, 30, 20, tzinfo=IST)
    monkeypatch.setattr(features, "now", lambda: at)
    shop = Shop(Database(":memory:"))
    set_app_shop(shop)
    received = shop.handle("You received INR 150.25 on 30/11/2026. UPI Ref 610000000101", "share")
    assert received["status"] == "done"
    close = shop.handle("close today")
    before = close["state"]["features"]["galla"]["close_today"]["draft"]
    assert before is not None
    input_csv = (Path(__file__).parent / "fixtures/merchant_bank_upi.csv").read_text(encoding="utf-8")
    entries = parse_statement_csv(input_csv)
    assert [(row.reference, row.amount_paise) for row in entries] == [("610000000101", 15025), ("610000000104", 8000)]
    assert entries[0].timestamp.isoformat() == "2026-11-30T00:00:00+05:30"

    async def receive():
        return {"type": "http.request", "body": json.dumps({"csv": input_csv}).encode()}

    request = Request({"type": "http", "app": app, "headers": [(b"content-type", b"application/json")]}, receive)
    report = asyncio.run(_receive_statement(request, "merchant-demo"))
    assert [row["statement"]["reference"] for row in report["matched"]] == ["610000000101"]
    assert [row["reference"] for row in report["statement_only"]] == ["610000000104"]
    reply = shop.handle("UPI milao")
    resumed = reply["state"]["features"]["galla"]["close_today"]["draft"]
    assert resumed["id"] == before["id"]
    assert {row["reference"]: bool(row["statement_match"]) for row in resumed["evidence"]["receipts"]} == {
        "610000000101": True, "610000000104": False,
    }
    assert reply["state"]["features"]["upi"]["today"]["received_paise"] == 23025
    assert reply["state"]["features"]["upi"]["inbox"][0]["statement_match"] is True
    statement_id = report["statement_only"][0]["receipt_id"]
    assert shop.handle(f"UPI classify {statement_id} sale")["status"] == "asked"
    classified = shop.handle("haan")["state"]["features"]["galla"]["close_today"]["draft"]
    assert classified["id"] == before["id"]
    assert next(row for row in classified["evidence"]["receipts"] if row["receipt_id"] == statement_id)["sale_paise"] == 8000
