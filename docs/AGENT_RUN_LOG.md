# Agentic edit run — results log

Date: 2026-12-01 · Model: DeepSeek V4.1 Flash (high) ×4 · Orchestrator thread:
`bbb67d85-5201-491a-a6aa-41a5a694be31`

The shared contract and briefs are in [`AGENTIC_EDIT.md`](AGENTIC_EDIT.md); the
Hormozi style is [`styles/hormozi.md`](styles/hormozi.md). This file records what
landed, what was measured, and what is still open.

## Commits on `main`

| Commit | What |
|---|---|
| `3f5ec14` | Freeze the contract + four agent briefs |
| `4f2e5fd` | Agent 3: `EditDocument`, stage cache, SSE, one-render queue, timing docs |
| `2b3fd66` | Agent 2: edit.json → one paused Hyperframes timeline, 7 presets, styles, contact sheet |
| `9a3e9f1` | Agent 1: YuNet tracking, contained crop planner, hysteresis layout engine, debug harness |
| `d870dea` | Merge Agent 1 |
| `33eac50` | Wire final render to `edit.json` (window trim + Hyperframes, loud fallbacks) |
| `1b2c61d` | Wire framing layout provider; fix blur-fit background; **faststart remux kills black frames** |
| `6c44cd7` | Agent 4: browser edit studio (proxy-first, stage feed, toggles, one-shot export) |
| `6f1ad87` | Merge Agent 4 |
| `50b4b74` | Frontend reads additive `scene` + `layout_diagnostics` |
| `b327bde` | Agent 2 follow-up: motion tests, style templates, Hormozi default gating, docs |

## Agent 2 diagnosis (second pass)

- “Paused timelines not registered” — **false**; `compose.py` and `builder.mjs`
  register `window.__timelines["main"]`.
- “EDL has no shake/zoom” — **false**; a live editor call returns `zoom`,
  `popup`, `sfx`, `caption_style`, and fixtures contain `shake`/`zoom`.
- Wrong fps / seek — **false**.
- Fonts — **partly true** for the old block (`Inter` had no local `@font-face`);
  the new builder ships Montserrat locally.
- Residual cache path: on a reused `framed_video_path`, `framed_has_subtitles`
  is not reset, so a cached `True` can skip HyperFrames. Left documented because
  forcing a reframe could double-burn captions; the cache key needs the caption
  mode added.


## Confirmed root causes

1. **No animations — silent fallback, not paused timelines.** `composer` and
   `hyperframes` already registered `gsap.timeline({paused:true})` +
   `window.__timelines["main"]`. The product path could still raise
   `clip has no word timings for HyperFrames` and fall back to plain ffmpeg with
   burned ASS captions. `backend/pipeline/captions.py:45` can empty
   `clip["caption_words"]`; the renderer now prefers the pre-render bridge
   transcript and supports `edit_document` directly.
2. **Black frames — non-faststart source MP4.** With the `moov` atom at the end,
   Chrome captured ~1 s black at the start and ~0.9 s at every newly activated
   video. Remuxing the project copy with `-c copy -movflags +faststart` took a
   12 s two-face render from **135 black frames to 0** (also confirmed with
   `hyperframes@0.10.2`, so it was not a CLI regression).
3. **Half-face / layout flapping (Agent 1).** Confirmed: non-causal Gaussian
   smoothing (≈7.5 frames lag), per-clip `np.interp` bridging shot cuts and track
   gaps, `Track.hold()` fabricating up to 2.5 s of samples, clamp-then-flag
   rewriting unsafe frames to `FIT_BLUR` (18–32 state changes per clip), and
   tracks created from a single detection. New: YuNet at 8 fps on downscaled
   frames, 3-consecutive gate, IoU+centre association, velocity feed-forward
   crop with deadband, per-frame containment repair, 1.5 s dwell.
4. **Duplicate panels.** `context` mode stacked a full-scene panel with a face
   panel of the same person; `face_count` was a label count. Fixed in the layout
   engine (non-transitive identity clustering) and guarded in `s9_render`.
5. **Transcription (Agent 3).** `vad_filter=True` dropped all speech on an
   English clip (9.04 s / 0 segments), auto language detect chose Hindi at 0.96,
   Python 3.14 faster-whisper passed a PyAV argument PyAV 19 rejects, and
   `repo_info` cost 1.30 s per model construction. Fixed with opt-in VAD,
   `WHISPER_LANGUAGE=en` default, numpy decode, `WHISPER_LOCAL_ONLY=1`.

## Measured

- Agent 1 debug harness, 6 labelled clips: **0 containment violations**, 100 %
  face-inside-crop on every audited frame, 0 unexplained flips, min internal
  segment 1.75 s (two_face) / 2.96 s (half_face, facecam).
- Agent 3, mean per clip: transcription 2.513 s, face detect+track 1.519 s,
  encode 1.136 s per 5 s. Cache hit 65 %; warm runs 0.0007 s. Proxy −97 % bytes.
- End-to-end two-face: `layout_ready` 0.93 s, proxy 0.23 s, 5 layout segments
  (`single_face → stack_2 → stack_2 → blur_fit → single_face`), final 12.03 s
  MP4 at 1080×1920/30, **0 black frames**.
- Facecam: 4 `facecam_stack` segments, two 50 % panels, 12.0 s render,
  **0 black frames**, 22.4 s.
- Contact sheet: `data/renders/contact_sheet.png` (7 presets × in/hold/out).
- Two identical Hyperframes renders: decoded-frame and audio MD5 match.

## Tests

- Backend fast suite: `209 passed, 18 deselected`.
- Slow motion render + determinism suites: pass (`test_motion_render.py`,
  `test_render_determinism.py`).
- Frontend: `51 passed` (8 files), `npm run build` clean.
- New cross-agent tests: schema additive fields, strict unknown fields,
  facecam one-crop → two panels, faststart source copy.

## Still open

- Active speaker for 3+ faces is lower-face-motion + VAD; crowds fall back to
  `blur_fit` (spec-allowed). Real ASD/diarization is not installed.
- Legacy `/process/local` still renders eagerly during analysis; the new
  `/api/v1/edit` path is cheap-first and render-gated. Migration deferred.
- Browser-preview parity on 5 clips has not been re-shot after the final schema
  changes; the shared builder/contract are tested, but a real-clip browser pass
  is still worth doing.
- Reused `framed_video_path` can carry a stale `framed_has_subtitles=True` and
  skip HyperFrames; the cache key needs the caption/HF mode before this is
  closed.
- `facecam_stack` scene placement is a two-panel stack; a corner overlay remains
  a renderer change.
- `graphify` is not installed in this checkout, so `graphify update .` was not
  run.
