# BolDukaan Design System — Familiar, Accessible, Easy UPI-Craft

**Direction:** Designed for a busy kirana owner on a phone in a bright shop — familiar like PhonePe / GPay, effortless with voice and UPI, and readable without squinting. Warm white paper surface (`#FFFDF7`), AAA near-black ink (`#111315`), deep peacock green (`#04473F`) as the single primary colour, electric lavender (`#5B26D6`) strictly for voice / Wispr Flow, and marigold (`#F59E0B` / `#823A00`) strictly for money owed. **Zero halftone, zero risograph patterns, zero gradients.**

---

## 1. Principles (Familiar · Accessible · Easy)

- **Voice-assistant first:** The Counter home leads with a centered **hero microphone orb** (`96px–116px`) and live voice states (`idle`, `listening`, `heard`, `thinking`, `speaking`), followed by a pill command composer, 3 tonal example phrases, and a calm secondary `Take the 60-second tour` action.
- **Calm surfaces, fewer borders:** Cards and controls separate cleanly via spacing, `--paper-2` soft tonal fills (`#F4F1E4`), and subtle `1px` hairlines (`rgba(4, 71, 63, 0.11)`) instead of heavy boxed outlines. Only active voice focus, semantic status tags, and keyboard focus rings (`3px solid var(--focus)`) carry heavy contrast borders.
- **Accessible:**
  - Body text **`>= 17px`** (`1.0625rem`, line-height `1.5`), readable secondary captions (`>= 15px`), large touch targets (**`>= 48px`** across buttons, nav tabs, composer, chips, khata rows, drawer toggles, selects, and `<summary>` headers).
  - Hero and ledger amounts **`>= 28px`** (`1.75rem`+ on `.today`/`.home-hisaab` summary strip, `.khata-total-value`, `.khata-amount`, `#bill-total`, `.ledger-sum-value`, `.galla-detail summary .num`, `.upi-entries li > .num`, `.supplier-costs strong`).
  - **WCAG AAA body text contrast** (`>= 7:1`) across light paper tokens; AA+ everywhere else.
  - Visible **`3px solid var(--focus)`** keyboard focus ring, no state encoded by colour alone (explicit Hindi/English labels + badges/borders), `prefers-reduced-motion` honoured; motion is reserved strictly for live voice/mic states.
  - **200% zoom & 320px–430px safe:** Zero horizontal overflow (`scrollWidth <= innerWidth`), `.voice-intro` stacks cleanly on narrow viewports, example chips wrap cleanly, and on short 200%-zoomed desktop viewports (`max-height: 620px`) the mobile bottom voice dock unfixes automatically so content remains unobstructed.
- **Easy home:** Home shows **the centered voice assistant (`Bolo`), today's hisaab as a unified soft-surface summary strip with one primary `Try a no-bill close` action, and khata dues as a clean contact list**, with **no charts on home** (`.sales-chart` hidden inside `#counter-view` / `.simple-home`, visible on Galla). Bills (`#bill`), Activity, Suppliers, Online, and Settings stay one tap away under tabs / More.

---

## 2. Colour Tokens (Light Default, AAA Contrast)

| Token | Light (Default) | Dark (`[data-theme="dark"]`) | Contrast & Role |
|---|---|---|---|
| `--paper` | `#FFFDF7` | `#0F1917` | Warm white shop ground |
| `--paper-2` | `#F4F1DF` | `#172623` | Subtle table header / active wash |
| `--card` / `--memo` | `#FFFFFF` | `#13201E` | Clean card & cash-memo receipt surface |
| `--ink` | `#111315` | `#FFFDF7` | Primary near-black ink (> 18:1 AAA on paper/card) |
| `--ink-2` | `#2A2F35` | `#E4E8E5` | Secondary text & labels (> 12.5:1 AAA) |
| `--ink-3` | `#434952` | `#BCC4BF` | Hindi/English hints & dates (> 8.5:1 AAA) |
| `--brand` | `#04473F` | `#48CBB8` | **Single primary colour (deep peacock green):** primary buttons, mic idle cap, active nav tab, big received totals (> 10:1 AAA) |
| `--voice` / `--voice-soft` | `#5B26D6` / `#EFE6FF` | `#B595FF` / `#2A1D4D` | **Electric lavender (voice / Wispr Flow only):** mic listening state, `Suna` heard bar, live transcript, Flow onboarding banner, voice bubble (> 7.3:1 AAA) |
| `--marigold` / `--marigold-ink` | `#F59E0B` / `#823A00` | `#FFB54C` / `#FFC466` | **Marigold (money owed only):** udhaar dues, khata amounts, low-stock warning, `UDHAAR` stamp (`#823A00` > 7.4:1 AAA) |
| `--green` / `--green-soft` | `#0E5E35` / `#E3F3EA` | `#5AD896` / `#133322` | **Leaf green:** money collected / `PAID` stamp (> 7.8:1 AAA) |
| `--red` / `--red-soft` | `#9E1F12` / `#FCEBE8` | `#FF7B6B` / `#3B1C18` | **Sindoor red:** errors and undo only (> 8.0:1 AAA) |

---

## 3. Typography (Anek Primary + Tiro for Big Amounts, Offline OFL)

- **Primary UI (`--font-sans`):** **Anek** variable (`wght 100..800`, `wdth 75%..125%`, Ek Type, Mumbai, OFL) across Latin, Devanagari, Bangla, Gujarati, Gurmukhi, Kannada, Malayalam, Odia, Tamil, and Telugu. Base size **`17px` (`1.0625rem`)**.
- **Large Rupee Amounts (`--font-display`):** **Tiro Devanagari Hindi** (OFL) reserved strictly for hero rupee totals (`>= 28px`) where its numeral and `₹` forms read cleanly at a glance.
- **Monospace:** Used **only** on `<kbd>`.

---

## 4. Coordinated Markup & View Contracts

- **Close today (`frontend/js/features/insights.js`):** the Galla view exposes `#close-today.close-today`, `#close-today-summary.close-today-summary`, `.close-today-head`, `.close-today-sales`, `.close-today-totals` / `.close-today-total`, `#close-today-classification.close-today-classification`, and `#close-today-review.close-today-review`. The summary shows sales basis, cash and UPI sales, new udhaar, repayments, expenses, counted cash, and expected cash. The review slot holds estimate evidence and the command reply sheet continues to host typed review cards.
- **Ears mode shell (`frontend/index.html`):** The voice module can open `.ears.ears-mode` / `#ears-mode[data-ears-shell]`, announce recognized text in `.ears-heard` / `[data-ears-heard]`, the spoken reply in `.ears-reply` / `[data-ears-reply]`, and voice-confirmation buttons in `.ears-actions` / `[data-ears-actions]`. `.ears-exit` / `[data-ears-exit]` is the exit control; `css/shell.css` owns its visual styling while the shell defines the structure and live regions.

- **Simple home (`styles.css`, `css/shell.css`):**
  - `#counter-view.simple-home`, `.home-voice`, `.home-ledger`
  - `#today.home-hisaab` with `.home-hisaab-metrics` / `.home-hisaab-metric` (plus `.today .tiles` / `.tile`) in a responsive 2-column UPI grid (`1fr` below `350px`), hiding `.sales-chart` on home.
  - `#khata.home-dues` with `.khata-list` / `.khata-row` / `.khata-amount` (`28px`, clean 2-line grid without avatars).
- **Cash-memo hooks (`styles.css`):** `#bill`, `.cash-memo-head` (`.cash-memo-shop`, `.cash-memo-label`, `.cash-memo-date`), `.cash-memo-closed` (`.cash-memo-closed-label`), and `.cash-memo-stamp[data-payment="paid"|"udhaar"|"split"]`.
- **Phone `'More'` navigation (`css/shell.css`):** `<nav class="view-nav">` 5-tab bar (`Counter`, `Khata`, `Stock`, `Galla`, `More`) opening `<dialog class="drawer view-more">` / `.view-more-sheet` / `.more-sheet` (`50px+` `.view-tab` / `.more-sheet-item` rows for `Bills`, `Suppliers`, `Online`, `Settings`).
- **Global confirmation sheet & per-screen hints (`css/shell.css`, `js/voice/voice.css`, `styles.css`):** `#reply-sheet` / `.reply-sheet` anchors bottom-centre (`max-width: 560px`, single-column body, no desktop side panel) directly above the persistent bottom voice bar, harmonized on `--card` with uniform perimeter borders (zero coloured left stripes) and `200%` zoom height safety; `#chips-label.screen-hint-copy` + wrapping `48px+` `.chip` examples sit above the composer.
- **Bottom-Centre Voice Bar (`css/shell.css`):** Fixed bottom-centre slim dark pill (`#voice-bar.voice-bar`, `48px+` keyboard/pointer target) showing only `.voice-bar-pill` when `data-state="idle"`, and expanding smoothly during `wake` / `listening` / `heard` / `thinking` / `speaking` / `reply` / `error` states to reveal `.voice-bar-level` (`--voice-level`), `.voice-bar-text`, and `.voice-bar-wake` (`#voice-wake-toggle`, `#voice-wake-status`).
- **Close Today (`css/galla.css`, `css/upi.css`, `css/shell.css`):**
  - `.close-today`, `.close-review`, `.close-row[data-kind="opening"|"payout"|"cash_repayment"|"count"|"owner_cash"|"supplier_refund"]` with small text direction tags (`Shuruat`, `Nakad gaya`, `Nakad aaya`, `Ginti` — zero coloured left stripes), `.close-row-label`, `.close-row-amount` text or `<input>`, `.close-row-note`, `.close-estimate` (`.close-estimate-label`, `.close-estimate-amount`), `.close-unclassified` (`.close-unclassified-amount`), `.close-missing`, `.close-classify` (`.upi-classify-row`, `.upi-classify-btn[data-choice="sale"|"old_udhaar"|"split"]`), `.close-record` (`.close-record-date`, `.close-record-lines`, `.close-record-evidence`, `.close-record-correction`), and `.btn-no-bill-close`.
- **Hands-Free Ears Mode & App-Bar Wake Capsule (`css/shell.css`):**
  - `body[data-ears="on"]`, `.ears` full-screen calm `--paper` stage (`.ears-state[data-state="sleeping"|"waking"|"listening"|"thinking"|"speaking"|"asking"]`, large `.ears-heard` & `.ears-reply` `22px–44px`, `56px` `.ears-actions` buttons with `[data-say]`, `52px` `.ears-exit`, zero glow), plus persistent topbar `.wake-control` capsule (`#voice-wake-toggle.wake-toggle` + `#voice-wake-status.wake-indicator[data-state]`), wrapping cleanly onto its own header row below `760px` so the brand and shop selector never clip.
- **All secondary views restyled:** `styles.css`, `css/shell.css`, `css/galla.css`, `css/stock.css`, `css/upi.css`, `css/online.css`, `css/requests.css`, `css/score.css`, `css/supplier.css`, `css/importer.css`, `css/tour.css`, `styleguide.html`.

---

## 5. Offline Font Licences

| Asset | Source | Licence |
|---|---|---|
| `anek-*-wdth-normal.woff2` (10 scripts) | `@fontsource-variable/anek-*` (Ek Type) | SIL OFL 1.1 (`frontend/fonts/anek-*.OFL.txt`) |
| `tiro-devanagari-hindi-*.woff2` | `@fontsource/tiro-devanagari-hindi` (Tiro Typeworks) | SIL OFL 1.1 (`frontend/fonts/tiro-devanagari-hindi.OFL.txt`) |
