# AGENTS.md — RelatiV agent guide

Canonical instructions for AI coding agents working in this repository.
Last reviewed: 2026-12-15.

Deep-dive references live in `docs/`, `OPERATIONS.md`, and `deploy/`. When code,
commands, or deployment change, update this file in the same commit.

## What this repo is

RelatiV (https://relativclips.com) is an AI clipping product:

```
YouTube URL / upload
  → transcription
  → moment + story selection (LLM / taste model)
  → vertical render (FFmpeg or HyperFrames edit document)
  → VOD Vault (Cloudflare R2, signed download tickets)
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
  Claude / OpenRouter / JarvisLabs models, HyperFrames rendering.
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
node scripts/check-indexing.mjs

# Backend
backend/.venv/bin/python -m pytest backend/tests -q

# Both, CI-style
bash scripts/quality-gate.sh
```

Notes:

- `scripts/quality-gate.sh` expects `backend/.venv` and `frontend-next/node_modules`.
- Some tests need network access or paid keys (`test_e2e_youtube.py`,
  `test_claude_live.py`, LLM/RunPod tests). Skip them for ordinary changes.
- The backend suite is large; run the focused file first, then the suite when
  the change touches shared pipeline/credit/social code.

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
| Campaigns / clippers | `backend/routers/campaigns_router.py`, `claims_router.py`, `dashboard_router.py`, `frontend-next/src/app/campaigns`, `frontend-next/src/app/clippers` |
| Admin / outreach | `backend/routers/admin_router.py`, `outreach_router.py`, `frontend-next/src/app/admin`, `frontend-next/src/lib/admin.ts` |
| Billing | `backend/routers/billing_router.py` (Polar), `razorpay_router.py`, `frontend-next/src/lib/polar.ts` |

## Current product facts

- **Desktop profile pairing & sync** uses `/auth/desktop` after browser sign-in. Require explicit consent and matching code. Profile-only requests send display profile fields and state to the fixed loopback host. Opt-in `mode=sync` requests may include a sanitized, read-only dashboard snapshot (analytics, active jobs, social account names, scheduled posts, Vault metadata — no tokens, cookies, signed download links, or publishing authority). Keep session credentials and publishing authority in the browser.

- **Brand:** The red pixel ghost with play-button eyes lives in
  `frontend-next/public/brand/relativ-mark.svg`. Keep the light and dark wordmarks,
  browser icons, Studio icons and press downloads in sync with this artwork.
  Keep `/relativ-mark-192.png` at a stable URL with padding for circular search icons.
  Homepage and dashboard entry use `BrandEntry.tsx`. Only the ghost spins clockwise, face visible, above the fixed pixel wordmark and MAKE THAT VIDEO. Admin uses `LoadingMark.tsx`.
  Keep reduced motion static and never delay navigation for the animation.
  Use `BrandLogo.tsx` for responsive website sizing. Keep fixed-size icon exports at their native dimensions.
  The combined logo uses a 418 × 120 viewBox and the stacked version uses 858 × 1072. Regenerate with
  `python3 brand/build_logos.py` then `node brand/build_icons.cjs` (see `brand/README.md`).

- **Handwriting:** Homepage and footer lettering uses the SVG paths in
  `frontend-next/public/handwriting/ink.svg` via `Handwriting.tsx`. The pre-FAQ
  link targets `/dashboard` and the footer targets the hero input `#clip-source`.
  The motto, “Clip Now” and “Thanks for scrolling” use Geist alongside animated ink.
  Keep reduced motion support.
- **Search indexing:** Use `PUBLIC_ORIGIN` (https://www.relativclips.com) for public
  SEO metadata and sitemap URLs. Only list indexable, self-canonical pages that return
  200 directly. Keep redirect aliases such as `/changelog` out of the sitemap.
  The YouTube Shorts maker at `/tools/youtube-shorts-maker` opens a Studio draft
  with `draftUrl` so creators can review settings before submitting.
- **Editorial:** The Blog, article routes and sitemap use `frontend-next/src/app/blog/data.tsx`.
  Use 16:9 WebP covers in `frontend-next/public/blog/` for cards and social previews.
  Keep published covers, modification dates and `public/llms.txt` in sync. About uses
  the public demo catalog. Distinguish creator-supplied audience preferences from analytics.
- **Footer:** Public navigation lives in `frontend-next/src/components/Footer.tsx`.
  The clipping guide uses `/learning-center`. Keep policy links and contact in the lower row.
- **Referrals:** Dashboard invitations use the existing Supabase login. Only verified
  new users within 24 hours of signup and before tasks or prior referrals qualify.
  `REFERRAL_REWARD_CREDITS` in the API environment overrides the 200-credit default.
  See `docs/REFERRALS.md` for rollout checks and ledger semantics.
- **Credits:** All accounts, including admins and allowlisted emails, use their real credit balance.
  200 per base clip, +50 per clip for AI polish, 400 remake fee,
  400 starter credits. Pricing constants live in
  `backend/services/entitlements.py` — do not duplicate them in new UI without a
  reason. `GET /api/v1/credits` returns `balance`, lifetime `used`, rates and the
  latest 30 ledger entries.
- **Job limits:** Free and Go allow one active job per account, Pro Studio two
  and Max four. Count queued and processing jobs across clipping, Talking Head
  and Faceless together. Assign globally unique labels from one transactional counter per
  workflow only at admission. Keep UUIDs for ownership and retries. See `docs/ONE-PIPELINE.md`.
- **Plans:** `free`, `go`, `pro`, `max` (`frontend-next/src/lib/account-plan.ts`).
  Paid plans are Polar-managed; Razorpay exists for regional checkout.
- **Polar prices and Christmas sale:** Keep USD cents in `frontend-next/src/lib/creator-pricing.ts`
  and `backend/services/entitlements.py` aligned. Go, Pro Studio and Max list at
  $11.99, $24.99 and $49.99 respectively. Only advertise recurring terms
  verified at checkout. Keep the hero sale link compact and show the copyable
  coupon only on pricing cards and in the upgrade dialog. Scale the pricing
  ornaments for phones and tablets. See `docs/POLAR-PRICING.md` for the XmasRelativ settings.
- **Azure images:** When `API_IMAGE` is set it overrides `BACKEND_IMAGE` for the API only. Check both tags before deploying.
- **YouTube uploads:** YouTube scope verification requires per-upload consent. Calendar may request YouTube-native public release via
  `status.publishAt` only after explicit approval for one private upload, channel and time.
  Upload immediately and let YouTube control release. Do not add a deferred upload,
  auto-post toggle, webhook, MCP tool, agent, or public API that uploads or reads
  YouTube data. Every upload goes through `YouTubePublishDialog` →
  `POST /api/v1/socials/youtube/approvals` → `POST /api/v1/socials/youtube/publish`, and the
  worker consumes a single-use `youtube_upload_approvals` row immediately before
  `videos.insert` (`backend/services/youtube_approval.py`). Retired: `youtube_auto_upload`,
  `auto_upload_grant`, `enqueue_youtube_auto_uploads`, `studioAutoUpload`. Scopes stay
  `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
- **Social platforms:** YouTube, Instagram, TikTok, LinkedIn, Facebook.
- **Dashboard account menu:** Keep `?from=dashboard` on Profile, API access, Learning center and Help center links for the black Studio layout. Direct public visits retain site navigation.
- **Login and signup:** Use the black auth shell with the local demo montage configured in `frontend-next/src/app/(auth)/login/loginMontageMedia.ts`. Keep the reduced-motion poster.
- **Dashboard Home** uses the dark Edit theme. The development-only `/dashboard-preview` shows an interactive layout with sample metrics. The old /home-preview URL redirects there in development. The site defaults to Silver glass on solid black and warm off-white backgrounds. Appearance settings in the header, dashboard and account save explicit choices per account on this device under `relativ-appearance:<user id>` (guests use `relativ-appearance`). Classic restores the original styles including the pitch-black dashboard. Home shows inline Analytics below the composer, recent videos, three recent folders with Show more opening VOD Vault, then Social accounts. Keep analyse and socials deep links pointing to these Home sections without sidebar entries. VOD Vault opens the projects page and its chevron toggles recent folders. For Edit testers the blank area below sidebar media opens the library file picker. Hover across a thumbnail or use its arrow keys to scrub. Slash focuses the visible Home source input outside dialogs and text fields. Respect reduced motion for pointer previews and composer lighting. Use the supplied pixel marks and never count unavailable Twitch as linked. Home metrics use analyticsDisplay items for the views chart, the reported retention percentage for the animated meter and in-period uploads for the draggable thumbnail fan. Clip hover effects to each metric card. Use the supplied metric-art drawings for the blinking eye, melting watch with moving hands, TV and keys. Mask the drawing paper to transparent before tinting. Keep artwork visible at rest and limit the oversized keys behind Connections to a three-degree hover tilt. Animate on hover or keyboard focus unless reduced motion is enabled. Bring the hovered thumbnail to the front and flip it around its vertical axis with motion blur. Keep drag targets stationary. Reordering is local to the current view. Use VOD Vault for title search. Home’s Media library uses the signed-in creator’s browser Asset library for videos up to 100 MB. Direct drops are reviewed before upload and do not persist in the library. Keep preview imports in memory only. Keep the dashboard shell dark across tabs. Choose a greeting once per Home mount using local time and avoid immediate repeats in the tab. Choose one below the composer attaches a removable workflow. On desktop hover or focus, slide the workflow label left and reveal its icon on the right without sparkles. Keep the stacked phone layout and reduced-motion labels still. Keep the prompt mounted when adding files. The plus button accepts one source video, one reference video and multiple assets in a horizontally scrolling thumbnail row. The server verifies Edit access for dashboard users. Show Very soon on both Edit choices for everyone outside the tester group. Talking head drafts open the backend Edit workspace for review with their reference and B-roll. Faceless Make video submits a Standard cloud job on explicit form submission. Keep the job ID in the workspace URL and FilmMaker optional. Public clipping accepts one canonical YouTube video link and structured settings only. Keep the feedback form off the dashboard and historical feedback out of clipping jobs. The counter shares the account rates and balance with the header and the count with clip settings. Open media playback and local clip settings in dialogs. Keep both Edit routes behind their existing server access checks. Pass briefs in memory and never submit jobs on selection. The dashboard editor character uses supplied sprites in `frontend-next/public/editor-buddy/`. Keep the button at 12 fps and animate the 4.26-second white pixel cloud wipe from the upper right and lower left at display cadence. Draw the supplied red agent on a separate high-resolution canvas for the glossy finish. Keep Riv off the composer. During the transition Riv appears between the clouds, spirals into a fixed landing point and winks as the black RelatiV wordmark lands above him. Hold both for one second, then lift them before the clouds part. The desktop sidebar resizes from its right edge or with arrow keys. Double-click or Enter resets its saved width. Respect reduced motion for the wipe and the idle watch check. Open editor passes the recording in memory to Talking Head. The development preview uses a local trim view and filmstrip without AI or uploads.
- **Processing:** Launch and resume clips at `/dashboard/workspace?taskId=…` after submission. Route legacy dashboard job links there. Home offers resume links without automatically reopening jobs. Keep completed clip batches in the workspace and VOD Vault, off Home. Keep StudioSidebar on the workspace and use the shared portrait Wave for clipping, talking head and documentary processing. Show elapsed time without estimates or chat updates inside the phone. Keep the 9:16 player mounted through completion. Riv’s result cards share the phone selection by clip ID and use signed downloads. Keep the editor composer free of style controls. Stack playable clips with pending wave cards, and keep server-reported activity and timing in the resizable Riv panel.
- **Creator workspace:** For clipping, show the dark range, size and caption dialog before the cloud transition. Use font tiles for caption styles and keep the video range, destination folder, niche, clip count, caption position, accent color, finishing switches and per-user defaults always visible without an Advanced toggle. Generate opens `/dashboard/workspace` under the transition and submits with a fresh UUID. Reuse that key for bounded gateway retries to avoid duplicate reservations. Keep drafts in the signed-in dashboard layout. Clipping gets read-only status and timing updates. Workspace chat at `/api/edit/riv` is restricted to verified Talking Head and Faceless testers. Set `RIV_WORKSPACE_CHAT=off` on the server to stop inference. Only approved suggestions may reach the UI. See `docs/EDIT_API.md`. Only explicit clip settings and a canonical YouTube link reach clipping. Keep editor access gated and require confirmation before generation.
- **Weekly calendar:** Calendar, VOD Vault and Asset library share the black dashboard palette.
  WeekPlanner shows local days and hours. Dragging or tapping an unposted render
  opens the scheduling form for review. Keep scheduled videos labeled and
  YouTube uploads in the separate approval dialog.
- **Dashboard tabs:** Home, VOD Vault (`projects`), Asset library, Calendar.
  Analytics (`analyse`) and Social accounts (`socials`) are Home shortcuts.
- **VOD Vault:** Link rendered YouTube clips to their original video at the clip start.
  Resolve each clip before grouping folders. Local uploads have no public source link.
- **Analytics:** YouTube daily reports use inclusive Pacific dates. Keep lifetime
  totals for listed uploads separate from channel reports and Instagram reach.
  Show YouTube channel lifetime views separately. The upload list spans all
  YouTube dates with older pages fetched on demand via /api/v1/socials/analytics/youtube/uploads.
  Missing watch time or retention displays as unavailable. See
  `frontend-next/src/lib/analyticsDisplay.ts` and `backend/services/social_publishing.py`.
- **Copyright risk review:** Initially off for YouTube jobs. New-job Finishing switches persist per account in this browser. When enabled, review uncertain clips, cap their measured exports at 59 seconds and hold automatic uploads. Lower risk never guarantees clearance. Deploy the schema and all workers before enabling the API. Docker attempts to install YAMNet and holds checked clips for review if the model is unavailable. Other workers use `backend/.venv/bin/python -m backend.rights_setup`. See [setup and reference library](docs/COPYRIGHT-CHECK.md) for `YAMNET_PATH` and `RIGHTS_REFERENCE_FILE`.
- **YouTube latency:** Reuse existing audio for optional energy cues. A separate
  full audio fetch for captions-only sources requires both AUDIO_ENERGY_ENABLED
  and SCOUT_DOWNLOAD_AUDIO=true. Keep the latter off on normal workers. Native
  1080×1920 H.264 exports can use stream copy. See docs/WAIT-TIME-OPTIMIZATION.md
  for worker timing and rollout checks.
- **Framing QA:** Keep the 5% clipping gate, duplicate-panel rejection and per-slot
  backfill together. Run `python -m scripts.benchmark_framing --out /tmp/framing-run clip.mp4`
  with local media and optional matching ASS. See [framing and reserve checks](docs/FRAMING-QA.md)
  for retry controls, audit scope and the optional speaker benchmark. Curated edits
  reuse valid clip-relative word timings even without transcript segments.
  Keep the LOQ bridge scripts and `backend/services/loq_segments.py` in sync.
  Test fractional seeks with `backend/tests/test_loq_slice_parallel.py`.
  Preserve shot-relative detector cadence when sharing layout thumbnails. Check
  `tests/unit/test_layout_samples.py` and compare fresh export hashes for speed changes.
  Keep the reaction stage, side-by-side hosts and central caption band aligned in auto mode. Verify three-person speaker
  changes, equal rows, caption clearance and source resolution on local exports.
- **YouTube clip count:** The dashboard sends 1–4 clips. For multi-clip requests, keep adjacent stories separate during ranking. Overlap and quality checks still apply.
  If the count falls short, try nearby transcript boundaries once per failed story
  without another model call. Check chosen stories before reserves. Scored reserves
  require at least 45/100 (with a 40/100 sentence-snapped best-effort fallback when
  still short of the requested count). Keep rejection notes out of public copy and
  repairs inside the source window and copyright budget. See docs/ONE-PIPELINE.md.
- **LOQ downloads:** The free worker uses the isolated yt-dlp and EJS pair in
  `.runtime/ytdlp-20261212` with Node 22. See `docs/AZURE-CANDIDATE-E2E-STATUS.md`.
  Keep both standalone downloader scripts identical. Prefer HD over codec, probe
  default video sections with ffprobe and retain the best SD fallback during retries.
  For cold, finite audio sections, probe FFmpeg HTTP support and verify audio duration
  with ffprobe before returning the selected window. See docs/ONE-PIPELINE.md.
  Roll out to both worker pools and the residential downloader.
  Refresh dashboard credits on terminal status to show refunds and partial settlements.
- **Legacy backend upload ranges:** Send optional integer `start_sec` and `end_sec` together to
  `/api/v1/process/local`. The entire file uploads. Apply the plan limit to the selection,
  analyze its audio and use absolute file timestamps for rendering. Deploy workers before
  exposing upload ranges. See [range processing](docs/ONE-PIPELINE.md#range-processing).
- **Live Clip Settings:** Keep the dashboard and worker phase locks aligned. The API
  reads and patches owned jobs at `/api/v1/tasks/{task_id}/options`. Deploy the API
  and both worker pools together before the dashboard. See [stage cutoffs](docs/ONE-PIPELINE.md#live-clip-settings).
- **Story selection:** The requested count N (1–4) is the primary target. Keep alternates separate.
  Check for missing slots after selection and again after final formatting. Recover whole transcript
  passages within the source window and duration limits.
  Preserve honest partial results if no valid passage remains. See `docs/ONE-PIPELINE.md`.
- **YouTube range limits:** For exact timestamps, check end minus start before
  reserving credits and again during processing. Keep absolute timestamps for
  clip selection. The Whisper fallback trims audio before transcription and restores
  source timestamps on segments and words. Deploy API and rendering workers together for range changes.
  Verify running Azure containers against the release checkout with
  `bash scripts/check-range-deployment.sh` (no generation or credit use).
- **YouTube story selection:** On director errors, empty text, empty pick lists or unparseable replies,
  validate transcript reserves and use local social copy. Keep best-effort labels
  and fail with `NO_COMPLETE_STORIES` if no span qualifies.
- **YouTube verification:** After a sign-in failure, block the same owner and video for 15 minutes before reserving credits. Keep Upload available. Allowlist public status errors. See `docs/STORY-RECOVERY.md`.
- **YouTube media:** Preserve YouTube sign-in failures across LOQ as non-retryable errors. Route all media downloads through yt-agent on LOQ, including legacy segments. Premium requests use the residential bridge. Keep yt-dlp as an internal dependency. Send absolute clip bounds. The bridge requests audio-only media and short video windows even with WINDOW_FETCH_ENABLED off. Reuse verified local sources. Never start a full video download after a transcription audio failure.
  yt-agent 0.3.0 drops extra options. Apply the in-memory cookie jar and Node
  runtime in the authenticated default and window builders. Keep JS-less and
  iOS public. Pin yt-dlp and yt-dlp-ejs together in the listener venv and keep
  Node 22 on PATH. Use the listener venv for the keeper audio probe.
  On LOQ, the optional `relativ-yt-keeper.service` waits for an operator-provided
  import or dedicated browser login. Require decoded test audio via
  `scripts/yt_media_probe.py` and atomically publish the tested jar each check. A rejected session requires manual intervention.
  Never pass the live jar to a CLI. See `docs/LOQ-SESSION-SAFETY.md`.
- **LOQ failures:** Only explicit sign-in challenges map to authentication errors.
  Use numeric or callable yt-dlp retry delays in the Python adapter.
  Retry a media CDN 403 once at the job level after 30 seconds; keep
  format-unavailable terminal. Keep CDN 403, unavailable formats and removed
  videos distinct. See
  `docs/YTAGENT_SETUP.md` for the Azure CPU working-copy setting.
- **Source resolution:** YouTube downloads prefer compatible SDR streams up to 2160p, then 1440p, 1080p and 720p. Existing `YTAGENT_MAX_HEIGHT` and format overrides still apply. See [source settings](docs/YTAGENT_SETUP.md).
- **Zoom quality:** Keep pretrim at high quality. Normalization verifies packet timing before copying compatible H.264 video. Enlarged single portraits receive bounded luminance enhancement before captioning.
- **Clip title overlay:** FFmpeg renders burn each clip's `viral_title` as a bold yellow uppercase title card at top-center for the first 4.5s (`Style: Title` in `backend/captioning/ass_builder.py`). Framing caption placement and overlap dedupe must leave `Title` style events untouched. Set `title_overlay: false` to opt out; Studio remakes and caption previews pass `viral_title` too.
- **Progressive delivery:** Keep `PIPELINE_PROGRESSIVE_CLIPS=1` on workers (`deploy/azure/docker-compose.yml` sets it for `worker-premium`). Status responses expose delivered `partial_clips` while processing. Frontend status loops must pause hidden polling and refresh immediately on visibility/focus/online/pageshow (`frontend-next/src/lib/pollLifecycle.ts`).
- **Legacy FFmpeg fallback:** Cap output at 30 fps by default (`LEGACY_RENDER_FPS_MAX`) and default to `veryfast` CRF 18 (`LEGACY_RENDER_CRF`, `LEGACY_RENDER_PRESET`). Keep `FFMPEG_ENCODER` unset for auto-detection; NVENC probing uses a 256×256 yuv420p `p4` frame.
- **Reaction clips:** Preserve matching lower-corner commentary overlays across scene cuts in automatic mode. See [overlay checks](docs/ONE-PIPELINE.md#borderless-reaction-overlays).
- **Solo framing:** Use decoded output checks and shot-specific retries for missed solo portraits and duplicated panels. Keep explicit fit and scene-preserving layouts intact. See [framing recovery](docs/ONE-PIPELINE.md#solo-framing-recovery).
- **Pipeline modes:** `PIPELINE_ROLE=legacy|api|free|premium`; durable jobs are
  claimed from Postgres by pool. `PIPELINE_VERSION=2` is the 9-stage pipeline
  (default); `1` is legacy.
- **JarvisLabs Economy:** The December 19 retirement timer is disabled. Keep the
  cumulative budget and January 1, 2027 00:00 IST safety cutoff in place.
  Use the Jarvis overlay for worker updates. When JarvisLabs L4 has no
  capacity or is exhausted and `JL_FALLBACK_RENDER_HOST` is set, Azure
  premium workers route renders over restricted SSH (`scripts/render_loq.sh`)
  to the LOQ GPU before falling back to Azure CPU. See `docs/JARVIS-RENDER.md`
  for the ₹2,000 cumulative pilot, ₹100 reserve, adaptive 90–300 second launch pause, fallback and rollback instructions.
- **Opening wipes:** Keep the bounded slide-transition probe in both shot detection
  paths, including OpenCV-only RunPod workers. Preserve short opening speakers
  across brief end-of-shot detector gaps. Run `backend/tests/test_opening_wipe.py`
  and see `docs/WAIT-TIME-OPTIMIZATION.md` before changing hold rules.
- **Framing retries:** The critic and layout policy share the conversation eligibility
  check. Use the proportion of the whole clip with unnecessary blur when evaluating
  otherwise safe portraits. Keep frame sync, containment and duplicate checks active.
  Deploy `framing/layout_policy.py` and `backend/pipeline/critic.py` together.
- **Processing reliability:** Keep caption localization and sync on both worker pools.
  Retry incomplete translations once with numbered phrases. Omit failed translations
  from partial deliveries. Track ETA deadlines per job and stage in both processing views.
  See `docs/WAIT-TIME-OPTIMIZATION.md` for offline checks.
- **Workers:** `backend/worker.py` claims one leased job at a time and keeps
  rendering in a killable process group. Premium/free worker hosts are split in
  current deployments; do not assume every server renders. A child killed by a
  signal is requeued once (up to `MAX_ATTEMPTS`) instead of failing the customer.
- **LOQ GPU pool:** two opt-in switches share one LOQ slot. `JL_POOL_LOQ=1` on the
  Azure premium worker offers even ranks and cold-start work to the LOQ GPU
  over SSH. The Tailscale bridge keeps private SHA-256 addressed hard links to
  prepared segments for up to ten minutes. Cache misses retry inline once.
  Install the LOQ receiver before updating Azure senders. Short Premium sources
  can warm L4 during selection (`JL_EARLY_WARMUP=0` disables early startup).
  `LOQ_GPU_OVERFLOW=1` lets the LOQ overflow worker render premium jobs with
  NVENC. Both use `~/.relativ-spare-gpu.lock` (shared with `scripts/render_loq.sh`)
  and require ≥5 GiB free GPU memory and <60% utilisation; otherwise they fail
  closed. Keep both at `0` to disable the pool without a rebuild.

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

- For Unified Edit, `UNIFIED_VLM_ENABLED=0` disables visual inference for new edits and restored takes. Restores must still invalidate observations for the replaced footage.
- Python pins matter: `numpy<2`, `av<18`, pinned `anthropic`, `yt-dlp` and the
  bgutil PO-token provider. Don't bump them casually.
- DeepSeek V3 (`deepseek-chat` / `deepseek-reasoner`) is retired and rejected in
  code. Use `deepseek-flash` (native), `deepseek-v4.1-flash-1017` (JarvisLabs),
  or `deepseek/deepseek-v4.1-flash-1017` (OpenRouter). Never reintroduce a V3
  slug as a default or fallback.
- HyperFrames needs **Node 22** on the backend host; Node 18 fails with
  `hyperframes_cli_unavailable`.
- YouTube downloads may use the residential/LoQ bridge; failures there often
  show up as generic download errors. Check `RESIDENTIAL_*`/`YTAGENT_*` config.
- Supabase auth failures usually mean the proxy is missing the bearer token or
  `BACKEND_BASE_URL` is wrong, not that the FastAPI code is broken.
- Transactional email is chosen in `backend/services/email_service.py` in this
  order: Resend (`RESEND_API_KEY`) → Postmark (`POSTMARK_TOKEN`) → SMTP
  (`SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASSWORD`) → console fallback.
  Help Center submits to `POST /api/v1/support/contact`. Configure `SUPPORT_EMAIL`
  (default `support@tryrelativ.com`) and a verified `EMAIL_FROM`. The API attempts
  to persist the ticket before forwarding. Only `email_sent: true` confirms provider
  acceptance. On delivery failure, open Gmail and retain the form with manual draft links. See
  [support email](docs/SUPPORT-EMAIL.md).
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

## December 16 launch operations

LOQ serializes native renders after a libc10 crash. Keep progressive publication
enabled. Cached Silero VAD inference prefers ONNX (`load_silero_vad(onnx=True)`) and is guarded by `framing/s4_speech._SILERO_LOCK`;
`PIPELINE_CLIP_PARALLELISM` gates concurrent clip renders (kept at `1` on CPU-constrained Azure jobs via `worker._render_env`),
and keep the full `framing/` package aligned with the backend checkout. Framing retries reuse workdir caches (`framing/analysis_cache.py`), pretrim/caption caches (`backend/pipeline/render_reuse.py`), and preflight sampled QA (`framing/preflight.py`, kill switches `FRAMING_PREFLIGHT_QA=0` / `FRAMING_PREFLIGHT_FAIL_FAST=0`). `framing/s9_render.py` uses subpixel `INTER_LINEAR`, half-res contrast enhancement, and overlapped decode/write threads (`FRAMING_HIGH_QUALITY_CUBIC=1` restores `INTER_CUBIC`). Azure compose sets `FRAMING_STATIC_CROP_FAST_PATH=1`. Healthy
overflow may use OVERFLOW_PREMIUM_DELAY_SECONDS=0 with the existing resource guards.
The Jarvis controller accepts JL_IDLE_PAUSE_SECONDS (default 45, launch 300).
Preserve the budget ledger. Leave automatic retirement disabled.
See docs/WAIT-TIME-OPTIMIZATION.md and docs/JARVIS-RENDER.md.

The live homepage uses HeroStudio. Keep its shared LaunchBadge and the two alternate heroes linked to /blog/relativ-2-0-launch during Open Beta.

## Premium transfer checks

Azure premium workers may prefer a measured R2 DNS answer through
`R2_UPLOAD_PREFERRED_IPV4`. See docs/WAIT-TIME-OPTIMIZATION.md for verification
and rollback. An LOQ SSH render can overlap a download while retaining the
shared GPU lock and host resource checks. Queue overflow still defers.

## Serverless pilot

The opt-in premium YouTube transport is documented in `docs/RUNPOD-RENDER.md`.
Use private GHCR package `ghcr.io/deeprajsharma592-sketch/relativ-render` with pull-only RunPod access.
Premium YouTube rendering is GPU-only in production: `RUNPOD_RENDER_ENABLED=1`,
`RUNPOD_RENDER_PERCENT=100`, `RUNPOD_RENDER_TASK_IDS` empty and
`RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK=0`. A GPU failure may fall back once to the
authenticated LOQ GPU and must otherwise fail fast and refund; never restore
Azure CPU rendering as a fallback. Surface the handler's sanitized
`output.error` instead of treating a missing `sha256` as the failure. Canary a
new endpoint or image by task ID at 0 percent first, then return to 100. Keep
the 1920-wide working copy so an 88-second clip fits the endpoint's 240-second
child limit.
Keep the render endpoint separate from WhisperX. Retry transient RunPod
status reads on the same job ID within the original deadline. Never replay
the submission on a polling error. See docs/RUNPOD-RENDER.md.
Enable JarvisLabs Whisper only
with the existing controller budget and retirement timer. The RunPod overlay
turns off Jarvis rendering. Free and upload jobs stay on their existing paths.

### Framing experiments

Keep `FRAMING_STATIC_CROP_FAST_PATH` unset in production. Test it only on
isolated renderer processes as described in `docs/RUNPOD-RENDER.md`. Preserve
subpixel tracking on moving shots and the existing safety checks for stacks.

### Clip delivery and recovery

Carry the requested count through the scout, director system prompt and response
parser. Promote checked, distinct reserves after final range and format checks.
A shortage must remain visible and refund undelivered slots. Keep diagnostics
allowlisted and free of user text. See docs/WAIT-TIME-OPTIMIZATION.md and
docs/LOQ-SESSION-SAFETY.md for worker and keeper checks.

- Studio preview uses the authenticated LOQ bridge first. Keep the private
  metadata handler in both downloader variants and deploy it before the API.
  See docs/LOQ-SESSION-SAFETY.md for retry and cache behavior.

Edit composer dictation uses browser speech recognition. Keep provisional words editable on stop and preserve typed direction across successive results.

Edit is a separate product. Use POST /api/v1/edit/jobs for uploads. Existing briefed source routes are compatibility adapters to job_kind=edit. Run backend/pipeline/take_edit.py on Azure premium workers for one complete recording, with actual account limits and credits. Never send Edit through highlight selection. Keep Edit out of Clip Vault and filter active tasks by product. Deploy workers before enabling the API.

Azure Edit uses REMOTION_CONCURRENCY=1. A plain FFmpeg fallback is not a completed Edit.

## Private Edit playground
Keep /edit/playground and POST /api/edit/playground limited to the two verified
accounts in frontend-next/src/lib/playground-access.ts independently of beta
or admin flags. Local previews stay in the browser. Only explicit director runs
send script text and style to JarvisLabs for DeepSeek or AI Gateway for GLM.
Riv GO and Faceless use the server-only RIV_JARVISLABS_API_KEY on Vercel production. Keep access tester-only. The temporary /api/edit/playground/export
route stages private media in R2 for a runtime-only LOQ worker until 2026-12-28
21:00 UTC. Free jobs preempt test renders. Never enable this test worker on boot.
See docs/EDIT_API.md and deploy/playground/.

### Temporary Riv GO session
For the same two verified users, /edit opens the LOQ test composer during the
export window. /edit?workspace=classic keeps the regular workflow available.
Riv GO selects TH1, TH2 or TH3 from speech through OpenRouter unless a tester
chooses manually. Faceless uses a selected visual mode and a supplied or generated
English script. See docs/EDIT_API.md. Keep the existing cutoff and free-job priority.
For interrupted private uploads, reattach the same recording and use Retry upload.
The owner-scoped job retains its original settings and expires after 30 minutes if unsubmitted.

### Interactive Edit Studio
Production /edit, /edit?workspace=studio and /edit?workspace=classic require
one of the two confirmed, non-anonymous accounts in playgroundAccess. Check
on the server before rendering any workspace. The legacy backend beta list
alone does not grant entry. Other visitors see the coming-soon page.

The tester /edit Edit button starts a local cut and submits the direction once.
Keep the timeline hidden during initial processing. Apply the first valid cut
as an undoable version. Later changes require review. Show elapsed time and
only estimate duration from three or more saved first cuts. Saved cuts never resubmit. Keep the interactive path independent of the
temporary LOQ renderer. With learning enabled, sync new reviews through
/api/edit/reviews and use owner-scoped creative examples in the director.
Keep previously local reviews private until Teach Riv. Deploy the RLS migration
in deploy/playground/reviews.sql before the frontend. Studio Faceless shots use
the selected recording and local script timing. See docs/EDIT_API.md for the
shared playground/shots.ts renderer and LOQ build layout.

The two verified Edit testers can open /edit?workspace=studio independently of
the temporary LOQ window. Local recordings and cut history live in per-account
IndexedDB. Preview and MediaBunny MP4 export share the same scene data and canvas
drawing code in frontend-next/src/app/edit/studio/. Keep /api/edit/director
server-gated and proposals reversible. See docs/EDIT_API.md.

Studio visual review stays local until a tester attaches six sampled frames to a
model request. Keep Riv GO as default. Riv Pro (Opus 5.6) is opt-in per session.
Motion, scene inspection and MP4 export share source-time rendering. See
docs/EDIT_API.md for browser taste storage, privacy and sampling limits.

Studio now keeps motion feedback by project type, with user overrides. Inspect
scene and MP4 export also check audio levels locally. Model context may include
review notes, never the source audio. See docs/EDIT_API.md.

Temporary Faceless narration tries free HeyGen Voice Turbo, then free Inworld
Realtime TTS-2 Flash, then free Inworld Realtime TTS-2. Do not relax account
privacy settings or switch to paid models on failure. See docs/EDIT_API.md.

### Private 2D Faceless rollout

Keep /edit/faceless and its direct provider endpoints limited to the two testers.
Apply deploy/playground/faceless_quota.sql first. Azure and Next share 36 daily
preview units per account. Do not count an Azure request twice. Private cloud
jobs run on Azure and reserve 100, 200 or 500 credits for cards, Budget or
Standard. Keep browser export available with local stills and WAV. Cloud render
rebuilds the script with FFmpeg. See docs/FACELESS-ROLLOUT.md.

### Narrated Faceless Studio
The two verified testers can create films from /edit without the temporary worker.
Keep POST /api/edit/faceless (GO planning) and /api/edit/narration (free speech)
server-gated. Configure OPENROUTER_TTS_API_KEY only as a production server secret.
Use Node 26 for authenticated realtime WebSockets. Keep the free-only provider
order and account privacy settings. New Faceless films use the browser's 2D canvas only.
WAV drafts use the browser for preview, critique and MP4 export. See docs/EDIT_API.md.
Narrated Studio projects keep the original mono PCM16 44.1 kHz WAV. Mix music
and scene effects locally for both playback and export. Keep custom Three.js
assets in sync with Studio's shot types and both director prompts.

### Recorded Remotion edits
The private Standard edit workspace (/edit?workspace=classic) reads remotion_skills
from /api/v1/edit/access. Keep this capability limited to the two Studio testers.
The durable Edit worker compiles TH1, TH2, TH3 or Faceless after transcript retiming.
Preserve the compiled plan through final export and fail on Remotion errors.
Deploy the worker image before the API advertises support. Browser Riv GO stays local.
See docs/EDIT_API.md for verification and limitations.

### Private Remotion creative controls

Recorded Edit skills use `shared/edit-library.json` for motion references.
Keep its ID order, frontend preview sheet and index synchronized. Retain clean
frames for timestamp revisions only on explicit opt-in, on the shared temp
volume, with owner checks and six-hour expiry. See `docs/EDIT_API.md` for
regeneration, storage limits, testing and rollout.

Faceless editorial collage uses frame-driven illustrations in
`remotion-renderer/src/EditorialCollage.tsx`. Keep the source footage hidden
and use transcript-backed percentages only. See `docs/EDIT_API.md`.

Faceless can place up to six owner-resolved photos by spoken keywords or
edited scene time. Keep photo IDs in the Faceless runs and out of generic
B-roll cutaways. The 3D explainer uses CPU-rendered orbit, helix and processor
illustrations. See `docs/EDIT_API.md` for matching and fallback behavior.

## Reel first cut & RelatiV Edit Dec 31 launch

Target launch date for **RelatiV Edit** (Web App) is **December 31, 2026**,
with live dogfooding of 2D Faceless stories on Instagram Reels and YouTube Shorts
starting **December 30, 2026**.

- **Dec 31 product scope (strictly separated 2-mode architecture — no mixing in frontend or backend, no 3D in Faceless):**
  - Bare `/edit` redirects to the dashboard. Faceless documentary opens `/edit/faceless` directly for verified playground testers only. Other accounts see Very soon and direct links redirect to the dashboard.
  1. **Talking Head Edits (`/edit/talking-head`):** The private integration opens the unified editor with owner-scoped jobs at `/api/v1/edit/unified`. Keep the existing founder gate, recording handoff and Classic Studio. See `docs/TALKING-HEAD-INTEGRATION.md` for staging and rollback. Classic Studio uses a local pause-trimmed base cut
     → 3 directions ranked by acquired user taste, niche and goal (backed by
     `TH1`/`TH2`/`TH3` + manual override) → 1 Remotion render. Frontend APIs:
     `/api/edit/director`, `/api/edit/reviews` (and future `/api/edit/talking-head/*`).
     Backend: `backend/routers/edit_router.py` + `backend/pipeline/{th1,th2,th3}.py`.
  2. **Faceless pipeline (tester access only):** `deepseek-v4.1-flash-1214` on
     JarvisLabs (optional Claude Sonnet 5.6 story pass) writes the viral story
     + locked visual bible + storyboard (`@saveo.house` noir/comic, `Zack D. Films`
     3D-look cutaway 2D stills, editorial collage) → 6–7 OpenRouter 2D stills
     animated in pure 2D (browser Canvas/MediaBunny at `$0` server render cost,
     Azure/LOQ Remotion fallback) + reliable TTS fallback. Drop Three.js /
     real-time 3D scenes from Faceless for now. Keep Faceless isolated under
     `/api/edit/faceless/*`, `/api/edit/narration`, and dedicated backend module
     `backend/routers/faceless_router.py` (`/api/v1/faceless/*`) +
     `backend/pipeline/faceless/` — never mix Faceless logic into Talking Head.
- **Completed (Dec 29):** Interactive Studio at `/edit?workspace=studio` now
  produces one local pause-trimmed base cut, ranks up to 3 local editing
  directions (`frontend-next/src/app/edit/studio/reel-directions.ts`) with
  instant preview/compare/apply/discard/undo/redo and MediaBunny MP4 export at
  zero AI API cost, plus stricter server validation and unit tests for
  `/api/edit/director` and `/api/edit/reviews`.
- **Remaining before Dec 31 launch (outside Siddharth's video QC):** open the
  4 founder-only gates (`playground-access.ts`, `edit_access.py` beta +
  `remotion_skills`, `deploy/playground/reviews.sql` RLS, and `/edit` entry/SEO),
  add durable quotas/credit guardrails on `/api/edit/*` (and keep `pro` Opus
  restricted), verify Vercel/Supabase/Azure rollout order and the
  `2027-01-01 00:00 IST` JarvisLabs safety cutoff, and run live authenticated
  E2E checks.
- **Saved for January 2027 (Phase 2):** VBASE-style local CLI/harness for
  on-device rendering & clipping with BYO Claude/ChatGPT auth **or** managed
  RelatiV API access under the **Riv GO** plan, plus GPU-hosted 2D image gen.
  See [the launch and test plan](docs/REELS-FIRST-CUT.md).
