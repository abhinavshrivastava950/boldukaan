# BolDukaan Design System — Bahi-Khata × Litho Press

**Direction:** Tactile Indian shopkeeper print-craft. BolDukaan looks and feels like a well-kept *bahi-khata* ledger resting beside a rubber stamp pad, a matchbox-label cash memo, and a physical press-to-talk hardware console — never a generic SaaS dashboard.

---

## 1. Concept & Visual References

- **Red-cloth *bahi-khata* ledger:** Unbleached cotton-rag paper (`--paper`), faint ruled lines, and *laal-kapda* crimson (`--red`) reserved strictly for the mic, udhaar (credit owed), and critical alerts.
- **Indian matchbox labels & cinema-poster halftone:** High-contrast ink rules (`1px`–`2px`), hard press-registration offset shadows (`2px 2px 0`), and a pure CSS + SVG **Ben-Day halftone & Bayer pixel-dither pattern background** (pattern only, zero photos).
- **Ration-card & shop stamps:** Crisp uppercase monospace stamp pills (`pill`, `intent`, `days`) with tight borders and diagonal hatch accents on overdue balances.
- **Tactile counter hardware:** The microphone button is a physical crimson keycap/stamp-pad (`88px` phone, `104px` desktop) with concentric halftone halo rings when listening — never a glowing neon orb.

---

## 2. Colour Tokens (WCAG AA Checked)

| Token | Light ("Din ka Panna") | Dark ("Raat ka Hisaab") | Role |
|---|---|---|---|
| `--paper` | `#F4EFE4` | `#151310` | Unbleached rag paper / carbon slate ground |
| `--paper-2` | `#EAE1D0` | `#201C17` | Ledger margin, inactive tabs, tile wells |
| `--card` | `#FFFDF8` | `#1C1915` | Card & receipt paper surface |
| `--ink` | `#1A1713` | `#F3EDE2` | Primary ink (contrast > 13:1 on `--card`) |
| `--ink-2` | `#4A433B` | `#C7BEB0` | Secondary labels (contrast > 7:1) |
| `--ink-3` | `#665E52` | `#998F81` | Captions, muted metadata (contrast ≥ 4.6:1) |
| `--line` | `rgba(26, 23, 19, 0.14)` | `rgba(243, 237, 226, 0.14)` | Hairline ink dividers |
| `--line-2` | `rgba(26, 23, 19, 0.28)` | `rgba(243, 237, 226, 0.28)` | Crisp card/control borders |
| `--red` | `#B02917` | `#EB6550` | Sindoor crimson: mic, udhaar, danger (AA on `--card`) |
| `--red-deep` | `#871C0E` | `#F48A79` | Pressed crimson / stale badge ink |
| `--red-soft` | `#F8E5DF` | `#3A1E1A` | Udhaar wash / mic disabled tint |
| `--green` | `#146C43` | `#46C485` | Syaahi green: jama, cash collected, WhatsApp link |
| `--green-deep` | `#0E5132` | `#69D69E` | Hover green |
| `--green-soft` | `#DFEFE6` | `#173325` | Payment wash |
| `--amber` | `#855200` | `#E8AD42` | Haldi ochre: low stock, warnings |
| `--amber-soft` | `#FBF0D6` | `#352812` | Warning wash |
| `--blue` | `#1E437A` | `#7DA7EB` | Stamp-pad neel: questions, focus ring |
| `--blue-soft` | `#E5ECF7` | `#1A273D` | Question wash |
| `--glow` | `#FCE8BE` | `#3D3118` | New-row flash highlight |
| `--focus` | `#1E437A` | `#7DA7EB` | Keyboard focus ring (`2.5px solid`) |

Dark mode activates automatically via `@media (prefers-color-scheme: dark)` and explicitly via `[data-theme="dark"]` (for the styleguide and future shell toggle).

---

## 3. Typography & Offline Indic Coverage

All fonts are **SIL OFL 1.1**, vendored locally in `frontend/fonts/` (zero external CDNs, works fully offline in Docker):

- **Display (`--font-display`):** `Bricolage Grotesque Variable` — expressive ink-trap grotesque for wordmark, card titles, and `₹` bill totals.
- **Body & Multi-script Indic (`--font-sans` / `--font-hi`):** `Noto Sans Variable` + script-specific `unicode-range` subsets for **Devanagari** (`Noto Sans Devanagari Variable`), **Kannada**, **Tamil**, **Telugu**, **Bengali**, and **Gujarati**. Only the needed script `.woff2` is loaded by the browser.
- **Monospace (`--font-mono`):** `IBM Plex Mono` (`400`, `600`) — intent tags, timestamps, confidence meters, stamp codes, `kbd` keys.
- **Scale:** `12px` stamp/meta · `13.5px` chips/subtitles · `15px` body · `17–19px` card titles · `21–22px` reply text · `24–26px` KPI tiles (`tabular-nums lining-nums` via `.num`) · `40–54px` bill total.

---

## 4. Pattern System (`frontend/patterns/`)

All patterns are crisp geometric textures — **zero photos, zero heavy `filter: contrast()` full-screen passes, zero layout jank**:

1. **Cinema Halftone Field (`halftone-dots.svg` + CSS `radial-gradient` & `mask-image`):** Staggered 45° Ben-Day dot field (`10px` pitch) applied across the canvas background with a soft radial mask fade behind the counter console so text remains razor-sharp while the margins breathe with printed dot texture.
2. **4×4 Ordered Bayer Pixel Dither (`bayer-4x4.svg`):** Crisp `shape-rendering="crispEdges"` 4×4 Bayer threshold tile used on the Voice Console header band, empty bill well, and active mic ring border.
3. **Bahi-Khata Ruled Grid (`ledger-rule.svg` + CSS repeating rule):** Subtle horizontal ledger ruling (`32px` pitch) and double-red margin hairline on the `khata` and `bill` surfaces.
4. **Cash-Memo Perforation (`perforation.svg`):** Repeating ticket-stub notch border along `.bill-foot` above the rupee total.
5. **Stamp Diagonal Hatch (`stamp-hatch.svg`):** Fine 45° print hatch used inside overdue (`[data-age="stale"]`) badges and danger surfaces.

---

## 5. Components & Motion

- **Surface rule:** Every `.card` sits on `--card` with a `1px solid var(--line-2)` ink frame and a crisp `3px 3px 0 var(--line)` print-press registration offset (no blurry SaaS cloud shadows).
- **Shared contract classes preserved:** `card`, `card-head`, `card-title`, `pill`, `btn`, `btn--primary`, `btn--danger`, `tiles`, `tile`, `num`, `empty`, `table`, plus `mic`, `reply`, `voice`, `dock`, `bill`, `khata`, `stock`, `activity`, `drawer`, `review-card` (feature review card pattern).
- **Touch & Mobile:** `16px` gutter, zero horizontal overflow at `360px` phone width, `44px+` buttons/chips, `88px` phone / `104px` desktop mic (`>= 72px`).
- **Motion:** Snappy mechanical easing (`--ease: cubic-bezier(0.22, 0.61, 0.36, 1)`), subtle press-down translate (`translate(1px, 1px)`), halftone halo pulse when listening, and full `@media (prefers-reduced-motion: reduce)` compliance (steady crimson ring replaces animation).

---

## 6. Anti–AI-Slop Checklist

- **NO** purple/indigo/blue-violet gradients or glowing aurora blobs.
- **NO** glassmorphism (`backdrop-filter: blur` over photos) — headers and docks use crisp opaque/halftone-bordered paper bands.
- **NO** emoji used as UI icons — crisp `1.9px` stroke geometric SVGs only.
- **NO** generic centred hero cards or floating pill navs — asymmetric 2-column counter + ledger layout anchored to real shop workflow.
- **NO** soft blurred drop shadows everywhere — crisp `1px`/`2px` ink borders + hard offset print registration shadows.
- **NO** hotlinked Google Fonts or CDN assets — 100% vendored offline assets.

---

## 7. Asset Sources & Licences

| Asset | Source | Licence |
|---|---|---|
| `bricolage-grotesque-*.woff2` | `@fontsource-variable/bricolage-grotesque` (Ateliertriay) | SIL OFL 1.1 (`frontend/fonts/bricolage-grotesque.OFL.txt`) |
| `noto-sans-*.woff2` | `@fontsource-variable/noto-sans` (Google Noto Fonts) | SIL OFL 1.1 (`frontend/fonts/noto-sans.OFL.txt`) |
| `noto-sans-devanagari.woff2` | `@fontsource-variable/noto-sans-devanagari` | SIL OFL 1.1 (`frontend/fonts/noto-sans-devanagari.OFL.txt`) |
| `noto-sans-kannada.woff2` | `@fontsource-variable/noto-sans-kannada` | SIL OFL 1.1 (`frontend/fonts/noto-sans-kannada.OFL.txt`) |
| `noto-sans-tamil.woff2` | `@fontsource-variable/noto-sans-tamil` | SIL OFL 1.1 (`frontend/fonts/noto-sans-tamil.OFL.txt`) |
| `noto-sans-telugu.woff2` | `@fontsource-variable/noto-sans-telugu` | SIL OFL 1.1 (`frontend/fonts/noto-sans-telugu.OFL.txt`) |
| `noto-sans-bengali.woff2` | `@fontsource-variable/noto-sans-bengali` | SIL OFL 1.1 (`frontend/fonts/noto-sans-bengali.OFL.txt`) |
| `noto-sans-gujarati.woff2` | `@fontsource-variable/noto-sans-gujarati` | SIL OFL 1.1 (`frontend/fonts/noto-sans-gujarati.OFL.txt`) |
| `ibm-plex-mono-*.woff2` | `@fontsource/ibm-plex-mono` (IBM Corp.) | SIL OFL 1.1 (`frontend/fonts/ibm-plex-mono.OFL.txt`) |
| `frontend/patterns/*.svg` | Original BolDukaan SVG patterns (Bayer 4×4 matrix, Ben-Day halftone, ledger rule, perforation, hatch) | MIT (same as repo `LICENSE`) |
