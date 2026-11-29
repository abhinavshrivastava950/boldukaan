# BolDukaan

**A kirana counter you run by talking.** The shopkeeper says the items while packing — *"do kilo aata, ek Surf, aadha kilo cheeni"* — and the bill builds itself and the total is read out. *"Ramesh ke khaate mein daal do"* puts it on credit after a spoken read-back. *"Ramesh ka kitna baaki?"*, *"Ramesh ne 200 diye"* and *"reminder bhej do"* run the khata. No typing, no forms, and no API keys needed.

Built for **India Runs on Voice** (Scaler × Wispr Flow), Round 2.

---

## Start it (one command)

```bash
docker compose up
```

Open **http://localhost:8000** in **Chrome or Edge**, allow the microphone, tap the mic (or hold **Space**) and speak in Hindi, Hinglish or English. No keys, no sign-up, and demo data is preloaded.

No microphone? Type in the box or tap one of the example chips. Everything works the same way.

Port 8000 busy? Pick another port and open http://localhost:8080:

```bash
PORT=8080 docker compose up                 # macOS / Linux / Git Bash
$env:PORT=8080; docker compose up           # Windows PowerShell
set PORT=8080 && docker compose up          # Windows cmd
```

## Try saying

| Say | What happens |
|---|---|
| do kilo aata, ek Surf aur aadha kilo cheeni | Three items join the bill; the total is spoken |
| aur ek Maggi | One more item |
| Ramesh ke khaate mein daal do | "Ramesh Kumar ke khaate mein ₹191 likhun?" — say **haan** |
| Ramesh ka kitna baaki hai | Balance and how long since the last entry |
| Ramesh ne 200 diye | Read back, then the payment is recorded |
| Ramesh ko reminder bhej do | A ready WhatsApp message with the amount due |
| Sunil ko 300 udhaar likho | There are two Sunils, so it asks which one instead of guessing |
| galat ho gaya | Undoes the last entry (with a reversal record, never a silent delete) |
| paise mil gaye / UPI se diya | Closes the bill as paid |
| pachaas rupaye ka tel / ₹50 का तेल | Sells by amount: as much oil as ₹50 buys |
| bread nahi chahiye | Takes it off the bill |
| ek kurkure | Not on the shelf list: it asks the price once and remembers it |
| aaj kitni sale hui | Today's sales, cash vs udhaar, and udhaar collected |
| दो किलो चीनी और एक मैगी | Devanagari works too (Chrome's Hindi recogniser returns it) |

## How it works

```
speech ──► browser speech recognition (Chrome/Edge, hi-IN or en-IN; free, no key)
       ──► transcript ──► POST /api/command
                            1. normalise   Devanagari + Roman Hinglish → one form, phonetic keys
                            2. parse       intent, items, quantities, units, customer, amount
                            3. validate    against this shop's own products, customers, balances
                            4. ask or act  read back money before writing; one SQLite transaction
       ◄── reply: Roman text for the screen + Devanagari for the voice (speechSynthesis, hi-IN)
```

What makes it work at a real counter:

* **Indian numbers the way people say them.** All 99 Hindi number words, plus *aadha, paav, sava, saade, paune, dedh, dhai*, *sau, hazaar, lakh*: "dhai sau" = 250, "saade teen kilo" = 3.5 kg, "paune do sau" = 175. "do" is only counted as 2 when a quantity is meant, so "daal do" ("put it in") is not read as the number 2.
* **Both scripts, one meaning.** A small Devanagari→Roman transliterator with Hindi schwa deletion plus phonetic keys means *चीनी*, *cheeni* and *chini* all match the same product, and *रमेश* matches the customer Ramesh.
* **Shop units.** kilo, gram, litre, ml, packet, piece, darjan; "250 gram chai patti" becomes 1 packet because the packet size is known; "ek litre doodh" becomes 2 half-litre packets.
* **The parser proposes, the engine decides.** No model writes to the database. Every name, amount and quantity is checked against the shop's records; money is read back before it is written; an unclear name gets a question, never a guess.
* **History is append-only.** Mistakes are fixed with reversal entries, so every customer's khata can be audited line by line.
* **Optional AI fallback.** Set `OPENAI_API_KEY` and phrasings the built-in parser does not know (or other Indian languages) are rewritten by the model into one plain command, which then goes through the same parser and the same checks. Without a key, everything above still works.

## Tests and accuracy

```bash
cd backend
pip install -r requirements.txt pytest
python -m pytest -q          # counter flows, numbers, transliteration
python -m app.eval           # phrase accuracy on tests/phrases.tsv
```

`tests/phrases.tsv` holds counter phrases in Roman Hindi, Devanagari and English with the exact result expected (intent, every item with quantity and unit, customer, amount). Add phrases recorded at a real shop and run `python -m app.eval your_file.tsv` to measure them.

## Run without Docker

```bash
pip install -r backend/requirements.txt
python -m uvicorn app.main:app --app-dir backend --port 8000
```

## Project layout

```
backend/app/lang/translit.py   Devanagari → Roman with schwa deletion
backend/app/lang/normalize.py  tokens and phonetic keys
backend/app/lang/numbers.py    spoken Hindi/Hinglish/English numbers
backend/app/lang/lexicon.py    shop vocabulary and units
backend/app/lang/parse.py      intent and item extraction
backend/app/engine.py          the counter: questions, checks, ledger, undo
backend/app/db.py              SQLite schema (append-only ledger)
backend/app/main.py            FastAPI app and API
backend/app/ai.py              optional AI rewrite (off without a key)
frontend/                      the counter screen (plain HTML/CSS/JS, no build step)
docs/api.md                    API contract
```

## Honest limits

* Voice input uses the browser's built-in speech recognition, which needs Chrome or Edge and an internet connection. Typing always works.
* The built-in parser understands Hindi, Hinglish and English. Other languages need the optional AI key for now.
* This is a single-shop prototype: no login, and the data lives in one SQLite file (a Docker volume).
* Demo customers have no phone numbers, so reminders open WhatsApp and let you pick the contact.

© 2026 BolDukaan team. All rights reserved.
