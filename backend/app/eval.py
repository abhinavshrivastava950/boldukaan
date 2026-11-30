"""Measure how well BolDukaan understands real counter phrases.

    python -m app.eval                      # core, feature, Devanagari, English and trilingual phrases
    python -m app.eval my_shop_phrases.tsv  # your own recordings

A phrase passes only if the intent, every item (quantity, unit and product),
the customer and the amount are all right.
"""

from __future__ import annotations

import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from .db import Database
from .engine import Shop
from .lang.close_answer import parse_close_answer
from .lang.parse import Matcher

DEFAULT = Path(__file__).resolve().parents[1] / "tests" / "phrases.tsv"
FEATURE_PHRASES = DEFAULT.with_name("phrases_features.tsv")
DEVANAGARI_PHRASES = DEFAULT.parent.parent / "evals" / "phrases_devanagari.tsv"
ENGLISH_PHRASES = DEVANAGARI_PHRASES.with_name("phrases_english.tsv")
ENGLISH_DEVANAGARI_PHRASES = DEVANAGARI_PHRASES.with_name("phrases_english_devanagari.tsv")
CLOSE_ANSWER_PHRASES = DEVANAGARI_PHRASES.with_name("phrases_close_answers.tsv")
TRILINGUAL_PHRASES = DEVANAGARI_PHRASES.with_name("phrases_trilingual.tsv")
EVERYDAY_UDHAAR_PHRASES = DEVANAGARI_PHRASES.with_name("phrases_everyday_udhaar.tsv")


def load(path: Path) -> list[dict]:
    cases = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t") + [""] * 14
        cases.append({"line": n, "phrase": cols[0].strip(), "intent": cols[1].strip(),
                      "items": cols[2].strip(), "customer": cols[3].strip(), "amount": cols[4].strip(),
                      "payments": cols[5].strip(), "language": cols[6].strip(),
                      "flow": cols[7].strip(), "required_reply": cols[8].strip(), "forbidden_reply": cols[9].strip(),
                      "status": cols[10].strip(), "setup": cols[11].strip(), "answer": cols[12].strip(),
                      "answer_reply": cols[13].strip()})
    return cases


def _fmt_qty(q: float) -> str:
    return str(int(q)) if float(q).is_integer() else f"{q:g}"


def check_flow(case: dict, language: str | None) -> tuple[bool, str]:
    db = Database(":memory:")
    problems = []
    with closing(db.conn):
        shop = Shop(db)
        if case["setup"] and not shop.handle(case["setup"])["ok"]:
            return False, f"setup rejected: {case['setup']!r}"
        result = shop.handle(case["phrase"], source=case["flow"], language=language)
        reply = " ".join([result["reply"]["text"], *(action["label"] for action in result.get("actions") or [])])
        if result["intent"] != case["intent"]:
            problems.append(f"intent {result['intent']} (want {case['intent']})")
        if case["status"] and result["status"] != case["status"]:
            problems.append(f"status {result['status']} (want {case['status']})")
        if case["required_reply"] and case["required_reply"] not in reply:
            problems.append(f"reply missing {case['required_reply']!r}, got {reply!r}")
        if case["forbidden_reply"] and case["forbidden_reply"] in reply:
            problems.append(f"reply contains {case['forbidden_reply']!r}, got {reply!r}")
        if case["answer"]:
            if result["events"] or result["state"]["bill"]["items"]:
                problems.append("changed data before the clarification")
            answer = shop.handle(case["answer"], source=case["flow"], language=language)
            if answer["status"] != "done" or case["answer_reply"] not in answer["reply"]["text"]:
                problems.append(f"clarification reply {answer['reply']['text']!r}, wanted {case['answer_reply']!r}")
    return not problems, "; ".join(problems)


def check(shop: Shop, matcher: Matcher, case: dict) -> tuple[bool, str]:
    locale = case["language"]
    language = "hi-IN" if locale == "hi" else locale if locale.endswith("-IN") else None
    if case["flow"] == "close_answer":
        code = case["language"]
        locale = code if "-" in code else f"{code}-IN" if code else None
        answer = parse_close_answer(case["phrase"], locale)
        kind = answer.kind if answer else "unrecognized"
        paise = answer.amount_paise if answer else None
        expected_paise = round(float(case["amount"]) * 100) if case["amount"] else None
        return ((kind, paise) == (case["intent"], expected_paise),
                f"answer {(kind, paise)!r} (want {(case['intent'], expected_paise)!r})")
    if case["flow"] in {"voice", "text"}:
        return check_flow(case, language)
    p = shop.parse_command(case["phrase"], matcher, language)
    problems = []
    if p.intent != case["intent"]:
        problems.append(f"intent {p.intent} (want {case['intent']})")
    want_items = sorted(s.strip() for s in case["items"].split(";") if s.strip())
    got_items = []
    for it in p.items:
        if it.product_id is None:
            got_items.append(f"{_fmt_qty(it.value or 1)} ? {it.name}")
            continue
        prod = shop.product(it.product_id)
        got_items.append(f"{_fmt_qty(shop._qty_for(it, prod))} {prod['unit']} {prod['name']}")
    got_items.sort()
    if want_items and got_items != want_items:
        problems.append(f"items {got_items} (want {want_items})")
    if not want_items and case["intent"] == "add_items" and not got_items:
        problems.append("no items")
    want_c = case["customer"]
    if want_c.startswith("+"):
        got = p.new_name.name if p.new_name else None
        if got != want_c[1:]:
            problems.append(f"new name {got} (want {want_c[1:]})")
    elif want_c:
        got = sorted(shop.customer(c)["name"] for c in (p.customer.ids if p.customer else []))
        if got != sorted(want_c.split("|")):
            problems.append(f"customer {got} (want {want_c})")
    if case["amount"]:
        if p.amount is None or abs(p.amount - float(case["amount"])) > 0.001:
            problems.append(f"amount {p.amount} (want {case['amount']})")
    if case.get("payments"):
        parts = p.extra.get("payments", [])
        actual = "; ".join(f"{part['mode']} " + (_fmt_qty(part["value"]) if part["kind"] == "amount"
                                                else part["kind"]) for part in parts)
        if actual != case["payments"]:
            problems.append(f"payments {actual} (want {case['payments']})")
    return not problems, "; ".join(problems)


def run(path: Path = DEFAULT, verbose: bool = True) -> tuple[int, int, list[str]]:
    shop = Shop(Database(":memory:"))
    matcher = Matcher(shop.products(), shop.customers())
    cases = load(path)
    failures = []
    totals = Counter()
    passed_by_language = Counter()
    for case in cases:
        ok, why = check(shop, matcher, case)
        if code := case["language"]:
            totals[code] += 1
            passed_by_language[code] += ok
        if not ok:
            failures.append(f"line {case['line']}: {case['phrase']!r}: {why}")
    passed = len(cases) - len(failures)
    if verbose:
        for f in failures:
            print("FAIL", f)
        for code, total in totals.items():
            count = passed_by_language[code]
            print(f"{code:>2}: {count}/{total} ({100 * count / total:.1f}%)")
        pct = 100 * passed / len(cases) if cases else 0
        print(f"\n{passed}/{len(cases)} phrases understood exactly ({pct:.1f}%) — {path.name}")
    return passed, len(cases), failures


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    targets = ([Path(sys.argv[1])] if len(sys.argv) > 1
               else [DEFAULT, FEATURE_PHRASES, DEVANAGARI_PHRASES, ENGLISH_PHRASES,
                     ENGLISH_DEVANAGARI_PHRASES, CLOSE_ANSWER_PHRASES, TRILINGUAL_PHRASES, EVERYDAY_UDHAAR_PHRASES])
    results = [run(target) for target in targets]
    sys.exit(0 if all(passed == total for passed, total, _ in results) else 1)
