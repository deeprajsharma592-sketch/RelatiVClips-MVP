# Edit pipeline timing (Agent 3)

Measured 2026-12-01 on the checkout worktree, Apple M5, macOS, Python 3.14.10,
ffmpeg 9.1, faster-whisper 1.2.1 (CTranslate2 4.9.1, `base` model, CPU int8).
No `py-spy` or `psutil` in this environment, so every number is
`time.perf_counter()` per stage plus `cProfile` on the slowest stage.

Raw evidence (gitignored, stays local):

- `temp/agent3_profile/run3/timings.json` — per-clip stage rows, cache stats.
- `temp/agent3_profile/run3/cache/` — 42 content-hash entries written by the run.
- `temp/agent3_profile/cprofile_cache/` — cProfile run of the slowest stage.

Reproduce:

```bash
WHISPER_MODEL=base WHISPER_LANGUAGE=en WHISPER_LOCAL_ONLY=1 \
.venv_edit/bin/python -m backend.pipeline.profile_stages \
  --out temp/agent3_profile/run3/timings.json \
  --cache-dir temp/agent3_profile/run3/cache
```

## Test clips

Agent 1 owns `data/test_clips/manifest.json`; this is the six-clip timing set
available in this checkout, labelled only by file:

| id | file | duration | source MB |
|---|---|---|---|
| seg_41s | `cache/segments/2593ed911adb21d8.mp4` | 41.21 s | 2.55 |
| seg_29s | `cache/segments/2ca0a03c9758a750.mp4` | 29.16 s | 1.54 |
| seg_36s | `cache/segments/33cea9870e9b3b92.mp4` | 35.97 s | 2.44 |
| seg_17s | `cache/segments/4eb4561a77eb17bb.mp4` | 17.06 s | 0.75 |
| seg_22s | `cache/segments/59dd0c9adb4b2143.mp4` | 21.70 s | 1.38 |
| fixture_5s | `data/fixtures/sample_5s.mp4` | 5.00 s | 4.79 |

The five `cache/segments` files are 640×360 YouTube segments. `fixture_5s` is
1080×1920. Framing is measured through `framing/s1..s3` read-only; this profile
does **not** claim Agent 1's full layout planner, which is not in this worktree
yet (see “Not measured”).

## Before / after per stage

“Cold” = first run with an empty `cache/edit/` (heavy work actually runs).
“Warm” = second run with the same source, window and stage params (content-hash
hit). Averages over the six clips.

| Stage | Cold mean | Warm mean | What changed |
|---|---:|---:|---|
| source sha256 (memoised) | 0.0016 s | 0.0016 s | hash cached on `(path, mtime, size)` |
| audio extract (ffmpeg) | 0.039 s | skipped | transcript cache returns before extraction |
| transcription (whisper) | **2.513 s** | 0.0004 s | content-hash cache + VAD/language fix + warm model |
| framing normalize (S1) | 0.882 s | 0 | layout cache returns before S1 |
| shot detection (S2) | 0.159 s | 0 | same layout cache |
| face detect + track (S3) | **1.519 s** | 0 | same layout cache |
| layout plan (from tracks) | 0.0001 s | 0 | cached with layout payload |
| captions plan | 0.0001 s | 0 | cached by transcript hash |
| fx/sfx plan | 0.00002 s | 0 | cached by layout+captions hash |
| 540p proxy | 0.405 s | ~0 | proxy cached by source hash |
| `edit.json` preview write | 0.427 s (pipeline, includes proxy) | 0.0007 s | preview entry keyed by document hash |
| 5 s final encode (1080×1920, libx264) | **1.136 s** | 0 (render cache hit) | final render queue reuses `cache/edit/<hash>/output.mp4` |

End-to-end server stage time, per clip (audio extract + whisper + S1 + S2 + S3 +
layout + cheap pipeline + proxy + preview write):

| clip | cold | warm | speedup |
|---|---:|---:|---:|
| seg_41s | 5.43 s | 0.00084 s | 6 436× |
| seg_29s | 7.70 s | 0.00077 s | 10 002× |
| seg_36s | 11.41 s | 0.00069 s | 16 517× |
| seg_17s | 1.89 s | 0.00066 s | 2 858× |
| seg_22s | 4.49 s | 0.00069 s | 6 485× |
| fixture_5s | 2.32 s | 0.00066 s | 3 519× |

Warm is the server-side stage cost only. Browser preview, Hyperframes composition
and the final 30 fps encode over the whole clip are additional and are not part
of this table (the encode is reported per 5 s window above).

## Top 3 costs (mean per clip, cold)

1. **Transcription — 2.513 s** (15.08 s across six clips; max 6.17 s on seg_36s).
2. **Face detection + tracking (S3, YuNet at 8 fps / 640 px) — 1.519 s**
   (9.12 s across six clips; max 3.11 s on seg_36s).
3. **Final H.264 encode — 1.136 s per 5 s output** (≈0.23 s per output second,
   so a 30 s clip is ≈6.9 s of encode on this machine).

Next: normalize 0.882 s, proxy 0.405 s, shot detection 0.159 s.

`cProfile` on the slowest stage (seg_36s transcription, 8.10 s under the
profiler) shows the real time inside CTranslate2:
`generate_with_fallback` 5.76 s of the 6.24 s Python frame, and a **1.30 s
HuggingFace Hub `repo_info` round-trip on model construction** even with the
model already cached. `WHISPER_LOCAL_ONLY=1` removes that round-trip when the
model is pre-baked (measured: 1.49 s total for a 27 s clip with the model warm).

## Optimisations applied, each measured

### 1. Content-hash cache (`backend/pipeline/edit_cache.py`)

Key = sha256(source bytes/id + start/end + pipeline version + stage + params +
dependency hashes), stored at `cache/edit/<hash>/manifest.json`. Transcript,
layout/detections, captions, fx, proxy, preview document and final render all
reuse it. 42 entries, 16.4 MB, **65% hit rate** in the profiler run (78 hits /
42 misses); a second pass is 0.7 ms/clip because no heavy stage runs. Failures
are never committed (manifest is written last; tests cover the miss path).

### 2. Transcription VAD/language fix (reliability + speed)

Measured on a 27 s English talking clip (`clips-for-user/tiktok_clip1_IDENTITY_CRISIS.mp4`):

| setting | time | segments | language |
|---|---:|---:|---|
| `vad_filter=True`, auto language (old path) | 9.04 s | **0** | hi @ 0.96 |
| `vad_filter=False`, auto language | 10.32 s | 13 | hi @ 0.96 (wrong words) |
| `vad_filter=False`, `language="en"` (new default path) | **1.35 s** | **12** | en |

The bundled VAD was silently dropping all speech, and auto-detect picked the
wrong language. VAD is now opt-in (`WHISPER_VAD=1`), language is
`WHISPER_LANGUAGE` (default `en`, set empty for auto), and a no-VAD fallback
still recovers words if VAD is enabled and returns nothing. Audio is decoded to
a numpy array, which also avoids the PyAV 19 `metadata_errors` incompatibility
in faster-whisper's path decoder.

### 3. Preview proxy (`ensure_proxy`)

540p H.264 proxy, cached by source hash, used by the browser preview instead of
the full source.

| clip | source | proxy | ratio | source decode | proxy decode |
|---|---:|---:|---:|---:|---:|
| fixture_5s (1080×1920) | 4.79 MB | 0.14 MB | **−97%** | 0.106 s | **0.036 s** (2.9× faster) |
| seg_41s (640×360) | 2.55 MB | 2.10 MB | −18% | 0.101 s | 0.098 s |

The win is large on real 1080p sources and small on already-downscaled segments,
which is expected and reported rather than hidden.

### 4. Final render once, at concurrency 1 (`backend/pipeline/render_queue.py`)

- Enqueue requires `approved=True` and `trigger ∈ {approve, download}`; analysis
  has no render path. Test asserts `ApprovalRequired` otherwise.
- Two submissions of the same cache key share one job and one factory call
  (queue-once test).
- A cached `output.mp4` returns `status=done, reused=true` without calling the
  factory.
- Three concurrent submissions measured `max_concurrent == 1`; the queue holds a
  `BoundedSemaphore(1)` even if the worker count is raised.
- 5 s 1080×1920 encode measured 0.69–1.51 s; failures emit `error` and never
  write a cache entry.

### 5. Warm CPU whisper model + local files

The model is constructed once per process for CPU (`_WARM_CPU_MODELS`), removing
0.5–1.5 s of construction per clip; `WHISPER_LOCAL_ONLY=1` removes the 1.30 s
Hub round-trip. GPU models are still released after each call for the home
server's VRAM handover.

### 6. Hardware encode check

`ffmpeg -encoders` lists `h264_videotoolbox`; measured on fixture_5s:
libx264 0.65 s / 5.7 MB vs VideoToolbox 0.69 s / 7.9 MB. **No win on this M5**,
so the default stays `libx264`. NVENC is not present on this machine and was not
tested.

## Not measured / not implemented here

- **Agent 1's full layout planner** (active speaker, hysteresis, stack decisions)
  is not in this worktree. The profiler measures detection/tracking plus a
  deterministic median-crop planner as a stand-in; `layout_plan` is 0.0001 s and
  is **not** representative of the real planner.
- **Hyperframes composition / warm Chrome**: no Hyperframes render in this
  agent's path. Warm Chrome and the paused-timeline seek cost are unmeasured.
- **Pre-blurred background** and **fake motion blur**: owned by the motion agent;
  not implemented here.
- **VLM on 3–5 keyframes**: there is no VLM in the geometry path. The code
  explicitly strips model-owned geometry (`backend/pipeline/edit_llm.py`), so
  the only VLM work is captions/fx, which is not called in the profiler.
- **Chunked parallel rendering at layout boundaries**: not attempted; the final
  render is a single encode and the queue is concurrency 1 by design.
- **Six official test categories**: Agent 1 owns the labelled manifest; the
  timing set above is six real clips, not the acceptance categories.
