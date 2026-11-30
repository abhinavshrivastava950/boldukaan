# BolDukaan demo video script

Target cut: **2:50**. Use the synthetic demo shop and keep **Demo data** visible. The story stays on one real counter job: speak a close, review it, confirm once, and see what still needs classifying. Do not present the estimate as a bank total or audited sales figure.

## Rehearse

Run `docker compose up` without an `.env` file or API keys. Select **Demo dukaan dekhiye**, tap **Try a no-bill close**, then start the fresh demo tour. Mute spoken replies if recording narration separately. Reset before each take. For the mixed-language clips, use the exact passing lines in [MIXED_CLOSE](../backend/tests/test_regional_day_close.py).

## Record in this order

| Time | Say or do | Show |
|---|---|---|
| **0:00-0:20** | Say: `Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain`. | The four editable rows appear in one close review. No write has happened yet. |
| **0:20-0:42** | Read the opening Rs 500, payout Rs 260, cash repayment Rs 150 and Rs 4,200 drawer count. Say **haan** once. | The dated close is saved; one undo reverses the group. The seeded tour shows Rs 4,070 estimated paid sales, Rs 350 UPI still to classify and zero itemised bills. |
| **0:42-1:08** | Open UPI classification. Explain the choices: old udhaar, today's sale, or a split. | Keep the unclassified receipt separate from the estimate. Show the dated record's share action. Say that next-morning statement reconciliation appends a correction and preserves the original. |
| **1:08-1:40** | Read these two real mixed-language close lines: 1) `Subah 500 cash the, દૂધવાળાને 260 rupees આપ્યા, Ramesh ने 150 purana udhaar cash ચૂકવ્યા, aur હવે ગલ્લામાં 4200 rupees છે.` 2) `સવારે 500 rupees હતા, doodh wale ko 260 cash diye, Ramesh ne જૂના ઉધારના 150 cash चुका दियो, aur ab galle mein 4200 cash hain.` | The parser produces the same opening, payout, repayment and count rows from each. These exact transcripts pass `test_regional_day_close.py`. |
| **1:40-2:12** | Say "Hey BolDukaan", turn on Ears mode, then speak a visible control label in Hindi or English. | Show the large-text listening view, transcript and spoken reply. Put the screen aside after activation to show hands-free use. |
| **2:12-2:35** | In a fresh draft, say `260 nahi 250`, `Ramesh nahi Mohan`, then `dusri entry 250 karo`. | Show the row changing in place and the confirmation becoming necessary again. |
| **2:35-2:50** | Narrate: "One sentence gives the owner a reviewed close. The record shows the estimate and what still needs a decision." | End on the close review and its UPI classification status. Keep **Estimated paid sales** and **UPI still to classify** legible. |

## Recording notes

The tour reset retains a seeded Rs 200 payout and Rs 60 cash expense. The close sentence adds a Rs 260 payout and Rs 150 cash repayment against Rs 500 opening cash and Rs 4,200 counted cash. The UPI fixture contains two unique receipts totalling Rs 500: one Rs 150 old-khata receipt and one Rs 350 unclassified receipt; a duplicate reference is counted once. This produces the tour's Rs 4,070 estimated paid sales. Reset and rehearse if seed data changes. Phrase transcripts and staged receipts are synthetic; microphone recognition and Wispr Flow are not measured by backend phrase evaluation.
