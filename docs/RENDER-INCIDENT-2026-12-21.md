# Render incident — 21 December 2026

**Severity:** customer-visible failure on a new paid subscription.
**Job:** `d0d5c797-065d-4d43-8656-837cc8fef18c`
**Source:** Tharun Speaks, `fnB0VncUwy0` (“7 BRUTAL Steps to Fix Your Life Before 2027”, 9:05)
**Account:** `creator_go`, 20,400 credits after refund.
**Status:** fixed and verified in production on 21 December 2026.

## What the customer saw

The Home intake showed **“Video rendering failed. Please retry or upload the source.”** after roughly 14 minutes. The 600-credit reservation was refunded automatically at 09:05:41.

## Timeline

| Attempt | Time (UTC) | Result |
|---|---|---|
| `57e93dc0` | 06:03:29 → 06:03:46 | Failed in 17s: YouTube requires sign-in |
| `5dc15a66` | 07:20:05 → 07:35:55 | Failed after 15m50s: audio bridge hit the 900s timeout |
| `d0d5c797` | 08:51:11 → 09:05:40 | Failed after 14m29s: render timeout / zero playable clips |

## Exact failure

```
task=d0d5c797... render failed: RuntimeError:
Rendering produced zero playable clips
(clip 1=Render timeout for clip 1,
 clip 2=download_unavailable,
 clip 3=download_unavailable)
```

| Stage | Time |
|---|---|
| audio bridge | 49s |
| audio download | 307s |
| transcription | 49s |
| selection / LLM | 48s / 24s |
| video LOQ prepare / slice | 453s / 452s |
| segments 1 / 2 / 3 | 157s / 188s / 204s |
| render | 564s |
| total processing | 866s |

Resource snapshot:

```
children_cpu_s=557.74
host_load_1m=7.12
cgroup_nr_throttled=23404
cgroup_throttled_usec=1,991,665,370   # ~1,992s throttled
```

## Root causes

1. **GPU routing was effectively off for regular traffic.** `RUNPOD_RENDER_ENABLED=1` was set, but `RUNPOD_RENDER_PERCENT=0` and only one canary task ID was eligible. Every normal premium job fell through to the Azure CPU renderer.
2. **The RunPod wrapper silently fell back to local CPU.** `runpod_render.renderer_for()` caught every remote exception and called the local renderer, so a GPU failure became a 9-minute CPU render instead of a clear error.
3. **The Azure worker had too little CPU for rendering.** The container was limited to 1 CPU on a 2-vCPU `Standard_B2ms`. It was throttled 23,404 times and ~1,992 seconds during one job. The 120s pretrim and the fallback render both timed out.
4. **Two of three source segments never arrived.** `clip 2=download_unavailable`, `clip 3=download_unavailable`; only clip 1 had media to render. This is the LOQ/YouTube media path, not the renderer.
5. **The first attempts hit YouTube auth/media failures.** The 06:03 attempt failed with “YouTube requires sign-in”; the 07:20 attempt waited the full 900s LOQ timeout. The cookie-jar and retry fixes on `fix/go-audio-1221` address this class of failure.

The RunPod endpoint error for `v8j34yzjalwxzj` is **not** this incident. Production uses `a801z91o5d0ulz`; the failing endpoint is not referenced by the workers and had idle/ready workers with no jobs.

## Fix

### A. Strict GPU routing

- `RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=0` is the default.
- A selected job whose GPU render fails now raises `GPU_RENDER_UNAVAILABLE`; it does not call the local renderer.
- The final zero-clip error surfaces `GPU_RENDER_UNAVAILABLE` so the customer sees a retryable GPU message, not a generic render failure.
- `RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=1` is an emergency rollback only.

### B. Fit the GPU child limit

The RunPod handler kills its child at 240s. The canary proved a 44s, 3840×1920 clip at 191.9s; an 88s clip would likely exceed 240s.

- `RUNPOD_RENDER_MAX_WIDTH=1920` creates a 1920-wide working copy before upload. The final output is 1080×1920, so the crop still has enough pixels; decode and tracking work drop roughly 4×.
- The working copy is temporary, deleted after the upload/render.
- This keeps the endpoint execution timeout and child limit unchanged.

### C. Capacity and failure behavior

- Raise the worker CPU quota from 1.0 to 1.5 on the B2ms while GPU rendering is being rolled out; CPU now handles download, transcription, downscale and orchestration only.
- The strict wrapper converts a GPU failure into a fast, refunded failure instead of a 14-minute CPU attempt.
- LOQ media/cookie fixes from `fix/go-audio-1221` remain in the image.

## Rollout

1. Intended clean build `relativ-backend:strict-9e799c4c` from `fix/strict-gpu-routing`.
   The clean build was blocked by Azure disk pressure (99% full), so the
   production rollout used a committed hotfix image based on `go-97731d53`
   with the four changed runtime files:
   `relativ-backend:strict-hotfix-1cb9cc05`.
2. Back up `deploy/azure/.env`.
3. Set:
   ```
   BACKEND_IMAGE=relativ-backend:strict-hotfix-1cb9cc05
   RUNPOD_RENDER_ENABLED=1
   RUNPOD_RENDER_PERCENT=100
   RUNPOD_RENDER_TASK_IDS=
   RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=0
   RUNPOD_RENDER_MAX_WIDTH=1920
   RUNPOD_RENDER_TIMEOUT=900
   WORKER_CPU_LIMIT=1.5
   ```
4. Recreate both `worker-premium` replicas after draining active jobs.
5. Verify env, image, RunPod health and a test render.
6. Watch the next premium job for `Rendering on RunPod` and no local `[Renderer]` FFmpeg command.

## Production verification — 21 December 2026

- Image: `relativ-backend:strict-hotfix-1cb9cc05` on both premium workers.
- Env: `RUNPOD_RENDER_ENABLED=1`, `RUNPOD_RENDER_PERCENT=100`, task list empty,
  `ALLOW_LOCAL_FALLBACK=0`, `MAX_WIDTH=1920`, worker CPU 1.5.
- RunPod endpoint `a801z91o5d0ulz`: workers ready; render jobs completed.
- Test job `c0b04cd6-7bcc-4c54-8950-4bc2bfce2dc4` (Tharun Speaks source,
  2 clips): **complete 2/2**. Delivered a 49.7s clip and the **88.0s** clip
  that previously timed out. Both were rendered on RunPod; the 88s clip is the
  case the 240s child limit was expected to break.
- Worker log confirmed `[runpod] ... render transport: runpod` and
  `RunPod working copy 3840x -> 1920px`.
- RunPod execution per clip: ~45–53s after the working-copy downscale.
- Both clips have `storage_key` and thumbnail objects in R2; `storage_url`
  is intentionally null in the current Clip Vault schema.
- No local `[Renderer]` final-render FFmpeg command appeared; the only local
  FFmpeg work was the 1920-wide working copy.
- A concurrent real customer job (`d6d74600`) also routed to RunPod and
  completed.

**Note:** the hotfix image is a local committed image, not a clean Dockerfile
build. Rebuild and pin a clean image as soon as Azure disk headroom is restored;
do not rely on `docker commit` for the next release.

## Rollback

```
BACKEND_IMAGE=relativ-backend:go-97731d53
RUNPOD_RENDER_PERCENT=0
RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=1
```

Recreate both workers. This restores the previous canary-only routing and explicit local fallback.

## Guardrails

- Alert if a premium YouTube job logs `using local renderer` or a local `[Renderer]` FFmpeg command while `RUNPOD_RENDER_PERCENT=100`.
- Alert if `GPU_RENDER_UNAVAILABLE` occurs more than once in 15 minutes.
- Alert if RunPod endpoint `a801z91o5d0ulz` has `ready=0` or `unhealthy>0`.
- Alert if worker cgroup throttling exceeds 60s in one job.
- Keep the 600-credit refund path and verify every failed job settles.
- Never claim a job is rendering on GPU without checking the worker log.

## Verification checklist

- [ ] New image contains `GPU_RENDER_UNAVAILABLE` and `RUNPOD_RENDER_MAX_WIDTH`.
- [ ] Both workers show `RUNPOD_RENDER_PERCENT=100`, `ALLOW_LOCAL_FALLBACK=0`.
- [ ] A test job logs `[runpod] ... render transport: runpod` and `Rendering on RunPod`.
- [ ] No local FFmpeg render command appears for that job.
- [ ] Render completes under the 240s child limit.
- [ ] Output decodes and the clip count matches.
- [ ] Failure path returns `GPU_RENDER_UNAVAILABLE` and refunds.
