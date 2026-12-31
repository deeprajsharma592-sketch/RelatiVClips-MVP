# RelatiV Edit — Consistency Benchmark & Customer Validation Pilot Plan

Status: **Preparation Only (No External Outreach or Billing Active)**  
Updated: **2026-12-31**

This document defines two strictly separated evaluation tracks:
1. **Verified Technical Consistency Track (15–20 genuinely unseen authorized recordings)** — measured automatically by deterministic QA & cut accuracy.
2. **Human & Customer Validation Pilot Track (5 creators × 2 real posts each)** — measured from independent creator sessions, publication, and willingness to pay.

> **Rule:** Never blend verified technical metrics with human outcome metrics in reports or dashboards.

---

## 1. Track A — Unseen Footage Consistency Benchmark (Target: 15–20 Recordings)

### Current Available Inventory vs. Explicit Footage Gaps

| # | Recording / Set | Type | Language | Duration | Status |
|---|---|---|---|---|---|
| 1 | Distribution multi-take (`1.src`–`11.src`) | Educational / personal brand (11 raw takes) | English | 92.3s raw → 18.0s | ✅ Verified (Phase 2.5 & 3) |
| 2 | Single-file rough take (`4+8+9+10`) | Educational (in-camera abandoned starts & stumbles) | English | 30.2s raw → 14.8s | ✅ Verified (Phase 2.5) |
| 3 | Chirag Maru (`12.src`) | Handheld casual intro, clean single take, rotated 3:4 | English | 17.4s | ✅ Verified (Phase 2.5, 3, & Phase 5 uncached LOQ VLM cold `82.5s` / warm `0.000s` / unavailable `0.118s`, `1.66 ms` sync, + cross-clip memory transfer from `13.src`) |
| 4 | Paper Boat Coffee (`13.src`) | Handheld product demo, mirrored 3:4, entry blur + tail lean-in | English | 10.4s → 9.3s | ✅ Verified (Phase 2.5 & 3) |
| 5–20 | **11–16 Additional Unseen Authorized Recordings Needed** | See gap matrix below | Hindi, Hinglish, English | 30s–5m | ⚠️ **Gap — Needs Authorized Footage** |

### Explicit Footage Gaps to Fill Before Broad Launch
- **Hindi & Hinglish talking-head takes (4–5 clips):** mixed Devanagari/Romanized transcripts, code-switched restarts (*"wait ek second..."*, *"haan toh basically..."*), natural filler pacing.
- **Longer multi-take sessions (3–4 clips, 2–5 min raw):** multiple topic changes, mid-session silences, 5–8 retakes per paragraph.
- **Diverse lighting & framing (3–4 clips):** dim indoor warm tungsten, bright backlit window, desk webcam landscape, walking handheld outdoor.
- **Product & screen/prop demos (3–4 clips):** holding skincare/gadgets/books, pointing at physical labels, un-mirrored vs. mirrored phone camera.
- **Different speakers & vocal cadences (2–3 clips):** fast talkers (>3.8 wps), slow reflective educators (<2.0 wps), soft-spoken voices with higher room noise.

### Verified 5-Consecutive Live-AI Baseline (2026-12-31, Zero Replays, Zero Manual Transcripts)
Executed end-to-end via `unified_edit_router` using local `whisper-cli -ml 1 -sow -ojf` (`.words-v2.json` config-keyed cache) + live `deepseek-v4.1-flash-1214` (initial plan + localized revision + locked-scene `409` + undo) + explicit FFmpeg export + duplicate-retry reuse (`five_live_sessions_summary.json`):

| # | Session | Plan (`s`) | Live Revision (`s`) | Export (`s`) | Duplicate Export Retry (`s`) | A/V Sync (`ms`) | Commercial Equiv (`USD`) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `12.src` (Chirag Maru) | `0.00`* | `0.48` | `20.89` | `0.003` | `0.00` | `$0.0036` |
| 2 | `13.src` (Paper Boat) | `8.22` | `0.38` | `12.44` | `0.003` | `0.00` | `$0.0034` |
| 3 | `2+8+10.src` (Multi-take) | `14.06` | `0.46` | `10.37` | `0.004` | `33.33` | `$0.0042` |
| 4 | `1.src` (Dist Take 1) | `8.82` | `0.52` | `4.81` | `0.003` | `0.00` | `$0.0029` |
| 5 | `3.src` (Dist Take 3) | `8.23` | `0.49` | `4.94` | `0.003` | `0.00` | `$0.0030` |

- **Result:** `5/5` consecutive passed (`100%` live DeepSeek), `max_av_sync_delta_ms = 33.33 ms` (`<= 50 ms` target), **total commercial-equivalent spend across all 5 edits + 5 revisions + 5 renders = `$0.0171` (`$0.0034 / successful export`)**, `$0.00` actual spend on existing credits. (`*` Session 1 hit idempotency reuse cleanly on re-run.)
- **Repeatable benchmark runner:** `python scripts/benchmark-unified-edit.py --manifest <manifest.json> --out <out_dir>` (supports `--enable-vlm` when LOQ is online).

### Verified Technical Metrics (Per Recording — Automated Only)
- `av_sync_delta_ms` (target: `<= 50 ms`)
- `qa_gate_passed` (schema, beat contiguity, caption safe-zone clearance, asset existence/license, source_map round-trip)
- `font_parity_locked` (bundled OFL SHA-256 manifest present)
- `mistake_removal_precision` (stumbles/restarts removed without clipping active syllables or meaningful pauses)
- `important_content_removed_flag` (logged whenever a non-duplicate substantive phrase is dropped)
- `cost_ledger` (`actual_spend_usd`, `commercial_cost_usd`, `unknown_stages`, `retries`, `render_elapsed_sec`)

---

## 2. Track B — 5-Creator Customer Validation Pilot (Preparation Only)

> **Guardrail:** Preparation & measurement protocol ONLY. Do not send external outreach, invites, or billing links until explicitly authorized.

### Cohort Shape
- **5 active recurring talking-head creators** across educational, personal-brand, and product niches.
- **2 real posts per creator (10 total real posts)**, edited independently inside `/edit` without hands-on developer intervention.
- **Workflow tested:** upload raw recording(s) → `"Just edit it"` first cut → browser preview → conversational corrections + optional `"remember this"` preference saves → explicit Export → repeat independently on Video 2.

### Human Outcome Metrics (Strictly Separate From Technical Metrics)

| Metric | Video 1 Baseline | Video 2 Follow-Up | Target Signal |
|---|---|---|---|
| **First-cut publishability** (creator-judged 1–5 + binary *would publish with minor/no tweaks*) | Recorded per creator | Compare delta vs. Video 1 | Upward shift on Video 2 via remembered preferences |
| **Corrections per post** (count & kind: cut, visual swap, caption, pacing, tone) | Counted via `EditSessionState` | Expect fewer repetitive style fixes | Demonstrable drop on recurring style corrections |
| **Important content mistakenly removed** (creator-flagged count) | Recorded per post | Recorded per post | Target `0` unrecoverable losses (1-click take restore) |
| **Active editing time saved** (creator self-reported usual workflow min vs. RelatiV active min) | Baseline minutes | Video 2 minutes | Meaningful time savings on repeat posts |
| **Actual publication** (did the creator post the exported video on Instagram/YouTube/LinkedIn?) | Binary + platform | Binary + platform | Real public posts, not just "looks nice" feedback |
| **Willingness to pay & repeat paid use** | Post-pilot interview | Confirmed paid renewal | **Early signal: 3 of 5 paying & returning → next gate: 10–20 paying customers** |

### Mid-January Local CLI / Agent Harness Decision Gate
- **Decision rule (not automatic):** Build/ship the local CLI/agent harness reusing the exact `UnifiedTimeline` JSON & skills **only if** web pilot evidence shows clear creator/power-editor demand (e.g., local raw-folder workflows, multi-GB multi-take batches, or agency scripting). Otherwise keep engineering 100% focused on the web `/edit` talking-head loop until 10–20 paying customers are retained.
