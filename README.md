# BolDukaan

<p align="center">
  <img src="docs/readme/hero.svg" alt="BolDukaan: say the close, review every row, save with one confirmation" width="100%">
</p>

**Say the day’s cash and khata changes in one sentence; review every row, say “haan” once, and save a dated close you can undo.**

[![CI](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml/badge.svg)](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml) [![Docker Compose](https://img.shields.io/badge/Docker-Compose%20up-2496ED?logo=docker&logoColor=white)](docker-compose.yml) [![No API key](https://img.shields.io/badge/Core-0%20API%20keys-16875B)](.env.example) [![13 input varieties](https://img.shields.io/badge/Parser-13%20input%20varieties-6C5CE7)](#say-it-like-this) [![MIT License](https://img.shields.io/badge/License-MIT-222222)](LICENSE)

CI runs on every push to `main` and on pull requests. The core parser and ledger run without API keys. Use browser speech input where available, type a command, or dictate with Wispr Flow. Say “Hey BolDukaan” to arm the wake word; Ears mode keeps large text and spoken replies, and visible controls can be triggered by saying their labels.

<div align="center">
<table>
  <tr>
    <td align="center" valign="top" width="33%"><img src="docs/img/voice-turn.gif" width="240" alt="Saying Ramesh ko 200 udhaar likho: BolDukaan reads it back, haan saves it and the khata shows the new balance"><br><sub><b>Bolo, bas</b><br>Wake word, read-back, one <i>haan</i></sub></td>
    <td align="center" valign="top" width="33%"><img src="docs/img/close-review.png" width="240" alt="One spoken close sentence drafted as editable rows"><br><sub><b>Din band, ek sentence mein</b><br>Editable rows before anything is saved</sub></td>
    <td align="center" valign="top" width="33%"><img src="docs/img/close-saved.png" width="240" alt="Dated close with estimated paid sales and UPI still to classify"><br><sub><b>Dated close</b><br>Estimate, UPI to classify, one undo</sub></td>
  </tr>
</table>
</div>

**Navigate:** [The close](#one-close-one-review-one-save) · [Why it wins](#why-it-wins) · [Features](#what-makes-boldukaan-different) · [Quickstart](#30-second-quickstart) · [Screenshots](#screenshot-tour) · [Say it like this](#say-it-like-this) · [Architecture](#architecture-and-safeguards) · [Evidence](#evidence) · [Limits](#honest-limits)

## One close, one review, one save

Say:

> `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain`

BolDukaan drafts four editable rows. Check them, correct anything that is wrong, and say **haan** once. The dated close then shows estimated paid sales and any UPI still to classify. A single undo reverses the grouped close. Later receipt classification or a next-morning statement correction adds a dated update while retaining the original record.

<p align="center">
  <img src="docs/readme/voice-turn.svg" alt="Animated sequence: spoken close sentence becomes four rows, haan saves one dated close" width="100%">
</p>

### The one demo sequence

The animation above is one close, from the spoken sentence to the saved record. Amounts in the screenshots are synthetic demo data, not a claim about a real shop.

## Screenshot tour

<div align="center">
<table>
  <tr>
    <td align="center" valign="top" width="33%"><img src="docs/img/home.png" width="240" alt="BolDukaan home screen with the voice capsule at the centre"><br><sub><b>Home</b><br>One voice capsule, today and khata</sub></td>
    <td align="center" valign="top" width="33%"><img src="docs/img/upi-classify.png" width="240" alt="UPI receipts with sale and pending classifications"><br><sub><b>UPI receipts</b><br>Sale, old udhaar, apna paisa or split</sub></td>
    <td align="center" valign="top" width="33%"><img src="docs/img/ears-mode.png" width="240" alt="Large spoken reply with Haan and Nahi controls in ears mode"><br><sub><b>Ears mode</b><br>Big reply, <i>haan</i> or <i>nahi</i> by voice</sub></td>
  </tr>
</table>
</div>

<p align="center">
  <img src="docs/img/home-wide.png" width="100%" alt="BolDukaan Counter on a 1440 pixel desktop screen with the voice capsule at the centre"><br>
  <sub><b>Desktop</b> · the Counter at 1440px, the mic at the centre</sub>
</p>

Phone captures are 390 CSS px at 2x, taken from the running app with synthetic demo data.

## What makes BolDukaan different

- **One sentence closes a no-bill day.** Opening cash, payouts, cash repayments and the drawer count become editable rows; one *haan* saves a dated close and one undo reverses it. UPI receipts are classified as today's sale, old udhaar, *apna paisa* or a split, and a later correction keeps the original record.
- **"Hey BolDukaan", zero clicks.** The wake word is on by default after the mic test; one black voice capsule sits at the centre of the Counter and docks at the bottom of every other screen. Replies are spoken in Hindi; *haan*, *nahi*, *galat ho gaya* and *ruko* work without the wake word while a reply is open.
- **Say anything, in any order.** If BolDukaan is asking something and you give a new command, it does the new thing and then asks again.
- **13 input varieties, mixed in one sentence.** Hindi, Hinglish, English and 10 regional packs including Sindhi and Marwari, with Gujarati, Marwari and Sindhi words mixed into Hinglish.
- **Kirana units as people say them.** *1 kilo doodh* is 1 litre (2 packets of 500 ml); *paav, aadha, dedh, dhai*; *250 gram ghee* is a quarter litre; *₹20 ka dhaniya* adds a ₹20 line; *ek kilo aloo 30 rupaye* sets the price as it adds the item.
- **The rest of the counter by voice.** Supplier shortfalls (12 promised, 10 received), returns and exchanges, stock-in, expiry and dead stock, restock lists, change at the counter (*500 diye, bill 340*), *aaya kya?* UPI claim checks, a morning briefing and CSV export for the accountant.
- **Safeguards before money moves.** Read-back and one *haan*, duplicate warnings, big amounts in words, a check for merged numbers (*₹10,050 or ₹150?*), a unit sanity check, and append-only undo.
- **No API key, one command.** `docker compose up` runs the whole app; the parser and ledger are local.

## Why it wins

This compares the public README snapshots supplied for review. It is a feature map, not a performance ranking; where a matching README was not available, no claim is made about that project.

| Project | What its public README describes | BolDukaan's verified focus |
|---|---|---|
| [BolMunim](https://github.com/omsrajput977/BolMunim) | Voice-first, offline-first shop ledger with read-back; lists Hindi, Hinglish, English, Tamil, Kannada, and Marathi. | One no-bill close ties opening cash, payouts, repayments, drawer count, and UPI classification to a dated record and undo. |
| VoiceGate | Supplied README describes a Tamil-English voice-entry trust layer that can save, ask, or read an entry back. | Voice operates across the shop ledger: close, khata, stock, suppliers, and UPI. |
| KarnaSakshi | Supplied README describes private ear-first UPI claims and udhaar, confirmation, and undo history. | BolDukaan reconciles cash and UPI into estimated paid sales at day close. |
| Vyavahara | No matching public README snapshot was supplied for this comparison. | No comparison claim. |
| Tula | No matching kirana-product README snapshot was supplied for this comparison. | No comparison claim. |
| [GallaVoice](https://github.com/U-Gaurav187/GullaVoice) | README describes client-side voice khata, phonetic customer mapping, rate-card checks, and a confirmation gate. | BolDukaan adds a dated close across drawer cash, khata repayments, and classified UPI. |
| Ledger Whisperers | No matching public README snapshot was supplied for this comparison. | No comparison claim. |
| Wispr Galla | No matching public README snapshot was supplied for this comparison. | No comparison claim. |

## Say it like this

These exact transcripts are regression fixtures or owner-day simulation inputs. They show parser behavior, not microphone accuracy. The close sentences are tested to draft rows without writing before confirmation.

| Exact transcript | Fixture or current parser result |
|---|---|
| `Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.` | Opening ₹500; payout ₹260; Ramesh cash repayment ₹150; count ₹4,200. No write before confirmation. |
| `સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.` | Same four rows, same amounts, Ramesh resolved as the customer; no write before confirmation. |
| `1 kilo doodh aur 2 bread` | Current parser response: adds 2 packets of Doodh and 2 Bread items, total ₹150. |
| `doodh wale ko 260 diye` | Payout fixture: drafts a ₹260 milk-supplier payout. |
| `hik kilo ચોખા aur doy kilo Cheeni please` | Mixed Gujarati/Roman fixture: 1 kg Chawal and 2 kg Cheeni. |
| `doy kilo ચોખા और adh kilo sugar please` | Mixed Gujarati/Hindi/Roman fixture: 2 kg Chawal and 0.5 kg Cheeni. |
| `veeh packet Maggi aur doy packet Namak please` | Mixed Marwari/Roman fixture: 20 Maggi packets and 2 Namak packets. |
| `Ramesh ne panjah rupees चुका दियो please` | Mixed payment fixture: records a ₹50 payment from Ramesh. |
| `Sita ne veeh rupees जमा कर दियो` | Mixed payment fixture: records a ₹20 payment from Sita. |
| `Mohan ko veeh rupees khatai mein likho please` | Mixed credit fixture: adds ₹20 to Mohan's khata. |
| `ચોખા ka price કેટલું hai` | Gujarati/Hinglish query fixture: asks the price of 1 kg Chawal. |
| `Ramesh ka balance ketro hai` | Mixed balance-query fixture: looks up Ramesh's balance. |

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
| Full test gate | Backend **921 passed**, 2 skipped, 1 known expected gap. CI runs the test gate and a no-key Docker start on pushes to `main` and pull requests. |
| Phrase evaluations | **185/185 core, 51/51 feature and 640/640 regional + mixed** (all 100%). The regional set covers 10 regional packs plus mixed-language sentences. |
| Independent acceptance | **23/23** checks: the 14 issues from an outside review, real-recognizer transcripts and the money safeguards. |
| Real-use owner sentences | **41/44** everyday text commands currently meet the expected outcome; this is a parser check, not an audio test. Final count is pending. |
| Page sync | **92/92** cross-page checks: Home, Galla, Khata, UPI and the spoken summary show the same numbers. |
| Real voice in Chrome | One fresh-profile, zero-click run in native Chrome: “Hey BolDukaan, khata kholo” → Khata → ₹200 udhaar review → “haan” → saved → Undo shown. Replies used Google Hindi (`hi-IN`). This is one run, not a reliability rate. |
| Real voice in Edge | Edge listened, but did not route the WAV command. It did not complete the same flow. |
| Prerecorded recognizer replay | On an earlier build, **25/25 wake phrases** were detected and both negative sentences were ignored. Full intent-plus-amount outcomes were **28/37**; this replay is not a live-shop accuracy estimate. |
| Owner-day simulation | **162/183 scheduled turns (88.5%)** across three scripted owner days: UP/Bihar 56/61, Surat 53/61 and Bengaluru 53/61. Two turns were withheld in UP/Bihar and four each in Surat and Bengaluru; each persona passed 2/4 final checks. This is a simulation, not a pilot. |

Parser phrase sets are regression examples, not recognition accuracy in a noisy shop. The recognizer replay uses recorded audio and the owner-day run is scripted simulation; neither is a shopkeeper pilot. The Chrome and Edge results are single-browser runs, not comparative accuracy measurements. The 41/44 real-use sentence count is provisional pending a final rerun.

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
- The latest parser recognizes the two reported mixed-language supplier-shortfall forms and drafts 12 promised / 10 received / 2 pending with the ₹300 bill for review. Speech phrasing still matters; check the proposed supplier, item, quantities, and bill before confirming.
- This is an operational assistant, not accounting, tax, or payment-settlement advice. Owners should check the review card before confirming.
- Optional integrations may need credentials; core command and ledger flows do not.

## Licence

MIT. See [LICENSE](LICENSE).
