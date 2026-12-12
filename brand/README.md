# RelatiV brand mark

**Concept:** the R is the clip; the counter is the play button; the leg is the
forward slash. One continuous mint form, readable from 1024px down to a 32px
favicon.

![RelatiV brand sheet](brand-sheet.png)

## Files

| File | Use |
|---|---|
| `relativ-logo-dark.svg` | Primary lockup on ink |
| `relativ-logo-light.svg` | Primary lockup on chalk |
| `relativ-logo-mono.svg` | One-colour lockup, ink |
| `relativ-logo-mono-inverse.svg` | One-colour lockup, chalk |
| `relativ-mark.svg` | Mint mark, transparent |
| `relativ-mark-ink.svg` | Ink mark, transparent |
| `relativ-mark-chalk.svg` | Chalk mark, transparent |
| `relativ-wordmark-dark.svg` | Wordmark only, chalk + mint V |
| `relativ-wordmark-light.svg` | Wordmark only, ink + deep mint V |
| `relativ-app-icon.svg` | Dark rounded square + mint mark |
| `relativ-app-icon-light.svg` | Chalk rounded square + ink mark |
| `relativ-app-icon-1024.png` | 1024px app icon preview |
| `relativ-favicon.svg` | 32px dark favicon |
| `relativ-favicon-light.svg` | 32px light favicon |

`brand-sheet.png` is the R/Play kit. `logo-concepts.png` is the first
three-direction exploration. `logo-concepts-v2.png` is the quieter,
product-led reset: The Peak, The Keep, The Relative Frame. The Peak is the
recommended direction because it maps directly to Most Replayed and audience
signals; The Keep is the most restrained alternative.

## Palette

| Token | Hex |
|---|---|
| Mint | `#4CE0B3` |
| Deep mint | `#0F9F7F` |
| Ink | `#0E1110` |
| Chalk | `#F6F3EC` |
| Graphite | `#141519` |

## Usage

- Use the mark alone at 32px and below.
- Keep the V mint in the full lockup; use the mono files when colour is not
  available.
- On light surfaces use ink-on-chalk; on dark surfaces use mint-on-ink.
- Do not add gradients, glows, or shadows to the mark. Do not stretch the
  lockup. Do not recolour the V independently.

## Rebuild

The wordmark is outlined from `backend/assets/fonts/Inter-ExtraBold.ttf`
(no font dependency in the SVGs). To rebuild:

```bash
python3 -m pip install --target /tmp/fonttools fonttools
PYTHONPATH=/tmp/fonttools python3 brand/build_logos.py
```

Then re-render the sheet with Brave/Chromium:

```bash
"/Applications/Brave Browser.app/Contents/MacOS/Brave Browser" \
  --headless=new --disable-gpu --allow-file-access-from-files \
  --hide-scrollbars --force-device-scale-factor=2 \
  --window-size=1680,1600 \
  --screenshot=brand/brand-sheet.png \
  "file://$(pwd)/brand/brand-sheet.html"
```

## Integration note

The live frontend still renders a different mark in
`frontend-next/src/components/BrandLogo.tsx` — the yellow waveform/play icon.
This kit is not wired in yet. To adopt it, replace `BrandLogo.tsx`, the favicon,
`apple-icon`, and the OG/social image. Decide first whether mint becomes the
primary accent, or whether the same mark should be recoloured to the current
blue accent (`#2546D8`) to fit the existing UI.
