# BolDukaan

**Kiranas don't bill. BolDukaan doesn't need them to.**

For a kirana that already takes UPI and closes without itemised bills, share
the day's UPI receipts and say **“Aaj galle mein 4,200 hai.”** BolDukaan uses
the cash count, receipt totals and khata movements to estimate the day's
hisaab. An itemised counter bill is optional.

[Pitch deck](docs/deck/BolDukaan-pitch.pdf) · [Video script](docs/video-script.md) · [Research and competitor comparison](docs/research.md#where-boldukaan-fits)

## Start it

From the repository root with Docker and Compose installed.

```sh
docker compose up
```

Open [BolDukaan on port 8000](http://localhost:8000). The demo shop loads on
first run. The core runs with no API key and no `.env`. Optional settings are
listed in [.env.example](.env.example). A Docker volume keeps the SQLite data.

## Try a day with zero itemised bills

Use a fresh shop (or press **Take the 60-second tour**) for the zero-bill walkthrough.
Record the opening float and cash payouts as they happen. Type the phrases or
use the mic in Chrome or Edge.

| When | What to say or share | What to look for |
| --- | --- | --- |
| Open the drawer | “Galle mein 500 se shuru.” | Review and confirm the opening float. |
| Give udhaar or record a repayment | “Ramesh ko 200 udhaar likho.” Later, “Ramesh ne 150 nakad diye.” | Review the name, amount and payment mode. Say “haan” when the entry is correct. |
| Add UPI receipts | In **UPI**, paste the day's credit SMS into **UPI SMS ya app notifications** and select **UPI messages dekhein**. Review suggested khata matches, then confirm. | Payment references prevent re-importing the same receipt. Only khata collections linked to a customer are treated as repayments. |
| Close the day | “Aaj galle mein 4,200 hai.” | Review the count and the estimate. Use “aaj ki bikri kitni hui” to revisit the day. |

The estimate uses this cash-and-UPI calculation.

```text
cash counted − opening float + cash payouts − cash khata collections
+ UPI money recorded − UPI khata collections
```

Opening cash and repayments belong to other periods or transactions, so the
calculation removes them. Payouts are added back to account for cash that left
the drawer. The day and week views show khata given and collected alongside
sales. Missing inputs make the estimate incomplete, so compare it with the
source entries before relying on the total.

## Other things to try

| Try | Say or enter | What you see |
| --- | --- | --- |
| Supplier shortfall | “Sharma Traders ne Surf ke das ke saath do free bole the. ₹960 ka bill hai, lekin das hi aaye.” | Review 12 promised, 10 received, two pending, and ₹80 versus ₹96 per packet. Confirm, then ask “Sharma ko message bhejo” for a follow-up draft. |
| Wispr Flow | Enable **Wispr Flow** under **Voice options** and dictate the supplier note with the installed Flow app. Review the text and select **Run command**. | The preview identifies Wispr Flow. The app presents the proposed entry before saving it. |
| Regional speech | “ಎರಡು ಕಿಲೋ ಅಕ್ಕಿ ಕೊಡಿ” or “eradu kilo akki kodi.” | On the optional itemised counter, add two kilos of rice. |
| Optional split bill | “Ramesh ka bill,” “paanch kilo aata,” then “dedh sau UPI, baaki Ramesh ke khaate mein.” | The ₹225 demo bill closes after confirmation, with ₹150 UPI and ₹75 khata. |
| Share a khata link | “Ramesh ko reminder bhej do.” | A WhatsApp draft lets the owner share the customer-specific balance and payment link. |

## How it works

1. Browser speech, Wispr Flow or typing supplies a transcript. The local parser
   supports 11 input varieties across 10 speech locales, including mixed Hindi
   and English. Eight regional packs handle native script and Roman spellings.
2. Rules propose a command. The engine checks names, amounts and shop scope,
   asks about ambiguity and reads back money-moving actions for confirmation.
3. SQLite commits linked writes together, stores rupees as integer paise, and
   records undo through reversal entries. The app returns the confirmed result
   and a breakdown where available. [Architecture](docs/architecture.md)

## Prototype limits

- The no-bill result is an estimate from the entries the owner records and
  shares. A UPI notification is an input for review. Use the payment app or
  bank statement for settlement verification.
- Browser speech uses supported Chrome or Edge recognition and needs internet.
  Wispr Flow uses its separate app. Typing and the local parser are available
  without either provider. An OpenAI-compatible model can optionally help
  with unusual phrasing or draft rows from a khata photo. Manual entry and
  review work without the key. The engine handles all writes after review.
- WhatsApp links open drafts. Shareable shop and khata pages require a
  reachable server. Offline commands take effect after replay and confirmation.
- The scripted examples use demo data. The team has yet to run a kirana field
  pilot. [Research and pilot plan](docs/research.md)

## Checks

From `backend/`, with the project dependencies and pytest installed.

```sh
python -m pytest -q
python -m app.eval
python -m app.eval tests/phrases_multilang.tsv
```

The shared Hindi, Hinglish and English suite passed **134/134**. The regional
suite passed **488/488**, including **192 navigation phrases** and **61/61
per language**. These are [transcript checks](docs/languages.md).

[MIT licence](LICENSE)
