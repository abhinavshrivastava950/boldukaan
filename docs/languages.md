# Languages

BolDukaan parses counter transcripts offline in Hindi, Hinglish, English,
Kannada, Tamil, Telugu, Marathi, Bengali, Gujarati, Punjabi and Malayalam.
The eight regional packs accept native script, Roman spellings and mixed
transcripts. They cover quantities from zero to one hundred, hundreds and
thousands, half and quarter, grocery units and common grocery names. Counter
phrases cover adding and removing items, prices, khata, repayments, reminders,
today's sales, confirmation and undo. Regional navigation can open Counter,
Khata, Stock, Requests, Suppliers, Galla, UPI, Online, Bills, Activity and
Settings. Back or Home returns to the Counter.
For example, “ಖಾತೆ ತೋರಿಸಿ” (*khaate torisi*) opens Khata. Odia script and
digits can be transliterated, with Odia counter vocabulary outside the
current coverage.

The command API accepts optional locale codes such as `kn-IN`. When the
transcript carries enough script or wording evidence, it works without a
locale. The vocabulary is tuned for the demo catalog and common counter
wording. The evaluator tests transcripts supplied to the parser. Microphone
recognition and the range of regional accents require separate testing.

| Transcript set | Understood exactly |
|---|---:|
| Hindi, Hinglish and English combined | 134/134 (100%) |
| Kannada | 65/65 (100%) |
| Tamil | 65/65 (100%) |
| Telugu | 65/65 (100%) |
| Marathi | 65/65 (100%) |
| Bengali | 65/65 (100%) |
| Gujarati | 65/65 (100%) |
| Punjabi | 65/65 (100%) |
| Malayalam | 65/65 (100%) |

Run these commands from `backend/`. Both suites exercise automatic language
detection. The 520 regional phrases include 224 navigation cases, with a
native-script and Roman or mixed-script example for each screen in every pack.

```text
python -m app.eval
python -m app.eval tests/phrases_multilang.tsv
```
