# Wait-time optimization — shipped 2026-12-15

Goal: cut the time users stare at “0 of N clips ready”, remove the API throttling
caused by rendering on the same VM, and add parallel capacity without new spend.

## December 23 · Speaker-to-slide transitions

A vertical wipe can hide a cut from adjacent-frame scene detection. On the
19.19–58.58 s excerpt of `a3H2yuIFMCg`, the two-second hold merged the opening
speaker into a slide. The audit requested a portrait repair, but the shot
contained two separate tracks so the conservative solo repair left it unchanged.

The shot detector now samples 80 × 48 grayscale frames over the opening
(default 2.8 s, maximum 240 frames). It requires a moving flat band and a
sustained light slide before splitting. PySceneDetect reuses its existing
decode. The slim OpenCV worker decodes just that opening for the probe.
Within a shot, a single-face run of at least 0.8 s can absorb a final
no-face gap of at most 0.15 s. Preserve explicit fit and scene choices.
Keep the shot cache version in sync with these decisions.

On the LOQ RTX 5050, the OpenCV-only replay with NVENC and preflight took
20.04 s plus a 10.06 s cached retry before this change. The updated pass
took 20.88 s with no repair requested. These are single-run framing times
excluding source trim, transcription, caption generation, storage and queue
wait. Remote retries start fresh and can add another queue wait.

Run `python3 -m pytest backend/tests/test_opening_wipe.py backend/tests/test_framing_retry_reuse.py backend/tests/test_critic_framing.py -q`.
Check both the opening and slide, decode video and audio through EOF, and
confirm the critic requests no additional render. Rebuild the GPU image
alongside local workers when releasing. Roll back the detector, cache version
and layout change together. Keep the existing output audit and safety gates.

## December 22 first-clip visibility and render startup fixes

- **Progressive delivery was live; background-tab polling hid it.** For job
  `f7901195-b968-4580-802a-058303635e81`, clip 0 published at 14:20:25.42 and
  status requests returned it immediately, but the dashboard/process poll loops
  used ordinary timers. Hidden tabs throttled them into 24 s and 60 s gaps, so
  the first clip looked absent until clip 1 arrived. Polling now pauses while
  hidden and polls immediately on visibility, focus, online, or pageshow
  (`frontend-next/src/lib/pollLifecycle.ts`). Keep this behavior when changing
  status polling.
- **Keep the LOQ framing checkout aligned with main.** The homelab checkout had
  drifted from its base and was missing `framing/caption_geometry.py` and
  `framing/solo_recovery.py`, so every native framing attempt failed and fell
  back to the slower legacy FFmpeg path. Sync the full `framing/` package with
  the deployed backend rather than copying individual files.
- **NVENC detection probe.** The hardware probe now encodes a 256×256 yuv420p
  frame with preset `p4`; NVENC rejects 128×128 as below its minimum coded
  size. Leave `FFMPEG_ENCODER` unset for auto-detection (NVENC → VideoToolbox →
  libx264), or set it explicitly to force a backend.
- **Legacy FFmpeg fallback tuning.** High-FPS sources are capped at 30 fps by
  default, and the fallback uses `veryfast` CRF 18. Override with
  `LEGACY_RENDER_FPS_MAX`, `LEGACY_RENDER_CRF`, or `LEGACY_RENDER_PRESET`.
- **Silero VAD serialization.** The cached TorchScript Silero model segfaults
  when two clip threads call it concurrently. `framing/s4_speech.py` now holds
  `_SILERO_LOCK` around inference. Keep `PIPELINE_CLIP_PARALLELISM=1` on LOQ
  until full parallel jobs are verified end-to-end; the synthetic two-thread
  framing run passes with the lock.
- **Azure compose default.** `worker-premium` now sets
  `PIPELINE_PROGRESSIVE_CLIPS=1` explicitly (`WORKER_PROGRESSIVE_CLIPS` can
  override it).

## December 17 parallel segment preparation and transport

The verified source remains shared. The LOQ bridge slices with three libx264
threads, veryfast CRF 18 and an output duration after input seek. Keep both
bridge entry points identical. Run `python -m pytest backend/tests/test_loq_slice_parallel.py`
for concurrent synthetic A/V checks. Batches larger than the render pool can
prepare queued segments while the render threads are occupied.

- `download` includes audio preparation and the overlapping video stage.
  `segment_N` records each rank separately. The worker records audio/video
  `bridge_wait` through response headers, `bridge_transfer` through disk write
  and `audio_normalize` for local conversion. LOQ reports source, slice and
  inclusive preparation milliseconds inside the header wait.
- `loq_roundtrip` and `l4_roundtrip` include SSH and remote rendering.
  The corresponding render and transport/setup metrics accumulate per call.
  Transport/setup is elapsed time less remote render time, including process
  startup and retries. Nested and parallel metrics must not be added together.
- For GPU activation, cache limits and rollout order see `JARVIS-RENDER.md`.
  Existing source verification, access checks, selected ranges and credit costs
  are unchanged.

## December 17 portrait rerender correction

The critic uses the layout planner’s two distinct identities and 30% simultaneous
visibility threshold before requesting a stack. Missing planner signals retain
the existing fallback behavior. M10 measures unnecessary frames within fallback
frames. Multiply it by the total fallback percentage and divide by 100 to get
the affected percentage of the clip.

For portrait review warnings and single-subject fallback failures above 40%,
skip the blur correction only with passing frame sync, full containment, at
most 5% clipping, M10 at most 10% and less than 5% affected clip time.
Duplicate panels, decode failures and other independent defects still run
through their own checks. Test with `python -m pytest backend/tests/test_critic_framing.py backend/tests/test_layout_policy.py`.
Deploy the policy and critic together on both worker pools. No API change.

## December 17 worker and processing UI changes

- The critic compares requested corrections and cut boundaries across attempts.
  Changing QA percentages alone cannot trigger another identical repair. Group
  fit in review requires full containment, zero clipping and less than 25% unnecessary
  fallback to qualify for the new exception. Duplicate panels still fail closed.
- Keep localization, sync, proofreading and both orchestration paths aligned on
  free and premium workers. The second translation call requests numbered phrases.
  An invalid translation is omitted. If none succeed, the task fails.
- The dashboard and process page count down against a deadline in job seconds.
  The same stage cannot extend its deadline. A new stage can revise the estimate.
  Resuming a job uses server elapsed time. These are estimates, not service guarantees.
- Run `python -m pytest backend/tests/test_gpu_pool.py` in the backend environment
  from the repository root. Four simultaneous simulated jobs contend for the real
  file locks with mocked transfers. This checks admission and release only.
  No production throughput or latency can be inferred from this test.

## Normal YouTube jobs · December 16 worker changes

Deploy the updated rendering workers after active jobs drain. Include the remote
renderer if the optional JarvisLabs pilot is enabled. No schema change is needed.
The December 15 deployment notes below are historical.

- When captions suffice, the worker skips the extra full-length download for
  optional energy cues. Whisper still downloads speech when needed. Existing
  audio remains available to the scout when AUDIO_ENERGY_ENABLED is enabled.
  To restore the extra fetch on full videos, also set SCOUT_DOWNLOAD_AUDIO=true.
- Per-shot inset analysis shares one decoder. Native 1080×1920 H.264 4:2:0
  exports use stream copy with square pixels and faststart. Probe or remux
  failures fall back to scaling and encoding. Other sizes keep their resize.
- If the same deterministic framing defect requests the same repair twice
  in a row, the worker rejects the unresolved clip. Changed repairs and media
  integrity failures retain their existing retry budget.
- A video and thumbnail can upload and verify concurrently after the R2
  budget check. Publication still requires all verifications.

### Locate the wait

Use the completed task's step_times and the worker log line containing
`task=<id> timings=`. Compare jobs with the same worker pool, clip count,
source duration, output size and editing settings. Compare median and p95
time to first clip and completion, plus the number delivered per request.
Check the deployed worker version and progressive delivery setting first.

| Timing | Interpretation |
|---|---|
| queue, recovery_wait | Wait before a worker lease or a retry |
| captions, download, video_download, transcription, audio_cues | Source acquisition, speech recognition and optional cue extraction |
| selection, scout, llm | Story selection and model calls |
| render, initial_render, rerender, integrity | Total render loop and the time spent on attempts and integrity checks |
| framing, export_size | Local layout and encode, then output size handling |
| storage, storage_budget, storage_transfer, publish_clip | Staging, bucket check, transfer with verification and progressive database publication |
| first_clip, processing | Time since submission to first delivery, and total worker processing time |

Timings overlap and some are nested. Do not sum them. The worker enters
“Saving clips” after the orchestrator returns. The elapsed timer includes
earlier stages, and uploads can start while other clips render. The remaining
time is a stage estimate. Inspect CPU throttling deltas and lease retries if
processing time grows without a corresponding change in media duration.

## December 15 rollout

| Change | Effect | Where |
|---|---|---|
| **Progressive clip delivery** (`PIPELINE_PROGRESSIVE_CLIPS=1`) | Each clip is staged to R2 and published to Postgres as soon as it renders. The status API returns `partial_clips` + `clips_ready`, and the dashboard already shows “Clip 1 of 3 ready — preview available”. First usable clip now appears at ~1/2–1/3 of total job time. | `backend/worker.py` (`on_clip`), `backend/services/dispatch.py` (`publish_clip`, settle-from-delivered) |
| **Queue-wait telemetry** | Each claim records a `queue` stage (or `recovery_wait`) in `step_times`, so admin/ETA can separate waiting from rendering. | `dispatch.claim_next` |
| **RunPod submission checkpointing** | One submission per audio/settings digest; duplicates refused under the same lease. | `dispatch.runpod_checkpoint` |
| **Download retry hardening** | Residential downloader retries 408/429/502/503/504 with `Retry-After`/backoff (3 attempts). Fewer dead jobs at the download stage. | `backend/utils/residential_downloader.py` |
| **Graceful worker drain** | `WORKER_DRAIN_TIMEOUT=65m` so a restart no longer kills a long render mid-flight. | `deploy/azure/docker-compose.yml` |
| **LOQ overflow worker** | Claims **free** jobs immediately and **premium** jobs once they have waited ≥60 s, on the 16-core homelab, guarded by memory/load/port checks and cgroup caps (`CPUQuota=400%`, `MemoryMax=6G`). Adds a parallel render slot only when the queue actually waits. | `backend/overflow.py`, `deploy/systemd/relativ-overflow.service`, live user unit on LOQ |

## Topology after the change

```
Azure (B2ms, API-only priority)          LOQ homelab (16 cores)
  backend      cpus 0.75                   free worker    (PIPELINE_ROLE=free)
  worker-premium cpus 1.8                  overflow       (free now, premium after 60s)
  bgutil, caddy                            residential downloader :8765 / :8766
                                           outreach agent
```

Queue: Postgres, one row per job, per-pool (`free` / `premium`), depth 40 each,
lease 90 s with a 12 s heartbeat, 2 attempts. Two workers now render in parallel
(three when overflow joins), and the first clip is visible before the job ends.

## Capacity / wait math

- Premium job (2–3 clips): ~15–25 min on Azure, ~5–10 min on LOQ
- Parallel slots: Azure premium 1 + LOQ free 1 + LOQ overflow 1 = **3**
- Expected throughput: **~6–10 jobs/hour** combined (was ~4–6)
- Perceived wait: first clip at ~1/2–1/3 of a job (was zero until completion)
- Burst buffer: 40 queued per pool; overflow starts eating premium waits after 60 s

## Next levers (in order)

1. **Resize Azure to B4ms** (4 vCPU / 16 GB, ~2× cost) if renders must stay on
   Azure. Removes burst-credit throttling and halves render time.
2. **Move the primary premium worker off Azure** (LOQ or JarvisLabs) and keep
   Azure API-only — best throttling fix, no code changes (same image,
   `PIPELINE_ROLE=premium`, RunPod transcription, residential URL over Tailscale).
3. **JarvisLabs burst** (₹10k ≈ 235 h on a 28-vCPU L4): 3 workers at ~₹2.8/job,
   ~15 jobs/hour during launch windows.
4. **RunPod pool 1 → 2–4** for transcription fan-out if transcription becomes the
   stage bottleneck again.
5. **Shortest-job-first admission** (1-clip jobs ahead of 3-clip jobs) if average
   wait still matters after the above.

## Verification checklist

- [x] `PIPELINE_PROGRESSIVE_CLIPS=1` on Azure backend + worker and LOQ free worker
- [x] Azure containers healthy on `relativ-backend:20261215e`
- [x] LOQ `relativ-free-worker` + `relativ-overflow` user units active
- [ ] Real job: first clip appears while status is still `processing`, final state
      `complete` with all requested clips (blocked on a QA login)
- [ ] `step_times` shows a `queue` stage for a job that waited
- [ ] Overflow claims a premium job after 60 s of waiting

## December 16 launch

Run one native render per LOQ job. A separate serial downloader can fetch the
next selected segment during caption transcription. Keep progressive delivery
enabled on both pools. A verified full audio file can reuse a matching SHA-256
transcript for one hour within its pool. Selection requests time out after 45 s
of network inactivity and the provider chain stops starting calls after 60 s.
An unavailable director falls back to checked transcript candidates.

Set OVERFLOW_PREMIUM_DELAY_SECONDS=0 only on a healthy LOQ with aligned
WhisperX, private R2 and the residential downloader available. Keep only one
overflow launcher under user systemd. Restore 60 for delayed claims.

## December 17 · Premium transfer delays

Check both the RunPod staging PUT and the Vault PUT. Slow, continuous writes
can exceed the HTTP inactivity timeout by many minutes. On Azure, set
`R2_UPLOAD_PREFERRED_IPV4` only after comparing temporary private PUTs to
the current R2 DNS answers. Files of at least 1 MiB use the preferred address
when DNS still returns it. Keep the original signed Host, TLS verification
and SNI. A slow first upload (below 256 KiB/s after ten seconds), network
error or transient response permits one replay to a different DNS answer.
Only the identical signed object is retried. Disable by clearing the setting
and recreating the premium workers with the Jarvis overlay and current scale.
Verify object size and delete the private test object after any probe.

Full audio transcription reuse still requires identical SHA-256, pool and
hourly TTL. YouTube tracking parameters no longer split a video’s cache.
Only the forced SSH renderer can overlap a bridge connection. Keep the
exclusive LOQ slot, free VRAM, utilization, load and memory checks. Queue
overflow still defers during downloads. Deploy backend/overflow.py before
backend/loq_gpu.py on LOQ. Each SSH request starts a fresh process.

## Fractional segment starts

Update both LOQ bridge scripts with `backend/services/loq_segments.py`.
For fractional starts, ffprobe checks the source rate and video start.
Matching nominal and average rates allow rounding the partial first frame
down at the source rate. Variable or unknown rates retain the usual seek.
If a requested start precedes the first video timestamp, seek after input
to keep leading audio. Test with `python -m pytest backend/tests/test_loq_slice_parallel.py`.

## December 22 · Framing preflight, ONNX VAD, retry caches, and OpenCV throughput

- **Silero VAD ONNX preference (`framing/s4_speech.py`):** Prefer `load_silero_vad(onnx=True)` before TorchScript/hub fallback so CPU torch images without `torch.jit.load` still use Silero cleanly while holding `_SILERO_LOCK`.
- **Preflight framing QA (`framing/preflight.py`, `framing/run.py`, `backend/pipeline/critic.py`, `backend/pipeline/renderer.py`):** Sample representative frames and validate `generate_qa_report` + sampled geometry/blank/twin-panel checks before full `render_video()`. Disable sampling with `FRAMING_PREFLIGHT_QA=0` or disable fail-fast aborts with `FRAMING_PREFLIGHT_FAIL_FAST=0` (final retry attempts always encode a full MP4).
- **Retry reuse (`framing/analysis_cache.py`, `backend/pipeline/render_reuse.py`):** Content-addressed per-workdir caches reuse normalization, shot boundaries, face tracks, speech attribution, verified pretrim segments, and synced/proofread captions across critic retries without changing outputs.
- **Framing composition throughput (`framing/s9_render.py`):** `warp_crop_affine` uses subpixel `INTER_LINEAR` by default (`FRAMING_HIGH_QUALITY_CUBIC=1` restores `INTER_CUBIC`), portrait/detail band-pass contrast runs at half luminance resolution (`_apply_bandpass_contrast`), and `_render_video_attempt` overlaps decode prefetch (`decode_q`) and FFmpeg stdin writes (`write_q`) with frame transforms.
- **Static-crop fast path in compose (`deploy/azure/docker-compose.yml`):** Azure CPU worker compose defaults `FRAMING_STATIC_CROP_FAST_PATH=1` while leaving code defaults unchanged for standalone unit tests (`test_static_spans.py`).
- **Concurrent clip rendering (`backend/pipeline/renderer.py`, `backend/pipeline/orchestrator.py`):** `render_all_clips` and `_run_stage_8_render` honor `PIPELINE_CLIP_PARALLELISM` (capped 1..3) while CPU-constrained Azure jobs keep `PIPELINE_CLIP_PARALLELISM=1` via `worker._render_env`.

### Requested clips and partial delivery

The director gets the Studio target (1–4) and a separate alternate budget
(default two). Keep the recovery call limited to missing primaries. Apply
bounds and deduplicate before promoting safe alternatives. Do not fabricate
clips to hit a count. A partial job settles against saved clips.

For partial jobs, compare requested and saved counts in Admin. Inspect the
stage and reason for each slot. A failed attempt can later be recovered by
a reserve, so use the saved count for the outcome. Diagnostics start with
the updated workers and contain only fixed codes. A translation retry must
preserve phrase timing and the selected language.

On LOQ an invalid direct Anthropic credential can be disabled by setting
ANTHROPIC_API_KEY to an empty value in a worker-only systemd drop-in after
verifying the existing OpenRouter account and Haiku model. Remove that
override after validating a replacement key. Restart only idle workers.
