"""Exercise the judge deployment through the real ASGI routes and cookie jar."""

import asyncio
import json
import sqlite3
from http.cookies import SimpleCookie

import pytest
from starlette.datastructures import Headers

from app import visitor_demos
from app.api_context import AppShop, SHOP_COOKIE
from app.db import Database
from app.engine import Shop
from app.main import app
from app.services import credit


class Browser:
    def __init__(self):
        self.cookies = SimpleCookie()

    def request(self, path, method="GET", body=None, headers=()):
        cookie = "; ".join(f"{name}={value.coded_value}" for name, value in self.cookies.items())
        request_headers = [(b"host", b"judge.example"), (b"cookie", cookie.encode())]
        request_headers.extend((name.lower().encode(), value.encode()) for name, value in headers)
        if body is not None:
            request_headers.append((b"content-type", b"application/json"))
        route, _, query = path.partition("?")
        scope = {"type": "http", "method": method, "scheme": "https", "path": route,
                 "headers": request_headers, "query_string": query.encode()}
        messages = []

        async def exercise():
            received = False

            async def receive():
                nonlocal received
                if received:
                    await asyncio.Event().wait()
                received = True
                return {"type": "http.request", "body": b"" if body is None else json.dumps(body).encode()}

            async def send(message):
                messages.append(message)

            await app(scope, receive, send)

        asyncio.run(exercise())
        response_headers = Headers(scope=messages[0])
        for value in response_headers.getlist("set-cookie"):
            self.cookies.load(value)
        content = b"".join(message.get("body", b"") for message in messages[1:])
        payload = json.loads(content) if content and response_headers["content-type"].startswith("application/json") else content
        return messages[0]["status"], response_headers, payload

    def start(self):
        return self.request("/api/visitor", "POST", headers=[(visitor_demos.VISITOR_HEADER, "start")])

    def get(self, path):
        status, _, body = self.request(path)
        assert status == 200, body
        return body

    def say(self, text, request_id):
        status, _, body = self.request("/api/command", "POST", {"text": text, "source": "voice", "id": request_id})
        assert status == 200, body
        return body


@pytest.fixture
def visitor_db(monkeypatch):
    db = Database(":memory:")
    shared = Shop(db)
    for name, value in {"db": db, "shop": AppShop(shared), "visitor_demos": True}.items():
        monkeypatch.setitem(app.state._state, name, value)
    yield db
    db.conn.close()


def test_two_visitors_start_empty_and_keep_independent_bills_and_resets(visitor_db):
    first, second = Browser(), Browser()
    status, headers, _ = first.request("/api/state")
    assert status == 428 and headers[visitor_demos.VISITOR_HEADER] == "required"
    assert first.request("/api/visitor", "POST")[0] == 400
    assert first.request("/api/command", "POST", {"text": "ek Maggi"})[0] == 428
    for browser in (first, second):
        status, headers, _ = browser.start()
        assert status == 204
        cookie = headers["set-cookie"]
        assert "HttpOnly" in cookie and "Secure" in cookie and "Max-Age=86400" in cookie
        state = browser.get("/api/state")
        assert state["shop"]["is_demo"]
        assert state["today"]["bills_count"] == 0 and state["bill"]["items"] == []
        assert browser.get("/api/customers")["customers"] == []
        assert browser.get("/api/products")["products"]
    a = first.get("/api/state")["shop"]["id"]
    b = second.get("/api/state")["shop"]["id"]
    assert a != b and 1 not in (a, b)
    assert "set-cookie" not in first.start()[1]
    assert first.get("/api/state")["shop"]["id"] == a

    for browser in (first, second):
        browser.say("ek Maggi", "add")
        assert browser.say("cash mein bill bana do", "close")["status"] == "asked"
        assert browser.say("haan", "confirm")["state"]["today"]["bills_count"] == 1
    first.say("galat ho gaya", "undo")
    assert first.get("/api/state")["today"]["bills_count"] == 0
    assert second.get("/api/state")["today"]["bills_count"] == 1
    assert first.request("/api/reset", "POST")[2]["today"]["bills_count"] == 0
    assert second.get("/api/state")["today"]["bills_count"] == 1
    assert first.get("/api/state")["shop"]["id"] == a
    assert first.request("/api/reset?mode=no_bills", "POST")[2]["today"]["bills_count"] == 0
    assert first.get("/api/customers")["customers"]
    assert second.get("/api/customers")["customers"] == []
    assert first.request("/api/reset", "POST")[0] == 200
    assert first.get("/api/customers")["customers"] == []


def test_shop_selection_and_links_are_scoped_to_the_visitor(visitor_db):
    first, second = Browser(), Browser()
    first.start()
    second.start()
    a = first.get("/api/state")["shop"]
    b = second.get("/api/state")["shop"]
    assert second.get("/api/shops")["selected_id"] == b["id"]
    assert [shop["id"] for shop in second.get("/api/shops")["shops"]] == [b["id"]]
    assert second.request(f"/api/shops/{a['id']}/select", "POST")[0] == 404
    assert second.request("/api/shops/1/select", "POST")[0] == 404
    assert first.request(f"/api/shops/{a['id']}/select", "POST")[0] == 200
    second.cookies[SHOP_COOKIE] = first.cookies[SHOP_COOKIE].value
    assert second.get("/api/state")["shop"]["id"] == b["id"]

    first_shop = Shop(visitor_db, a["id"])
    with visitor_db.lock, visitor_db.transaction():
        customer_id = credit.add_customer(first_shop.ctx, "First visitor", "First visitor")
    status, _, link = first.request(f"/api/online/khata/{customer_id}/link", "POST")
    assert status == 200
    assert b"First visitor" in first.get(link["url"])
    assert second.request(link["url"])[0] == 404
    assert second.request(f"/api/customers/{customer_id}")[0] == 404
    assert first.request(f"/dukaan/{a['slug']}")[1]["cache-control"] == "private, no-store"
    assert second.request(f"/dukaan/{a['slug']}")[0] == 404
    assert second.request(f"/dukaan/{a['slug']}/order")[0] == 404

    body = {"name": "My shop", "owner": "Owner"}
    headers = [("idempotency-key", "create")]
    real_one = first.request("/api/shops", "POST", body, headers)[2]["shop"]["id"]
    assert first.request("/api/shops", "POST", body, headers)[2]["shop"]["id"] == real_one
    real_two = second.request("/api/shops", "POST", body, headers)[2]["shop"]["id"]
    assert real_one != real_two
    assert first.request("/api/reset", "POST")[0] == 409
    assert first.request(f"/api/shops/{real_two}/select", "POST")[0] == 404


def test_expired_demo_credentials_do_not_reopen_or_reuse_old_shops(visitor_db, monkeypatch):
    timestamp = 1_700_000_000
    monkeypatch.setattr(visitor_demos.time, "time", lambda: timestamp)
    first, recent = Browser(), Browser()
    first.start()
    a = first.get("/api/state")["shop"]
    new_shop = first.request("/api/shops", "POST", {"name": "My shop", "owner": "Owner"},
                             [("idempotency-key", "create")])[2]["shop"]["id"]
    timestamp += 60
    recent.start()
    recent_id = recent.get("/api/state")["shop"]["id"]
    timestamp += visitor_demos.VISITOR_SECONDS - 60
    assert first.request("/api/state")[0] == 428
    assert first.request("/api/reset", "POST")[0] == 428
    assert first.request(f"/dukaan/{a['slug']}")[0] == 404
    first.start()
    assert first.get("/api/state")["shop"]["id"] > max(new_shop, recent_id)
    assert recent.get("/api/state")["shop"]["id"] == recent_id
    for table in ("shops", "products", "rest_requests"):
        column = "id" if table == "shops" else "shop_id"
        assert visitor_db.one(f"SELECT 1 FROM {table} WHERE {column} IN (?, ?)", (a["id"], new_shop)) is None
    assert not visitor_db.q("PRAGMA foreign_key_check")


def test_default_mode_keeps_the_key_free_local_demo(visitor_db, monkeypatch):
    monkeypatch.setitem(app.state._state, "visitor_demos", False)
    browser = Browser()
    assert browser.get("/api/state")["shop"]["id"] == 1
    assert "set-cookie" not in browser.start()[1]
    assert browser.request("/dukaan/demo")[0] == 200


def test_visitor_schema_adds_ownership_without_resetting_existing_shops(tmp_path):
    path = tmp_path / "legacy.sqlite"
    legacy = sqlite3.connect(path)
    legacy.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema_version', '2');
        CREATE TABLE shops (id INTEGER PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE, upi_id TEXT, upi_name TEXT, pin_hash TEXT,
            language TEXT NOT NULL DEFAULT 'hi-IN', is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
        INSERT INTO shops (id, name, owner, slug, created_at) VALUES (12, 'Existing Shop', 'Owner', 'existing', '2026-01-01');
    """)
    legacy.close()
    migrated = Database(path)
    try:
        assert dict(migrated.one("SELECT name, visitor_session FROM shops WHERE id = 12")) == {
            "name": "Existing Shop", "visitor_session": None,
        }
        assert not migrated.q("PRAGMA foreign_key_check")
    finally:
        migrated.conn.close()
