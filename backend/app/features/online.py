"""Offer a live storefront and token-protected customer khata links."""

from __future__ import annotations

from datetime import datetime
from html import escape
import os
import re
from secrets import token_urlsafe
from typing import TYPE_CHECKING
from urllib.parse import quote, urlencode, urlsplit
from unicodedata import normalize

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import Ctx, Feature, Utterance
from .upi import DEMO_QR_TEXT, configured_vpa, qr_image, qr_svg, shop_payment_details, upi_pay_url
from ..fmt import money, qty_label
from ..lang.normalize import canonical
from ..lang.parse import Parse
from ..visitor_demos import can_read_public

if TYPE_CHECKING:
    from ..db import Database
    from ..engine import Reply


public_router = APIRouter(include_in_schema=False)
_api = APIRouter()
_PRIVATE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src data:; frame-ancestors 'none'",
}
_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")


def _public_url(path: str) -> str:
    origin = os.getenv("PUBLIC_ORIGIN", "").strip().rstrip("/")
    try:
        parts = urlsplit(origin)
    except ValueError:
        return path
    if parts.scheme in {"http", "https"} and parts.hostname and not (parts.username or parts.password or parts.path or parts.query or parts.fragment):
        return origin + path
    return path


def _shop_path(slug: str) -> str:
    return "/dukaan/" + quote(slug, safe="")


def _whatsapp(message: str) -> str:
    return "https://wa.me/?" + urlencode({"text": message})


def _customer_url(ctx: Ctx, customer: dict) -> str:
    token = customer["public_token"]
    if not token:
        token = token_urlsafe(32)
        ctx.db.run("UPDATE customers SET public_token = ? WHERE shop_id = ? AND id = ?",
                   (token, ctx.shop_id, customer["id"]))
    return _public_url("/khata/" + quote(token, safe=""))


def _catalog(db: Database, shop_id: int) -> list[dict]:
    return [dict(row) for row in db.q(
        "SELECT id, name, unit, price_paise, stock FROM products"
        " WHERE shop_id = ? AND archived = 0 AND stock > 0 ORDER BY name, id",
        (shop_id,),
    )]


def _storefront_shop(request: Request, db: Database, slug: str) -> dict:
    row = db.one("SELECT id, name, slug, upi_id, upi_name, is_demo, visitor_session FROM shops WHERE slug = ?", (slug,))
    if row is None or not can_read_public(request, row["visitor_session"]):
        raise HTTPException(404, "Dukaan nahi mili")
    return dict(row)


def _pay_url(settings: dict, amount_paise: int | None = None, note: str = "") -> str | None:
    vpa = configured_vpa(settings["upi_id"])
    if not vpa:
        return None
    return upi_pay_url(vpa, settings["upi_name"] or settings["name"], amount_paise, note)


def _page(title: str, body: str, *, private: bool = False) -> HTMLResponse:
    document = f"""<!doctype html>
<html lang="hi-Latn">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} · BolDukaan</title>
  <link rel="stylesheet" href="/styles.css">
  <link rel="stylesheet" href="/css/online.css">
</head>
<body class="public-page"><main>{body}</main></body>
</html>"""
    return HTMLResponse(document, headers=_PRIVATE_HEADERS if private else None)


def _payment_section(uri: str | None, label: str, *, demo: bool = False) -> str:
    if not uri:
        if demo:
            image = escape(qr_image(DEMO_QR_TEXT), quote=True)
            return (f'<section class="public-section public-payment"><h2>Demo QR</h2><p>Isse payment nahi hoti.</p>'
                    f'<img class="public-qr" src="{image}" alt="Sample QR, no payment" width="160" height="160"></section>')
        return ""
    return (f'<section class="public-section public-payment"><h2>{escape(label)}</h2>'
            f'<img class="public-qr" src="{escape(qr_image(uri), quote=True)}" alt="UPI QR" width="160" height="160">'
            f'<a class="public-button" href="{escape(uri, quote=True)}"'
            f' data-say="यूपीआई से भुगतान करें|UPI se pay karein|pay by UPI">{escape(label)}</a></section>')


@public_router.get("/dukaan/{slug}", response_class=HTMLResponse)
def _storefront(request: Request, slug: str):
    db = request.app.state.shop.db
    with db.lock:
        shop = _storefront_shop(request, db, slug)
        catalog = _catalog(db, shop["id"])
    title = shop["name"]
    rows = "".join(
        f'<label class="public-item"><input type="checkbox" name="item" value="{row["id"]}"'
        f' data-say="{escape(row["name"].replace("|", " "), quote=True)} चुनें|select {escape(row["name"].replace("|", " "), quote=True)}">'
        f'<span><strong>{escape(row["name"])}</strong><small>{escape(qty_label(row["stock"], row["unit"]))} stock mein</small></span>'
        f'<span>{money(row["price_paise"])} / {escape(row["unit"])}</span></label>' for row in catalog
    )
    order_url = escape(_shop_path(slug) + "/order", quote=True)
    order = (f'<form action="{order_url}" method="get">{rows}'
             '<button class="public-button" type="submit" data-say="व्हाट्सऐप पर ऑर्डर करें|WhatsApp par order karein|order on WhatsApp">'
             'WhatsApp par order karein</button></form>') if rows else '<p>Abhi order ke liye koi saamaan listed nahi hai. Baad mein phir dekhein.</p>'
    body = (f'<header class="public-heading"><h1>{escape(title)}</h1></header>'
            f'<section class="public-section"><h2>Stock mein</h2>{order}</section>'
            + _payment_section(_pay_url(shop), "UPI se pay karein", demo=bool(shop["is_demo"])))
    return _page(title, body, private=shop["visitor_session"] is not None)


@public_router.get("/dukaan/{slug}/order")
def _order(request: Request, slug: str, item: list[int] = Query(default=[])):
    db = request.app.state.shop.db
    with db.lock:
        shop = _storefront_shop(request, db, slug)
        selected = set(item)
        products = [row for row in _catalog(db, shop["id"]) if row["id"] in selected][:40]
    if not products:
        return RedirectResponse(_shop_path(slug), status_code=303)
    lines = "\n".join(f"- {row['name']} ({money(row['price_paise'])}/{row['unit']})" for row in products)
    message = f"Namaste, {shop['name']} se yeh saamaan chahiye:\n{lines}"
    return RedirectResponse(_whatsapp(message), status_code=303)


@public_router.get("/khata/{token}", response_class=HTMLResponse)
def _customer_page(request: Request, token: str):
    db = request.app.state.shop.db
    with db.lock:
        customer = db.one("SELECT id, shop_id, name FROM customers WHERE public_token = ?", (token,)) if _TOKEN.fullmatch(token) else None
        if customer is None:
            raise HTTPException(404, "Khata nahi mila", headers=_PRIVATE_HEADERS)
        args = (customer["shop_id"], customer["id"])
        settings = dict(db.one("SELECT name, upi_id, upi_name, is_demo, visitor_session FROM shops WHERE id = ?", args[:1]))
        if not can_read_public(request, settings["visitor_session"]):
            raise HTTPException(404, "Khata nahi mila", headers=_PRIVATE_HEADERS)
        ledger = db.q("SELECT created_at, delta_paise, type FROM ledger WHERE shop_id = ? AND customer_id = ? ORDER BY created_at, id", args)
    running = 0
    entries = []
    labels = {"credit": "Udhaar", "payment": "Jama", "reversal": "Sudhaar"}
    for entry in ledger:
        running += entry["delta_paise"]
        day = datetime.fromisoformat(entry["created_at"]).strftime("%d-%m-%Y")
        entries.append(f'<tr><td>{day}</td><td>{labels[entry["type"]]}</td>'
                       f'<td>{money(entry["delta_paise"])}</td><td>{money(running)}</td></tr>')
    title = f"{customer['name']} ka khata"
    balance = f"{money(running)} baaki" if running >= 0 else f"{money(-running)} advance"
    body = (f'<header class="public-heading"><p>{escape(settings["name"])}</p>'
            f'<h1>{escape(title)}</h1><p class="public-balance">{balance}</p></header>')
    if running > 0:
        body += _payment_section(_pay_url(settings, running, "Khata"), f"{money(running)} UPI se pay karein")
    statement = ('<div class="public-table"><table><thead><tr><th>Tarikh</th><th>Hisaab</th><th>Rakam</th><th>Baaki</th>'
                 f'</tr></thead><tbody>{"".join(reversed(entries))}</tbody></table></div>') if entries else '<p>Abhi koi hisaab nahi hai.</p>'
    return _page(title, body + f'<section class="public-section"><h2>Hisaab</h2>{statement}</section>', private=True)


@_api.get("/catalog")
def _catalog_api(request: Request):
    ctx = request.app.state.shop.ctx
    with ctx.db.lock:
        settings = shop_payment_details(ctx)
        products = _catalog(ctx.db, ctx.shop_id)
    items = []
    for row in products:
        rupees, paise = divmod(row["price_paise"], 100)
        items.append({"id": str(row["id"]), "descriptor": {"name": row["name"]},
                      "price": {"currency": "INR", "value": f"{rupees}.{paise:02d}"},
                      "quantity": {"available": {"count": row["stock"], "unit": row["unit"]}}})
    return {"descriptor": {"name": settings["name"]},
            "providers": [{"id": settings["slug"], "descriptor": {"name": settings["name"]}, "items": items}]}


@_api.get("/qr.svg")
def _shop_qr(request: Request):
    ctx = request.app.state.shop.ctx
    with ctx.db.lock:
        shop = shop_payment_details(ctx)
    return qr_svg(_public_url(_shop_path(shop["slug"])))


@_api.post("/khata/{customer_id}/link")
def _share_khata(request: Request, customer_id: int):
    ctx = request.app.state.shop.ctx
    if not 1 <= customer_id <= 2**63 - 1:
        raise HTTPException(404, "Khata nahi mila")
    with ctx.db.lock, ctx.db.transaction():
        customer = ctx.db.one("SELECT id, name, public_token FROM customers WHERE shop_id = ? AND id = ?",
                              (ctx.shop_id, customer_id))
        if customer is None:
            raise HTTPException(404, "Khata nahi mila")
        url = _customer_url(ctx, dict(customer))
        return {"url": url, "share_url": _whatsapp(f"Namaste {customer['name']} ji, yeh aapke khate ka link hai: {url}")}


class OnlineFeature(Feature):
    name = "online"
    router = _api

    def detect(self, u: Utterance) -> Parse | None:
        raw = normalize("NFC", u.text).translate(dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff")))
        spoken = " ".join(raw.casefold().strip(" .!।॥?").split())
        if (canonical(u.text) in {"dukaan online karo", "dukan online karo", "dukaan ka link do", "dukan ka link do"}
                or spoken in {"दुकान ऑनलाइन करो", "दुकान का लिंक दो", "दुकान online करो"}):
            return Parse("online.share", 1, u.text, extra={"strong": True})
        return None

    def handle(self, ctx: Ctx, p: Parse) -> Reply:
        from ..engine import Reply

        shop = shop_payment_details(ctx)
        url = _public_url(_shop_path(shop["slug"]))
        share = _whatsapp(f"{shop['name']} · {url}")
        return Reply("Dukaan ka link taiyaar hai.", "दुकान का लिंक तैयार है।",
                     card={"type": "online.share", "url": url, "qr": qr_image(url), "share_url": share},
                     link={"label": "Dukaan ka link kholein", "url": url})

    def reminder_extras(self, ctx: Ctx, customer: dict, due_paise: int) -> dict:
        links = [{"label": "Aapka khata", "url": _customer_url(ctx, customer)}]
        pay_url = _pay_url(shop_payment_details(ctx), due_paise, "Khata")
        if pay_url:
            links.append({"label": f"UPI se {money(due_paise)}", "url": pay_url})
        return {"links": links}

    def state(self, ctx: Ctx) -> dict:
        return {"url": _public_url(_shop_path(shop_payment_details(ctx)["slug"])),
                "has_items": ctx.db.one("SELECT 1 FROM products WHERE shop_id = ? AND stock > 0 LIMIT 1", (ctx.shop_id,)) is not None,
                "customers": [dict(row) for row in ctx.db.q(
                    "SELECT id, name FROM customers WHERE shop_id = ? ORDER BY name, id", (ctx.shop_id,),
                )]}


FEATURE = OnlineFeature()
