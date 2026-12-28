# Monid free-API footage sourcing for RelatiV Edits

Status: **optional tooling, off the render hot path** · Verified 2026-12-28 with
`monid 0.2.0` · Wallet cost of every call below: **$0.00**

This runbook covers how to pull small, tracked YouTube stills/metadata for a
script that needs footage the uploaded source lacks — without spending Monid
wallet balance and without silently reusing third-party YouTube content.

## TL;DR — what Monid's free tier actually provides

Monid's free tier is provider **`sft`** ("Simple Free Tools"), endpoint prefix
**`/free/youtube/*`**. All six YouTube endpoints are `$0` per call, `healthy`,
and share one per-workspace quota:

> **50/hour, 200/day** shared by the instagram, youtube, tiktok, x, reddit and
> linkedin tools; **300/day** shared by every sft endpoint. Per workspace.
> Public data only: a private, deleted or unavailable target is a 404.

| Provider | Endpoint | Price | Health | p50 / p95 | Input body | Returns | Used by script |
|---|---|---|---|---|---|---|---|
| `sft` | `/free/youtube/video` | $0.00 / call | healthy | 7.4s / 14.3s | `{"video": "<url-or-id>"}` | `id, url, title, text, channel{id,name,handle}, views, likes, comments, durationSeconds, postedAt, thumbnailUrl` | **yes** (metadata + thumbnail URL) |
| `sft` | `/free/youtube/search` | $0.00 / call | healthy | 10.0s / 16.5s | `{"query": "...", "limit": 1-10}` | `{query, videos:[{id,url,title,text,channel,views,durationSeconds,thumbnailUrl,...}]}` up to 10 | **yes** (`--query`) |
| `sft` | `/free/youtube/transcript` | $0.00 / call | healthy | 11.1s / 15.8s | `{"video": "<url-or-id>", "language"?: "en"}` | `videoId, language, text, segments[{startMs,durationMs,text}]` | **yes** (`--with-transcript`) |
| `sft` | `/free/youtube/channel-videos` | $0.00 / call | healthy | 9.8s / 17.5s | `{"channel": "@handle|url|UC...", "limit": 1-10}` | latest 10 videos with `thumbnailUrl` | no (discovered only) |
| `sft` | `/free/youtube/channel` | $0.00 / call | healthy | 9.6s / 15.2s | `{"channel": "@handle|url|UC..."}` | `handle, displayName, bio, followers, posts, verified, avatarUrl, url, channelId` | no |
| `sft` | `/free/youtube/comments` | $0.00 / call | healthy | 5.9s / 12.5s | `{"video": "...", "limit": 1-20}` | top 20 comments | no |

### Critical limitation: there is **no** free video, frame or thumbnail-binary endpoint

Discovery with `-t free` across "youtube", "video download", "video frames",
"thumbnail image", "short video clip", "youtube media" returned **no** `$0`
endpoint that downloads YouTube video bytes, extracts frames, or returns a
thumbnail image file. The only free YouTube media artifact is the
**`thumbnailUrl`** string returned by `/free/youtube/video` and
`/free/youtube/search` (hosted on `i.ytimg.com`). It is one still per video,
not arbitrary frames or clips.

Paid endpoints exist and are **never used** (and are refused by the script's
allowlist and `cost == 0` check):

- `everyinfra /youtube/media_links` — $0.000556/call (playback URLs)
- `mrscraper /youtube/video` — $0.001/call (thumbnails/download formats)
- `tikhub /api/v1/youtube/web_v2/get_video_streams_v3` — $0.003/call (degraded)
- `apify /streamers/youtube-scraper`, `scrapecreators /youtube/*`, `serpapi /youtube/*`, etc.
- `videonest /videos/thumbnail` is listed at $0 but only *replaces* the
  thumbnail of a video already hosted by videonest (status `unknown`); it is
  not a YouTube thumbnail/video downloader and the script ignores it.

Consequence: to place moving footage or a specific frame from a YouTube video
in an edit, the caller must supply an **authorized source file** they own or
are licensed to use (`--authorized-source`). The script then extracts frames or
a short clip locally with `ffmpeg`. It cannot and will not pull arbitrary
YouTube video bytes through Monid.

## Discovery commands

Run these to re-verify or look for new free media endpoints:

```bash
NO_COLOR=1 monid tags
NO_COLOR=1 monid discover -q "youtube video" -j -l 25 -t free
NO_COLOR=1 monid discover -q "youtube download" -j -l 25 -t free
NO_COLOR=1 monid discover -q "youtube search" -j -l 25 -t free
NO_COLOR=1 monid discover -q "youtube thumbnail" -j -l 25 -t free
NO_COLOR=1 monid discover -q "youtube shorts" -j -l 25 -t free
NO_COLOR=1 monid discover -q "video frames" -j -l 25 -t free
NO_COLOR=1 monid inspect -p sft -e /free/youtube/video -j
NO_COLOR=1 monid inspect -p sft -e /free/youtube/search -j
NO_COLOR=1 monid inspect -p sft -e /free/youtube/transcript -j
NO_COLOR=1 monid balance   # check wallet before/after; free calls must not move it
```

Only inspect/run endpoints whose `price.amount.value` is `0` and/or `tags`
contains `free`. `monid discover` defaults to hiding outage endpoints; `-u`
includes them.

### Verified free calls on 2026-12-28

| Call | Run id | Status | Cost | Notes |
|---|---|---|---|---|
| `sft /free/youtube/video` `{"video":"jNQXAC9IVRw"}` | `01MAX02QXH5ZKYXNC9D485W4E1` | COMPLETED | $0.00 | 5.8s; returned `thumbnailUrl` on `i.ytimg.com` |
| `sft /free/youtube/search` `{"query":"ocean waves","limit":3}` | `01MAX02QWCBTHDP3720HDHPVNS` | COMPLETED | $0.00 | 6.8s; 3 hits with thumbnails |
| `sft /free/youtube/transcript` via `--with-transcript` | `01MAX06QMJ5ZMFGAJSHK5QT99X` | COMPLETED | $0.00 | saved `transcript.json` (language `en`) |
| `sft /free/youtube/video` via script | `01MAX06GXHREAXANX9ZYNFYH0V` | COMPLETED | $0.00 | metadata + thumbnail (15796-byte WebP) |
| Wallet `monid balance` | — | — | — | `$0.65` before and after |

Lifecycle example for one video:

```bash
NO_COLOR=1 monid run -p sft -e /free/youtube/video \
  -i '{"video":"jNQXAC9IVRw"}' -w -j
```

Response shape (COMPLETED): `output` has the video fields; top-level `price`
and `cost` are `{"value":0,"currency":"USD"}`, `providerResponse.httpStatus` is
200, `runId` is recorded.

## CLI: `scripts/fetch_monid_footage.py`

Stdlib-only wrapper. It only calls the three allow-listed `sft /free/*`
endpoints above, verifies the returned `cost`/`price` is zero, downloads only
https images from `i.ytimg.com`/`img.youtube.com`/`i9.ytimg.com`, enforces
`--max-bytes`, and writes/updates `<out>/manifest.json` after every asset.

```bash
# Metadata + thumbnail via Monid free (default out: temp/monid_footage)
python3 scripts/fetch_monid_footage.py --video "https://www.youtube.com/watch?v=jNQXAC9IVRw"

# Search free endpoint, pick the first hit, also save transcript
python3 scripts/fetch_monid_footage.py --query "ocean waves" --pick 1 --with-transcript

# Transcript in a specific caption language, custom output dir
python3 scripts/fetch_monid_footage.py --video jNQXAC9IVRw --with-transcript --language en \
  --out temp/monid_footage

# Extract a 1.5s clip from a file the creator owns/ is licensed to use
python3 scripts/fetch_monid_footage.py --video jNQXAC9IVRw \
  --authorized-source /path/to/owned.mp4 --start 0.5 --end 2.0 --out temp/monid_footage

# Extract 4 evenly spaced JPEG frames across [1s, end] from an authorized source
python3 scripts/fetch_monid_footage.py --video jNQXAC9IVRw \
  --authorized-source /path/to/owned.mp4 --start 1 --end 6 --count 4

# Opt-in public oEmbed + i.ytimg.com fallback if Monid metadata fails
python3 scripts/fetch_monid_footage.py --video jNQXAC9IVRw --public-fallback
```

Flags: `--video URL|ID`, `--query TEXT` (mutually exclusive), `--pick N`,
`--out DIR` (default `temp/monid_footage`), `--start/--end` (clip or frame
window seconds), `--count N` (frames, 1–240), `--authorized-source PATH`,
`--max-bytes N` (default 25 MiB per file), `--with-transcript`, `--language XX`,
`--public-fallback` (off by default), `--monid-bin` (default `$MONID_BIN` or
`monid`), `--timeout` (default 90s).

Failure behaviour:

- `--start/--end/--count` **without** `--authorized-source` exits 2 with:
  *"Monid's free tier has no YouTube video-download or frame-extraction
  endpoint. Frames/clips can only be extracted from a caller-provided
  authorized file: pass --authorized-source PATH…"*
- `--authorized-source` without `--start/--end/--count` exits 2.
- A missing/failed Monid CLI or endpoint exits 2 with a clear message; pass
  `--public-fallback` to use YouTube's public oEmbed + `i.ytimg.com` thumbnail
  instead (still $0, opt-in only).
- `--max-bytes` overflow aborts the download and deletes the partial file.
- TLS uses the verified default context, then the OS CA bundle
  (`/etc/ssl/cert.pem`, etc.) on bare Pythons with no certifi bundle.

### Output layout

Inside `--out` (default `temp/monid_footage`, git-ignored):

```
manifest.json                 deterministic sorted-keys JSON + trailing newline
metadata.json                 Monid /free/youtube/video output (or oEmbed fallback)
search.json                   Monid /free/youtube/search output (when --query)
transcript.json               Monid /free/youtube/transcript output (when requested)
thumbnails/<video_id>.<ext>   image from thumbnailUrl (extension follows Content-Type; often .webp)
clips/<stem>_<start>-<end>.mp4   authorized-source clip (H.264/AAC, faststart)
frames/<stem>_frame_NNN_<ts>s.jpg authorized-source frames
```

`local_path` in the script manifest is repo-root-relative when `--out` lives
inside the repo (so `footage_library` can validate it directly), otherwise it
is an absolute path. Nothing downloaded is committed.

### Manifest schema

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-28T00:18:37Z",
  "license_note": "YouTube content — user must confirm rights/ownership before use",
  "rights_confirmed": false,
  "assets": [
    {
      "asset_id": "ft_74a739d92e94",
      "kind": "thumbnail",
      "source_url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
      "source_video": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
      "provider": "sft",
      "endpoint": "/free/youtube/video",
      "attribution": "YouTube — jawed — Me at the zoo",
      "title": "Me at the zoo",
      "local_path": "temp/monid_footage/thumbnails/jNQXAC9IVRw.webp",
      "t0": null,
      "t1": null,
      "size_bytes": 15796,
      "sha256": "09473eb7…f3d0d84946a",
      "fetched_at": "2026-12-28T00:18:31Z",
      "license_note": "YouTube content — user must confirm rights/ownership before use",
      "rights_confirmed": false,
      "rights_confirmed_at": null,
      "rights_confirmed_by": "",
      "extra": {"video_id": "jNQXAC9IVRw", "thumbnail_url": "https://i.ytimg.com/…"}
    }
  ]
}
```

- `asset_id` = `ft_<sha1(source_url|kind|t0|t1)[:12]>` — deterministic and
  upsert-friendly.
- `kind` ∈ `metadata`, `search_results`, `transcript`, `thumbnail`, `clip`,
  `frame`.
- `provider` / `endpoint` are `sft /free/youtube/*` for Monid assets,
  `youtube_public / oembed` for the opt-in fallback, `local_authorized /
  local_authorized:ffmpeg_*` for caller-provided source extraction.
- JSON is written with `sort_keys=True`, `indent=2`, `ensure_ascii=False` and
  assets sorted by `(asset_id, local_path)`.

## Library: `backend/services/footage_library.py`

Pure stdlib, **no network calls**, used by backend/asset flows to cache and
police assets.

| Function | Purpose |
|---|---|
| `register_asset(manifest_path, *, source_url, provider, endpoint, attribution, local_path, t0=None, t1=None, license_note=None, rights_confirmed=False, base_dir=None, allowed_roots=None, kind="clip", ...)` | Validates `local_path` against allowed roots, hashes metadata, upserts asset into deterministic manifest. Stores path relative to `base_dir` when inside it, else absolute. |
| `validate_asset_path(local_path, *, base_dir=None, allowed_roots=None, must_exist=False)` | Resolves symlinks and requires the target inside `<base>/temp`, `<base>/uploads`, `<base>/outputs` (or explicit extra roots). Raises `FootagePathError`. Rejects `..`, absolute outside paths, root dirs themselves, NUL bytes, and symlink escapes. |
| `load_manifest(path, missing_ok=True)` / `list_assets(path)` / `get_asset(path_or_manifest, asset_id)` | Read the manifest (missing → empty manifest), deterministic ordering. |
| `save_manifest(path, manifest)` / `dumps_manifest(manifest)` | Atomic deterministic write (`sort_keys`, sorted assets, trailing newline). |
| `confirm_rights(manifest_path, asset_id, *, confirmed=True, confirmed_by="", confirmed_at=None)` | Human/API confirmation or revocation; stamps `rights_confirmed_by/at`. |
| `usable_in_render(asset, allow_unconfirmed=False, *, env=None)` | **The render safety gate.** True only if `asset["rights_confirmed"] is True` (and `local_path` non-empty), or explicit opt-in via `allow_unconfirmed=True`, or `RELATIV_FOOTAGE_ALLOW_UNCONFIRMED=1`. Missing/invalid assets are always blocked. |
| `filter_usable(assets, allow_unconfirmed=False, *, env=None)` | Subset cleared by the gate. |
| `make_asset_id(source_url, kind, t0, t1)` / `env_allow_unconfirmed(env=None)` / `allowed_roots(base_dir, extra_roots)` | Helpers. |

`ALLOWED_ROOT_NAMES = ("temp", "uploads", "outputs")`; `base_dir` defaults to
the repository root. The repo root itself, `scripts/`, `docs/` etc. are **not**
valid media roots.

## Rights safety rule (non-negotiable)

1. **Never silently use third-party YouTube footage or thumbnails.** Every
   video, thumbnail and transcript fetched from Monid is third-party YouTube
   content owned by its creator; Monid returns public data, not a license.
2. Every fetched asset starts with `rights_confirmed: false` and
   `license_note: "YouTube content — user must confirm rights/ownership before use"`.
3. Rendering must check `usable_in_render(asset)` and skip/error on
   unconfirmed assets. `allow_unconfirmed=True` (or
   `RELATIV_FOOTAGE_ALLOW_UNCONFIRMED=1`) is an explicit operator/creator
   opt-in for a specific workflow, never a default and never enabled in
   production env templates.
4. Confirmation must come from a human/API flow (e.g. Studio toggle “I own
   this or have a license to use it”) calling `confirm_rights(...)` with
   `confirmed_by`; it is per asset and can be revoked.
5. Attribution (`YouTube — <channel> — <title>`, source URL, provider,
   endpoint) is retained in the manifest and must be carried into the asset
   library metadata so credit/caption policies can surface it.
6. Do not use this tooling for YouTube uploads or auto-posting flows; the
   YouTube upload consent rules in `AGENTS.md` still apply.

## Integration sketch (cue `asset_id`s)

The edit document / brief already references b-roll by Asset Library id
(`brief.broll[].asset_id`, materialised into
`meta.style_overrides.broll_cutaways[].{id, src, label, mode, t0, t1, muted}`
by `backend/pipeline/edit_stages.py::brief_cutaways`). Footage library assets
plug into that same id slot without changing the renderer contract.

1. **Offline / draft prep** (optional, explicit user action):
   - `scripts/fetch_monid_footage.py --video … --out temp/monid_footage`
     (metadata, thumbnail, transcript) and/or
     `--authorized-source owned.mp4 --start … --end …` (clip) or `--count N`
     (frames).
   - Copy the chosen file(s) under `uploads/` or `outputs/` (allowed roots),
     then `register_asset(...)` into the footage manifest (or have the asset
     service upsert its own manifest with the same schema), passing
     `source_url`, `provider`, `endpoint`, `attribution`, `t0`/`t1`,
     `license_note` and the sha256/size from the fetch manifest.
2. **Rights confirmation**:
   - Creator reviews the fetched still/clip + attribution in Studio and
     confirms ownership/license → `confirm_rights(manifest_path, asset_id,
     confirmed_by=<user id/email>)`. Without this the asset stays blocked.
3. **Script cue**:
   - Add `{"asset_id": asset_id, "t0": 4.0, "t1": 6.0, "mode": "fullscreen",
     "label": "…"}` to `brief.broll` (or the cue's asset id field) only for
     assets returned by `filter_usable(list_assets(manifest_path))` (default
     `allow_unconfirmed=False`).
   - `brief_cutaways()` turns it into `broll_cutaways` entries with
     `src == asset_id`; the render worker resolves the id through the
     owner-checked Asset Library as usual. No client paths are exposed.
4. **Render gate**:
   - Before dispatch, resolve each cue's asset record from the manifest/asset
     library and call `usable_in_render(asset, allow_unconfirmed=False)`. If
     false, drop the cutaway (or return a 422 asking the creator to confirm
     rights) rather than silently rendering third-party content.
   - Only the explicit env opt-in `RELATIV_FOOTAGE_ALLOW_UNCONFIRMED=1` (or an
     API-level `allow_unconfirmed=True` from an authorized user action) may
     bypass the gate; log it with the asset id and attribution.
5. **Attribution**:
   - Keep `attribution` and `license_note` on the asset record, and pass the
     attribution into any export credits/manifest so it is not lost even when
     the render is allowed.

## Verified tests

```bash
PYTHONPATH=. <repo>/.venv_edit/bin/python -m pytest tests/edit_engine/test_footage_library.py -q
# 5 passed: manifest register/list/load + upsert, path-root guard (.., absolute,
# symlink escape, missing file, explicit extra roots), rights gate (default
# block, allow_unconfirmed, env opt-in, confirm/revoke), deterministic JSON.

python3 scripts/fetch_monid_footage.py --help
```

Live smoke (2026-12-28, outputs under `/tmp`, not committed): metadata +
thumbnail + transcript for `jNQXAC9IVRw` succeeded via free endpoints ($0);
clip and 3-frame extraction from a generated authorized test source succeeded;
`--start/--end` without `--authorized-source` exited 2 with the limitation
message; `--public-fallback` with a missing Monid binary produced oEmbed
metadata + `i.ytimg.com` JPEG ($0). `monid balance` stayed `$0.65`.
