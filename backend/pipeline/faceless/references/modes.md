# Faceless · Pure-2D Styles Spec (`9:16` · Zero 3D Engine)

All Faceless videos now render through a pure-2D keyframe pipeline (`deepseek-v4.1-flash-1214` storyboard → 6–7 OpenRouter 2D stills → 12–14 wide + punch-in beats → browser-first export).

## Legacy Mode Normalization (`LEGACY_MODE_MAP`)

| Legacy Mode | Normalized Active Style |
|---|---|
| `parallax_story`, `roblox_story` | `noir_thriller` |
| `3d_explainer` | `cutaway_explainer` |
| `map_explainer` | `editorial_collage` |

Legacy names stay accepted in `FACELESS_MODES` and `scripts/check.py` for backwards compatibility.

## 1. `noir_thriller` (`@saveo.house`)
- **Structure:** 2nd-person cold open inside an active scene, one concrete real-world rule, rising pressure, twist reveal, optional `A vs B` cliffhanger `choice_card` (`Comment A or B for Part 2`).
- **Palette:** `#111318` bg, `#1D2430` secondary, `#E6392F` accent, `#F4B942` highlight, `#F5EFE6` text.
- **Image Look:** Gritty illustrated 2D neo-noir comic still, crisp ink contours, sodium-vapor key light vs midnight-blue rim shadow, consistent silhouette wardrobe.
- **Overlays / SFX:** `stamp` badges on punch-ins; `hit`, `tick`, `rise`, `shutter`.

## 2. `cutaway_explainer` (`Zack D. Films` — 2D Cutaway Stills)
- **Structure:** Immediate physical consequence hook, step-by-step hidden cross-section cascade, single crisp takeaway or cliffhanger choice.
- **Palette:** `#0D1321` bg, `#1D2D44` secondary, `#38BDF8` accent, `#F59E0B` highlight, `#F8FAFC` text.
- **Image Look:** Clean stylized 2D scientific cutaway illustration, matte shading, sliced layers, centered hero mechanism with margin for pointer callouts. (Pure 2D stills — no 3D/WebGL.)
- **Overlays / SFX:** `pointer` callouts (`target_x`, `target_y`) on punch-ins; `click`, `pop`, `whoosh`, `hit`.

## 3. `editorial_collage` (Business / Money / History)
- **Structure:** Headline paradox hook, paper-trail incentive reveal, compounding data pivot, ironic verdict.
- **Palette:** `#FAF8F3` bg, `#141519` secondary, `#2546D8` accent, `#FFF200` highlight, `#141519` text.
- **Image Look:** Warm off-white tactile paper-collage illustration, torn newsprint textures, halftone cutouts, soft drop shadows.
- **Overlays / SFX:** `stat` and `quote` badges on punch-ins; `paper`, `click`, `tick`, `pop`.
