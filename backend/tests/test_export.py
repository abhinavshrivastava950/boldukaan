import asyncio
import csv
from datetime import datetime
from io import StringIO

import pytest
from fastapi import FastAPI

from app.api_context import get_shop
from app.db import Database, IST, iso
from app.engine import Shop
from app.features.close_today import append_close
from app.features.export import download, router
from app.services import credit, shops


@pytest.fixture
def accounts():
    db = Database(":memory:")
    primary = Shop(db, shops.create(db, "Export primary", "Test owner"))
    secondary = Shop(db, shops.create(db, "Export secondary", "Test owner"))
    for shop, name, suffix in ((primary, "मीरा", "5001"), (secondary, "OTHER-SHOP", "5002")):
        customer = credit.add_customer(shop.ctx, name, name)
        credit.record(shop.ctx, customer, "credit", 20001, "opening balance", at=datetime.fromisoformat("2026-01-02T19:00:00Z"))
        credit.record(shop.ctx, customer, "payment", 150, "=dangerous()", pay_mode="cash")
        bill = db.run("INSERT INTO bills (shop_id, status, total_paise, created_at) VALUES (?, 'closed', 1540, ?)",
                      (shop.shop_id, iso(shop.ctx.now())))
        db.run("INSERT INTO bill_payments (shop_id, bill_id, mode, amount_paise) VALUES (?, ?, 'cash', 1540)",
               (shop.shop_id, bill))
        shop.handle(f"You received Rs 151.02. UPI Ref EXPORT{suffix}")
        shop.handle(f"EXPORT{suffix} aaj ki sale")
        shop.handle("haan")
        at = datetime(2026, 1, 4, 19, tzinfo=IST)
        saved = append_close(db, shop.shop_id, at, "2026-01-04", "close", {"estimated_paid_sales_paise": 124000})
        append_close(db, shop.shop_id, at, "2026-01-04", "correction", {"estimated_paid_sales_paise": 125000}, previous=saved)
        append_close(db, shop.shop_id, at, "2026-01-05", "draft", {})
    return primary


def _rows(shop, kind):
    response = download(kind, shop)
    assert response.body.startswith(b"\xef\xbb\xbf")
    assert response.headers["content-disposition"] == f'attachment; filename="boldukaan-{kind}.csv"'
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert "OTHER-SHOP" not in response.body.decode("utf-8-sig")
    return list(csv.DictReader(StringIO(response.body.decode("utf-8-sig"))))


def test_accountant_exports_use_ist_exact_rupees_and_shop_scope(accounts):
    [customer] = _rows(accounts, "khata")
    assert (customer["name_hi"], customer["balance_inr"]) == ("मीरा", "198.51")
    advance, payment = _rows(accounts, "ledger")
    assert advance["created_at_ist"] == "2026-01-03T00:30:00+05:30"
    assert payment["note"] == "'=dangerous()" and payment["change_inr"] == "-1.50"
    bill, sale = _rows(accounts, "sales")
    assert (bill["cash_inr"], sale["upi_inr"], sale["reference"]) == ("15.40", "151.02", "EXPORT5001")
    [receipt] = _rows(accounts, "upi")
    assert (receipt["amount_inr"], receipt["sale_inr"], receipt["reference"]) == ("151.02", "151.02", "EXPORT5001")
    [close] = _rows(accounts, "closes")
    assert (close["business_date_ist"], close["version"], close["estimated_paid_sales_inr"]) == ("2026-01-04", "correction", "1250.00")


@pytest.mark.parametrize("phrase", ["hisaab ki file do", "export karo", "accountant ko bhejna hai", "हिसाब की फ़ाइल दो"])
def test_voice_export_returns_five_downloads(accounts, phrase):
    result = accounts.handle(phrase, "voice")
    assert result["intent"] == "export.open"
    assert [link["url"] for link in result["card"]["links"]] == [f"/api/export/{kind}.csv" for kind in
                                                               ("khata", "ledger", "sales", "upi", "closes")]


def test_export_routes_and_voice_require_unlocked_khata(accounts):
    locked = Shop(accounts.db, accounts.shop_id, khata_unlocked=False)
    assert not locked.handle("export karo", "voice").get("card")
    app = FastAPI()
    app.include_router(router, prefix="/api/export")

    async def status(path):
        messages = []

        async def receive():
            return {"type": "http.request", "body": b""}

        async def send(message):
            messages.append(message)

        await app({"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b""}, receive, send)
        return messages[0]["status"]

    kinds = ("khata", "ledger", "sales", "upi", "closes")
    for shop, expected in ((accounts, 200), (locked, 423)):
        app.dependency_overrides[get_shop] = lambda: shop
        assert [asyncio.run(status(f"/api/export/{kind}.csv")) for kind in kinds] == [expected] * len(kinds)
    app.dependency_overrides[get_shop] = lambda: accounts
    assert asyncio.run(status("/api/export/shops.csv")) == 422
