"""BolDukaan web app: the JSON API and the counter screen.

Run locally:   uvicorn app.main:app --app-dir backend --port 8000
With Docker:   docker compose up   (then open http://localhost:8000)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import Database
from .engine import Shop
from .features import FEATURES
from .lang.langs import LANGUAGES
from .features.online import public_origin, public_router

FRONTEND = Path(os.environ.get("BOLDUKAAN_FRONTEND", Path(__file__).resolve().parents[2] / "frontend"))

app = FastAPI(title="BolDukaan", version="0.1.0", docs_url="/api/docs", redoc_url=None)
shop = Shop(Database())
app.state.shop = shop


class Command(BaseModel):
    text: str = Field(..., max_length=500)
    source: Literal["voice", "text", "chip", "button", "flow", "share", "stt", "offline"] = "text"
    language: str | None = Field(None, max_length=35)
    id: str | None = Field(None, max_length=64, description="optional request id; a retry with the same id is not applied twice")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/config")
def config() -> dict:
    return {**shop.config(), "languages": LANGUAGES}


@app.get("/api/state")
def state() -> dict:
    with shop.db.lock:
        return shop.state()


@app.post("/api/command")
def command(cmd: Command) -> dict:
    return shop.handle(cmd.text, cmd.source, cmd.id, cmd.language)


@app.post("/api/reset")
def reset() -> dict:
    shop.reset()
    with shop.db.lock:
        return shop.state()


@app.get("/api/customers/{cid}")
def customer(cid: int) -> dict:
    with shop.db.lock:
        detail = shop.customer_detail(cid)
    if detail is None:
        raise HTTPException(404, "customer not found")
    return detail


@app.middleware("http")
async def fresh_screen_files(request, call_next):
    """Always revalidate the screen files, so an update is never hidden by a browser cache."""
    origin = public_origin.set(str(request.base_url).rstrip("/"))
    try:
        response = await call_next(request)
    finally:
        public_origin.reset(origin)
    if not request.url.path.startswith("/api/"):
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
        app.include_router(feature.router, prefix=f"/api/{feature.name}")

app.include_router(public_router)


if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
