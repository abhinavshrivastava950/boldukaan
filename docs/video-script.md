# BolDukaan demo video

Target cut **2:45**. Use the seeded demo shop and an empty active bill. Keep
the counter, speaker output and command field visible. Put “Demo shop and
sample payments” on screen whenever the clip shows money. Allow a brief pause
for each read-back before confirming.

## Before recording

- Start with `docker compose up` and open `http://localhost:8000` in Chrome or
  Edge. Leave the optional keys empty. Rehearse on a fresh demo shop, then
  reset the demo before recording.
- Open **Voice options** and enable **Wispr Flow**. Check the installed Flow
  hotkey and make sure its real dictation overlay is captured. Speak the
  first supplier note through Flow. If it transcribes ₹960 or a packet count
  incorrectly, use **Edit** before running the command.
- Keep the sample UPI receipt ready to paste. Record receipt matching to a
  bill. No real payment or WhatsApp send is needed for the demonstration.

## Recording

| Time | Say or do, in order | Show |
| --- | --- | --- |
| **0:00–0:14** | Narrate “A kirana owner can take UPI, but the supplier promise, today's cash and the customer's khata still live in different places. BolDukaan lets the owner record them by speaking.” | Home and counter on the seeded demo shop. |
| **0:14–0:57** | Focus the field and dictate with **Wispr Flow**. “Sharma Traders ne Surf ke das ke saath do free bole the. Nau sau saath rupaye ka bill hai, lekin das hi aaye.” Keep the rendered amount as **₹960** if an edit is needed. On screen use **Run command**, wait for the review, then say “haan.” If the app first asks to create Sharma Traders, confirm that prompt and wait for the separate deal review before confirming the deal. | Flow overlay and transcript review, then the supplier card. Point at **12 promised, 10 received, 2 pending**, and the **₹80 to ₹96** effective unit cost. |
| **0:57–1:20** | “Sharma ko message bhejo.” Show the **WhatsApp draft** button without sending. “Sharma ne ek packet de diya.” Wait, then “haan.” Narrate “One packet came in. One is still owed.” | Supplier follow-up and the updated open shortfall. |
| **1:20–1:52** | “Ramesh ka bill.” “Paanch kilo aata.” “Dedh sau UPI, baaki Ramesh ke khaate mein.” Wait, then “haan.” | Bill total **₹225** and split read-back **₹150 UPI + ₹75 khata**. Hold on the confirmation and resulting balance. |
| **1:52–2:09** | With an empty bill active, say “ek Maggi.” Paste `You received ₹14.00 from Demo Payer. UPI Ref: DEMO0005`. Wait, then “haan.” | An explicitly labelled sample receipt is matched to the **₹14** bill after confirmation. |
| **2:09–2:28** | “Galle mein 900 rupaye hai.” Wait, then “haan.” | The drawer card shows **₹900 counted**, the expected total and the difference. |
| **2:28–2:38** | Select Kannada for browser speech and say “ಎರಡು ಕಿಲೋ ಅಕ್ಕಿ ಕೊಡಿ” (*eradu kilo akki kodi*). | The transcript and **2 kg Chawal** on the active bill. |
| **2:38–2:45** | Narrate “The counter starts without API keys. Our eight regional packs passed all 296 transcript checks.” | End on the app with the caption **296/296 regional transcripts · field pilot planned**. |

If the take runs long, cut the wait after the WhatsApp draft and trim the
opening narration. Keep one complete read-back and confirmation on screen.
