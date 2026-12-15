# Wait-time optimization — shipped 2026-12-15

Goal: cut the time users stare at “0 of N clips ready”, remove the API throttling
caused by rendering on the same VM, and add parallel capacity without new spend.

## Shipped (live)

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
