# RelatiV — Durable job queue (launch-critical)

> Status: implemented in `backend/utils/task_queue.py`.
> Scope: makes the API process disposable for **accepted but not yet started**
> jobs. It is intentionally a single-writer design. Read the conflict section
> before running more than one API process.

---

## What changed

Before: accepted jobs lived only in an `asyncio.PriorityQueue` inside the API
process. A restart (deploy, crash, OOM, laptop sleep) lost every waiting job and
the request had already reserved credits.

Now every job carries a rebuildable spec in Postgres:

| Column | Purpose |
|---|---|
| `tasks.job_kind` | `youtube` or `local` |
| `tasks.job_payload` | JSON kwargs needed to rebuild the coroutine |
| `tasks.attempts` | how many times a worker actually started it |
| `tasks.heartbeat_at` | last proof the owning worker was alive |

On boot:

1. `reconcile_stale_tasks()` fails `processing` rows (they may have rendered
   half a video) and refunds their unused credits.
2. `fcfs_queue.start()` starts the workers.
3. `recover_queued_tasks()` rebuilds every `queued` row whose `job_kind` has a
   registered handler and re-enqueues it in original `created_at` order.

## Behavior matrix

| Crash point | Result after restart |
|---|---|
| Before the request returned | Nothing was accepted; no charge. |
| Row created, worker not started | **Resumed automatically.** |
| Worker started, pipeline running | Marked `failed`, reservation refunded. A half-rendered job is not retried because rendering and LLM calls are not idempotent. |
| Pipeline finished, status write lost | The orphan sweep sees clip rows and marks the task `complete` instead of refunding it. |
| Job is queued but no worker exists | The maintenance tick re-enqueues it within about a minute. |

### Double-run guards

- A task id is claimed in memory **before** its spec is committed, so the
  recovery tick cannot enqueue the same job while `enqueue()` is mid-write.
- Recovery skips a task whose in-memory status is `complete`/`failed`, or that
  already has `clips` rows. A lost final status write can never trigger a
  second render.
- A worker exception fails the row and refunds any unsettled reservation, so a
  handler that dies before the pipeline starts cannot keep a user's credits.
- `queued` rows that exhaust two attempts are failed and refunded instead of
  sitting in the queue forever.

## Admission control

`POST /api/v1/process/youtube` and `/api/v1/process/local` return
**503 `QUEUE_FULL`** (no credits taken) when the global waiting count reaches
`PIPELINE_MAX_QUEUE_DEPTH`. This is the difference between "slower than usual"
and "the box dies under a launch spike."

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `PIPELINE_MAX_CONCURRENT` | `2` | Simultaneous pipelines. Set `1` on an 8 GiB CPU-only EC2 box; keep `2` only on the RTX homelab. |
| `PIPELINE_MAX_QUEUE_DEPTH` | `40` | Waiting-job cap before 503. |
| `PIPELINE_ORPHAN_TIMEOUT` | `900` | Seconds without a heartbeat before a `processing` row is considered dead. |

## Observability

`GET /health` now includes:

```json
"queue": {
  "running": 1,
  "waiting": 3,
  "max_concurrent": 2,
  "max_depth": 40,
  "oldest_waiting_seconds": 412.8,
  "started": true
}
```

Alert on `waiting > 10` for 10 minutes, or `oldest_waiting_seconds > 1800`.

Log lines to grep: `[FCFSQueue]`, `[QueueRecovery]`, `[QueueReconcile]`.

---

## The conflict you must not ignore

**This queue is safe for exactly one API process.** Workers keep the priority
order in memory and only *mirror* claims to Postgres. If you run two API
replicas behind a load balancer:

- both processes call `recover_queued_tasks()` at boot and can enqueue the same
  row twice;
- two processes can run the same job at the same time;
- `max_concurrent` becomes per-process, so the GPU/CPU limit is silently
  multiplied.

The AWS launch runbook deliberately uses **one EC2 box with one backend
container**, which matches the design. Do not add a second replica or an
autoscaler until the claim step moves into Postgres.

### What the real multi-worker version needs

1. Workers claim rows with
   `UPDATE tasks SET status='processing', attempts=attempts+1, heartbeat_at=now()
    WHERE task_id = (SELECT task_id FROM tasks WHERE status='queued'
                     ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING task_id;`
2. Workers poll that claim instead of an in-memory queue.
3. A lease (`lease_expires_at`) reclaims rows when a worker dies.
4. Handlers already exist (`backend/pipeline/job_handlers.py`), so the payload
   format does not need to change — only the dispatcher does.

That is the correct next step for RunPod overflow workers. It is **not** a
tonight change: it changes ordering, fairness, and the retry story, and it needs
a real Postgres in the test loop.

---

## Launch checklist (post-change)

```bash
# 1. Static check
python -m py_compile backend/utils/task_queue.py backend/pipeline/job_handlers.py

# 2. Queue + store tests
.venv_edit/bin/python -m pytest \
  backend/tests/test_durable_queue.py \
  backend/tests/test_fcfs_queue.py \
  backend/tests/test_task_store.py -q

# 3. Prove recovery on the deployed box (safe: use a tiny public video)
#    a. submit a job while PIPELINE_MAX_CONCURRENT=0 is NOT possible; instead
#       submit N+1 jobs so one is queued.
#    b. docker compose restart backend
#    c. GET /health shows waiting > 0, then the queued job runs.
#    d. GET /status/<task_id> reaches complete without a second credit charge.
```

Do not launch with `PIPELINE_MAX_CONCURRENT=2` on a 2 vCPU EC2 instance.
Two concurrent ffmpeg + Chromium pipelines on 8 GiB is the most likely cause of
an OOM kill during launch week.
