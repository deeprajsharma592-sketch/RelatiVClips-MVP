# Homelab production audit — RelatiV origin and Cloudflare tunnel

**Window:** 2026-12-12 15:00–15:12 UTC · **Host:** `relativserver` (Ubuntu 24.04.4, kernel 6.8.0-151) · **Method:** read-only SSH and public HTTP probes; no service restarted, no config changed by this audit.

**Evidence base:** `systemctl cat/show/status`, `journalctl -u …`, `ss -tln`, `df -h`, `free -h`, `timedatectl`, `tailscale status`, `cloudflared --version`/metrics, local + public `curl`, `nvidia-smi`, `apt-get -s upgrade`, `systemd-analyze security`.

> Concurrent provisioning restarted `relativ-backend` at 15:02, 15:06 and 15:09 and added `db_available` to `/health` plus `/ready` during the window. Findings are the state at close (15:12) unless marked historical. At close: all three units active, `/health` 200, `db_available:true`, `/ready` 200.
>
> Not verifiable read-only: Cloudflare Access policies/dashboard notifications, the Supabase backup plan, and any off-host monitor. Findings are based on host logs/config and public probes.

## Verdict

**P0: 1 · P1: 7 · P2: 13.** The origin is reachable and several controls are solid (ops routes fail closed, CORS allowlist works, Cloudflare Access covers admin/SSH hostnames). A public unauthenticated upload path and unauthenticated media downloads are launch blockers/security gaps. Reliability is single-host and unmonitored.

## P0 — launch blocker

### P0-1 Public unauthenticated 2 GB upload with caller-controlled path
- `backend/main.py:1409` declares `upload_video(file, task_id)` with **no `Depends(get_current_user)`**. `POST https://api.relativclips.com/upload` returns `422` for a missing file, not `401`.
- `MAX_UPLOAD_BYTES` is 2 GB (`:1405`); the file is streamed to disk; `save_path = UPLOADS_DIR / f"{save_id}{ext}"` (`:1428`), where `save_id = task_id` and `task_id` is an unvalidated query parameter.
- `task_id=../../outputs/<name>` resolves outside `uploads/`; no `resolve()`/containment check. 328 G free means ~164 requests can fill the disk; existing `.mp4` outputs can be overwritten.
- Fix: require a Supabase bearer + `get_current_user`; ignore client `task_id` (server UUID); enforce `save_path.resolve().is_relative_to(UPLOADS_DIR.resolve())`; per-user quota; wire rate limits; move to R2 presigned uploads.

## P1 — high

### P1-1 No rate limiting is actually wired
- `backend/utils/rate_limit.py` defines `DEFAULT_RULES` and `rule_for_path()`, but no production module imports/calls `rate_limits` or `rule_for_path` (only `feedback_router.py` has its own limiter).
- 35 rapid `POST /api/v1/auth/login` (empty body) returned `422`; 15 valid-shape attempts returned `410`; none returned `429`. `/process/youtube` is auth-gated but unthrottled; `/upload` is unthrottled.
- Fix: add HTTP middleware using `client_key()`/`rule_for_path()`; return `429` + `Retry-After`; move counters to Postgres/Redis before adding workers; add per-user fair-use quotas.

### P1-2 Clip downloads are public; the signed ticket is optional
- `HEAD https://api.relativclips.com/download/<known-id>` returned `200`, `content-length: 98436030`, `access-control-allow-origin: *` — with no auth. `?t=bad` returned `403`; `/api/v1/download-ticket/<id>` correctly returned `401`.
- `backend/main.py:1188-1197`: `if t is not None` verifies the ticket, otherwise the request is served. Clip IDs follow `<youtube-id>_<segment>_<start>s`; the start offset is the only unknown, so IDs are predictable and can leak via logs/referrers.
- Fix: require auth or a valid ticket on `/download`; authorize the clip against the user; remove wildcard `ACAO` on media; shorten R2 presign TTL (currently 7 days).

### P1-3 In-process queue loses jobs on every restart
- `backend/utils/task_queue.py:39/49` uses `asyncio.PriorityQueue` in the API process. `reconcile_stale_tasks()` (`:239-268`) marks every DB `queued`/`processing` row `failed` at startup.
- Multiple backend restarts occurred during this audit; any queued or in-flight render would have been lost/marked failed.
- Fix: durable queue (Postgres `FOR UPDATE SKIP LOCKED` or Redis), graceful drain on SIGTERM, idempotent resume, and user notification; the existing `_refund_stale_task_reservations()` path already handles credits.

### P1-4 No external monitor/alerting; `/ready` is unused
- `crontab -l` empty; no alert/webhook/healthcheck env keys; no host/repo-evidenced external monitor. `/ready` (200) and the `db_available` field are not wired to any monitor or Cloudflare health check.
- `journalctl -u cloudflared` logged `connection refused` at 15:09:34 and 15:09:50 during a ~30 s backend restart; no alert fired. History: **~5,700 origin-refused lines** in the journal (these are the 502 windows; clusters Dec 5/9/10/12), **no 1033** in cloudflared logs, 14 historical TLS-mismatch errors (Nov 30, old `https://localhost:3000` ingress; config v4 removed it).
- Fix: external uptime monitor on `/ready` + `/health` with email/Telegram alerts; synthetic logged-in check; Cloudflare Health Check; status page.

### P1-5 No backup/restore for outputs, DB export, or config
- `restic`, `borg`, `rclone`, `duplicity` absent; no cron/timer backup job. `outputs` is 3.1 G/99 files; `.env`, systemd units and `cookies.txt` are not covered by any backup job.
- R2 stores rendered clips (`R2_PUBLIC_URL` empty; presigned GETs, 7-day default) and the DB is Supabase-managed, but neither is a backup/restore set for local outputs, config, or a point-in-time DB export.
- Fix: nightly `pg_dump` to R2 + restic for `outputs/`, `.env`, units; enable bucket versioning; document RPO/RTO; run a restore drill.

### P1-6 Single host + single tunnel = SPOF
- One host, one tunnel (4 HA connections to different edge locations, same tunnel), one NVMe, one uplink. All ingress (`loq`, `api`, `ssh`) targets `127.0.0.1`; there is no secondary origin or documented failover.
- Fix: second origin/tunnel or a tested cold standby; Cloudflare Load Balancer; quarterly failover exercise.

### P1-7 Silent memory-only DB fallback
- `backend/main.py:107` catches `init_db()` exceptions and starts in memory-only mode. Historical: 14:59–15:06 `password authentication failed for user "postgres"`; `/health` returned 200 at 15:02 while the DB was down; login logged `503` at 15:01:16.
- The new `/ready` now returns 503 when `_DB_AVAILABLE` is false, but nothing consumes it and the tunnel routes regardless. The failure mode remains: bad credentials look like a healthy process.
- Fix: fail fast (or mark unready) on DB init failure; alert on `db_available:false`; document credential rotation and restart procedure.

## P2 — medium

- **GPU driver mismatch.** `nvidia-smi` → `Failed to initialize NVML: Driver/library version mismatch`, NVML 595.112 vs kernel module 595.99.02. `FFMPEG_ENCODER=libx264` keeps CPU encode working; CUDA-dependent stages are at risk. Schedule a reboot window (do not reboot now).
- **systemd hardening/limits.** `MemoryMax=infinity`, no `CPUQuota`, `NoNewPrivileges=no`, `PrivateTmp=no`, `ProtectSystem=no`; `systemd-analyze security` gives 9.2/9.6 UNSAFE. `cloudflared` runs as root. `WorkingDirectory` contains a space and a transient unit parse error occurred at 14:58 (`path is not absolute`); frontend is `After=backend` but not `Requires`. Add limits + `User=cloudflared`, `ProtectSystem=strict`, `Restart=always`; quote the path or move the checkout to a space-free path.
- **Journal growth.** 599 MB journal; `/etc/systemd/journald.conf` contains only `[Journal]` (no `SystemMaxUse`/rotation). Set a 1–2 G cap and monitor.
- **SSH hardening.** External probes to public IPv4 `22/3000/4416/9000` timed out (NAT/UFW blocks; UFW is active). SSH is tailnet-reachable, but the server offers `password` auth and `X11Forwarding yes`; no explicit `PasswordAuthentication`/`PermitRootLogin` override was found. Disable password auth/X11; keep Access on `relativserver.relativclips.com` (observed 403).
- **Public API docs.** `/docs` 200, `/redoc` 200, `/openapi.json` 200 (139 KB, 164 paths incl. `/admin/*` and `/debug/*` names). The routes themselves return 404 (good), but the schema advertises them. Disable docs/openapi in production or Access-gate.
- **Access is hostname-scoped.** `loq` → 403 + `cf-access-domain`; `api` → 200 with no Access. Both proxy to `127.0.0.1:9000`; `/api/v1/admin/overview` is 401 on api and 403 on loq. App auth still enforces, but do not rely on Access for any route: any unauthenticated route is reachable via `api`.
- **Missing API security headers.** `api.relativclips.com` responses lack HSTS and `X-Content-Type-Options`; `www` (Vercel) has HSTS. Add a Cloudflare Transform Rule or backend middleware.
- **Auth cookies.** Legacy `relativ_session` is HttpOnly + Secure (default true) + SameSite=Lax (`backend/auth_utils.py:143-145`), but it is unused after the Supabase switch (login returns 410). Supabase SSR session cookies are Secure/SameSite=Lax but **not HttpOnly** and have no `__Host-` prefix, so XSS can read the session; add a strict CSP or a server-side token exchange.
- **LAN binds.** `*:3000` (Next fallback) and `0.0.0.0:4416` (bgutil yt-dlp provider) listen on all interfaces; external traffic is blocked by NAT/UFW, but LAN exposure is unnecessary. Bind to `127.0.0.1`/tailnet.
- **cloudflared lifecycle.** Version 2026.11.1, `--no-autoupdate`, root, `Restart=on-failure` (clean exit stays down), no hardening. Ingress v4: `loq → :9000`, `relativserver → ssh://localhost:22`, `api → :9000`, fallback 404. Keep 4 HA connections but add `Restart=always`, a monthly update check, and connector alerting.
- **Patch/reboot debt.** 72 packages pending; `/var/run/reboot-required` present; `unattended-upgrades` enabled/active; time sync active. Schedule a maintenance reboot (also fixes NVML).
- **Disk/capacity.** 117 G/468 G used (27%, 328 G free); `temp` 34 G + `cache` 27 G. No pressure today, but `/upload` can consume it. Add cleanup quotas and alert at 75/85%.
- **Ticket/secret hygiene.** `verify_download_token()` checks `purpose`, `clip` and that `sub` exists, but never compares `sub` to the requester, despite the “bound to one user” docstring. `JWT_SECRET` appears twice in `.env` (identical value). Deduplicate and move to a secret store.

## Confirmed good

- All three units enabled + active; backend/frontend `Restart=always`, 3 s; frontend ordered after backend; cloudflared up 10 days with 4 HA connections.
- Ops/debug paths return 404: `/debug/check-setup`, `/vram`, `/api/v1/tasks/recent`, `/clips`, `/api/v1/debug-db`, `/admin/*`.
- CORS: `https://www.relativclips.com` gets `ACAO` + credentials; `https://evil.example` gets no `ACAO`. `.env`/token/cookies are `600` and `.env` is git-ignored.
- Host: up 14d 20h, time sync active, 12 Gi RAM available (4 G swap), UFW active, public origin ports not exposed. Tailscale Running: server + Mac active, one Windows device offline 24 d.

## Remediation plan

**Today (before launch)**
1. Auth-gate `/upload`; replace client `task_id` with a server UUID; add path containment, per-user quota, and 429 rate limits.
2. Require auth or a valid ticket on `/download`; remove wildcard `ACAO`; verify private clip access end-to-end.
3. Point an external monitor at `/ready` + `/health` with alerts; add a synthetic authenticated check.
4. Create backups: nightly `pg_dump` to R2, restic for `outputs/` + config/units, versioning, and a restore drill.

**This week**
5. Replace the in-process queue with a durable queue and graceful drain/resume.
6. Harden/limit the units; cap journald; disable SSH password auth/X11; disable public docs; add HSTS/security headers.
7. Schedule the reboot for NVML/kernel/72 pending packages; verify `nvidia-smi`; clean `temp`/`cache`; bind 3000/4416 to localhost.
8. Add a secondary origin/tunnel or tested cold standby + failover runbook.

**Ongoing**
9. Review connector/origin errors weekly; rotate secrets; re-run this audit after topology changes.
