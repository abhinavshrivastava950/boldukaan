# BolDukaan

**Close the kirana day by voice, even when sales were never itemised.**

[![Docker Compose](https://img.shields.io/badge/Docker-Compose%20up-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![No API key](https://img.shields.io/badge/Core-0%20API%20keys-16875B)](.env.example)
[![11 input varieties](https://img.shields.io/badge/Parser-11%20input%20varieties-6C5CE7)](docs/languages.md)
[![MIT License](https://img.shields.io/badge/License-MIT-222222)](LICENSE)

BolDukaan is a voice-first counter, khata and day-close assistant for kiranas. It is designed for shops that already accept UPI and often finish a day with a cash count rather than itemised bills. Type commands or use a supported browser microphone; review before money moves. **The core parser and ledger need no API key.** [Research and competitor comparison](docs/research.md) · [Architecture](docs/architecture.md) · [Video script](docs/video-script.md)

## The problem

These are design constraints we are testing with kirana owners, not claims that every shop works the same way.

1. **No-bill culture.** A shop may know the drawer total and its UPI receipts without a line for every sale. A tool that requires a POS bill for each transaction misses that close.
2. **Only UPI is digital.** In some shops, the QR payment is the digital record; cash, customer credit and supplier discrepancies still live in memory, paper or messages.
3. **Typing does not fit the counter.** The owner's hands and attention are often busy. A quick spoken command, a large confirmation and a correction path fit better than filling out a form for every entry.
4. **The counter is noisy.** A customer request or instruction to a helper can overlap with a command. BolDukaan has an early, rule-based chatter filter; it can still need correction in a real shop.

## What makes it work

| Innovation | What the app does | Proof for judges |
|---|---|---|
| **No-bill day close** | Estimates sales from counted cash, opening float, recorded payouts, cash repayments and UPI receipts. | Run the demo tour, count ₹4,200 and confirm. The sample closes with **₹4,160 estimated sales and zero itemised bills**. [Screenshot](docs/img/no-bill-close.png) |
| **Bulk UPI from SMS** | Reviews pasted payment notifications together, deduplicates repeated references and offers customer matches before saving. | Paste the three sample SMS lines in the test script below. The review totals ₹500, counts the repeated reference once and suggests Sita for the ₹150 receipt. |
| **One microphone and voice navigation** | The shared mic stays in the app shell as screens change. Speak a supported screen command to open Counter, Khata, Stock, Suppliers, Galla and other views. | Say `khaate torisi`; the app opens Khata. The same shared mic control is present on the Counter and feature screens. |
| **11 offline input varieties** | The local transcript parser handles Hindi, Hinglish, English and eight regional languages. Regional packs accept native script and Roman spellings. This means offline parsing of text; browser speech recognition itself needs internet. | The repository's transcript evaluator reports its current counts with `python -m app.eval` and `python -m app.eval tests/phrases_multilang.tsv`. [Coverage and limits](docs/languages.md) |
| **Counter chatter filter (early)** | Conservatively removes distinct helper or side-conversation fragments before command parsing and shows what it filtered. | Try the chatter row in the judge script. The reply includes the clean command and filtered fragments; verify the proposed khata entry before confirming. |
| **Read-back before money moves** | Shows the person, amount and action, then waits for confirmation. A correction or cancellation does not post the proposed amount. | `Ramesh ko 200 udhaar likho` asks before saving; `haan` records it. |
| **Append-only ledger** | Records corrections and undo as reversal entries so the original transaction remains in history. | Confirm an entry, say `galat ho gaya`, then open Activity to see the reversal and original entry. |
| **Supplier shortfalls** | Tracks promised and received quantities, pending stock, costs, references and follow-up drafts. | The sample review shows 12 promised, 10 received, 2 pending, ₹80 quoted and ₹96 as received per packet. [Screenshot](docs/img/supplier-review.png) |
| **Wispr Flow** | Accepts Flow dictation in the shared input. By default, the transcript stays visible until the owner presses **Run command**. | Turn on Wispr Flow under Voice options, dictate a supplier note and check the transcript before running it. |

The chatter filter and all language claims are about parsing transcripts, not guaranteed microphone accuracy. The browser recognition service, device microphone and local accent need separate testing.

## 30-second quickstart

You need Docker with the Compose plugin. From the repository root:

```sh
docker compose up
```

Open [http://localhost:8000](http://localhost:8000). On first start, the assistant lets you choose a speech language, test the browser mic with **namaste**, and then either:

- choose **Apni dukaan shuru karein** to make a new empty shop, or
- choose **Demo dukaan dekhiye** to open the prefilled sample shop.

The mic test is optional; you can type instead. The demo's **Take the 60-second tour** button walks through supplier shortfall, UPI receipts, khata entries and a no-bill close. Restart the tour from its card to replay it. Open Shop setup from Settings to return to the setup assistant.

The app and ledger run without an API key or `.env` file. Optional integrations and their settings are listed in [.env.example](.env.example). Docker Compose stores SQLite data in its named volume; use a disposable volume or a fresh shop when you want clean demo data.

## Judges' test script

Use the demo shop for the seeded names and balances. Confirm each proposed money entry before moving to the next row. The exact phrases and outputs below were checked against the local HTTP app and browser. The demo is synthetic.

| Try | Say or paste exactly | Expected result |
|---|---|---|
| Set a price by voice in a new empty shop | `aloo 30 rupaye kilo`, then `haan`; next say `2 kilo aloo lijiye` | Confirms and creates Aloo at ₹30/kg. The next line adds 2 kg to the open bill at ₹60. |
| Navigate in a regional spelling | `khaate torisi` | Opens Khata. |
| Record credit, then repayment | `Ramesh ko 200 udhaar likho` → `haan`; `Ramesh ne 150 nakad diye` → `haan` | Reads back each amount before saving. In the sample demo, Ramesh moves from ₹450 due to ₹650, then to ₹500. |
| Review a supplier shortfall | `Sharma wale ne Surf ke das ke saath do free bole the. 960 rupaye ka bill hai, lekin das hi aaye.` | Review card shows 12 promised, 10 received, 2 pending, ₹80 quoted and ₹96 received per packet. Nothing is saved until confirmed. |
| Filter side chatter | `Ramesh bhai ko wo do rupee ki he dudh aab 40 ka ho gaya he ha kaha tha me do kilo cheeni aur ek tel ka packet udhaar likh do` | Filters three unrelated spans, keeps 2 kg Cheeni and 1 litre Sarson Tel, and asks to record ₹253 in Ramesh's khata. |
| Close a no-bill day | Complete the demo's **60-second tour**, which runs the three sample UPI notifications below through its review step. At the final prompt say `aaj galle mein chaar hazaar do sau hai`, then `haan`. | The repeated SMS reference counts once. Tour finishes with ₹4,160 estimated sales and zero itemised bills. [Screenshot](docs/img/no-bill-close.png) |

For the bulk-UPI row, paste these three SMS-style notifications into the UPI screen and choose **UPI messages dekhein**:

```text
You received ₹350.00. UPI Ref: DEMO3501
You received ₹150.00 from Sita. UPI Ref: DEMO1502
You received ₹350.00. UPI Ref: DEMO3501
```

The review should show two unique payments worth ₹500 total, one repeated reference, and a suggested match for Sita's ₹150. Confirm to record them. A payment notification is an input to review, not proof of bank settlement.

### Screenshots from the running app

Captured in Chrome against a local in-memory app with the light theme. The empty shop is empty; the demo and tour screens contain clearly synthetic sample data.

| First-run setup | Empty Suppliers view |
|---|---|
| ![First-run assistant with language and mic test](docs/img/setup.png) | ![Guided supplier empty state](docs/img/suppliers-empty.png) |

| Demo Counter | Supplier review |
|---|---|
| ![Demo Counter with the shared microphone and tour entry](docs/img/counter.png) | ![Supplier shortfall review with quantities and unit costs](docs/img/supplier-review.png) |

| No-bill close |
|---|
| ![Tour complete with the estimated sales and zero itemised bills](docs/img/no-bill-close.png) |

## Honest limits

- This is a prototype; the team has not run a kirana field pilot. See the [research and pilot plan](docs/research.md).
- The no-bill sales figure is an estimate from entries the owner records. It is not a POS total, bank reconciliation or settlement guarantee. Missing or misclassified entries change it.
- Browser microphone recognition uses the browser's speech service and needs internet, a supported Chrome or Edge browser, and microphone permission. Offline support is for typed or supplied transcripts and local rules, not offline speech recognition.
- Transcript tests measure exact intent handling for a fixed phrase corpus. They do not measure recognition accuracy across devices, accents, shop noise or spontaneous speech.
- The chatter filter is conservative and heuristic. Read the heard/filtered transcript and the proposed entry before confirming.
- Wispr Flow requires its separate app. Optional AI-assisted drafting needs a configured key. Neither is needed for the basic parser or ledger.
- WhatsApp follow-up opens a draft for the owner to review and send. Public shop and customer-specific khata links need a reachable deployment.
- Demo data is synthetic. Start an own shop for empty records; do not use a demo result as a merchant record.

## Tech stack

- **Backend:** Python, FastAPI, SQLite; transaction rules and amount handling use integer paise.
- **Frontend:** HTML, CSS and JavaScript modules; no frontend build step.
- **Speech input:** Browser SpeechRecognition where supported, typed commands, and the Wispr Flow text input.
- **Language handling:** Local dictionaries, transliteration, phrase rules and regional packs; optional AI integration is outside the core command path.
- **Packaging:** Docker Compose, with persistent SQLite storage in a named volume.
- **Checks:** `pytest` and phrase-corpus evaluation under `backend/`.

## Licence

BolDukaan is released under the [MIT License](LICENSE).
