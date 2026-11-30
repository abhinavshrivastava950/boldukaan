"""Review a customer return or exchange against its original sale."""

from __future__ import annotations

from dataclasses import asdict, replace
from uuid import uuid4

from ..db import iso
from ..fmt import line_amount, money, money_say, qty_label, qty_say
from ..lang.items import lookup
from ..lang.lexicon import UNIT_KEYS, tags_for
from ..lang.normalize import canonical, pkey, tokenize
from ..lang.numbers import read_number
from ..lang.parse import ItemReq, parse
from ..services import InvalidRecord, MissingRecord, credit, inventory, sales
from . import Feature
from .stock import stock_check
from .stock_change import amount as spoken_amount


_RETURN = {pkey(word) for word in ("wapas", "vapas", "return", "returned")}
_RETURN_VERB = {pkey(word) for word in ("aayi", "aaya", "aaye", "ayi", "kar", "karke", "kiya", "kiye",
                                       "kie", "ki", "liya", "diya", "de", "returned", "return")}
_EXCHANGE = {pkey(word) for word in ("badle", "karke", "exchange")}
_TAKEN = tuple(tuple(pkey(word) for word in phrase.split())
               for phrase in ("le gaya", "le gayi", "le gaye", "le liya", "liya", "li"))
_THAT_ITEM = {pkey(word) for word in ("voh", "woh", "wo", "vo", "vah", "yeh", "that")}
_CASH = {pkey(word) for word in ("cash", "nakad", "nakd")}
_SAME_PRICE = {tuple(pkey(word) for word in phrase.split())
               for phrase in ("paise wahi", "paise same", "same price")}


def _cash_refund(words):
    """Require an explicit cash refund and one spoken amount in the second clause."""
    if words and words[0].key in {pkey("karya"), pkey("maadidru")}:
        words = words[1:]
    keys = [word.key for word in words]
    refund = pkey("refund")
    if tuple(keys[-2:]) in {(pkey("wapas"), pkey("do")), (pkey("wapas"), pkey("dijiye"))}:
        words = words[:-2]
    elif keys.count(refund) == 1:
        words = [word for word in words if word.key != refund]
    else:
        return None
    payable = [word for word in words if word.key not in _CASH]
    if len(words) - len(payable) != 1:
        return None
    amount = spoken_amount(payable, 0)
    return amount[0] if amount and amount[0] > 0 and amount[1] == len(payable) else None


def _item(tokens, matcher, language, *, allow_unlisted=False) -> ItemReq | None:
    parsed = parse(" ".join(token.raw for token in tokens), matcher, language)
    known = [item for item in parsed.items if item.product_id is not None and item.conf == 1]
    if len(known) == 1:
        return known[0]
    if known or len(parsed.items) > 1:
        return None
    item = parsed.items[0] if parsed.items else None
    catalog = lookup(tokenize(item.name_raw)) if item else lookup(tokens)
    if catalog is None:
        return None
    hits = [product for product in matcher.products.values() if product["name"].casefold() == catalog.name.casefold()]
    if allow_unlisted and not hits:
        return (replace(item, product_id=None, name=catalog.name) if item else
                ItemReq(None, catalog.name, catalog.name_hi))
    if len(hits) != 1:
        return None
    product = hits[0]
    return (replace(item, product_id=product["id"], name=product["name"], conf=1) if item
            else ItemReq(product["id"], product["name"], product["name_hi"]))


def _replacement(tokens, matcher, language):
    if tokens and tokens[0].key in {pkey("mein"), pkey("me")}:
        tokens = tokens[1:]
    keys = tuple(token.key for token in tokens)
    for suffix in _TAKEN:
        if keys[-len(suffix):] == suffix:
            tokens = tokens[:-len(suffix)]
            break
    return _item(tokens, matcher, language, allow_unlisted=True)


def _quantity(tokens) -> dict | None:
    number = read_number(tokens, 0)
    if number is None:
        return None
    qty, end = number
    unit, factor = None, 1
    if end < len(tokens) and tokens[end].key in UNIT_KEYS:
        unit, factor = UNIT_KEYS[tokens[end].key]
        end += 1
    return {"value": qty, "unit": unit, "factor": factor} if qty > 0 and end == len(tokens) else None


def _same_item_exchange(words, matcher, language):
    """Recognize an explicitly even swap without assuming an unstated replacement."""
    if tuple(word.key for word in words[-2:]) not in _SAME_PRICE:
        return None
    body = words[:-2]
    for i, word in enumerate(body):
        tail = body[i + 1:]
        if word.key == pkey("exchange") and (not tail or (
                len(tail) == 1 and tail[0].key in {pkey("karo"), pkey("maadi")})):
            if (item := _item(body[:i], matcher, language)) and item.value is not None:
                return item, item
        if word.key in _RETURN and tail and tail[0].key == pkey("leke") and (
                tuple(token.key for token in tail[-2:]) == (pkey("naya"), pkey("do"))):
            item = _item(body[:i], matcher, language)
            other_qty = _quantity(tail[1:-2])
            if item and item.value is not None and other_qty:
                return item, replace(item, **other_qty)
    return None


def _available_lines(ctx, customer_id, product_id, *, item_id=None, latest_bill=False, include_exhausted=False):
    """Closed bill lines with an unreturned quantity, scoped to this shop."""
    filters, values = ["b.shop_id = ?", "b.status = 'closed'"], [ctx.shop_id]
    for column, value in (("b.customer_id", customer_id), ("i.product_id", product_id), ("i.id", item_id)):
        if value is not None:
            filters.append(f"{column} = ?")
            values.append(value)
    if latest_bill:
        filters.append("""b.id = (SELECT id FROM bills WHERE shop_id = b.shop_id AND customer_id = b.customer_id
                                   AND status = 'closed' ORDER BY created_at DESC, id DESC LIMIT 1)""")
    rows = ctx.db.q(f"""SELECT i.*, b.customer_id, b.created_at AS sold_at,
        COALESCE((SELECT SUM(r.qty) FROM counter_returns r
            WHERE r.shop_id = i.shop_id AND r.source_item_id = i.id AND r.reverses_id IS NULL
            AND NOT EXISTS (SELECT 1 FROM counter_returns x WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id)
        ), 0) AS returned_qty
        FROM bill_items i JOIN bills b ON b.shop_id = i.shop_id AND b.id = i.bill_id
        WHERE {' AND '.join(filters)} ORDER BY b.created_at DESC, b.id DESC, i.id""", tuple(values))
    return [dict(row) for row in rows if include_exhausted or round(row["qty"] - row["returned_qty"], 4) > 0]


class ReturnsFeature(Feature):
    name = "returns"
    priority = 48

    def detect(self, u):
        words = u.words
        denied = any("DENY" in (tags := tags_for(word.key)) and "NE" not in tags for word in words)
        if not denied and (same := _same_item_exchange(words, u.m, u.language)):
            returned, replacement = same
            return replace(u.core, intent="returns.exchange",
                           extra={"strong": True, "returned": asdict(returned), "replacement": asdict(replacement),
                                  "exchange": True, "stock_neutral": True})
        if (exchange_word := next((i for i, word in enumerate(words) if word.key == pkey("exchange")), None)) is not None:
            incoming = _item(words[:exchange_word], u.m, u.language)
            return replace(u.core, intent="returns.exchange",
                           extra={"strong": True, "returned": asdict(incoming) if incoming else None,
                                  "replacement": None, "exchange": True, "ask_returned": incoming is None})
        for i, word in enumerate(words):
            if word.key not in _RETURN:
                continue
            marker = i if word.key in {pkey("returned"), pkey("return")} else i + 1
            if marker >= len(words) or words[marker].key not in _RETURN_VERB:
                continue
            exchange_at = next((j for j in range(i + 1, len(words)) if words[j].key in _EXCHANGE), None)
            before = words[marker + 1:exchange_at] if i == marker == 0 else words[:i]
            incoming = _item(before, u.m, u.language)
            outgoing = _replacement(words[exchange_at + 1:], u.m, u.language) if exchange_at is not None else None
            if incoming is None and marker == i and i:
                after = words[i + 1:exchange_at]
                if after and after[0].key == pkey("to"):
                    after = tokenize("two") + after[1:]
                incoming = _item(after, u.m, u.language)
            if incoming and incoming.value is None and marker == i:
                if qty := _quantity(words[i + 1:]):
                    incoming = replace(incoming, **qty)
            referenced_purchase = any(token.key in _THAT_ITEM for token in before) and bool(u.core.customer or u.core.new_name)
            explicit_return = marker == i or words[marker].key in {pkey("aayi"), pkey("aaya"), pkey("aaye")}
            if incoming is None and not referenced_purchase and not explicit_return and outgoing is None:
                continue
            stated = None
            if (exchange_at is None and incoming and incoming.value is not None and
                    not u.core.customer and not u.core.new_name and not denied):
                stated = _cash_refund(words[marker + 1:])
            return replace(u.core, intent="returns.exchange" if exchange_at is not None else "returns.return",
                           extra={"strong": True, "returned": asdict(incoming) if incoming else None,
                                  "replacement": asdict(outgoing) if outgoing else None,
                                  "exchange": exchange_at is not None,
                                  "ask_returned": incoming is None and not referenced_purchase,
                                  "stated_cash_refund": stated})
        return None

    def handle(self, ctx, p):
        from ..engine import Reply

        action = {"feature": self.name, "op": "lookup", **p.extra}
        if p.customer:
            return ctx.shop.resolve_customer(p, action, confirm=False)
        if p.new_name:
            return Reply("Is naam ka khata nahi mila. Jisne kharida tha, unka poora naam boliye.",
                         "इस नाम का खाता नहीं मिला। जिसने खरीदा था, उनका पूरा नाम बोलिए।",
                         "ask", status="asked")
        return self._review(ctx, action)

    def _review(self, ctx, action):
        from ..engine import Reply

        shop = ctx.shop
        returned = action.get("returned")
        replacement = action.get("replacement")
        if action.get("ask_returned") and returned is None:
            return shop.ask(self.name, "returned", "Kaunsa saamaan wapas aaya?",
                            "कौन सा सामान वापस आया?", action)
        if action["exchange"] and replacement is None:
            return shop.ask(self.name, "replacement", "Badle mein kaunsa saamaan liya?",
                            "बदले में कौन सा सामान लिया?", action)
        if replacement and replacement["product_id"] is None:
            name = replacement["name"]
            return Reply(f"Badle mein {name} liya. Pehle iska daam rakh dijiye.",
                         f"बदले में {replacement['name_raw']} लिया। पहले इसका दाम रख दीजिए।",
                         "ask", status="asked")
        if replacement and replacement["value"] is None:
            product = shop.product(replacement["product_id"])
            return shop.ask(self.name, "quantity", f"Kitna {product['name']} liya?",
                            f"कितना {product['name_hi']} लिया?", action)
        if action.get("stock_neutral") or action.get("stated_cash_refund") is not None:
            item = ItemReq(**returned)
            product = shop.product(item.product_id)
            qty = round(shop._qty_for(item, product), 4)
            if (item.unit == "rs" or qty <= 0 or qty > inventory.MAX_QTY
                    or shop._needs_pack_quantity(item, product, qty)):
                return shop.ask(self.name, "returned_quantity", f"Kitna {product['name']} wapas aaya?",
                                f"कितना {product['name_hi']} वापस आया?", action)
            if action.get("stock_neutral"):
                other = ItemReq(**replacement)
                if other.unit == "rs" or round(shop._qty_for(other, product), 4) != qty:
                    return Reply("Badle ki dono ginti ek jaisi boliye.",
                                 "बदले की दोनों गिनती एक जैसी बोलिए।", "warn", status="failed")
                return self._quote(ctx, action, product, qty, 0, None, None, "stock")
            return self._quote(ctx, action, product, qty, action["stated_cash_refund"], None, None, "cash")
        cid = action.get("customer_id")
        pid = returned["product_id"] if returned else None
        if action.get("stock_only"):
            if not returned or action["exchange"]:
                raise InvalidRecord("stock-only return needs one item")
            product = shop.product(pid)
            qty = shop._qty_for(ItemReq(**returned), product)
            return self._quote(ctx, action, product, qty, 0, None, None, "stock")

        purchases = _available_lines(ctx, cid, pid, item_id=action.get("item_id"), include_exhausted=True,
                                     latest_bill=bool(cid and not returned and not action.get("item_id")))
        lines = [line for line in purchases if round(line["qty"] - line["returned_qty"], 4) > 0]
        if returned and returned["value"] is not None:
            qty = shop._qty_for(ItemReq(**returned), shop.product(pid))
            lines = [line for line in lines if qty > 0 and qty <= round(line["qty"] - line["returned_qty"], 4)]
        if not lines:
            if not purchases and returned and not action["exchange"] and not action.get("item_id"):
                return self._review(ctx, dict(action, stock_only=True))
            return Reply("Is wapsi ka bill ya usme bacha saamaan nahi mila.",
                         "इस वापसी का बिल या उसमें बचा सामान नहीं मिला।", "warn", status="failed")
        if len(lines) > 1:
            options = []
            for line in lines[:6]:
                product = shop.product(line["product_id"])
                name = shop.customer(line["customer_id"])["name"] if line["customer_id"] else ""
                label = f"Bill {line['bill_id']} · {product['name']}" + (f" · {name}" if name else "")
                options.append({"label": label, "send": f"return line {line['id']}"})
            if returned and not action["exchange"]:
                options.append({"label": "Sirf stock mein wapas", "send": "sirf stock mein wapas"})
            return shop.ask(self.name, "purchase", "Kaunse bill ka saamaan wapas aaya?",
                            "कौन से बिल का सामान वापस आया?", dict(action, choices=[line["id"] for line in lines[:6]]),
                            options)

        line = lines[0]
        cid = line["customer_id"]
        product = shop.product(line["product_id"])
        remaining = round(line["qty"] - line["returned_qty"], 4)
        if returned and returned["value"] is None and remaining > 1:
            return shop.ask(self.name, "returned_quantity", f"Kitna {product['name']} wapas aaya?",
                            f"कितना {product['name_hi']} वापस आया?", dict(action, item_id=line["id"]))
        qty = (shop._qty_for(ItemReq(**returned), product) if returned and returned["value"] is not None
               else remaining)
        refund = (line_amount(round(line["returned_qty"] + qty, 4) / line["qty"], line["line_paise"])
                  - line_amount(line["returned_qty"] / line["qty"], line["line_paise"]))
        mode = action.get("mode")
        if mode is None:
            modes = ctx.db.q("SELECT mode FROM bill_payments WHERE shop_id = ? AND bill_id = ? AND amount_paise > 0",
                             (ctx.shop_id, line["bill_id"]))
            if len(modes) == 1 and modes[0]["mode"] in {"cash", "udhaar"}:
                mode = modes[0]["mode"]
            else:
                options = [{"label": "Cash", "send": "cash"}]
                if cid:
                    options.append({"label": "Khata", "send": "khata"})
                return shop.ask(self.name, "mode", "Rakam cash mein ya khaate mein?",
                                "रक़म नकद में या खाते में?", dict(action, item_id=line["id"]), options)
        return self._quote(ctx, dict(action, customer_id=cid), product, qty, refund, line, replacement, mode)

    def _quote(self, ctx, action, product, qty, refund, line, replacement, mode):
        from ..engine import MEASURE_UNITS, Reply, _item_quantity_labels

        shop = ctx.shop
        if qty <= 0:
            return Reply("Wapas aayi sahi matra boliye.", "वापस आई सही मात्रा बोलिए।", "warn", status="failed")
        quantity_known = line is None or bool(line["quantity_known"])
        incoming = f"{qty_label(qty, product['unit'])} {product['name']}" if quantity_known else product["name"]
        incoming_hi = (f"{qty_say(qty, product['unit'])} {product['name_hi']}" if quantity_known else product["name_hi"])
        out_line, sale = None, 0
        text, say = f"{incoming} wapas stock mein jodun?", f"{incoming_hi} वापस स्टॉक में जोड़ूँ?"
        if not quantity_known:
            text, say = f"{incoming} ki wapsi likhun?", f"{incoming_hi} की वापसी लिखूँ?"
        stock_neutral = action.get("stock_neutral", False)
        stated_cash = action.get("stated_cash_refund") is not None
        if stock_neutral:
            text = f"{incoming} badla, paise wahi. Likhun?"
            say = f"{incoming_hi} बदला, पैसे वही। लिखूँ?"
        elif stated_cash:
            text = f"{incoming} stock mein wapas jodun aur {money(refund)} cash wapas doon?"
            say = f"{incoming_hi} स्टॉक में वापस जोड़ूँ और {money_say(refund)} नकद वापस दूँ?"
        elif mode == "stock":
            cid = action.get("customer_id")
            if cid:
                customer = shop.customer(cid)
                text = f"{customer['name']} ka matching bill nahi mila. Sirf stock mein {incoming} wapas jodun?"
                say = f"{customer['name_hi']} का बिल नहीं मिला। सिर्फ़ स्टॉक में {incoming_hi} वापस जोड़ूँ?"
            else:
                text = f"Bill nahi mila. Sirf stock mein {incoming} wapas jodun?"
                say = f"बिल नहीं मिला। सिर्फ़ स्टॉक में {incoming_hi} वापस जोड़ूँ?"
        if replacement:
            out = shop.product(replacement["product_id"])
            if out.get("unpriced") and not out["price_paise"]:
                return Reply(f"Badle ke liye pehle {out['name']} ka daam rakh dijiye.",
                             f"बदले के लिए पहले {out['name_hi']} का दाम रख दीजिए।", "ask", status="asked")
            requested = ItemReq(**replacement)
            out_qty = shop._qty_for(requested, out)
            if shop._needs_pack_quantity(requested, out, out_qty):
                return shop.ask(self.name, "quantity", f"Badle mein {out['name']} ke kitne poore packet chahiye?",
                                f"बदले में {out['name_hi']} के कितने पूरे पैकेट चाहिए?", action)
            if out_qty <= 0:
                return Reply(f"{out['name']} ki sahi matra boliye.",
                             f"{out['name_hi']} की सही मात्रा बोलिए।", "warn", status="failed")
            sale = line_amount(out_qty, out["price_paise"])
            out_line = {"product_id": out["id"], "name": out["name"], "qty": out_qty,
                        "unit": out["unit"], "price_paise": out["price_paise"]}
            shelf = dict(out, stock=out["stock"] + (qty if quantity_known and out["id"] == product["id"] else 0))
            if warning := stock_check(ctx, shelf, out_qty):
                out_line["warned_stock"] = True
                text += f" {warning[0]} Phir bhi badlun?"
                say += f" {warning[1]} फिर भी बदलूँ?"
            outgoing, outgoing_hi = _item_quantity_labels(out, out_qty, measured=requested.unit in MEASURE_UNITS)
            text += f" Badle mein {outgoing} ka bill {money(sale)}."
            say += f" बदले में {outgoing_hi} का बिल {money_say(sale)}।"
        difference = sale - refund
        if mode != "stock" and not stated_cash:
            text += f" Wapas ki rakam {money(refund)}."
            say += f" वापसी की रकम {money_say(refund)}।"
            if mode == "udhaar":
                customer = shop.customer(action["customer_id"])
                account, account_hi = f"{customer['name']} ke khaate mein", f"{customer['name_hi']} के खाते में"
            else:
                account, account_hi = "cash", "नकद"
            if difference:
                if mode == "udhaar":
                    word, word_hi = ("aur likhun", "और लिखूँ") if difference > 0 else ("ghataun", "घटाऊँ")
                else:
                    word, word_hi = ("lene hain", "लेने हैं") if difference > 0 else ("wapas doon", "वापस दूँ")
                text += f" {account} {money(abs(difference))} {word}?"
                say += f" {account_hi} {money_say(abs(difference))} {word_hi}?"
                if mode == "udhaar":
                    advance = -difference - max(0, shop.balance(action["customer_id"]))
                    if advance > 0:
                        text += f" {money(advance)} advance rahega."
                        say += f" {money_say(advance)} एडवांस रहेगा।"
            else:
                text += " Dono rakam barabar. likhun?"
                say += " दोनों रकम बराबर। लिखूँ?"
        card = {"type": "returns.review", "returned": {"name": product["name"], "qty": qty, "unit": product["unit"]},
                "replacement": out_line, "returned_paise": refund, "total_paise": sale, "difference_paise": difference,
                "mode": mode, "bill_id": line["bill_id"] if line else None}
        if stock_neutral:
            card["stock_neutral"] = True
        confirmed = dict(action, op="record", card=card, mode=mode, quantity=qty, product_id=product["id"],
                         confirmation_id=uuid4().hex,
                         amount_paise=abs(difference), item_id=line["id"] if line else None,
                         returned_before=line["returned_qty"] if line else None, quantity_known=quantity_known)
        if mode == "udhaar" and difference > 0:
            confirmed["ledger_review"] = [{"type": "credit", "customer_id": action["customer_id"],
                                           "amount_paise": difference}]
        return shop.confirm(confirmed, text, say, card)

    def answer(self, ctx, pending, p):
        from ..engine import Reply
        from ..lang.parse import Matcher

        action, question = pending["data"], pending["feature_kind"]
        heard = canonical(p.transcript or p.heard)
        if question == "purchase":
            if heard.startswith("return line ") and heard[12:].isdigit() and int(heard[12:]) in action["choices"]:
                return self._review(ctx, dict(action, item_id=int(heard[12:])))
            if p.ordinal and 1 <= p.ordinal <= len(action["choices"]):
                return self._review(ctx, dict(action, item_id=action["choices"][p.ordinal - 1]))
            if heard == "sirf stock mein wapas" and action.get("returned") and not action["exchange"]:
                return self._review(ctx, dict(action, stock_only=True))
            return self._review(ctx, action)
        if question == "mode":
            if heard in {"cash", "nakad", "nakd"}:
                return self._review(ctx, dict(action, mode="cash"))
            if heard in {"khata", "khaata", "udhaar"}:
                lines = _available_lines(ctx, action.get("customer_id"), None, item_id=action["item_id"])
                if lines and lines[0]["customer_id"]:
                    return self._review(ctx, dict(action, mode="udhaar"))
            return self._review(ctx, action)
        if question in {"replacement", "returned"}:
            matcher = Matcher(ctx.shop.products(), [])
            item = _item(tokenize(p.transcript or p.heard), matcher, None)
            return self._review(ctx, dict(action, **{question: asdict(item) if item else None}))
        if question in {"quantity", "returned_quantity"}:
            if qty := _quantity(tokenize(p.heard)):
                key = "replacement" if question == "quantity" else "returned"
                return self._review(ctx, dict(action, **{key: dict(action[key], **qty)}))
            return self._review(ctx, action)
        return Reply("Wapsi ki baat phir boliye.", "वापसी की बात फिर बोलिए।", "warn", status="failed")

    def confirmed(self, ctx, action):
        from ..engine import Reply

        if action["op"] == "lookup":
            return self._review(ctx, action)
        shop = ctx.shop
        try:
            with shop._batch_transaction():
                card = action["card"]
                cid, mode = action.get("customer_id"), action["mode"]
                item_id, qty = action["item_id"], action["quantity"]
                quantity_known = action.get("quantity_known", True)
                stock_neutral = bool(action.get("stock_neutral"))
                if stock_neutral:
                    shop.product(action["product_id"])
                if item_id:
                    lines = _available_lines(ctx, cid, action["product_id"], item_id=item_id)
                    if (not lines or lines[0]["returned_qty"] != action["returned_before"]
                            or round(lines[0]["qty"] - lines[0]["returned_qty"], 4) < qty):
                        raise InvalidRecord("the original purchase changed")
                at = ctx.now()
                ledger_id, bill_id = None, None
                if mode == "udhaar" and card["returned_paise"]:
                    ledger_id = credit.adjust_return(ctx, cid, card["returned_paise"], card["bill_id"], at)
                if line := card["replacement"]:
                    product = shop.product(line["product_id"])
                    shelf = dict(product, stock=product["stock"] + (
                        qty if quantity_known and product["id"] == action["product_id"] else 0))
                    if (product["price_paise"] != line["price_paise"]
                            or (not line.get("warned_stock") and stock_check(ctx, shelf, line["qty"]))):
                        raise InvalidRecord("replacement price or stock changed")
                    pay_mode = mode if card["total_paise"] else "cash"
                    bill_id = sales.close(ctx, [(product, line["qty"])], cid,
                                          [{"mode": pay_mode, "amount_paise": card["total_paise"]}], at,
                                          label="Badle ka bill")
                record_id = ctx.db.run("""INSERT INTO counter_returns (shop_id, source_bill_id, source_item_id,
                    product_id, qty, amount_paise, mode, exchange_bill_id, ledger_id, created_at, stock_neutral)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (ctx.shop_id, card["bill_id"], item_id, action["product_id"], qty, card["returned_paise"],
                     mode, bill_id, ledger_id, iso(at), stock_neutral))
                movement = (inventory.move(ctx, action["product_id"], "reversal", qty,
                                           ref_type="customer_return", ref_id=record_id, note="Maal wapas", at=at)
                            if quantity_known and not stock_neutral else None)
                shop.emit("return_recorded", return_id=record_id, bill_id=bill_id,
                          movement_id=movement["id"] if movement else None,
                          ledger_id=ledger_id, amount_paise=card["returned_paise"])
                shop.push_undo({"feature": self.name, "return_id": record_id,
                                "label": "Saamaan badla" if stock_neutral else "Saamaan wapas"})
        except (InvalidRecord, MissingRecord):
            return Reply("Bill, daam ya stock badal gaya. Wapsi phir boliye.",
                         "बिल, दाम या स्टॉक बदल गया। वापसी फिर बोलिए।", "warn", status="failed")
        text, say = ("Badla likh diya.", "बदला लिख दिया।") if stock_neutral else ("Wapsi likh di.", "वापसी लिख दी।")
        return Reply(text, say, card=dict(card, type="returns.saved", return_id=record_id, exchange_bill_id=bill_id))

    def undo(self, ctx, entry):
        from ..engine import Reply

        shop = ctx.shop
        try:
            with shop._batch_transaction():
                row = ctx.db.one("""SELECT r.* FROM counter_returns r WHERE r.shop_id = ? AND r.id = ?
                    AND r.reverses_id IS NULL AND NOT EXISTS (
                        SELECT 1 FROM counter_returns x WHERE x.shop_id = r.shop_id AND x.reverses_id = r.id
                    )""", (ctx.shop_id, entry["return_id"]))
                if not row:
                    raise InvalidRecord("the return already changed")
                if row["exchange_bill_id"] and not sales.void(ctx, row["exchange_bill_id"]):
                    raise InvalidRecord("the replacement bill changed")
                if row["ledger_id"] and not credit.reverse(ctx, row["ledger_id"], "Wapsi radd"):
                    raise InvalidRecord("the khata return changed")
                movement = ctx.db.one("""SELECT m.id, m.qty FROM stock_movements m WHERE m.shop_id = ?
                    AND m.ref_type = 'customer_return' AND m.ref_id = ? AND m.type = 'reversal'
                    AND NOT EXISTS (SELECT 1 FROM stock_movements r WHERE r.shop_id = m.shop_id
                        AND r.ref_type = 'return_undo' AND r.ref_id = m.id
                        AND r.type = 'reversal')""", (ctx.shop_id, row["id"]))
                source = ctx.db.one("SELECT quantity_known FROM bill_items WHERE shop_id = ? AND id = ?",
                                    (ctx.shop_id, row["source_item_id"]))
                if not row["stock_neutral"] and (source is None or source["quantity_known"]):
                    if not movement or stock_check(ctx, shop.product(row["product_id"]), movement["qty"]):
                        raise InvalidRecord("the returned stock changed")
                    inventory.move(ctx, row["product_id"], "reversal", -movement["qty"],
                                   ref_type="return_undo", ref_id=movement["id"])
                reversal_id = ctx.db.run("""INSERT INTO counter_returns (shop_id, source_bill_id, source_item_id,
                    product_id, qty, amount_paise, mode, created_at, reverses_id, stock_neutral)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (ctx.shop_id, row["source_bill_id"], row["source_item_id"], row["product_id"], row["qty"],
                     row["amount_paise"], row["mode"], iso(ctx.now()), row["id"], row["stock_neutral"]))
                shop.emit("return_reversed", return_id=reversal_id, reverses_id=row["id"])
        except (InvalidRecord, MissingRecord):
            shop.push_undo(entry)
            return Reply("Saamaan ya bill badal gaya. Wapsi radd nahi hui.",
                         "सामान या बिल बदल गया। वापसी रद्द नहीं हुई।", "warn", status="failed")
        if row["stock_neutral"]:
            return Reply("Badla radd kiya.", "बदला रद्द किया।")
        return Reply("Wapsi radd ki.", "वापसी रद्द की।")


FEATURE = ReturnsFeature()
