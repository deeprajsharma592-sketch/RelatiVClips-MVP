# RelatiV on AWS — one EC2 box, managed data

This folder is the production topology for launch week:

```
Cloudflare DNS (api.relativclips.com)
        │
        ▼
Elastic IP ──► Caddy :80/:443
                ├── api.relativclips.com  ──► backend  :9000
                └── relativclips.com      ──► frontend :3000
                                                │
                                                └── /api/proxy ──► backend:9000

Postgres / Auth / Storage ──► Supabase (outside EC2)
```

**Why this shape:** the EC2 box is disposable. The database and clip storage
are managed, so a dead instance can be replaced from a snapshot without losing
customer data. The only thing on the box is code, Docker images, and the local
working set.

## Files

| File | Purpose |
|---|---|
| `user-data.sh` | Paste into EC2 **User data**. Installs Docker/Compose, 4 GB swap, `/srv/relativ` dirs. Contains no secrets. |
| `docker-compose.yml` | Caddy + backend + frontend + bgutil. No Postgres container, no public 9000/5432/4416. |
| `Caddyfile` | TLS, security headers, reverse proxy. |
| `deploy.sh` | Pull, build (tagged with git SHA), restart, health gate. |

## Quick start

Full console settings, DNS cutover, backups and the 7-day launch plan are in
[`docs/AWS-LAUNCH-WEEK.md`](../../docs/AWS-LAUNCH-WEEK.md). The short version:

```bash
# On the instance
sudo -iu ubuntu          # or: sudo -iu ec2-user
git clone git@github.com:deeprajsharma592-sketch/RelatiVClips-MVP.git /opt/relativ
cd /opt/relativ

# Create the two gitignored env files (see the runbook for keys)
cp .env.example .env
cp .env.example .env.server
chmod 600 .env .env.server
$EDITOR .env .env.server

./deploy/aws/deploy.sh
```

Then verify:

```bash
curl -fsS https://api.relativclips.com/health
curl -fsS https://relativclips.com/ | head
```

## Important

- `.env.server` is backend secrets. Never put it in user-data (user-data is
  readable from instance metadata).
- `API_DOMAIN` and `WEB_DOMAIN` live in `.env`; Caddy uses them for TLS.
- `PUBLIC_BACKEND_URL=https://api.relativclips.com` must be in `.env.server`
  so signed media tickets point at the public API, not the container. Without
  it, clips fall back to the slower Vercel proxy.
- Keep `ENABLE_OPS_ROUTES=0` on the public box. If you ever need a legacy
  `/debug/*` route, set `OPS_TOKEN` and send `X-Ops-Token`; otherwise the guard
  returns 404.
- The old Cloudflare Tunnel is not part of this stack. Stop it after the DNS
  cutover.
