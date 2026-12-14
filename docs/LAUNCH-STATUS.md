# Launch status — verified 2026-12-14

Tested: local builds + unit tests, production (Vercel) endpoints, VPS (homelab LOQ) stack,
YouTube OAuth configuration, Monid integration. Everything below was checked, not assumed.

## ✅ Verified working

### Builds & tests
- Frontend: `tsc --noEmit` clean · production build passes · StudioShowcase/HowItHelps compile
- Backend unit tests: **10/10** (Monid client mapping/gating/failover, outreach key-ring fallback)
- FeatureSection, HomeComparison, HomeFaq, RelatiVInAction, WhoCanUse: compile with reveal attributes

### Production site (Vercel — `www.relativclips.com`)
| Check | Result |
|---|---|
| Homepage | 200 |
| `/demos`, `/api/v1/health` | 200 |
| Studio slide 1 — hero-split | 200 video/mp4 (4.5MB) |
| Studio slide 2 — tracking demo ("Finding the best moments") | 200 video/mp4 (3.3MB) |
| HowItHelps — personalized / reframe-card / clipping-economy | 200 / 200 / 200 (8.3MB) |
| Hero tracking video + poster, economy poster | 200 |
| Demo gallery assets, hero-wheel images | 200 |

> Gotcha found: Vercel edge cached stale 404s for newly added videos right after deploy.
> They self-heal on revalidation; a `?cb=` query proves the file is there. Users with
> `must-revalidate` headers get the fresh response.

### Backend — homelab LOQ is the **live API host** (behind Cloudflare tunnel); Azure is the staged candidate
- Backend health 200 · frontend health 200 · all five card/hero videos present on disk
- **YouTube OAuth ready (live host)**: APIs enabled, consent screen + test users configured,
  web client created with the callback URI, `.env.server` (chmod 600) loaded,
  `youtube_oauth_ready = true`, authorize URL verified (3 scopes + offline access)
- **Monid**: CLI authenticated, skill installed, free social endpoints verified ($0), env loaded
- **Reveal system**: live in production CSS (1150ms soft ease-out values verified)

### Videos shipped
- Hero face-tracking loop (6.98s) — live as slide 2 "Finding the best moments"
- Trim/Reframe/Caption card (9s, 60fps) — live in "Less manual editing"
- Clipping economy v2 with real Clavicular/Adin Ross/Cheesur footage (15s, 60fps) — live in
  "The clipping economy"

## ❌ Left for launch (prioritized)

### P0 — blocking public launch
1. **Legal pages**: `/privacy`, `/terms`, `/cookies`, `/refund-policy`, `/security`,
   `/subprocessors`, `/dmca`, `/acceptable-use`. Plan: `docs/LEGAL-PAGES-PLAN.md`.
   Blocks Google verification + consumer-law compliance.
2. **YouTube consent E2E**: the one manual click — connect a test channel from
   `/dashboard?tab=socials`, then I verify refresh-token storage, channel detect,
   publish + analytics smoke tests (15 min).
3. **Rotate `GOOGLE_CLIENT_SECRET`** — it transited chat. Rotate in Cloud Console, then update
   `.env.server` (or use the client-JSON file method) and restart.
4. **Google app verification** — required before *all* users can connect YouTube (sensitive
   scopes). Blocked by (1); screencast script will be drafted.

### P1 — before growth
5. **Azure cutover** — `deploy/azure/docker-compose.yml` is a *candidate* (backend bound to
   `127.0.0.1:9000`, SSH-tunnel only, single-process queue gate). Until cutover, the LOQ serves
   `api.relativclips.com` — so its uptime IS production uptime. Cutover checklist:
   - Copy env: `.env.server` (GOOGLE_*, JWT, DB, SMTP) + the MONID_* lines from the LOQ `.env`
     into the Azure `BACKEND_ENV_FILE`.
   - Set `PUBLIC_BACKEND_URL`, point `api.relativclips.com` DNS/ingress at Azure, open :9000
     beyond loopback (or tunnel), then health-gate with `scripts/healthcheck.sh`.
   - Copy `cookies.txt` + `outputs/`, `temp/`, `cache/` volumes, then demote the LOQ to
     downloader-only (it keeps the GPU render + yt-dlp roles).
6. **Mobile video weight** — the economy card is 8.3MB and the mobile carousel loads videos
   with `src`. Ship a 720p/CRF-20 variant for small screens.
7. **Outreach lead-discovery worker** — Monid search → `outreach_leads` on a schedule (Azure).
8. **Backups + monitoring on production** — `make backup` (Postgres dump) + `healthcheck.sh`
   cron; ship dumps off-machine.
9. **VPS hygiene** — 3 stashes (recoverable WIP), `/tmp/relativ-untracked-backup-*` dirs,
   and the VPS checkout is behind `origin/main` (reveal commits not deployed there yet).

### P2 — post-launch
10. **Stage-split job queue** (Azure API ↔ LOQ GPU workers) — makes the two machines one
    pipeline; deferred per your call.
11. **YouTube Data API quota increase** (default 10k units/day) before scaled publishing.
12. **9:16 variants** of the hero/tracking/economy films for Reels/Shorts.
13. **Adin card sharpness** — source capture is 640×346; a facecam-era clip would be sharper.
14. **Secrets rotation** — Monid key also transited chat; rotate both after verification.

## Deployment gotchas (learned, now documented)

- Vercel edge caches 404s for newly added public files — verify with a `?cb=` query before
  assuming a deploy failed.
- Vercel is what users hit; the LOQ frontend is a mirror. Keep both, but Vercel is production
  for the UI.
- The server tree carries other agents' WIP and stashes: `stash@{0}` (sync WIP),
  `stash@{1}` (pre-deploy backup), `stash@{2}` (old master WIP). All recoverable.
