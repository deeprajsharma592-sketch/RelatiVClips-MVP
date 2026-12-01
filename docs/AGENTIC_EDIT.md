# Agentic edit — shared brief for the four agents

Status: frozen for this run · Date: 2026-12-01
Owner thread: `bbb67d85-5201-491a-a6aa-41a5a694be31`
Agents: 4 × DeepSeek V4.1 Flash (high)

This is the **only** file every agent must read before touching code. It contains
the shared context, the frozen `edit.json` contract, per-agent scope, repo-specific
evidence, test-clip requirements and acceptance gates. If the code contradicts
this file, **report the contradiction in your final message**; do not silently pick
a side and do not redesign the schema.

The Hormozi style reference is in [`docs/styles/hormozi.md`](styles/hormozi.md).

---

## 0. SHARED CONTEXT (paste at the top of every agent run)

```
RelatiV turns long videos into 9:16 shorts (1080x1920). Stack: FastAPI, Next.js,
faster-whisper, OpenCV, Hyperframes (HTML+GSAP renderer, Apache 2.0).
Current bugs: crops cut faces in half; no animations or shakes appear in renders;
multi-face stacking has not worked for days; CV and the VLM output are unreliable.

EDIT JSON (single source of truth, read by preview and final render):
{
  "clip_id": "...", "fps": 30, "size": [1080,1920],
  "layout_segments": [{"t0":0,"t1":0,"type":"single_face|blur_fit|stack_2|facecam_stack",
     "crops":[{"track_id":1,"keyframes":[{"t":0,"x":0,"y":0,"w":0,"h":0}]}]}],
  "captions": [{"t0":0,"t1":0,"words":[],"emphasis":[],"anim":"swipe_up"}],
  "matte_ranges": [{"t0":0,"t1":0,"enabled":true,"matte_path":"...","cutout_path":"...","proxy_path":"...","content_hash":"...","qc":{"accepted":true,"reason":"ok"}}],
  "hero_text": [{"t0":0,"t1":0,"word":"BUILD","anim":"slam_scale","color_idx":0}],
  "fx": [{"t":0,"type":"shake|punch_zoom","intensity":0.5,"dur":0.3,"seed":1}],
  "sfx": [{"t":0,"id":"whoosh","lufs":-16}]
}
Rules: LLMs output JSON only, never HTML. All randomness is seeded. Heavy results
(transcript, detections, masks, layout plan) are cached by content hash.
```

### 0.1 Frozen field definitions (do not change without telling the other agents)

The sketch above is now pinned down. This is the contract Agent 3 validates, Agent 1
produces (`layout_segments`), Agent 2 consumes (`captions`, `fx`, `sfx`,
`layout_segments`) and Agent 4 previews.

| Field | Type | Meaning |
|---|---|---|
| `clip_id` | string | Stable id of the selected clip. |
| `fps` | int | Render fps. Default `30`; must match the composition. |
| `size` | `[int,int]` | Always `[1080,1920]` for this product. |
| `duration` | float | Clip duration in seconds (added; needed for deterministic seek). |
| `source` | object | `{"path": str, "sha256": str, "proxy_path": str?}`. Paths are local. |
| `layout_segments` | array | Ordered, non-overlapping, gap-free coverage of `[0,duration]`. |
| `layout_segments[].t0/t1` | float | Segment bounds, seconds. |
| `layout_segments[].type` | enum | `single_face`, `blur_fit`, `stack_2`, `facecam_stack`. |
| `layout_segments[].crops` | array | One entry per panel, in **panel order** (top→bottom for `stack_2`). |
| `layout_segments[].scene` | object? | Additive: only `facecam_stack`. `{"panel":"fit","position":"top"\|"bottom"}`. Absent ⇒ scene on top; the tracked facecam fills the other half. |
| `crops[].track_id` | int | Tracker id from the face tracker. |
| `crops[].keyframes` | array | Crop window over time. |
| `keyframes[].t` | float | Seconds, clip-relative. |
| `keyframes[].x,y,w,h` | float | **Normalised `[0,1]` source-frame coordinates**: `x,y` = crop top-left, `w,h` = crop size. Never mix scaled and full-res coordinates. |
| `captions` | array | Ordered, non-overlapping caption groups. |
| `captions[].t0/t1` | float | Group start/end, seconds. |
| `captions[].words` | array | `[{"w": str, "t0": float, "t1": float}]`; per-word timings. |
| `captions[].emphasis` | int[] | Indexes into `words` (0-based) that get the emphasis colour. |
| `captions[].anim` | string | Preset name: `swipe_up`, `swipe_down`, `swipe_left`, `swipe_right`, `bounce_scale`, `blur_scale`, `pop`. |
| `captions[].style` | string? | Optional style preset id (default: project style). |
| `matte_ranges` | array? | Optional cached person-matte intervals. Absent/empty preserves legacy rendering. Enabled entries require a QC-approved alpha cutout and `single_face` coverage. |
| `matte_ranges[].qc` | object | Fail-closed measurements: accepted/reason, temporal IoU, mask area, edge contact, sample count and processing seconds. |
| `hero_text` | array? | Optional transcript-aligned giant hero words. Absent/empty preserves legacy rendering. |
| `hero_text[]` | object | `{t0,t1,word,anim,color_idx}` plus pipeline-computed enable/placement/occlusion fields. One or two words maximum; enabled items require `single_face`. |
| `fx` | array | Timed camera effects. |
| `fx[].type` | enum | `shake`, `punch_zoom`. (`slow_push`, `motion_blur` are additive later.) |
| `fx[].intensity` | float | `0..1`. |
| `fx[].dur` | float | Seconds, `>= 0.08`. |
| `fx[].seed` | int | Required, non-zero for `shake`. Same seed ⇒ same frames. |
| `sfx` | array | Timed sound cues. |
| `sfx[].id` | string | Asset id (`whoosh`, `hit`, `pop`, …). |
| `sfx[].lufs` | float | Target loudness, default `-16` for the hook, quieter elsewhere. |
| `meta.schema_version` | string | `"1.0.0"` for this contract. |
| `meta.hashes` | object | `{"transcript","detections","layout","render"}` content hashes; any hex string (md5 or sha256) so producers are not forced to re-hash. |
| `meta.producer` | string? | Additive provenance, e.g. `agent1-vision-layout`. |
| `meta.source_size` | `[int,int]`? | Additive source dimensions, used by the crop planner. |
| `layout_diagnostics` | object? | Additive, non-render: dwell, dropped-infeasible count, reasons. |

**Invariants**

1. `layout_segments` cover the whole clip, sorted, non-overlapping; a new segment
   only starts at a scene cut, a sustained face-count change, or after the 1.5 s
   minimum dwell. No per-frame layout flipping.
2. A crop keyframe window must contain the **full face box plus margin**. If it
   cannot, the segment type becomes `blur_fit`; never emit an unsafe crop.
3. `captions` never overlap; minimum display time 0.25 s; emphasis indexes are valid.
4. Enabled `hero_text`/`matte_ranges` stay wholly inside `single_face` layout
   segments. A failed matte or occlusion gate disables the hero item and leaves
   ordinary captions unchanged.
5. `fx` never overlaps two heavy camera moves on the same source transform; shake
   only in the first 2 s and only on a seeded value from `fx.seed`.
6. Every render/preview reads the **same file**. No side channel. LLMs only emit
   JSON; deterministic code emits HTML/GSAP.
7. Heavy artefacts are cached by content hash (`transcript`, `detections`, `masks`,
   `layout`, `render`); preview and final render reuse the same cache entries.

Example (one clip, two shots):

```json
{
  "clip_id": "demo_01",
  "fps": 30,
  "size": [1080, 1920],
  "duration": 18.4,
  "source": {"path": "cache/segments/2593ed911adb21d8.mp4", "sha256": "…"},
  "layout_segments": [
    {"t0": 0.0, "t1": 9.2, "type": "single_face",
     "crops": [{"track_id": 1, "keyframes": [
       {"t": 0.0, "x": 0.31, "y": 0.08, "w": 0.34, "h": 0.60},
       {"t": 9.2, "x": 0.29, "y": 0.07, "w": 0.35, "h": 0.62}]}]},
    {"t0": 9.2, "t1": 18.4, "type": "stack_2",
     "crops": [
       {"track_id": 1, "keyframes": [{"t": 9.2, "x": 0.04, "y": 0.10, "w": 0.40, "h": 0.70}]},
       {"track_id": 2, "keyframes": [{"t": 9.2, "x": 0.56, "y": 0.12, "w": 0.40, "h": 0.70}]}]}
  ],
  "captions": [
    {"t0": 0.18, "t1": 0.86,
     "words": [{"w": "nobody", "t0": 0.18, "t1": 0.44}, {"w": "told", "t0": 0.44, "t1": 0.66}],
     "emphasis": [0], "anim": "pop"}
  ],
  "fx": [{"t": 0.2, "type": "shake", "intensity": 0.5, "dur": 0.65, "seed": 7}],
  "sfx": [{"t": 0.2, "id": "hit", "lufs": -16}],
  "meta": {"schema_version": "1.0.0", "hashes": {}}
}
```

---

## 1. What is actually true in the repo today (evidence)

Read this before repeating old assumptions. The previous multi-agent plan
(`docs/MULTI_AGENT_PLAN.md`) said Hyperframes was absent from the product path.
That is **stale**: the product renderer now calls it.

1. **Hyperframes is wired into the product path.**
   `backend/pipeline/renderer.py` has `_render_framed_hyperframes()` and calls it
   when `HYPERFRAMES_ENABLED` is truthy and framing did not burn ASS captions
   (`framed_has_subtitles == False`). If the call raises, it prints
   `[Renderer] HyperFrames fallback: …` and silently falls back to plain ffmpeg
   with burned ASS. **A silent fallback is a prime "no animations" suspect.**
2. **The paused-timeline contract is already honoured in the code paths we
   inspected.** `composer/compose.py` emits
   `const tl = gsap.timeline({ paused: true }); window.__timelines["main"] = tl;`.
   `hyperframes/src/builder.mjs` does the same and calls `tl.seek(0)`.
   A real generated project (`temp/hyperframes_task_fallback_1/index.html`) has
   `caption_style`, `shake`, `sfx`, `popup` registered on that paused timeline.
   Decoded frames at 0.15 s / 0.25 s / 0.35 s differ (PSNR ≈ 19 dB), so this
   sample **is** animated. Do not assume "paused registration" is the bug; verify
   per render and check the fallback and the EDL contents.
3. **The optical-flow crash was fixed** in `b359136`
   (`framing/s3_faces.py`, `framing/s9_render.py`) and unsafe crops now fall back
   to blurred fit. Stacking can run again on a 6 s sample, but it has not been
   proven on real multi-face clips.
4. **The duplicate-panel bug may still exist.** `framing/layout_policy.py`
   `context` mode stacks the full scene plus a face panel (same person twice), and
   `face_count` is `len({panel_label})`, not a real identity count. Fix identity
   or stop emitting duplicate panels.
5. **Caption animations were partly added** in `b359136`
   (`blocks/caption_style/anim.js` now mixes swipe/blur/bounce variants), but the
   product still has no single shared edit JSON: framing emits its own plan and the
   renderer emits its own EDL. That split is the root architectural problem this
   run fixes.
6. **The edit engine's contracts are separate** (`schemas/models.py`:
   StoryPlan/EDL/JudgeReport). The new `EditDocument` in §0.1 is additive; do not
   delete the existing contracts.
7. **Black frames in rendered MP4s are a source-container bug, not an animation
   bug.** If the source MP4 has its `moov` atom at the end, Chrome captures the
   first ~1 s black and re-captures ~0.9 s black whenever a new `<video>` becomes
   active. Remuxing the project copy with `-c copy -movflags +faststart`
   (`composer/assets.py::copy_source_video`) removes **all** black frames on the
   12 s two-face repro (135 black frames → 0). Keep this remux in any future
   asset path, including browser proxies.

### 1.1 Environment (this checkout)

```bash
cd /Users/deeprajsharma/Downloads/RelatiVClips
.venv_edit/bin/python -V          # 3.14.10
.venv_edit/bin/python -m pytest -q -m "not slow"
node -v                            # v26.x
npx hyperframes@0.9.104 --version  # pinned by EDIT_HYPERFRAMES_VERSION
ffmpeg -version
```

- `.env` is present and gitignored. Do **not** commit secrets.
- `.agents/skills/` is installed and gitignored; run
  `npx skills add heygen-com/hyperframes --full-depth --yes` yourself so your
  checkout has it. Also try `npx skills add greensock/gsap-skills`.
- Product tests: `pytest -q` (see `pytest.ini`). Edit-engine tests:
  `.venv_edit/bin/python -m pytest -q tests/edit_engine -m "not slow"`.
- `hyperframes` CLI is pinned to `0.9.104` in `EDIT_HYPERFRAMES_VERSION`. The npm
  `latest` is `0.10.2` — **do not silently bump it**; if a registry block requires
  it, report the version conflict.

### 1.2 Worktree note

Your checkout is a git worktree created from the parent commit, so gitignored
files (`.venv_edit`, `.env`, `temp/`, `data/`, `hyperframes/node_modules`,
`.agents/skills`) are **not** there. Link or recreate what you need:

```bash
ln -s /Users/deeprajsharma/Downloads/RelatiVClips/.venv_edit .venv_edit
cp /Users/deeprajsharma/Downloads/RelatiVClips/.env .env
ln -s /Users/deeprajsharma/Downloads/RelatiVClips/hyperframes/node_modules hyperframes/node_modules
# read-only test media
ln -s /Users/deeprajsharma/Downloads/RelatiVClips/temp temp
ln -s /Users/deeprajsharma/Downloads/RelatiVClips/data data
```

Never commit those symlinks. If a symlink would break git, add the path to
`.git/info/exclude` in your worktree instead.

---

## 2. Agent 1 — Vision and layout engine

```
ROLE: Fix face detection, cropping and layout decisions. You own layout_segments.

STEP 1  Build a debug harness first. Write a script that renders a debug MP4 and a
        JSON timeline per clip: detection boxes, track IDs, crop window, layout
        type per frame. Collect 6 test clips: one half-face failure, one no-face,
        one 2-face, one 3+ face, one streamer with facecam overlay, one fast-motion.
STEP 2  Diagnose, don't assume. Check these suspects and report which are true:
        (a) crop centered on a partial person box instead of the face box
        (b) coordinates computed on a downscaled frame but applied at full res
        (c) smoothing lag during movement (EMA too slow)
        (d) one detection reused for the whole shot instead of tracked
        (e) clamp-at-edge bug shifting the window off the face
        (f) low-confidence detections accepted without temporal checks
STEP 3  Detection and tracking. Use a dedicated face detector (MediaPipe or similar;
        verify licences, since Ultralytics-family YOLO code is typically AGPL-3.0 and
        RelatiV is a hosted SaaS). Detect on downscaled frames at 5-10 fps, track
        between detections (IoU or ByteTrack-style). A face counts as "present" only
        after N consecutive detections.
STEP 4  Crop planner. Target window = face box plus headroom and side margin,
        9:16 aspect. HARD RULE: the full face box with margin must be inside the
        window. Smooth with a deadband plus EMA or Kalman, reset at scene cuts
        (PySceneDetect), clamp to the frame.
STEP 5  Layout state machine, decided per shot with hysteresis (min dwell ~1.5s):
        - 1 face: single_face
        - 0 faces: blur_fit = foreground scaled to full width, centered, over a
          blurred, dimmed, scaled-to-cover copy of the same video
        - 2 faces: stack_2 (each face its own 1080x960 crop, top and bottom)
        - 3+ faces: pick the active speaker (audio + mouth movement) or fall back
          to blur_fit
        - small stable corner face plus gameplay: facecam_stack (optional, phase 2)
        Use the VLM only for semantic questions on 3-5 keyframes. Never use it for
        coordinates.
ACCEPTANCE: face fully inside crop in >=99% of frames on all test clips; no layout
flips faster than 1.5s; zero half-face frames; debug MP4s attached for every test clip.
```

**Repo specifics**

- Own: `framing/` (`s3_faces.py`, `s6_layout.py`, `s7_camera.py`, `s8_zoom.py`,
  `layout_policy.py`, `run.py`, `config.yaml`, `debug_overlay.py`, new debug
  harness). Do not edit `composer/`, `blocks/`, `hyperframes/`, `frontend-next/`,
  `schemas/` (except a single additive file if Agent 3 has not landed yet —
  coordinate in the report).
- `framing/run.py::run_pipeline()` is the product entry point. Keep its signature
  backward compatible; add `edit_json_path` / return `edit_document` rather than
  replacing existing keys (`layout_decision`, `subject_track`, `caption_layout`).
- Detection currently: OpenCV + face detector in `s3_faces.py`; check what model
  and licence before swapping. If MediaPipe is not already a dependency, add it to
  `requirements-edit-engine.txt`/`backend/requirements.txt` only after verifying
  the install works on Python 3.14; otherwise keep the existing detector but fix
  the geometry/tracking.
- Output the §0.1 `layout_segments` (normalised coordinates!) and write it into
  `framing_qa["edit_document"]` plus a sidecar `<workdir>/edit.json`.
- Blur-fit is a layout (`0 faces` or unsafe crop), not an error path. It must still
  fill 1080×1920: foreground scaled to full width, centred; background = same
  frame scaled to cover, blurred and dimmed.
- Test clips: use `temp/uploads/*.mp4`, `cache/segments/*.mp4`,
  `test_dl.mp4`, `clips-for-user*/*.mp4`. Label six by the required categories in
  `data/test_clips/manifest.json` (create it; do not commit large media). If a
  category is missing, record that explicitly and synthesise the closest case
  (e.g. two-face by splitting a single face across a slide/cut) — never claim a
  clip is something it is not.

**Deliverables:** debug harness script, `manifest.json`, the fixes, unit tests for
crop containment + hysteresis + blur-fit geometry, debug MP4/JSON per test clip
(paths in the report; do not commit media), and a short diagnosis table naming
which of (a)-(f) were true.

---

## 3. Agent 2 — Hyperframes motion library

```
ROLE: Build the animation layer in Hyperframes. You consume the edit JSON.

STEP 1  Install the Hyperframes and GSAP skills. Check the registry for existing
        caption/animation blocks before writing anything custom.
STEP 2  Find why animations and shakes don't appear in current renders. Verify every
        timeline is registered paused and seekable, no Math.random or wall-clock
        timers are used, and fonts and assets are local.
STEP 3  Text animation presets, each with in, hold and out:
        swipe_up, swipe_down, swipe_left, swipe_right, bounce_scale, blur_scale, pop.
        Animate only transform, opacity and filter. Typical timing 0.18-0.35s with
        power3.out, expo.out or back.out. Support per-word stagger and an emphasis
        colour on key words. Keep captions inside platform UI safe zones.
STEP 4  Camera FX: punch_zoom, slow push-in, shake driven by seeded noise with
        decay, and fake motion blur by ramping blur during fast moves.
STEP 5  Layout transitions: crossfade or slide between single_face, stack_2 and
        blur_fit so layouts never pop. Cheap blur: blur a downscaled background and
        scale it up.
STEP 6  Build the Hormozi style as a template reading the edit JSON. Leave a slot
        for the Theo Von style and for the user's own presets.
STEP 7  SFX hooks: whoosh on swipes, hit on shake, pop on scale; hooks at about
        -16 LUFS.
ACCEPTANCE: every preset renders identically on two runs; a one-page contact sheet of
every animation; 60fps-smooth in preview on a mid-range laptop.
```

**Repo specifics**

- Own: `composer/`, `blocks/`, `hyperframes/` and the body of
  `_render_framed_hyperframes()` in `backend/pipeline/renderer.py`. Do not edit
  `framing/`, `frontend-next/`, or the schema definitions.
- Read `docs/styles/hormozi.md` first; it is the style spec. Keep every tunable in
  a `style.json` (`templates/hormozi/`), not in Python.
- Existing blocks: `blocks/caption_style`, `blocks/shake`, `blocks/zoom`,
  `blocks/popup`, `blocks/sfx`. There is no shared animation preset registry yet.
  Add one (`composer/presets.py` + one `anim.js` per preset or a single dispatch
  module) and make `caption_style` call it by name from `captions[].anim`.
- Verify the existing paused registration and look for the real failure mode:
  - does the product take the `[Renderer] HyperFrames fallback:` branch?
  - does the EDL contain any `shake`/`zoom` effects, or only captions?
  - do `fromTo` tweens use `immediateRender: false` where required?
  - are fonts read from `backend/assets/fonts` / a local `assets/` copy?
  - does the renderer seek `window.__timelines["main"]` with the right fps?
- Run the official Hyperframes + GSAP skills and the registry (`hyperframes add`)
  **before** writing new components. Record reused blocks + licence in
  `docs/oss-decisions.md` (create it if absent).
- Contact sheet: `scripts/contact_sheet.py` (new) that renders a short composition
  per preset and tiles 3 frames per preset into one PNG. Must be deterministic.
- Do not bump the pinned Hyperframes CLI. If the registry needs `0.10.x`, report
  it and keep a `0.9.104` compatible path.

**Deliverables:** preset registry with 7 entrances + exits, per-word stagger and
emphasis colour; `punch_zoom`, `slow_push`, seeded `shake`, fake motion blur;
layout transitions; Hormozi `style.json` + template; SFX cue map; contact sheet;
two-run determinism test; a note on the exact cause of the missing animations.

---

## 4. Agent 3 — Pipeline, caching and time optimization

```
ROLE: Own the schema, orchestration and speed.

STEP 1  Implement the edit JSON with Pydantic validation. LLM outputs are validated
        and retried on failure.
STEP 2  Stages emit events (SSE): clip_selected, transcribed, layout_ready,
        captions_ready, fx_ready, preview_ready, render_done. Cheap stages first.
STEP 3  Cache transcript, detections, masks and layout plan by content hash so
        preview and final render reuse them.
STEP 4  Render the final MP4 once, only on user approve/download. Queue with limited
        concurrency (one at a time on the home server).
STEP 5  Profile every stage on the test clips and report the top 3 costs.
STEP 6  Implement the optimization list below, one item at a time, measuring each.
ACCEPTANCE: a before/after timing table per stage; no duplicate heavy work.
```

**Repo specifics**

- Own: `schemas/`, `backend/pipeline/` (orchestration, cache, SSE; **not** the HF
  body in `renderer.py`), `engine_config.py`, `backend/routers/` where stage
  events are surfaced. Do not edit `framing/`, `composer/`, `blocks/`,
  `frontend-next/`.
- Implement `schemas/edit.py` with `EditDocument` exactly as §0.1, export JSON
  Schema via `python -m schemas.compile`, and add a strict validator that returns
  `$.layout_segments[0].crops[0].keyframes[1].w: must be > 0 (got 0)` style
  messages. Keep `schemas/models.py` contracts intact.
- There is no SSE today; the frontend polls `/api/proxy/process/...`. Add an SSE
  endpoint **without breaking polling** (both must work during the transition).
  Real stage names only; no synthetic percentages.
- Cache: content hash = sha256 of (source bytes or source id + start/end + pipeline
  version + stage params). Store under `cache/edit/<hash>/` with a small manifest.
  Reuse transcript (`cache/segments` already exists — inspect before adding),
  detections, layout, composed project, and final render. Never cache failures.
- Final render once: gate on an explicit approve/download signal; queue with a
  single worker (`threading.BoundedSemaphore(1)` or the existing job queue).
- Profile with `py-spy` if installed, otherwise `time.perf_counter()` per stage and
  `cProfile` on the slowest one. Produce `docs/TIMING.md` with a before/after
  table for the 6 test clips.
- Do one optimization at a time, measure, keep or revert. Start with: detect at
  5-10 fps downscaled + track (depends on Agent 1), cache by hash, VLM only on
  3-5 keyframes, proxy for preview, pre-blurred background, warm Chrome, render
  concurrency 1. Report the top 3 costs with numbers.

**Deliverables:** Pydantic `EditDocument` + JSON Schema + validator + tests;
content-hash cache with hit-rate test; SSE stage events (and polling fallback);
single-render queue; `docs/TIMING.md`; a measured list of what you changed.

---

## 5. Agent 4 — GUI

```
ROLE: Next.js GUI, open source friendly.

STEP 1  When a clip is selected it appears immediately, played from a low-res proxy.
STEP 2  Subscribe to the SSE events. As each stage finishes, apply that layer to the
        live preview: layout, then captions, then FX, then SFX. Show real stage names
        only. No fake progress.
STEP 3  The preview is the Hyperframes composition running in the browser, driven by
        the edit JSON. No server render for preview.
STEP 4  Layer toggles and style changes edit the JSON and update instantly. Each
        toggle is logged as a preference signal.
STEP 5  Export button triggers the one final render.
ACCEPTANCE: first visible element within ~3s; preview matches the final render on 5
clips (fonts, timing, crop).
```

**Repo specifics**

- Own: `frontend-next/` only. Do not edit Python.
- Find the existing clip viewer/dashboard routes first (`frontend-next/app`,
  components, `lib/api`). Reuse the proxy playback fix (`b537c6a`) and the
  `/api/proxy/...` pattern; do not introduce a second media path.
- The preview must run the **same HTML/GSAP contract** as the renderer. Import a
  shared JS module (plain ESM, no build step required) that takes `edit.json` and
  builds the composition DOM + paused timeline; the server renderer and the
  browser both use it. If that is too large for this run, render the existing
  composed project HTML in an `<iframe>` from a signed local URL and show a
  "preview = composition" badge; document the gap.
- SSE: subscribe with `EventSource`, fall back to polling if the endpoint is
  absent. Only show stage names actually received. No fake progress bars.
- Proxy: request a 540×960 H.264 proxy for instant start; swap to full-res only on
  demand.
- Layer toggles (layout / captions / fx / sfx) mutate the in-memory `edit.json`,
  re-seek the paused timeline instantly, and POST a preference signal to a new
  endpoint or `localStorage` queue. Each toggle is one signal.
- Export button calls the existing approve/download endpoint once; disable while
  a render is queued. Show the returned job id.
- Tests: React Testing Library or Playwright if already configured; otherwise a
  small unit test for the JSON→DOM builder and a manual screenshot. `npm run build`
  must pass.

**Deliverables:** proxy-first player, SSE/polling stage state, browser preview
driven by `edit.json`, instant layer toggles + preference logging, export button,
screenshots, `npm run build` clean.

---

## 6. Test clips (shared)

Required six categories, in `data/test_clips/manifest.json`:

| id | category | what it must prove |
|---|---|---|
| `half_face` | half-face failure | face fully inside the crop for every frame |
| `no_face` | no face | `blur_fit` fills 1080×1920, no black bars |
| `two_face` | 2 faces | `stack_2`, two different people, no duplicate panel |
| `three_face` | 3+ faces | active-speaker pick or `blur_fit`; no flip < 1.5 s |
| `facecam` | streamer + facecam | corner face stable; `facecam_stack` only if phase 2 |
| `fast_motion` | fast motion | no half-face, no crop lag beyond 2 frames |

Candidate media in this checkout (verify, do not assume):
`temp/uploads/upload_615d12cb.mp4`, `temp/uploads/upload_0a80c4b6.mp4`,
`cache/segments/*.mp4`, `test_dl.mp4`, `clips-for-user/*.mp4`,
`clips-for-user-universal/*.mp4`, `outputs/vid_1_0s.mp4` (known half-face case
from the bug report). Put only the tiny manifest + debug JSON in git; keep MP4s in
`temp/`/`data/test_clips/` (gitignored).

---

## 7. Ownership and integration

| Area | Owner | Files |
|---|---|---|
| Vision / layout | Agent 1 | `framing/**`, `data/test_clips/manifest.json`, debug scripts |
| Motion / HF | Agent 2 | `composer/**`, `blocks/**`, `hyperframes/**`, HF body of `renderer.py`, `docs/styles/**` |
| Schema / pipeline / perf | Agent 3 | `schemas/**`, `backend/pipeline/**` (non-HF), `engine_config.py`, `backend/routers/**`, `docs/TIMING.md` |
| GUI | Agent 4 | `frontend-next/**` |

Rules:

1. One agent per file. If you must touch another owner's file, keep the edit
   minimal, add a `# AGENT <n>:` comment, and list it in your report.
2. Do not change §0.1. Additive optional fields are allowed only if you announce
   them in the report and default them.
3. Commit in your worktree with a conventional message
   (`feat(framing): …`, `feat(hyperframes): …`, `feat(schema): …`, `feat(ui): …`).
   **Do not push, do not open a PR.** Report the branch, HEAD SHA and changed files.
4. Leave the repo runnable: no broken imports, no commented-out entry points, no
   committed secrets or media, no `latest` dependency bumps.
5. If you cannot finish, commit the working slice and write exactly what is left.

Integration order (orchestrator): Agent 3 schema → Agent 1 layout producer →
Agent 2 motion consumer → Agent 4 preview. Conflicts are resolved in that order.

---

## 8. Time optimization list (Agent 3, measure each)

- Detect at 5–10 fps on downscaled frames and track between detections.
- Decide layouts per shot after scene-cut detection, not per frame.
- Cache by content hash: transcript, detections, masks, layout plan, composed
  project, final render.
- VLM only on 3–5 keyframes per clip, never for geometry.
- Browser preview from a proxy; final render once, on approval.
- Pre-blur or downscale-blur the background layer; keep fonts and assets local.
- Keep headless Chrome warm and limit render concurrency to one on the home server.
- Test chunked parallel rendering at layout boundaries, and check whether the final
  encode can use hardware (NVENC) on the GPU box.

## 9. Hyperframes animation work list (Agent 2)

- 7 text entrance presets plus exits, per-word stagger and emphasis colour.
- Punch zoom, slow push, seeded shake, fake motion blur.
- Layout-change transitions so single, stack and blur-fit never pop.
- SFX sync points for every animation type.
- Caption safe zones (bottom ~22% and side margins clear of platform UI).
- Style presets: Hormozi (required), Theo Von slot, user presets slot.

## 10. Study list (read, do not copy code)

- Agent 1: ClippyMe, AutoClip, FynCut, AutoFlip — shot-first framing, crop
  smoothing, "comfort" modes, active-speaker logic (mouth movement vs diarization
  vs Columbia ASD). Use MediaPipe for detection and PySceneDetect for shots.
- Agent 2: Hyperframes + GSAP skills, registry blocks for captions/text/transitions;
  Zinc for text-behind-person; mcp-video/Kinocut only for FFmpeg ideas.
- Agent 3: auto-editor (silence/filler cuts), PySceneDetect, Demucs, ClippyMe's
  compose-on-demand idea. Profile with py-spy.
- Agent 4: ClippyMe dashboard, AutoClip review UI. OpenChatCut and SynthCut are
  **study-only** for UI ideas.

## 11. Reporting format (every agent, final message)

```
DONE / PARTIAL / BLOCKED
Branch: <name>  HEAD: <sha>
Changed: <files>
Ran: <commands + pass/fail>
Evidence: <paths to debug mp4/json/png/timing table>
Root causes confirmed: <list, with the suspect id from the brief>
Schema changes: none | <additive field + default + why>
Left: <exact remaining work>
```

Do not claim a visual result you did not open. If a render was not produced, say so.
