# BolDukaan Design System (Round 2b) — Wispr Flow × Indian Kirana Print Craft

**Direction:** A printed kirana counter on pale lemon-cream paper that connects visually to **Wispr Flow** without losing its Indian shopkeeper soul. Deep peacock green carries the shop ink and cash-memo totals, electric lavender marks every voice and Flow moment, hot marigold highlights money due and warmth, and a two-colour risograph halftone overprint anchors the header and listening mic.

---

## 1. Concept & Identity

- **Swappability test (*impeccable*):** Swap out the logo and name, and the screen still reads immediately as an Indian kirana counter built for voice: the peacock-and-lavender risograph halftone fascia band, the serrated cash-memo bill slip with its `Cash memo · कैश मेमो` masthead and `PAID` / `UDHAAR` rubber stamps, and the marigold-margined *bahi-khata* ledger in dual script.
- **Light paper is the default:** Pale lemon-cream paper (`#FFFDEB`) and white-ivory memo stock (`#FFFFFF`) are always the default (no automatic OS dark-mode switch). Explicit dark mode (`[data-theme="dark"]`) is reserved for an intentional Settings toggle.
- **Zero AI-slop tells:** Flat inks with zero CSS gradients, zero monospace UI labels (only `<kbd>`), zero uppercase tracked headers, zero 4-tile KPI grids, zero pill chips on numbers or example phrases, zero initials-in-a-box avatars, zero coloured stripes on cards, zero glowing orbs, zero arrows on buttons, zero full-page dot wallpaper.

---

## 2. Colour Tokens (WCAG AA Checked)

| Token | Light (Default) | Dark (`[data-theme="dark"]`) | Purpose |
|---|---|---|---|
| `--paper` | `#FFFDEB` | `#0F1917` | Pale lemon-cream rag paper (Flow nod) |
| `--paper-2` | `#F4F0D0` | `#172623` | Ledger fold / inactive tab wash |
| `--card` | `#FFFEF7` | `#13201E` | Ledger sheet paper |
| `--memo` | `#FFFFFF` | `#162421` | Cash-memo receipt paper |
| `--ink` | `#17181A` | `#FFFDEB` | Near-black carbon ink (> 16:1 on paper) |
| `--ink-2` | `#3A3D42` | `#D2D8D3` | Secondary copy (> 10:1) |
| `--ink-3` | `#595E66` | `#9BA59F` | Captions, rates, inline counts (≥ 6.1:1 AA) |
| `--brand` | `#04473F` | `#39B9A6` | **Deep peacock / neem green:** header halftone plate 1, wordmark, giant bill total, primary buttons, active nav mark (> 10:1 AA) |
| `--voice` / `--voice-bright` / `--voice-soft` | `#6C35EB` / `#8E5CFF` / `#EBD9FF` | `#A984FF` / `#BFA3FF` / `#2A1D4D` | **Electric lavender:** every voice / Wispr Flow moment (listening mic cap & riso ring, `Suna` heard bar, live transcript, Ctrl+Space voice bubble, Flow intro card) |
| `--marigold` / `--marigold-ink` | `#FF9F1C` / `#A34E00` | `#FF9F1C` / `#FFB54C` | **Hot marigold-saffron:** money due, khata vertical rule, low stock, `UDHAAR` cash-memo stamp (`#A34E00` text achieves > 5.7:1 AA on `#FFFDEB`) |
| `--green` | `#147041` | `#45C682` | **Leaf green:** money coming in (`Wapas aaya`, `Jama`, `PAID` stamp, WhatsApp link) |
| `--red` | `#B42818` | `#EB6552` | **Sindoor red:** errors and undo (`error` tone, `Reset demo`, reversals) only |

---

## 3. Typography (Indian Editorial Serif + Anek, Offline OFL)

- **Editorial Display (`--font-display`):** **Tiro Devanagari Hindi** (OFL) — echoes Wispr Flow's editorial serif for the wordmark, card titles, and the giant `₹` Bill Total while supporting Devanagari natively.
- **UI & 10-Script Body (`--font-sans`):** **Anek** variable (`wght 100..800`, `wdth 75%..125%`, Ek Type, Mumbai, OFL), vendored offline in `frontend/fonts/` across Latin, Devanagari, Bangla, Gujarati, Gurmukhi, Kannada, Malayalam, Odia, Tamil, and Telugu.
- **Monospace:** Used **only** on `<kbd>`.

---

## 4. Two-Colour Risograph Halftone System (Purpose-Gate, Zero Gradients)

1. **Shop Fascia Header Band (`halftone-band.svg` on `.topbar::before` + `.topbar::after`):** Two flat ink plates — deep peacock green (`#04473F`) and offset electric lavender (`#8E5CFF`, shifted `5px, 3px` with `mix-blend-mode: multiply`) — ramping smoothly from sparse pinpoints into dense cinema-poster dots across the header. Purpose: gives every screen an unmistakable Indian risograph print-poster signature and introduces the peacock × lavender visual pairing without gradients or page wallpaper.
2. **Listening Mic Rubber-Stamp Ring (`halftone-stamp.svg` on `.mic-halo::before` + `.mic-halo::after`):** Quiet (`0.28`) at rest; expands to `0.95` two-colour lavender × peacock overprint when `aria-pressed="true"`. Purpose: replaces blurred glow with a tactile riso print ring when listening.
3. **Printed Cash-Memo Teeth & Stamps (`conic-gradient` serrated edges on `.bill::before`/`.bill::after`, `perforation.svg` tear line, `.cash-memo-head`, `.cash-memo-stamp`):** Physically frames the live bill as a paper cash-memo slip using `.cash-memo-head` (`.cash-memo-label`, `.cash-memo-shop`, `.cash-memo-date`) and `.cash-memo-stamp` with halftone rubber-stamp impressions keyed on `[data-payment="paid"]` (leaf green), `[data-payment="udhaar"]` (marigold), and `[data-payment="split"]` (peacock brand) when a bill closes.

---

## 5. Views, Feature CSS & Mobile Navigation Contract

- **All views restyled:** `styles.css`, `css/shell.css`, `css/supplier.css`, `css/galla.css`, `css/online.css`, `css/stock.css`, `css/requests.css`, `css/score.css`, `css/upi.css`, `styleguide.html`, plus `#voice-root` / `.voice-bubble` overrides.
- **Phone `'More'` sheet (`css/shell.css`):** Keep the `< 1024px` bottom tab bar to primary tabs (`Counter`, `Khata`, `Stock`, `Galla`/`Requests` + `More`), opening `.view-more-sheet` / `.more-sheet` anchored directly above `--view-nav-h` with 46px `.view-tab` / `.more-sheet-item` rows for `Suppliers`, `Online`, and `Settings` (supports both `[hidden]` and `[popover]`).
- **Cash-memo hooks (`styles.css`):** `.cash-memo-head` (with `.cash-memo-label`, `.cash-memo-shop`, `.cash-memo-date`) for the printed header inside `#bill`, and `.cash-memo-stamp[data-payment="paid"|"udhaar"|"split"]` inside `.bill-foot` (rendered when a bill closes; `:empty` stays hidden).

---

## 6. Asset Sources & Licences

| Asset | Source | Licence |
|---|---|---|
| `anek-*-wdth-normal.woff2` (10 scripts) | `@fontsource-variable/anek-*` (Ek Type) | SIL OFL 1.1 (`frontend/fonts/anek-*.OFL.txt`) |
| `tiro-devanagari-hindi-*.woff2` | `@fontsource/tiro-devanagari-hindi` (Tiro Typeworks) | SIL OFL 1.1 (`frontend/fonts/tiro-devanagari-hindi.OFL.txt`) |
| `halftone-band.svg`, `halftone-stamp.svg`, `perforation.svg` | Original BolDukaan SVG patterns | MIT (repo `LICENSE`) |
