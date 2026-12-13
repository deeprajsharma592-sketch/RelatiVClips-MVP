# Monid fallbacks for the production pipeline (#1 transcript, #2 metadata)

Status: **shipped** in `28618b8` · Server enabled 2026-12-09 · Owner: pipeline

## Answer to "are YouTube transcripts good for English videos?"

Yes. YouTube's auto-captions for clear English speech are typically 95%+ word
accurate with correct word timings, and they are the same source the `sft
/free/youtube/transcript` endpoint returns. Production policy:

| Content | Primary | Monid transcript | Whisper |
|---|---|---|---|
| Clear English, local sources work | youtube_transcript_api / yt-dlp | not needed | no |
| Clear English, local sources fail (bot check / auth) | — | **yes** | no |
| Hinglish / mixed / auto-translated language | — | flag only | **yes** |
| No captions available, any language | — | no | **yes** |

Monid is a **fallback**, never the first attempt: it adds a network dependency,
its transcripts are auto-generated, and non-English quality varies (our test
video returned auto-Hindi for Hinglish audio).

## Verified API contract

```
POST https://api.monid.ai/v1/run
Authorization: Bearer $MONID_API_KEY
Content-Type: application/json

{"provider":"sft","endpoint":"/free/youtube/transcript",
 "input":{"body":{"video":"<url-or-11-char-id>"}}}
```

Response (COMPLETED): `output.segments[] = {startMs, durationMs, text}`,
`output.language`, `output.text`.

Also verified: `/free/youtube/video` → `{id,url,title,author,channel,durationSeconds}`.
Both endpoints are **$0.00 / call**; the wallet is untouched.

## Fallback chain (after change)

```
fetch_transcript()
  innertube → yt-dlp subtitles → MONID (free, if configured) → faster-whisper
```

Metadata (intake):
```
yt-dlp info → MONID /free/youtube/video (if configured and yt-dlp failed)
```

## 1. New client — `backend/services/monid_client.py`

- `monid_enabled() -> bool` — key present **and** `MONID_ENABLED` not `0`.
- `run_free(endpoint, body, *, timeout=30) -> dict | None`
  - `httpx.AsyncClient`, `Authorization: Bearer` header, no key logging.
  - Allowlist: only endpoints starting with `/free/` may be called in prod.
  - Returns `None` on timeout / non-200 / malformed JSON; never raises into the
    pipeline.
  - One retry on 429/5xx with 1.5s backoff.
- `youtube_transcript(video_id) -> dict | None` — maps to
  `{segments: [{start, end, text}], language, source: "monid"}`.
- `youtube_metadata(video_id) -> dict | None` — maps to
  `{title, duration, channel, source: "monid"}`.
- Module flag `MONID_MAX_CALLS_PER_TASK` (default 2) so a retry loop can't burn
  the free quota.

## 2. Transcript hook — `backend/pipeline/transcript_fetcher.py`

- Add `_try_monid_transcript(url, log, task_id)` next to `_try_ytdlp_transcript`.
- Call it in `fetch_transcript()` **after** innertube and yt-dlp, **before**
  `_try_whisper_transcript`.
- Accept the result only if it passes quality gates:
  - ≥ 75% duration coverage (`last.end` ≈ video duration, or ≥ 60s of text)
  - ≥ 25 segments OR ≥ 120 words
  - monotonic timestamps, no empty text blocks
- If the detected `language` is not `en*` and local sources produced nothing,
  log `source=monid lang=xx quality=low` and still use Monid **only when
  Whisper is unavailable** (faster-whisper import failure) — otherwise prefer
  Whisper.
- Log line: `[transcript] source=monid lang=en coverage=0.93 segments=214`.

## 3. Metadata hook — `backend/routers/youtube_router.py`

- Where yt-dlp `info` is fetched, on failure fill `title`, `duration`, `channel`
  from `monid_client.youtube_metadata(video_id)` before aborting.
- Never override a successful yt-dlp `info`; only fill missing/blocked fields.
- Mark `info["metadata_source"] = "monid"` for diagnostics.

## 4. Config (server `.env` only — never the repo)

```
MONID_ENABLED=1
MONID_API_KEY=monid_live_...        # server-only, gitignored
MONID_TIMEOUT_SECONDS=30
MONID_TRANSCRIPT_FALLBACK=1
MONID_METADATA_FALLBACK=1
MONID_MAX_CALLS_PER_TASK=2
```

`backend/utils/config.py`: read the five flags above with safe defaults (`0`,
30, 2). Startup log prints `[monid] configured=true transcript=1 metadata=1`
(never the key). `/health` gains `monid_configured` boolean.

## 5. Caching and cost

- Transcript cache: reuse the existing video cache dir keyed by `video_id`
  (`cache/transcripts/<id>.json`) after the first successful Monid call, so a
  retried job never calls Monid twice.
- Cost guard: endpoints must match `/free/*`; if any paid endpoint is requested,
  the client refuses and logs — no accidental wallet spend.
- Hard cap: `MONID_MAX_CALLS_PER_TASK` per job (default 2: one transcript, one
  metadata).

## 6. Tests

Unit (`backend/tests/test_monid_client.py`), httpx mocked:
- configured → returns mapped segments; disabled → returns `None` without HTTP.
- timeout / 500 / malformed JSON → `None`, no exception.
- non-`/free/` endpoint → refused.
- quality-gate function rejects short/empty/non-monotonic transcripts.

Integration (live, marked `@pytest.mark.live`, skipped unless `MONID_LIVE=1`):
- known English video → language `en*`, coverage ≥ 0.75.

Regression: existing transcript tests must pass with `MONID_ENABLED=0`
(default), proving the fallback is inert when unconfigured.

## 7. Rollout (production `main`)

1. Branch `feat/monid-fallbacks`; implement steps 1–4; tests green locally.
2. PR → `main`; merge after review.
3. Deploy to the server with flags **off** (`MONID_ENABLED=0`) — no behaviour
   change, verifies clean startup.
4. Add `MONID_API_KEY` to the server's `.env`, set `MONID_ENABLED=1`,
   `MONID_TRANSCRIPT_FALLBACK=1`; `bash scripts/stack.sh restart`.
5. Run 5–10 real jobs; watch `logs/backend.log` for
   `[transcript] source=monid` and clip quality.
6. Enable `MONID_METADATA_FALLBACK=1`.
7. Watch for 48h: Monid failure rate, average stage time, Whisper invocation
   count (should drop for English videos).

## 8. Rollback

Set `MONID_ENABLED=0` and restart. Code paths become inert; no schema or data
changes to revert. The key can stay in `.env` unused or be removed.

## 9. Risks

| Risk | Mitigation |
|---|---|
| Free endpoint rate-limits or disappears | fallback order keeps Whisper; client returns `None` |
| Auto-translated captions for Hinglish | quality gate + language rule; Whisper preferred |
| Latency (network call) | 30s timeout; only on local failure paths |
| Accidental paid calls | `/free/*` allowlist in client |
| Key leak | server `.env` only; never logged; rotate on exposure |

## Effort

| Step | Estimate |
|---|---|
| client + config | 1.5 h |
| transcript hook + gates | 1.5 h |
| metadata hook | 1 h |
| tests | 1 h |
| deploy + 10-job verification | 1 h |
