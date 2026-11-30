# Languages

BolDukaan parses counter transcripts offline in Hindi, Hinglish, English,
Kannada, Tamil, Telugu, Marathi, Bengali, Gujarati, Punjabi, Malayalam,
Sindhi and Marwari. The original eight regional packs accept native script,
Roman spellings and mixed transcripts. They cover zero to one hundred,
larger scales, fractions, grocery units and common grocery names. Counter
phrases cover adding and removing items, prices, khata, repayments, reminders,
today's sales, confirmation and undo. Regional navigation can open Counter,
Khata, Stock, Requests, Suppliers, Galla, UPI, Online, Bills, Activity and
Settings. Back or Home returns to the Counter.
For example, “ಖಾತೆ ತೋರಿಸಿ” (*khaate torisi*) opens Khata. Odia script and
digits can be transliterated, with Odia counter vocabulary outside the
current coverage.

Sindhi accepts Devanagari and Roman input, including Devanagari implosive
letters. Its number vocabulary covers zero through one hundred. Marwari
accepts Devanagari and Roman input, with regional cardinal forms from zero
through twenty-four and the decades through one hundred. Both packs
recognize grocery units, money words, requests, khata commands and common
item names. Sindhi Arabic script is outside the tested coverage.

Mixed transcripts can switch vocabulary within the same sentence. For
example, “hik kilo ચોખા aur doy kilo Cheeni please” adds one kilo of rice
and two kilos of sugar. The parser looks for a matching phrase at each
position, gives a native script precedence when it identifies a pack and
preserves familiar Hindi and English words where a secondary reading could
change the meaning.

The command API accepts optional locale codes such as `kn-IN`. When the
transcript carries enough script or wording evidence, it works without a
locale. The picker sends `sd-IN` or `mwr-IN` for the new packs. Browser
recognition for those choices uses `hi-IN` as a Devanagari fallback and
spoken replies use Hindi. Wispr Flow or typing can supply the transcript
directly. The evaluator tests written transcripts. Microphone recognition
and regional accents require separate testing.

| Transcript set | Understood exactly |
|---|---:|
| Hindi, Hinglish and English combined | 157/157 (100%) |
| Kannada | 65/65 (100%) |
| Tamil | 65/65 (100%) |
| Telugu | 65/65 (100%) |
| Marathi | 65/65 (100%) |
| Bengali | 65/65 (100%) |
| Gujarati | 65/65 (100%) |
| Punjabi | 65/65 (100%) |
| Malayalam | 65/65 (100%) |
| Sindhi | 12/12 (100%) |
| Marwari | 12/12 (100%) |
| Hindi and English with Sindhi, Marwari or Gujarati | 50/50 (100%) |

Run these commands from `backend/`. Both suites exercise automatic language
detection. The regional and mixed fixture has 594 phrases. The original
eight packs have at least one native-script and Roman or mixed-script sample
for each screen.

```text
python -m app.eval
python -m app.eval tests/phrases_multilang.tsv
```

### Vocabulary references

- Sindhi numeral forms and grocery vocabulary were checked against the
  grammar and phrasebook published by the Sindhi Language Authority.
  [Sindhi numeral chapter](https://library.sindhila.org/book/35/read/1216) · [Let's Speak Sindhi](https://library-sindhi-sp-2020.s3.us-east-2.amazonaws.com/files/Let%27s_Speak_Sindhi-Faiz_Mohammed_Khoso-2020-complete.pdf)
- Marwari numeral and fractional forms were checked against the Marwari
  section of the Linguistic Survey of India.
  [Linguistic Survey of India, Rajasthan Part I](https://censusindia.gov.in/nada/index.php/catalog/34830/download/38518/LSI_RAJASTHAN_PART-I.pdf)
