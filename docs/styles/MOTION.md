# Motion layer — what changed and why animations were missing

## Confirmed root cause (STEP 2)

The paused-timeline contract was **not** the cause. Verified:

- `composer/compose.py` emits `gsap.timeline({ paused: true })` and registers
  `window.__timelines["main"]`.
- `hyperframes/src/builder.mjs` does the same and calls `tl.seek(0)`.
- A real composition with a `shake` block changes decoded pixels inside the
  shake window (mean |diff| ≈ 15–22 against a no-FX render at the same
  timestamps), so the block/timeline path renders.

The real failure is the **silent ffmpeg fallback** in
`backend/pipeline/renderer.py`:

1. `render_clip()` calls `_build_synced_subtitles()` before the Hyperframes
   branch. That calls `generate_viral_ass_subtitles()`, which overwrites
   `clip["caption_words"]` with the ASS layout words
   (`backend/pipeline/captions.py:45`). On the common path that list is empty.
2. `_render_framed_hyperframes()` used to read `clip["caption_words"]` first.
   With that wiped, a clip whose only words were in `caption_words` raised
   `clip has no word timings for HyperFrames`.
3. `render_clip()` catches that exception, prints
   `[Renderer] HyperFrames fallback: …`, and burns the ASS subtitle file with
   plain ffmpeg (`renderer.py:817-832`). The output is a static caption burn — no
   caption animation, popup, zoom or shake.

Reproduced end-to-end: a clip with `caption_words` present and an empty
`edit_engine.transcript` logged `[Renderer] HyperFrames fallback: clip has no
word timings for HyperFrames`, `hyperframes_rendered == False`, and produced the
ffmpeg fallback file.

**Fix (inside the owned Hyperframes body):** word selection is now
`audio-synced relative words` → `edit_engine.transcript.words` (built before
render and not mutated) → `clip["caption_words"]` → empty. The bridge payload
survives the ASS overwrite, so the Hyperframes path engages.

Secondary suspects checked and cleared:

- **EDL contents:** the real editor LLM returns `zoom`, `popup`, `sfx` and
  `caption_style` for a test clip; the mock EDL and the stored sample contain
  `shake`/`zoom`. The EDL is not captions-only.
- **Fonts:** `Inter` was referenced by the old caption block without a local
  `@font-face`, so it fell back to a system font (visual bug, not motion). The
  new builder copies `Montserrat-ExtraBold.ttf` and emits `@font-face`.
- **Seek/fps:** `data-fps` and `--fps` both come from `engine_config` /
  `edit.json`; no mismatch found.
- **`immediateRender`:** every `fromTo` that can paint frame 0 now sets
  `immediateRender: false`.
- **`framed_has_subtitles`:** stale `True` on a reused `framed_video_path` can
  still skip the Hyperframes branch before the helper is called. This is outside
  the owned body; flagged for the orchestrator (reset the flag when the cached
  frame is reused).

## What this layer adds

### Text presets (`composer/presets.py` + `blocks/animation/presets.js`)

| preset | in | ease | exit |
|---|---|---|---|
| `swipe_up` | y +64 → 0, opacity 0 → 1, 0.24 s | `power3.out` | y −28, fade |
| `swipe_down` | y −64 → 0, 0.24 s | `power3.out` | y +28, fade |
| `swipe_left` | x +72 → 0, 0.24 s | `power3.out` | x −30, fade |
| `swipe_right` | x −72 → 0, 0.24 s | `power3.out` | x +30, fade |
| `bounce_scale` | scale 0.70 → 1, 0.30 s | `back.out(2.2)` | scale 0.90, fade |
| `blur_scale` | scale 0.90 → 1, blur 10 px → 0, 0.28 s | `expo.out` | scale 0.96, blur 4 px |
| `pop` | scale 0.82 → 1, 0.18 s | `back.out(1.7)` | scale 0.92, fade |

All animate only `transform`, `opacity` and `filter`. Each word enters on its
own spoken timestamp (clamped to group start + 0.08 + 0.07·index), and the whole
group exits together. Emphasis is a **state change**: colour is set for the
word's window and restored; the emphasis word also scales to
`style.emphasis.scale`.

Safe zone: `style.position` defaults to bottom 22 %, side 6 %, top 6 %, caption
centre 62 % (y = 1190 px). The builder computes the pixel box and clamps font
size so text never reaches the platform UI band.

### Camera FX

- `punch_zoom`: quick scale push, hold, ease back (`power3.out`) + optional
  blur ramp.
- `slow_push`: continuous push for the whole window, no release.
- `shake`: seeded LCG (seed from `fx.seed`), decaying x/y/rotation and a
  small scale smear; optional `filter: blur()` ramp for fake motion blur.
- `motion_blur`: blur ramp + 2 % push for a cheap whip.
- Heavy moves never overlap: the builder keeps the earliest and warns about the
  rest. No `Math.random`, no wall clock.

### Layout transitions (`composer/edit_document.py`)

`layout_segments` become timed panel videos with normalised crop keyframes
(`x,y,w,h` in 0..1). The crop is a GSAP `x/y/scale` transform on the panel inner
(transform-only, no layout properties). Layout layers start hidden (`opacity:0`
at t=0) and crossfade over `style.layout.fade_dur` (0.28 s); an optional `slide`
transition is supported. `blur_fit` uses a downscaled background video
(26 % size, scaled up, `filter: blur(28px) brightness(.55)`) plus a contained
foreground, so the blur is cheap.

### SFX

`style.sfx.auto_cues` adds `whoosh` on swipes, `pop` on scale entrances, `hit`
on shake and `whoosh` on layout boundaries. Explicit `edit.sfx` wins; auto cues
are thinned by `max_per_sec` (0.7/s default). Assets are `whoosh_soft`,
`pop_tick`, `impact_boom` from the local manifest. `lufs` converts to a
`data-volume` gain (`(lufs + 28) / 15`, clamped 0.2–1.0); the placeholder assets
are already close to −16 LUFS.

## Determinism

- `composer.edit_document.build_edit_project` writes identical HTML for the same
  `edit.json` + style (tested byte-for-byte).
- `scripts/contact_sheet.py --verify-determinism` renders the 7-preset sheet
  twice and compares decoded-frame hashes (269 frames, identical digest).
- `tests/edit_engine/test_motion_render.py` renders twice and asserts identical
  hashes, then asserts pixel change inside every preset window.
- `tests/edit_engine/test_motion_presets.py::test_shake_is_seeded_not_random`
  proves same seed → identical HTML, different seed → different HTML.

## Registry / licence

See `docs/oss-decisions.md`. No registry code was copied; the two closest
components were rejected on licence (Unity Companion Licence profile) or
runtime network fonts (Google Fonts) and 16:9 format.

## 60 fps preview notes

Only compositor properties are animated (`transform`, `opacity`, `filter`);
`will-change` is limited to panel inner and word spans; no layout reads/writes
in the timeline. The caption and layout timelines are pure seeks of one paused
GSAP timeline, so the browser preview and renderer share the same code path.
