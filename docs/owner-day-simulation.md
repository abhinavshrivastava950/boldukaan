# Three simulated owner days

This is a scripted simulation. No shopkeepers were recruited, no real transactions were recorded, and the results do not measure microphone recognition or adoption.

## Results

On `adc8d26` (`round2` at `7330668` and the regional fixes at `db1ee61`), **158 of 183 scheduled turns passed (86.3%)**. The runner sent 172 of those turns over HTTP. It withheld 11 approvals because the preceding response failed its checks. An approval of the wrong action could post an unintended transaction.

| Simulated owner | Pass | Fail | Approval withheld | Scheduled |
| --- | ---: | ---: | ---: | ---: |
| UP/Bihar, Hinglish | 55 | 4 | 2 | 61 |
| Surat, Gujarati and Marwari with Hindi and English | 50 | 6 | 5 | 61 |
| Bengaluru, Kannada and English with some Hindi | 53 | 4 | 4 | 61 |

Each persona starts with a separate empty shop. Over the day they open the drawer, set prices, receive stock, make cash and udhaar sales, record a cash repayment, share a UPI SMS twice, report a supplier shortfall, attempt a return and exchange, and count the drawer. They ask about the day's hisaab, Ramesh's outstanding balance, and UPI received. The three scripts use the same items and amounts so the expected balances can be checked consistently. [Utterances and shared day order](../backend/tests/owner_day_utterances.tsv)

## End-of-day checks

| Check | Expected | Observed |
| --- | --- | --- |
| Ramesh's udhaar | ₹100 after ₹150 in credit and ₹50 repaid in cash | ₹100 in all three shops |
| UPI SMS | One ₹125 receipt after the same reference is submitted twice | One ₹125 receipt in all three shops |
| Stock | Aloo 18 kg, Pyaaz 10 kg, Lux 5 pieces, Parle-G 21 packets | Aloo 17 kg in all three because the return failed. The other three items matched. |
| Drawer | ₹715 counted and expected, an empty bill, and ₹320 estimated sales | UP/Bihar and Bengaluru recorded ₹715 and estimated ₹320, but still showed a ₹30 drawer shortfall. Surat's close approval was withheld because an exchange phrase had added a ₹10 item to the open bill. |

The expected drawer comes from ₹500 opening cash, ₹225 cash sales, ₹50 cash repayment, a ₹30 cash refund, and a ₹30 supplier payout. The ₹320 sales estimate is ₹195 net cash sales plus ₹125 UPI.

## Failures filed with the team

| Scenario | Observed result | Owner |
| --- | --- | --- |
| “Ramesh ka udhaar dikhao” after a ₹150 credit sale | Asked for items to put on an empty bill instead of showing Ramesh's balance. The “kitna baaki” queries worked. | Neev |
| “aaj UPI kitna aaya” after a ₹125 SMS | Routed to checkout in every shop. The receipt and total were correct in state. The pre-count hisaab showed ₹0 in billed UPI without mentioning the ₹125 inbox credit. | Khazanchi and Galla |
| Mixed-language supplier shortfall in Surat and Bengaluru | The Surat command went to checkout. The Bengaluru command opened a bill. The Hinglish command recorded 12 promised, 10 received, and 2 pending. | Munshi |
| Aloo cash return and Parle-G exchange | All three return requests went to checkout. The exchange went to checkout in UP/Bihar, added a ₹10 line in Surat, and quoted the item price in Bengaluru. The missing refund left Aloo one kilo short of expected stock and the drawer ₹30 short of expected cash. | Neev and Bhandari |
| Surat's count and post-close hisaab | The count review still had a ₹10 open bill from the exchange. With that approval withheld, the later hisaab had no count-based estimate. | Neev and Bhandari for the exchange |

The Gujarati and Kannada stock arrivals now reach a stock receipt review. The replay also confirmed the regional fixes for the opening drawer amount, balance and hisaab questions, confirmation, and navigation.

## Reproduce

From the repository root on the team's pinned Windows environment:

```powershell
Set-Location backend
$env:PYTHONPATH = '.'
& C:/boldukaan-wt/_team/tmp/civenv/Scripts/python -X utf8 tests/run_owner_day_simulation.py --json owner-day-results.json
```

The runner starts the application on a loopback HTTP port with an in-memory database and AI fallback disabled. It uses public API routes to create shops, send commands and read back state. It submits voice steps as transcripts with `source=voice` and SMS as `source=share`. The JSON shows each phrase, reply, and failed assertion. The runner exits with code 1 when a scheduled turn or end-of-day check fails. [HTTP runner](../backend/tests/run_owner_day_simulation.py)
