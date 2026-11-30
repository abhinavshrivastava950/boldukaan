# BolDukaan demo video script

Target cut: **2:45**. Use the synthetic demo shop and keep the amounts labelled
**Demo data**. The central moment is one spoken close sentence, one editable
four-row review, one confirmation and one dated record. Do not present the
estimate as a bank total or audited sales figure.

## Rehearse

Run `docker compose up` without an `.env` file or API keys. Select **Demo
dukaan dekhiye**, then choose **Start fresh demo** on the tour card. Mute
spoken replies if recording narration separately. Use the UPI notification
fixture in [README.md](../README.md); confirm the unique receipts, choose
**Sita Devi ka khata**, then confirm the second review. The tour reads Sita's
balance before and after. Restart before recording.

## Record in this order

| Time | Say or do | Show |
|---|---|---|
| **0:00-0:15** | Narrate: "Some kiranas close from a drawer count and UPI receipts. BolDukaan can make that close without itemised bills." | Demo home and **Try a no-bill close**. Keep the demo label visible. |
| **0:15-0:40** | Choose **Start fresh demo**. In the tour, review Sharma's Surf deal and confirm. | Supplier card: 12 promised, 10 received, 2 pending; Rs 80 quoted and Rs 96 received per packet. |
| **0:40-0:55** | Run the supplier follow-up step. | A WhatsApp draft for owner review. Do not send it. |
| **0:55-1:27** | Paste the three UPI messages from the README. Press **Haan**, choose **Sita Devi ka khata**, and press **Haan** again. | Two unique receipts, Rs 500 total; duplicate reference counted once. Sita changes from Rs 120 owing to Rs 30 credit. |
| **1:27-2:00** | Run the close sentence: `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain.` | Four editable rows: opening Rs 500, payout Rs 260, Ramesh cash repayment Rs 150, drawer count Rs 4,200. The card also shows Rs 350 UPI still to classify. |
| **2:00-2:22** | Read the review aloud, then press **Haan** once. | Dated close saved; zero itemised bills; Rs 4,070 estimated paid sales; Rs 350 remains unclassified. Hold on the cash calculation and UPI receipt evidence. |
| **2:22-2:45** | Narrate: "The owner can see what went into the estimate and what still needs classifying. BolDukaan's core runs without API keys." | Close record and tour completion. Keep **Estimated paid sales** and **UPI still to classify** in frame. |

## Recording notes

The current tour seed includes a Rs 200 payout and Rs 60 cash expense. The
spoken close adds another Rs 260 payout, a Rs 150 cash repayment and a Rs 4,200
count against Rs 500 opening cash. Those values produce Rs 4,070 estimated
paid sales. The matched Rs 150 UPI receipt is old khata; the other Rs 350 is
unclassified and stays out of that estimate. If seed data or code changes,
rehearse and use the app's displayed figures. Phrase transcripts and staged
receipts are synthetic; the microphone and Wispr Flow service are not part of
the backend phrase evaluation.
