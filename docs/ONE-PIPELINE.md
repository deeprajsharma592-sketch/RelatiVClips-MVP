# One pipeline — architecture & runbook

Everything RelatiV needs to run is one Docker Compose stack on the server, plus
one optional outbound step from the laptop (the Cloudflare tunnel). One command
deploys it; one command checks it.

```
                        Internet
                           │
                     ┌─────▼─────┐
                     │   Caddy   │  80/443, TLS, routing
                     └──┬─────┬──┘
        relativclips.com│     │ api.relativclips.com
                  ┌─────▼──┐ ┌▼────────┐
                  │frontend│ │ backend │  FastAPI
                  │Next.js │ │ :9000   │
                  │ :3000  │ └──┬───┬──┘
                  └────────┘    │   │
             /api/proxy ────────┘   │
                                    ├── db (Postgres)      accounts, campaigns, outreach, feedback
                                    ├── bgutil :4416       YouTube PO tokens
                                    └── volumes           outputs/ temp/ cache/ chroma/
```

Inside the backend, the clip pipeline is one deterministic chain:

```
download → transcript → segment → moments → director/LLM selection → critic loop
        → Hyperframes/render → captions burn-in → outputs/*.mp4 → signed ticket → viewer
```

## Deploy (one command)

```bash
make deploy          # or ./scripts/deploy.sh
```

It performs, in order: preflight (docker, compose v2, clean tree, secrets) →
`git pull --ff-only` → build frontend+backend → `up -d` with health-gated
startup (db → bgutil → backend → frontend → caddy) → health gate with log
dump on failure → public smoke test → summary with the built commit.

Useful variants:

| Command | Purpose |
|---|---|
| `./scripts/deploy.sh --check` | preflight only, no changes |
| `./scripts/deploy.sh --no-pull` | deploy the current checkout |
| `./scripts/deploy.sh --frontend-only` | rebuild/restart just the Next.js app |
| `./scripts/deploy.sh --skip-public` | skip DNS/TLS smoke checks |

## Health (one command)

```bash
make health          # ./scripts/healthcheck.sh
```

Checks every container state + health, backend `/health`, frontend, public
domains, disk pressure (>=90% fails), and that secret files exist. Exit code 0
means safe to leave running; wire it to cron/Uptime Kuma if you want alerts:

```
*/10 * * * * cd /opt/relativ && ./scripts/healthcheck.sh --quiet || echo "RelatiV unhealthy" | mail -s "RelatiV" you@example.com
```

## Secrets — where each one lives

| Secret | File | Used by | Rotation |
|---|---|---|---|
| `JARVISLABS_API_KEY`, `JWT_SECRET`, `DATABASE_URL`, SMTP, payments | `.env.server` (server only, gitignored) | backend container | edit + `docker compose up -d backend` |
| `NEXT_PUBLIC_SUPABASE_*` (public keys) | `.env` (server, gitignored) | frontend **build** | edit + `docker compose build frontend && docker compose up -d frontend` |
| `BACKEND_BASE_URL` | `.env` (server) | frontend **runtime** | edit + `docker compose up -d frontend`, no rebuild |
| Outreach API keys | admin console → Outreach Agent (memory only, 12 h) | backend process | paste again after restart |

Never put a key in `Caddyfile`, `docker-compose.yml`, source, or git.

## The laptop uses a Cloudflare tunnel

If the backend runs on the laptop and the VPS runs only the frontend, set
`BACKEND_BASE_URL` (VPS `.env`) to the tunnel URL. Quick tunnels
(`*.trycloudflare.com`) change on every restart, which breaks the frontend until
you update `.env` and `docker compose up -d frontend`.

**Make it stable (recommended):**

```bash
# on the laptop
cloudflared tunnel login
cloudflared tunnel create relativ-api
cloudflared tunnel route dns relativ-api api.relativclips.com
cloudflared tunnel run --url http://localhost:9000 relativ-api
```

Then on the VPS set `BACKEND_BASE_URL=https://api.relativclips.com` once. Run
cloudflared as a systemd service on the laptop so it survives reboots:

```bash
cloudflared service install       # after `tunnel create` / config, per Cloudflare docs
```

If you keep quick tunnels, the deploy script still works — just update
`.env` + restart `frontend` after each tunnel restart.

## Failure playbook

| Symptom | First check |
|---|---|
| Deploy aborts on compose | `docker compose version` → install `docker-compose-v2` |
| Deploy aborts "working tree has local changes" | commit/stash on the server, then redeploy |
| `api.relativclips.com` fails, site loads | `make logs-backend`; check `.env.server` and DB |
| Site loads, API calls fail | `BACKEND_BASE_URL` wrong / tunnel down; `docker compose logs frontend` |
| Admin panel stale | `docker compose exec frontend cat .next/BUILD_ID` vs `git rev-parse --short HEAD` |
| Clip job fails fast | `make logs-backend`; error now names the failing stage (selection/download/etc.) |
| Disk pressure | `make backup`, prune old deployments/images: `docker image prune -f` |

## Backups

```bash
make backup        # backups/relativ-db-<UTC>.sql.gz
```

Keep the last N on another machine — a laptop/VPS disk failure otherwise takes
accounts, campaigns, outreach drafts, and feedback with it.

## Range processing

Deploy the free and premium workers before the API and dashboard. Older workers can
ignore upload ranges. Update the LOQ residential downloader for faster video cuts.
Keep both standalone downloader scripts identical.

- Dashboard file uploads transfer and stage the original file. Optional integer
  `start_sec` and `end_sec` bound audio analysis and final selection. Reject invalid
  bounds or an over-limit selection before reserving credits. The worker seeks to
  the selected start, extracts mono audio for peak detection, then maps candidate
  times back to the original file for segment transcription and rendering.
- For YouTube, prefer captions or request the selected audio section. If percentage
  selection cannot resolve duration from metadata, the audio fallback can still
  fetch the full track. A failed video section download can require a full-source
  fallback on a free worker. Accurate cuts preserve audio and caption alignment.
- On an uncached LOQ request, yt-agent fetches and verifies the full source.
  FFmpeg extracts the requested range from that source. Install ffprobe to
  validate the audio track duration within 0.5 seconds. A successful process
  exit alone is insufficient. Cache hits skip the fetch. This path does not run
  when captions or cached media satisfy the request.
- Workers reuse Whisper transcripts for the same URL, role and exact range for up
  to one hour under `cache/range_transcripts`. Selection, rendering and rights checks
  still run for every request. The cache is local to each worker filesystem.
- Processing times are estimates. The worker estimate uses the selected duration
  when available, completed uploads to storage and observed pace excluding queue time.
  Compare the same source, range, clip count and settings when measuring performance.

## YouTube story recovery

If fewer distinct stories pass than requested, keep the passing stories and
try nearby transcript boundaries once for each failed selection. Check chosen
stories, including repairs, before considering reserves. An explicitly scored
reserve requires at least 45/100 for checked promotion, with a sentence-snapped
best-effort fallback (>= 40/100) only when still short of the requested count
so conversational openers do not silently starve multi-clip requests. Legacy
unscored reserves retain the existing story checks. Keep rejection notes internal
and use the checked transcript for a missing reserve headline.

The worker considers up to three
extra units within 15 seconds on either side, prioritizes the shortest valid
repair, and reruns duration, content and overlap checks without a model request.
Copyright-enabled repairs must fit the export budget and still undergo rights
review. Look for "Boundary recovery" in selection progress. No assessment or
no usable transcript means no inferred clip. Roll out to all rendering workers.

### YouTube media on LOQ

Free jobs and both authenticated residential listeners use yt-agent for all
YouTube media. Premium workers request media through the LOQ bridge.
The default format prefers HLS audio because some HTTPS audio tracks return
HTTP 403. yt-agent installs yt-dlp internally. Metadata-only duration and
storyboard lookups do not fetch media.

On a cache miss yt-agent fetches a full source, even for a short range.
The LOQ processes lock each video ID while populating the cache. FFprobe
checks video quality and audio presence. FFmpeg returns only the requested
range. Monitor cache disk usage and cold download time for long sources.
A failed source fetch ends the request without a direct downloader fallback.
When YouTube requires sign-in, LOQ returns HTTP 422 with the
`X-RelatiV-Error: youtube_sign_in` header. The worker ends the job without
retrying and directs the creator to upload the original file. Keep transient
bridge errors retryable. Update the listeners and workers together.

Run the authenticated service from the repository with backend dependencies
installed. The old Windows script filename remains for compatibility and
requires the backend package. Restart each listener when idle. Verify that
authenticated health reports downloader=ytagent and ytagent_available=true.
Check both an audio range and a video range from the premium worker with
ffprobe. Each new free job starts a fresh worker subprocess.

### Credit enforcement

Every new job reserves credits at the standard rates, including jobs from admins
and allowlisted accounts. The dashboard shows the verified balance and ledger
usage. Existing reservations settle at their original rates. Do not retroactively
charge previously exempt jobs or change admin permissions.

## Live Clip Settings

The dashboard uses the same form before and during YouTube generation. While
open, it reads the owned task’s settings every 2.5 seconds and sends only
changed fields. The API rejects the entire patch if any field has locked.
The worker reads the latest options and records the cutoff in the same
transaction. Progress percentages are informational.

| Cutoff | Settings that lock |
| --- | --- |
| Submission | Source identity, assets, clip count, copyright check and reserved credits |
| Worker claims source | Trim start and end, including percent ranges |
| Selection starts | Content niche |
| Segment preparation starts | Natural ending and blurred outro |
| First clip starts caption preparation | Caption style, language, position, accent and output size for the whole batch |
| First delivery or job completion | Destination folder |

Roll out the API and workers together before updating the dashboard. Already
running workers without a phase and local file jobs are read-only. No schema
migration is required. Verify with the task cancellation, live settings and
backfill integration tests. Check that replacement clips use the same caption
and output settings as the initial batch.

### Zoomed portraits

Frame-accurate pretrim uses CRF or CQ 14. Normalization copies compatible H.264
video only after checking dimensions, rotation, pixel format, timing and the
configured frame-rate limits. Other inputs still go through the normal encoder.
Audio normalization and transcription continue on both paths. Enlarged single
portraits use a bounded luminance adjustment before captions. The adjustment
cannot recover missing source detail. Compare a decoded crop with the original
at the same timestamp when checking for softness or compression artifacts.

### Solo framing recovery

The critic can request a new face track or a full-frame fit for individual
shot IDs. Repeated detections of one prominent face inside a blurred inset
trigger a second look at that shot. Duplicated panels and unsafe crops take
priority over zoom. The existing 5% hard clipping limit still applies.
A recut invalidates the previous shot IDs.

If the primary framing pipeline fails, the renderer checks the trimmed
landscape source for stable single-face shots. It samples faces at 6 Hz,
checks for cuts on every frame and requires a feasible crop with headroom.
Groups, ambiguous detections and protected content stay wide. The alternate
path uses the same caption projection and rendering code. Legacy FFmpeg
exports receive a decoded frame check even without a saved framing plan.

To verify locally, run the solo recovery, output audit and critic tests.
Inspect the decoded output for soft enlarged faces and caption collisions.
A clip with captions already burned into the source may need a clean master
to reframe the text correctly. The YouTube orchestrator also passes the durable
job ID through render selection so retries keep the same worker routing.

### Borderless reaction overlays

Automatic framing compares small, stable lower-corner faces across adjacent
camera cuts using the existing inset samples. When the background changes
and the face stays in place with matching texture, keep the original scene
together on those shots. An explicit layout choice still takes precedence.
Decoded panel QA also compares the interior of face crops at several scales
to catch repeated pixels when one panel is enlarged. Test these paths with
the collage detection and output audit tests under `tests/unit`.

## YouTube story selection recovery

When the director call fails or returns empty or unparseable text, the worker
checks prefiltered transcript spans against the usual window, length, overlap
and rights rules. It uses local social copy and records `llm_provider=fallback`
and best-effort counts. Complete picks recovered from a partial reply still
follow normal selection. If no span qualifies, the job stops before rendering
with `NO_COMPLETE_STORIES`. For `STORY_SELECTION_FAILED`, inspect the selection
and validation logs before rotating credentials.

## Requested clip count

The YouTube director targets exactly N primary stories (1–4). Alternates only replace
missing or failed slots. The scout and original signal candidates share a shortlist.
If selection falls short, the worker checks unused transcript passages locally,
without another model call. Repeat the check after format adjustments and deduplication
when available reserves cannot cover a shortfall. Keep complete endings within the selected range
and duration budget and marks recovered clips as best effort. If the source runs
out of usable material, keep the actual saved count and missing-slot diagnostics.

## Public clip intake and product feedback

The frontend accepts one YouTube link for clipping. The Next proxy canonicalizes
the source and validates the clip options. It rejects local clip submissions.
The separate FastAPI upload service remains available to existing clients.
Keep Edit briefs restricted to the verified tester cohort.

The dashboard no longer collects product feedback. Keep historical feedback
separate from clipping jobs, logs, taste data and AI inputs.

The Home counter and clip settings share a count of one to four. Use the
verified credit balance and current rate from the header to limit selections.
The backend performs the final admission and reservation checks.

## Account job limits and numbering

Free and Go each allow one queued or processing job per account, Pro Studio
allows two and Max allows four. These limits apply across worker pools and
workflows. Worker availability determines how many jobs render at once.
Terminal jobs release their slots. A full account receives HTTP 409 with
`ACTIVE_JOB_LIMIT` on the durable API.

Apply the startup schema patch before switching workers. New tasks store
`request_label` and `request_counters` stores the last number per workflow across all accounts.
YouTube and upload jobs share Clip#0 onward. Faceless#1 and THEdit#1 start
independent global sequences. The account lock covers the slot check, credit
reservation, counter update and task insertion. Replaying a submission key
returns the original task. Older tasks retain null labels. Use the task UUID
for lookups and authorization. Global labels are for backend tracking only.
