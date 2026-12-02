# OSS decisions — motion layer (Agent 2)

Date: 2026-12-01 · Scope: `composer/`, `blocks/`, `hyperframes/`, `docs/styles/`,
`templates/`, the Hyperframes body of `backend/pipeline/renderer.py`.

## Pinned toolchain

| Piece | Version / source | Licence | Decision |
|---|---|---|---|
| Hyperframes CLI | `0.9.104` via `npx -y hyperframes@0.9.104` (pinned by `EDIT_HYPERFRAMES_VERSION`) | Apache-2.0 | Kept. Do **not** bump. |
| Hyperframes installed locally under `hyperframes/node_modules` | `0.9.95` (pre-existing checkout symlink) | Apache-2.0 | Only used as a local dev dependency for `catalog`; all product renders call the pinned `npx` version. |
| GSAP | `3.15.1`, vendored into each project from `hyperframes/node_modules/gsap` | GreenSock standard licence (free for this use) | Vendored locally; no CDN at render time. |
| Montserrat ExtraBold | `backend/assets/fonts/Montserrat-ExtraBold.ttf` | SIL OFL 1.1 | Copied into each project as `assets/fonts/` and loaded with `@font-face`; no Google Fonts fetch. |
| SFX placeholders | `data/assets/sfx/*.wav` from `data/assets/manifest.json` | "synthesised placeholder (CC0-equivalent)" | Installed locally per project; ids kept stable (`whoosh_soft`, `impact_boom`, `pop_tick`). |
| Anatomy/registry components | `camera-shake`, `caption-editorial-emphasis` (inspected with `npx hyperframes add`) | see below | Inspected, **not reused**. |

## Registry inspection (STEP 1)

`npx hyperframes catalog --query ...` and `npx hyperframes add ...` were run
against the local 0.9.95 CLI. 448 items are searchable; the closest matches were:

- **`camera-shake`** (component): procedural handheld/telephoto/rig profiles,
  seek-safe. Not reused because:
  - its `rig-6d-*` profile is described as derived from a Unity Companion
    Licence asset ("NOT permissive"), which is incompatible with a hosted SaaS;
  - it targets 1920×1080 and loads GSAP from a CDN.
- **`caption-editorial-emphasis`** (component): dual-font editorial caption
  style. Not reused because it loads Inter/Playfair from Google Fonts at render
  time (non-deterministic, network dependency) and is authored for 1920×1080.
- Other caption components (`caption-emoji-pop`, `caption-matrix-decode`,
  `caption-pill-karaoke`, `soft-blur-in`) are useful references for easing and
  per-word treatment, but none matches the 9:16 + local-font + one-paused-
  timeline + `captions[].anim` contract, so no source was copied.

The motion library here is original code. The registry remains available for
future *blocks* (e.g. a specific transition) as long as the item is 9:16-safe,
uses local assets, and does not require a CLI newer than 0.9.104.

## Version conflict note

The registry catalogue is served by the installed `0.9.95`, while renders use
the pinned `0.9.104`. No inspected block required `0.10.x`, so no conflict was
hit. If a future registry item requires `0.10.x`, it must not be installed until
`EDIT_HYPERFRAMES_VERSION` is deliberately bumped by the owner; keep a 0.9.104
compatible path in that case.

## Deliberate non-choices

- No Google Fonts, no CDN GSAP, no `Math.random`, no `Date.now`, no
  `setTimeout`/intervals in any composition script.
- No third-party caption/animation code was copied; the seven caption presets live in
  `composer/presets.py` (`TEXT_PRESETS`) and `blocks/animation/presets.js`, with
  `HERO_PRESETS` extending them with `slam_scale` for behind-speaker hero words.
- `.agents/skills/hormozi-style/SKILL.md` and `.agents/skills/text-behind-head/SKILL.md`
  are registered alongside the installed HyperFrames and GSAP skills.
- External reference tools named in `docs/AGENTIC_EDIT.md` for Agents 1/3/4
  (`ClippyMe`, `AutoClip`, `FynCut`, `AutoFlip`, `auto-editor`, `Demucs`, `Kinocut`,
  `OpenChatCut`, `SynthCut`) remain study-only concepts (compose-on-demand preview,
  shot-first framing, quiet fail-closed gates); no external code or weights from
  those repositories were imported.

---

# OSS decisions — text behind head

Date: 2026-12-01 · Scope: the text-behind-head survey requested before feature
implementation. Checks below were made against the linked upstream sources on
this date. A repository licence was not assumed to cover separately hosted
weights unless the upstream project said that it did.

## Skills and registry survey

| Candidate | Verification | Decision |
|---|---|---|
| HyperFrames `embedded-captions` / `motion-graphics` skills | The `heygen-com/hyperframes` `skills/` tree was queried through the GitHub API. Neither name exists in the published tree; caption and motion guidance currently lives in `hyperframes/references/captions.md`, `motion.md`, and the registry. | No missing package is fabricated or installed. Use the installed core skills and registry at the pinned CLI version. |
| HyperFrames registry | `0.9.104 catalog` returned 448 searchable items. Relevant results included `caption-parallax-layers` (behind-subject 3D text), `mk-emphasis-type` (oversized background word), `per-word-rise`, `blur-in`, and `freeze-frame-dressing`. | Use the motion ideas, not the source wholesale: the product needs 1080×1920, edit.json-driven timing, its existing local font/SFX assets, QC fallback, and an alpha cutout tied to cached matte ranges. `caption-parallax-layers` is the closest visual reference. |
| Community `camera-3d-captions` | `npx skills find "camera 3d captions"` resolved `heygen-com/hyperframes-community-skills@camera-3d-captions`; the GitHub repository reports Apache-2.0. Its description explicitly includes hero words behind a speaker through an alpha matte. | Reference only. It covers 3D camera moves and rings that are out of scope. No source is copied. |
| GreenSock `greensock/gsap-skills` | `npx skills add greensock/gsap-skills --all -a codex -y` installed eight local, gitignored skills. Upstream `LICENSE` is MIT. The runtime remains the already-pinned local GSAP `3.15.1`; installing instructions did not alter product dependencies. | Keep the skills as agent guidance only. Continue to use one paused, seekable GSAP timeline; transform/opacity/filter only; no clock or unseeded randomness. |
| Zinc | Searches of GitHub repositories and public web results for a uniquely identifiable “Zinc” text-behind-person implementation did not resolve a source repository or licence from the name supplied in the task. | Treat Zinc as a visual reference only. Do not copy code/assets or add a dependency until an exact source and licence are supplied. |

## Matting candidates: code and weights

| Candidate | Code licence | Weight licence evidence | Hosted-SaaS decision |
|---|---|---|---|
| MediaPipe Selfie Segmentation | Apache-2.0 (`google-ai-edge/mediapipe/LICENSE`) | The selfie segmentation graphs/model loader are distributed in the Apache-2.0 MediaPipe repository and no narrower model licence is declared there. Production already pins `mediapipe>=0.10.14,<0.10.20`. | **Secondary optional backend.** Supported when `mediapipe` is installed (Python <=3.12). Python 3.14 lacks a compatible `mediapipe` wheel locally, so MediaPipe falls back cleanly when unavailable. |
| MODNet (`ZHKKKe/MODNet` + `Xenova/modnet` ONNX) | Apache-2.0 | `ZHKKKe/MODNet` README states: “The code, models, and demos in this repository … are released under the Apache License 2.0.” The Hugging Face `Xenova/modnet` ONNX conversion card also declares `license: apache-2.0`. | **Selected active backend.** Runs across Python 3.12 and 3.14 via `onnxruntime` (`CUDA`/`CoreML`/`CPUExecutionProvider`) with temporal EMA smoothing, 1–2px edge feathering, and YuNet face-box QC. Weights reside locally in gitignored `temp/models/modnet.onnx` (or `RELATIV_MODNET_ONNX`) and are never fetched at request time. |
| Robust Video Matting (RVM) | GPL-3.0 (`PeterL1n/RobustVideoMatting/LICENSE`) | The README announces the source and pretrained models together and says the code was re-released under GPL-3.0; it provides no permissive exception for the published weights. | **Rejected.** Do not ship its code, runtime integration, converted weights, or published checkpoints in RelatiV’s hosted SaaS. |
| SAM 2 / SAM 2.1 | Apache-2.0 | The upstream README explicitly says the model checkpoints, demo code, and training code are Apache-2.0; the Hugging Face `facebook/sam2.1-hiera-tiny` model card also reports `apache-2.0`. | Permissive hard-case candidate, but not the default: it is substantially heavier and prompt/tracking orchestration is unnecessary for normal single-speaker clips. A future opt-in GPU worker may use it after profiling. |

Sources checked:

- `https://github.com/google-ai-edge/mediapipe` (`LICENSE`, selfie segmentation tree)
- `https://github.com/ZHKKKe/MODNet` (`LICENSE`, README licence section) and `https://huggingface.co/Xenova/modnet` (`license: apache-2.0`)
- `https://github.com/PeterL1n/RobustVideoMatting` (`LICENSE`, README release note)
- `https://github.com/facebookresearch/sam2` (`LICENSE`, README model/licence section)
- `https://huggingface.co/facebook/sam2.1-hiera-tiny`
- `https://github.com/greensock/gsap-skills` (`LICENSE`)
- `https://github.com/heygen-com/hyperframes-community-skills`

## Architecture decision before implementation

- Use **browser/HyperFrames sandwich compositing** for both preview and final:
  base cropped video → hero word → VP9-alpha cutout video. The alpha asset is
  a deterministic cached stage output and both video layers share the same
  composition time. This keeps preview and final stacking equivalent.
- Safari/iOS cannot be assumed to decode VP9-alpha WebM. The browser preview
  feature-detects WebM support and quietly omits the cutout/hero effect when it
  is unavailable; final rendering still uses Chromium/HyperFrames and is not
  degraded.
- Matte only accepted `hero_text` ranges on `single_face` layouts. Every range
  carries a QC result. Missing runtime/model, bad mask, excess flicker, unsafe
  edge contact, or unreadable occlusion disables that range and leaves normal
  captions intact.
- `MODNet` (`onnxruntime`) and `MediaPipe` are both optional at import time, and no
  model or weight is downloaded by application code at runtime. Missing runtime/model,
  bad mask, excess flicker, unsafe side/top edge contact, missing head/face coverage,
  or unreadable occlusion (> 40%) fails closed per range and leaves normal Hormozi
  captions intact.

# OSS decisions — `rea-video` evidence for "Copy Video Format" (T0)

Date: 2026-12-02 · Scope: `backend/pipeline/format_extractor.py`,
`backend/routers/format_router.py`, `schemas/format_blueprint.py`.

## Licence

`rea-video` — Apache License 2.0 (`temp/oss_survey/rea-video/LICENSE`,
copyright retained in that checkout). No GPL/AGPL component and no model
weights are involved in the adapted subset. The adapted code lives in this
repository under the project's own licence and keeps the attribution below.

## Adapted components (self-contained, pure OpenCV/FFmpeg)

`temp/` is gitignored and is not deployed, so the analyser does **not** import
`rea_video` at runtime. Instead the small pure-CV routines were adapted into
`backend/pipeline/format_extractor.py` so imports work in `.venv_edit` and in
deployment with only `ffmpeg`, `ffprobe`, OpenCV and NumPy:

| Source module | Adapted into | What was kept |
|---|---|---|
| `rea_video.media` | `probe_video`, `VideoInfo`, `_scaled_size`, `_iter_frames` | ffprobe metadata/rotation handling and the ffmpeg rawvideo pipe (`video_info()`, not `probe()`). |
| `rea_video.shots` | `_build_track`, `_hist`, `_local_median`, `_jump_cut`, `_returns`, `_detect_boundaries` | Histogram + pixel-difference shot score, adaptive local median, flat-card colour counting, jump-cut/returns rule, minimum shot length. |
| `rea_video.motion` | `_motion_events` + cell accumulation in `_build_track` | Per-cell frame activity, 0.70 continuous-layer share and event grouping. |
| `rea_video.aspects.grade` | `_frame_grade`, `_measure_grade`, `_grade_look` | Lab/HSV measurements (sat, contrast, black/white L*, warm-cool split) and the named-look thresholds, hard-coded to English. |

`rea_video.i18n.set_lang("en")` is not needed because the adapted grade
strings are already English-only; this also avoids the report-language
`contextvars` dependency. The scan window is hard-capped at
`MAX_SCAN_S = 60.0` seconds.

## Deliberately not imported

`rea_video.pipeline`, `rea_video.visual`, `rea_video.overlay`,
`rea_video.audio` and `rea_video.speech` are **not** imported or copied. The
format path therefore never pulls PIL, jsonschema, UVR/BandIt separation
weights (~216 MB) or sherpa-onnx speech weights (~160 MB), and it never
triggers an ML download, an LLM call or an automatic render.

## Verification speed (local)

- `temp/spike_talk_5s.mp4`: ~0.2-0.3 s
- `temp/yt_1GD5Od42DFI/clip_60s.mp4`: ~2-3 s (well under the 8 s cap)
