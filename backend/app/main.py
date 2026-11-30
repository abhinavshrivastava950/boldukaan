"""BolDukaan web app: the JSON API and the counter screen.

Run locally:   uvicorn app.main:app --app-dir backend --port 8000
With Docker:   docker compose up   (then open http://localhost:8000)
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import visitor_demos
from .api import router
from .api_context import AppShop, bind_feature_shop, get_shop
from .db import Database
from .engine import Shop
from .features import FEATURES
from .lang.langs import LANGUAGES
from .features.online import public_router
from .services import InvalidRecord, MissingRecord

FRONTEND = Path(os.environ.get("BOLDUKAAN_FRONTEND", Path(__file__).resolve().parents[2] / "frontend"))


def _configured_public_origin(value: str) -> str:
    if not value.strip():
        return ""
    try:
        parts = urlsplit(value)
        if (parts.scheme in {"http", "https"} and parts.hostname and parts.username is None
                and parts.path in {"", "/"} and not any(ch in value for ch in "?#\\")
                and not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value)
                and parts.port != 0):
            return f"{parts.scheme}://{parts.netloc}"
    except ValueError:
        pass
    raise ValueError("PUBLIC_ORIGIN must be an HTTP(S) origin without credentials, a path, query or fragment")


app = FastAPI(title="BolDukaan", version="0.1.0", docs_url="/api/docs", redoc_url=None)
# Fail fast on a bad PUBLIC_ORIGIN; share links read it in features/online.py.
_configured_public_origin(os.environ.get("PUBLIC_ORIGIN", ""))
shop = Shop(Database())
shop.refresh_demo_day()
app.state.db = shop.db
app.state.shop = AppShop(shop)
app.state.visitor_demos = os.environ.get("BOLDUKAAN_VISITOR_DEMOS") == "1"
if app.state.visitor_demos:
    with shop.db.lock, shop.db.transaction():
        visitor_demos.expire(shop.db, int(time.time()))
SelectedShop = Annotated[Shop, Depends(get_shop)]


class Command(BaseModel):
    text: str = Field(..., max_length=500)
    source: Literal["voice", "text", "chip", "button", "flow", "share", "stt", "offline", "link"] = "text"
    language: str | None = Field(None, max_length=35)
    id: str | None = Field(None, max_length=64, description="optional request id; a retry with the same id is not applied twice")
    pending_id: str | None = Field(None, max_length=64)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


app.post("/api/visitor", status_code=204)(visitor_demos.start)


@app.get("/api/config")
def config(selected: SelectedShop) -> dict:
    with selected.db.lock:
        return {**selected.config(), "languages": LANGUAGES}


@app.get("/api/state")
def state(selected: SelectedShop) -> dict:
    with selected.db.lock:
        return selected.state()


@app.post("/api/command")
def command(cmd: Command, selected: SelectedShop) -> dict:
    return selected.handle(cmd.text, cmd.source, cmd.id, cmd.language, pending_id=cmd.pending_id)


app.include_router(router)


@app.exception_handler(InvalidRecord)
async def invalid_record(request, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(MissingRecord)
async def missing_record(request, exc):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.middleware("http")
async def fresh_screen_files(request, call_next):
    """Revalidate screen files so the browser picks up updates; API replies are never cached."""
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    else:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(Exception)
async def on_error(request, exc):  # never show a stack trace to the shopkeeper
    return JSONResponse(status_code=500, content={"ok": False, "error": "Kuch gadbad ho gayi. Phir se koshish kariye."})


@app.get("/", include_in_schema=False)
def index():
    page = FRONTEND / "index.html"
    if not page.exists():
        return JSONResponse({"ok": True, "message": "BolDukaan API is running; the screen files are missing."})
    return FileResponse(page, headers={"Cache-Control": "no-cache"})


for feature in FEATURES:
    if feature.router is not None:
        app.include_router(feature.router, prefix=f"/api/{feature.name}", dependencies=[Depends(bind_feature_shop)])

app.include_router(public_router)


if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
