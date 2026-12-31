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
     "model": "deepseek-v4.1-flash-1017", "max_tokens": 8192, "available": true}
  ],
  "brief_max_chars": 2000
}
```

`EDIT_BETA_GATE=1` (default) allows admins plus `EDIT_BETA_EMAILS`.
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
  "source_url": "https://www.youtube.com/watch?v=...",
  "reference_url": "https://www.youtube.com/watch?v=...",
  "project_id": null,
  "clip_id": null
}
```

The server normalises whitespace, caps the prompt at 2000 characters, requires
`https` links, resolves the tier and appends one JSONL row under
`TEMP_DIR/edit_briefs.jsonl`. This is a beta store, not the long-term schema.

The same brief travels with a render as `brief` on `POST /api/v1/process/youtube`
(or `POST /api/v1/process/local`). Only `prompt`, `tier`, `effort` and
`reference_url` are forwarded; a non-empty brief disables the shared video cache
for that submission.

### Model profiles

`backend/pipeline/edit_profiles.py` is the only place that maps a tier to a
model. `EDIT_GO_*` and `EDIT_PRO_*` override model, endpoint, key, token budget,
timeout and attempt count. `EditModelProfile.request_fn()` is what the JSON edit
loop calls, so a model swap stays a config change.

| tier | default model | provider | notes |
|---|---|---|---|
| `go` | `EDIT_GO_MODEL` → `EDIT_LLM_MODEL` → `deepseek-v4.1-flash-1214` | OpenAI-compatible (JarvisLabs) | 2 attempts, 8192 tokens, effort scales the budget |
| `pro` | `EDIT_PRO_MODEL` → `claude-opus-5-6` | Anthropic Messages | 2 attempts, 16384 tokens; temperature off unless `EDIT_PRO_TEMPERATURE` is set |

## Correction ledger and taste rules

Every saved change is a typed correction event. The pure diff/extract/apply
logic is `backend/services/edit_taste.py`; storage is
`backend/services/edit_taste_store.py`. Both endpoints are beta-gated to the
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

### `DELETE /api/v1/edit/taste/rules/{rule_id}`

Lets a creator reject a learned preference. Only the rule row is removed; the
correction evidence stays in the ledger.

Edit dictation uses browser speech recognition with microphone permission. Stop keeps the latest partial phrase for review. No audio is uploaded to the RelatiV API. Browser speech services may process audio remotely.

### Recording edits

POST /api/v1/edit/jobs accepts an owner-uploaded file_path and brief. The existing YouTube submission endpoint routes requests carrying a brief directly to Edit intake. The API checks beta access and resolves B-roll by owner. Each edit reserves one output with editing enabled. Both sources use job_kind=edit on Azure premium workers. Shared worker infrastructure handles leases, credits and storage. Deploy the worker before the API and then release the UI. Filter /process/active with product=edit. Edit outputs stay out of Clip Vault.

The worker transcribes the recording with word timestamps. Edit Go uses EDIT_GO_MODEL (deepseek-v4.1-flash-1214) to suggest word ranges to remove in groups of up to 3,000 words. Invalid or excessive deletions are rejected. Simple repeated phrases and introductory mic checks have deterministic cleanup. Gaps of 850 ms or longer are shortened to roughly 300 ms. The worker retimes captions, mixes an original instrumental bed and hands one chronological video to framing and Remotion. Use “no music” or “keep pauses” to opt out of music or dialogue cleanup respectively. Missing model responses leave the deterministic cut and preset effects available. The timed effects include bundled original hit and whoosh sounds. Test with backend/tests/test_take_edit.py.

Use REMOTION_CONCURRENCY=1 on the Azure workers. A failed motion render fails the Edit job so an incomplete video is not published.

## Private browser playground

Open /edit/playground after signing in. The server verifies the Supabase user on
both the page and POST /api/edit/playground. The two tester emails are configured
in frontend-next/src/lib/playground-access.ts. Changing EDIT_BETA_EMAILS does
not change this list. The signed-out route returns through login. Other users
receive a missing page or a denied API response.

Choose TH1, TH2, TH3 or Faceless. Faceless offers map, parallax, 3D explainer,
editorial collage and block story sketches. Use the sample or a local recording.
Enter up to 24 lines of at most 100 characters each, evenly spaced or prefixed
with increasing starts in seconds beginning at [0]. Check the footage and caption
alignment manually. The browser sketches are illustrative compositing previews.
Local previews use no speech recognition, synthetic voice or external assets.

Save caption position and motion per account and style on this browser. Reset
removes that local entry. No production taste rules, graphs, jobs or credit
balances are touched. Memory off uses default settings. Memory on uses current
draft settings or saved preferences. Compare both models with identical settings.

Each Run button submits one bounded script to JarvisLabs for DeepSeek or Vercel AI Gateway for GLM using Vercel
OIDC or a server-only AI_GATEWAY_API_KEY. Provider charges may apply. The server
chooses an allowlisted model and validates motion, focus and line count. A failed
request leaves the existing preview available. Verify gateway access before
using confidential scripts. Run npx vitest run src/lib/playground.test.ts from
frontend-next for offline checks. Roll back by reverting the playground commit.

### Temporary LOQ export test

The two verified testers can choose Upload and render until 2026-12-28 21:00 UTC
(02:30 IST on 29 December). Private files must include audio, run 0.3–300 seconds
and fit 256 MiB. Use MP4 with speech for TH1–3 or recorded narration for Faceless.
Auto uses local Whisper, grouping timed words into captions and applying local
direction. Script exports use the current text, timings and selected plan. During
a two-model comparison the last selected director is named in the Script option.
Verify captions before sharing. No retake removal, TTS, stock sourcing or learned
production memory is applied. Local style settings apply to the export.

The authenticated export route creates an owner-scoped playground_exports row,
forwards 3 MiB chunks to worker-signed R2 destinations and marks the row submitted.
Leave the tab open until submission. Reload to see recent jobs. Interrupted uploads
expire after 30 minutes. The worker deletes input parts after processing, issues a
one-hour download and purges expired objects and rows when idle. Only test media
and temporary queue data are in scope for cleanup.

LOQ uses ~/relativ-play-v1, the existing Python environment, cached CUDA Whisper,
Node 22 with @napi-rs/canvas 0.1.80 and the standalone clip_storage.py helper.
Compile draw.ts and plan.ts together as CommonJS targeting ES2022 into the worker
directory. start.sh worker.py install applies queue.sql before the session.
The deadline file contains the absolute Unix expiry matching window.ts. Only
link the user service at runtime. Check systemctl --user status relativ-playground
and relativ-free-worker separately. No tunnel, public port or API restart is needed.
The worker checks free jobs between render stages and while composing, relinquishes
its own render process group when busy, and retries from the original upload.
At expiry it revokes queue access, purges remaining objects, drops the dedicated
test table and exits. If interrupted, restart only the temporary worker with the
original expired deadline to finish cleanup. Do not extend the session implicitly.

### Riv GO on /edit

During the same test session, /edit opens the private LOQ composer for both
verified testers. The normal editor remains at /edit?workspace=classic.
Other users retain the previous experience. The upload route accepts optional
riv values choose and fixed for talking heads, or narrate for a Faceless mode.
The latter stages a small JSON file with script and topic through the same
owner-scoped upload path. An empty topic and script requests an original idea.
A supplied script takes precedence. Each generated or supplied phrase is voiced
locally using FFmpeg Flite in English and timed by its actual PCM sample count.
The finished job exposes its script for review and reuse.

Deploy render.py and riv.py together in ~/relativ-play-v1. Each new render loads
them independently. Automatic selection sends Whisper transcript text to
DeepSeek V4.1 Flash 1214 via OpenRouter. Script writing sends only the mode and
topic. Both can incur model charges using LOQ's existing OPENROUTER_API_KEY.
No model call is needed for fixed talking-head styles or supplied scripts.
The selected style drives the existing local motion templates. Model errors
fail the job. For an offline check run python3 -m pytest deploy/playground/test_riv.py.

### Interrupted Riv GO uploads
On /edit, reattach the original file and click Retry upload before the pending
job expires (30 minutes from creation). Check the byte count. The client resends
all parts under the same owner and job ID using the original settings. A failed
binary request retries as base64 JSON through the same authenticated route.
Each decoded part must match its expected length. Only a complete set of successful
responses triggers submission. After expiry, start a new edit.

### Interactive Studio beta
Production /edit, /edit?workspace=studio and /edit?workspace=classic require
one of the two confirmed, non-anonymous accounts in playgroundAccess. Check
on the server before rendering any workspace. The legacy backend beta list
alone does not grant entry. Other visitors see the coming-soon page.

On /edit, attach a recording, type a direction (up to 1,200 characters), then
choose Edit ↑ or press Cmd/Ctrl+Enter. This creates a new local draft and
submits the direction once. A tiled wave replaces the timeline while processing.
The first valid cut is applied as a new version with Undo available. Later
requests show proposals. Reduced motion disables the transition and wave motion.
Elapsed time starts on entry. ETA uses the median of up to eight recent first
cuts on this account and device, with a minimum of three. Posting suggestions
use the highest viewed eligible upload in the loaded analytics filter. The
style pad adds pace and effects guidance to subsequent model requests.
Scene tools contains inspection, frame sharing, script illustrations and trims. No video frames are sent by this step. Use Standard
edit for YouTube, B-roll and references. TH styles and Faceless use a separate
LOQ control during the temporary window. A rendered Faceless MP4 must be
imported to review it in Studio.

Choose Saved cuts from /edit or open /edit?workspace=studio with a verified
tester account. Import one browser-playable recording per project (up to 5 minutes
and 256 MiB). Media, the brief, up to 40 cut states and 60 chat entries live in
account-specific IndexedDB on this browser and origin. Clearing site data removes
them. Export before switching devices. Editing after undo replaces the redo branch.

The timeline uses source seconds. Split a scene to isolate a range, then adjust
framing, mute, trim, reorder, remove or set a title. Tighten pauses inspects
local audio for sustained low energy. Review the cut before applying it.
Exact instructions such as "Zoom to 1.25x", "Split here", "Mute", "Title: Launch"
and "Trim first 0.4s" run locally. Other messages send the request, scene values,
relative playhead, project brief and recent chat context to POST /api/edit/director.
The authenticated route uses JarvisLabs DeepSeek Flash 1214 for Riv GO with the production-only RIV_JARVISLABS_API_KEY. Calls
may incur model charges. Optional frame sharing is described below. Suggestions affect one
scene or propose multiple storyboard beats and require Apply.

#### Two-person quality review
1. Both testers use the same source and direction in their own browsers. Start
   with "Trim first 0.4s" to check the first cut, undo and redo. Check preview and discard in chat.
   Try a freeform request separately. Check whether the proposal matches it.
2. Use Feedback at the first confusing or effective moment. Select a category,
   optional source skill, score (1 poor to 5 excellent), and describe what to
   keep or change. Record the hook, a mid-video change, and the payoff.
3. Check the downloaded MP4 against the preview for framing, text and audio
   sync. Inspect scene checks six frames and audio levels. It cannot judge
   storytelling, factual accuracy, natural delivery or visual repetition.
4. Copy saved notes into the review conversation with a shared test label.
   Compare each tester’s evidence before changing a skill. The copy includes
   timeline and source times, scene, displayed version, preview status, effect,
   project type and selected tier. Versions are history positions, not unique
   IDs. Only include information you intend to share in the note.
   Copying is optional and includes recent account reviews across projects.

#### Review memory
Apply deploy/playground/reviews.sql to Supabase before releasing the UI.
GET, POST and DELETE /api/edit/reviews require a verified tester and use the
signed-in session with owner RLS. POST accepts a client UUID and review. DELETE
accepts its UUID. Feedback shows the most recent 60 account notes. Remove an
account note there to forget it. Account reviews survive local draft deletion.
Previously local notes require Teach Riv. New notes saved while learning is
paused stay local. The learning switch is per browser in My taste & project notes.
Only include shareable editorial guidance in notes. The model may receive up
to 320 characters per matched example, plus effect, category and rating. No
file, project name, raw footage or chat is copied into the review table.

The director selects up to six recent examples by project type and source skill
from the latest 60 reviews, with general reviews also eligible. Newer examples
supersede older ones for the same category and effect. Bugs, interface and export
reports are excluded. Manual preferences and the current request take priority.
This is retrieval at request time. No shared weights or skill files are trained.
Deleting a note prevents its future retrieval but cannot remove past requests.

#### Faceless shots
In Studio, choose Faceless shots and paste a script for the selected recording.
Use one short line per beat or prefix every line with scene-relative seconds
such as [0] and [2.5]. Untimed lines are evenly spaced. Plain paragraphs split
into groups of up to six words. Each line must fit 80 characters. The planner
uses keyword matches and illustration fallbacks, splits holds over 3.5 seconds
and keeps the original audio and mute state. Low visual relevance and motion
ratings suppress the corresponding illustration, subject to taste overrides.
Check timing before applying. These shots replace the picture and any burned-in
captions. They do not generate a new voice track or require a running LOQ job.

LOQ and playground previews use directShots with caption times. Preserve the
relative paths when building a new renderer from frontend-next.

```sh
npx tsc src/app/edit/playground/{draw,shots,plan}.ts --module commonjs --target es2022 --skipLibCheck --outDir /tmp/riv-scenes --esModuleInterop --resolveJsonModule
cp ../deploy/playground/frames.cjs /tmp/riv-scenes/playground/
```

Install both generated playground/ and studio/ folders under a private worker
release directory with @napi-rs/canvas available. The worker entry frames.cjs
requires ./scenes-v2/playground/frames.cjs. The studio/ folder includes the
Natural Earth map and river JSON. Keep the existing temporary deadline and
test with synthetic timeline.json before switching the entry point.

MP4 export uses MediaBunny and browser WebCodecs at 30 fps up to 1080p with AVC
and AAC where supported. It runs independently of the LOQ queue. Test with
npx vitest run src/app/edit/studio/cut.test.ts src/lib/riv-director.test.ts
from frontend-next. Tests stub the model provider.

### Visual Studio beta
Inspect scene decodes six frames locally. The explicit Send 6 frames checkbox
attaches JPEG samples to the next chat request only. The server accepts at most
six inline JPEGs and a fixed GO or Pro model choice. Riv GO uses DeepSeek and
Riv Pro selects anthropic/claude-opus-5.6. Pro uses AI Gateway. Both may incur charges
and require provider access. No audio or complete recording is sent. Review any
proposed storyboard (2–8 beats within the selection) before applying it.

Find cuts compares low-resolution color histograms at 4 Hz. Inspect and export
checks flag low contrast, low luminance and possible visual repetition. Sampling
can miss defects and has no audio or factual validation. Local maker controls
include push, focus, kinetic title and two subject-specific replacement visuals
for the Siliguri Corridor and camera lens assembly. The regional map uses
generalized Natural Earth outlines via world-atlas countries-10m and Natural
Earth 10m river centerlines, with the world-atlas license alongside atlas.json.
The transport icons are illustrative. These scenes replace source pixels,
including baked-in captions. They retain source audio unless muted.

My taste & project notes stores device-local preferences in the existing
account-specific IndexedDB. Explicit notes and net motion choices of three or
more inform model prompts while enabled. Project notes remain independent.
Forget preferences clears the local preference record, not prior messages.

### Studio context and audio review
General retains older taste records. Other project types have separate effect
history. The last 12 choices per effect inform suggestions after a lead of at
least three votes and a two-thirds majority. Explicit Prefer/Avoid choices take
priority. Pause learning or forget a preference from My taste & project notes.
Cinematic drift uses source footage. Editorial cutouts replace the image and use
the supplied title. Local scene and export review check unmuted audio for
sustained silence, low level and likely clipping. Timecoded observations can
accompany model requests. These checks cannot evaluate a narrator's acting.

### Temporary Faceless narration
Use the LOQ runtime with websockets 17.4. The private worker tries the following
OpenRouter models in order, discarding incomplete audio before each retry.

1. heygen/heygen-voice-1-turbo:free via audio/speech, using the selected voice.
2. inworld/inworld-tts-2-flash-realtime:free via the realtime WebSocket API.
3. inworld/inworld-tts-2-realtime:free via the same API.

The selected HeyGen voice defaults to Bram. Inworld substitutes Dennis or Ashley.
The actual provider and voice appear in the first cue's direction. All paths use
one continuous script with native word timing and mono 44.1 kHz PCM. Caption
grouping happens after synthesis. A dedicated OPENROUTER_TTS_API_KEY in the
service dotenv takes precedence over OPENROUTER_API_KEY for narration only.
Keep account privacy settings unchanged. A ZDR rejection skips that provider.
Free routes may expire. Exit 42 means no free route produced usable timed audio.
No Flite or paid voice fallback. Script generation remains separate from speech.
Check with python3 -m pytest deploy/playground/test_riv.py from the repo root.
Keep the session deadline and free clipping priority.

### Create Faceless video in Studio
From /edit choose Create Faceless video. Enter a topic or supply the script.
Plan shots with Riv GO sends text and enabled owner-scoped review examples for
one Director and Art Director request through JarvisLabs. Planning may incur
model charges. POST /api/edit/faceless accepts script, topic, projectType and
learn. Use 4–360 words and at most 3,200 characters for supplied scripts, or
up to 500 characters for a topic. Inspect the story, look and shot list.
Change a scene or camera before choosing Record & open Studio.

POST /api/edit/narration accepts script and voice. The Node 26 function uses
OPENROUTER_TTS_API_KEY on the server. It tries HeyGen Voice Turbo Free,
Inworld Realtime TTS-2 Flash Free and Inworld Realtime TTS-2 Free in order.
Never weaken zero retention or substitute a paid voice. The streamed WAV
includes X-Riv-Voice and optional X-Riv-Timing-Ms word starts. Partial timings
fall back to weighted estimates. A provider outage leaves the shot list available.

Studio stores the WAV and editable shot list in the current account's IndexedDB.
Three.js draws twelve physical scenes using orbit, track, macro, push or wide.
Station clock, satellite, processor, wind farm and DNA shots use procedural meshes.
The director can bring back a motif for the payoff. Local script cuts also match
these subjects and honor blocked effects.

New narrated drafts start with music at 45% and effects at 55%. Older drafts
remain voice-only until adjusted. The Sound design controls persist with the
draft. Studio synthesizes a score and effects in the browser from the edited
sequence, ducks them under speech and keeps one cue across caption splits.
Preview and export share a mix made from the original 44.1 kHz mono PCM16 WAV.
Voice only bypasses synthesis. If mixing fails Studio reports the fallback
and plays the original narration.
Map and type treatments use canvas. WebGL failure can use flat illustrations.
The initial Critic samples frames, tries alternate views for repeated framing,
and flags exposure, caption pace or low variation. Its report describes the
initial cut. Review the export separately. The film is vertical at 1080×1920
and 30 fps. Playback and encoding use the same renderer. The selected camera,
title and timeline edits persist with the draft. This flow is independent of
the retired LOQ queue and the free clipping worker.

From frontend-next run npx vitest run, npx tsc --noEmit and npm run build.
For a manual check, use a short script with several shots, confirm the voice
and timing label, play, seek, change camera, export MP4, reopen Saved cuts and
check the same timeline. The editor's Faceless shots command on an existing
recording keeps its original audio.

## Recorded Remotion skills (December 29 integration)

Open Standard edit at /edit?workspace=classic with a signed-in tester account.
The selector appears only when the API returns remotion_skills=true. A file
or YouTube recording provides both speech and picture. For Faceless the audio
comes from that recording. The separate browser narration flow is unchanged.

The shared intake accepts brief.skill (th1, th2, th3, faceless). Explicit selection
takes precedence over an opening [TH1], [TH2], [TH3] or [FACELESS] prompt tag.
Faceless also accepts faceless_mode and language. These controls apply to
submitted jobs. Saved text briefs do not store dropdown choices.
After take cleanup, the worker compiles clip-relative words to
meta.style_overrides[skill]. The second creative pass is skipped. An explicit
plan requires Remotion, even with a different default for ordinary clips.

- TH1 needs a configured worker Edit model and a valid educational plan.
  Trusted pretrimmed media jobs are supported by scripts/th1_render.py offline.
- TH2 accepts owner-resolved B-roll. Faceless accepts owner-resolved photos. TH1 and TH3 reject attachments.
- TH2, TH3 and Faceless can use deterministic plans when model output is unavailable.
  Faceless offers five treatments sharing template elements. Mode selection does
  not source maps, construct arbitrary 3D worlds or translate a recording.
- Keep the browser JarvisLabs key separate from worker EDIT_GO_API_KEY or
  EDIT_LLM_API_KEY. No new voice endpoint or temporary LOQ session is required.

Build remotion-renderer with Node 22 using npm ci, npm run typecheck, npm test,
npm run build and npm run test:render with FFmpeg and a local REMOTION_BROWSER_PATH.
Generate offline test cues with python scripts/make_fixtures.py and
python scripts/generate_mock_effect_sfx.py before backend rendering tests.
Roll out the rebuilt worker before the API. Check the two tester addresses against
EDIT_BETA_EMAILS when configured. Verify an allowed response and a completed
recording before expanding access. Roll back the API first to hide the controls,
drain outstanding Edit jobs, then roll back the worker. Vercel deploys only the UI.

### Private creative controls for recorded skills

In Standard edit, choose TH1, TH2, TH3 or Faceless and enter a direction.
The gated access response includes `motion_library` when Remotion skills are
available. Each reference is an original graphic with a preview, intent,
keywords and entrance direction. The 100 entries in `shared/edit-library.json`
combine 20 graphic families and five entrances. Rebuild the contact sheet and
ID index together from `remotion-renderer/` with a local Chromium executable
in `REMOTION_BROWSER_PATH` and `node src/library/preview-sprite.mjs`.

The optional `brief.creative` object supports an exact motion ID, auto or off,
slow/balanced/fast pacing, a hex accent, modern/editorial/display titles,
none/paper/grain/grid textures and off/soft/full effects. Auto matches phrases
in the edited transcript to catalog keywords locally after the skill planner
runs. A fixed choice repeats at eligible phrases. Pacing affects accent spacing
and duration. Sixteen synthesized one-shots cover eight sound families and
duck under timed speech. Save my style stores defaults per user in this browser.
The retention checkbox is separate and starts unchecked.

For timestamp revisions, opt in before submission. The worker hard-links
eligible clean frames under `temp/edit-revisions` on the API's shared volume.
The limit is 256 MiB per recording, with at least 2 GiB free. Lookup expires
six hours after framing. The premium worker sweeps expired links every five
minutes while available. Missing storage or a failed link leaves the finished
MP4 available. Only the owner can revise cues. Seek the original, shift a cue,
change its color or select a replacement, then export to see the changes.
The server uses the stored speech, duration, scene plan and assets. It rejects
overlap and out-of-bounds changes. A missing clean source returns HTTP 409.
Revisions are separate exports. No external reference collection or automatic
learning from prior approvals is included.

Run `python -m pytest backend/tests/test_creative_workflow.py backend/tests/test_edit_library.py backend/tests/test_edit_revisions.py -q`
with backend dependencies. Run the renderer checks above and the frontend
Vitest suite. Deploy renderer assets, worker and API together in that order
before using the new controls. Keep private access unchanged.

### Faceless editorial collage

The editorial_collage renderer selects original SVG artwork from the timed
phrase. A single supported numeric percentage can drive a ring. Time and
money keywords select a clock or coin stack. Other phrases use an eye or
quotation mark. The paper and highlighter animate independently of the
caption track. Optional library accents sit below captions. The recording
supplies audio only. This is a small keyword-based illustration set with
limited language coverage. It does not retrieve archival photos or verify
claims. Test with `node --test test/editorial.test.mjs` in remotion-renderer.

### Faceless photos and 3D scenes

In the private recorded workflow, select Faceless and attach up to six JPG,
PNG or WebP photos you have rights to use. Replace filename keywords with
words spoken in the recording, or pin a photo to a second on the edited
timeline. A pin takes priority over matching words. Each entry can fill one
scene and each scene can use one photo. Unmatched entries are skipped.
The planner matches labels locally. It does not analyze image content or
source online photos. Only the owner-resolved asset ID enters the plan.

The renderer rotates between a taped print, a full-width torn print and
a circular crop. Matched photos replace the scene artwork in any Faceless
mode. Unmatched scenes keep the mode's artwork. The 3D explainer projects
a moving orbital model, double helix or layered processor on a CPU canvas.
Selection uses phrase keywords and falls back to rotating these three
illustrations. These scenes are illustrative and are not scientific simulations.
Use the existing Remotion smoke suite and backend/tests/test_faceless_photos.py
for the upload-to-render contract. Deploy the renderer and worker before
the API and UI. Keep API and worker temp storage shared.

## Workspace Riv chat

POST `/api/edit/riv` accepts same-origin JSON for `talking-head` and `faceless`.
Verify the Supabase user and existing tester allowlist on every request. A workflow
name alone never grants access. Clipping, task links and empty workspaces show
updates only. Keep the public clipping launch independent from chat. To expand
access later, add a separate server entitlement and test it before exposing the
composer. Do not broaden the shared editor tester list to release chat.

The server sends up to 800 characters of the message, the last 1,600 characters
of the brief and up to two recent exchanges to the existing Riv GO provider.
Chat uses the server-only `RIV_JARVISLABS_API_KEY`. Setting
`RIV_WORKSPACE_CHAT=off` and redeploying disables this endpoint. Provider
inference can cost money. The per-user throttle allows ten calls per minute,
two seconds apart, per warm instance. It is not a global spending limit.
Add durable quotas before a public rollout.

No file attachments, source URL fields, task records, pipeline prompts, tools or
job actions are available to this route. Do not include secrets in chat or notes.
The text filter is only a precaution. Even if a model ignores instructions, the
server can return only fixed copy selected by validated workflow-specific keys.
The user can add a suggestion to the brief or undo it. Chat history stays in
component memory. This boundary applies to workspace chat only. The existing
Studio director and generation routes have separate contracts.
