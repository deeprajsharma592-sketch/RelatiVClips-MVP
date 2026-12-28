# TH2 Visual Spec · Measured Pixels, Hex Palettes & Areas

All coordinates below are normalized for **`1080 × 1920` @ `30 fps`**, measured directly from extracted frames of `HuHj2-y5XCs`, `FZSwmYBdQ9o`, `AIFUBIy9YZQ`, and `w1JbvlWmgJs`.

## 1. Exact Measured Color Tokens

| Token | Hex | Measured Source | Usage |
|---|---|---|---|
| `th2.cobalt.core` | `#003BEE` / `#004BF2` | `HuHj2/t_008`, `t_025` | Primary graphic background center |
| `th2.cobalt.vignette` | `#00229A` / `#002ECF` | `HuHj2/t_005`, `t_010` | Radial edge vignette on cobalt plates |
| `th2.cerulean.backlit` | `#1B81EE` / `#187ADB` | `HuHj2/t_021` | Backlit silhouette plates |
| `th2.paper.card` | `#E6E8E8` / `#D1D1D1` | `HuHj2/t_010` | Embedded square paper card ground |
| `th2.chalk.white` | `#EDECF0` / `#F3F6F3` | `HuHj2/t_005`, `t_025` | Text & line-art on cobalt plates |
| `th2.pure.white` | `#FDFDFD` | `HuHj2/t_007`, `AIFUB/t_001` | Serif/sans text on B&W or dark A-roll |
| `th2.ink.black` | `#010408` / `#000213` | `HuHj2/t_005`, `t_021` | Chalk-filled figures & silhouettes |
| `th2.bw.shadow` | `#1B1B1B` / `#3C3C3C` | `HuHj2/t_007` | High-contrast monochrome B-roll |
| `th2.studio.charcoal` | `#282A30` | `HuHj2/t_001` | Cool A-roll studio background |
| `th2.studio.warm` | `#755135` | `AIFUB/t_001` | Warm A-roll wood/amber background |

## 2. Typography Scale (`1080 × 1920`)

| Role | Font Family | Weight / Style | Size (px) | Tracking | Line Height |
|---|---|---|---:|---:|---:|
| A-roll standard caption | `Inter` | `500–600` | `42–48` | `-0.01em` | `1.15` |
| A-roll hook emphasized word | `Playfair Display` | `500 Italic` | `76–96` | `-0.03em` | `1.00` |
| Graphic plate hero word | `Playfair Display` | `500–600` (or `Italic`) | `96–136` | `-0.03em` | `0.95` |
| Graphic plate gap-fill words | `Inter` | `400–500` | `36–46` | `-0.01em` | `1.10` |
| Bold condensed hook card | `Inter` | `800–900` Uppercase | `110–145` | `-0.04em` | `0.90` |

## 3. Canvas Area & Safe-Zone Map

- **Outer Horizontal Safe Margin:** `x: 86 px – 994 px` (`8% – 92%`); in the lower half (`y > 960 px`), keep interactive/important text inside `x <= 928 px` (`86%`) to clear Shorts' right-hand icon rail.
- **A-Roll Caption Band:** `y: 1305 px – 1420 px` (`68% – 74%`), leaving `y > 1498 px` (`78%`) clear for platform title/description chrome.
- **Graphic Plate Upper Text Zone:** `y: 345 px – 690 px` (`18% – 36%`) when paired with lower-middle illustration (`y: 864 px – 1728 px`, `45% – 90%`).
- **Centered Square Card Zone:** `734 × 734 px` (`68%` width) centered at `y: 538 px – 1267 px` (`28% – 66%`), with caption at `y: 1325 px` (`69%`).
- **Multi-Cam Podcast Split:** Top `y: 0 – 1267 px` (`0% – 66%`), Bottom `y: 1267 – 1920 px` (`66% – 100%`), Captions at `y: 1114 – 1190 px` (`58% – 62%`).
