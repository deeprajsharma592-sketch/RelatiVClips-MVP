# Azure candidate — E2E status

Date: 2026-12-14. Frontend commit: `08b689d` (production on Vercel).
Backend image on the VM: `relativ-backend:2f5da09`.

## Verdict

The Azure candidate is healthy for **read-only smoke tests** through SSH, but it
is **not safe for a real processing E2E** yet. It shares the production Supabase
database and production R2 bucket, has no available QA credential, and a real
job would spend RunPod GPU money. A static use-case page also cannot prove the
processing pipeline; it only proves the frontend and media URLs.

No production job was submitted during this check.

## Verified

| Check | Result |
|---|---|
| VM / container | `relativ-candidate`, `Standard_B2ms`, container healthy, image `2f5da09` |
| `GET /health` | 200, `db_available: true` |
| `GET /ready` | 200 |
| `GET /api/v1/intake/counts` | 200 |
| `GET /docs` / `GET /openapi.json` | 200 |
| YouTube title probe for the selected source | 200 — “I Assembled The Asian Avengers! (ft. Kimchi & Ray)” |
| Protected process route without auth | 401, as expected |
| Network | Backend bound to `127.0.0.1:9000`; NSG exposes SSH only |
| Frontend production page | 3 real clip cards, previews and modal verified in Chromium CDP |

## Blockers before an authenticated job

1. **Shared production data.** Candidate `DATABASE_URL` and `R2_BUCKET` match
   production. A job would write production rows and objects. Use a staging
   database/schema and a staging R2 bucket or prefix first.
2. **No QA identity.** Legacy email/password login is retired (410). The browser
   uses Supabase Auth. No QA Supabase password/token is stored in the repo.
3. **Wrong public origin.** `PUBLIC_BACKEND_URL` is production
   `https://api.relativclips.com`, not the candidate. Local download tickets
   would point at the wrong host.
4. **YouTube path incomplete.** Residential downloader variables are absent and
   the cookies file is empty; yt-dlp reports JS-challenge warnings. Metadata
   resolution works; full source download is unverified.
5. **No successful output.** Two earlier authenticated local jobs returned 0
   clips. The cause is undiagnosed, so HTTP 200 is not evidence of a working
   clip pipeline.
6. **Cost.** `TRANSCRIPTION_PROVIDER=auto` with RunPod configured means a real
   job can spend GPU money. Do not run it unattended.

## Safe way to finish the E2E

1. Create staging DB/schema + staging R2 prefix and a dedicated `qa-*` Supabase
   user; confirm `/api/v1/auth/me` returns a valid creator.
2. Set `PUBLIC_BACKEND_URL` to the candidate tunnel/preview origin.
3. Add residential downloader config and a valid cookies file if YouTube source
   download is required.
4. Set an explicit transcription provider and a cost cap; keep
   `PIPELINE_MAX_CONCURRENT=1`.
5. Submit one 60–90 s speech-heavy direct-upload fixture through an SSH tunnel.
   Poll status, require **clip count > 0**, play the output, and verify the R2
   object.
6. Only then try one short YouTube source. Record the image/tag/digest and a
   rollback tag, then clean up QA rows/clips.

## Frontend E2E (already passing)

`https://www.relativclips.com/use-cases/media-entertainment`:

- no placeholder copy;
- three local posters render;
- hover loads the muted Cloudflare preview and leave clears it;
- click opens the dialog with `readyState 4`, locks body scroll and links to
  `/demos/E9P8rXGnzHc`;
- Escape closes it and restores focus to the card;
- all use-case pages, `/demos` and `/demos/E9P8rXGnzHc` return 200.

## LOQ free worker audio downloads (2026-12-16)

The older downloader could read metadata but returned HTTP 403 for the media.
From the LOQ checkout, install the tested pair into a fresh directory.

```sh
venv/bin/python -m pip install --no-deps --target .runtime/ytdlp-20261212 yt-dlp==2026.12.12 yt-dlp-ejs==0.9.0
PATH="$HOME/node22/bin:$PATH" scripts/free_worker_ytdlp.sh --version
```

Deploy the launcher, wrapper and current transcript fetcher together. Drain the
free worker and restart through `scripts/start_free_worker.sh`. Check an actual
audio download with temporary output and confirm the WAV is readable. A preview
or metadata probe alone can succeed even when the download fails. The wrapper
only affects the free worker. To roll back, move the isolated directory aside
and restart the idle worker. No Azure image or billing changes are needed.
