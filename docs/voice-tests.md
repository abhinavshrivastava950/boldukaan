# Hey BolDukaan audio tests

Google Web Speech processed 20 prerecorded neural-TTS WAVs in 37 clip-and-locale trials. It returned 35 transcripts. We replayed each through the frontend wake gate and the pinned BolDukaan engine at `3a248e6`. The test suite includes all 37 inputs, including the two missing transcripts.

**Wake detection passed on 25/25 decoded wake trials and 25/27 planned wake trials.** Neither of the two negative clips woke the app in either locale. **The full expected outcome passed in 28/37 trials (75.7%).** This score includes missing transcripts, wrong intents and wrong proposed amounts. It also includes two local stop-routing checks. Microphone timing, audio cancellation and performance with live shopkeepers require separate tests.

## Clip results

Paired results list Hindi first and English second. Gujarati, Kannada and Marathi each use their own locale. A pass requires the expected action and, for money or stock, the expected amount, person or quantity in the read-back.

| WAV | Wake from the supplied transcripts | Transcript replay result | Native Chrome WAV result |
| --- | --- | --- | --- |
| `01_wake_hi_alone.wav` | 2/2 | 2/2. Opened a listening turn without an engine command. | PASS. `ही बोल्ड दुकान` woke the app after the observed variant was added. |
| `02_wake_hi_udhaar.wav` | 2/2 | 2/2. `credit_amount` asked to write ₹200 to Ramesh’s khata. | PASS. Woke and read back a ₹200 credit draft for Ramesh. |
| `03_haan_hi.wav` | 0/2, expected | 2/2. With an open ₹20 review, `हां` and `han` each confirmed the draft in their own shop. | FAIL. No usable final from the short confirmation clip. |
| `04_wake_hi_khata.wav` | 2/2 | 2/2. `nav.khata` opened Khata. | PASS. Woke and opened Khata. |
| `05_wake_hi_hisaab.wav` | 2/2 | 2/2. `insights.day` gave the day summary and said the opening amount was needed for an estimate. | PASS. Woke and returned the day summary. |
| `06_wake_mix_stock.wav` | 2/2 | 2/2. `stock.receive` asked to add 10 kg of Chawal. | PASS. Woke and read back 10 kg of Chawal against the seeded product. |
| `07_wake_mix_return.wav` | 2/2 | 0/2. `के बोल दुकान` and `ke bol dukaan` woke the app. The engine asked for clarification instead of proposing the exchange. | FAIL. Woke on `फिर बोल दुकान` and asked for clarification. |
| `08_wake_hi_close.wav` | 2/2 | 0/2. Both transcripts turned the ₹500 opening into `5:07`. The engine entered `galla.count` and asked for an amount. | FAIL. Woke and transcribed 500, 260, 150 and 4200. The engine entered `galla.count` and asked for an amount. |
| `09_wake_en_stock.wav` | 2/2 | 2/2. “Add” became `एट` or `at`. The engine still asked to add 10 kg of Chawal. | FAIL. Woke. The seeded rerun interpreted `एट` as an item-entry command and asked for a price. |
| `10_wake_en_query.wav` | 2/2 | 1/2. Hindi `हाउ मच दोएस रमेश तो` prompted clarification. English `how much does Ramesh o` returned Ramesh’s ₹500 balance. | FAIL. Woke. The Hindi recognizer dropped “owe” and the engine asked for clarification. |
| `11_wake_hinglish_payment.wav` | 2/2 | 0/2. Both transcripts changed ₹150 to ₹10,050. The engine read back ₹10,050 and asked for confirmation. Sita’s ledger stayed unchanged in both trials. | UNVERIFIED. The isolated trial could not reach the test server during startup. |
| `12_neg_hi_dukaan_band.wav` | 0/2, expected | 2/2. `आज दुकान जल्दी बंद करनी है` and `Aaj dukaan jaldi band karni hai` produced no command. | PASS. Transcribed `आज दुकान जल्दी बंद करनी है` without waking. |
| `13_neg_en_busy.wav` | 0/2, expected | 2/2. Both transcripts of “The shop is very busy today” produced no command. | PASS. Transcribed the sentence without waking. |
| `14_wake_gu_udhaar.wav` | 1/1 | 1/1. `credit_amount` asked to write ₹200 to Ramesh’s khata. | PASS. Woke in Gujarati and read back ₹200 for Ramesh. |
| `15_undo_hi.wav` | 0/2, expected | 2/2. Bare undo reversed the prepared ₹20 entry and restored the previous balance. | PASS. Bare `गलत हो गया` restored the prior balance after the prepared entry. |
| `16_ruko_hi.wav` | 0/2, expected | 2/2. The frontend recognized both transcripts as local interrupt commands. | FAIL. No usable final from the short interrupt clip. |
| `17_wake_pause_then_command.wav` | 2/2 | 2/2. `balance_query` read Ramesh’s ₹500 balance. The supplied transcripts combine both segments. | PASS. Native results split at the pause. The bare second segment returned Ramesh’s balance. |
| `18_ok_boldukaan_upi.wav` | 0/2 | 0/2. Both transcript results were missing. | PASS. Woke on `ओके बोल दुकान` and returned the UPI summary. |
| `19_wake_kn_khata.wav` | 1/1 | 1/1. `nav.khata` opened Khata. | PASS. Woke in Kannada and opened Khata. |
| `20_wake_mr_udhaar.wav` | 1/1 | 1/1. The engine resolved `रमेशला` to Ramesh and asked to write ₹200 to his khata. | PASS. Woke in Marathi and read back ₹200 for Ramesh. |

## Reproduce

1. Use the WAV files, `manifest.json` and `asr_transcripts.json` in the team’s `C:/boldukaan-wt/_team/audio/` directory. The audio is mono 16 kHz, 16-bit PCM. The JSON captures the Google Web Speech output by locale.
2. Run `node --test frontend/tests/wake.test.mjs` to verify the exact transcripts and command tails. The test also checks ordinary speech, quoted wake words and split wake-and-command turns.
3. For the engine replay, pass each extracted command to `Shop.handle(command, source="voice", language=locale)` with the pinned CI Python. Start with a fresh shop per result. Seed Ramesh Kumar and Sita Devi with ₹500 outstanding and Chawal priced at ₹60 per kg. For clip 03, prepare a ₹20 credit review. For clip 15, confirm that same fixture credit before replaying the undo. Compare the intent, reply, amount and resulting balance with the table.

## Native browser audio and interaction checks

In Chrome 158.0.8127.38 on Windows, the native WAV matrix passed **13/20 planned trials**. Nineteen trials reached the browser and one stopped during test-server setup. The native recognizer and real engine handled the audio and commands. The harness opened the fake microphone with Chromium’s `--use-fake-ui-for-media-stream`, `--use-fake-device-for-media-stream` and `--use-file-for-fake-audio-capture=<file>.wav%noloop` flags, verified audio energy on the fake capture device, and passed its audio track to native `SpeechRecognition.start(track)`. The no-argument path returned transcripts unrelated to the fixtures on this runner. Native Edge WAV playback remained inconclusive. [Chromium fake audio flags](https://chromium.googlesource.com/chromium/src/+/HEAD/media/base/media_switches.cc) · [Chromium audio-track recognition implementation](https://chromium.googlesource.com/chromium/src/+/70bd53b1fffc88167c049e6994e5167a3a78da03/third_party/blink/renderer/modules/speech/speech_recognition.cc)

Separate simulated-speech checks passed in Chrome and Edge for the app-bar toggle, interim wake chime, same-breath command, interruption by “ruko”, bare follow-up, immediate restart, network backoff, permission denial and resume on reload. Both browser consoles were clean.
