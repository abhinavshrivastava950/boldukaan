"""Replay the three owner days through a fresh loopback HTTP server."""
import argparse
from contextlib import contextmanager
import csv
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

import uvicorn


@contextmanager
def local_server():
    os.environ["BOLDUKAAN_DB"] = ":memory:"
    os.environ.pop("OPENAI_API_KEY", None)
    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = monotonic() + 10
        while not server.started:
            if not thread.is_alive() or monotonic() >= deadline:
                raise RuntimeError("Loopback server failed to start")
            sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}/api"
    finally:
        server.should_exit = True
        thread.join(10)


class Client:
    def __init__(self, base):
        self.base = base
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=10) as response:
                return json.load(response)
        except HTTPError as error:
            raise AssertionError(f"{path}: HTTP {error.code} {error.read().decode()}") from error


BILL = "state.bill.total_paise"
BALANCE = "state.khata.total_outstanding_paise"
DRAWER = "state.features.galla"
LINES = DRAWER + ".lines"
UPI = "state.features.upi.today.received_paise"


def expectations():
    rules = {}

    def step(name, status="done", *, card=None, prompt=None, **fields):
        fields["status"] = status
        if card:
            fields["card.type"] = card
        if prompt:
            fields["reply.text"] = prompt
        rules[name] = fields

    def review(name, prompt=None, *, card=None, **fields):
        step(name, "asked", card=card, prompt=prompt, **fields)

    step("open_ok", card="galla.drawer", **{LINES + ".opening.amount_paise": 50000})
    review("open", "₹500", **{LINES + ".opening.amount_paise": 0})
    for key, product, unit, price, qty in (
        ("aloo", "Aloo", "kg", 3000, 20), ("pyaaz", "Pyaaz", "kg", 4000, 12),
        ("lux", "Lux", "piece", 3500, 10), ("parle", "Parle-G", "packet", 1000, 24),
    ):
        review("price_" + key, f"₹{price // 100}", **{f"catalog.{product}": None, BILL: 0})
        step("price_" + key + "_ok", **{f"catalog.{product}.price_paise": price,
                                       f"catalog.{product}.unit": unit})
        review("stock_" + key, card="stock.confirm",
               **{"card.item": product, "card.qty": qty, f"catalog.{product}.stock": 0, BILL: 0})
        step("stock_" + key + "_ok", **{f"catalog.{product}.stock": qty})

    for name, view in (("stock", "stock"), ("home", "counter"), ("upi", "upi"),
                       ("counter", "counter"), ("supplier", "suppliers"),
                       ("galla", "galla"), ("khata", "khata")):
        step("nav_" + name, **{"reply.navigate": view})
    for name, amount in (("sale_aloo", 6000), ("sale_parle", 7000), ("credit_items", 15000),
                         ("sale_three_lux", 10500), ("sale_last_aloo", 3000),
                         ("sale_last_parle", 5000)):
        step(name, **{BILL: amount})
    for label, due, cumulative, product, stock in (
        ("first", 70, 7000, "Aloo", 18), ("second", 105, 17500, "Lux", 5),
        ("last", 50, 22500, "Parle-G", 21),
    ):
        review("cash_" + label, f"₹{due}", **{BILL: due * 100})
        step("cash_" + label + "_ok", card="bill.closed", **{
            BILL: 0, "card.payment": "paid", LINES + ".cash_sales.amount_paise": cumulative,
            f"catalog.{product}.stock": stock,
        })
    review("credit_start", "Ramesh", **{BALANCE: 0, BILL: 15000})
    step("credit_ok", card="bill.closed", **{BALANCE: 15000, BILL: 0, "card.payment": "udhaar"})
    for name, due in (("balance_before", 150), ("balance_mid", 150),
                      ("balance_after", 100), ("final_balance", 100)):
        step(name, prompt=f"₹{due}", **{BALANCE: due * 100})
    review("repay", "₹50", **{BALANCE: 15000})
    step("repay_ok", **{BALANCE: 10000, LINES + ".cash_repayments.amount_paise": 5000})
    step("sms", card="upi.inbox", **{UPI: 12500, BALANCE: 10000})
    step("sms_duplicate", **{UPI: 12500, BALANCE: 10000})
    step("upi_question", prompt="₹125", **{UPI: 12500})
    review("supplier", "Sharma Traders")
    review("supplier_new_ok", card="supplier.review", **{
        "card.promised_qty": 12, "card.received_qty": 10, "card.total_paise": 30000,
    })
    step("supplier_review_ok", card="supplier.saved", **{"card.issue.pending_qty": 2})
    review("return", "₹30", **{BILL: 0, "catalog.Aloo.stock": 17})
    step("return_ok", **{BILL: 0, "catalog.Aloo.stock": 18})
    review("exchange", "Parle-G", **{BILL: 0, "catalog.Parle-G.stock": 21})
    step("exchange_ok", **{BILL: 0, "catalog.Parle-G.stock": 21})
    review("payout", "₹30", **{LINES + ".payouts.amount_paise": 0})
    step("payout_ok", card="galla.drawer", **{LINES + ".payouts.amount_paise": 3000})
    step("day_before", card="insights.day")
    review("day_end", card="galla.count", **{
        "card.counted_paise": 71500,
        DRAWER + ".latest_count": None, BILL: 0,
    })
    step("day_end_ok", card="galla.count", **{
        DRAWER + ".latest_count.amount_paise": 71500,
    })
    step("day_after", card="insights.day", prompt="UPI ₹125", **{
        "card.sales_estimate.total_paise": 19500,
        "card.sales_estimate.upi_paise": 0,
        "card.sales_estimate.unclassified_upi_paise": 12500,
        "card.upi_received_paise": 12500,
    })
    return rules


APPROVALS = {"credit_ok": "credit_start", "repay_ok": "repay", "supplier_new_ok": "supplier",
             "supplier_review_ok": "supplier_new_ok", "day_end_ok": "day_end"}
SMS_STEPS = {"sms", "sms_duplicate"}


def check(reply, fields):
    problems = []
    for path, expected in fields.items():
        actual = reply
        for key in path.split("."):
            actual = actual.get(key) if isinstance(actual, dict) else None
        match = expected in (actual or "") if path == "reply.text" else expected == actual
        if not match:
            problems.append(f"{path} expected {expected!r}, got {actual!r}")
    return problems


def catalog(client):
    products = client.call("/products")["products"]
    assert len(products) == len({product["name"].casefold() for product in products}), products
    return {product["name"]: product for product in products}


def play(base, rows, persona, rules):
    client = Client(base)
    state = client.call("/shops", {"name": f"Simulation {persona}", "owner": persona})
    assert not state["shop"]["is_demo"] and not state["bill"]["items"]
    assert not client.call("/customers")["customers"] and not catalog(client)
    assert state["today"]["bills_count"] == 0
    assert state["features"]["galla"]["lines"]["opening"]["entries"] == []
    assert state["features"]["upi"]["inbox"] == []
    assert state["features"]["supplier"]["suppliers"] == []
    assert not client.call("/config")["ai_fallback_key_set"]

    outcomes = {}
    pending = None
    for row in rows:
        step, phrase = row["step"], row[persona]
        predecessor = APPROVALS.get(step, step.removesuffix("_ok") if step.endswith("_ok") else None)
        outcome = {"phrase": phrase}
        outcomes[step] = outcome
        if predecessor and outcomes[predecessor]["result"] != "pass":
            outcome.update(result="blocked", problems=[f"{predecessor} review failed"])
            continue
        try:
            reply = client.call("/command", {"text": phrase, "source": "share" if step in SMS_STEPS else "voice",
                                            "id": f"{persona}-{step}", "pending_id": pending})
            pending_state = reply["state"]["pending"]
            pending = next((option["pending_id"] for option in (pending_state or {}).get("options", [])
                            if option.get("pending_id")), None)
            fields = rules[step]
            if any(key.startswith("catalog.") for key in fields):
                reply["catalog"] = catalog(client)
            problems = check(reply, fields)
            card = reply.get("card") or {}
            outcome.update(status=reply["status"], card=card.get("type"),
                           reply=reply["reply"]["text"], problems=problems)
            if problems and pending_state:
                cancelled = client.call("/command", {"text": "nahi", "pending_id": pending})
                if cancelled["state"]["pending"]:
                    problems.append("Unexpected review could not be dismissed")
                pending = None
        except AssertionError as error:
            outcome["problems"] = [str(error)]
        outcome["result"] = "fail" if outcome["problems"] else "pass"

    state = client.call("/state")
    final = {"state": state, "catalog": catalog(client),
             "customers": {customer["name"]: customer for customer in client.call("/customers")["customers"]},
             "receipt_count": len(state["features"]["upi"]["inbox"])}
    checkpoints = {
        "cash_reconciliation": check(final, {
            DRAWER + ".latest_count.amount_paise": 71500, DRAWER + ".latest_count.difference_paise": 0,
            DRAWER + ".today.sales_paise": 19500, BILL: 0,
        }),
        "customer_balance": check(final, {
            BALANCE: 10000, "state.khata.customer_count": 1, "customers.Ramesh.balance_paise": 10000,
        }),
        "stock": check(final, {f"catalog.{product}.stock": qty for product, qty in
                              (("Aloo", 18), ("Pyaaz", 10), ("Lux", 5), ("Parle-G", 21))}),
        "upi": check(final, {
            UPI: 12500, DRAWER + ".today.unclassified_upi_paise": 12500,
            DRAWER + ".today.upi_sales_paise": 0, "receipt_count": 1,
        }),
    }
    return {"steps": outcomes, "checkpoints": checkpoints}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write the full report to this path")
    args = parser.parse_args()
    with Path(__file__).with_name("owner_day_utterances.tsv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    rules = expectations()
    assert len(rows) == len(rules) and {row["step"] for row in rows} == rules.keys()
    with local_server() as base:
        report = {persona: play(base, rows, persona, rules)
                  for persona in ("up-bihar", "surat", "bengaluru")}
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for persona, result in report.items():
        steps = result["steps"]
        counts = {kind: sum(row["result"] == kind for row in steps.values())
                  for kind in ("pass", "fail", "blocked")}
        print(f"{persona}: {counts} of {len(steps)} scheduled turns")
        for group, problems in result["checkpoints"].items():
            print(f"  {group}: {', '.join(problems) or 'pass'}")
    return int(any(row["result"] != "pass" for result in report.values() for row in result["steps"].values())
               or any(problems for result in report.values() for problems in result["checkpoints"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
