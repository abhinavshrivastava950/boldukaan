"""Shop selection metadata and owner PINs."""

from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
import time
import unicodedata

from ..db import Database, iso, now
from . import InvalidRecord, MissingRecord

PIN_ITERATIONS = 600_000
MAX_PIN_FAILURES = 5
PIN_RETRY_SECONDS = 60


def all_shops(db: Database, *, visitor: str | None = None) -> list[dict]:
    return [dict(row, pin_set=bool(row["pin_set"])) for row in db.q(
        "SELECT id, name, owner, slug, language, is_demo, pin_hash IS NOT NULL AS pin_set FROM shops"
        " WHERE visitor_session IS ? ORDER BY id", (visitor,))]


def create(db: Database, name: str, owner: str, *, visitor: str | None = None, demo: bool = False) -> int:
    name, owner = name.strip(), owner.strip()
    if not name or not owner or len(name) > 100 or len(owner) > 100:
        raise InvalidRecord("shop and owner names are required")
    roman = unicodedata.normalize("NFKD", name).encode("ascii", errors="ignore").decode().lower()
    base_slug = re.sub(r"[^a-z0-9]+", "-", roman).strip("-")[:80] or "shop"
    with db.lock, db.transaction():
        # Never reuse an expired shop ID, including for browser offline queues.
        shop_id = db.one(
            "SELECT MAX(1, COALESCE((SELECT MAX(id) FROM shops), 0),"
            " COALESCE((SELECT CAST(value AS INTEGER) FROM meta WHERE key = 'last_shop_id'), 0)) + 1 AS id"
        )["id"]
        if visitor is not None:
            base_slug = f"{'demo' if demo else 'shop'}-{shop_id}"
        slug, suffix = base_slug, 1
        while db.one("SELECT id FROM shops WHERE slug = ?", (slug,)):
            suffix += 1
            slug = f"{base_slug}-{suffix}"
        db.run("INSERT INTO shops (id, name, owner, slug, created_at, visitor_session, is_demo)"
               " VALUES (?, ?, ?, ?, ?, ?, ?)", (shop_id, name, owner, slug, iso(now()), visitor, demo))
        db.run("INSERT OR REPLACE INTO meta (key, value) VALUES ('last_shop_id', ?)", (str(shop_id),))
    return shop_id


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


def check_unlock(db: Database, shop_id: int, client: str, pin: str) -> tuple[str | None, int | None]:
    """Return the digest and a retry delay (zero on mismatch, None on success)."""
    digest = pin_hash(db, shop_id)
    args = (shop_id, client)
    current = time.time()
    db.run("DELETE FROM pin_attempts WHERE shop_id = ? AND expires_at <= ?", (shop_id, current))
    attempts = db.one("SELECT failures, expires_at FROM pin_attempts WHERE shop_id = ? AND client = ?", args)
    if digest and attempts and attempts["failures"] >= MAX_PIN_FAILURES:
        return None, math.ceil(attempts["expires_at"] - current)
    if digest and not verify_pin(pin, digest):
        db.run(
            "INSERT INTO pin_attempts (shop_id, client, failures, expires_at) VALUES (?, ?, 1, ?)"
            " ON CONFLICT (shop_id, client) DO UPDATE SET failures = failures + 1, expires_at = excluded.expires_at",
            (*args, time.time() + PIN_RETRY_SECONDS),
        )
        return None, 0
    db.run("DELETE FROM pin_attempts WHERE shop_id = ? AND client = ?", args)
    return digest, None


def _digest(pin: str, salt: bytes, iterations: int = PIN_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, iterations)
