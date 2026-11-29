"""Optional AI help for phrasings the built-in parser does not know.

Off unless OPENAI_API_KEY is set. Even when on, the model never writes to the
shop's records: it only rewrites the shopkeeper's words into one plain
command ("Ramesh ke khaate mein daal do"), which then goes through the same
parser and the same checks as everything else. This is also how other Indian
languages (Kannada, Tamil, Bengali...) can reach the same commands.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"

COMMAND_PATTERNS = """\
do kilo aata, ek Surf aur aadha kilo cheeni      (add items to the bill)
Surf hata do                                       (remove an item)
Ramesh ke khaate mein daal do                      (put the bill on credit)
paise mil gaye                                     (bill paid in cash) / UPI se diya (paid by UPI)
Ramesh ko 500 udhaar likho                         (write credit without a bill)
Ramesh ne 200 diye                                 (customer paid back)
Ramesh ka kitna baaki hai                          (one customer's balance)
kiska kitna baaki hai                              (everyone's dues)
Ramesh ko reminder bhej do                         (payment reminder)
aaj kitni sale hui                                 (today's sales)
cheeni kitne ki hai                                (price)
aata kitna bacha hai                               (stock)
galat ho gaya                                      (undo the last entry)
naya bill                                          (clear the bill)
haan / nahi                                        (answer a question)"""


def enabled() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY", "").strip())


def rewrite(text: str, products: list[dict], customers: list[dict], timeout: float = 8.0) -> str | None:
    """Rewrite `text` into one supported command, or None."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key or not text.strip():
        return None
    model = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
    system = (
        "You help a voice assistant at a small Indian shop. The shopkeeper may speak any Indian language "
        "or mix languages. Rewrite what they said into exactly ONE short command in Roman Hinglish that "
        "follows one of these patterns:\n" + COMMAND_PATTERNS + "\n\n"
        "Use only these product names: " + ", ".join(p["name"] for p in products) + ".\n"
        "Use only these customer names (or a new name if clearly said): " + ", ".join(c["name"] for c in customers) + ".\n"
        "Keep every number and quantity exactly as said. Never invent items, names or amounts. "
        'Reply as JSON: {"command": "..."}; use {"command": ""} if it is not a shop command.'
    )
    body = json.dumps({
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        command = str(json.loads(content).get("command", "")).strip()
        return command[:200] or None
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, IndexError):
        return None
