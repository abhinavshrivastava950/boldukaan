# BolDukaan demo video script

Target cut: **2:50**. Keep **Demo data** visible. Use one reproducible no-bills sequence: two synthetic UPI receipts, classify one as today's sale, leave the other pending, then close the day. Do not present the estimate as a bank total or audited sales figure.

## Rehearse

Run `docker compose up` without an `.env` file or API keys. Select **Demo dukaan dekhiye**, open the no-bills tour, and choose its fresh-demo reset. Enter `You received ₹350.00. UPI Ref: DEMO3501` and `You received ₹150.00. UPI Ref: DEMO1510`; classify the first as today's sale and leave the second unclassified. Use the exact hero close sentence below. Reset and replay before each take.

## Record in this order

| Time | Say or do | Show |
|---|---|---|
| **0:00-0:18** | Start the fresh no-bills demo and say: `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain`. | Four editable rows appear together. Keep the app's demo-data label visible. |
| **0:18-0:42** | Read opening ₹500, payout ₹260, Ramesh cash repayment ₹150, and drawer count ₹4,200. Say **haan** once. | One dated close saves. Show the grouped undo affordance. |
| **0:42-1:05** | Read the saved estimate: ₹4,420 estimated paid sales and ₹150 UPI still to classify. | The DEMO3501 ₹350 sale is included; DEMO1510 ₹150 remains separate. There are zero itemised bills. |
| **1:05-1:35** | Reconcile the result aloud: the owner reviews the drawer and receipts; the estimate is not a bank or settlement total. Show the dated record and share action. | Keep the original close visible. Explain that a next-morning statement correction appends a correction and retains the original. |
| **1:35-2:05** | Read these two passing mixed-language examples exactly: 1) `Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.` 2) `સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.` | Both produce the same four-row review and leave the ledger unchanged until confirmation. These are parser regression transcripts, not microphone-accuracy results. |
| **2:05-2:35** | Open Ears mode, demonstrate its large text and spoken reply, then activate a visible control by its label in a supported browser setup. | Show the screen-optional workflow. Do not claim wake-word accuracy; report that only from the separate real-audio test results. |
| **2:35-2:50** | Say: “Review the rows, confirm once, and see what still needs a decision.” | End on the saved close with **Estimated paid sales** and **UPI still to classify** legible. |

## Recording notes

The spoken amounts and two UPI messages are synthetic. The resulting screenshot/demo values are specific to the no-bills tour state on 2026-11-30: ₹4,420 estimated paid sales, ₹150 unclassified UPI, and no itemised bills. Browser speech recognition depends on browser support and its speech service. Written phrase tests do not measure microphone or wake-word performance. See [real-audio results](voice-tests.md) when available.
