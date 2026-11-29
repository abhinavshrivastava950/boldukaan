# BolDukaan Design System (Round 2) — Printed Kirana Counter

**Direction:** A printed object from an Indian kirana counter, not a SaaS dashboard. Warm unbleached rag paper by default, Ek Type's **Anek** across 10 Indian scripts, a printed cash-memo receipt with one giant rupee total, a ruled *bahi-khata* ledger page with no avatars, and cinema-poster halftone used purposefully twice.

---

## 1. Concept & Identity

- **Swappability test (*impeccable*):** Swap out the logo and name, and the screen still reads immediately as an Indian kirana counter: the sindoor-red rubber-stamp mic pad, the perforated cash-memo bill slip, the red-margined *bahi-khata* ledger in dual script, and the shop fascia halftone band.
- **Light paper is the default:** Rag paper (`#F6F1E5`) and receipt paper (`#FFFDF8`) are always the default (no automatic OS dark-mode switch). Explicit dark mode (`[data-theme="dark"]`) is reserved for an intentional Settings toggle.
- **No AI-slop tells:** Zero monospace UI labels, zero uppercase tracked headers (`TODAY`, `SALES`), zero 4-tile KPI grids, zero pill chips on numbers or example phrases, zero initials-in-a-box avatars, zero coloured stripes on cards, zero glowing orbs, zero arrows on buttons, zero full-page dot wallpaper.

---

## 2. Colour Tokens (2–3 Core + 1 Accent, WCAG AA)

| Token | Light (Default) | Dark (`[data-theme="dark"]`) | Purpose |
|---|---|---|---|
| `--paper` | `#F6F1E5` | `#171410` | Unbleached rag shop paper |
| `--paper-2` | `#EBE3D2` | `#221E18` | Ledger fold / active tab wash |
| `--card` | `#FFFDF8` | `#1E1A15` | Cash-memo & ledger sheet paper |
| `--ink` | `#1E1914` | `#F3ECE0` | Carbon ink (contrast > 14:1) |
| `--ink-2` | `#4A4238` | `#C8BFB1` | Secondary copy (> 8:1) |
| `--ink-3` | `#685F53` | `#9C9284` | Captions, rates, inline counts (≥ 4.6:1 AA) |
| `--red` | `#B42818` | `#E8624D` | **Sindoor accent:** mic stamp pad, udhaar owed, khata margin rule |
| `--green` | `#166B3D` | `#47C27E` | **Syaahi green:** money coming in (jama, collected, WhatsApp link) |
| `--amber` | `#875200` | `#E5AA42` | **Haldi ochre:** low-stock and voice warnings |
| `--blue` | `#224675` | `#7FA7E5` | Clarifying question icon & keyboard focus ring |

---

## 3. Typography (Indian-Script-First, Offline OFL)

- **Family:** **Anek** variable (`wght 100..800`, `wdth 75%..125%`) by Ek Type (Mumbai), vendored locally in `frontend/fonts/` across all 10 scripts: Latin, Devanagari, Bangla, Gujarati, Gurmukhi, Kannada, Malayalam, Odia, Tamil, and Telugu.
- **Hierarchy via weight and width, not caps or monospace:**
  - Wordmark: `21px–23px`, weight `760`, stretch `112%`.
  - Giant Bill Total (the single focal number): `48px–64px`, weight `780`, stretch `112%`.
  - Spoken reply: `20px–22px`, weight `600`.
  - Body, cash-memo lines, ledger rows: `15.5px–16px` with `tabular-nums lining-nums` (`.num`).
  - Monospace is used **only** for `<kbd>`.

---

## 4. Halftone & Pattern System (`frontend/patterns/`, Purpose-Gate)

Clean paper sits behind the entire workspace. Patterns appear only where they serve a specific physical print metaphor:

1. **Shop Fascia Halftone Band (`halftone-band.svg` on `.topbar::after`):** A graduated cinema-poster dot screen stepping from fine specks into dense sindoor red on the right side of the top fascia, anchoring the shop header in Indian print signage.
2. **Mic Rubber-Stamp Pad (`halftone-stamp.svg` on `.mic-halo`):** A concentric graduated Ben-Day halftone ring around the `88px`/`104px` crimson mic button, replacing blurred neon glow with a printed rubber-stamp pad impression.
3. **Cash-Memo Perforation (`perforation.svg` on `.bill-foot::before`):** A tear-off notch divider separating item lines from the rupee total.

---

## 5. Layout Rhythm & Motion

- **Asymmetric counter (`1440px`):** Quiet left navigation rail (`116px`) → open voice console + printed cash memo (`Bill`) on the left; unboxed running `Aaj` sentence (`Sales ₹1,265 · Cash ₹1,265 · Udhaar diya ₹0 · Wapas aaya ₹0`), ruled `Khata` ledger page (with red vertical margin line, no avatars), and flat `Kam stock` / `Activity` lists on the right.
- **Mobile (`390px`):** `16px` gutter, zero horizontal scroll (`scrollWidth === 390`), `88px` crimson mic above the `54px` bottom tab bar.
- **Motion:** Meaningful state transitions only (listening halftone stamp pulse, new bill line highlight, total bump), fully disabled under `@media (prefers-reduced-motion: reduce)`.

---

## 6. Asset Sources & Licences

| Asset | Source | Licence |
|---|---|---|
| `anek-*-wdth-normal.woff2` (10 scripts) | `@fontsource-variable/anek-*` (Ek Type) | SIL OFL 1.1 (`frontend/fonts/anek-*.OFL.txt`) |
| `halftone-band.svg`, `halftone-stamp.svg`, `perforation.svg` | Original BolDukaan SVG patterns | MIT (repo `LICENSE`) |
