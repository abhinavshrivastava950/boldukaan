# Languages

BolDukaan parses counter transcripts offline in Hindi, Hinglish, English,
Kannada, Tamil, Telugu, Marathi, Bengali, Gujarati, Punjabi and Malayalam.
The eight regional packs accept native script, Roman spellings and mixed
transcripts. They cover quantities from zero to one hundred, hundreds and
thousands, half and quarter, grocery units and common grocery names. Counter
phrases cover adding and removing items, prices, khata, repayments, reminders,
today's sales, confirmation and undo. Odia script and digits can be
transliterated, with Odia counter vocabulary outside the current coverage.

The command API accepts optional locale codes such as `kn-IN`. When the
transcript carries enough script or wording evidence, it works without a
locale. The vocabulary is tuned for the demo catalog and common counter
wording. The evaluator tests transcripts supplied to the parser. Microphone
recognition and the range of regional accents require separate testing.

| Transcript set | Understood exactly |
|---|---:|
| Hindi, Hinglish and English combined | 104/104 (100%) |
| Kannada | 37/37 (100%) |
| Tamil | 37/37 (100%) |
| Telugu | 37/37 (100%) |
| Marathi | 37/37 (100%) |
| Bengali | 37/37 (100%) |
| Gujarati | 37/37 (100%) |
| Punjabi | 37/37 (100%) |
| Malayalam | 37/37 (100%) |

Run these commands from `backend/`. Both suites exercise automatic language
detection.

```text
python -m app.eval
python -m app.eval tests/phrases_multilang.tsv
```
