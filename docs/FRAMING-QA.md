# Framing QA and render reserves

## Checking render speed

Tracking collects up to 16 MiB of layout thumbnails per clip. Context and inset
analysis use different interpolation, so keep their samples separate. A cache
hit on face tracks, a missing sample or an exhausted budget falls back to the
original decoder. Only frames unused by both analysis steps skip BGR conversion.
The final render still processes every frame.

Compare repeated fresh jobs on the same host, source range, captions and encoder.
Record median wall time separately from render time and check the export SHA-256
against the control. Include clip preparation and QA in the wall time and state
which upstream stages were already cached.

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

## Reaction layouts and close-ups

Auto mode separates a persistent lower reaction inset from two or three
hosts. New edits set scene.host_strip to arrange hosts side by side with
a central caption band. The stage keeps its full height and can crop sides
around the union of detected performers up to 1.65× enlargement. Review
embedded graphics at the edges. Older documents keep their vertical rows.
Reacquisition in the same seat can reuse a panel. Ambiguous boundaries, poor coverage, insufficient resolution or unsafe
crops keep the full scene. Check the inset and host rows independently for
clipping, duplicate people, captions over graphics, and source-edge cuts.

To compare a reported server export, retrieve the original job and its clip
boundaries, input rendition, subtitle file, layout settings and worker revision.
Use the archived export as the baseline. Run the candidate in an isolated
server directory with the same inputs. Local benchmark exports cannot establish
what a worker delivered.

For ordinary three-person groups, require 0.6 seconds of confident speech in
0.8 seconds plus stronger mouth motion than the other visible tracks. Hold a
confirmed speaker for two seconds while visible. Use three equal rows when
uncertain. Check changes at cuts and after the featured person disappears.

Crop planning targets up to 2× enlargement where possible. Source bounds and
panel separation take priority. A 720p source filling a 1920px portrait still
requires at least 2.67× enlargement. Bicubic crops over 1.5× (1.05× for reaction strips) receive a bounded
luminance adjustment of at most four levels. This cannot restore lost detail.
Decoded checks record soft or oversized faces, flat panels, scale over 2.5×
and disagreements between featured panels and speech labels. These are review
signals, not independent identification of the person speaking.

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

## Speaker and retry checks

A conversation retry needs two distinct speakers visible together for at
least 30% of the sample when those signals are available. If a portrait
already failed clipping and a stack is impossible, use fit. Keep the crop
height floor for context panels and raise it as needed for source resolution.

## Reserve controls

Use the validated count to top up explicit requests before rendering.
Primary clips can prefetch their own downloads. A replacement fetches its
own segment, reuses the batch GPU lease and keeps the original rank. The
caller that acquires the lease closes it.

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
