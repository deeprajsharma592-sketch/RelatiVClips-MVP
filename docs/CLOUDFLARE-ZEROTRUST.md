# RelatiV — Cloudflare Zero Trust: locked tunnel to the LOQ backend

> Goal: the Lenovo LOQ's FastAPI backend (`:9000`) is reachable **only** through a
> named Cloudflare Tunnel, gated by a Zero Trust Access service token. No open
> ports on the laptop, stable hostname, survives reboots.
>
> **Last updated:** Day 2 — replaces the ephemeral `trycloudflare.com` quick tunnels.

## Architecture

```
Browser ──▶ Vercel (relativclips.com)
                │  /api/proxy/*  (adds CF-Access-Client-Id/Secret server-side)
                ▼
        Cloudflare Edge ── Access lock (Service Auth policy) ──▶ named tunnel
                                                                    │ cloudflared (LOQ, Windows service)
                                                                    ▼
                                                     http://localhost:9000  (FastAPI)
```

Files involved:

| File | Purpose |
|---|---|
| `scripts/cloudflare-tunnel/setup-loq-tunnel.ps1` | One-time installer on the LOQ (service + token) |
| `scripts/cloudflare-tunnel/config.yml` | Only for locally-managed tunnels (dashboard method doesn't need it) |
| `start_tunnel_windows.bat` | Quick-tunnel fallback; starts the named service if installed |
| `frontend-next/src/app/api/proxy/[...path]/route.ts` | Injects the service token into backend calls |

---

## Step 0 — Prerequisites (one-time)

- [ ] The domain `relativclips.com` is added to your Cloudflare account
      (nameservers point at Cloudflare).
- [ ] You already created the Zero Trust org (Zero Trust → getting started wizard;
      the **Free** plan covers up to 50 users).

## Step 1 — Create the named tunnel (dashboard)

1. Cloudflare Dashboard → **Zero Trust** → **Networks → Tunnels**.
2. **Create a tunnel** → connector type **Cloudflared** → name it `relativ-loq` → **Save tunnel**.
3. Under "Install and run a connector", choose **Windows** → copy the token from the
   `cloudflared service install eyJ...` command (that long `eyJ…` string). Keep this tab open.

## Step 2 — Map the public hostname

Still in the tunnel wizard (**Public Hostname** tab):

| Field | Value |
|---|---|
| Subdomain | `loq` |
| Domain | `relativclips.com` |
| Path | *(empty)* |
| Service Type | `HTTP` |
| URL | `localhost:9000 |

Save. This creates the CNAME `loq.relativclips.com → <tunnel-id>.cfargotunnel.com` automatically.

## Step 3 — Install the connector on the LOQ

On the Lenovo LOQ (elevated PowerShell, from the repo root):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\cloudflare-tunnel\setup-loq-tunnel.ps1
```

Paste the `eyJ…` token when prompted. The script:

- downloads/locates `cloudflared.exe`
- stops any old quick-tunnel processes
- installs cloudflared as a **Windows service** (auto-start on boot)
- starts the service

Verify:

- Zero Trust → Networks → Tunnels → `relativ-loq` shows **HEALTHY**
- `curl http://localhost:9000/health` (backend is up)
- `curl https://loq.relativclips.com/health` → will return an **Access 401/redirect** at this point — that's correct, it's not locked yet but reachable.

## Step 4 — Create the Access service token

1. Zero Trust → **Access → Service Auth → Service Tokens** → **Create Service Token**.
2. Name: `vercel-relativ-backend`. TTL: no expiry (or rotate yearly).
3. **Copy both values now — the secret is shown only once:**
   - Client ID: `vercel-relativ-backend.access`
   - Client Secret: `eyJ…`

## Step 5 — Create the Access application (the lock)

1. Zero Trust → **Access → Applications → Add an application → Self-hosted**.
2. Name: `RelatiV LOQ backend`. Public hostname: `loq.relativclips.com` (path empty).
3. **Policies → Add a policy:**
   - Name: `service-token-only`
   - Action: **Service Auth**
   - Include → Selector: **Service Token** → select `vercel-relativ-backend.access`
4. (Optional) Add a second policy, action **Allow**, selector **Emails** → your email,
   so you can also open `https://loq.relativclips.com/docs` in a browser with a one-time PIN.
   Order matters: put the Service Auth policy first.
5. Save.

Now every request to `loq.relativclips.com` must present a valid service token.

## Step 6 — Configure Vercel

Vercel project → Settings → **Environment Variables** (all environments):

| Name | Value |
|---|---|
| `BACKEND_BASE_URL` | `https://loq.relativclips.com` |
| `CF_ACCESS_CLIENT_ID` | `vercel-relativ-backend.access` |
| `CF_ACCESS_CLIENT_SECRET` | *(the secret from Step 4)* |

Redeploy (env var changes require a new deployment).

The proxy route already injects these as `CF-Access-Client-Id` / `CF-Access-Client-Secret`
headers server-side (the browser never sees the secret, and the route's existing `cf-*`
strip is applied before injection so it can't be spoofed from outside).

## Step 7 — Verify end-to-end

```bash
# 1. Without a token → should be rejected by Access
curl -i https://loq.relativclips.com/health
#    expect: 401 / redirect to <org>.cloudflareaccess.com

# 2. With the token → should hit FastAPI
curl -i https://loq.relativclips.com/health \
  -H "CF-Access-Client-Id: vercel-relativ-backend.access" \
  -H "CF-Access-Client-Secret: <secret>"
#    expect: 200

# 3. Through the frontend → open https://relativclips.com and do something that
#    hits /api/proxy (e.g. load the dashboard).
```

## Locking the LOQ itself (optional but recommended)

Access only protects the tunnel path. If the LOQ is on a home LAN, keep port 9000
bound to localhost (FastAPI default) and don't forward 9000 on the router. Windows
Firewall blocks inbound by default — leave it that way.

## Operations

- **Rotate the token:** create a new service token, update Vercel, deploy, then delete the old one (zero downtime if you deploy first).
- **Tunnel down?** On the LOQ: `Get-Service cloudflared`, `Restart-Service cloudflared`, logs at `C:\Windows\System32\config\systemprofile\.cloudflared\cloudflared.log`.
- **Frontend on Vercel vs. LOQ latency:** the path is Vercel → CF edge → LOQ; expect
  +50–150 ms vs. the VPS. Move the tunnel to the Hetzner VPS (`relativ_mesh` network)
  with the same steps if that becomes a problem — hostname and token config are identical.
