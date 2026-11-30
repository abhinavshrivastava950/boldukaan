# BolDukaan architecture (v2)

This is the system design the code follows. It replaces the single-bill,
single-shop prototype (v1) with the layered design from the original plan:
shop-scoped data, a registry of feature modules, several open bills at once,
money in paise, and REST endpoints for every record type.

**Interfaces marked _binding_ are contracts between modules.** A module may add
to them but must not rename or remove what is listed here. If one has to
change, update this file in the same commit.

---

## 1. Rules every module keeps

1. **The parser proposes, the engine decides.** Speech recognition only
   transcribes, parsing only structures, and an AI model never writes to the
   database. The engine validates every product, customer, quantity and amount
   against the shop's own records.
2. **Money is read back before it is written** ("Ramesh ke khaate mein ₹191
   likhun?") and written only after "haan".
3. **Never guess.** An unclear name, item, quantity or amount gets one short
   question.
4. **History is append-only.** Mistakes are fixed with reversal entries,
   never by editing or deleting rows.
5. **Say "done" only after the transaction commits.** Linked writes (a sale,
   its stock movement, its khata entry) happen in one SQLite transaction.
6. **Idempotent.** A retried request (same request id) never writes twice.
7. **Shop-scoped.** Every row carries `shop_id` (or hangs off a row that does),
   and every query filters on it.
8. **No keys needed.** The app starts and every core flow works without any
   API key or `.env`. A feature that needs a key shows "key not set".
9. **Two forms of every reply:** `text` (Roman Hinglish, for the screen) and
   `say` (Devanagari, for speech).
10. **Every new table gets tests** for the happy path, the ambiguous path and
    undo.

---

## 2. Layers

```
 VOICE IN      browser speech (hi-IN, en-IN, kn-IN, ta-IN, ...)  |  Wispr Flow
               dictation into any text field  |  optional Wispr / OpenAI speech
               API (/api/stt, key-gated)  |  typed text  |  shared text (PWA)
                     │ transcript + source + language
                     ▼
 NORMALISE     lang/indic.py: any Indian script → Devanagari → Roman
               lang/langs/*: language packs map number words, units and verbs
               onto the shared vocabulary; phonetic keys (lang/normalize.py)
                     ▼
 PARSE         core rules (lang/parse.py) + each feature's detect()
               → one Parse: intent, items, customer, amount, extra{}
                     ▼
 ENGINE        engine.py (Shop): session (open bills, pending question, undo),
               confirmation, customer resolution, dispatch to features
                     ▼
 FEATURES      features/*.py — suppliers, stock, galla, upi, online, ...
 & SERVICES    services/*.py — inventory, sales, credit, analytics (shared SQL)
                     ▼
 STORE         SQLite (db.py), WAL, foreign keys on, one transaction per command
                     ▼
 REPLY         {text, say, tone, status, card, actions, link} + fresh state
                     ▼
 VOICE OUT     screen (frontend/js), speechSynthesis in the shop's language
```

---

## 3. Data model

* **Money is INTEGER paise.** Columns that hold money end in `_paise`.
  Convert at the edges only: `fmt.to_paise(rupees)` when reading speech,
  `fmt.money(paise)` / `fmt.money_say(paise)` when writing replies.
* **Quantities** are REAL in the product's own unit (`kg`, `litre`, `packet`,
  `piece`).
* **Timestamps** are ISO-8601 strings in IST (`db.iso(db.now())`).
* **Schema version** lives in `meta(key='schema_version')`. A database from an
  older version is rebuilt with fresh demo data (it only ever held demo data).

Core tables (owned by the engine):

| Table | Purpose |
|---|---|
| `shops` | id, name, owner, slug, upi_id, upi_name, pin_hash, language, is_demo, created_at |
| `products` | shop_id, name, name_hi, aliases, unit, price_paise, cost_paise, stock, reorder_level, pack_size, pack_unit, archived |
| `product_price_history` | shop_id, product_id, before_paise, after_paise, reverses_id, created_at |
| `customers` | shop_id, name, name_hi, phone, credit_limit_paise (NULL = shop default), public_token, created_at |
| `bills` | shop_id, customer_id, status (`closed`, `void`), total_paise, label, created_at, voided_at |
| `bill_items` | bill_id, product_id, qty, unit_price_paise, line_paise |
| `bill_payments` | bill_id, mode (`cash`, `upi`, `udhaar`), amount_paise, ref — one bill can be split |
| `ledger` | shop_id, customer_id, type (`credit`, `payment`, `reversal`), amount_paise, delta_paise, pay_mode, ref, bill_id, note, reverses_id, reversed, created_at |
| `stock_movements` | shop_id, product_id, type (`sale`, `stock_in`, `adjust`, `reversal`), qty (signed), ref_type, ref_id, note, created_at |
| `voice_commands` | shop_id, request_id (UNIQUE per shop), heard, source, language, intent, confidence, status, reply, result_json, created_at |
| `kv` | shop_id, key, value — session state (open bills, pending question, undo stack) |
| `meta` | key, value — schema_version |

Feature tables are created by the feature that owns them (section 5) and
follow the same rules: `shop_id`, `_paise` money, append-only history.

---

## 4. The engine session

Per shop, in `kv`:

* **Open bills** — several customers can be served at once.
  `{"active": "b2", "order": ["b1", "b2"], "bills": {"b1": {"id": "b1", "label": "Bill 1", "customer_id": null, "lines": [...]}}}`
  Spoken: "naya bill" / "agla customer" (open a new bill), "Sunil ka bill" (open
  or switch to Sunil's bill), "pehla bill" / "Ramesh wala bill" (switch),
  "Maggi do se ek kar do" (change one line), "kitna hua" (the running total).
  State exposes the list as `open_bills` and the current bill as `active_bill`
  (also available as `bill` for the counter screen).
* **Split payment** — "dedh sau UPI, baaki Ramesh ke khaate mein" closes the
  active bill with `bill_payments` rows for UPI ₹150 and udhaar for the rest,
  after one read-back. Stock is deducted once.
* **Pending question** — one at a time: `confirm`, `choose`, `name`, `price`, `fallback`, `fallback_amount`,
  or `feature` (a feature's own follow-up question).
* **Undo stack** — "galat ho gaya" reverses the last entry with reversal rows.

---

## 5. Feature registry (_binding_)

Each feature is one module `backend/app/features/<name>.py` that exposes
`FEATURE = <its Feature instance>` and is listed (one line) in
`features/__init__.py` `BUILTIN`. `features.load()` imports and registers them
once per process. Intents of a feature are named `<feature>.<op>` (for example
`supplier.report`). Money passed to hooks is in paise (`balance()` returns
paise; `confirm_notes` gets `action["amount_paise"]`).

```python
class Feature:
    name: str = ""                       # "supplier"
    schema: str = ""                     # CREATE TABLE IF NOT EXISTS ... (run at startup)
    concepts: dict[str, list[str]] = {}  # extra vocabulary -> tags (Roman, English, Devanagari)
    priority: int = 100                  # lower = asked earlier in detect()
    router = None                        # optional fastapi.APIRouter, mounted at /api/<name>

    def detect(self, u: Utterance) -> Parse | None: ...
    def handle(self, ctx: Ctx, p: Parse) -> Reply | None: ...       # intents "<name>.<op>"
    def answer(self, ctx: Ctx, pending: dict, p: Parse) -> Reply | None: ...  # our own follow-up question
    def still_relevant(self, ctx: Ctx, pending: dict) -> bool: ...  # recheck before resuming
    def confirmed(self, ctx: Ctx, action: dict) -> Reply: ...       # after "haan" on our action
    def undo(self, ctx: Ctx, entry: dict) -> Reply: ...             # "galat ho gaya" on our entry
    def seed(self, ctx: Ctx, t0) -> None: ...                       # demo data for the demo shop
    def state(self, ctx: Ctx) -> dict | None: ...                   # -> state["features"][name]
    def on_event(self, ctx: Ctx, event: str, data: dict) -> None: ...   # see events below
    def confirm_notes(self, ctx: Ctx, action: dict) -> list[tuple[str, str]]: ...  # extra read-back lines
    def line_check(self, ctx: Ctx, product: dict, qty: float) -> tuple[str, str] | None: ...  # warning before adding
    def reminder_extras(self, ctx: Ctx, customer: dict, due_paise: int) -> dict: ...  # {"text": str, "links": [..]}
```

**`Utterance`** (what `detect` sees): `text`, `tokens`, `words` (tokens that
are not separators), `tags` (all concept tags, including every feature's
`concepts`), `core` (the core parser's `Parse`), `m` (the `Matcher` for this
shop's products and customers), `language`.

**Who wins:** the core parser runs first. Then features are asked in priority
order. A feature's `Parse` wins if it sets `p.extra["strong"] = True` (its
trigger words are unmistakable, e.g. "supplier", "galle mein", "bijli ka
bill"), or if the core intent is `unknown`. Every feature must keep
`python -m app.eval` at 100% on the shared phrase file: a detector that steals
a core phrase is a bug.

**`Parse.extra`** is a free dict for the feature's own fields.

**Line checks.** Before adding items to an open bill, the engine calls every
feature's `line_check` with the product row and the resulting line quantity in
the product's own unit. A returned `(text, say)` warning is included in “Phir bhi bill banaun?”
and the engine waits for confirmation before adding any lines.

**`Ctx`**: `shop` (the engine), `db`, `shop_id`, `now()`.

**Engine helpers a feature may call** (`ctx.shop.*`):

| Helper | Does |
|---|---|
| `products()`, `product(pid)`, `customers()`, `customer(cid)` | read this shop's records |
| `balance(cid) -> int` | khata balance in paise |
| `confirm(action, text, say, card=None) -> Reply` | read back and wait for "haan"; then `feature.confirmed(ctx, action)` runs. `action` must contain `"feature"` and `"op"`. |
| `resolve_customer(p, action, confirm=True) -> Reply` | the shared "kaun se Sunil?" / "naya khata kholun?" flow; when the customer is known, `action["customer_id"]` is set and the action continues to `confirm` (or straight to `confirmed`) |
| `ask(feature, kind, text, say, data, options=None) -> Reply` | store a feature question; the next utterance goes to `feature.answer` |
| `push_undo(entry)` | `entry` contains `"feature"` and `"label"`; "galat ho gaya" calls `feature.undo` |
| `close_bill(bill_id_or_active=None, *, payments) -> int` | After read-back, close a specific open bill or the active bill and return the persisted bill ID. Each payment has `mode`, `amount_paise` and optional `ref`. A nonactive close keeps the current bill selected. Invalid or stale payments fail without writing. |
| `close_confirmed_paid_bill(mode, bill_id, total_paise, ref=None) -> Reply` | Close a reviewed cash or UPI bill with a single payment. A missing bill or changed total returns a failed reply and leaves the bill unchanged. |
| `record_confirmed_payment(customer_id, amount_paise, pay_mode, note, ref=None) -> int` | After read-back, record a validated khata payment and return the ledger ID. The payment keeps its reference and joins the normal undo stack and event stream. `record_payment` is an alias. |
| `record_confirmed_payments(payments) -> list[int]` | After a batch read-back, record the payments atomically and return ledger IDs in input order. Each payment contains `customer_id`, `amount_paise`, `pay_mode` and optional `note` and `ref`. One undo reverses the batch. |
| `emit(event, **data)` | tell every feature's `on_event` (same transaction) |

**Events** carry IDs of persisted records. `bill_closed` carries `bill_id`,
`payments`, `movement_ids` and the `ledger_id` for udhaar. `bill_voided` carries
the original `bill_id` and the reversal `movement_ids` and `ledger_ids`.
`credit_written` and `payment_recorded` carry `ledger_id`, `customer_id`,
`amount_paise`, `pay_mode`, `ref` and `bill_id` when linked to a bill.
`stock_changed` carries `movement_id`, `product_id`, `qty`, `type` and `bill_id`
for bill movements. Features may emit their own
(`supplier_reported`, `drawer_counted`, `upi_matched`, ...).

**`Reply`** (_binding_): `text`, `say`, `tone` (`ok`, `ask`, `warn`, `error`),
`status` (`done`, `asked`, `failed`), `actions` (buttons:
`{"label", "send"}`), `link` (`{"label", "url"}`), `highlight`, and **`card`**:
`{"type": "<feature>.<kind>", ...}` — structured data the screen renders
(a review card, a breakdown, a QR). The screen falls back to `text` when it
has no renderer for a card type.

---

## 6. API

| Endpoint | Purpose |
|---|---|
| `POST /api/command` | `{text, source, language, id}` → reply + state. `source`: `voice`, `text`, `chip`, `button`, `flow`, `share`, `stt`, `offline` |
| `GET /api/state` | everything the counter screen shows, plus `features` |
| `GET /api/config` | what is switched on (keys present or not, languages, voice providers) |
| `POST /api/reset` | rebuild the demo shop |
| `GET /api/dashboard/summary` | today's sales, product count, low stock, total udhaar, recent activity |
| `GET/POST /api/products` | list / add products |
| `POST /api/inventory/movements` | stock in or adjust (append-only) |
| `GET /api/sales`, `GET /api/sales/summary` | bills and totals for a period |
| `GET /api/customers`, `GET /api/customers/{id}` | khata list and one customer's ledger |
| `POST /api/credits` | credit or payment ledger entry |
| `POST /api/bills`, `POST /api/bills/{id}/activate` | open or switch the counter's active bill |
| `GET/POST /api/shops`, `POST /api/shops/{id}/select` | list shops, create an empty shop, or select a shop by cookie |
| `POST /api/shops/current/pin`, `POST /api/unlock` | set or clear the selected shop's PIN, or unlock its khata |
| `/api/<feature>/...` | each feature's own router |

Sales history and totals accept inclusive `start` and `end` calendar dates in
IST. Sales history returns `bills` and accepts `limit` and `offset`. The
summary also accepts `days` for a daily series including dates with no sales.

For a credit or payment, send `{customer_id, type, amount_paise, pay_mode}`
to `POST /api/credits` and present the `202` reply to the shopkeeper. After
they confirm it, post `{confirmation_id}` to the same endpoint within ten
minutes. The confirmation returns `201` after the ledger and undo entry
commit. The same idempotency key may identify both steps.

Use `request.state.shop` in mounted feature API handlers for the selected
shop. The shared inventory, sales, credit and analytics services take a
`Ctx`. Call write services inside the current database transaction so their
events commit with the writes. A feature that already read back a paid bill
can close it with `shop.close_confirmed_paid_bill(mode, bill_id, total_paise, ref=None)`.
For an as-of drawer report, `credit.payment_entries` and
`sales.payment_entries` take `(db, shop_id, start, end, pay_mode=...)`. They
return traceable khata and bill payments through the inclusive cutoff, taking
reversals and voids into account at that cutoff. The drawer report's
`lines.payouts` includes both cash expenses and direct cash payouts.

Writes through REST follow the same validation as voice and accept an
`Idempotency-Key` header.

### 6.1 Screen-facing contracts (_binding_)

**Multi-entry close review** — the engine passes parsed rows to Galla and
returns `card.type = "galla.close_review"`, also available at
`state.pending.card`. The card has `rows`, `pending_id`, `ready`,
`problems`, `unresolved`, and `row_meta`. Rows contain `id` (1-based,
in spoken order), `kind`, `amount_paise`, `note`, `customer_id`, and
`customer_name`. Kinds are `opening`, `payout`, `cash_repayment`, `count`,
`owner_cash`, and `supplier_refund`. Display labels, missing fields and
suggested customers are keyed by row ID in `row_meta`. A matching opening
float stays in the review and is reused. A changed float shows both
amounts so the shopkeeper can review the correction.

Confirmation posts the rows in one transaction, recording the count after
its inputs. One undo reverses the entries and the saved close.

The open review accepts corrections such as `260 nahi 250`,
`Ramesh nahi Mohan`, and `dusri entry 250 karo`. Screen controls may send
`entry 2 250` or `entry 3 khata Mohan Lal` through the same command endpoint.
Each applied correction reads back the draft and issues a new confirmation
ID. An ambiguous correction keeps the review open and asks for the row number
or full customer name.

**Inline voice corrections** — a correction inside the original utterance
updates the affected name, amount or quantity before intent parsing.
For example, `Ramesh, nahi Mohan ko 200 udhaar` reads back Mohan's account
and `do kilo, nahi teen kilo cheeni` adds 3 kg. The original transcript
remains in the command history.

**Chained commands** — submit the transcript after the wake word to
`POST /api/command`. A chain starts with a screen command, followed by
clauses separated by pauses represented as punctuation or by words such as
`phir`. For `khata kholo, Ramesh ka hisaab dikhao, reminder bhejo`, the last
clause uses the exact account from that balance query. The response has
`intent = "command_chain"`, the last view in `reply.navigate`, combined spoken
and display text, and the last step's actions, link, card, and status.
Execution stops at a question, a failed command, or a link awaiting action.
An open review needs its own answer, even if the chain includes `haan`.

The screen builds against these shapes; the backend owner implements them.
Money is always `*_paise` (integers).

**Voice navigation** — a bare screen name or an exact open/show phrase produces
`nav.<view>` with `reply.navigate` set to the view ID. View IDs are
`counter`, `khata`, `stock`, `requests`, `suppliers`, `galla`, `upi`,
`online`, `bills`, `activity` and `settings`. A navigation command preserves
the pending read-back. Customer-specific khata queries and storefront share
commands keep their usual replies.

**Pending voice questions** — a new command can run while a question is open.
The engine keeps up to three earlier questions per shop and re-asks the most
recent one when the new command finishes. Features can discard a suspended
question when its record has already been resolved. “Haan”, “nahi” and “chhodo”
apply to the current question. Questions expire two minutes after they are asked.

**Voice prices and clarification** — a `set_price` command reads back the
item, price and unit before saving. A named price can answer an outstanding
price question. A bare answer such as “30 rupaye kilo” also works when that
question is open. The read-back states the original quantity and line total
before adding it to the bill. An unclear answer keeps the price question open.
Undo appends a reversal and restores the prior price or archives a newly
priced item. Unclear utterances echo the transcript and offer contextual
`actions` for the shopkeeper to choose from.

**Open bills** — in `GET /api/state` and every command reply:

```json
"bills": {"active": "b2",
          "list": [{"id": "b1", "label": "Bill 1", "customer_id": null, "customer_name": null,
                    "count": 2, "total_paise": 10400},
                   {"id": "b2", "label": "Ramesh", "customer_id": 1, "customer_name": "Ramesh Kumar",
                    "count": 0, "total_paise": 0}]}
```

`"bill"` stays the **active** bill (`items`, `total_paise`, `count`) and gains
`id` and `label`. Buttons: `POST /api/bills` opens a new bill and makes it
active; `POST /api/bills/{id}/activate` switches. Both return the full state.

**Split payment read-back** — the confirm reply carries
`card = {"type": "bill.split", "bill_id": "b1", "total_paise": 19100,
"payments": [{"mode": "upi", "amount_paise": 15000},
{"mode": "udhaar", "amount_paise": 4100, "customer_id": 1, "customer_name": "Ramesh Kumar"}]}`.

**Closed cash memo** — a successful checkout returns
`card = {"type": "bill.closed", "bill_id": 42, "payment": "paid"}`. The ID is
the saved bill ID. `payment` is `paid` for cash or UPI, `udhaar` for a
credit-only bill, or `split` for multiple payment modes. A read-back uses its
own card or text until checkout succeeds.

**Command events** — every command result includes an `events` list in the
order emitted. A command with no events returns `[]`. An idempotent retry
replays the recorded list with the same saved IDs. Checkout emits:

```json
{"type":"bill_closed","bill_id":42,"status":"split","total_paise":19100,
 "payments":[{"mode":"upi","amount_paise":15000},{"mode":"udhaar","amount_paise":4100}]}
```

`status` uses the same values as the closed cash memo's `payment` field.
`bill_voided` carries `bill_id`. Ledger events can include `ledger_id`,
`bill_id`, `amount_paise` and `pay_mode`. Stock events include
`movement_id`, `product_id`, `qty`, `movement_type` and `bill_id` when
linked to a bill. Feature events carry their type and allowlisted numeric
record IDs. The event list omits customer IDs, names, notes, tokens and
payment references. A PIN-locked command exposes counter events only.

**Sales by day** — `GET /api/sales/summary?days=7` →
`{"days": [{"date": "2026-11-23", "total_paise": 412000, "bills": 31, "cash_paise": 0, "upi_paise": 0, "udhaar_paise": 0}, ...]}`
oldest first, one entry per day including zero days.

**Day-close payment traces** — use
`credit.payment_entries(db, shop_id, start, end, *, pay_mode=None)` for khata
repayments. Pass `"cash"` or `"upi"` to select a mode. The inclusive cutoff
excludes repayments reversed by then. For currently closed bills,
`sales.payments_by_mode(db, shop_id, start, end)` gives `cash_paise`,
`upi_paise`, `udhaar_paise` and trace entries.

**Home Today** — for the unlocked shop, `state.features.galla.today` is:

```json
{"basis":"count","sales_paise":580000,"cash_sales_paise":410000,"upi_sales_paise":170000,
 "udhaar_given_paise":80000,"collected_paise":60000,"expenses_paise":20000,
 "counted_cash_paise":420000,"expected_cash_paise":null,"bills_count":0,
 "estimate":true,"updated_at":"2026-11-29T19:00:00+05:30"}
```

`basis: "count"` and `estimate: true` mean a confirmed count and recorded opening
float support a cash plus UPI sales estimate. Otherwise `basis: "bills"` and
`estimate: false` report closed bills, including billed udhaar in `sales_paise`.
`counted_cash_paise` is null before a count. `expected_cash_paise` is null when
there are no bills or no opening record for a drawer comparison. `collected_paise`
includes cash and UPI khata repayments. `updated_at` is the IST reporting cutoff.

**Close today** uses `state.features.galla.close_today` for the active shop.
`day` is the IST business date. `draft` exposes a saved review ID and
projected evidence. `record` is the saved close for that date and
`updated_evidence` shows newer UPI details pending reconciliation.
`yesterday` provides the preceding day's saved record. A `galla.close_review`
card gives numbered editable rows and one confirmation. On confirmation the
drawer, khata and close entries post together and share one undo.

Close evidence includes signed cash lines with source entries, sale and
old-udhaar parts of each UPI receipt, unclassified UPI, new udhaar and open
questions. Only classified sales UPI enters the paid-sales estimate.
`galla.close_saved` carries the dated record and its original version when
showing a statement correction. A statement-only entry remains a question
until it is recorded and classified. Confirmed corrections append a revision.
An opening row matching today's float reuses the original entry. A different
amount appends an opening revision. Reversing the close restores the original
active opening and reverses all rows written by that close.
Both cards expose the UPI controls' receipt rows at
`estimate.lines.upi_received.entries`. Each row includes `receipt_id`,
`classification_id`, `sale_paise`, `old_udhaar_paise`, and `unclassified_paise`.

`state.features.upi.today` supplies the corresponding UPI receipt detail as
`{received_paise, khata_paise, unassigned_paise}`. Range traces come from
`upi.received_entries(ctx, start, end)` and range totals from
`upi.upi_totals(ctx, start, end)`.

**UPI QR** — `GET /api/upi/qr.svg?amount_paise=19100&note=Bill%20b1`
returns `image/svg+xml` for `upi://pay?...` with the shop's UPI ID (404 with
`{"error": "upi id not set"}` when none is saved). `state.features.upi =
{"configured": true, "upi_id": "...", "payee": "..."}`. Reply card
`{"type": "upi.qr", "amount_paise": 19100, "upi_url": "upi://pay?...", "svg_url": "/api/upi/qr.svg?..."}`.
An unconfigured demo shop shows a sample card with `demo: true`, `upi_url: null`,
and `svg_url: "/api/upi/demo-qr.svg"`. This QR encodes sample text.

**Shops and PIN** — `GET /api/shops`; `POST /api/shops`
`{name, owner}` creates an empty shop and selects it; `POST /api/shops/{id}/select`
(sets a cookie); `POST /api/shops/current/pin` `{pin}` sets or clears the PIN;
`POST /api/unlock` `{pin}`. `state.shop = {"id", "name", "owner", "slug",
"pin_set": bool, "locked": bool}`; while `locked`, khata balances and
customer details are left out of the state.

---

### Deploying on the internet

Set `PUBLIC_ORIGIN` to the public HTTPS origin used in storefront and khata
share links. An empty value produces same-origin relative links.

At the public reverse proxy, allow the storefront and order pages under
`/dukaan/`, customer statement links under `/khata/`, and their static assets.
Keep the owner screen and `/api/` behind authenticated access or a private
network. Turn on the owner PIN for each live shop. The PIN protects the
counter's khata views and payment breakdowns. The proxy controls access to
the owner API. After five failed unlocks for the same shop and client, the
API returns `429` with `Retry-After` until a 60-second cooldown ends.

Configure the proxy's allowed hosts and trust forwarded client addresses
only from that proxy so PIN throttling identifies the client. Uvicorn
access logs are disabled in Docker. Omit or redact `/khata/` token paths
from proxy and hosting logs as well.

## 7. Screen (_binding_)

Plain HTML, CSS and ES modules, no build step.

```
frontend/index.html         the shell
frontend/styles.css         design system: tokens, components, patterns
frontend/css/<name>.css     one file per feature, tokens only
frontend/js/app.js          boot, state, command loop
frontend/js/registry.js     registerCard / registerView / registerPanel
frontend/js/features/<name>.js   one file per feature, imported by features/index.js
frontend/js/voice/*.js      speech in/out, Wispr Flow, hands-free
```

```js
registerCard(type, (card, ctx) => HTMLElement)          // renders reply.card
registerView({ id, label, labelHi, icon, order, render: (state, ctx) => HTMLElement, badge })
registerPanel({ id, slot, order, render: (state, ctx) => HTMLElement })  // slot: "home" | "counter"
// ctx: send(text, {source}), api(path, init), speak(say), navigate(viewId), toast(text, tone), state()
```

Components use the shared classes from `styles.css` (`card`, `card-head`,
`card-title`, `pill`, `btn`, `btn--primary`, `tiles`, `tile`, `num`, `empty`,
`table`) and only `var(--token)` colours, so the design system restyles every
feature at once.

---

## 8. Voice providers

| Provider | Needs | Notes |
|---|---|---|
| Browser speech recognition | Chrome or Edge, internet | default; language chosen in the app |
| Wispr Flow dictation | Wispr Flow app (Windows: hold Ctrl + Win; Android: Flow bubble) | Flow types into any BolDukaan text field; the app shows what it understood before anything is saved |
| Wispr / OpenAI speech API | server-side key in `.env` | optional; `/api/stt` answers "key not set" without one |
| Typed or shared text | nothing | always works, also offline (queued, replayed with the same request id) |

In the app, **Ctrl + Space** opens the voice bubble on every screen.

---

## 9. Modules

* engine, db, services, core parser, REST, shops
* language packs, Indian scripts
* `features/supplier` — supplier deals, shortfalls, follow-up, resolution
* `features/upi`, `features/online`, `features/score` — UPI QR and links, UPI inbox and matching, shop page, customer khata page, Dukaan score
* `features/stock`, `features/requests` — stock in, purchases, reorder, customer requests, best sellers
* `features/galla`, `features/expenses`, `features/insights` — cash drawer, expenses, day summary, credit limit, receipt trace
* screen shell, views, cards
* voice, Wispr Flow, hands-free, offline app
* design system
