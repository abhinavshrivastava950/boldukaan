# BolDukaan

<p align="center">
  <img src="docs/readme/hero.svg" alt="BolDukaan: say the close, review every row, save with one confirmation" width="100%">
</p>

**Close the day by voice: review the cash and khata rows, say “haan” once, and keep a dated record.**

[![CI](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml/badge.svg)](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml) [![Docker Compose](https://img.shields.io/badge/Docker-Compose%20up-2496ED?logo=docker&logoColor=white)](docker-compose.yml) [![No API key](https://img.shields.io/badge/Core-0%20API%20keys-16875B)](.env.example) [![13 input varieties](https://img.shields.io/badge/Parser-13%20input%20varieties-6C5CE7)](#verified-mixed-language-commands) [![MIT License](https://img.shields.io/badge/License-MIT-222222)](LICENSE)

CI runs on every push. The core parser and ledger run without API keys. Use browser speech input where available, type a command, or dictate with Wispr Flow.

**Navigate:** [The close](#one-close-one-review-one-save) · [Try it](#30-second-quickstart) · [Screenshots](#390px-screenshot-tour) · [Voice commands](#verified-mixed-language-commands) · [Architecture](#architecture-and-safeguards) · [Evidence](#evidence) · [Limits](#honest-limits)

## One close, one review, one save

Say:

> `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain`

BolDukaan drafts four editable rows. Check them, correct anything that is wrong, and say **haan** once. The dated close then shows estimated paid sales and any UPI still to classify. A single undo reverses the grouped close. Later receipt classification or a next-morning statement correction adds a dated update while retaining the original record.

<p align="center">
  <img src="docs/readme/voice-turn.svg" alt="Animated sequence: spoken close sentence becomes four rows, haan saves one dated close" width="100%">
</p>

### The one demo sequence

The screenshots below use a fresh **no-bills** demo on **2026-11-30**. To reproduce the same numbers:

1. Start the no-bills demo tour.
2. Add two synthetic UPI messages: `You received ₹350.00. UPI Ref: DEMO3501` and `You received ₹150.00. UPI Ref: DEMO1510`.
3. Classify DEMO3501 as today's sale and confirm. Leave DEMO1510 unclassified.
4. Say the close sentence above, review the four rows, then say **haan** once.

Expected record: opening cash ₹500; payout ₹260; Ramesh's cash repayment ₹150; drawer count ₹4,200; **₹4,420 estimated paid sales**; **₹150 UPI still to classify**; zero itemised bills. The estimate is the cash reconciliation plus the classified ₹350 UPI sale. The unclassified ₹150 is shown separately. These amounts are demo data, not a forecast or a claim about a real shop.

## 390px screenshot tour

Each portrait capture is a 390 CSS-pixel viewport at 2x image resolution. The wide capture is 1440px across. Images are from the running app; each caption follows the demo sequence above.

| Screen | Capture and caption |
|---|---|
| Home | <img src="docs/img/home.png" width="260" alt="BolDukaan home screen at 390 pixels"> First screen before opening the no-bills tour. |
| UPI receipts | <img src="docs/img/upi-classify.png" width="260" alt="Two synthetic UPI receipts, one classified and one pending"> DEMO3501 is ₹350 and classified as a sale; DEMO1510 is ₹150 and remains pending. |
| Close review | <img src="docs/img/close-review.png" width="260" alt="Four editable close rows awaiting confirmation"> Opening ₹500, payout ₹260, Ramesh repayment ₹150, and count ₹4,200 are still under review. |
| Saved close | <img src="docs/img/close-saved.png" width="260" alt="Dated close with estimated paid sales and unclassified UPI"> The saved record shows the ₹4,420 estimate and ₹150 pending UPI. |
| Ears mode | <img src="docs/img/ears-mode.png" width="260" alt="Large spoken reply and confirmation controls in ears mode"> Large reply text and visible Haan/Nahi controls. |
| Wide review | <img src="docs/img/close-review-wide.png" width="520" alt="Close review on a wide desktop screen"> Same four-row review at 1440px. |

## Verified mixed-language commands

These exact transcripts come from `MIXED_CLOSE` in the regional day-close regression tests. The backend test verifies that each creates the same review rows and leaves the ledger untouched before confirmation. This is transcript/parser evidence; it does not establish microphone or wake-word accuracy.

| Exact transcript | Verified review result |
|---|---|
| `Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.` | Opening ₹500; payout ₹260; Ramesh cash repayment ₹150; count ₹4,200. No write before confirmation. |
| `સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.` | Same four rows, same amounts, Ramesh resolved as the customer; no write before confirmation. |

Other regression-tested phrases include `260 nahi 250`, `Ramesh nahi Mohan`, and `dusri entry 250 karo` for editing a pending close; `Ramesh ne 1200 no wait 1000 diye` and `tel 1500 nahi 140 ka udhaar Ramesh ko` for inline correction. A bare `close today` asks one plain question at a time. See [regional close tests](backend/tests/test_regional_day_close.py), [close edit tests](backend/tests/test_counter_batch.py), and [core phrase tests](backend/tests).

## Modules

| Module | Responsibility | Main code |
|---|---|---|
| Voice shell | Speech input, visible transcript, ears mode, navigation and control labels | `frontend/js/voice/`, `frontend/js/screen.js` |
| Command engine | Parse, resolve, ask, confirm, and dispatch commands | `backend/app/engine.py`, `backend/app/features/` |
| Close today | Draft and revise close rows; save the dated close and grouped undo | `backend/app/features/galla.py`, `backend/app/features/close_today.py` |
| UPI | Import receipts and classify sale / old udhaar / split | `backend/app/features/upi.py` |
| Khata | Customer balances, payments, reminders and statement views | `backend/app/services/credit.py`, `backend/app/features/` |
| Suppliers and stock | Delivery shortfalls, stock movements and follow-up drafts | `backend/app/features/supplier.py`, `backend/app/features/stock.py` |
| Storage and API | Shop-scoped SQLite state, HTTP routes and public views | `backend/app/db.py`, `backend/app/main.py` |

## Architecture and safeguards

```mermaid
flowchart LR
    A[Voice, typed text, or dictation] --> B[Command API]
    B --> C[Language and intent parsing]
    C --> D[Feature draft and read-back]
    D -->|haan| E[Shop-scoped SQLite transaction]
    D -->|edit or nahi| C
    E --> F[Ledger event and undo/reversal]
    E --> G[Reply card, screen, and spoken response]
```

| Safeguard | What the implementation does |
|---|---|
| Review before writes | Money commands that require confirmation produce a draft/read-back; the confirmation path performs the write. |
| Paise storage | Money is stored and exchanged internally as integer paise. |
| Shop scoping | Core records and API context are scoped to the active shop. |
| Reversals | Undo writes a reversal linked to the original event; it preserves the original record. |
| Idempotency | Supported write endpoints accept idempotency keys to prevent replayed requests from duplicating writes. |
| Public data boundaries | Public shop pages and customer khata links use separate views and access scopes. |


## Evidence

Evidence is reported with the environment and scope so parser coverage is not confused with field performance.

| Evidence | Result |
|---|---|
| Pinned test environment | Python 3.13.7 / pytest 9.2.0. The full suite did not complete in this sandbox; it stopped making progress at 42%. The importer module was excluded after provider/async stalls and one UPI stream-limit test was deselected. After the latest merge, focused drawer/Galla and UPI-classification tests passed **52/52**. |
| Independent acceptance | **23/23 pass** on round2 f099a19, as reported by the maintainers. |
| Phrase evaluations | **166/166 core, 51/51 feature, and 607/607 regional + mixed** (all 100%). |
| ASR/wake transcript fixtures | **42 passed, 2 skipped** in the frontend fixture and wake tests; the skipped UPI clip has no returned transcripts. |
| Prerecorded audio replay | 37 clip/locale trials yielded 35 transcripts. Wake detection passed **25/25 decoded** trials and **25/27 planned** wake trials. Full expected intent and amount passed **28/37 (75.7%)**. Native Chrome WAV playback passed **13/20 planned** trials; one failed during harness startup. |
| Owner-day simulation | Recorded three-persona run at `adc8d26`: **158/183 scheduled turns (86.3%)**; 11 approvals were withheld. A rerun on this branch could not start its loopback server in this sandbox. This was scripted simulation, not a shopkeeper pilot. |
| Reproducible screenshot demo | Four close rows; ₹4,420 estimated paid sales; ₹150 unclassified UPI; zero itemised bills, using synthetic inputs on 2026-11-30. |

Parser phrase sets are regression examples, not recognition accuracy in a noisy shop. The audio matrix uses prerecorded neural-TTS clips, not live shopkeeper speech. The owner-day run is scripted simulation, not a field pilot; its result and failed scenarios are summarized above.

## 30-second quickstart

Install Docker with the Compose plugin, then run:

```sh
docker compose up
```

Open [http://localhost:8000](http://localhost:8000). On first run, choose a language and select **Demo dukaan dekhiye** to explore synthetic data, or **Apni dukaan shuru karein** to set up a shop. In the demo, choose the no-bills tour to replay the close sequence. The application core needs no API keys; optional integrations are documented in [.env.example](.env.example). SQLite data is stored in a Compose volume.

## Honest limits

- Browser speech recognition depends on browser support and its speech service; it may require internet access. Typed commands remain available. The prerecorded audio result above is not a live-shop accuracy estimate.
- The demo uses synthetic shop activity. Its balances and close estimates do not represent a live business.
- Estimated paid sales depend on the entered drawer count, cash rows, and receipt classifications. Unclassified UPI stays visible until a person chooses how to classify it.
- Supplier shortfall wording is phrase-sensitive. A reported mixed-language HTTP case mentioning the promised quantity, bill amount, and actual delivery was misrouted both with and without an open bill; inspect the returned card before confirming. The Hindi supplier-review baseline is covered separately.
- This is an operational assistant, not accounting, tax, or payment-settlement advice. Owners should check the review card before confirming.
- Optional integrations may need credentials; core command and ledger flows do not.

## Licence

MIT. See [LICENSE](LICENSE).
