# YouTube end-to-end run + optimisation report

Date: 2026-12-01 · Source: YouTube `8KkKuTCFvzI`, section **30–70 s**, 1920×1080,
40.014 s · Pipeline: `run_edit_stages` → `render_final_mp4` (the same code the
`/api/v1/edit` route calls)

## Test setup

- Downloaded only the 40 s section with `yt-dlp --download-sections "*30-70"`:
  **19 s**, 3.1 MB, AV1 + Opus.
- Normalised once to H.264 / 30 fps / keyframe every 1 s / faststart: 9.2 MB.
  (AV1 decoded in OpenCV, but Chrome seeks H.264 more predictably; the render
  numbers below use the H.264 file. Download time is excluded from pipeline
  timings and reported separately.)
- Isolated `EditCache` directory; one cold run, then one warm run with the same
  cache. Final render uses `workers=1`.

## End-to-end timings

| Run | Analysis | Render | Total | Realtime factor |
|---|---:|---:|---:|---:|
| Cold (empty cache) | 6.54 s | 78.75 s | **85.28 s** | **2.13×** |
| Warm (cache hit) | 0.005 s | 78.15 s | **78.16 s** | **1.95×** |
| + download (cold) | — | — | **~104 s** | **2.6×** |

Cold stage breakdown:

| Stage | Wall | Compute | Cached |
|---|---:|---:|---|
| clip_selected | 0.004 s | 0.000 | no |
| transcribed (faster-whisper base) | **2.293 s** | 2.292 | no |
| layout_ready (YuNet + shots + planner) | **3.228 s** | 3.226 | no |
| captions_ready | 0.001 s | 0.000 | no |
| fx_ready | 0.001 s | 0.000 | no |
| preview_ready (proxy + edit.json) | **1.008 s** | 0.000 | no |

Warm run: every stage **cached**, 0.005 s total. The 65 % cache hit rate from the
agent run holds; nothing heavy repeats.

**The bottleneck is the final render: 99.99 % of the warm path.** Capture
throughput is 1201 frames / 78.15 s ≈ **15.4 fps** at 1080×1920, about
**0.49× realtime**. Analysis is already effectively free on a second run.

## Render scaling (same project, same document)

| Workers | Time | Speed-up vs 1 | Frames |
|---:|---:|---:|---:|
| 1 | 78.75 s | 1.00× | 1201 |
| 2 | 46.32 s | **1.70×** | 1201 |
| 4 | 24.04 s | **3.28×** | 1201 |

Decoded frames at 4 workers differ as bytes (the documented `workers>1`
non-determinism), but PSNR against the 1-worker render is **45.0–45.3 dB** at
5 s / 14 s / 29 s — visually identical. Recommendation: `workers=4` for drafts,
preview exports and internal iteration; keep `workers=1` for the final approved
render if byte-exact determinism is still a product requirement.

## Output quality findings

1. **Black frames: 9** (30.67–30.93 s), at the `single_face → single_face`
   boundary near 30.97 s. Two-face regression render: **0 black frames** across
   361 frames. Not a codec issue; faststart is in place. The remaining window is
   a segment-transition capture, worth chasing.
2. **Crop tracking fails on a wide 1080p stage.** The layout plan is
   `single_face … blur_fit … single_face` and visually correct through ~25 s
   (the 14 s frame shows the face and torso properly). From ~25 s the crops stop
   following the speaker: track 4/5 stays at source x≈346/366 px for 5 s while
   the speaker walks right, so the render shows only a sliver at the frame edge.
   The track is a small (65×80 px, ~0.5 % of frame), confident (0.79–0.93) but
   **static** detection. This is the top quality defect in this run.
3. **`facecam_stack` false positive on a TED talk.** Before gating, a small
   cornered face in a wide shot was classified as a streamer facecam. It is now
   **disabled by default** (`layout.facecam_stack_enabled: false`, optional phase
   2), which also removes the broken facecam panel from normal clips.
4. **Chrome 4096 px video-layer limit.** The old crop transform scaled a
   full-source-width video by `1/w`; small faces produced layers wider than
   4096 px and Chrome painted them **black**. The composer now sizes the layer
   to the full source at a capped scale and centres the crop; single_face,
   stack_2 and blur_fit render correctly (two-face regression: 0 black frames,
   0 containment violations).
5. **Blur-fit** now fills the frame with a blurred cover copy plus a contained
   full-width foreground; the earlier 26 %-sized background was black around it.

## Optimisation list, ranked by measured impact

1. **Render workers = 4 for draft/preview** — 78.8 s → 24.0 s (3.3×). Keep 1 for
   final if determinism is contractual.
2. **Do not render for toggles/preview** — the warm analysis path is 0.005 s and
   the browser preview is local; only the explicit approve/download should hit
   Hyperframes. Already true on `/api/v1/edit`; keep the legacy eager path out.
3. **Cache the final render by `sha256(edit.json)`** — `render_queue` computes
   the key but still renders on a new job. Re-exporting an unchanged document
   should return the cached MP4, saving the full 78 s.
4. **Download only the section** — `--download-sections` got 40 s of 1080p in
   19 s; never fetch a 15-minute source for a 40 s short.
5. **Normalise the deliverable source once** — H.264, 30 fps, 1 s keyframes,
   faststart. It removes AV1/VP9 seek variability and makes 4-worker capture
   stable; the one-time encode is ~10 s for 40 s.
6. **Raise detection resolution for 1080p sources** — `detect_width` 640 → 960
   (or 1280 on GPU), and prefer larger/audio-active faces. This is a quality
   fix, not a speed one; it addresses the static false track above.
7. **Invalidate static tracks** — if a track's centre moves <1 % of frame width
   for >2 s while scene pixels change, drop it or fall back to `blur_fit`. This
   directly prevents the “sliver at the edge” output.
8. **Reduce preview cost** — the 540p proxy is already –97 % bytes; keep the
   preview in the browser and never server-render it.
9. **Encoding** — the 40 s output is 29 MB (≈5.9 Mbps). Hyperframes defaults are
   generous for 9:16 social; a CRF/preset pass or platform-targeted bitrate will
   cut size without visible loss. Hardware encode was not a win in the previous
   agent benchmark; verify per box.
10. **Chunked/parallel rendering at layout boundaries** — 8 layout segments; with
    4 workers already 24 s, chunking is likely only useful for >2-minute clips
    where one worker idles at segment boundaries. Measure before building.

## Recommendation

Ship the speed path now: **cache render by document hash**, **workers=4 for
draft/preview**, **section-only download + one H.264 normalise**. Then spend the
next quality pass on the tracker (higher detect resolution, larger/audio-active
face preference, static-track invalidation), because this e2e shows the pipeline
is fast enough but still loses a moving speaker on a wide stage after ~25 s.

Evidence: `temp/e2e_yt/report.json`, `temp/e2e_yt/final3.mp4`,
`temp/e2e_yt/w2.mp4`, `temp/e2e_yt/w4.mp4`, `temp/e2e_yt/two_face_reg.mp4`,
snapshots under `temp/e2e_yt/snaps_fix5/`.

## Implemented in this pass

- **Final-render cache by document hash** (`backend/pipeline/edit_render.py`):
  populate 40 s with 4 workers = **32.3 s**; second export = **0.01 s**.
  Key includes the document, source path, start/end and `RENDER_CACHE_VERSION`.
- **`EDIT_FINAL_RENDER_WORKERS`** env (default `1`, measured `4` at 3.3×).
  `EDIT_RENDER_CACHE=0` disables reuse; `EDIT_RENDER_CACHE_DIR` overrides the path.
- **`scripts/check_api_keys.py`** — probes EDIT_LLM / EDIT_JUDGE / Anthropic /
  OpenRouter / Jarvislabs / DeepSeek / OpenAI with one tiny call, never prints a
  key. Local `EDIT_LLM` result: **200, 0.89 s**.
- **`scripts/check_hyperframes.py [--render-smoke]`** — env flag, pinned CLI,
  Node, Chrome path, imports, local assets, and a 2 s Hyperframes render
  (local smoke: **ok, 5.5 s**).
