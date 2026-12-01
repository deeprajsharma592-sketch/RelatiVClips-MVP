# Text-Behind-Head QA & 60s Benchmark Report

Date: 2026-12-01  
Matte backend: `modnet-onnx` (`temp/models/modnet.onnx`, Apache-2.0, `CoreMLExecutionProvider` + `CPUExecutionProvider`)  
Occlusion gate limit: `max_occlusion <= 0.40` (configured per style in `templates/text-behind/style.json`)

---

## 1. Regression Matrix — Shared Clips & Edge Cases

All 6 shared regression clips (`data/test_clips/*.mp4`, `audio=False`, synthetic aligned transcript words for `BUILD`/`SHIP`) plus real talking-head edge clips (`audio=True`, real `faster-whisper` word timestamps) and the 60s English YouTube test clip (`https://youtu.be/1GD5Od42DFI` -> `temp/yt_1GD5Od42DFI/clip_60s.mp4`) were run through `run_edit_stages(..., style="text-behind")` and HyperFrames `build_edit_project` + `render(..., workers=1)`.

> **Fixture honesty notes:**
> - **No over-ear headphones clip** was present in `data/test_clips/`, `clips-for-user*/`, `cache/segments/`, or `temp/`. No synthetic headphones claim is fabricated.
> - Two full-length TikTok user clips failed *pre-existing upstream* stages before `text-behind` compositing: `clips-for-user/tiktok_clip3.mp4` (`edge_long_hair_mic`: Whisper caption overlap `captions[18].t0=23.34 < captions[17].t1=23.37`) and `clips-for-user/tiktok_clip2_INSECURITY.mp4` (`edge_fast_head`: container duration `26.84s` vs OpenCV decoded frames `26.68s > 0.05s` `_reconcile_layout` tolerance). A clean `15s @30fps` slice (`edge_fast_head_15s`) verified `fast_head_movement` cleanly.

| Clip ID | Category / Condition | Layouts Detected | Heroes Active / Proposed | Matte Accepted / Total | Mean IoU | Min IoU | Occlusion Values | Skip / Reject Reasons | Contact Sheet |
|---|---|---|---|---|---|---|---|---|---|
| `shared_half_face` | Shared + `face_near_edge` | `single_face, single_face` | `1 / 2` | `2 / 2` | `0.9461` | `0.6747` | `0.5314 (off), 0.2970 (on)` | First range `> 0.40` occlusion disabled cleanly; second range accepted (`occ=0.2970`) | [`shared_half_face.png`](assets/text-behind-qa/shared_half_face.png) |
| `shared_no_face` | Shared (`no_face`) | `blur_fit` | `0 / 0` | `0 / 0` | `—` | `—` | `—` | Skipped cleanly (`blur_fit` only) | [`shared_no_face.png`](assets/text-behind-qa/shared_no_face.png) |
| `shared_two_face` | Shared (`two_face`) | `single_face, stack_2, blur_fit, single_face` | `1 / 1` | `1 / 1` | `0.7814` | `0.6651` | `0.3569 (on)` | `stack_2` skipped; single-face lead-in accepted (`occ=0.3569`) | [`shared_two_face.png`](assets/text-behind-qa/shared_two_face.png) |
| `shared_three_face` | Shared (`three_face`) | `blur_fit, single_face` | `0 / 0` | `0 / 0` | `—` | `—` | `—` | Skipped cleanly | [`shared_three_face.png`](assets/text-behind-qa/shared_three_face.png) |
| `shared_facecam` | Shared (`facecam`) | `single_face × 4` | `0 / 2` | `0 / 2` | `0.7407` | `0.4424` | `—` | QC failed closed (`temporal_flicker` × 2) | [`shared_facecam.png`](assets/text-behind-qa/shared_facecam.png) |
| `shared_fast_motion` | Shared (`fast_motion`) | `single_face` | `0 / 1` | `0 / 1` | `0.5751` | `0.0181` | `—` | QC failed closed (`temporal_flicker`) | [`shared_fast_motion.png`](assets/text-behind-qa/shared_fast_motion.png) |
| `edge_dark_bg` | `dark_background` (`talk_h264.mp4`, 40s) | `single_face, blur_fit, single_face × 6` | `8 / 9` | `9 / 9` | `0.9926` | `0.9270` | `0.2173..0.3406` (8 on), `0.6263` (off) | `"WE'RE"` disabled by occlusion gate (`0.6263 > 0.40`) | [`edge_dark_bg.png`](assets/text-behind-qa/edge_dark_bg.png) |
| `edge_hands` | `hands_in_frame` (`yt_f72a6261-d74_2_1s.mp4`, 26s) | `single_face × 3, stack_2, single_face × 2` | `3 / 4` | `4 / 4` | `0.9668` | `0.8641` | `0.3467, 0.3694, 0.3718` (on), `0.4826` (off) | `"DID"` disabled by occlusion gate (`0.4826 > 0.40`); `stack_2` skipped | [`edge_hands.png`](assets/text-behind-qa/edge_hands.png) |
| `edge_long_hair_identity` | `long_hair` (`tiktok_clip1_IDENTITY_CRISIS.mp4`, 27s) | `single_face, stack_2, single_face × 3` | `2 / 5` | `3 / 5` | `0.8992` | `0.1827` | `0.3139, 0.3460` (on), `0.4769` (off) | Ranges 0–1 rejected (`temporal_flicker`); range 2 (`"WHY"`) `> 0.40` | [`edge_long_hair_identity.png`](assets/text-behind-qa/edge_long_hair_identity.png) |
| `edge_fast_head_15s` | `fast_head_movement` (15s @30fps slice) | `stack_2, stack_2, single_face, single_face, stack_2` | `0 / 2` | `1 / 2` | `0.9842` | `0.8142` | `0.4274` (off) | Range 0 `mask_area_below_face`; range 1 `0.4274 > 0.40` | [`edge_fast_head_15s.png`](assets/text-behind-qa/edge_fast_head_15s.png) |
| `yt_1GD5Od42DFI_60s` | User YouTube 60s (`1GD5Od42DFI`) | mixed + `single_face` windows | `1 / 7` | `4 / 7` | `0.9303` avg | `0.0000` (shot cuts) | `0.1520` (`"NOW"`), `0.4161..0.6567` (off) | 3 shot cuts failed QC (`temporal_flicker`); 3 closeups `> 0.40` disabled; `"NOW"` active | [`yt_1GD5Od42DFI_60s.png`](assets/text-behind-qa/yt_1GD5Od42DFI_60s.png) |

---

## 2. Visual Findings Caught & Resolved During QA

Inspection of initial QA renders caught two subtle bugs fixed in this branch before regenerating the sheets linked above:
1. **Multi-segment HyperFrames media desync (`composer/edit_document.py`):** `_panel_html` set `data-start="{seg.t0}"` on `seg[1..]` `<video>` panels without `data-media-start="{seg.t0}"`, causing HyperFrames to restart `source.mp4` from `0.0s` at layout cuts (`seg[2]` at `12.033s`, `seg[4]` at `18.64s`, etc.) and producing a doubled-head offset underneath the frame-accurate `cutout_*.webm`. Adding `data-media-start="{video_start}"` and matching affine + `power1.inOut` crop math in `_final_crop` (`backend/pipeline/text_behind.py`) locked foreground cutouts and base segments pixel-for-pixel across every clip (`edge_dark_bg`, `edge_hands`, `edge_long_hair_identity`, `yt_1GD5Od42DFI_60s`).
2. **Emphasized caption outline collisions (`composer/edit_document.py`, `CompositionPreview.tsx`):** Words scaled `1.08×` with `-webkit-text-stroke: 10px` visually touched neighboring words (`AT SOMEONE`, `IMPORTANT LIFE`). Widening `.hf-cap-inner` `gap` to `0.34em` (`32px` in React preview) + `padding: 0 0.04em` resolved all collisions.

---

## 3. 60-Second YouTube Timing Breakdown (`https://youtu.be/1GD5Od42DFI`)

Source: `temp/yt_1GD5Od42DFI/clip_60s.mp4` (`1920×1080`, `30 fps`, `60.07s`, `1,802 frames`).

### Before vs. After & Cold vs. Warm Timings

| Stage | Core Pipeline (Pre-Matte Cold) | `text-behind` Cold (Selective Matte) | `text-behind` Warm (Cache Hit) |
|---|---|---|---|
| `clip_selected` | `0.017s` | `0.015s` | `0.000s` |
| `transcribed` (`faster-whisper`) | `2.365s` | `2.365s` cold (`0.001s` cached TX) | `0.001s` |
| `layout_ready` (`framing_layout`) | `4.719s` | `4.719s` cold (`0.003s` cached) | `0.004s` |
| `hero_text_ready` | `0.001s` | `0.000s` | `0.000s` |
| `captions_ready` | `0.001s` | `0.001s` | `0.001s` |
| `fx_ready` | `0.000s` | `0.000s` | `0.000s` |
| `matte_ready` (7 ranges, `210` frames) | `95.290s` (`95.17s` compute) | `99.374s` (`99.25s` compute) | `0.124s` |
| `preview_ready` | `2.490s` | `2.490s` cold (`0.006s` cached proxy; now overlaps matte) | `0.003s` |
| **Total wall (`run_edit_stages`)** | **`9.59s` pre-matte** | **`99.40s` (`~106.5s` w/ cold TX+layout; `7.1s` to `captions_ready`)** | **`0.133s`** |
| **On-demand Final Render (`workers=1`)** | `—` | `131.44s` (`2.19 min` for 60.07s; `229.93s` refresh w/ stages+render) | Cacheable |

### Selective Matte Savings vs. Full-Clip Matting

- **Frames matted:** `210` / `1,802` total frames (**`11.65%`** of the 60s video across 7 hero windows)
- **Measured matte compute (`modnet-onnx`):** `99.25s` (`0.473s / frame` including 1080×1920 VP9-alpha + proxy WebM + FFV1 matte encoding)
- **Projected full-clip matte time (1,802 frames @ `0.473s/f`):** **`~851.7s` (`14.2 min`)** — selective hero-only matting cut matting work by **~8.6×**.
- **Spoken-word alignment (`30 fps`, ±1 frame = ±33.3 ms):** `7 / 7` hero candidates aligned cleanly (`0.00–13.33 ms` offset, `100% within_1_frame`).
- **SSE stage ordering verified:** `clip_selected → transcribed → layout_ready → hero_text_ready → matte_started → captions_ready → fx_ready → matte_ready → preview_ready`.
