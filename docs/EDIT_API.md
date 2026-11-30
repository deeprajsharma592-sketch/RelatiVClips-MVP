# Edit API contract (for the GUI)

Typed, additive endpoints for the edit pipeline. The existing polling endpoints
(`/api/v1/status/{task_id}`, `/api/v1/process/...`) are unchanged; use these in
parallel during the transition.

All endpoints require the same authenticated user as the rest of `/api/v1`
(`get_current_user`), except the event stream, which matches the existing
`/status/{task_id}` behaviour: the unguessable `run_id` is the capability.

## Flow

```
POST /api/v1/edit/runs                 -> 202 {run_id, event_url, snapshot_url, poll_url}
GET  /api/v1/events/{run_id}           -> text/event-stream
GET  /api/v1/events/{run_id}/snapshot  -> JSON history (polling fallback)
GET  /api/v1/edit/runs/{run_id}        -> run status + timings + edit.json
GET  /api/v1/edit/runs/{run_id}/document
POST /api/v1/edit/runs/{run_id}/approve   {trigger: "approve"|"download"}
GET  /api/v1/edit/renders/{job_id}
GET  /api/v1/edit/cache/stats
```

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
  "proxy_path": null           // optional existing 540p proxy
}
```

`source_path` must resolve under the repo, `temp/` or `outputs/`. Response:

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
    "ok": true,
    "document": { /* EditDocument, section 0.1 */ },
    "preview_path": "temp/…/edit.json",
    "proxy_path": "cache/edit/<hash>/proxy.mp4",
    "timings": [
      {"stage": "clip_selected", "seconds": 0.001, "compute_seconds": 0.0, "cached": false, "key": "…"},
      {"stage": "transcribed", "seconds": 1.35, "compute_seconds": 1.30, "cached": false, "key": "…"}
    ],
    "hashes": {"transcript": "…", "layout": "…", "captions": "…", "fx": "…", "preview": "…"},
    "errors": []
  },
  "stages": ["clip_selected", "transcribed", "layout_ready", "captions_ready", "fx_ready", "preview_ready"]
}
```

## SSE

`GET /api/v1/events/{run_id}` with `Accept: text/event-stream`.

```
retry: 3000

id: 1
event: clip_selected
data: {"task_id":"edit_1f0a…","stage":"clip_selected","seq":1,"timestamp":1796…,"payload":{"clip_id":"demo_01","start":0.0,"end":18.4,"duration":18.4,"source_sha256":"…","seconds":0.001}}
```

- `event:` is exactly one of `clip_selected`, `transcribed`, `layout_ready`,
  `captions_ready`, `fx_ready`, `preview_ready`, `render_done`, or `error`.
- `id:` is the per-run sequence. Reconnect with `Last-Event-ID`; the server
  replays only newer events.
- Heartbeat comment `: keepalive` every 15 s.
- `render_done` with `payload.final: true` is terminal; the server closes the
  stream after it.
- No percentages and no fake stages. Apply a layer only when its event arrives.

Payloads (abridged):

| event | payload keys |
|---|---|
| `clip_selected` | `clip_id, start, end, duration, source_sha256, seconds` |
| `transcribed` | `clip_id, hash, cached, segments, seconds, compute_seconds, source` |
| `layout_ready` | `clip_id, hash, cached, segments, types[], seconds, compute_seconds` |
| `captions_ready` | `clip_id, hash, cached, groups, words, seconds, compute_seconds` |
| `fx_ready` | `clip_id, hash, cached, fx, sfx, seconds, compute_seconds` |
| `preview_ready` | `clip_id, hash, cached, edit_path, proxy_path, duration, captions, fx, seconds` |
| `render_done` | `job_id, clip_id, cache_key, output_path, reused, final, elapsed_s` |
| `error` | `stage, message, job_id?` |

Polling fallback: `GET /api/v1/events/{run_id}/snapshot?since=<seq>&limit=100`
returns `{task_id, last_seq, events:[…]}`; merge by `seq`. `GET
/api/v1/events/stages` returns the closed list.

## Approve / render

`POST /api/v1/edit/runs/{run_id}/approve` with `{"trigger":"download"}` (or
`"approve"`). This is the only path that can enqueue a final MP4. Response is a
render job:

```json
{
  "job_id": "…", "cache_key": "…", "clip_id": "demo_01", "task_id": "edit_…",
  "trigger": "download", "status": "queued", "output_path": null,
  "error": "", "elapsed_s": null, "attempts": 0, "reused": false, "queued": true
}
```

Poll `GET /api/v1/edit/renders/{job_id}` until `status` is `done` or `failed`.
`reused: true` means the MP4 already existed in `cache/edit/<hash>/output.mp4`
and no render ran. Failures are never cached. The queue runs one render at a
time on the home server; a second click with the same document and params
returns the same job (queue-once).

## Document (single source of truth)

`GET /api/v1/edit/runs/{run_id}/document` returns the frozen `EditDocument`
from `docs/AGENTIC_EDIT.md` §0.1: `clip_id, fps, size, duration, source,
layout_segments, captions, fx, sfx, meta.schema_version, meta.hashes`. The JSON
Schema is `schemas/json/edit_document.schema.json`.

The preview and the final render read this same document. `layout_segments`
crops are normalised `[0,1]` source coordinates and are produced by deterministic
vision code, never by the model.

## Env knobs that change the numbers

| var | default | effect |
|---|---|---|
| `EDIT_CACHE_DIR` | `cache/edit` | content-hash cache root |
| `EDIT_PIPELINE_VERSION` | `edit-v1` | bump invalidates every stage key |
| `WHISPER_MODEL` | `turbo` | `base` used for the timing run |
| `WHISPER_LANGUAGE` | `en` | empty string = auto-detect |
| `WHISPER_VAD` | `0` | opt-in; bundled VAD returned 0 segments on real speech |
| `WHISPER_LOCAL_ONLY` | `0` | skip the 1.3 s HF Hub check when the model is baked in |
| `EDIT_RENDER_WORKERS` | `1` | the queue still enforces one concurrent render |
