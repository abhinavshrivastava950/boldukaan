"""Shop selection metadata and owner PINs."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata

from ..db import Database, iso, now
from . import InvalidRecord, MissingRecord

PIN_ITERATIONS = 600_000


def all_shops(db: Database) -> list[dict]:
    return [dict(row, pin_set=bool(row["pin_set"])) for row in db.q(
        "SELECT id, name, owner, slug, language, is_demo, pin_hash IS NOT NULL AS pin_set FROM shops ORDER BY id")]


def create(db: Database, name: str, owner: str) -> int:
    name, owner = name.strip(), owner.strip()
    if not name or not owner or len(name) > 100 or len(owner) > 100:
        raise InvalidRecord("shop and owner names are required")
    roman = unicodedata.normalize("NFKD", name).encode("ascii", errors="ignore").decode().lower()
    base_slug = re.sub(r"[^a-z0-9]+", "-", roman).strip("-")[:80] or "shop"
    slug, suffix = base_slug, 1
    while db.one("SELECT id FROM shops WHERE slug = ?", (slug,)):
        suffix += 1
        slug = f"{base_slug}-{suffix}"
    return db.run("INSERT INTO shops (name, owner, slug, created_at) VALUES (?, ?, ?, ?)",
                  (name, owner, slug, iso(now())))


def pin_hash(db: Database, shop_id: int) -> str | None:
    row = db.one("SELECT pin_hash FROM shops WHERE id = ?", (shop_id,))
    if row is None:
        raise MissingRecord("shop not found")
    return row["pin_hash"]


def set_pin(db: Database, shop_id: int, pin: str | None) -> str | None:
    stored = None
    if pin:
        if not re.fullmatch(r"[0-9]{4,8}", pin):
            raise InvalidRecord("PIN must contain four to eight digits")
        salt = secrets.token_bytes(16)
        digest = _digest(pin, salt)
        stored = f"pbkdf2_sha256${PIN_ITERATIONS}${salt.hex()}${digest.hex()}"
    db.run("UPDATE shops SET pin_hash = ? WHERE id = ?", (stored, shop_id))
    return stored


def verify_pin(pin: str, stored: str) -> bool:
    if not re.fullmatch(r"[0-9]{4,8}", pin):
        return False
    algorithm, iterations, salt, digest = stored.split("$")
    if algorithm != "pbkdf2_sha256":
        return False
    return hmac.compare_digest(_digest(pin, bytes.fromhex(salt), int(iterations)), bytes.fromhex(digest))


def _digest(pin: str, salt: bytes, iterations: int = PIN_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, iterations)
