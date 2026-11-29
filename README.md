# BolDukaan

Run your kirana by voice. Say what arrived, what sold or who owes what, then review what the shop will record.

[Pitch deck](docs/deck/BolDukaan-pitch.pdf) · [Video script](docs/video-script.md) · [Kirana research](docs/research.md)

## Start it

With Docker and Compose installed, run from the repository root.

```sh
docker compose up
```

Open [BolDukaan on port 8000](http://localhost:8000). The demo shop and its
sample data load on first run. The app starts with no API key and no `.env`.
[.env.example](.env.example) lists the optional settings. Compose keeps the
shop's local SQLite data in a named volume.

## What to say

Start from the demo shop with an empty active bill. Type in the command field
or use the mic in Chrome or Edge. Say `haan` or select the confirmation button
when the app reads back a change. Each row describes its own short sequence.

| Try | Say or enter | What you see |
| --- | --- | --- |
| Supplier promise | “Sharma Traders ne Surf ke das ke saath do free bole the. ₹960 ka bill hai, lekin das hi aaye.” Then “haan.” | The review shows 12 packets promised, 10 received, and 2 pending. The deal price was ₹80 per packet and the effective cost is ₹96 at the received count. |
| Follow up on the shortage | “Sharma ko message bhejo.” Then, on the next delivery, “Sharma ne ek packet de diya” and “haan.” | The app prepares a WhatsApp draft. The issue drops from two missing packets to one. |
| Split a bill | “Ramesh ka bill,” then “paanch kilo aata,” then “dedh sau UPI, baaki Ramesh ke khaate mein,” then “haan.” | The ₹225 bill closes with ₹150 recorded as UPI and ₹75 added to Ramesh's khata. |
| UPI inbox | Start an empty bill with “ek Maggi.” Paste `You received ₹14.00 from Demo Payer. UPI Ref: DEMO0005`, then say “haan” and “UPI inbox.” | This sample receipt is matched to the ₹14 bill. The inbox result shows the receipt in the API card. |
| Close the galla | “Galle mein 900 rupaye hai,” then “haan.” | The cash count compares ₹900 with expected cash and records the difference. Expected cash reflects that day's demo activity. |
| Regional speech | “ಎರಡು ಕಿಲೋ ಅಕ್ಕಿ ಕೊಡಿ” or “eradu kilo akki kodi.” | The counter adds two kilos of rice. The built-in parser also covers Tamil, Telugu, Marathi, Bengali, Gujarati, Punjabi and Malayalam. |
| Wispr Flow | Open Voice options, enable Wispr Flow and dictate “aaj ki bikri” into the command field with the installed Flow app. Review the text and select **Run command**. | The transcript is labelled Wispr Flow dictation, and the reply shows today's sales. |
| Share the shop | “Dukaan ka link do” or “Ramesh ko reminder bhej do.” | Get the storefront link or a WhatsApp reminder draft with a customer-specific khata link. |

## How it works

1. Browser speech, Wispr Flow or typing supplies a transcript. The language
   packs normalize native script, Roman spellings, numbers and grocery terms
   into the parser's shared vocabulary.
2. The local rules parser proposes an intent. The shop engine and feature
   handlers validate names, products, amounts and shop scope. They ask when a
   match is ambiguous and request confirmation for money-moving changes.
3. SQLite commits linked writes in one transaction, stores money in integer
   paise, and records undo as reversals for committed transactions. The API
   returns a reply, a structured card where available, and updated shop state.
4. The browser displays the result and can read the reply aloud. The PWA can
   queue commands for replay when it reconnects to the shop server.

See the [architecture and interfaces](docs/architecture.md).

## Prototype limits

- Browser dictation uses Chrome or Edge speech recognition and needs an
  internet connection. Wispr Flow uses its separately installed app. When
  dictation is unavailable, use the command field. The local rules and
  database run without an external model.
- The optional AI fallback can help with unusual phrasings. Without an API
  key, familiar phrases use the built-in parser. Replies use Hinglish on
  screen and Hindi speech text. Language coverage is broader for input.
- UPI QR opens a payment app. A pasted receipt is an input for owner review.
  Statement reconciliation uses imported CSV data. There is no live bank
  feed in the demo. WhatsApp links open drafts for the owner to send.
- Storefront and khata links resolve against the running server. To share
  beyond your machine, use a server that the recipient can reach. Offline
  commands wait to be replayed before they affect the shop's books.
- The examples and reports use demo data. We have measured transcript parsing
  and have yet to run a kirana field trial. [Language coverage](docs/languages.md)

## Checks

From `backend/`, with the project dependencies and pytest installed.

```sh
python -m pytest -q
python -m app.eval
python -m app.eval tests/phrases_multilang.tsv
```

The shared transcript suite passed **116/116**. The regional transcript suite
passed **296/296**, with **37/37 per language**. The suites pass written
transcripts to the parser and check the expected intent and recorded fields.
These results measure parsing, with microphone accuracy outside the benchmark.

[MIT licence](LICENSE)
