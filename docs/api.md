# BolDukaan HTTP API

Examples were captured from the running app at `http://127.0.0.1:8103` on revision `faca28a`, using an in-memory demo database. Response excerpts omit some fields. IDs, dates, totals and generated tokens vary with shop state.

Prices and amounts ending in `_paise` are integers. For example, ₹12.50 is `1250`. Some counter fields also carry legacy rupee values. Quantities can be fractional and use the item's unit. Timestamps are ISO 8601 with an IST offset and date filters are IST calendar days.

## Counter and configuration

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/health` | | `200` with `{"ok":true}`. |
| `GET /api/config` | Selected shop cookie is optional. | `200` with `shop_name`, `language`, `version`, `speech.browser`, `ai_fallback_key_set`, and `languages`. Each language has `code`, `label`, `name`, and `tts`. |
| `GET /api/state` | Selected shop cookie is optional. | `200` with the current [counter state](#counter-state). |
| `POST /api/command` | JSON with `text` and optional `source`, `language`, `id`, and `pending_id`. | `200` with the command result and counter state. See the example below for domain-level confirmation and failure responses. |
| `POST /api/reset` | Empty body. Select the demo shop and unlock it if it has a PIN. The optional query uses `mode=default` for the standard seed and `mode=no_bills` for the judge tour with zero itemised sales for the current day. | `200` with reseeded state. Removes the demo shop's records and requests, clears its PIN, and leaves other shops' data intact. Returns `409` for another shop. Idempotency keys are scoped to the reset mode. |

The app serves the counter at `GET /`, Swagger UI at `GET /api/docs`, its redirect helper at `GET /docs/oauth2-redirect`, and the JSON schema at `GET /openapi.json`. The public HTML routes are described [below](#public-pages).

### Commands and follow-up questions

- `text` is required and capped at 500 characters. Send the transcript or typed command.
- `source` defaults to `text`. Supported values are `voice`, `text`, `chip`, `button`, `flow`, `share`, `stt`, and `offline`.
- `language` is nullable and accepts a language tag such as `hi-IN` or `kn-IN`, up to 35 characters. Use the codes in `GET /api/config`.
- `id` is a nullable client request ID, up to 64 characters. Use a fresh ID for each new command and reuse it when retrying that command.
- `pending_id` is nullable, up to 64 characters. When a server action includes one, send it along with the action's `send` value. A changed or cleared confirmation returns the intent `stale_confirmation` with `status: "failed"`.

```bash
curl -sS http://127.0.0.1:8103/api/command \
  -H 'Content-Type: application/json' \
  -d '{"text":"Sharma wale ne Surf ke das ke saath do free bole the. 960 rupaye ka bill hai, lekin das hi aaye.","source":"flow","language":"hi-IN","id":"supplier-review-1"}'
```

The demo returns an `asked` result with `intent: "supplier.report"` and this excerpt:

```json
{
  "ok": true,
  "intent": "supplier.report",
  "status": "asked",
  "reply": {
    "text": "Sharma Traders, Surf: 12 packet aane the, 10 packet aaye, 2 packet baaki. Bill ₹960. Ref nahi diya. Har packet ka daam vaade par ₹80, mili ginti par ₹96. Likhun?",
    "say": "शर्मा ट्रेडर्स, सर्फ। 12 पैकेट आने थे, 10 पैकेट आए। 2 पैकेट बाकी। बिल 960 रुपये। लिखूँ?",
    "tone": "ask"
  },
  "actions": [{"label": "Haan ✓", "send": "haan"}, {"label": "Nahi", "send": "nahi"}],
  "events": [],
  "card": {
    "type": "supplier.review",
    "promised_qty": 12,
    "received_qty": 10,
    "pending_qty": 2,
    "total_paise": 96000,
    "quoted_unit_paise": 8000,
    "received_unit_paise": 9600,
    "reference": null
  }
}
```

Preserve the shop selection across commands. Send `{"text":"haan","source":"button","id":"supplier-save-1"}` in a new request after the shopkeeper confirms. A saved supplier note returns a `supplier.saved` card. The command `Sharma ko message bhejo` returns a WhatsApp draft in `link`.

The full command envelope contains the following fields.

| Field | Meaning |
| --- | --- |
| `ok`, `status` | `status` is `done`, `asked`, or `failed`. A reply awaiting a decision has `ok: true` and `status: "asked"`. A command-level failure generally arrives as HTTP `200` with `ok: false`. |
| `intent`, `confidence`, `heard` | Parsed operation, confidence from 0 to 1, and the submitted text after trimming. |
| `filtered` | Counter asides removed before parsing, in transcript order. A `chatter_noise` result means the entire utterance was conversation and made no record changes. |
| `reply` | `{text, say, tone}`, with `navigate` set to the view ID for a navigation command. Display `text` and use `say` for speech. `tone` is `ok`, `ask`, `warn`, or `error`. |
| `actions` | Buttons with `label`, `send`, and sometimes `pending_id`. |
| `link`, `highlight` | `link` is `null` or `{label, url}`. Open draft links on the user's click. `highlight` is `null` or an object with a `type` and optional `id`. |
| `card` | `null` or typed data with a `type` such as `bill.split`, `supplier.review`, or `upi.qr`. Render `reply.text` as the fallback. |
| `events` | Public command events in emission order. See [architecture §6.1](architecture.md#61-screen-facing-contracts-binding) for the cash memo and payment shapes. |
| `state` | The same shape as `GET /api/state`. |

### Counter state

| Key | Shape |
| --- | --- |
| `shop` | `{id, name, owner, slug, language, is_demo, pin_set, locked}`. SQLite serializes `is_demo` as `0` or `1`. |
| `bill`, `active_bill` | Both carry the active bill. Each has `id`, `label`, `customer_id`, `customer_name`, `count`, `items`, `total_paise`, and legacy rupee `total`. The customer fields are nullable. |
| `open_bills` | Full bill objects in counter order. |
| `bills` | `{active, list}`. `active` is an open bill ID such as `"b3"`. Each entry in `list` has `id`, `label`, `customer_id`, `customer_name`, `count`, and `total_paise`. |
| `pending` | `null` or `{kind, prompt, options}`. Kinds include `confirm`, `choose`, `name`, `price`, and `feature`. The options use the command action format. |
| `today` | `sales_total_paise`, `cash_total_paise` (cash and UPI received at checkout), `bills_count`, `udhaar_given_paise`, and `collected_paise`, with legacy rupee aliases for the money fields. |
| `khata` | `total_outstanding_paise`, legacy `total_outstanding`, `customer_count` (all saved customer accounts, including zero-balance accounts), and `customers` with nonzero balances. Positive `balance_paise` means the customer owes the shop. |
| `low_stock` | Rows with `id`, `name`, `stock`, `unit`, and `reorder_level`. |
| `activity` | Up to 15 recent commands, newest first, with `id`, `at`, `heard`, `source`, `language`, `intent`, `confidence`, `status`, and `reply`. |
| `features` | Map of feature state described [below](#features). Treat each entry as optional. |

Open bill items include the counter line `id`, `product_id`, names, `qty`, `unit`, `qty_label`, `unit_price_paise`, `line_paise`, and legacy rupee `unit_price` and `line_total`. A bill line ID and an open bill ID belong to the counter session. A closed bill in sales history has a numeric record ID.

After opening a second bill, the demo state included this `bills` object:

```json
{
  "active": "b3",
  "list": [
    {"id": "b2", "label": "Bill 2", "customer_id": null, "customer_name": null, "count": 0, "total_paise": 0},
    {"id": "b3", "label": "Bill 3", "customer_id": null, "customer_name": null, "count": 0, "total_paise": 0}
  ]
}
```

A captured split-payment read-back used this card:

```json
{
  "type": "bill.split",
  "bill_id": "b3",
  "total_paise": 19100,
  "payments": [
    {"mode": "upi", "amount_paise": 15000},
    {"mode": "udhaar", "amount_paise": 4100, "customer_id": 1, "customer_name": "Ramesh Kumar"}
  ]
}
```

## Shops, PIN and cookies

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/shops` | | `200` with `{shops, selected_id}`. Each shop lists its ID, name, owner, slug, language, demo flag, and whether it has a PIN. |
| `POST /api/shops` | `{name, owner}`, each 1–100 characters. | `201` with the new empty shop's state and a selection cookie. |
| `POST /api/shops/{shop_id}/select` | Empty body and numeric shop ID. | `200` with the selected shop's state and a selection cookie. Unknown shop IDs return `404`. |
| `POST /api/shops/current/pin` | `{pin}` as a string of 4–8 digits. Use `{"pin":null}` to clear it. Requires the current shop to be unlocked. | `200` with state. Issues or clears the unlock cookie. |
| `POST /api/unlock` | `{pin}` for the currently selected shop. | `200` with unlocked state and the unlock cookie when the shop has a PIN. Wrong PIN returns `403`. After five failed attempts for the same shop and client, subsequent attempts return `429` with `Retry-After` in seconds until the 60-second cooldown ends. |

The signed `boldukaan_shop` cookie selects the shop. The app defaults to demo shop ID 1 when a valid selection is absent. The signed `boldukaan_unlock` cookie is tied to the current shop and PIN for up to eight hours. Both are HttpOnly and are Secure over HTTPS. Selection uses SameSite=Lax and unlock uses SameSite=Strict. Preserve these cookies when calling the API from a client. The PIN is a shop-level khata lock. Protect the counter API at the deployment boundary if the app is Internet-facing.

When locked, `/api/state` returns `khata: {"locked":true,"customers":[]}`, empty `activity` and `features`, anonymized customer bills, and reduced `today` totals. Protected REST routes and most feature routes return `423`. UPI QR and the Online catalog remain readable. A blocked voice or typed operation appears as a failed command reply. Public storefronts and token links use their own access rules.

## Inventory, sales and khata REST

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/dashboard/summary` | | `200` with `today`, `product_count`, `low_stock`, and `khata_locked`. An unlocked response also includes `total_outstanding_paise` and `recent_activity`. |
| `GET /api/products` | | `200` with `{products}` for the selected shop. |
| `POST /api/products` | Required `name`, `unit`, and integer `price_paise`. Optional `name_hi`, `aliases`, `cost_paise`, `stock`, `reorder_level`, `pack_size`, and `pack_unit`. Units are `kg`, `litre`, `packet`, and `piece`. A pack unit is `kg` or `litre`. | `201` with the product. Positive opening stock creates a stock movement. |
| `POST /api/inventory/movements` | `{product_id,type,qty,note?}`. `type` is `stock_in` for a positive addition or `adjust` for a signed change. | `201` with the movement and resulting `stock`. |
| `GET /api/sales` | Optional inclusive `start` and `end` as `YYYY-MM-DD`. `limit` is 1–200 and defaults to 100. `offset` defaults to 0. | `200` with `{bills}`, newest first. Bills include `items`, totals, and status such as `closed` or `void`. When unlocked they also include `payments` and customer identity. |
| `GET /api/sales/summary` | Either optional `start` and `end` or `days` from 1 to 366. | `200` with `{sales_total_paise,bills_count}` and, when unlocked, `payments_paise` for a period. A daily series returns `{days}`, oldest first, including zero-sale days. Summaries count closed bills. |
| `POST /api/bills` | Empty body. | `200` with an empty bill opened and selected in the returned state. |
| `POST /api/bills/{bill_id}/activate` | An open bill ID from `state.bills.list`, such as `b3`. Empty body. | `200` with the new active bill in state. |
| `GET /api/customers` | Requires unlocked khata. | `200` with `{customers}`, each with `id`, names, `balance_paise`, legacy `balance`, `last_activity`, and `days_since`. |
| `GET /api/customers/{cid}` | Numeric customer ID in the selected shop. Requires unlocked khata. | `200` with `{customer,entries}`. The customer includes nullable `phone`. The ledger includes `type`, `amount_paise`, signed `delta_paise`, `running_balance_paise`, `pay_mode`, `note`, timestamps and reversal metadata. |
| `POST /api/credits` | A new credit/payment review or `{confirmation_id}`. Requires unlocked khata. | `202` with a read-back for a new entry, or `201` with the result after confirmation. |

Each day in `GET /api/sales/summary?days=2` has `date`, `total_paise`, and `bills`. The unlocked response also includes `cash_paise`, `upi_paise`, and `udhaar_paise`. For example, one returned row was:

```json
{"date":"2026-11-29","total_paise":127900,"bills":6,"cash_paise":126500,"upi_paise":1400,"udhaar_paise":0}
```

### Review and confirm a ledger entry

1. Post the customer, type and amount to `/api/credits`. For example, `{"customer_id":1,"type":"payment","amount_paise":5000,"pay_mode":"cash"}` requests a ₹50 payment. Credits use `udhaar` and payments use `cash` or `upi`. `pay_mode` defaults to `udhaar` for a credit and `cash` for a payment. An optional `note` is limited to 500 characters.
2. Present the `202` response's `reply` to the shopkeeper. The demo response said “Ramesh Kumar se ₹50 jama karun? Baaki ₹400 bachega.” Save the returned `confirmation_id`.
3. After confirmation, post only `{"confirmation_id":"<confirmation-id>"}` to the same route within ten minutes. A successful save returns `201` with `status: "done"` and the resulting read-back. An expired or consumed confirmation returns `410` unless the client replays a previously saved idempotent confirmation.

## Features

UPI, Online and Importer mount feature-specific HTTP routes. The other features are exposed through the command, state and reply-card contracts below. The [feature phrase corpus](../backend/tests/phrases_features.tsv) has more supported command examples.

| Feature | Interface | Example command |
| --- | --- | --- |
| Supplier | `features.supplier` contains `suppliers` and `issues`. Issues carry quantities, status, due date and reference. Cards include `supplier.review`, `supplier.saved`, and `supplier.pending`. | `Sharma se kya lena baaki hai?` |
| UPI | [UPI routes](#upi). `features.upi` has `configured`, nullable `upi_id`, `payee`, `demo`, and recent `inbox` entries. | `QR dikhao` on a nonempty bill returns `upi.qr` with `amount_paise`, `upi_url`, and `svg_url` when payment is configured, or a sample card for the demo. |
| Online | [Online routes](#online). `features.online` has the public shop `url` and an owner-side list of customer IDs and names. | `Dukaan online karo` returns `online.share`. |
| Score | `features.score` has today's missions and points, weekly totals, and current/longest streaks. Preparing a supplier WhatsApp draft records the follow-up activity. | `Aaj ka score` or `आज का स्कोर।` returns `score.summary`. |
| Stock | `features.stock` has `products`, `reorder`, and `purchases`. Inventory also has the core REST routes above. | `Kal kya mangwana hai` |
| Requests | `features.requests` has `open` and `ready` customer requests. | `Customers ke liye kya mangwana hai` |
| Galla | `features.galla` has the current period, drawer `lines`, `expected_paise`, and `latest_count`. | `Galle mein 900 hai, hisaab milao` returns `galla.count`. |
| Expenses | `features.expenses` has today's `entries` and `total_paise`. | `Bijli ka bill dedh hazaar` |
| Insights | Command reply cards for summaries, dues and receipt tracing. | `Din ka hisaab` returns `insights.day`. |
| Importer | [Importer routes](#importer) for optional photo recognition and batch review. | `Purani khata daalni hai` returns `importer.open`. |

### UPI

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/upi/qr.svg` | Query `amount_paise` as a positive integer and optional `note` (default `Bill`, up to 100 characters). | `200` with `image/svg+xml`, or `404` with `{"error":"upi id not set"}`. |
| `GET /api/upi/demo-qr.svg` | | `200` with an `image/svg+xml` sample QR containing plain text. The demo command card points here and has `upi_url: null`. |
| `POST /api/upi/inbox` | `{text}` with a pasted SMS or notification, 1–500 characters. Accepts `Idempotency-Key`. | `200` with a command result using source `share`, or `422` if the text is unrecognized. Review any suggested match before recording it. |
| `POST /api/upi/statement` | `Content-Type: application/json` and `{csv}` containing 1–250,000 characters, with a 1 MiB limit on the whole request body. The CSV needs timestamp, amount in rupees, and reference columns. Use a full ISO date and time. Reference cells may be blank. Accepts `Idempotency-Key`. | `200` with a bare `upi.reconciliation` card containing `matched`, `statement_only`, and `books_only`. Each match has a `statement` and a `book` entry. Returns `415` for a different media type, `413` for an oversized request, or `422` for invalid JSON or CSV. |
| `POST /api/upi/webhook` | Provider stub with header `X-UPI-Webhook-Secret`. The server reads `UPI_WEBHOOK_SECRET`. | `503` if the key is unset, `401` if it fails verification, or `501` for a verified header while the provider integration remains a stub. |

For example, an inbox request with `{"text":"You received ₹14.00. UPI Ref: DEMO9988"}` returned `intent: "upi.incoming"`, `status: "asked"`, and the read-back “₹14 UPI se aaye. Bill 1 band karun?” After confirmation this statement matched the saved bill:

```json
{"csv":"timestamp,amount,reference\n2026-11-29T18:00:00+05:30,14.00,DEMO9988\n"}
```

With a shop UPI address configured, `GET /api/upi/qr.svg?amount_paise=1400&note=Bill%20b1` fetches the SVG for a ₹14 bill. The default demo uses the sample QR route.

### Online

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/online/catalog` | Selected shop. | `200` with `descriptor` and `providers`. In-stock items have a string ID, name descriptor, `price: {currency:"INR",value}` as a decimal rupee string, and `quantity.available`. |
| `GET /api/online/qr.svg` | Selected shop. Requires unlocked khata when a PIN is set. | `200` with an `image/svg+xml` QR for the public storefront URL. |
| `POST /api/online/khata/{customer_id}/link` | Numeric customer ID in the selected shop. Empty body. Requires unlocked khata. | `200` with `{url,share_url}`. The first call creates a random customer token and later calls reuse it. Unknown customers return `404`. |

### Importer

| Method and path | Request | Response |
| --- | --- | --- |
| `POST /api/importer/photo` | Raw JPEG, PNG or WebP image bytes, up to 8 MiB. Send the image as the body. The server checks the image signature. Requires unlocked khata. | `200` with `{ok:true,rows}` from the configured OCR provider. Rows contain `name` and `amount_rupees` strings, with empty strings for unreadable cells. Returns `{ok:false,error:"key not set"}` when `OPENAI_API_KEY` is absent. Size, format, and OCR failures use `413`, `415`, and `502` respectively. |
| `POST /api/importer/review` | `{shop_id,rows}` with 1–30 reviewed rows. Each row contains `name`, a positive decimal string `amount_rupees`, and `customer_id` as an ID or explicit `null` for a new customer. Requires unlocked khata. | `200` with `{ok,status,reply,state}`. This route puts `actions` and the `importer.review` card inside `reply`. An active unrelated review or changed shop returns `409`. Unclear or duplicate rows return `422`. |

The live review request `{"shop_id":1,"rows":[{"name":"Example Customer","amount_rupees":"12.50","customer_id":null}]}` returned `status: "asked"` and a card with `total_paise: 1250`. Show the read-back and send the confirmation to `/api/command` with the returned action's `pending_id`. For example:

```json
{"text":"haan","source":"button","id":"import-save-1","pending_id":"<pending-id>"}
```

The reviewed batch commits together. `galat ho gaya` reverses the import as one action. Photo extraction suggests rows for review and sends the photo to the configured provider when enabled.

## Public pages

| Method and path | Response and scope |
| --- | --- |
| `GET /dukaan/{slug}` | `200` HTML with the selected shop's in-stock catalog and UPI payment information when configured. The demo path is `/dukaan/demo`. An unknown slug returns `404`. |
| `GET /dukaan/{slug}/order?item=1&item=2` | `303` redirect to a WhatsApp draft containing the selected in-stock items for that shop, up to 40. With no matching items it redirects to the shop page. |
| `GET /khata/{token}` | `200` HTML with one customer's current balance and ledger. The unguessable URL token is the access credential and the route takes no customer ID. Invalid tokens return `404`. Responses use private `no-store` and `no-referrer`. Share the URL privately with the intended customer. |

Set `PUBLIC_ORIGIN` to the public HTTPS origin to make generated shop and khata URLs absolute. With an empty value, the app generates paths relative to its own origin. See the [deployment guidance](architecture.md#deploying-on-the-internet) for proxy access and token logging.

## Errors and retries

- Ordinary HTTP errors return `{"detail":"message"}`. Framework validation may provide an array of field errors in `detail`. Domain validation uses `422`, missing records use `404`, state conflicts use `409`, and a protected REST route uses `423`.
- Command-level `asked` and `failed` outcomes use the command envelope. A failure can return HTTP `200`. For example, the captured stale importer confirmation returned `ok: false`, `intent: "stale_confirmation"`, and `status: "failed"`.
- The generic `500` handler returns `{"ok":false,"error":"Kuch gadbad ho gayi. Phir se koshish kariye."}`. The missing UPI configuration and optional photo key use the route-specific `error` responses noted above.
- `POST /api/command` deduplicates JSON `id` per shop. It can return the original reply and state snapshot on replay, subject to the current PIN lock. Use `GET /api/state` for the latest snapshot. `POST /api/upi/inbox` takes an `Idempotency-Key` of up to 64 characters and uses that same request namespace. Give each command or inbox submission a unique key.
- Core writes for products, inventory movements, credits, opening/activating bills, reset, creating shops, and changing the PIN accept `Idempotency-Key` of 1–128 characters. Keys are scoped to the operation and shop, except shop creation uses a shared registry scope. Credit review and confirmation have separate scopes and may reuse the same key. On a repeated bill or reset write while locked, the returned snapshot is restricted to the locked state.
- `POST /api/upi/statement` accepts an optional `Idempotency-Key` up to 64 characters. Reusing it selects the original CSV and reconciles it against the current books. Identical CSV contents share a stored statement. The importer uses its confirmation action and a command ID for the final write.
