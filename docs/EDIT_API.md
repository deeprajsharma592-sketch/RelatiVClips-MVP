# Edit API contract (for the GUI)

## Wave 0 scope, access and known gaps

Use the shared browser client and `apiPath()` for the backend paths below.
Every route under `/api/v1/edit` requires `get_current_user`. The workspace
checks `GET /api/v1/edit/access` before entry. Briefs, corrections and taste
rules also enforce beta membership on the server (403 for nonmembers).
The legacy run, render and media routes do **not** call that beta guard.
Run and render ids are owner-checked in process memory. A restart can lose
these lookups. The separate events router has no user dependency, including
its snapshot endpoint. Treat run ids and task ids as sensitive capabilities.

Implemented routes under `/api/v1/edit`: `/access`, `/skills` (GET),
`/faceless/prepare` (POST), `/briefs` (GET/POST),
`/{clip_id}/corrections` (GET/POST), `/taste/rules` (GET),
`/taste/rules/extract` (POST), `/taste/rules/apply` (POST),
`/taste/rules/{rule_key}` (DELETE), `/preferences` (GET),
`/preferences/look` (POST), `/preferences/look/apply` (POST),
`/preferences/reference` (POST), `/preferences/sound-cues` (POST),
`/projects` (POST), `/projects/{project_id}` (GET),
`/projects/{project_id}/revisions` (GET/POST),
`/projects/{project_id}/patches` (POST), `/projects/{project_id}/undo` (POST),
`/projects/{project_id}/revisions/{revision_id}/sidecar` (POST),
`/runs` (POST), `/runs/{run_id}` (GET), `/runs/{run_id}/cancel` (POST),
`/runs/{run_id}/document` (GET), `/runs/{run_id}/approve` (POST),
`/renders/{job_id}` (GET), `/renders/{job_id}/download` (GET),
`/cache/stats` (GET), `/matte/{content_hash}/{filename}` (GET),
`/broll/{asset_id}` (GET/HEAD), `/sfx/{sfx_id}` (GET), `/{clip_id}` (GET),
`/{clip_id}/source` (GET/HEAD) and `/{clip_id}/render` (POST).
Event streaming lives only in `backend/routers/events_router.py` under
`/api/v1/events/...`.

Known gaps and limitations:

- `useEditFeed.ts` opens `/api/v1/edit/{clip_id}/events`, which is **not**
  implemented. There is no per-clip SSE alias. The live stream is
  `/api/v1/events/{run_id}` (a render queue task uses its own task id), with
  `/snapshot` and `/stages`; the hook falls back to polling
  `GET /api/v1/edit/{clip_id}`.
- Runs, render jobs and the `_JOB_OWNERS` map are in-process only. A restart
  drops a run or render lookup even though the content cache survives.
  D1–D4 project revisions, sidecar QC verdicts, correction ledger, taste
  rules and owner preferences are persisted in Postgres. Cancel only sets an
  in-process run event; it does not delete a persisted revision.
- Sidecar evidence is accepted by `POST /projects/{project_id}/revisions/
  {revision_id}/sidecar` (persisted verdict/report) and by the render bridge
  when a sibling `<output>.mp4.sidecar.json` exists. Final approval enforces a
  valid sidecar only when the request sets `require_evidence: true` or the
  server sets `EDIT_REQUIRE_EVIDENCE=1`; the default stays permissive until the
  Remotion exporter emits measured sidecars. There is no separate stored
  approval record.
- Node 22 is required for Remotion and HyperFrames; Node 18 fails. Python 3.12
  is the supported backend runtime. `.nvmrc`, package `engines` and Edit CI
  pin Node 22.
- The renderer does not yet implement every Python/contract ruling: V2 layer
  ordering still derives a 4-band order from `(track.kind, node.kind)`,
  `edit-math.ts` has no `matteCovering`, captions reserve a different bottom
  margin, and V1 cutaways fade for 160 ms instead of hard-cutting. The
  Remotion composition does not yet render `director_overlays`/backdrop
  decisions either; the Python composer does render `director_overlays`. See
  "Document, V2 and renderer rulings" below for the handoff list.

Use synthetic fixtures for local Player development. Live provider
compatibility, restart-safe run/job persistence and measured export quality
require separate verification.

## Flow

```
POST /api/v1/edit/runs                 -> 202 {run_id, event_url, snapshot_url, poll_url}
GET  /api/v1/events/{run_id}           -> text/event-stream
GET  /api/v1/events/{run_id}/snapshot  -> JSON history (polling fallback)
GET  /api/v1/events/stages             -> closed event name contract
GET  /api/v1/edit/runs/{run_id}        -> run status + timings + edit.json
GET  /api/v1/edit/runs/{run_id}/document
POST /api/v1/edit/runs/{run_id}/cancel
POST /api/v1/edit/runs/{run_id}/approve   {trigger: "approve"|"download", require_remotion?, require_evidence?}
GET  /api/v1/edit/renders/{job_id}
GET  /api/v1/edit/renders/{job_id}/download
GET  /api/v1/edit/cache/stats
```

For an Edit run, `run_id` is also the event-bus `task_id`. A final render is
queued with `task_id=run_id` for run approval, or the clip task id for the
clip-level render route, so `render_done`/`error` land on that stream.

The browser preview must not call `approve`; only the user's Export/Download
button does. Analysis never renders.

## POST /api/v1/edit/runs

```jsonc
{
  "clip_id": "demo_01",
  "source_path": "cache/segments/2593ed911adb21d8.mp4",
  "start": 0.0,
  "end": 18.4,
  "style": "hormozi",
  "transcript": null,          // optional precomputed whisper transcript
  "layout_segments": null,     // optional Agent 1 layout; null => safe blur_fit
  "detections": null,          // optional raw detections for meta.hashes
  "proxy_path": null,
  "style_overrides": null,
  "brief": {"prompt":"Keep the example.", "tier":"go", "effort":"medium"},
  "use_saved_look": false
}
```

`source_path` must resolve to an existing server file under the repository,
`TEMP_DIR` or `OUTPUTS_DIR`; otherwise the request is 400/403. This is a
server-side analysis request, separate from the browser upload step. The
window must exceed 0.1 seconds. `style` defaults to `auto` and accepts `auto`,
`p1`, `p2`, `p3`, `hormozi`, `clean`, `karaoke` or `text-behind`. The `brief`
is sanitized by `sanitize_brief` and each b-roll `asset_id` is resolved against
the caller's staged uploads before analysis; entries the caller does not own
are dropped. `use_saved_look: true` applies the caller's persisted content-free
Look snapshot (`POST /preferences/look`) to the prepared document. Every run
calls the Go story-beat director (DeepSeek V4.1 Flash when configured) after
style selection and applies the caller's learned taste rules; see
"Director, projects, revisions and preferences" below. The response includes
the following fields.

```json
{
  "run_id": "edit_1f0a…",
  "status": "running",
  "event_url": "/api/v1/events/edit_1f0a…",
  "snapshot_url": "/api/v1/events/edit_1f0a…/snapshot",
  "poll_url": "/api/v1/edit/runs/edit_1f0a…"
}
```

`GET /api/v1/edit/runs/{run_id}` returns:

```jsonc
{
  "run_id": "…", "clip_id": "demo_01", "status": "running|done|failed",
  "error": "",
  "result": {
    "run_id": "…", "clip_id": "demo_01", "ok": true,
    "document": { /* EditDocument, section 0.1 */ },
    "preview_path": "temp/…/edit.json",
    "proxy_path": "cache/edit/<hash>/proxy.mp4",
    "timings": [
      {"stage": "clip_selected", "seconds": 0.001, "compute_seconds": 0.0, "cached": false, "key": "…", "note": ""},
      {"stage": "transcribed", "seconds": 1.35, "compute_seconds": 1.30, "cached": false, "key": "…", "note": ""}
    ],
    "hashes": {"transcript": "…", "layout": "…", "captions": "…", "fx": "…", "preview": "…"},
    "errors": [],
    "director_skills": []
  },
  "stages": [
    "clip_selected", "transcribed", "layout_ready", "hero_text_ready",
    "matte_started", "captions_ready", "fx_ready", "matte_ready", "preview_ready"
  ]
}
```

`stages` is the nominal Edit analysis order (`EDIT_STAGE_SEQUENCE`), a static
contract shape shared with `GET /api/v1/edit/{clip_id}`, **not** proof that
every stage ran. Use `result.timings` (`stage` entries are actually timed
stages), `result.hashes`, or the event stream/snapshot for real completion.
`matte_started` is a progress event and has no timing record. `result` is
`null` while running. `GET /runs/{run_id}/document` returns 409 until
`result.ok` and a document exist. A failed run returns `status: "failed"` with
`errors` populated and an `error` event emitted for the failing stage.

## SSE

`GET /api/v1/events/{task_id}` (use the Edit `run_id`) with
`Accept: text/event-stream`.

```
retry: 3000

id: 1
event: clip_selected
data: {"task_id":"edit_1f0a…","stage":"clip_selected","seq":1,"timestamp":1796…,"payload":{"clip_id":"demo_01","start":0.0,"end":18.4,"duration":18.4,"source_sha256":"…","seconds":0.001}}
```

Event names are closed (`backend/pipeline/events.py`):

- `STAGE_NAMES`: `clip_selected`, `transcribed`, `layout_ready`,
  `captions_ready`, `fx_ready`, `preview_ready`, `clip_ready`, `render_done`.
- `HERO_EVENT_NAMES`: `hero_text_ready`, `matte_started`, `matte_ready`.
- `EVENT_NAMES = STAGE_NAMES + HERO_EVENT_NAMES + ("error",)`.
- `EDIT_STAGE_SEQUENCE` is the Edit analysis emission order:
  `clip_selected → transcribed → layout_ready → hero_text_ready →
  matte_started → captions_ready → fx_ready → matte_ready → preview_ready`.
  `matte_started` is a progress notification while matting runs concurrently
  with captions/FX, not a timed stage. `clip_ready` is emitted lazily by the
  Clips YouTube pipeline; `render_done` belongs to the render queue.

Stream behaviour:

- `event:` is exactly one name from `EVENT_NAMES`. `error` carries the failed
  `stage` plus `message` (and `job_id`/`clip_id` for render failures).
- `id:` is the per-task sequence. Reconnect with `Last-Event-ID`; the server
  replays only newer events.
- Heartbeat comment `: keepalive` every 15 s.
- `render_done` with `payload.final: true` is terminal; the server closes the
  stream after it. A cached render still emits `render_done` (`reused: true`,
  `force: true`); a failed render emits `error` with `stage: "render_done"`
  instead.
- Duplicate stage emits are ignored unless forced, so analysis stages appear
  once per run. No percentages and no fake stages; apply a layer only when its
  event arrives.

Payloads (abridged):

| event | payload keys |
|---|---|
| `clip_selected` | `clip_id, start, end, duration, source_sha256, seconds` |
| `transcribed` | `clip_id, hash, cached, segments, seconds, compute_seconds, source` |
| `layout_ready` | `clip_id, hash, cached, segments, types[], seconds, compute_seconds` |
| `hero_text_ready` | `clip_id, hash, cached, items, edit.hero_text[], seconds, compute_seconds` |
| `matte_started` | `clip_id, ranges, model?, skipped` |
| `captions_ready` | `clip_id, hash, cached, groups, words, seconds, compute_seconds` |
| `fx_ready` | `clip_id, hash, cached, fx, sfx, seconds, compute_seconds` |
| `matte_ready` | `clip_id, hash, cached, accepted, skipped, edit.{matte_ranges,hero_text}, seconds, compute_seconds` |
| `preview_ready` | `clip_id, hash, cached, edit_path, proxy_path, duration, captions, hero_text, fx, render_engine, broll_cutaways, seconds` |
| `clip_ready` | `index, clip_id, ready, total, selected` |
| `render_done` | `job_id, clip_id, cache_key, output_path, reused, final, elapsed_s` |
| `error` | `stage, message, job_id?, clip_id?` |

Polling fallback: `GET /api/v1/events/{task_id}/snapshot?since=<seq>&limit=100`
returns `{task_id, last_seq, events:[…]}`; merge by `seq`. `limit` is capped
at 500. `GET /api/v1/events/stages` returns
`{stages: STAGE_NAMES, events: EVENT_NAMES, error_event: "error", contract:
"docs/EDIT_API.md"}`. None of these routes authenticate the caller; the
unguessable task id is the capability. The separate per-clip SSE path
`/api/v1/edit/{clip_id}/events` used by the current frontend hook does not
exist.

## Approve / render

`POST /api/v1/edit/runs/{run_id}/approve` accepts
`{"trigger":"download"|"approve","require_remotion":false,"require_evidence":null}`.
The `trigger` defaults to `"approve"`; `require_remotion` defaults to false.
`require_evidence` defaults to the `EDIT_REQUIRE_EVIDENCE` env flag (false
unless set); when true, a missing or mismatched sibling sidecar fails the
render instead of being silently accepted. Only this route and the
clip-level render route can enqueue a final MP4. Both return HTTP 202 with a
job. A run that is missing returns 404, another user's run returns 403, and a
run without a ready document returns 409. The caller's b-roll assets are
resolved from the run/source before rendering; render caches are scoped by
owner and by the resolved asset versions.

`POST /api/v1/edit/{clip_id}/render` takes a required `edit` object with
optional `idempotency_key` (up to 160 characters), `schema_version` (default
`"1.0.0"`), `source_path`, `start` (default 0), `end`, `trigger`,
`require_remotion` and `require_evidence`. It resolves the latest owned run or
a persisted generated clip (task store, then database fallback) and returns
`status_url` in addition to the shared job fields.

```json
{
  "job_id": "…", "cache_key": "…", "clip_id": "demo_01", "task_id": "edit_…",
  "trigger": "download", "status": "queued",
  "status_url": "/api/v1/edit/renders/…",
  "download_url": "/api/v1/edit/renders/…",
  "download_mp4_url": "/api/v1/edit/renders/…/download",
  "error": "", "elapsed_s": null, "attempts": 0, "reused": false, "queued": true
}
```

Poll `GET /api/v1/edit/renders/{job_id}` until `status` is `done` or `failed`.
Job ids are owner-checked; a foreign job returns 403 and an unowned or unknown
job returns 404. `reused: true` means the MP4 already existed in
`cache/edit/<hash>/output.mp4` and no render ran. Failures are never cached and
a missing output is never reported as done; render completion/failure also
emits `render_done`/`error` on the job's `task_id` event stream. The queue
deduplicates identical document and render parameters. `require_remotion`
adds `engine: "remotion"` and `require_remotion: true` to the render params
(folded into the cache key), while an idempotency key is also part of
`render_params` for the clip route. Public job responses omit `output_path`.
`download_url` points to job status. Use
`GET /api/v1/edit/renders/{job_id}/download` for MP4 bytes after completion;
it returns 409 while the job is not done and 404 if the file is unavailable
or empty. The response is `video/mp4` with `Cache-Control: private,
max-age=0, no-store`.

## Existing clip and media compatibility routes

All paths in this table are relative to `/api/v1/edit`.

| Method | Path | Contract |
|---|---|---|
| GET | `/{clip_id}` | Returns `clip_id`, `run_id`, `edit`, `source_url`, `source_available`, `sfx_urls` and `stages`. The public copy removes the local source path. `stages` is an array of `{"name": stage, "stage": stage}` objects for every name in `EDIT_STAGE_SEQUENCE` (static contract order, not completion proof). |
| GET, HEAD | `/{clip_id}/source` | Clean source media with byte ranges and `HEAD`. Missing source returns 404. |
| POST | `/{clip_id}/render` | Required `edit` object. Optional `idempotency_key`, `schema_version`, `source_path`, `start`, `end`, `trigger` and `require_remotion`. Returns a job with `status_url`. |
| GET, HEAD | `/broll/{asset_id}` | Caller’s staged library media with byte ranges and `HEAD`. |
| GET | `/matte/{content_hash}/{filename}` | Cached matte asset; `filename` must match `cutout_<n>_proxy.webm` and the hash must be 64 hex characters, else 404. |
| GET | `/sfx/{sfx_id}` | Resolved sound effect. |

`GET /{clip_id}` resolves the latest owned in-memory run for that clip first,
otherwise a persisted generated clip from the task store or database fallback.
It returns 404 when neither exists and 409 if the latest run has no ready
document yet. The `source` route serves the clean unrendered window and uses
the same ownership resolution.

## Document, V2 and renderer rulings

`GET /api/v1/edit/runs/{run_id}/document` returns the document from
`docs/AGENTIC_EDIT.md` §0.1: `clip_id, fps, size, duration, source,
layout_segments, captions, fx, sfx, meta.schema_version, meta.hashes` plus
optional `style`, `matte_ranges`, `hero_text`, `layout_diagnostics` and meta
provenance fields. The run endpoint returns the raw document; the clip
endpoint wraps its public copy in `edit` and redacts local paths. The preview
and final render read the same document. `layout_segments` crops are
normalised `[0,1]` source coordinates produced by deterministic vision code,
never the model.

The binding rulings from `docs/EDIT-PIVOT.md` §3.2–§3.3 are encoded in
`schemas/edit.py` and `backend/pipeline/graphics_catalog.py`:

- **Version dispatch.** `EditDocument` (`schema_version: "1.0.0"`) stays the
  frozen V1 contract; the JSON Schema in `schemas/json/edit_document.schema.json`
  describes V1. `EditDocumentV2` (`schema_version: "2.0.0"`) is selected only
  when a document is stamped `2.0.0` **and** uses a V2 capability field
  (`tracks`, `scene`, `transitions`, `audio_cues`); a V1-shaped document
  stamped `2.0.0` is still rejected. V2 is intentionally outside
  `EDIT_CONTRACTS`. This does not establish V2 Player or export support yet.
- **FPS cap.** Both schema versions bound `fps` to `1..120` (narrowed from
  240); the renderer `Root.tsx` clamps the same range. The V1 JSON schema
  reflects `maximum: 120`.
- **V2 is a V1 superset.** `EditDocumentV2` carries `matte_ranges` and
  `hero_text` unchanged, along with the other V1 surfaces. `edit_v2_semantic_errors`
  reuses the V1 arithmetic checks for carried surfaces, including
  `_text_behind_errors`. `backend/pipeline/production_director.py` promotes a
  V1 base document to V2 while preserving `matte_ranges`/`hero_text` (clamping
  a carried range's `t1` when a snapped-down duration makes it stale) and
  keeping V2-owned timestamps on the fps frame grid.
- **Explicit track band.** `Track.band` is
  `Literal["background","graphics","person","text","overlay","captions"]`.
  Legacy V2 tracks without `band` default by track `kind` only — `video →
  background`, `overlay → graphics`, `text → captions`, `audio → graphics` —
  never by node kind; explicit `band` always wins. Across bands, band rank
  beats array order; within one band, array order then `Transform2D.z`.
- **Whole-span backdrop matte gate.** `matte_covering(doc, t0, t1)` accepts
  only ranges with `enabled` literally true and `qc.accepted` literally true
  (string/number coercion does not count); the union of accepted contiguous
  ranges must cover `[t0, t1]` with no gap, and malformed inputs fail closed.
  `validate_graphic_choice` with `doc`/`matte_ranges` plus `t0`/`t1` enforces
  this whole-span gate and refuses partial or gapped coverage with
  `matte_required`; the legacy `matte_accepted` proxy still applies only when
  no document or range list is supplied. B-roll cutaways remain V1 `source`
  at z=8 and must not be "fixed" into the graphic bands.

Renderer/frontend parity items still open for Siddharth (not yet true in
`remotion-renderer/`):

- `src/layers/order.ts` still derives a 4-band order from
  `(track.kind, node.kind)` and `types.ts` has no explicit `band`/6-band
  model; Python now requires explicit `band`.
- `src/edit-math.ts` has no `matteCovering` helper matching
  `backend/pipeline/graphics_catalog.py::matte_covering`.
- Caption safe-margin divergence: `src/edit-math.ts` reserves
  `CAPTION_BOTTOM_PX = 250`, while `composer/presets.py` reserves a 22% bottom
  margin (422 px on a 1920-tall canvas). The composer is right; the renderer
  should use platform geometry (6% top/sides, 22% bottom) rather than widening
  the Python gate (`render_qc.caption_safe_area_violations`).
- V1 b-roll cutaway fade: the renderer fades a cutaway over 160 ms (leaving
  frame 180 transparent and frame 269 partially transparent on the 12-second
  fixture), whereas the fixture and proof interval require a hard cut covering
  frames 180–269. See `tests/fixtures/relativ-edit/README.md`.

The V1 fixture (`tests/fixtures/relativ-edit/`) is the shared playable
document and expected-frame target. `scripts/edit_qc.py --doc … --video …
[--evidence …]` runs the deterministic QC gate; missing measurements fail
closed and are never replaced by model guesses.

### Word-anchored graphics (`meta.style_overrides.graphics`)

The stage runner runs a two-pass direction step (`backend/pipeline/story_beats.py`
→ `backend/pipeline/graphic_direction.py`) and stores the accepted catalog cues
under `meta.style_overrides.graphics` (no frozen field was added):

```jsonc
{
  "id": "gfx_0",
  "spec_id": "gfx_list_reveal",
  "kind": "overlay",
  "intent": "list",
  "t0": 3.2,
  "t1": 6.65,
  "anchor": "top",
  "box": {"x": 0.06, "y": 0.10, "w": 0.7568, "h": 0.336},
  "slots": {"item_1": "mark the claim", "item_2": "find the proof", "item_3": "cut the rest"},
  "reveals": [
    {"slot": "item_1", "word_id": "w10", "t": 3.2},
    {"slot": "item_2", "word_id": "w13", "t": 4.16}
  ],
  "motion": {"in": "swipe_left", "in_ms": 240, "gsap_ease": "power3.out", "out": "fade_out", "out_ms": 180, "settle_s": 0.97},
  "reason": "The viewer can follow the spoken actions in order.",
  "source": "heuristic"
}
```

- `meta.style_overrides.story_beats` carries the Pass 1 beat provenance
  (`intent`, `hold_on_speaker`, `evidence_word_ids`, `reason`).
- `meta.style_overrides.graphics_source` is `llm` (DeepSeek V4.1 Flash 1214 via
  the Edit Go profile, with one repair turn) or `heuristic` (deterministic
  fallback). `EDIT_GRAPHIC_LLM=0` disables the model pass.
- Geometry (`box`, `anchor`), word-anchored reveal times and durations are
  code-owned; the model only chooses a catalog `spec_id`, grounded slot text and
  word IDs. Placement respects the catalog mouth-box gate and the caption band;
  a cue with no legal placement is dropped so the speaker stays visible.
- Remotion (`remotion-renderer/src/EditGraphicsLayer.tsx`), the browser preview
  (`frontend-next/src/components/studio/EditGraphicsLayer.tsx`) and HyperFrames
  (`composer/edit_document.py::_graphics_html_and_js`) render the same cues.
  `preview_ready` reports `graphics` and `story_beats` counts.

## Env knobs that change the numbers

Analysis and cache:

| var | default | effect |
|---|---|---|
| `EDIT_CACHE_DIR` | `cache/edit` | content-hash cache root |
| `EDIT_PIPELINE_VERSION` | `edit-v2-curated` | bump invalidates every stage key; `edit_stages.PIPELINE_VERSION` imports `edit_cache.DEFAULT_PIPELINE_VERSION`, and `edit_cache._pipeline_version()` reads this env override |
| `EDIT_REQUIRE_EVIDENCE` | `0` | `1/true/yes/on` makes final approval fail closed unless a valid renderer sidecar exists (request `require_evidence` overrides) |
| `WHISPER_MODEL` | `turbo` | transcription model for Edit analysis (`base` used for the timing run) |
| `WHISPER_LANGUAGE` | `en` | empty string = auto-detect |
| `WHISPER_VAD` | `0` | opt-in; bundled VAD returned 0 segments on real speech |
| `WHISPER_LOCAL_ONLY` | `0` | skip the 1.3 s HF Hub check when the model is baked in |
| `WHISPER_COMPUTE_TYPE` | `float16` | faster-whisper compute type |
| `RUNPOD_WHISPER_MODEL` | `turbo` | remote transcription model when the provider is RunPod/auto |
| `RELATIV_EDIT_OFFLINE` | unset | `1/true/yes` disables style-selection network calls (tests also short-circuit on `PYTEST_CURRENT_TEST`) |
| `FFMPEG_PATH` | `ffmpeg` from `PATH` | ffmpeg binary used by analysis helpers |

Render engine and Remotion (Node 22 required for Remotion/HyperFrames):

| var | default | effect |
|---|---|---|
| `EDIT_RENDER_ENGINE` | unset → `hyperframes` when enabled outside production, else `ffmpeg` | explicit `remotion`, `hyperframes` or `ffmpeg` always wins, including in production; unknown values fall back to the launch default. When unset, documents carrying `meta.style_overrides.motion_cues` (non-empty) or `motion_design` prefer Remotion if its renderer is available |
| `APP_ENV` | unset | `prod`/`production` disables implicit HyperFrames/Remotion launch policy |
| `HYPERFRAMES_ENABLED` | `1` outside production | enables the HyperFrames launch default when non-production |
| `REMOTION_ENABLED` | `1` | in auto mode allows a briefed non-production clip to opt into Remotion; an explicit `EDIT_RENDER_ENGINE=remotion` bypasses this |
| `REMOTION_RENDERER_DIR` | `<repo>/remotion-renderer` | Remotion renderer project directory |
| `REMOTION_NODE_PATH` | `node` from `PATH` | Node 22 binary used for Remotion |
| `REMOTION_BUNDLE_DIR` | `<renderer_dir>/.bundle` | prebuilt Remotion bundle directory |
| `REMOTION_BROWSER_PATH` | unset (falls back to `HYPERFRAMES_BROWSER_PATH`) | Chromium executable for Remotion |
| `HYPERFRAMES_BROWSER_PATH` | unset | Chromium executable fallback for Remotion |
| `REMOTION_RENDER_TIMEOUT` | `1800` | Remotion render timeout in seconds |
| `EDIT_REMOTION_CONCURRENCY` | `2` | sets `REMOTION_CONCURRENCY`; explicit value wins over `workers` |
| `EDIT_AUDIO_LOUDNESS` | `1` | final motion renders normalize audio to `EDIT_AUDIO_TARGET_LUFS` via ffmpeg two-pass `loudnorm`; `0/false/no/off` disables (failure keeps the original file) |
| `EDIT_AUDIO_TARGET_LUFS` | `-14` | integrated loudness target for the loudnorm post-pass |
| `EDIT_AUDIO_TRUE_PEAK` | `-1.5` | true-peak ceiling (dBTP) for the loudnorm post-pass |
| `EDIT_RENDER_CACHE` | `1` | reuse successful final MP4 by document hash (cache namespace `edit-render-v3`, per engine); `0/false/no/off` disables |
| `EDIT_RENDER_CACHE_DIR` | `cache/edit_render` | final render cache root |
| `EDIT_FINAL_RENDER_WORKERS` | `1` | final render worker/concurrency count (`1` = byte-exact, `4` ≈ 3.3× faster, visually identical ~45 dB) |
| `EDIT_STRICT_RENDER` | `0` | `1/true/yes/on` makes render failures fatal instead of falling back |
| `EDIT_ALLOW_RENDER_FALLBACK` | `1` | `0/false/no/off` disables fallback to the next engine |
| `EDIT_HYPERFRAMES_VERSION` | `0.9.104` | pinned HyperFrames package version |
| `EDIT_HYPERFRAMES_CLI` | empty → `npx -y hyperframes@<pin>` | explicit HyperFrames CLI |

Workspace access and tiers (defaults are code defaults; `.env.example` lists
the same knobs):

| var | default | effect |
|---|---|---|
| `EDIT_BETA_GATE` | `1` | beta email gate; `0` opens the workspace to any signed-in user |
| `EDIT_BETA_EMAILS` | two built-in testers (`deeprajsharma592@gmail.com`, `siddharthc0505c@gmail.com`) | comma-separated allowlist; unset uses defaults, empty admits admins only; admins always pass |
| `EDIT_DEFAULT_TIER` | `go` | tier used when the request does not name one |
| `EDIT_PRO_ENABLED` | `0` | required for Pro to appear available; otherwise Pro requests resolve to Go server-side |
| `EDIT_TIER` | `go` | profile fallback in `edit_profiles.resolve_profile` when the caller omits a tier |
| `EDIT_GO_MODEL` / `EDIT_LLM_MODEL` / `JARVISLABS_MODEL` | `deepseek-v4.1-flash-1214` | Go model resolution order. `.env.example` keeps `JARVISLABS_MODEL=deepseek-v4.1-flash-1017` for clip selection and sets `EDIT_GO_MODEL=deepseek-v4.1-flash-1214`; base URL/key follow `EDIT_GO_*` → `EDIT_LLM_*` → `JARVISLABS_*` |
| `EDIT_GO_MAX_TOKENS` / `EDIT_GO_TIMEOUT` / `EDIT_GO_ATTEMPTS` | `8192` / `90` / `2` | Go budget, timeout and bounded attempts (max 3) |
| `EDIT_GO_REASONING_EFFORT` / `EDIT_LLM_REASONING_EFFORT` | `none` | OpenAI-compatible `reasoning_effort` |
| `EDIT_PRO_MODEL` | `claude-opus-5-6` | Pro model (Anthropic Messages adapter; changing the model string does not switch providers) |
| `EDIT_PRO_BASE_URL` / `EDIT_PRO_API_KEY` | unset; key falls back to `ANTHROPIC_API_KEY` / `DIRECTOR_API_KEY` | Pro endpoint and credentials |
| `EDIT_PRO_MAX_TOKENS` / `EDIT_PRO_TEMPERATURE` / `EDIT_PRO_TIMEOUT` / `EDIT_PRO_ATTEMPTS` | `16384` / `0.7` / `180` / `2` | Pro budget/temperature/timeout/attempts; temperature is sent only when `EDIT_PRO_TEMPERATURE` is set |

GLM 5.4 stays unverified and disabled for Pro until its provider id, endpoint,
request fields and response parsing are mock-verified; Pro currently uses the
Anthropic adapter and cannot be switched to GLM by changing `EDIT_PRO_MODEL`
alone. Avoid automatic paid fallback. The internal `glm_trial_profile` is
opt-in only with `EDIT_GLM_TRIAL_ENABLED=1` plus `EDIT_GLM_API_KEY` (or the
fallback key), uses the OpenAI-compatible adapter with model `glm-5.4` (override
`EDIT_GLM_MODEL`), and falls back to Go instead of Claude when disabled.

## Edit workspace: access, tiers and briefs

The `/edit` product surface is separate from the clip pipeline. During the
five-user test it is gated by email, not by plan.

### `GET /api/v1/edit/access`

Authenticated. Returns the caller's beta state, the tiers that are actually
enabled, and the resolved model profiles (never keys):

```json
{
  "allowed": true,
  "gate_enabled": true,
  "default_tier": "go",
  "tiers": [
    {"id": "go", "label": "Edit Go", "available": true, "model_hint": "DeepSeek V4.1 Flash"},
    {"id": "pro", "label": "Edit Pro", "available": false, "model_hint": "Claude Opus 5.6"}
  ],
  "models": [
    {"tier": "go", "label": "Edit Go", "provider": "openai",
     "model": "deepseek-v4.1-flash-1214", "max_tokens": 8192, "available": true}
  ],
  "brief_max_chars": 2000
}
```

`EDIT_BETA_GATE=1` (default) allows admins plus `EDIT_BETA_EMAILS`.
An unset list uses the built-in testers. An empty list admits only admins.
Use `allowed` for entry. A model's `available` reflects configured credentials,
while the tier's `available` reflects policy and resolved profile membership.
`EDIT_PRO_ENABLED=1` is required before Pro appears as available. A request for
Pro while it is disabled resolves to Go, server-side; the client never decides.

### `GET /api/v1/edit/briefs?limit=20`

Newest-first briefs for the caller (`limit` is capped at 50). Beta-gated.

### `POST /api/v1/edit/briefs` → 201

```json
{
  "prompt": "Tight 40-second cut. Keep the laugh at 0:12, no intro.",
  "tier": "go",
  "effort": "medium",
  "source_url": null,
  "reference_url": null,
  "project_id": null,
  "clip_id": null
}
```

The server normalises whitespace, caps the prompt at 2000 characters, requires
`https` links, resolves the tier and appends one JSONL row under
`TEMP_DIR/edit_briefs.jsonl`. This is a beta store, not the long-term schema.

Saving a brief returns `{success, brief}` and does not start a job. For
analysis pass a separate `brief` on `POST /api/v1/edit/runs`. The transport
sanitizer keeps a normalized prompt (up to 800 characters), tier, effort,
reference URL and up to six B-roll items. Each item uses an owner-resolved
`asset_id`, optional label, `fullscreen` or `pip` mode and clip-relative
`t0` and `t1` in seconds. The brief needs a prompt or B-roll to survive
sanitization. Saved brief fields and analysis inputs differ.

### Model profiles

Use Go for the trial. The Go adapter sends `reasoning_effort` (default
`none`) to an OpenAI-compatible endpoint. Low, medium and high effort scale
the token budget by 0.5, 1 and 1.5 within 1024–16384 tokens. The profile
catalog alone does not establish that a run invoked a model. Keep Pro disabled
and avoid automatic paid fallback. GLM 5.4 remains unverified. Before enabling
it, verify the provider's exact model id, endpoint, request fields and response
parsing with mocks first. The existing Pro adapter uses Anthropic Messages
and cannot be switched to GLM by changing the model string alone.

| tier | default model | provider | notes |
|---|---|---|---|
| `go` | `EDIT_GO_MODEL` → `EDIT_LLM_MODEL` → `JARVISLABS_MODEL` → `deepseek-v4.1-flash-1214` | OpenAI-compatible (JarvisLabs) | 2 attempts, 8192 tokens, effort scales the budget |
| `pro` | `EDIT_PRO_MODEL` → `claude-opus-5-6` | Anthropic Messages | 2 attempts, 16384 tokens; temperature off unless `EDIT_PRO_TEMPERATURE` is set |

## Correction ledger and taste rules

Clients explicitly submit typed correction events. The pure diff/extract/apply
logic is `backend/services/edit_taste.py`; storage is
`backend/services/edit_taste_store.py`. These endpoints are beta-gated to the
Edit allowlist.

### `POST /api/v1/edit/{clip_id}/corrections` → 201

Send either two saved documents (the server diffs them) or explicit events:

```json
{
  "before": { "clip_id": "clip_1", "captions": ["…"] },
  "after":  { "clip_id": "clip_1", "captions": ["…"] },
  "actor": "user",
  "run_id": "edit_ab12cd34ef56"
}
```

```json
{
  "events": [
    {
      "kind": "caption_move",
      "scene_ref": {"kind": "caption", "index": 0},
      "before": {"y_pct": 78.0},
      "after": {"y_pct": 88.0},
      "t_on_timeline": 1.0
    }
  ]
}
```

`kind` is closed to the 21 values in `CORRECTION_KINDS`; an unknown kind is a
422, never a silently dropped row. Documents are capped at 2 MB and a batch at
500 events. The response is a count plus per-kind counts:

```json
{"success": true, "clip_id": "clip_1", "count": 1, "kinds": {"caption_move": 1}}
```

Rows land in `edit_correction_events`, append-only, scoped to the caller.

### `GET /api/v1/edit/{clip_id}/corrections?limit=100`

Newest-first rows with `before`, `after`, `actor`, `model_id`, doc hashes and
`created_at`. Capped at 500.

### `GET /api/v1/edit/taste/rules`

The caller's rules, highest support first. Each rule carries `predicate`,
`support`, `confidence`, `basis`, `human_text` and `version` (see
`RULE_VERSION`; currently `2.0.0`).

### `POST /api/v1/edit/taste/rules/extract`

`{"min_support": 3}` (1–20). Folds the ledger into deterministic rules keyed by
`sha256(creator_id + predicate)`; re-extraction updates support in
`edit_taste_rules` instead of duplicating a preference. A rule that keys on
absolute seconds cannot be emitted.

### `POST /api/v1/edit/taste/rules/apply`

`{"document": {…}}` returns the document with the caller's rules applied.
Additive and idempotent: it fills an unset value (for example `y_pct: null`) and
never overwrites a choice the new document already made.

### `DELETE /api/v1/edit/taste/rules/{rule_key}`

Lets a creator reject a learned preference. Only the rule row is removed; the
correction evidence stays in the ledger.

## Director, projects, revisions and preferences

### Story-beat director (D2)

`run_edit_stages` is the real Edit path for both `POST /runs` and the local
clip renderer. Before building the preview document it:

1. selects a curated style (Go profile request when credentials are configured;
   deterministic heuristic when offline);
2. extracts ordered story beats from the transcript;
3. calls `direct_edit_v2` with the Go profile (`EDIT_GO_MODEL`, default
   `deepseek-v4.1-flash-1214`) when online, or an injected request function in
   tests;
4. validates each decision for evidence, units, negated claims, word anchors,
   asset ownership, mouth clearance and whole-span matte coverage; attempts one
   local repair, then simplifies to plain `"speaker"` footage;
5. applies the caller's learned taste rules and persists the model receipt.

The result is cached by source/transcript/layout/captions/fx/hero/matte/brief/
model/taste-rule hashes, so warm auditions and repeated previews make no second
paid call. `meta.style_overrides` carries `director_decisions`,
`director_receipt`, `director_overlays` (composer-compatible hook/stat/beat
cards) and optional `director_backdrops`. A provider failure falls back to the
heuristic path and still returns a valid A-roll document. `POST /runs` records
the caller's taste rules and supports `use_saved_look`.

### `POST /api/v1/edit/runs/{run_id}/cancel`

Marks an in-process preview run cancelled, sets its cancel token and returns
`{success, run_id, status, charges: 0}`. `run_edit_stages` checks the token
between stages, so stale previews stop before later heavy work; final renders
are never started by analysis. A newer `POST /runs` for the same owner and
`clip_id` automatically cancels an older still-running preview.

### Projects, revisions, patches, undo and sidecar

- `POST /api/v1/edit/projects` → 201 `{success, project, revision?}`. Body:
  `clip_id`, optional `title`, `look_version`, `operation_id`, `actor` and an
  optional initial `document` validated against V1/V2 rules.
- `GET /api/v1/edit/projects/{project_id}` and
  `GET /api/v1/edit/projects/{project_id}/revisions?limit=50` are owner-scoped.
- `POST /api/v1/edit/projects/{project_id}/revisions` → 201 with `replayed`,
  `correction_count` and the new revision. Repeating an `operation_id` replays
  the stored revision; a stale `base_revision_id` returns 409; foreign callers
  get 403. The previous/next document diff is appended to
  `edit_correction_events` through `edit_taste_store.record_document_diff`.
- `POST /api/v1/edit/projects/{project_id}/patches` → 201. Body:
  `{op: {kind, target_id, params?}, base_revision_id, operation_id, actor?}`.
  Supported ops include `move_caption`, `simplify_to_speaker`,
  `replace_graphic`, `update_node`, `lock_target` and `unlock_target`.
  Locked targets return 423; invalid targets return 422; retries replay by
  `operation_id`; unrelated scene hashes are reported and preserved.
- `POST /api/v1/edit/projects/{project_id}/undo` → 201. Body:
  `{base_revision_id, operation_id, target_revision_id?}`. Reverts to the
  parent (or an explicit target) as a new append-only revision.
- `POST /api/v1/edit/projects/{project_id}/revisions/{revision_id}/sidecar`
  → 200 `{success, verdict, report, revision}`. Body: `{sidecar: {...}}`.
  `validate_sidecar_payload` checks `document_hash`, `canvas`, `frame_count`,
  optional bounds/face/matte evidence and the deterministic QC rubric; the
  verdict/report are persisted on the revision. Invalid evidence never passes.

### `GET /api/v1/edit/preferences` and writes

All are owner-scoped and beta-gated:

- `GET /preferences` → `{success, preferences: {look, reference_style, sound_cues, updated_at}}`.
- `POST /preferences/look` `{document, name?, look_version?}` extracts and saves
  a content-free Look (style, caption animation/y, density, LUFS, accent; no
  transcript, claims, paths or asset ids).
- `POST /preferences/look/apply` `{document}` explicitly reuses the saved Look
  on a new document (`overwrite: true`): style/caption appearance/overrides
  change, content words stay untouched. If no Look is saved it returns the
  same document with `applied: false`.
- `POST /preferences/reference` `{reference}` stores bounded reference style
  values: `caption_y_pct` 55–88, `pacing_ms` 200–1500 and density in
  `{quiet, balanced, illustrated}`.
- `POST /preferences/sound-cues` `{events, fps?, lufs?, quiet?}` derives
  frame-aligned cues from approved events and persists the cue settings.

## CI and verification

`.github/workflows/edit.yml` defines the Wave 0 checks:

- **Edit Python 3.12** installs `requirements-edit-engine.txt` (the lightweight
  Edit dependency set, not the full `backend/requirements.txt`), ensures FFmpeg
  is available, and runs the focused Edit contract, workspace, taste, catalog,
  render, event and D1–D4 revision/patch/director/preference suites with
  `RELATIV_EDIT_OFFLINE=1`.
- **Remotion Node 22** reads the version from `.nvmrc` (`22`), verifies the
  major version, then runs `npm ci`, `npm run typecheck`, `npm test` and
  `npm run build` in `remotion-renderer/`.

Node 22 is declared in `engines` (`>=22.0.0 <23`) in
`remotion-renderer/package.json`, `hyperframes/package.json` and
`frontend-next/package.json`; `.nvmrc` is the shared local/CI selector. The
fixture's materialization and Player/export commands live in
`tests/fixtures/relativ-edit/README.md`. `scripts/edit_qc.py` runs the
deterministic QC gate locally; the smoke render (`npm run test:render`) and
full browser playback need Chromium/FFmpeg and are not part of the baseline CI
job.
