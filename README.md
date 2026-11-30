# BolDukaan

**A voice-first counter that closes the kirana day without itemised bills.**

[![CI](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml/badge.svg)](https://github.com/abhinavshrivastava950/boldukaan/actions/workflows/ci.yml) [![Docker Compose](https://img.shields.io/badge/Docker-Compose%20up-2496ED?logo=docker&logoColor=white)](docker-compose.yml) [![No API key](https://img.shields.io/badge/Core-0%20API%20keys-16875B)](.env.example) [![13 input varieties](https://img.shields.io/badge/Parser-13%20input%20varieties-6C5CE7)](docs/languages.md) [![MIT License](https://img.shields.io/badge/License-MIT-222222)](LICENSE)

CI runs on every push. BolDukaan is a voice-first counter, khata and day-close assistant for kiranas. Type commands, use browser speech where supported, or dictate with Wispr Flow. The local parser and ledger need no API key. [Kirana research and pilot questions](docs/research.md) | [Architecture](docs/architecture.md) | [Demo video script](docs/video-script.md)

## The problem

These are design constraints to test with shop owners, not claims about every kirana.

1. **No-bill culture.** Some shops close from a cash count and payment records without itemising every sale.
2. **Only UPI is digital.** UPI notifications may be the digital payment record while cash, customer credit and supplier discrepancies stay in memory, paper or messages.
3. **Typing does not fit the counter.** Owners have their hands and attention on customers and goods; short spoken commands and a review step fit that work better.
4. **The counter is noisy.** A customer or helper can interrupt a command. BolDukaan has a conservative chatter filter, and owners can inspect the transcript and correct a proposal.

## What makes it work

| Innovation | What it does | Proof for judges |
|---|---|---|
| **Close today** | One sentence drafts opening cash, payout, cash khata repayment and drawer count as editable rows. One confirmation saves a dated record with one undo. | In the current demo tour, the review shows a Rs 4,200 count, Rs 500 opening, Rs 260 spoken payout and Rs 150 Ramesh repayment. The saved card reports Rs 4,070 estimated paid sales, Rs 350 UPI still to classify, and zero itemised bills. [Running-app screenshot](docs/img/no-bill-close.png) |
| **Bulk UPI from SMS** | Reviews pasted payment messages, skips duplicate references and offers khata matching before recording. Unclassified receipts stay visible in the close. | The tour's two unique notifications total Rs 500. The duplicate Rs 350 reference counts once; choosing Sita and confirming moves her demo balance from Rs 120 owing to Rs 30 credit. |
| **One mic and voice navigation** | The shared mic stays available as screens change. Voice commands can navigate screens and control labelled actions. | Say `khaate torisi` to open Khata. The phrase evaluator also covers navigation and screen actions. |
| **13 offline input varieties** | Local transcript parsing supports Hindi, Hinglish, English and ten regional languages, including Sindhi and Marwari. This is offline text parsing, not offline microphone recognition. | Current evaluator counts: 166/166 core phrases, 51/51 feature phrases, and 594/594 regional and mixed phrases. [Language coverage and limits](docs/languages.md) |
| **Chatter guard** | Conservatively filters distinct side-conversation fragments and shows what it removed. | Use the chatter example in the evaluator; inspect the retained command and filtered text before confirming. |
| **Read-back before money moves** | Reads the person, amount and action back and waits for confirmation. | `Ramesh ko 200 udhaar likho` proposes a credit; `haan` records it. |
| **Append-only ledger** | Undo and correction add reversal records, preserving the original entry in history. | Confirm a money entry, say `galat ho gaya`, then inspect Activity. |
| **Supplier shortfalls** | Tracks promised and received quantities, shortages, unit costs, references and follow-up drafts. | The demo card shows 12 promised, 10 received, 2 pending, Rs 80 quoted and Rs 96 received per packet. [Supplier review screenshot](docs/img/supplier-review.png) |
| **Wispr Flow** | Accepts Flow dictation in the shared command field. The transcript stays visible until the owner runs it. | Dictate a command, check the transcript and press Run command. Flow is optional. |

## 30-second quickstart

Install Docker with the Compose plugin, then run:

```sh
docker compose up
```

Open [http://localhost:8000](http://localhost:8000). The first-run assistant lets you choose a language, optionally test the browser microphone, and select **Demo dukaan dekhiye** or create **Apni dukaan shuru karein**. In the demo, use **Try a no-bill close** to start the guided tour. It takes about a minute and can be restarted.

The core app runs without an `.env` file or API key. Optional integrations are listed in [.env.example](.env.example). Compose keeps SQLite data in a named volume.

## Judges' test script

Use the synthetic demo shop. The exact tour path below was run in Chrome against the local app on 2026-11-30. Amounts in the demo can change if the seed changes.

| Do or say exactly | Expected result |
|---|---|
| First-run assistant: **Demo dukaan dekhiye**; then press **Start fresh demo**. | The guided tour starts with no itemised bills for today. |
| Supplier step: `Sharma Traders ne Surf ke das ke saath do free bole the. Nau sau saath rupaye ka bill hai, lekin das hi aaye.` Confirm the review. | Supplier review shows 12 promised, 10 received and 2 pending. The next step prepares a WhatsApp draft; it does not send it. |
| UPI step: paste the three messages below, review, and press **Haan**. Choose **Sita Devi ka khata**, then press **Haan** again. | The repeated Rs 350 reference counts once. Sita's demo balance changes from Rs 120 owing to Rs 30 credit. The other Rs 350 stays unclassified for the close. |
| Close step: `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain.` | One review card shows the four requested rows and the UPI question. In this seeded demo it reads Rs 4,070 estimated paid sales and Rs 350 UPI still to classify. |
| Press **Haan** once on the close review. | A dated close record appears, with zero itemised bills. The tour shows the saved date and the Rs 350 open UPI classification. |

The UPI notification text is synthetic:

```text
You received ₹350.00. UPI Ref: DEMO3501
You received ₹150.00 from Sita. UPI Ref: DEMO1502
You received ₹350.00. UPI Ref: DEMO3501
```

The tour reset preserves sample cash history, including a Rs 200 payout and Rs 60 cash expense. The close sentence adds a Rs 260 payout and Rs 150 repayment; those entries explain the current Rs 4,070 estimate. The Rs 350 unclassified UPI is shown separately and is not counted as paid sales. This is a demo estimate, not a POS total or bank settlement.

### Screenshots from the running app

Captured in Chrome against a local in-memory app. Demo data is synthetic; the screens use the light theme.

| First-run setup | Empty Suppliers |
|---|---|
| ![First-run assistant](docs/img/setup.png) | ![Empty Suppliers view](docs/img/suppliers-empty.png) |

| Demo Counter | Supplier review |
|---|---|
| ![Demo Counter](docs/img/counter.png) | ![Supplier shortfall review](docs/img/supplier-review.png) |

| Close today |
|---|
| ![Saved close with estimated paid sales, unclassified UPI and zero itemised bills](docs/img/no-bill-close.png) |

## Honest limits

- This is a prototype; the team has not run a kirana field pilot. See [research and pilot questions](docs/research.md).
- Estimated paid sales depend on the cash movements and receipt classifications the owner records. Missing opening cash, owner cash, supplier refunds or unresolved UPI can change the estimate.
- Browser microphone recognition uses the browser speech service and needs internet, a supported browser and microphone permission. Offline support covers typed or supplied transcripts, not speech recognition.
- Phrase evaluation checks a fixed transcript corpus. It does not measure microphone accuracy across devices, accents, noise or spontaneous speech.
- Chatter filtering is heuristic. Owners should read the proposal and filtered text before confirming.
- Wispr Flow is a separate optional app. Optional AI-assisted rewrites and photo reading require a configured key.
- WhatsApp follow-up opens a draft for the owner to review and send. Public shop and customer khata pages require a reachable deployment.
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
