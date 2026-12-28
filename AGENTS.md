# AGENTS.md — RelatiV agent guide

Canonical instructions for AI coding agents working in this repository.
Last reviewed: 2026-12-28.

Deep-dive references live in `docs/`, `OPERATIONS.md`, and `deploy/`. When code,
commands, or deployment change, update this file in the same commit.

## What this repo is

RelatiV (https://relativclips.com) is an AI clipping product:

```
YouTube URL / upload
  → transcription
  → moment + story selection (LLM / taste model)
  → vertical render (FFmpeg or HyperFrames edit document)
  → Clip Vault (Cloudflare R2, signed download tickets)
  → publish to YouTube, Instagram, TikTok, LinkedIn, Facebook
  → analytics + preference learning
```

It also includes a Studio editor, campaign tooling for brands/clippers, outreach,
billing, an admin console, and marketing pages.

## Repo map

| Path | What it is |
|---|---|
| `frontend-next/` | Next.js 16 App Router UI (the product + marketing site) |
| `backend/` | FastAPI API, clip pipeline, workers, database models, tests |
| `backend/pipeline/` | Download → transcript → moments → selection → render → captions |
| `backend/routers/` | HTTP surface (`youtube`, `local`, `socials`, `credits`, `editor`, `campaigns`, `admin`, …) |
| `backend/services/` | Credits, dispatch/queue, publishing, storage, transcription, auth |
| `backend/taste/` | Taste/preference prompting and clip selection |
| `composer/`, `hyperframes/` | HyperFrames edit-document composer and renderer |
| `schemas/edit.py`, `schemas/json/edit_document.schema.json` | EditDocument V1 contract, V2 model and semantic validators |
| `backend/pipeline/edit_*`, `render_qc.py`, `graphics_catalog.py` | Edit analysis stages, model profiles, cache, render caller, QC and graphic catalog |
| `backend/routers/edit_router.py`, `events_router.py` | `/api/v1/edit` routes and `/api/v1/events/{task_id}` SSE |
| `remotion-renderer/` | Remotion 4.0.551 preview/export renderer (Node 22) |
| `tests/fixtures/relativ-edit/` | Wave 0 shared Edit fixture (`edit.json`, `expected.json`, `cases.json`, `materialize.py`) |
| `docs/EDIT_API.md`, `docs/EDIT-PIVOT.md`, `docs/edit-plan/`, `docs/edit-qc/` | Edit API contract, charter, delivery plan and QC rubric |
| `deploy/` | Homelab systemd units, Azure candidate, AWS notes |
| `scripts/` | Deploy, healthcheck, quality gate, demos, maintenance |
| `docs/` | Architecture, launch, E2E, security and remediation runbooks |
| `videos/`, `LAUNCH-KIT/` | HyperFrames video projects (each has its own generated `AGENTS.md`) |

## Current stack

- **Frontend:** Next.js 16.2, React 19, TypeScript, Tailwind CSS 4,
  Framer Motion, GSAP, Lucide, Supabase auth. Lives in `frontend-next/`.
- **Backend:** FastAPI, Python **3.12**, SQLAlchemy 2 async + asyncpg, pytest.
  Entry point `backend.main:app`, default port **9000**.
- **Database / auth:** Supabase PostgreSQL and Supabase Auth. Browser API
  traffic normally goes through the same-origin proxy at
  `frontend-next/src/app/api/proxy/[...path]/route.ts`, which forwards the
  Supabase bearer token to `BACKEND_BASE_URL`. Large uploads may use the
  backend URL returned by `/api/upload-target` with the same bearer token.
- **Storage:** Cloudflare R2 is the primary clip/media store; Supabase Storage
  is the fallback. Downloads use short-lived signed tickets.
- **Media / AI:** FFmpeg, faster-whisper, RunPod serverless Whisper, YOLO,
  Claude / OpenRouter / JarvisLabs models, HyperFrames and Remotion rendering.
- **Node version:** **Node 22** is required for Remotion and HyperFrames; Node 18
  fails. It is pinned in `.nvmrc`, package `engines` (`remotion-renderer/`,
  `hyperframes/`, `frontend-next/`) and `.github/workflows/edit.yml`.
- **Infra:** Vercel hosts the frontend. As of 2026-12-15 the **public API origin
  is Azure** (`relativ-candidate`, Docker Compose backend) exposed through a
  dedicated Cloudflare Tunnel (`relativ-azure-api`, 4e61ad4c-…): `api.relativclips.com`
  → tunnel → `127.0.0.1:9000`. The LOQ homelab is no longer a public API host; it
  runs the `free` worker, the residential downloader (`:8765` local, `:8766`
  Tailscale) and the outreach agent. The old homelab tunnel (`Relati_server_`)
  still carries `loq.relativclips.com`/`relativserver.relativclips.com` and is
  the rollback target for `api.*`. Read the newest runbook before changing
  topology.

## Local setup

Frontend:

```bash
cd frontend-next
npm install
npm run dev            # http://localhost:3000
```

Backend:

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env   # fill in real values; never commit it
backend/.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 9000
```

Do **not** run uvicorn with `--reload` on a worker that may be processing jobs;
the reload supervisor kills in-flight renders.

Edit-only Python checks use the much lighter `requirements-edit-engine.txt`:

```bash
python3.12 -m venv .venv_edit
.venv_edit/bin/pip install -r requirements-edit-engine.txt
```

Remotion checks use Node 22 from `.nvmrc`:

```bash
nvm use 22
cd remotion-renderer && npm ci && npm run build
```

Frontend API calls: use `apiPath()` / `apiBase()` from `frontend-next/src/lib/apiBase.ts`.
`NEXT_PUBLIC_API_URL` is for SSR only. Browser requests go through `/api/proxy`.

## Verify before pushing

```bash
# Frontend
cd frontend-next
npx tsc --noEmit
npx eslint src
npx vitest run
npm run build

# Backend
backend/.venv/bin/python -m pytest backend/tests -q

# Edit focused suite (also run by .github/workflows/edit.yml on Python 3.12)
.venv_edit/bin/python -m pytest -q \
  backend/tests/test_edit_contract_rulings.py \
  backend/tests/test_edit_contract_fixture.py \
  backend/tests/test_edit_workspace.py \
  backend/tests/test_edit_taste.py \
  backend/tests/test_edit_taste_api.py \
  backend/tests/test_edit_d1_revisions.py \
  backend/tests/test_edit_d2_director.py \
  backend/tests/test_edit_d3_patches.py \
  backend/tests/test_edit_d4_preferences_glm.py \
  backend/tests/test_graphics_catalog.py \
  backend/tests/test_production_director.py \
  backend/tests/test_remotion_render.py \
  backend/tests/test_render_qc.py \
  tests/edit_engine/test_remotion_integration.py \
  tests/edit_engine/test_edit_events.py \
  tests/edit_engine/test_edit_stages.py \
  tests/edit_engine/test_events_router.py \
  tests/edit_engine/test_render_queue.py

# Remotion (Node 22)
cd remotion-renderer
npm ci
npm run typecheck
npm test
npm run build

# Both, CI-style
bash scripts/quality-gate.sh
```

Notes:

- `scripts/quality-gate.sh` expects `backend/.venv` and `frontend-next/node_modules`.
- Some tests need network access or paid keys (`test_e2e_youtube.py`,
  `test_claude_live.py`, LLM/RunPod tests). Skip them for ordinary changes.
- The backend suite is large; run the focused file first, then the suite when
  the change touches shared pipeline/credit/social code.
- `.github/workflows/edit.yml` runs the focused Edit suite on Python 3.12 with
  `requirements-edit-engine.txt` and FFmpeg, plus Remotion typecheck/test/build
  on Node 22.
- Shared Edit fixture commands live in `tests/fixtures/relativ-edit/README.md`;
  `scripts/edit_qc.py --doc … --video … [--evidence …]` runs the deterministic
  QC gate.

## Where to change what

| Area | Primary files |
|---|---|
| Credits / plans | `backend/services/credits.py`, `backend/services/entitlements.py`, `backend/routers/credits_router.py`, header chip in `frontend-next/src/components/dashboard/StudioHeader.tsx` |
| Publishing + calendar | `backend/routers/socials_router.py`, `backend/services/social_publishing.py`, `frontend-next/src/lib/socials.ts`, `frontend-next/src/components/dashboard/CalendarView.tsx`, `frontend-next/src/components/dashboard/SocialAccountsView.tsx` |
| Clip generation | `backend/routers/youtube_router.py`, `local_router.py`, `backend/pipeline/*`, `backend/services/dispatch.py`, `backend/worker.py` |
| Queue / workers | `backend/services/dispatch.py`, `backend/utils/task_queue.py`, `backend/utils/task_store.py`, `backend/worker.py` |
| Storage / vault | `backend/services/clip_storage.py`, `backend/main.py` (`/api/v1/vault`, download tickets) |
| Auth | `backend/services/supabase_auth.py`, `backend/routers/auth_router.py`, `frontend-next/src/lib/auth.ts`, `AuthContext.tsx` |
| Taste / feedback | `backend/taste/*`, `backend/feedback/*`, `backend/routers/taste_router.py`, `feedback_router.py` |
| Editor / HyperFrames | `composer/*`, `hyperframes/*`, `backend/routers/editor_router.py`, `frontend-next/src/app/editor`, `frontend-next/src/lib/edit-*` |
| Edit product / API | `backend/routers/edit_router.py`, `events_router.py`, `backend/pipeline/edit_*`, `edit_render.py`, `cut_mapping.py`, `render_policy.py`, `graphics_catalog.py`, `render_qc.py`, `backend/services/edit_*`, `schemas/edit.py`, `docs/EDIT_API.md` |
| Edit workspace / Player | `frontend-next/src/app/edit/`, `frontend-next/src/components/edit-workspace/`, `frontend-next/src/lib/edit-*`, `remotion-renderer/` |
| Edit fixtures / QC | `tests/fixtures/relativ-edit/`, `scripts/edit_qc.py`, `docs/edit-qc/RUBRIC.md` |
| Campaigns / clippers | `backend/routers/campaigns_router.py`, `claims_router.py`, `dashboard_router.py`, `frontend-next/src/app/campaigns`, `frontend-next/src/app/clippers` |
| Admin / outreach | `backend/routers/admin_router.py`, `outreach_router.py`, `frontend-next/src/app/admin`, `frontend-next/src/lib/admin.ts` |
| Billing | `backend/routers/billing_router.py` (Polar), `razorpay_router.py`, `frontend-next/src/lib/polar.ts` |

## Current product facts

- **Brand:** The approved static R with a dark outline and red play button lives in
  `frontend-next/public/brand/relativ-mark.svg`. Keep the light and dark wordmarks,
  browser icons, Studio icons and press downloads in sync with this artwork.
  Keep `/relativ-mark-192.png` at a stable URL with padding for circular search icons.
  The combined logo uses a 710 × 206 viewBox with the R taller than the lettering.

- **Handwriting:** Homepage and footer lettering uses the SVG paths in
  `frontend-next/public/handwriting/ink.svg` via `Handwriting.tsx`. The pre-FAQ
  link targets `/dashboard` and the footer targets the hero input `#clip-source`.
  The motto, “Clip Now” and “Thanks for scrolling” use Geist alongside animated ink.
  Keep reduced motion support.
- **Footer:** Public navigation lives in `frontend-next/src/components/Footer.tsx`.
  The clipping guide uses `/learning-center`. Keep policy links and contact in the lower row.
- **Credits:** 200 per base clip, +50 per clip for AI polish, 400 remake fee,
  400 starter credits. Pricing constants live in
  `backend/services/entitlements.py` — do not duplicate them in new UI without a
  reason. `GET /api/v1/credits` returns `balance`, lifetime `used`, rates and the
  latest 30 ledger entries.
- **Plans:** `free`, `go`, `pro`, `max` (`frontend-next/src/lib/account-plan.ts`).
  Paid plans are Polar-managed; Razorpay exists for regional checkout.
- **Polar prices and Christmas sale:** Keep USD cents in `frontend-next/src/lib/creator-pricing.ts`
  and `backend/services/entitlements.py` aligned. Go, Pro Studio and Max list at
  $11.99, $24.99 and $49.99 respectively. Only advertise recurring terms
  verified at checkout. Keep the hero sale link compact and show the copyable
  coupon only on pricing cards and in the upgrade dialog. Scale the pricing
  ornaments for phones and tablets. See `docs/POLAR-PRICING.md` for the XmasRelativ settings.
- **Social platforms:** YouTube, Instagram, TikTok, LinkedIn, Facebook.
- **Dashboard tabs:** Home, Clip Vault (`projects`), Asset library, Calendar,
  Analytics (`analyse`), Social accounts.
- **Clip Vault:** Link rendered YouTube clips to their original video at the clip start.
  Resolve each clip before grouping folders. Local uploads have no public source link.
- **Analytics:** YouTube daily reports use inclusive Pacific dates. Keep lifetime
  totals for listed uploads separate from channel reports and Instagram reach.
  Missing watch time or retention displays as unavailable. See
  `frontend-next/src/lib/analyticsDisplay.ts` and `backend/services/social_publishing.py`.
- **YouTube range limits:** For exact timestamps, check end minus start before
  reserving credits and again during processing. Keep absolute timestamps for
  clip selection. Deploy API and rendering workers together for range changes.
- **Pipeline modes:** `PIPELINE_ROLE=legacy|api|free|premium`; durable jobs are
  claimed from Postgres by pool. `PIPELINE_VERSION=2` is the 9-stage pipeline
  (default); `1` is legacy.
- **Workers:** `backend/worker.py` claims one leased job at a time and keeps
  rendering in a killable process group. Premium/free worker hosts are split in
  current deployments; do not assume every server renders.
- **RelatiV Edit:** separate upload-first talking-head editor, not Clips. Beta
  gated by email (`EDIT_BETA_GATE`, `EDIT_BETA_EMAILS`; admins always pass).
  `docs/EDIT_API.md` is the route/stage/env contract. SSE lives at
  `/api/v1/events/{task_id}`; there is no `/api/v1/edit/{clip_id}/events` route
  (`useEditFeed.ts` falls back to polling). Runs, render jobs and job ownership
  are in-process only; project revisions, sidecar QC verdicts, correction ledger,
  taste rules and preferences persist in Postgres. Sidecars enter through
  `POST /api/v1/edit/projects/{id}/revisions/{rev}/sidecar` or as a sibling
  `<output>.mp4.sidecar.json`; final approval is fail-closed on evidence only
  when `require_evidence` or `EDIT_REQUIRE_EVIDENCE=1` is set. A response
  `stages` list is nominal `EDIT_STAGE_SEQUENCE` order, not completion proof —
  use `result.timings` or events.
- **Edit models and render:** Go defaults to `deepseek-v4.1-flash-1214`
  (`EDIT_GO_MODEL → EDIT_LLM_MODEL → JARVISLABS_MODEL → 1214`; `.env.example`
  keeps `JARVISLABS_MODEL=deepseek-v4.1-flash-1017` for clip selection). The
  real `run_edit_stages` path calls the Go profile for style selection and the
  D2 story-beat director, caches the result per content/brief/model/taste hash,
  repairs one bad decision, simplifies to speaker on failure and falls back to
  the heuristic without failing A-roll. `POST /runs` loads the owner's taste
  rules and supports `use_saved_look`. Pro is disabled by default
  (`EDIT_PRO_ENABLED=0`) and uses the Anthropic Messages adapter
  (`claude-opus-5-6`); changing its model string does not switch providers and
  GLM 5.4 stays unverified/disabled except the internal opt-in
  `EDIT_GLM_TRIAL_ENABLED=1` profile (never routes to Claude).
  `EDIT_PRO_TEMPERATURE` stays unset for Opus snapshots.
  `EDIT_RENDER_ENGINE=remotion|hyperframes|ffmpeg` wins when explicit;
  production defaults to FFmpeg and Remotion needs Node 22. Final MP4s render
  only through explicit approve/clip-render calls.
- **Edit contract rulings:** `EditDocumentV2` is a V1 superset carrying
  `matte_ranges` and `hero_text`; fps is bounded 1–120; `Track.band` is explicit
  (legacy defaults by track kind only); backdrop matte requires whole-span
  accepted range coverage via `matte_covering`; B-roll cutaways stay V1 at
  z=8. `edit_cache.DEFAULT_PIPELINE_VERSION` and `edit_stages.PIPELINE_VERSION`
  are both `edit-v2-curated` (`EDIT_PIPELINE_VERSION` overrides). Open renderer
  parity items are listed in `docs/EDIT_API.md` (4-band order, no
  `matteCovering`, caption 250 px vs 22% bottom safe margin, V1 cutaway 160 ms
  fade instead of a hard cut, Remotion does not yet render
  `director_overlays`/backdrops).

## Agent working rules

1. **Check `git status` before editing.** This repo frequently carries unrelated
   WIP from parallel agents/machines. Never `git add -A`; stage only the files you
   changed. Never revert or reformat someone else's WIP.
2. **`main` is shared.** Fetch before pushing. Local `main` can be behind or
   diverged from `origin/main` because several machines push. Do not rewrite
   remote history. If your local branch is diverged and the worktree is dirty,
   cherry-pick your commit onto `origin/main` in a temporary worktree instead of
   rebasing the dirty tree.
3. **Commit style:** `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`.
   Keep commits scoped to one change.
4. **Never commit secrets or runtime data:** `.env`, `.env.server`, `.env*.local`,
   `cookies.txt`, `.residential_token`, tokens, `outputs/`, `temp/`, `cache/`,
   `logs/`, user media.
5. **Do not run paid operations unasked:** real generation jobs can spend RunPod
   GPU money and write production rows. Use focused unit tests and fixtures.
6. **Respect the API-path split.** Most routers are mounted at `/api/v1/...`.
   Core legacy routes (`process`, `upload`, `download`, `status`, `health`) also
   exist without the prefix. The Next proxy strips `api/v1` only for those core
   routes — don't "fix" it globally.
7. **Use the shared client helpers** (`lib/api.ts`, `lib/socials.ts`,
   `lib/apiBase.ts`) instead of raw backend URLs in components.
8. **Follow the existing UI language:** warm off-white surfaces (`#FAF8F3`,
   `#F6F3EC`), ink text (`#141519`), blue accent (`#2546D8`), small radii,
   tabular numerals for counts. Use Lucide icons. Keep new controls keyboard
   accessible.
9. **Database changes:** the schema is created/patched at startup in
   `backend/database/session.py` (including idempotent `ALTER TABLE`s). Be
   careful with DDL and legacy rows; add a migration-style patch rather than
   assuming a fresh database.
10. **Update docs when behavior changes.** If you alter deployment, commands,
    env vars, credits, pricing, or agent rules, update this file and the relevant
    `docs/` runbook.

## Deployment

- **Frontend:** pushing to `main` triggers a Vercel build from `frontend-next/`
  (`vercel.json`). Production is live within a few minutes.
- **Backend:** **not** deployed by Vercel. Production API runs on Azure
  (`/srv/relativ/app`, `deploy/azure/docker-compose.yml`, image
  `relativ-backend:<tag>`), with the premium worker in the same Compose project.
  `api.relativclips.com` is a Cloudflare Tunnel CNAME to the Azure tunnel
  (`relativ-azure-api`), verified by a probe appearing in the Azure backend logs
  and not the homelab. Rollback: from the homelab run
  `cloudflared tunnel route dns --overwrite-dns Relati_server_ api.relativclips.com`.
  The LOQ homelab keeps the free worker, residential downloader and outreach
  agent.
- **Health:** `GET /health` (liveness + `db_available`), `GET /ready` (readiness),
  and `GET /api/proxy/health` through the Next proxy.
- **Current ops runbooks:** `docs/PRODUCTION-HANDOFF-2026-12-12.md`,
  `docs/AZURE-CANDIDATE-E2E-STATUS.md`, `deploy/systemd/README.md`,
  `docs/ONE-PIPELINE.md`. Read the newest one before touching deployment.

## Gotchas

- Python pins matter: `numpy<2`, `av<18`, pinned `anthropic`, `yt-dlp` and the
  bgutil PO-token provider. Don't bump them casually.
- HyperFrames and Remotion need **Node 22**; Node 18 fails with
  `hyperframes_cli_unavailable`. Use `.nvmrc` (`nvm use`) and CI's Node 22 job.
  Do not trust a green run on Node 26 for renderer work before checking Node 22.
- YouTube downloads may use the residential/LoQ bridge; failures there often
  show up as generic download errors. Check `RESIDENTIAL_*`/`YTAGENT_*` config.
- Supabase auth failures usually mean the proxy is missing the bearer token or
  `BACKEND_BASE_URL` is wrong, not that the FastAPI code is broken.
- Transactional email is chosen in `backend/services/email_service.py` in this
  order: Resend (`RESEND_API_KEY`) → Postmark (`POSTMARK_TOKEN`) → SMTP
  (`SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASSWORD`) → console fallback.
  Support mail also needs `SUPPORT_EMAIL` and `EMAIL_FROM`; startup logs
  `[Email] provider=<name> from=<address>` so production can be checked without
  exposing secrets. A `console` provider means support submissions are stored
  but not emailed (the UI then offers a mailto draft).
- Some routes are intentionally fail-closed behind `ENABLE_OPS_ROUTES=1` and
  `OPS_TOKEN`; leave them closed in production.
- HyperFrames video folders under `videos/` and `LAUNCH-KIT/` have their own
  generated `AGENTS.md`. Follow those when working inside a video project; this
  root file governs the product code.
- The knowledge-graph tooling mentioned in older docs (`graphify-out/`) is not
  checked in and `graphify` is not installed. Use it only if
  `graphify-out/graph.json` actually exists.

## Keeping this file current

Update this file whenever you change:

- repo layout, stack versions, or commands;
- credits/pricing/plans or publishing behavior;
- deployment topology, health checks, or worker roles;
- agent rules.

`CODEX.md`, `GEMINI.md`, and `CLAUDE.md` are compatibility pointers to this file.

## TH1 educational edits

Use the opt-in `[TH1]` brief prefix for the server planner. The tracked skill,
fixtures and compiler are in `backend/pipeline/th1/`. TH1 requires Remotion.
Keep approved media jobs server-side and never accept catalog permissions from
browser or model output. See `docs/TH1-MEDIA.md` for local indexing, staging,
offline rendering and optional locked-camera MODNet precomposition.
