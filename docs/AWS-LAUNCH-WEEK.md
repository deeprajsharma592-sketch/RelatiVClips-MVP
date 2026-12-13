# RelatiV — launch week on AWS

> Goal: make the product publicly reachable and boringly reliable in 7 days,
> without rebuilding the pipeline. This runbook assumes you have AWS credits,
> a Vercel frontend, and Supabase for Postgres/Auth/Storage.

---

## 0. What is actually broken right now

Checked from the public internet on 2026-12-05:

| Check | Result | Meaning |
|---|---|---|
| `https://www.relativclips.com` | **200** (Vercel) | Frontend is fine. |
| `https://api.relativclips.com/health` | **530**, Cloudflare `error code: 1033` | The Cloudflare Tunnel connector is offline. |
| `http://91.98.144.72:9000/health` | timeout | The old origin is not reachable directly. |

Cloudflare 1033 is an **Argo Tunnel** error, not a FastAPI error. The API is
routed to a `cloudflared` connector (the laptop / old VPS) and that connector is
down. This is the "unreliable server": production is behind a machine that
sleeps, reboots, or loses its tunnel.

**Decision for launch week:** stop using the laptop tunnel as the production
origin. Put the backend on one EC2 instance with an Elastic IP and Caddy. Keep
Postgres/Auth/Storage in Supabase. The EC2 box becomes disposable.

Target topology:

```
Cloudflare DNS (api.relativclips.com, DNS-only at first)
        │
        ▼
Elastic IP ──► Caddy :80/:443
                ├── api.relativclips.com  ──► FastAPI :9000
                └── relativclips.com      ──► Next.js :3000
                                                │
                                                └── /api/proxy ──► FastAPI

Supabase Postgres + Auth + Storage  (managed, outside EC2)
EBS 100 GB gp3 + daily snapshots    (working set + local outputs)
S3 backup bucket                    (optional weekly pg_dump / output copy)
```

Why one EC2 box, not ECS/Kubernetes: the pipeline is stateful (local temp
files, ffmpeg, Chromium, face models) and runs one job at a time. A single
well-monitored box with a snapshot/restore path is the fastest reliable launch
shape. Revisit autoscaling after the first 50 paying users.

---

## 1. Launch the EC2 instance (the screenshot settings, corrected)

The screenshot shows `c7i-flex.large` (2 vCPU / **4 GiB**) and **8 GiB** disk.
Both are wrong for this workload:

- **8 GiB disk** will fill during the first Docker build (the backend image
  includes ffmpeg, Chromium, Node, Python ML wheels). Use **100 GiB gp3**.
- **4 GiB RAM** is tight once Chromium + ffmpeg + faster-whisper + Postgres
  client libraries load. Use **8 GiB minimum**; 16 GiB if credits allow.
- **No key pair selected** means you cannot SSH in.

Recommended console values:

| Field | Value |
|---|---|
| Region | `ap-south-1` (Mumbai) for India; keep `ap-southeast-2` if credits are region-locked (Supabase is Tokyo, so either is 70–110 ms away). |
| AMI | **Ubuntu Server 24.04 LTS (x86_64)**. Amazon Linux 2023 also works; `user-data.sh` detects both. |
| Instance type | **`m7i-flex.large`** (2 vCPU / 8 GiB) minimum. **`m7i-flex.xlarge`** (4 vCPU / 16 GiB) recommended for launch week. |
| Key pair | Create `relativ-aws`, download the `.pem`, `chmod 400`. |
| Network / SG | New SG `relativ-api-sg`: SSH 22 **from My IP only**; HTTP 80 and HTTPS 443 from `0.0.0.0/0`; **nothing else**. |
| Storage | **100 GiB gp3**, 3000 IOPS, 125 MB/s. Uncheck "Delete on termination" for launch week. |
| IAM role | Create `relativ-ec2-role` with `AmazonSSMManagedInstanceCore`, `CloudWatchAgentServerPolicy`, and S3 write access to your backup bucket. Attach as instance profile. |
| Advanced | Termination protection **on**, detailed monitoring **on**. |
| User data | Paste [`deploy/aws/user-data.sh`](../deploy/aws/user-data.sh). It has no secrets. |
| Elastic IP | Allocate **after** launch and associate it. Without this, a stop/start changes the IP and breaks DNS. |

Cost sanity check: 8 GiB on-demand is roughly **$70–90/month**; 16 GiB is
roughly double; 100 GiB gp3 is ~$8/month; a public IPv4 is ~$3.65/month. The
console estimate is authoritative. Your credits cover months of this, so do
not optimize the instance size down to 4 GiB to save a few dollars.

> **Do not put secrets in User data.** EC2 user-data is readable from the
> instance metadata service. It is for bootstrap only.

### Security group rules

| Port | Source | Why |
|---|---|---|
| 22 | Your IP `/32` | SSH. Better: use SSM Session Manager and remove 22 entirely. |
| 80 | `0.0.0.0/0` | ACME HTTP challenge + redirect to HTTPS. |
| 443 | `0.0.0.0/0` | Public API and frontend. |
| 9000, 5432, 4416 | **closed** | Backend, Postgres, bgutil are private. |

Caddy is the only process that publishes ports. The compose file uses
`expose:`, not `ports:`, for backend/frontend/bgutil.

---

## 2. First boot

```bash
ssh -i ~/.ssh/relativ-aws.pem ubuntu@<ELASTIC_IP>
# Amazon Linux: ec2-user@<IP>

sudo tail -n 60 /var/log/relativ-bootstrap.log
docker --version
docker compose version
free -h          # expect ~8 GiB RAM + 4 GiB swap
df -h /          # expect ~100 GiB
```

If the bootstrap log is missing, re-run it manually:

```bash
sudo bash /opt/relativ/deploy/aws/user-data.sh
```

### Clone the repo

The repo is private, so either add a read-only deploy key to GitHub or clone
with a fine-grained PAT over HTTPS.

```bash
sudo -iu ubuntu
git clone git@github.com:deeprajsharma592-sketch/RelatiVClips-MVP.git /opt/relativ
cd /opt/relativ
git checkout RelatiV_Piv
git log --oneline -3
```

> **Branch warning:** `main` is currently 12 commits behind `RelatiV_Piv`.
> `scripts/deploy.sh` pulls `main`; `deploy/aws/deploy.sh` defaults to
> `RelatiV_Piv`. Either merge `RelatiV_Piv` into `main` after tests, or deploy
> the branch explicitly. Tag the launch commit (`v1.0.0-launch`) so rollback is
> unambiguous.

### Create the two env files (never commit them)

```bash
cd /opt/relativ
cp .env.example .env
cp .env.example .env.server
chmod 600 .env .env.server
```

`.env` — public build args + domains (read by Docker Compose):

```ini
API_DOMAIN=api.relativclips.com
WEB_DOMAIN=relativclips.com
ACME_EMAIL=deeprajsharma592@gmail.com

NEXT_PUBLIC_SUPABASE_URL=https://avyfsbbzdahfbcdhzoxv.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
NEXT_PUBLIC_SUPABASE_ANON_KEY=sb_publishable_...
```

`.env.server` — backend secrets. Copy the values from the current production
`.env` / `.env.server`, then make sure these are set:

```ini
APP_ENV=production
PUBLIC_URL=https://api.relativclips.com
PUBLIC_BACKEND_URL=https://api.relativclips.com
PUBLIC_API_URL=https://api.relativclips.com
FRONTEND_URL=https://relativclips.com
BACKEND_BASE_URL=https://api.relativclips.com
CORS_ORIGINS=https://relativclips.com,https://www.relativclips.com
COOKIE_SECURE=true

DATABASE_URL=postgresql+asyncpg://...supabase...:5432/postgres?sslmode=require
SUPABASE_URL=https://avyfsbbzdahfbcdhzoxv.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
SUPABASE_SERVICE_ROLE_KEY=...        # only if Supabase Storage is the clip store
JWT_SECRET=...                        # 48+ random chars
ADMIN_EMAILS=...
ADMIN_EMAIL_OVERRIDES=...

BGUTIL_POT_BASE_URL=http://bgutil:4416
CHROMA_PERSIST_DIR=/app/chroma_data
OUTPUT_DIR=/app/outputs
MAX_CONCURRENT_TASKS=1
FILE_RETENTION_HOURS=168

# Keep the legacy /debug and /admin routes closed on the public box.
ENABLE_OPS_ROUTES=0
OPS_TOKEN=

# Clip storage: R2_* or Supabase Storage. Without one, clips live on EBS only.
R2_ENDPOINT=
R2_ACCOUNT_ID=
R2_BUCKET=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_PUBLIC_URL=
```

> `PUBLIC_BACKEND_URL` matters: signed download tickets use it to build
> `https://api.relativclips.com/download/...`. If it stays `localhost` (or is
> blank), clips fall back to `/api/proxy` and stream through Vercel, which is
> slower and burns Fast Origin Transfer quota.

### Deploy

```bash
cd /opt/relativ
./deploy/aws/deploy.sh --skip-public
```

The first build takes 8–15 minutes (PyTorch CPU, Chromium, ffmpeg, Node,
HyperFrames). Then check locally:

```bash
docker compose -f deploy/aws/docker-compose.yml ps
docker compose -f deploy/aws/docker-compose.yml exec -T backend \
  curl -fsS http://127.0.0.1:9000/health
```

Expected: `{"status":"healthy",...}` and all four services healthy.

---

## 3. DNS cutover (remove the tunnel)

Do this only after the local health check passes.

1. Cloudflare dashboard → DNS → `relativclips.com`.
2. Find the `api` record. It is currently a CNAME to
   `<tunnel-id>.cfargotunnel.com` (the source of error 1033).
3. **Delete it.** Add an **A** record:
   - Name: `api`
   - Value: your **Elastic IP**
   - Proxy status: **DNS only** (grey cloud) for the first 24 hours.
4. Wait 1–5 minutes, then:

```bash
dig +short api.relativclips.com          # should print the Elastic IP
curl -I https://api.relativclips.com/health
curl -fsS https://api.relativclips.com/health
```

Caddy will issue the Let's Encrypt certificate on the first HTTPS request. If
it fails, check ports 80/443 in the security group and that no other process is
bound to them (`sudo ss -lntp | grep -E ':80|:443'`).

5. Stop the old tunnel so it cannot silently take traffic again:

```bash
# Laptop / old VPS
sudo systemctl stop cloudflared
sudo systemctl disable cloudflared
```

Windows:

```powershell
Stop-Service cloudflared
Set-Service cloudflared -StartupType Disabled
```

6. In Vercel → Project → Settings → Environment Variables, set:

```
BACKEND_BASE_URL=https://api.relativclips.com
NEXT_PUBLIC_API_URL=https://api.relativclips.com
```

Redeploy the frontend. Then test from a phone on cellular data (not office
Wi-Fi):

- `https://relativclips.com` loads.
- Sign up / log in works.
- A real YouTube URL produces clips.
- A clip plays and downloads.

After 24 hours of stability you can turn the Cloudflare proxy back on (orange
cloud) with SSL/TLS mode **Full (strict)**. For launch week, DNS-only has fewer
moving parts; add WAF/rate limiting after the core path is stable.

---

## 4. Make it reliable (do this on Day 1–2)

### Process supervision

Already in place:

- Docker `restart: unless-stopped` on every service.
- Docker `live-restore: true` (containers survive a daemon restart).
- 4 GB swap on an 8 GB box.
- Caddy and container health checks.

Add:

- **CloudWatch alarm** `StatusCheckFailed_System` → action **Recover this
  instance**. This moves the instance to healthy hardware automatically.
- **CloudWatch alarm** `StatusCheckFailed_Instance` → **Reboot**.
- **CloudWatch alarm** `CPUUtilization > 80%` for 10 minutes → email/SNS.
- **UptimeRobot / Better Stack** HTTP check on
  `https://api.relativclips.com/health`, keyword `healthy`, 1–5 minute
  interval, alert to email + Telegram.

### Backups

- **EBS:** AWS Backup plan, daily at 03:00 UTC, retention 7 days, on the
  instance's root volume. Test a restore to a temporary instance once.
- **Supabase:** confirm daily backups on your plan. On launch week, also take a
  weekly logical dump to S3:

```bash
# pg_dump needs the libpq scheme, not +asyncpg
PG_URL="${DATABASE_URL/+asyncpg/}"
pg_dump "$PG_URL" --no-owner --format=custom \
  | gzip \
  | aws s3 cp - "s3://relativ-backups/db/$(date -u +%F).dump.gz"
```

- **Env/secrets:** store `.env.server` in SSM Parameter Store as a
  `SecureString` (or 1Password). If the instance dies, you need the secrets,
  not just the code.
- **Test the restore.** A backup you have not restored is a hope, not a backup.

### Cost and abuse guardrails

- AWS Budgets alert at **$50/month** (or your credit burn target).
- Anthropic hard cap at **$50/month**; RunPod/JarvisLabs caps at $20/month.
- Cloudflare rate limiting (or app-level `slowapi`) on:
  - `/api/v1/auth/*` — 10/min/IP
  - `/upload` — 5/hour/IP
  - `/api/v1/process/*` and `/process/*` — 10/hour/user
- Keep `MAX_CONCURRENT_TASKS=1` on the 8 GiB box. A queue with an honest ETA is
  better than an OOM kill.
- `FILE_RETENTION_HOURS=168` (7 days) plus a daily disk check; alert at 80%.

### Error visibility

- Add **Sentry** to FastAPI and Next.js (`sentry-sdk`, `@sentry/nextjs`). Without
  it you will learn about failures from users.
- Keep structured logs: `docker compose logs -f --tail=100 backend`.
- Add a simple **status page** (Better Stack/Instatus free tier) pointing at
  `/health`. On launch day, a status page is cheaper than replying to every
  "is it down?" message.

---

## 5. Fix the product, not everything

You have one week. The goal is not "no flaws"; it is "a stranger can pay and
get a clip without you touching the server."

### Triage rules

| Priority | Definition | Launch week |
|---|---|---|
| **P0** | Data loss, auth bypass, payment failure, core flow broken, secret leak, runaway cost | Fix or disable before launch. |
| **P1** | User can recover but may give up: stuck queue, unclear error, mobile layout, missing email, >3 min render with no ETA | Fix only if <1 day. Max 10 total. |
| **P2** | New features, redesigns, animations, refactors, "would be nice" | Ignore until after launch. |

Write the P0/P1 list in one file (`LAUNCH-BLOCKERS.md`) and cap it at 10 items.
If it does not stop a stranger from paying and getting a clip, it waits.

### Security issues found in this pass

Fixed in the same commit as this runbook:

- Public `/debug/*` routes (including `/debug/test-clip`, which spawns yt-dlp,
  and `/debug/check-setup`, which lists cookie names).
- Public legacy `/admin/git-pull`, `/admin/install-deps` (arbitrary
  `pip install` = remote code execution), `/admin/upgrade-ytdlp`,
  `/admin/cache/clear`.
- Public `/api/v1/debug-db` returned the DB host, username, password length,
  and password prefix/suffix. It now returns only `{"db_available": ...}`.
- Public `/clips` list and `/clips/{filename}` file serving.
- Public `/api/v1/tasks/recent`, `/smoke-test-llm`, `/cookie-status`,
  `/proxy-status`, `/llm-status`, `/cost-status`, `/vram`.
- CORS no longer trusts any `*.vercel.app` origin with credentials.

These routes are now **fail-closed** (404) unless `ENABLE_OPS_ROUTES=1`; in
production they additionally require `X-Ops-Token` matching `OPS_TOKEN`. Keep
both unset on the public box.

Still to review after launch (P1, not blockers if IDs are unguessable):

- `/download/{clip_id}` without a signed ticket, `/status/{task_id}`,
  `/logs/{task_id}`, and thumbnail routes are unauthenticated. Add ownership
  checks or require a signed ticket/session.
- Add rate limiting at the edge or app layer.
- Run `pip-audit` and `npm audit`; patch only critical/high findings.

### Product checks before launch

- [ ] Signup → email verification → login works with a fresh inbox.
- [ ] Password reset works.
- [ ] Upload and YouTube URL both produce clips.
- [ ] Clip play/download works on iOS Safari and Android Chrome.
- [ ] Payment checkout + webhook + credit balance work end to end (test mode,
      then one real low-value transaction).
- [ ] Admin login + 2FA works; normal users cannot reach `/api/v1/admin/*`.
- [ ] Error states: no credits, YouTube blocked, render failed, queue full.
- [ ] Privacy policy and Terms are linked in the footer.
- [ ] Support email/Discord is visible.
- [ ] Data deletion request path exists (even if manual).

---

## 6. The 7-day plan

### Day 1 — Stabilize the origin

- Apply the ops-route security patch.
- Launch EC2 with the corrected size/disk.
- Deploy, cut DNS, stop the tunnel.
- Verify a real YouTube job from a phone on cellular.
- **Done when:** `https://api.relativclips.com/health` is 200 from outside,
  and the frontend can run one job end to end.

### Day 2 — Reliability drills

- Reboot the instance; confirm the stack returns without intervention.
- Kill the backend container; confirm Docker restarts it.
- Restore yesterday's EBS snapshot to a temporary instance; confirm data.
- Load test: 10 queued jobs, watch RAM/disk/CPU; confirm the queue does not
  OOM the box.
- Set CloudWatch alarms, UptimeRobot, AWS Budgets, cost caps.
- **Done when:** you have personally broken and recovered the server.

### Day 3 — Product blockers

- Put 5 real people in front of the product (not friends who will be nice).
- Fix the top 3 P1s only.
- Test payment/auth/email end to end.
- Add honest error states and queue ETA.
- **Done when:** a stranger can finish the core flow without your help.

### Day 4 — Security, legal, abuse

- Rotate keys that were ever shared in chat/screenshots.
- Enable rate limits; verify they return 429, not 500.
- Wire privacy/TOS; add data-deletion instructions.
- Run dependency audits; patch critical/high.
- Verify no public debug/admin route responds (curl should return 404).
- **Done when:** the public surface is only the app, auth, and documented API.

### Day 5 — Onboarding and support

- Record a 60–90 second demo video.
- Add a sample project / "try this URL" path.
- Publish pricing, FAQ, status page, support channel.
- **Feature freeze at end of day.** Only P0 fixes after this.

### Day 6 — Launch rehearsal

- Tag `v1.0.0-launch`; deploy from the tag (not a dirty branch).
- Run the full launch-day checklist below.
- Do a rollback drill: previous image tag + previous commit.
- Confirm backups ran and the restore path is documented.
- Write the on-call note: who watches what, where alerts go.

### Day 7 — Launch

- Deploy nothing unless it is a P0.
- Watch `/health`, Sentry, UptimeRobot, CPU/RAM/disk, payment webhooks.
- Keep the rollback command open in a terminal.
- Collect every complaint in one list; triage after 24 hours.

---

## 7. Launch-day checklist

- [ ] `curl -fsS https://api.relativclips.com/health` → 200
- [ ] `https://relativclips.com` loads from cellular
- [ ] Signup → verify → login → job → clip → download
- [ ] Payment test succeeds; credits update
- [ ] Admin 2FA works; `/api/v1/admin/*` rejects normal users
- [ ] `curl -i https://api.relativclips.com/api/v1/debug-db` → 404
- [ ] Sentry receives a test event
- [ ] UptimeRobot is green
- [ ] EBS snapshot from last night exists
- [ ] AWS Budget + Anthropic/RunPod caps set
- [ ] Status page + support inbox live
- [ ] Rollback command tested
- [ ] Phone + laptop + one real user have tried it

---

## 8. Rollback

**Code (fast):**

```bash
cd /opt/relativ
git checkout <previous-tag-or-sha>
./deploy/aws/deploy.sh --no-pull
```

or, if the previous image still exists:

```bash
IMAGE_TAG=<previous-sha> docker compose -f deploy/aws/docker-compose.yml up -d
```

**Instance (hard failure):**

1. Restore the latest EBS snapshot to a new instance (same SG + IAM role).
2. Run `deploy/aws/user-data.sh` if the snapshot predates bootstrap.
3. Reassociate the Elastic IP with the new instance.
4. Verify `/health`, then the core flow.

**DNS fallback (last resort):**

Keep the old tunnel configuration for 48 hours but stopped. If AWS is unusable,
start `cloudflared` and point `api` back to the tunnel CNAME. This is a
temporary escape hatch, not the production plan.

---

## 9. Do not do this week

- Do not launch on the laptop Cloudflare Tunnel.
- Do not use 8 GiB of EBS or 4 GiB of RAM for this image.
- Do not open 9000, 5432, or 4416 to the internet.
- Do not put `.env` or `.env.server` in user-data, git, or a screenshot.
- Do not migrate to ECS/EKS/multi-region/microservices before launch.
- Do not add features after Day 5.
- Do not deploy `main` while it is behind `RelatiV_Piv`.
- Do not make filler commits for the contribution graph. A clean history of
  real fixes is more useful to you (and to anyone who reads the repo) than a
  green square.

---

## 10. What to do next, in order

1. Launch the EC2 instance with the corrected settings and `user-data.sh`.
2. Clone, create `.env` + `.env.server`, run `deploy/aws/deploy.sh
   --skip-public`.
3. Cut DNS, stop the tunnel, verify from cellular.
4. Set backups + alarms + budget caps.
5. Work the P0/P1 list, not the feature list.

If you want, the next commits can wire Sentry, rate limiting, and the
`/download` auth check; those are the remaining P1s from this pass.
