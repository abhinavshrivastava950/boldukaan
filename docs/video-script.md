# BolDukaan demo video

Target cut **2:45**. Keep the same empty-bill shop for the entire clip. Label
the amounts and SMS **Demo data**. Show real Wispr Flow dictation for the
closing line, with the transcript, read-back and resulting hisaab on screen.

## Set up the demo shop

Start the Wave 3 demo build with `docker compose up` and no keys. Rehearse
through the bulk UPI review and verify the closing estimate before recording.
Create a fresh shop with no itemised bills. Say each setup line and confirm
the read-back separately. The first two lines prepare balances for the
repayment demo.

1. “Ramesh ko 200 udhaar likho.”
2. “Sita ko 200 udhaar likho.”
3. “Galle mein 500 se shuru.”
4. “Galle se 200 doodh wale ko diye.”

Prepare this synthetic UPI notification batch to paste or share. The second
copy of the ₹350 receipt tests reference deduplication.

```text
You received ₹350.00. UPI Ref: DEMO3501
You received ₹150.00 from Sita. UPI Ref: DEMO1502
You received ₹350.00. UPI Ref: DEMO3501
```

Use the UPI review to make sure the ₹150 receipt is assigned to Sita's khata
and the ₹350 receipt stays a retail receipt. The two unique credits should
total ₹500. Open **Voice options**, enable **Wispr Flow**, and test the real
Flow shortcut on the device before recording. Reset to the prepared state
after rehearsal.

## Record in this order

| Time | Say or do | What the screen shows |
| --- | --- | --- |
| **0:00–0:13** | “Kiranas don't bill. BolDukaan doesn't need them to. Here’s how a shop that already takes UPI can close without an itemised bill.” | The shop's home, with the zero-bill demo label. |
| **0:13–0:34** | “Ramesh ne 150 nakad diye.” Wait for the repayment read-back, then “haan.” Narrate “This is money from an old khata entry.” | The ₹150 cash collection updates Ramesh's balance. |
| **0:34–1:05** | Open **UPI**, paste the three notifications into **UPI SMS ya app notifications**, and select **UPI messages dekhein**. Narrate “Sita’s payment goes against her khata. The repeated receipt counts once.” Confirm the review with “haan.” | Two unique payments worth ₹500. ₹150 is linked to Sita as a UPI khata repayment. |
| **1:05–1:39** | Focus the command field. With the installed **Wispr Flow** app, dictate “Aaj galle mein chaar hazaar do sau hai.” Review the transcript, select **Run command**, listen, then say “haan.” | The Flow overlay, transcript preview and cash count of ₹4,200. Keep the spoken read-back and confirmation in the cut. |
| **1:39–2:04** | “Aaj ki bikri kitni hui?” Narrate “The estimate is ₹4,100. It takes out the opening cash and old khata payments, and adds back the payout.” | The daily estimate and its breakdown. Hold on ₹4,200 − ₹500 + ₹200 − ₹150 + ₹500 − ₹150 = ₹4,100. |
| **2:04–2:33** | “Sharma Traders ne Surf ke das ke saath do free bole the. Nau sau saath rupaye ka bill hai, lekin das hi aaye.” Confirm the proposed supplier first if asked, then confirm the deal read-back. Say “Sharma ko message bhejo.” | The shortfall card shows 12 promised, 10 received and two pending. Show the WhatsApp draft without sending. |
| **2:33–2:45** | “One sentence at closing plus the UPI receipts gives the day’s hisaab. The prototype runs without API keys.” | The day card and the closing caption **Estimated sales · Zero itemised bills · Field pilot planned**. |

Trim the pauses around preparation and navigation first. Keep the UPI review
and full closing read-back in the final cut. The daily result is an estimate
for this staged scenario.
