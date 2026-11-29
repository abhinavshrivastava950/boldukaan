# Kirana research for BolDukaan

This is desk research. BolDukaan has yet to run a field trial. The supplier
shortfall, bills and UPI receipts in the demo are staged examples.

| Finding | What the evidence supports |
| --- | --- |
| Kiranas account for about **91% of Indian grocery sales by value in calendar 2025**, with **86% projected for 2030**. | Redseer's market model estimates channel sales. The later figure is a forecast. These percentages describe grocery sales, with different denominators from FMCG sales or store counts. [Redseer, January 2026, p. 6](https://redseer.com/wp-content/uploads/2026/01/The-AOV-Trap-Why-Indias-Mass-Grocery-Still-Leans-on-Kiranas.pdf) |
| India has roughly **13–14 million kirana stores** in published estimates. | EY cites 13 million using earlier industry data. KPMG cites 14 million, and a June 2026 DPIIT release describes general trade as comprising more than 1.4 crore kiranas. Sources use different dates and definitions, so this is a range of reported estimates for the store universe. The share of stores that fit our pilot criteria remains unmeasured. [EY, 2024](https://assets.ey.com/content/dam/ey-sites/ey-com/en_in/news/2024/05/ey-realizing-ai-for-all-in-india-report.pdf) · [KPMG, March 2026](https://assets.kpmg.com/content/dam/kpmgsites/in/pdf/2026/03/winning-indias-consumer-decade-the-precision-led-gtm-blueprint-for-cxos.pdf) · [DPIIT via PIB, June 2026](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2272311&lang=1&reg=3) |
| In calendar 2025, UPI logged **143.82 billion person-to-merchant transactions**, with an average ticket of **₹592**. Worldline reports **over 731 million UPI QR codes**. | These figures cover UPI merchant categories across India. Transaction counts describe payments, and QR counts describe acceptance infrastructure. A single business can have multiple codes. [Worldline, India Digital Payments Report, CY2025, executive summary and pp. 16–17](https://worldline.com/content/dam/worldline/local/en-in/documents/one-web-all-the-publications/India-Digital-Payment-Report-Calendar-Year-2025-in-Review.pdf) |
| Paytm reported Soundbox deployment at **1.64 crore storefronts** in the quarter ended September 2026. | This is a company-reported footprint across merchant categories. A New Delhi grocery owner interviewed about Soundboxes described fake payment receipts and said he adopted the device to verify receipts. The interview illustrates a need for confirmation, and the deployment figure describes one provider. [Paytm, Q2 FY27 earnings](https://paytm.com/blog/investor-relations/paytm-q2-fy27-results-pat-225-crore-ebitda-rises-90-to-270-crore/) · [Rest of World, merchant interviews](https://restofworld.org/2023/india-sound-boxes-paytm-phonepe/) |
| Informal customer credit and supplier credit are distinct practices. | Redseer describes trusted customer credit as part of the kirana model, while IIM Bangalore's udaan Capital case describes trade credit as a financing product for small buyers and sellers. Indicus field cases describe supplier terms varying by product and relationship. The range of credit use and the frequency of supplier shortfalls are questions for fieldwork. [Redseer, January 2026](https://redseer.com/reports/why-indias-mass-grocery-still-leans-on-kirana-stores/) · [IIM Bangalore, udaan Capital case](https://digest.iimb.ac.in/2021/08/udaan-capital-building-resilience/) · [Indicus, informal business field cases](https://www.indicus.org/admin/pdf_doc/Indicus-White-Paper-on-Informal-Businesses.pdf) |
| **71%** of respondents in PayNearby's 2025 index named a smartphone as their primary business device. | This provider-sponsored survey covered **10,000 individuals and MSMEs** across retail-oriented segments including kiranas, pharmacies and travel agencies. The result supports testing a phone-first flow with those merchants. [PayNearby, MSME Digital Index 2025](https://paynearby.in/media/73-msmes-report-business-growth-via-digital-adoption-led-by-upi-and-smartphones-paynearby-msme-digital-index-report-2025/) |

## Where BolDukaan fits

The comparison describes the workflows each product highlights in its own
public material. Products overlap on UPI, voice and khata. BolDukaan's
starting point is the owner who already accepts UPI and routinely closes
without itemised bills. The share of shops that work this way is a pilot
question.

| Product | Workflow it documents |
| --- | --- |
| Vyapar | GST billing, barcode scanning, stock management and payment collection from invoices. [Vyapar grocery billing](https://x.vyaparapp.in/free/billing-software-for-retail-shop/grocery-store) |
| Khatabook | Digital credit ledger, reminders and UPI collections via QR or payment links. [Khatabook product overview](https://khatabook.com/en/) · [Khatabook features](https://khatabook.com/blog/khatabook-app-features/) |
| OkCredit | Digital bahi khata for tracking customer receivables and business payables. [OkCredit product overview](https://okcredit.in/) |
| GallaVoice | Voice capture for shop transactions and catalogue checks, with a customer khata and simulated WhatsApp reminders. [GallaVoice project README](https://github.com/U-Gaurav187/GullaVoice/blob/master/README.md) |
| Dukaan Dost | Voice-led khata and stock tracking, distributor reorders, WhatsApp voice orders and a spoken daily summary. [Dukaan Dost project README](https://github.com/Ankittian/Dukan_Dost) |
| UPI soundboxes | Devices such as Paytm Soundbox announce the amount received on a successful QR payment. [Paytm Soundbox support](https://business.paytm.com/support/how-does-the-soundbox-work) |
| BolDukaan | Close from a spoken cash count, owner-shared UPI receipts and khata movements. Optional itemised billing, supplier shortfall follow-up, 11 input varieties including Hinglish, MIT-licensed source and a no-key core. [README](../README.md) · [Language coverage](languages.md) · [MIT licence](../LICENSE) |

## What the pilot will test

Our first users are owner-operated kiranas already using a UPI QR and keeping
some combination of a paper khata, supplier messages or a hand-counted galla.
UPI familiarity gives us a starting point. We still need to establish whether
owners can close from records they already keep, whether the estimate agrees
with a manually checked day and whether they return for another close.

Ask owners to walk through their last close and their last supplier
discrepancy. With permission, replay anonymized examples and observe time to
the first correct read-back, correction rate, confirmed records and follow-up
completion. Track repeat use and resolution after the next supplier visit.
Count recovered stock or credits when the merchant verifies them.
