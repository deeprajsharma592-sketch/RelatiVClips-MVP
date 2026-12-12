# RelatiV — cloud deployment & render plan

Decision record for launch week. Read with `docs/AWS-LAUNCH-WEEK.md` (the box
runbook) and `docs/DURABLE-QUEUE.md` (the queue contract).

---

## What the render actually needs

This matters before buying GPU capacity:

| Stage | Hardware | Notes |
|---|---|---|
| yt-dlp download / captions | CPU + network | bandwidth-bound |
| faster-whisper (local) | GPU if CUDA, else CPU | already offloaded to RunPod serverless when configured |
| Face detection (YOLO) | GPU helps, CPU works | small model; not the long pole |
| ffmpeg | **CPU** (`libx264`) | the dominant render cost |
| HyperFrames / Chromium | **CPU** (software rendering in Docker) | second dominant cost |
| Credit/DB bookkeeping | CPU | negligible |

The production image installs **CPU PyTorch** and renders with `libx264`.
A GPU worker would speed Whisper and face detection, not the actual H.264
encode. **A fast CPU worker is the correct "cloud rendering" target.** GPU is
only worth it if face detection or local Whisper becomes the bottleneck.

---

## Cloud decision

| Option | Best role | Why |
|---|---|---|
| **AWS** | Primary: API, queue dispatcher, render workers, snapshots | deploy kit exists, credits, one IAM/VPC/storage story |
| **RunPod** | Serverless Whisper today; optional GPU worker later | already integrated for transcription, per-second billing |
| **Azure ($100)** | **Park it** — staging, DR snapshot, or a later second worker | no integration, no free GPU, $100 buys little GPU time, and a second provider doubles secrets/registry/monitoring |

**Do not run production on two clouds for launch.** The queue is single-writer;
adding a second provider is an operational cost with no capacity benefit until
the claim layer exists. Azure credits are a provider credit, not a per-user
trial — use them later for a staging environment or a cold DR copy, not for
surge.

**Surge answer: AWS Spot render workers**, not Azure. Same image, same R2
bucket, same Postgres claim. One provider, one bill, one set of secrets.

---

## Target architecture

```
Vercel frontend
   │
Cloudflare DNS
   │
AWS EC2  api box  (Caddy + FastAPI + queue dispatcher)
   ├── Supabase Postgres  (users, credits, tasks, job specs)
   ├── Cloudflare R2      (source media, rendered clips, thumbnails)
   ├── RunPod serverless  (Whisper when no captions)
   └── Render workers     (same container, WORKER_MODE=1)
          ├── launch:  one service on the api box
          └── surge:   AWS Spot c7i/m7i workers, 1–N, hard-capped
```

The API never renders in the target state. It only accepts jobs, writes the
durable spec, and reports status. Workers claim jobs from Postgres, run the
pipeline, heartbeat, and write results to R2.

---

## Phases and acceptance gates

### Phase 0 — launch box (today, no new code)

One EC2 instance runs API + renderer with `PIPELINE_MAX_CONCURRENT=1`.

- Instance: `m7i-flex.large` (8 GiB) minimum, `xlarge` (16 GiB) recommended.
- 100 GiB gp3, Elastic IP, snapshots on, `restart: unless-stopped`.
- Supabase Postgres/Auth, R2 clips, Caddy TLS, `.env.server` complete.
- **Gate:** a real YouTube job completes end to end; `docker compose restart
  backend` while a second job is queued; the queued job resumes and is charged
  exactly once. YouTube downloads work from the new IP.

This is the only path that can ship immediately. It is recoverable, not
highly available.

### Phase 1 — split API and worker (1–2 days)

Build the missing claim layer:

1. `tasks.claimed_by`, `tasks.lease_expires_at` (additive columns).
2. Worker claim:
   ```sql
   UPDATE tasks SET status='processing', claimed_by=:worker,
          lease_expires_at=now()+interval '15 minutes', attempts=attempts+1
   WHERE task_id = (
     SELECT task_id FROM tasks
     WHERE status='queued' AND job_payload IS NOT NULL
     ORDER BY created_at
     FOR UPDATE SKIP LOCKED LIMIT 1
   ) RETURNING task_id, job_kind, job_payload;
   ```
3. `backend/worker.py`: loop claim → `job_handlers` → heartbeat every 30s →
   complete/fail. Lease expiry returns the row to `queued` (bounded attempts).
4. Compose: `backend` (API, no pipeline) and `worker` (same image,
   `WORKER_MODE=1`, `PIPELINE_MAX_CONCURRENT=1`).
5. R2 is the only shared filesystem; local temp is per worker and cleaned.

- **Gate:** killing the worker mid-render returns the job to the queue after
  the lease and it runs on restart; API restart does not interrupt a render;
  no duplicate clip rows.

### Phase 2 — Spot surge (2–3 days)

- Bake the worker image into an AMI or pull from a registry.
- A small controller on the API box (cron, every 60s):
  - if `oldest_queued_age > 10 min` and workers < `MAX_WORKERS` → launch one
    Spot `c7i.xlarge` with user-data that starts the worker;
  - if queue empty for 15 min → terminate the worker (drain first).
- Hard caps: `MAX_WORKERS` (start at 2), max runtime per instance, AWS Budgets
  alarm, Spot interruption handling (worker finishes or requeues).
- **Gate:** 10 simultaneous jobs drain with no manual action; cost per day is
  inside the budget; a Spot interruption requeues rather than loses a job.

### Phase 3 — GPU only if measured

Only if face detection or local Whisper dominates wall time:

- RunPod GPU worker (same claim protocol + R2), or AWS `g4dn`/`g5` Spot.
- Requires CUDA torch + model weights in the image; ffmpeg stays CPU.
- Do this after Phase 2 data, not before.

---

## Cost sketch (verify in console)

| Item | Approx | Paid from |
|---|---|---|
| `m7i-flex.large` API box | ~$70/mo | AWS credits |
| 100 GiB gp3 + IPv4 | ~$12/mo | AWS credits |
| Spot `c7i.xlarge` worker | ~$0.10–0.15/hr → ~$0.03–0.05/job | AWS credits |
| RunPod serverless Whisper | ~$0.003–0.01/video | $14 credits (~1,000+ videos) |
| R2 | free to 10 GB, then ~$0.015/GB | card |
| Supabase | free tier for launch, Pro $25/mo later | card |
| Azure $100 | park | Azure credits |

The EC2 box bills whether or not a job runs. Spot workers bill only during
surge. That is why the split matters more than the provider choice.

---

## "Full proof" — what this does and does not buy

- **Recoverable:** durable queue, refunds, restart-safe jobs, snapshots. A
  crashed box loses time, not accepted work.
- **Not highly available:** one API box is still a single point of failure.
  True HA needs two API instances behind a load balancer, which requires the
  Phase 1 claim layer first.
- **Biggest launch risk is YouTube IP reputation**, not servers. Test a real
  download from the AWS IP before opening signups; keep the residential
  downloader as the fallback path.
- **Surge is bounded by spend**, not by cloud availability. Set `MAX_WORKERS`
  and a budget alarm before enabling autoscaling.

---

## What to do this week

1. Phase 0 deploy + recovery drill (today).
2. Phase 1 claim layer + worker split (next 1–2 days).
3. Phase 2 Spot surge with a hard cap (before inviting more than ~20 users).
4. Leave Azure credits untouched until there is a second environment to fund.
