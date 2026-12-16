# Framing QA and render reserves

## Offline checks

Use Python 3.12 with the backend dependencies, FFmpeg with libass, and ffprobe.
Supply pre-cut video files, optionally with a same-stem ASS file. Choose a fresh output directory.

```sh
python -m scripts.benchmark_framing --out /tmp/framing-run group.mp4 interview.mp4
python -m pytest tests/unit backend/tests/test_{face_clipping_and_backfill,backfill_integration,caption_layout,critic_framing,critic_integrity,layout_policy}.py
```

The benchmark runs normalization, tracking, layout, rendering, integrity checks and
deterministic retries. It skips paid review, selection, downloads, publishing and
billing. The summary records each attempt and only returns an output for accepted
clips. Keep local media and QA files outside version control. Compare the same
inputs with the same Python, OpenCV, FFmpeg encoder, preset, and machine load.
Inspect the actual MP4 at cuts and on close-ups. The clipping calculation changed,
so comparing percentages alone can overstate a gain.

For a speaker comparison only, use a separate environment and the upstream
Light-ASD checkout described in [the benchmark](../scripts/benchmark_light_asd.py).
Run `python -m scripts.benchmark_light_asd --light-asd /path/to/Light-ASD podcast.mp4`.
Do not ship the model weights with the application. Agreement requires labeled
speaker turns to interpret as accuracy.

## What QA measures

- Measure actual crop loss separately from the 5% safe margin. A source that
  already cuts a face cannot be repaired by expanding the crop.
- Group shots can retain the whole scene. Trim empty sides only when one window
  covers every tracked face with padding. Explicit fit always keeps the whole frame.
- The deterministic critic rejects unresolved clipping above 5% and duplicate
  panels. Use different layouts on retry. A safe fit can preserve a group without
  meeting a preferred subject size.
- `output_audit` in qa.json samples the encoded framing output near cuts and at
  intervals. The default `output_audit.max_samples` is 24, capped at 48. Zero
  disables sampling. Persistent near-identical face crops across panels trigger
  correction. Edge detections, small subjects, low coverage, frequent switches
  and possible caption collisions are review signals. A review can be accepted.
  Caption overlap uses decoded face boxes and ASS layout bounds, not OCR.
  A missing detector or unreadable output is not a clean audit. Downstream
  HyperFrames overlays are outside this framing-stage audit.
- Untimed captions can split at layout transitions. Animated cues retain their
  timing and share a position across the transition. Verify fonts on the target
  host, especially for Urdu and Devanagari.

## Reserve controls

The YouTube pipeline uses a single ranked batch. A failed render can consume
additional checked candidates while keeping the missing slot and using a fresh
render index. The defaults are `RENDER_BACKFILL_ENABLED=true`,
`RENDER_BACKFILL_RESERVES=2` (maximum 3 across the batch),
`RENDER_MAX_BACKFILLS_PER_SLOT=2`, `RENDER_BACKFILL_TIMEOUT_SECONDS=300`
from the first replacement, and `RENDER_BATCH_TIMEOUT_SECONDS=1200` overall.
The deadline stops accepting late results. An already running native encode may
finish in its worker. If no eligible candidate remains, return fewer clips and
settle on delivered count. Never increase the credit reservation for retries.

Before any future rollout, verify the API, queue workers and remote renderers
use matching revisions of the critic and framing modules. A frontend deploy
does not update those hosts.
