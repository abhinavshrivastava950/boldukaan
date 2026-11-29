# BolDukaan API

The backend is a FastAPI app. It serves the counter screen at `/` and a small JSON API under `/api`. The browser turns speech into text, and the backend turns text into shop actions. No API key is needed for any of it.

## How a command flows

```
shopkeeper speaks
  -> browser speech recognition (Chrome / Edge, hi-IN or en-IN)
  -> transcript text
  -> POST /api/command
       normalise (Devanagari + Roman Hinglish -> one form)
       parse (intent, items, quantities, customer, amount)
       validate against the shop's own records
       ask (confirm / choose) or write to SQLite in one transaction
  -> reply { text for the screen, say for the voice }
  -> browser speaks `say` and redraws from `state`
```

The parser only proposes. The engine checks every name, amount and quantity against the database before anything is written. Money for a customer's khata (udhaar, credit, payment) is never written without a read-back and a "haan", including after the shopkeeper picks between two customers with the same name. A paid cash bill closes at once and can be undone by voice.

## Endpoints

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/health` | | `{ "ok": true }` |
| GET | `/api/config` | | `Config` |
| GET | `/api/state` | | `State` |
| POST | `/api/command` | `{ "text": string (≤ 500 chars), "source": "voice" \| "text" \| "chip" \| "button", "id"?: string }` — a retry with the same `id` is not applied twice | `CommandResult` |
| POST | `/api/reset` | | `State` (demo data restored) |
| GET | `/api/customers/{id}` | | `CustomerDetail` |

## Types

```ts
type Money = number;            // rupees, may have paise (e.g. 22.5)

interface Config {
  shop_name: string;
  version: string;
  speech: { browser: true };
  ai_fallback_key_set: boolean;  // optional OpenAI help for odd phrasings; core never needs it
}

interface BillItem {
  id: number;
  product_id: number;
  name: string;        // "Aata"
  name_hi: string;     // "आटा"
  qty: number;         // 2, 0.5, 12
  unit: string;        // "kg" | "litre" | "packet" | "piece"
  qty_label: string;   // "2 kg", "½ kg", "1 packet", "12 piece"
  unit_price: Money;
  line_total: Money;
}

interface Pending {
  kind: "confirm" | "choose" | "price";
  prompt: string;                          // roman Hinglish, shown on screen
  options: { label: string; send: string }[];  // buttons; clicking sends `send` as a command
}

interface CustomerRow {
  id: number;
  name: string;        // "Ramesh Kumar"
  name_hi: string;     // "रमेश कुमार" (may equal name)
  balance: Money;      // > 0 means the customer owes the shop
  last_activity: string | null;  // ISO time
  days_since: number | null;
}

interface ActivityRow {
  id: number;
  at: string;          // ISO time
  heard: string;       // what the shopkeeper said
  intent: string;      // "add_items", "checkout_udhaar", ...
  confidence: number;  // 0..1
  reply: string;       // roman reply text
  status: "done" | "asked" | "failed";
}

interface State {
  shop: { name: string; owner: string };
  bill: { items: BillItem[]; total: Money; count: number };
  pending: Pending | null;
  today: {
    sales_total: Money;   // all bills closed today (cash + udhaar)
    cash_total: Money;    // bills paid at the counter today
    udhaar_given: Money;  // credit given today
    collected: Money;     // udhaar repaid today
    bills_count: number;
  };
  khata: { total_outstanding: Money; customers: CustomerRow[] }; // owing customers, highest first
  low_stock: { id: number; name: string; stock: number; unit: string; reorder_level: number }[];
  activity: ActivityRow[];  // newest first, max 15
}

interface CommandResult {
  ok: boolean;
  intent: string;
  confidence: number;
  heard: string;
  reply: { text: string; say: string; tone: "ok" | "ask" | "warn" | "error" };
  actions: { label: string; send: string }[];   // e.g. Haan / Nahi, or customer choices
  link: { label: string; url: string } | null;  // e.g. WhatsApp reminder (open on click)
  highlight: { type: "bill" | "customer" | "today"; id?: number } | null;
  state: State;
}

interface CustomerDetail {
  customer: CustomerRow & { phone: string | null };
  entries: {
    id: number;
    at: string;
    type: "credit" | "payment" | "reversal";
    amount: Money;
    note: string;        // "2 kg Aata, 1 packet Surf" or "Cash diya"
    running_balance: Money;
  }[];
}
```

## Intents

| Intent | Example (Roman) | Example (Devanagari, as Chrome hi-IN returns it) |
|---|---|---|
| `add_items` | do kilo aata, ek Surf aur aadha kilo cheeni | दो किलो आटा, एक सर्फ और आधा किलो चीनी |
| `checkout_udhaar` | Ramesh ke khaate mein daal do | रमेश के खाते में डाल दो |
| `checkout_paid` | paise mil gaye / UPI se diya | पैसे मिल गए |
| `credit_amount` | Sita ko 500 udhaar likho | सीता को 500 उधार लिखो |
| `record_payment` | Ramesh ne 200 diye | रमेश ने 200 दिए |
| `balance_query` | Ramesh ka kitna baaki hai | रमेश का कितना बाकी है |
| `all_dues` | kiska kitna baaki hai | किसका कितना बाकी है |
| `send_reminder` | Ramesh ko reminder bhej do | रमेश को याद दिला दो |
| `sales_today` | aaj kitni sale hui | आज कितनी बिक्री हुई |
| `price_query` | cheeni kitne ki hai | चीनी कितने की है |
| `stock_query` | aata kitna bacha hai | आटा कितना बचा है |
| `remove_item` | Surf hata do / bread nahi chahiye | सर्फ हटा दो |
| `undo` | galat ho gaya / cancel karo | गलत हो गया |
| `clear_bill` | naya bill / bill saaf karo | नया बिल |
| `confirm` / `deny` | haan / nahi | हाँ / नहीं |
| `help` | kya kya bol sakte hain | |
| `unknown` | anything else | |
