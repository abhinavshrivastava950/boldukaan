# BolDukaan

**Say the close you already know. Get a reviewed day-end hisaab without itemised bills.**

> `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain`
> One sentence becomes four editable rows. Say **haan** once to save the dated close; one undo reverses the whole close. See **estimated paid sales** and **UPI still to classify**. Classify receipts as old udhaar, today's sale, or a split; share the dated record. Reconcile a statement the next morning to append a correction while keeping the original record.

<p align="center">
  <img src="docs/img/close-review.png" width="250" alt="Close today review card: one spoken sentence becomes editable rows, nothing saved before haan">
  <img src="docs/img/close-saved.png" width="250" alt="Saved close showing estimated paid sales and UPI still to classify">
  <img src="docs/img/ears-mode.png" width="250" alt="Ears mode: large reply text with Haan and Nahi">
</p>

[![CI](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml/badge.svg)](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml) [![Docker Compose](https://img.shields.io/badge/Docker-Compose%20up-2496ED?logo=docker&logoColor=white)](docker-compose.yml) [![No API key](https://img.shields.io/badge/Core-0%20API%20keys-16875B)](.env.example) [![13 input varieties](https://img.shields.io/badge/Parser-13%20input%20varieties-6C5CE7)](docs/languages.md) [![MIT License](https://img.shields.io/badge/License-MIT-222222)](LICENSE)

CI runs on every push. The rules-based parser and ledger need no API key. Use the microphone where the browser supports it, type a command, or dictate with Wispr Flow. [Kirana research and pilot questions](docs/research.md) | [Architecture](docs/architecture.md) | [Demo video script](docs/video-script.md)

## The problem

These are design constraints to test with shop owners, not claims about every kirana.

1. **No-bill culture.** Some shops close from a drawer count and payment records without itemising every sale.
2. **Only UPI is digital.** UPI notifications may be the digital payment record while cash, customer credit and supplier discrepancies stay in memory, paper or messages.
3. **Typing does not fit the counter.** Owners have hands and attention on customers and goods; short spoken commands and a review step fit that work better.
4. **The counter is noisy.** A customer or helper can interrupt a command. The chatter guard filters likely side conversations and shows the transcript for review.

## What makes it work

| Innovation | What it does | Proof for judges |
|---|---|---|
| **Close today** | The quoted sentence drafts opening cash, payout, cash khata repayment and drawer count as editable rows. One confirmation writes them atomically and adds one undo entry. A bare `close today` asks one plain question at a time. | In the seeded tour the saved card shows Rs 4,070 estimated paid sales, Rs 350 UPI still to classify, and zero itemised bills. The result is dated and shareable. A next-morning statement correction appends revised evidence and preserves the original close. See [Close today code](backend/app/features/galla.py) and [regression tests](backend/tests/test_close_today.py). |
| **UPI receipt classification** | Review unique receipts, skip duplicate references, and classify each receipt as old udhaar, today's sale, or a split. | The tour imports two unique messages worth Rs 500; duplicate reference DEMO3501 counts once. Choosing Sita's Rs 150 receipt moves her demo balance from Rs 120 owing to Rs 30 credit. The remaining Rs 350 stays unclassified until the owner chooses. |
| **Hey BolDukaan and Ears mode** | Use the wake phrase, then speak without keeping the screen in view. Ears mode shows large text and speaks replies. Say a visible control's Hindi or English label to activate it; chain commands with `phir` or a deliberate comma. After each reply, a visible 10-second follow-up window takes the next command without the wake word, and `haan`, `nahi` or `galat ho gaya` always work while a reply is open. | `khata kholo, Ramesh ka hisaab dikhao, reminder bhejo` navigates, reads the named balance and prepares a reminder link. See [voice router tests](frontend/tests/router.test.mjs). |
| **Voice edits on a close** | Correct the draft before saving; edits keep the same review open and require a fresh confirmation. | `260 nahi 250`, `Ramesh nahi Mohan`, and `dusri entry 250 karo` revise amount, customer, and numbered row. [Counter batch tests](backend/tests/test_counter_batch.py). |
| **Inline self-correction** | Correct a price or amount in the original spoken sentence before the write. | `Ramesh ne 1200 no wait 1000 diye`; `tel 1500 nahi 140 ka udhaar Ramesh ko`. Both are in the core phrase corpus and checkout tests. |
| **13 input varieties** | The app has Hindi and English plus 10 regional language packs; Hinglish is also supported. This count describes transcript input varieties, not 13 regional packs. Text parsing is local; microphone recognition still needs the browser speech service and internet. | Evaluators pass 166/166 core, 51/51 feature, and 594/594 regional and mixed transcript examples. See [language coverage and limits](docs/languages.md). |
| **Mixed-language close** | Keep regional scripts, Roman Hindi, English words and numerals in one close sentence. | See the exact passing examples from `MIXED_CLOSE` below. |
| **Read-back before money moves** | Every money entry is read back with the person, amount and balance, and waits for **haan**. Nothing is written before that. | `Ramesh ko 200 udhaar likho` asks first; `haan` records it; `galat ho gaya` reverses it. |
| **Chatter guard** | Filters likely side-conversation fragments without discarding nearby amounts or grocery names. | Inspect the retained command and filtered text before confirming. |
| **Append-only ledger** | Undo and statement corrections add reversal or revision records while retaining the earlier entry. | Confirm the close, undo it, or reconcile a statement the next morning and inspect the preserved original. |
| **Supplier shortfalls** | Tracks promised and received quantities, shortage, unit costs, references and follow-up drafts. | The synthetic review shows 12 promised, 10 received, 2 pending, Rs 80 quoted and Rs 96 received per packet. WhatsApp opens a draft for the owner; the app does not send it. [Screenshot](docs/img/supplier-review.png) |
| **Wispr Flow** | Accepts Flow dictation in the shared command field; the transcript stays visible until the owner runs it. | Dictate, review the transcript, and press Run command. Flow is optional. |

### Mixed-language close examples

> `Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.`
>
> `સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.`
>


## 30-second quickstart

Install Docker with the Compose plugin, then run:

```sh
docker compose up
```

Open [http://localhost:8000](http://localhost:8000). The first-run assistant lets you choose a language and select **Demo dukaan dekhiye** or **Apni dukaan shuru karein**. In the demo, tap **Try a no-bill close** to open the intro titled **Take the 60-second tour**, then choose **Start fresh demo**. It can be reset and replayed.

The core app runs without an `.env` file or API key. Optional integrations are listed in [.env.example](.env.example). Compose keeps SQLite data in a named volume.

## Judges' test script

Use the synthetic demo shop. The tour and every row below were rerun against this version on 2026-11-30. Synthetic seed values are shown explicitly.

| Do or say exactly | Expected result |
|---|---|
| First-run assistant: **Demo dukaan dekhiye**, then choose **Start fresh demo**. Follow the supplier and UPI tour prompts; paste the three synthetic messages below and choose **Sita Devi ka khata**. | Duplicate DEMO3501 counts once. Sita's demo balance changes from Rs 120 owing to Rs 30 credit; Rs 350 remains unclassified. |
| Say or type: `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain` | One `galla.close_review` card has four editable rows: opening Rs 500, payout Rs 260, Ramesh cash repayment Rs 150, drawer count Rs 4,200. It shows the UPI receipt question; no ledger write has happened yet. |
| Say **haan** once. | One `galla.close_saved` record dated 2026-11-30 appears. It shows Rs 4,070 estimated paid sales, Rs 350 UPI still to classify, and zero itemised bills. One undo reverses the grouped close. |
| In UPI classification, choose old udhaar, today's sale, or a split; on the next morning reconcile a statement. | The app recalculates the dated close, appends the correction and retains the original record for comparison. |
| Start a fresh demo and say `close today`. | The app asks one plain question, waits for the answer, then asks the next missing detail. |
| In the demo, `Ramesh ko 200 udhaar likho` → `haan`, then `Ramesh ne 150 nakad diye` → `haan` | Each amount is read back before saving. Ramesh moves from Rs 450 due to Rs 650, then to Rs 500. |
| `tel 1500 nahi 140 ka udhaar Ramesh ko` | The spoken correction wins: it asks to write Rs 140, not Rs 1,500, to Ramesh's khata. |
| `Sharma wale ne Surf ke das ke saath do free bole the. 960 rupaye ka bill hai, lekin das hi aaye.` | Supplier review: 12 promised, 10 received, 2 pending, bill Rs 960, Rs 80 quoted and Rs 96 received per packet. Nothing is saved until confirmed. |
| `Ramesh bhai ko wo do rupee ki he dudh aab 40 ka ho gaya he ha kaha tha me do kilo cheeni aur ek tel ka packet udhaar likh do` | Filters three side remarks, keeps 2 kg Cheeni and one Sarson Tel packet, and asks to write Rs 253 to Ramesh's khata. |
| `khaate torisi` (Kannada, Roman spelling) | Opens Khata. |
| In a new empty shop: `aloo 30 rupaye kilo` → `haan`, then `2 kilo aloo lijiye` | Sets Aloo at Rs 30/kg, then adds 2 kg to the bill for Rs 60. |

The three UPI notification strings are synthetic:

```text
You received ₹350.00. UPI Ref: DEMO3501
You received ₹150.00 from Sita. UPI Ref: DEMO1502
You received ₹350.00. UPI Ref: DEMO3501
```

The tour reset retains the demo's Rs 200 payout and Rs 60 cash expense. The close adds a Rs 260 payout and Rs 150 cash repayment to Rs 500 opening and Rs 4,200 counted cash. That seeded evidence produces Rs 4,070 estimated paid sales. The matched Rs 150 UPI is old udhaar; the other Rs 350 remains unclassified and outside that estimate. This is not a POS total or bank settlement.

## Screenshots

Captured from the running app with the synthetic demo shop.

<table>
  <tr>
    <td width="33%"><img src="docs/img/home.png" alt="Home screen"><br>Home: one mic, today's hisaab and <b>Try a no-bill close</b>.</td>
    <td width="33%"><img src="docs/img/close-review.png" alt="Editable close rows"><br>One sentence becomes editable rows. Nothing is saved before <b>haan</b>.</td>
    <td width="33%"><img src="docs/img/close-saved.png" alt="Dated saved close"><br>Saved close after the Rs 350 receipt was marked as today's sale: Rs 4,420 estimated paid sales, Rs 150 still to classify.</td>
  </tr>
  <tr>
    <td><img src="docs/img/upi-classify.png" alt="UPI classification controls"><br>Each UPI receipt: <b>Bikri</b>, <b>Purana udhaar</b> or <b>Rakam baantein</b> (split).</td>
    <td><img src="docs/img/ears-mode.png" alt="Ears mode"><br>Ears mode: large text, spoken reply, answer by voice.</td>
    <td><img src="docs/img/supplier-review.png" alt="Supplier shortfall review"><br>Supplier shortfall review before anything is saved.</td>
  </tr>
</table>

<img src="docs/img/close-review-wide.png" alt="Close review on a desktop screen beside the counter">

## Honest limits

- This is a prototype; the team has not run a kirana field pilot. See [research and pilot questions](docs/research.md).
- Estimated paid sales depend on the cash movements and receipt classifications recorded. Missing opening cash, owner cash, supplier refunds or unresolved UPI can change the estimate.
- Browser microphone recognition uses the browser speech service and needs internet, a supported browser and microphone permission. Offline support covers typed or supplied transcripts, not speech recognition.
- Phrase evaluation checks a fixed transcript corpus. It does not measure microphone accuracy across devices, accents, noise or spontaneous speech.
- Chatter filtering is heuristic. Owners should inspect the proposal and filtered text before confirming.
- Wispr Flow is a separate optional app. Optional AI-assisted rewrites and photo reading need a configured key.
- WhatsApp follow-up opens a draft for the owner to review and send. Public shop and customer khata pages need a reachable deployment.
- Demo data is synthetic. Use a new shop for empty records and do not treat a demo close as a merchant record.

## Tech stack

- Python, FastAPI and SQLite; money-moving logic uses integer paise.
- HTML, CSS and JavaScript modules; no frontend build step.
- Browser speech where supported, typed commands and optional Wispr Flow input.
- Local language dictionaries, transliteration and rules; optional AI is outside the core command path.
- Docker Compose with persistent SQLite storage.
- Pytest and phrase-corpus evaluations under `backend/`.

## Licence

BolDukaan is released under the [MIT License](LICENSE).
