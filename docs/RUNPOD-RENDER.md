# Premium YouTube serverless pilot

Both features default off. No endpoint is provisioned by deploying the code.
Azure keeps selection, critic, credit settlement, progress and final publication.
The worker submits eligible segments after selection and download. Uploads,
library media, preframed clips and free jobs use the existing paths.

## Render image and endpoint

Build from the repository root with
`docker build --platform linux/amd64 -f deploy/runpod/Dockerfile -t relativ-render:pilot .`.
Publish to the private GHCR package `ghcr.io/deeprajsharma592-sketch/relativ-render`.
Keep package visibility private and independent of the public source repository.
Use a classic GitHub token with write:packages for publishing and a separate
read:packages-only token for RunPod. Verify package visibility through the
authenticated GitHub Packages API and confirm anonymous pulls fail. Pin the
registry digest on RunPod. Verify the image contents before upload. Do not mount Azure secrets.
Set only RENDER_R2_HOST to the exact private R2 endpoint hostname on RunPod.
NVIDIA video support is required for NVENC. OpenCV in this image runs on CPU.

Create a separate authenticated Serverless endpoint with an L4, zero active,
two maximum, concurrency one, 30 seconds idle and 300 seconds execution timeout.
Check current rates and authorize a spending ceiling before any GPU jobs.
Enable FlashBoot if available. Keep the existing WhisperX endpoint intact.

Use a private R2 bucket without public domains. Set a one-day lifecycle rule
for render-stage/ to remove leftovers after crashes or late writes. The worker
deletes both temporary objects on exit. Signed links are scoped to individual
objects and operations and expire within ten minutes. Never log request bodies.
R2_PUBLIC_URL must be empty. Azure requires RUNPOD_API_KEY, existing R2 credentials,
RENDER_R2_HOST and RUNPOD_RENDER_ENDPOINT_ID. Set RUNPOD_RENDER_ENABLED=1
only for the canary. At the default RUNPOD_RENDER_PERCENT=0 only exact task
IDs in RUNPOD_RENDER_TASK_IDS (comma-separated, no spaces) are eligible.
Start with authorized test tasks. Clear the list and set the percentage to
10, 50 and then 100 only after reviewing each cohort. SHA-256 of the durable
task ID assigns all clips in one job to the same cohort. Setting the enable
flag to 0 overrides both controls. Nonselected jobs use local rendering when
the overlay disables Jarvis rendering.

### Strict GPU routing

Production renders premium YouTube clips on the GPU endpoint, not on Azure
CPU. The supported steady state is:

```
RUNPOD_RENDER_ENABLED=1
RUNPOD_RENDER_PERCENT=100
RUNPOD_RENDER_TASK_IDS=
RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=0
RUNPOD_RENDER_MAX_WIDTH=1920
RUNPOD_RENDER_TIMEOUT=900
```

A selected job that cannot reach the GPU endpoint falls back once to the
authenticated LOQ GPU (`JL_FALLBACK_RENDER_HOST=relativ-gpu-fallback`,
`JL_POOL_LOQ=1`) when the Jarvis overlay is active. The fallback stays
GPU-only; if both transports fail the clip fails with
`GPU_RENDER_UNAVAILABLE`, its slot can be backfilled, and the reservation is
refunded. It does **not** fall back to the local Azure renderer.
`RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=1` is an emergency-only escape hatch for a
deliberate rollback; leave it unset in normal operation. Library media and
preframed clips remain on their existing local path because the GPU image does
not accept them.

The handler reports renderer exceptions as `{"error": ...}` on a COMPLETED
job. Keep that sanitized detail in the worker log with its job ID; a missing
`sha256` must not collapse into an unexplained transport failure. There is no
automatic second RunPod submission within a render call. Worker crashes can
still cause resubmission. Review provider job IDs before retrying manually.

## Status recovery

For both WhisperX and video rendering, retry a failed status GET on the same
job ID for transport errors or HTTP 408, 429, 500, 502, 503 and 504. Wait 1,
2, 4, 8 and 16 seconds between attempts. A numeric Retry-After can extend
the delay within the original deadline. Successful reads reset the retry count.
Never repeat the paid submission to recover a status read. Keep the private
audio staged until polling finishes. The supervisor reports Recovering
transcription if a retry is underway during a heartbeat. Authentication
errors and terminal provider states stop polling immediately.

## WhisperX

Production uses RunPod WhisperX. The JarvisLabs setup below is a proposed
deployment and requires an adapter, a restricted SSH alias and a compatible
remote handler. Setting a flag alone does not provide transcription failover.

Use the existing controller and limits in JARVIS-RENDER.md. Preserve its
retirement timer. Use a separate pinned SSH alias relativ-whisper with a
dedicated key restricted on the VM to the following forced command.

```
restrict,command="/srv/relativ/whisper-venv/bin/python /srv/relativ/app/deploy/jarvis/whisper.py" ssh-ed25519 <public-key>
```

Install a CUDA WhisperX environment supporting DiarizationPipeline(token=...).
Precache Large-v3, alignment and licensed diarization weights on persistent
storage. Provide HF_TOKEN only to the forced command via VM secret management
when diarization is enabled. Use the existing RUNPOD_WHISPERX_DIARIZATION
setting. Enable JL_WHISPER_ENABLED=1 only on premium workers with the controller
mounts and RUNPOD_WHISPERX_ENDPOINT_ID configured. Cache hits and checkpointed
RunPod jobs take precedence. The VM lease begins when audio is ready and ends
when transcription returns. A failed lease, SSH or invalid result falls back
to RunPod WhisperX. The controller's 45-second idle rule remains unchanged.

## Canary and rollback

Apply deploy/runpod/compose.yml last after deploy/azure/docker-compose.yml
and the existing deploy/jarvis/compose.yml overlay for Whisper. Supply flags
via Compose environment interpolation. This disables Jarvis rendering even
when serverless rendering is off. Drain workers before recreating them.
Check resolved settings without printing credentials. Start with one isolated
worker and authorized fixtures. Compare one, two and four clips, cold and warm,
audio offsets, speaker labels, queue time, billed seconds, delivered counts,
R2 cleanup and local fallback. Confirm actual NVENC with a hardware encode.
Do not promote without measuring full-job costs and checking the provider bill.

Disable both flags and drain to return to local rendering and RunPod WhisperX.
Remove the pilot overlay only if restoring the prior Jarvis rendering overlay
within the authorized pilot period. Never extend the controller deadline.

## Static crop experiment

Set `FRAMING_STATIC_CROP_FAST_PATH=1` on an isolated render process to try
the FFmpeg graph for fixed portrait crops and full-frame blur sections.
Leave it unset for the reference run. Keep the same normalized input, plan,
encoder, caption file, opening effect and thread count for both runs. Check
`render_video` for the `ffmpeg_static_crop` marker. A moving or unsupported
plan should retain the original framing path. Pure blur clips already have
their own optimization.

The graph uses CPU filters with the configured encoder. Compare portrait
detail, background shading, face margins and caption placement against the
reference, especially near cuts. Check decoded frame counts and audio and
video timestamps at fractional frame rates. Keep this disabled until visual
review and an isolated RunPod benchmark pass. To roll back, unset only the
experiment flag and replace the test worker. Preserve premium GPU routing.

For moving shots, benchmark `JL_OPENCV_THREADS=2` and `4` separately in the
renderer container. Record CPU quota, throttling and simultaneous jobs before
choosing a setting. This variable controls OpenCV, independently of the
number of serverless workers. A local timing improvement does not establish
an improvement on a shared RunPod host.

The renderer returns `framing_qa.render_metrics` with the final framing
encoder, path, and elapsed milliseconds for normalization, tracking,
composition and audit. Azure logs these fields when unpacking the response.
These stages are contained in `render_ms` and exclude queue and transport.
Older render images can omit the metrics.
