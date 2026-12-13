# RelatiV — production remediation & latency plan

Status: execution plan · 2026-12-13
Scope: core clipper, paid plans, marketplace, publishing, operations, legal.
Rule: no production traffic change without a tagged release, a feature flag, a canary, and a rollback.

---

## 0. Operating rules (non-negotiable)

1. **One change per deploy.** Queue, render, payment, and UI changes never ship together.
2. **Every risky change is behind a flag.** Default off in production; turn on per cohort.
3. **Canary 5% → 25% → 100%.** Roll back automatically on error rate, p95 latency, or refund rate.
4. **No dirty deploy.** Production runs one tagged commit and one image digest. Never `git pull` a dirty checkout.
5. **Measure before optimizing.** A stage gets a timer before it gets a rewrite.
6. **No second API replica until Postgres claims and leases pass.** The current queue is single-writer.
7. **No paid feature before a real end-to-end test.** “Works locally” is not a payment test.
8. **Every external call has a timeout, a retry budget, and a circuit breaker.**
9. **Every accepted job ends in exactly one terminal state:** complete, failed, cancelled, or expired. Never silent.
10. **Capacity headroom ≥ 30%.** No launch at 90% CPU, RAM, disk, or queue.

---

## 1. Phase 0 — stop the bleeding (0–48 h)

### 1.1 Money paths

- [ ] Add `CHECKOUT_ENABLED=false` (backend + frontend). The plans page and dashboard upgrade modal must both respect it.
- [ ] Hide marketplace and social-publishing CTAs unless `MARKETPLACE_ENABLED` / `PUBLISHING_ENABLED` are explicitly on.
- [ ] Add a beta banner: “Capped beta · payments off · marketplace off.”
- [ ] Fix the dashboard upgrade modal: it currently defaults to **yearly** prices but sends the **monthly** Polar link. Either remove the yearly toggle or add real annual product IDs.
- [ ] Do not re-enable checkout until Workstream D passes.

### 1.2 Release integrity

- [ ] Commit the RunPod fix in `backend/services/transcription.py` (`audio_base64`, `detected_language`).
- [ ] Commit `backend/Dockerfile` (`git` dependency) and review the `deploy/azure/docker-compose.yml` transcription default.
- [ ] Tag `v0.2.0-beta.1`, build one image, record the digest.
- [ ] Reconcile the server checkout (`0b2cbf6`, dirty) to the tag. Do not merge blind; diff the local server edits first.
- [ ] Rollback image and previous tag recorded.

### 1.3 Observability and backups

- [ ] External monitor on `/ready` (keyword `ready`) and `/health` (`db_available:true`); alert to email/Telegram.
- [ ] Nightly `pg_dump` to R2; restic for `outputs/`, `.env`, systemd units.
- [ ] Run one restore drill into an isolated DB.
- [ ] Add a synthetic logged-in check (auth → status → download ticket).
- [ ] Add a status page (public or Access-gated).

### 1.4 Baseline

- [ ] Add the `job_events` time ledger (Workstream C) and record 20 real jobs before changing any stage.
- [ ] Record current p50/p95/p99 for queue wait, download, transcript, selection, render, upload, first clip, all clips.
- [ ] Record current failure/refund rate and peak RAM/disk.

### 1.5 Explicit production env

Set, do not rely on defaults:

- `ADMIN_EMAILS`, `ADMIN_EMAIL_OVERRIDES`
- `CORS_ORIGINS`, `CORS_ORIGIN_REGEX=^$`
- `POLAR_WEBHOOK_SECRET`, `POLAR_GO/PRO/MAX_PRODUCT_ID` (when checkout is enabled)
- `RESEND_API_KEY` or `SMTP_HOST`
- `RUNPOD_API_KEY`, `RUNPOD_WHISPER_ENDPOINT_ID` (only if RunPod is used)
- `APP_ENV=production`, `COOKIE_SECURE=true`, `JWT_SECRET`, `IP_SALT`

**Phase 0 exit:** checkout and marketplace are impossible to reach; one tagged release is live; monitor and one restore drill pass; 20 baseline jobs are recorded.

---

## 2. Workstream A — release and deploy integrity

**Problem:** local `main`, the server checkout, and the Docker image are three different things. RunPod fixes are uncommitted. A clean clone can differ from production.

**Actions**

- [ ] Define the release artifact: one commit, one image digest, one migration set.
- [ ] Add a `release.json` (commit, image digest, migration head, build time) served by `/health` or `/version`.
- [ ] Make migrations backward-compatible for one release (expand → migrate → contract).
- [ ] Add a deploy checklist: drain queue → migrate → start → verify `/ready` → smoke job → shift traffic.
- [ ] Keep the previous image and previous tag for instant rollback.
- [ ] Add a weekly drift check: `git rev-parse HEAD` on the server vs the release tag.
- [ ] Never build from a dirty checkout; CI builds from the tag.

**Exit:** a clean clone of the tag builds and boots; server reports the same commit and image digest; rollback tested once.

---

## 3. Workstream B — durable queue and crash safety

**Problem:** `backend/utils/task_queue.py` is an in-process `asyncio.PriorityQueue`. On startup, `reconcile_stale_tasks()` marks every `queued`/`processing` row failed. The new `test_durable_queue.py` imports functions that do not exist. A restart loses accepted work (refunds may happen, but the work is gone).

**Target design (single writer first, multi-worker later)**

- [ ] Add columns: `worker_id`, `claim_token`, `lease_expires_at`, `heartbeat_at`, `attempts`, `provider_job_id`, `cancel_requested_at`, `idempotency_key`.
- [ ] Claim with Postgres:
  ```sql
  UPDATE tasks SET status='processing', worker_id=$1, claim_token=$2,
    attempts=attempts+1, heartbeat_at=now(), lease_expires_at=now()+interval '60 seconds'
  WHERE task_id = (
    SELECT task_id FROM tasks
    WHERE status='queued' AND (lease_expires_at IS NULL OR lease_expires_at < now())
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED LIMIT 1
  ) RETURNING task_id;
  ```
- [ ] Heartbeat every 10 s; lease 60 s; reclaim after two missed heartbeats.
- [ ] Fence every status/artifact/credit write with `claim_token`; a late old worker cannot finalize.
- [ ] Persist `provider_job_id` (RunPod/LLM). Reuse it on retry; never resubmit a paid job after an ambiguous timeout.
- [ ] Graceful drain on `SIGTERM`: stop admission → wait `PIPELINE_DRAIN_SECONDS` → checkpoint/cancel → release claims → exit.
- [ ] Add `POST /api/v1/jobs/{id}/cancel`; cancel provider work where possible.
- [ ] Every accepted job ends in exactly one terminal state; refunds settle from actual outputs, not the requested flag.
- [ ] Feature flag `QUEUE_MODE=memory|postgres`; shadow-write Postgres claims while memory still runs, then cut over.
- [ ] Keep the single-writer rule until the claim/lease/fencing tests pass. Do not add a second replica before that.
- [ ] Bound queue depth and per-user concurrency; return `503 QUEUE_FULL` + `Retry-After`.

**Tests**

- [ ] Two workers race for one job: exactly one owns it.
- [ ] Kill -9 a worker mid-render: lease expires, job is reclaimed or failed, no double payout.
- [ ] Restart API with queued jobs: they resume in order.
- [ ] Late old worker tries to finalize: rejected by fencing token.
- [ ] Cancel queued and running jobs: one terminal state, correct refund.
- [ ] DB down/restart: no credit double-settle.
- [ ] 100 queued jobs, 1 worker: order preserved, no starvation.

**Exit:** a restart or deploy no longer loses accepted work; the kill/restart/race tests pass on real Postgres; drain takes < `PIPELINE_DRAIN_SECONDS`.

---

## 4. Workstream C — the time ledger (where every second goes)

**Principle:** you cannot fix “1 second” without attributing it. Instrument first. A second is lost in a named bucket or it is an unaccounted bug.

### 4.1 `job_events` schema

| Column | Meaning |
|---|---|
| `id` | UUID |
| `task_id` | job |
| `attempt` | worker attempt |
| `stage` | `accept`, `queue_wait`, `download`, `transcribe`, `select`, `render_wait`, `render`, `encode`, `upload`, `settle`, `client` |
| `started_at`, `ended_at` | UTC |
| `duration_ms` | measured |
| `provider` | yt-dlp, RunPod, Anthropic, HyperFrames, R2, … |
| `bytes_in`, `bytes_out` | network/storage |
| `cpu_s`, `gpu_s` | resource use |
| `cost_usd` | provider cost |
| `status` | ok/failed/retried |
| `error_code` | sanitized |
| `meta` | JSON: model, preset, clip count, queue depth, cache hit |

- [ ] Add a `StageTimer` context manager; one row per stage.
- [ ] Propagate a `trace_id` from the HTTP request to logs and provider calls.
- [ ] Compute `unaccounted_ms = total_ms − sum(stage_ms)`. Any unaccounted time > 2% is a bug to investigate.
- [ ] Dashboards: p50/p95/p99 by stage, source type (upload vs YouTube), clip count, plan, provider, hour.
- [ ] Alert on p95 regression > 20% week over week, queue wait > target, error rate > 1%, refund rate > 2%.

### 4.2 Where a second is lost

| Bucket | How it happens | Detection | Fix | Safety guard |
|---|---|---|---|---|
| Queue wait | 1 worker, long jobs, FCFS head-of-line | `queue_wait` | priority lanes, bounded concurrency, prewarm | admission control, max depth |
| Cold start | RunPod worker, Chromium, FFmpeg init | `cold_start_ms` | keep 1 warm worker for paid; browser pool | cost cap, only paid |
| Download | yt-dlp retries, IP block, residential cold cache | `download_attempts`, `bytes` | cache source, direct upload, warm residential | timeout, fallback to upload |
| Repeated download | retry re-fetches whole source | `attempt` + bytes | reuse local object key | checksum before reuse |
| Transcription | serial chunks, model load | `transcribe` | chunk parallel, VAD, skip silence | accuracy spot-check |
| Selection | LLM latency, retries, huge prompt | `select` | prompt cache, candidate prefilter, provider fallback | quality holdout |
| Render wait | all clips queued behind one render | `render_wait` | first-clip priority, bounded parallel | CPU/GPU/disk guard |
| Render | browser startup, frame capture, 30 fps | `render` | browser reuse, fewer frames where safe, deterministic preset | visual QA |
| Double encode | intermediate + final encode | `encode` | single pass / stream copy when safe | compare frames |
| Upload | serial R2 uploads | `upload` | upload each clip as it finishes; multipart | integrity check |
| Polling | status poll, queue tick, RunPod poll | `poll_wait` | SSE/event-driven, exponential backoff | no busy loop |
| Retries | 429/5xx with long fixed backoff | `retry_wait` | jitter, retry budget, circuit breaker | fail + refund |
| Contention | ffmpeg + Chromium + Whisper on one box | `resource_wait` | cgroups, per-job limits, admission | OOM guard |
| DB | N+1, lock waits, per-clip commits | `db_wait` | batch writes, indexes, pool | migration test |
| Client | polling interval, false progress | `client_latency` | SSE, optimistic UI, honest stages | no fake percentages |
| Base64 payloads | audio/video inline in JSON | `serialize` | signed URLs/object keys, chunking | size limit |

### 4.3 Initial latency budgets (validate with 50 baseline jobs)

| Stage | Beta p95 | Paid p95 |
|---|---|---|
| API accept | < 300 ms | < 300 ms |
| Queue wait | < 60 s | < 15 s |
| Download (60 min source) | < 120 s | < 90 s |
| Transcription (60 min) | < 180 s | < 120 s |
| Selection | < 30 s | < 15 s |
| First clip render | < 180 s | < 120 s |
| All 3 clips render | < 480 s | < 360 s |
| Upload per clip | < 30 s | < 15 s |
| First clip end-to-end | < 5 min | < 3 min |
| All clips end-to-end | < 10 min | < 7 min |

These are hypotheses. The first job is to replace them with measured p50/p95 from 50 real jobs.

### 4.4 Optimization order

1. **Instrumentation and queue wait** — biggest and safest win; no quality risk.
2. **Upload-while-rendering and first-clip priority** — perceptual latency, no render change.
3. **Download/caching** — avoid repeat work; no quality risk.
4. **Transcription chunking/VAD** — measure WER before/after.
5. **Render browser reuse / encode preset** — visual QA required; one variable at a time.
6. **Selection prompt/caching** — quality holdout required.
7. **Concurrency** — last; only after queue, memory, disk, and provider limits are proven.

**Exit:** every stage has a timer; `unaccounted_ms` < 2%; p95 budgets met or explicitly waived; no optimization without a before/after benchmark.

---

## 5. Workstream D — payments and credits

**Problem:** checkout links are live; production has no Polar webhook secret or product IDs; the webhook returns 503; the dashboard shows yearly prices but sends monthly links.

**Actions**

- [ ] `CHECKOUT_ENABLED` flag off until the end of this workstream.
- [ ] Set `POLAR_WEBHOOK_SECRET`, `POLAR_GO/PRO/MAX_PRODUCT_ID` in production.
- [ ] Decide annual: create real annual products + IDs, or remove the yearly toggle. Never show a yearly price without a yearly checkout.
- [ ] Webhook: verify signature, dedupe by event id, handle out-of-order, grant once, log the receipt.
- [ ] Credits: grant on `order.paid`/`subscription.active`; revoke/expire on cancel/refund; never double-grant.
- [ ] Reconciliation job: daily compare Polar subscriptions/orders vs DB plan and credits.
- [ ] Refund/chargeback path: revoke plan credits, keep delivered clips, notify user.
- [ ] Invoice/receipt and tax handled by Polar; document what the customer receives.
- [ ] Real test in Polar sandbox: purchase → webhook → credits → generation → refund → revoke.
- [ ] Real live test with a company card, then refund; record the event ids and balances.

**Tests**

- [ ] Duplicate webhook: one grant.
- [ ] Out-of-order webhook: final state correct.
- [ ] Failed payment: no grant.
- [ ] Refund: credits revoked; used credits negative policy defined.
- [ ] Upgrade/downgrade: proration and plan mapping correct.
- [ ] Annual/monthly: correct product, correct price.
- [ ] Webhook secret missing in production: 503, no partial grant.

**Exit:** one real purchase produces exactly the right credits; one refund reverses them; duplicate/out-of-order tests pass; the price shown equals the price charged.

---

## 6. Workstream E — marketplace integrity

**Problem:** views are random mock data; any brand can trigger a global verification pass; any clipper can trigger their own; `--auto-pay` flips to paid without moving money; brands are not charged; no payout code.

**Phase E1 — manual pilot (safe, before automation)**

- [ ] Brand funds campaign budget into escrow (card/bank), `spent_cents` debits only on approved verified payouts.
- [ ] Creator submits a real post URL on a connected/owned account.
- [ ] Human reviews the post and a timestamped view snapshot; admin-only verification.
- [ ] Payout ledger: pending → available → paid; manual payout via Stripe/RazorpayX/Whop; receipt.
- [ ] Terms: CPM, min/max payout, earning window, hold, rejection reasons, dispute window, takedown.
- [ ] Remove all random view growth; `/verification/run` becomes admin-only or cron-only.

**Phase E2 — platform APIs**

- [ ] YouTube Data API / Analytics for Shorts; TikTok Display API; Instagram Graph API.
- [ ] Store `view_snapshots` (platform, post id, views, captured_at, source).
- [ ] CPM earnings over a fixed window + hold (e.g. 7 days earning + 3 days hold; confirm in terms).
- [ ] Min/max payout per clip; budget cap; duplicate post/ownership checks; bot/fraud scoring.
- [ ] View drops/reversals: adjust pending earnings, never claw back already paid without a policy.

**Phase E3 — payouts**

- [ ] Stripe Connect or RazorpayX (or Whop) for creator payouts; KYC/tax.
- [ ] Fee model: platform fee, creator fee, processing; show it before joining.
- [ ] Payout idempotency, failure/retry, negative balance policy, 1099/tax reporting.

**Tests**

- [ ] Clipper cannot verify their own views.
- [ ] Brand cannot trigger a global verification.
- [ ] Forged clip ownership is rejected.
- [ ] Duplicate post URL cannot be paid twice.
- [ ] View drop/reversal adjusts pending only.
- [ ] Payout webhook duplicate: one transfer.
- [ ] Brand budget cannot go negative.
- [ ] Refund/takedown path.

**Exit:** no random views; no self-verification; brand money is escrowed; creator payout is a real transfer with a receipt; terms and dispute flow exist.

---

## 7. Workstream F — security, privacy, legal

- [ ] Set explicit `ADMIN_EMAILS` / `ADMIN_EMAIL_OVERRIDES`; remove built-in defaults.
- [ ] Set explicit `CORS_ORIGINS`; `CORS_ORIGIN_REGEX=^$`.
- [ ] Supabase session cookies: HttpOnly where possible, strict CSP, `__Host-` prefix or server-side exchange.
- [ ] SSH: disable password auth and X11; keep tailnet/Access.
- [ ] HSTS + `X-Content-Type-Options` + CSP at Cloudflare/backend.
- [ ] Rate limiter: move from process memory to Postgres/Redis before a second API replica.
- [ ] Edit path: enforce per-task directory containment, not only UUID obfuscation.
- [ ] Admin WebAuthn: sanitize raw crypto errors.
- [ ] Account deletion + account-level export (not only feedback).
- [ ] Privacy, terms, refund, DMCA/takedown, marketplace payout terms.
- [ ] Content moderation: prohibited content, copyright, YouTube ToS attestation.
- [ ] Data retention: clip/output retention, deletion jobs, user notice.

**Exit:** two-account denial tests pass; account delete/export works; legal pages are live; secrets are explicit; no default admin/CORS.

---

## 8. Workstream G — operations, DR, capacity

- [ ] Monitor `/ready`, `/health`, queue depth, p95 latency, error rate, refund rate, disk, RAM.
- [ ] Alert thresholds: `waiting > 10` for 10 min; `oldest_waiting > 30 min`; p95 regression > 20%; error > 1%; disk > 75/85%.
- [ ] Nightly `pg_dump` to R2; restic for outputs/env/units; bucket versioning.
- [ ] Restore drill; document RPO/RTO.
- [ ] Reboot window for NVML/kernel/72 packages; verify `nvidia-smi` and one real job.
- [ ] Journald cap 1–2 G; clean `temp/`/`cache/`; disk quotas per job/user.
- [ ] Bind `:3000` and `:4416` to loopback; harden systemd units.
- [ ] Single host/tunnel accepted for beta; cold standby/failover plan for paid scale.
- [ ] Status page and incident process.

**Exit:** alerts fire to a human; restore works; reboot done; disk/RAM headroom; status page live.

---

## 9. Workstream H — testing and release confidence

- [ ] Green the backend suite. Current red areas: durable queue import, transcription routing, OpenRouter routing, publish guards, creator learning, feedback endpoint 404.
- [ ] Add contract tests for RunPod, Polar, R2, YouTube, LLM fallback.
- [ ] Add E2E: direct upload and YouTube source; 1 and 3 clips; failed render; refund; cancel; restart.
- [ ] Load test: 2× expected peak; queue depth; API responsiveness during render.
- [ ] Soak: 24 h with jobs every N minutes; memory/disk growth.
- [ ] Chaos: kill worker, restart API, DB down, R2 failure, provider 429/5xx, full disk.
- [ ] Security: two-account denial, upload traversal, download ticket, CORS, rate limit, admin.
- [ ] Visual QA: output clip frames, captions, framing, audio.

**Exit:** no red tests; all P0 scenarios pass; load and soak results recorded; rollback tested.

---

## 10. Workstream I — product truth and flags

- [ ] Keep `CREATOR_LEARNING_ENABLED=false` until enough per-creator data exists; enable per cohort with a holdout.
- [ ] Start capturing keep/reject events now; verify the feedback endpoint (currently a failing test).
- [ ] Change the launch-film claim from “IT LEARNS WHAT YOU KEEP” to “BUILT TO LEARN WHAT YOU KEEP” until live.
- [ ] No measured analytics/demography claim until connected post analytics exists.
- [ ] Keep publishing off until OAuth apps, token refresh, platform review, and ToS are done.
- [ ] Align plan promises with capacity: Max “two active jobs” vs global concurrency 1.
- [ ] Feature flags: `CHECKOUT_ENABLED`, `MARKETPLACE_ENABLED`, `PUBLISHING_ENABLED`, `CREATOR_LEARNING_ENABLED`, `QUEUE_MODE`, `HYPERFRAMES_STRICT`.

---

## 11. Rollout calendar (relative, not a promise)

| Window | Work | Gate |
|---|---|---|
| 0–48 h | Phase 0: disable money paths, tag release, monitor/backup, baseline | checkout impossible; one release; restore drill |
| Week 1 | A release integrity, B queue design, C instrumentation, F legal draft | clean tag; job_events; queue tests start; privacy/terms draft |
| Week 2 | B queue cutover, D payments E2E, C first optimizations, F security | restart-safe queue; real purchase; p95 baseline improved |
| Week 3 | E1 marketplace manual pilot, H load/chaos, G DR | paid beta gate; no random views; restore/load pass |
| Week 4+ | E2/E3 API verification + payouts, publishing, HA | marketplace/publishing only when their gates pass |

**Paid beta gate:** D, B, G, H, F, and legal pass. **Marketplace gate:** E1 + E2 + E3 pass. **Publishing gate:** OAuth + platform review + ToS pass.

---

## 12. Definition of production-ready

- [ ] One tagged release, one image digest, clean server.
- [ ] Checkout disabled or real purchase + refund verified.
- [ ] Restart-safe queue with leases/fencing; no lost accepted jobs.
- [ ] `job_events` covers every stage; p95 budgets met or waived.
- [ ] External monitor + backups + restore drill.
- [ ] No default admin/CORS; legal pages; account delete/export.
- [ ] Backend suite green; load/soak/chaos recorded.
- [ ] Marketplace views verified by platform API; brand escrow; creator payouts; no self-verification.
- [ ] Publishing gated until OAuth/platform review.
- [ ] Claims match flags: no “learns” or “analytics” until live.

---

## 13. First 10 actions, in order

1. Set `CHECKOUT_ENABLED=false` and hide marketplace/publishing.
2. Commit the RunPod and Dockerfile fixes; tag `v0.2.0-beta.1`.
3. Point an external monitor at `/ready` + `/health`.
4. Create the first `pg_dump` + restic backup; run one restore.
5. Add `job_events` + `StageTimer`; record 20 jobs.
6. Add graceful drain + restart/refund test.
7. Fix the dashboard yearly/monthly price mismatch.
8. Set explicit admin/CORS/Polar/email env.
9. Add privacy/terms/account delete/export.
10. Green the durable queue test; do not add a second API replica before it passes.
