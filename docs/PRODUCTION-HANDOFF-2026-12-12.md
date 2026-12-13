# RelatiV production handoff — 2026-12-12

## Release status (2026-12-12 22:22 UTC)

- GitHub `origin/main`: `44c3ba1` (pushed).
- Vercel: Git deployment live. `/api/upload-target` returns
  `https://api.relativclips.com/upload`; allowed-origin CORS returns the exact
  origin + credentials with `Vary: Origin`; evil-origin preflight returns no
  CORS headers.
- Homelab backend and `/residential` bridge: live, healthy.

## Live topology

```
Internet
  ├── www.relativclips.com / relativclips.com  → Vercel (Next.js)
  ├── api.relativclips.com                     → Cloudflare Tunnel
  │      └── cloudflared.service (root, enabled, 4 HA connections)
  │            └── http://127.0.0.1:9000  relativ-backend.service
  └── loq.relativclips.com                     → same tunnel + Cloudflare Access
         └── http://127.0.0.1:9000  (staging / Access-gated)
```

- Origin host: `relativserver` (Ubuntu 24.04, RTX 5050 Laptop 8 GB, 16 CPU,
  14 GB RAM, 328 GB free). Tailscale `100.65.5.57`; SSH alias `relativserver`
  is configured on the Mac (`~/.ssh/config`).
- Tunnel: named `Relativ_server_` (`513314d9-…`), token-managed; the ingress
  lives in the Cloudflare dashboard, not in this repo. No router ports are open.
- Backend repo on the host: `/home/deeprajsharma/relativ server` (space in path).
- Backend env: `.env` (mode 600). The stale Supabase password was replaced from
  the current local `.env` on 2026-12-12 15:02 UTC; a 600 backup
  `.env.bak-db-20261212-150234` remains.

## Supervision

| Unit | Port | State |
|---|---|---|
| `relativ-backend.service` | 127.0.0.1:9000 | enabled, `Restart=always`, crash-tested |
| `relativ-frontend.service` | *:3000 (fallback only) | enabled, `Restart=always` |
| `cloudflared.service` | tunnel connector | enabled, active |

The old `@reboot ./scripts/stack.sh start` cron was removed. The units live in
`deploy/systemd/` and are documented in `deploy/systemd/README.md`. Backend PATH
includes `~/node22/bin` (Node 22.12.0) so yt-dlp's JS runtime and HyperFrames run.

## Verification (2026-12-12, UTC)

- `https://api.relativclips.com/health` → 200,
  `db_available:true`; `/ready` → 200.
- Real Supabase user → Bearer → `/api/v1/auth/me` → 200.
- YouTube job `e05cacfc…`: complete in 121 s, 1 clip, $0.0007 LLM,
  51.8 s 1080×1920 H.264/AAC, uploaded to R2.
- YouTube job `5f245468…`: complete in 327 s with
  `render_path=hyperframes_edit_document`, `hyperframes_rendered=true`,
  30 fps 1080×1920, 72 MB, uploaded to R2. Clips:
  `outputs/e2e/relativ-hyperframes-clip.mp4`,
  `outputs/e2e/relativ-fallback-clip.mp4`.
- Security probes: `/upload` without auth → 401; `/download/<id>` GET/HEAD → 401;
  a valid 15-min ticket → 200; a bad ticket → 403; 21st rapid upload → 429;
  `/api/v1/debug-db` → 404.
- Frontend proxy: `/api/proxy/health` → 200.

## Commits

- Local repo: `ccc5006`, `bced63f`, `44c3ba1`; pushed to `origin/main` as
  `44c3ba1`.
- Server checkout: `d48f19d`, `0b2cbf6` — the deployed snapshot. These commits
  are local to the homelab checkout and were not pushed (the server branch is
  based on `28618b8` and has unrelated working-tree edits).

## Required before calling it public-launch ready

1. **Frontend release — DONE (2026-12-12 22:22 UTC).** Vercel Git deployment
   is live; `/api/upload-target` now returns
   `https://api.relativclips.com/upload`, the allowed origin gets credentials +
   `Vary: Origin`, and an evil origin gets no CORS headers. Browser uploads
   send the Supabase bearer.
2. **Recommended: set Vercel `BACKEND_BASE_URL=https://api.relativclips.com`.**
   It still resolves to `https://loq.relativclips.com`, which is Access-gated;
   the proxy's `CF-Access-Client-*` service token makes that work, and the
   `upload-target` rewrite now sends direct uploads to `api`. Moving the proxy
   to `api` removes the unnecessary Access dependency.
3. **External monitoring.** Point Better Stack/UptimeRobot at `/ready` (keyword
   `ready`) and `/health` with `db_available:true`; alert to email/Telegram.
   Nothing consumes these probes today.
4. **Backups.** No off-host backup job exists. Add nightly `pg_dump` to R2
   (or Supabase PITR), restic for `outputs/`, `.env`, `cookies.txt` and the
   systemd units; run one restore drill. `outputs` is 3.1 G, `temp` 34 G,
   `cache` 27 G.
5. **Reboot window.** NVML userspace 595.112 vs loaded kernel module 595.99
   (`nvidia-smi` fails, CUDA compute still works). `/var/run/reboot-required`
   is set with 72 pending packages and kernel 6.8.0-155. Reboot after a job-free
   window, then verify `nvidia-smi`, `/ready`, the tunnel and one real job.
6. **Durable queue.** `backend/utils/task_queue.py` is in-process; a restart
   marks queued/processing tasks failed and loses in-flight renders. Move to
   Postgres `FOR UPDATE SKIP LOCKED` or Redis before concurrent users.
7. **Reconcile deploy drift.** Server checkout is at `d48f19d` on a base of
   `28618b8`; local `main` is `ccc5006` and 13+ commits ahead. Merge/rebase
   intentionally rather than a blind `git pull`, or the fixes will conflict.
8. **Remaining hardening.** Disable SSH password auth/X11; disable public
   `/docs`/`/openapi.json` or Access-gate them; add HSTS/security headers at
   Cloudflare; cap journald (599 MB); clean nested `temp/` dirs; bind the local
   Next (:3000) and bgutil (:4416) to loopback.

## QA identity created for the E2E run

`deeprajsharma592+relativ-e2e-1797087823@gmail.com` (Supabase user confirmed,
`public.users` role creator, 400 credits). It owns the two test jobs and clips.
Rotate or delete it when QA is done; its password is not stored in the repo.

## Residential YouTube downloader (added 2026-12-12)

The Azure candidate can now fetch YouTube media through the homelab's
residential IP, over the existing tunnel (no new tunnel, no new ingress):

```
Azure backend
  → https://api.relativclips.com/residential/health
  → https://api.relativclips.com/residential/download?url=…
       → 127.0.0.1:9000/residential_router.py
       → 127.0.0.1:8765/backend/ytdlp-server.py
```

- Loopback downloader: `backend/ytdlp-server.py`, bound to `127.0.0.1:8765`.
  Port 8765 is not exposed; `ss -tln` shows only `127.0.0.1:8765`.
- Shared secret: `/home/deeprajsharma/relativ server/.residential_token`
  (mode 600, gitignored). The same secret is required from the Azure caller and
  sent by the router to the loopback server.
- Router: `backend/routers/residential_router.py`, mounted at `/residential` in
  `backend/main.py`. It rejects non-YouTube URLs and missing/invalid tokens.
- Download strategy: ytagent `ytdlp_jsless` (visionos/android_vr + BGutil),
  then direct yt-dlp. A 19 s public test downloaded in 727 KB and a 2–6 s slice
  in 252 KB; health returned 200.
- Supervision: the preferred systemd unit is
  `deploy/systemd/relativ-residential.service`, but sudo was unavailable during
  this session, so a user crontab `@reboot` + one-minute watchdog is active.
  Install the unit later and remove those cron lines.
- Azure env:
  `RESIDENTIAL_DOWNLOAD_URL=https://api.relativclips.com/residential`,
  `RESIDENTIAL_DOWNLOAD_TOKEN=<contents of .residential_token>`,
  `RESIDENTIAL_DOWNLOAD_TIMEOUT=900`.
- Cold-start caveat: a long first download can exceed Cloudflare's 100 s origin
  timeout. ytagent caches the source on the homelab, so later segments are fast;
  warm the cache or keep clips short if Azure sees 524s.
