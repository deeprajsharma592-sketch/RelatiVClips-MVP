# Text-Behind-Head Compositing Spike

Date: 2026-12-01
Scope: 5-second single-speaker compositing spike (`STEP 1`) validating VP9-alpha cutout stacking, determinism/parity between preview and final render, and Safari/iOS preview degradation.

## Options Evaluated

| Option | Architecture | Pros | Cons / Risks | Decision |
|---|---|---|---|---|
| **A — All in HyperFrames** | `1. base 9:16 crop <video>` → `2. #hero-layer` (GSAP) → `3. #cutout-layer` (VP9 `yuva420p` `.webm` `<video>`) → `4. #cap-layer` (Hormozi captions). | Preview and final Chromium/HyperFrames share the exact same HTML/CSS/GSAP stack, parallax (`scale: 1 → 1.022`), drop-shadow, and timing. Single composite pass at download time. | Requires all-intra VP9 alpha cutouts (`-g 1 -keyint_min 1`) for accurate frame seeking and browser feature-detection on Safari/iOS. | **Selected** |
| **B — FFmpeg external sandwich** | HyperFrames renders transparent hero text only; FFmpeg overlays text between base crop and alpha matte cutout. | Decouples alpha WebM decoding from Chromium. | Doubles render passes, breaks 1:1 WYSIWYG parity between preview DOM (`CompositionPreview.tsx`) and final MP4, and drifts GSAP eased parallax vs subject push-in. | Rejected |

## Why Approach A Worked and What Visual Inspection Caught

1. **VP9-alpha fidelity in HyperFrames (`0.9.104`):** Chromium composited `libvpx-vp9` (`-pix_fmt yuva420p -auto-alt-ref 0 -g 1 -keyint_min 1`) cleanly on the first render with smooth `1.2px` Gaussian edge feathering and subtle subject drop-shadow (`0 18px 36px rgba(0,0,0,.30)`).
2. **Ghosting on fast head leans caught & fixed:** A fixed `0.65 * ema + 0.35 * alpha` filter smeared background alpha over leading skin edges during fast head movement (`p25 = 103/255` on temple despite raw MODNet `p10 = 0.998`). Switching to **motion-adaptive temporal hysteresis** (`adapt = clip((|alpha - ema| - 0.12) / 0.25, 0.35, 0.96)`) plus eroded foreground core solidification eliminated cheek/temple bleed-through while preserving smooth static boundaries (`mean_iou = 0.9352`, `min_iou = 0.8553`).
3. **Caption outline word spacing caught & fixed:** Increasing `.hf-cap-inner` word gap from `0.18em` to `0.30em` (and `28px` in `CompositionPreview.tsx`) prevented adjacent `-webkit-text-stroke: 10px` outlines from fusing together (e.g. `I CAN'T AGREE`).

## Browser Preview Parity & Safari/iOS Fallback

- `frontend-next/src/components/studio/CompositionPreview.tsx` renders the same three-layer DOM stack (`base <video>` → `#hero-layer` → `#hero-{i}-cutout <video>` from `proxy_path`) synced tightly to the composition timeline (`matte_ready`).
- Because Safari / iOS WebKit does not reliably decode VP9-alpha WebM (`yuva420p`) inside `<video>`, `CompositionPreview.tsx` feature-detects WebM VP9 support (`!safari && video.canPlayType('video/webm; codecs="vp9"') !== ""`). When unsupported, both the preview hero layer and cutout `<video>` degrade gracefully (omitted in preview only; normal Hormozi captions stay active). **Final Chromium/HyperFrames renders are never degraded.**

## Measured 5-Second Spike Results

Source clip: `clips-for-user-universal/yt_f72a6261-d74_2_1s.mp4` (`1.0–6.0s`, re-muxed `@30fps`, `150 frames`), style `text-behind`, matte backend `modnet-onnx` (`temp/models/modnet.onnx`, Apache-2.0, `CoreMLExecutionProvider` + `CPUExecutionProvider`):

| Stage / Check | Measured Result |
|---|---|
| Selective matte model | `modnet-onnx` (`360px` low-res compute → `1080×1920` upscaled cutout) |
| Range 0 (`"CAN'T"`, `0.333–1.12s`) | **Accepted:** `x=49.0%`, `y=30.39%`, `w=90.0%`, `occlusion=0.3998 <= 0.40`, `mean_iou=0.9352`, `min_iou=0.8553`, `side_top_edge_ratio=0.1481`, `face_coverage=0.9093`, `mask_to_face_ratio=6.6759` (`24 frames`, `14.35s`) |
| Range 1 (`"TWO"`, `3.50–4.30s`) | **Failed closed (expected):** lowest reachable pixel occlusion was `0.4169 > 0.40`, so `enabled=false` and normal captions remained active |
| Render determinism (`workers=1`, two full runs) | Both runs exited `0` (`ok=True`). Perceptual match across all 150 frames: **SSIM `0.995651`**, **PSNR `51.33 dB`** (note: raw container `sha256` and live `<video>` decode MD5 differ at sub-LSB level across headless Chromium runs on live-action H.264/VP9 streams, whereas static-fixture `tests/edit_engine/test_render_determinism.py` is bitwise decoded-frame identical) |

## Spike Frame Screenshots

![5s Spike Contact Sheet](assets/text-behind-spike/contact-sheet.png)

- Start (`0.41s`): [`docs/assets/text-behind-spike/hero-start.png`](assets/text-behind-spike/hero-start.png)
- Mid (`0.73s`, `occlusion=0.3998`): [`docs/assets/text-behind-spike/hero-mid.png`](assets/text-behind-spike/hero-mid.png)
- End (`1.02s`): [`docs/assets/text-behind-spike/hero-end.png`](assets/text-behind-spike/hero-end.png)
