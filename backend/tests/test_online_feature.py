from html import unescape
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException, Request

from app.db import Database, iso, now
from app.engine import Shop
from app.features.online import _catalog_api, _customer_page, _order, _share_khata, _shop_qr, _storefront
from app.main import _configured_public_origin, app


@pytest.fixture
def online(monkeypatch):
    shop = Shop(Database(":memory:"))
    monkeypatch.setattr(app.state, "shop", shop)
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://dukaan.example/")
    yield shop, Request({"type": "http", "app": app, "headers": [(b"host", b"ignored.example")]})


def test_catalog_and_whatsapp_order_are_live_and_shop_scoped(online):
    shop, request = online
    db = shop.db
    product = next(row for row in shop.products() if row["stock"] > 0)
    db.run("INSERT INTO shops (id, name, owner, slug, created_at) VALUES (2, 'Second Shop', 'Demo', 'second', ?)",
           (iso(now()),))
    other = db.run("INSERT INTO products (shop_id, name, name_hi, unit, stock, price_paise)"
                   " VALUES (2, 'Second Shop Test Item', 'टेस्ट', 'kg', 5, 100)")
    shared = shop.handle("dukaan ka link do")
    card = shared["card"]
    assert card["url"] == "https://dukaan.example/dukaan/demo"
    assert card["qr"].startswith("data:image/svg+xml")
    assert card["url"] in parse_qs(urlsplit(card["share_url"]).query)["text"][0]
    demo = _storefront(request, "demo").body.decode()
    assert 'href="/styles.css"' in demo and 'action="/dukaan/demo/order"' in demo
    assert product["name"] in demo and "Demo QR" in demo and "Second Shop Test Item" not in demo
    assert "upi://" not in demo
    assert "Ramesh Kumar" not in demo
    assert "Second Shop Test Item" in _storefront(request, "second").body.decode()
    order = _order(request, "demo", [product["id"], other]).headers["location"]
    text = parse_qs(urlsplit(order).query)["text"][0]
    assert product["name"] in text and "Second Shop Test Item" not in text
    db.run("UPDATE products SET stock = 0 WHERE shop_id = 1 AND id = ?", (product["id"],))
    assert str(product["id"]) not in {item["id"] for item in _catalog_api(request)["providers"][0]["items"]}
    assert _order(request, "demo", [product["id"]]).headers["location"].endswith("/dukaan/demo")


def test_reminder_capability_has_one_customer_and_exact_current_due(online):
    shop, request = online
    shop.handle("मेरी यूपीआई आईडी example-store@upi है")
    shop.handle("haan")
    customer = next(row for row in shop.customers() if row["name"] == "Ramesh Kumar")
    cid = customer["id"]
    reply = shop.handle("Ramesh ko reminder bhej do")
    text = parse_qs(urlsplit(reply["link"]["url"]).query)["text"][0]
    token = shop.customer(cid)["public_token"]
    assert len(token) >= 40 and f"https://dukaan.example/khata/{token}" in text
    assert shop.handle("Ramesh ko reminder bhej do")["link"] == reply["link"]
    page = _customer_page(request, token)
    assert page.headers["cache-control"] == "private, no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    html = page.body.decode()
    assert "Ramesh Kumar ka khata" in html and "Sunil" not in html
    uri = unescape(re.search(r'href="(upi:[^"]+)"', html)[1])
    rupees, paise = divmod(shop.balance(cid), 100)
    assert parse_qs(urlsplit(uri).query)["am"] == [f"{rupees}.{paise:02d}"]
    assert f"am={rupees}.{paise:02d}" in text
    with pytest.raises(HTTPException) as invalid:
        _customer_page(request, token[:-1] + ("a" if token.endswith("b") else "b"))
    assert invalid.value.status_code == 404


def test_customer_statement_reflects_payment_and_undo(online):
    shop, request = online
    shop.handle("Ramesh ko reminder bhej do")
    customer = next(row for row in shop.customers() if row["name"] == "Ramesh Kumar")
    token = customer["public_token"]
    due = shop.balance(customer["id"])
    shop.handle("Ramesh Kumar ne 150 UPI kiye")
    shop.handle("haan")
    assert shop.balance(customer["id"]) == due - 15000
    shop.handle("galat ho gaya")
    assert shop.balance(customer["id"]) == due
    assert "Sudhaar" in _customer_page(request, token).body.decode()


def test_online_view_creates_only_the_selected_customers_link(online):
    shop, request = online
    state = shop.state()["features"]["online"]
    customer = state["customers"][0]
    assert customer.keys() == {"id", "name"}
    assert shop.customer(customer["id"])["public_token"] is None
    result = _share_khata(request, customer["id"])
    assert _share_khata(request, customer["id"]) == result
    assert result["url"] in parse_qs(urlsplit(result["share_url"]).query)["text"][0]
    token = shop.customer(customer["id"])["public_token"]
    assert customer["name"] in _customer_page(request, token).body.decode()
    assert not any(row["public_token"] for row in shop.customers() if row["id"] != customer["id"])
    assert _shop_qr(request).media_type == "image/svg+xml"
    with pytest.raises(HTTPException) as missing:
        _share_khata(request, 2**63)
    assert missing.value.status_code == 404


@pytest.mark.parametrize("value", ["//example.com", "https://user@example.com", "https://example.com/path",
                                   "https://example.com?query", "https://example.com#fragment",
                                   "https://example.com:bad", "https://example.com\\other"])
def test_public_origin_rejects_non_origin_values(value):
    with pytest.raises(ValueError, match="PUBLIC_ORIGIN"):
        _configured_public_origin(value)


def test_public_links_ignore_host_and_fall_back_to_relative_paths(online, monkeypatch):
    shop, request = online
    assert shop.handle("दुकान का लिंक दो।")["card"]["url"] == "https://dukaan.example/dukaan/demo"
    assert shop.handle("दुकान का लिंक दो", source="voice", language="hi-IN")["intent"] == "online.share"
    assert shop.handle("दुकान का लि\u200bंक दो", source="voice", language="hi-IN")["intent"] == "online.share"
    monkeypatch.delenv("PUBLIC_ORIGIN")
    result = shop.handle("दुकान ऑनलाइन करो")
    assert result["card"]["url"] == "/dukaan/demo"
    customer = shop.customers()[0]
    shared = _share_khata(request, customer["id"])
    assert shared["url"].startswith("/khata/") and "ignored.example" not in shared["share_url"]
    assert "upi://" not in _customer_page(request, shop.customer(customer["id"])["public_token"]).body.decode()
