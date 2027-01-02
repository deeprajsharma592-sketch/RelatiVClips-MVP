# Talking Head validation plan

Updated January 2, 2027. The fresh benchmark and creator pilot have no participants or results yet. Keep footage, consent records, account identifiers and filled-in reports outside Git.

## P1 — 19 fresh recordings

The January 2 Distribution and Paper Boat exports are regression examples. Exclude all previous recordings, including takes 1–11, their recombinations, Chirag and Paper Boat. Count a multi-take project once. A retry belongs to the same recording.

### Proposed sample

| Primary Bucket | Slot IDs | Count | Required Characteristics |
|---|---|---:|---|
| English talking head | `R01`–`R04` | 4 | Educational / personal brand. clean single & light-stumble takes |
| Hindi talking head | `R05`–`R07` | 3 | Spoken Hindi. check Devanagari/Romanized transcript & caption rendering |
| Hinglish talking head | `R08`–`R10` | 3 | Code-switched restarts (*"wait ek second..."*, fillers, natural pauses) |
| Longer multi-take (2–5 min raw) | `R11`–`R13` | 3 | 5–8 retakes, mid-session silences, topic shifts (include ≥1 HI/Hinglish) |
| Product / prop demos | `R14`–`R15` | 2 | Held product/label pointing, mirrored vs. un-mirrored camera |
| Emotional / reflective | `R16`–`R17` | 2 | Quiet, personal, or high-energy peak moments. test restraint & pacing |
| Low-light or outdoor handheld | `R18`–`R19` | 2 | Dim warm tungsten, backlit window, or walking outdoor noise/motion |
| **Total Fresh Authorized** | **`R01`–`R19`** | **19** | **Zero overlap with prior demo cases** |

Vary speakers, speech rates, acoustics and camera orientation within these groups. Aim for at least eight distinct speakers, including a landscape webcam recording. Verify consent for each processing location and provider before uploading.

### Collect evidence

1. Assign a recording ID and enter one row in a private copy of the [benchmark sheet](pilot-p1-benchmark-template.csv). Record the manifest as a JSON list with `name`, `files`, `language` and `content_type`. Language is a reporting label. Confirm the speech model supports each input before running it.
2. Check the [staging runbook](STAGING-DEPLOY-RUNBOOK.md). With approved footage and inference budget, use `python scripts/benchmark-unified-edit.py --manifest <manifest.json> --out <private-directory> --enable-vlm`. This local harness uses a test principal and a direct API client. Run account isolation and real revisions separately with signed-in users.
3. Copy `technical.ok` into `export_ok` and `duration_sec` into `output_duration_sec`. Planning time includes transcription and visual analysis. Use the stored ledger entries for stage durations and retry costs. Count each failed or retried call once even when both flags apply. Record new attempts separately in a private log, then consolidate by recording ID. Leave missing costs and human ratings blank.
4. Report successes out of 19, median and 90th percentile time by duration group, and measured spend across all attempts divided by successful exports. Report known subtotals and missing items whenever the full cost is unknown. Keep actual charges and commercial estimates separate.
5. A reviewer should compare each cut with its source. Mark omissions with timestamps, check every product name and quantity, and explain whether each graphic or B-roll choice helps the story. Compare consecutive edits for variety. Record the corrections required before publication. Verify saved preferences on a different recording and check that a second owner never inherits them.

| Dimension | Fields in `pilot-p1-benchmark-template.csv` | Notes / Honest Caveats |
|---|---|---|
| **Actual latency** | `transcribe_sec`, `vlm_sec`, `plan_sec`, `revision_sec`, `export_sec`, `duplicate_retry_sec`, `total_sec` | Cold vs. warm VLM must be noted. include lock-contention wait if LOQ is busy |
| **Retry & failure costs** | `failed_attempts`, `retries`, `failure_stage`, `failure_code`, `retry_actual_usd`, `retry_commercial_usd`, `actual_spend_usd`, `commercial_cost_usd`, `unknown_cost_stages`, `unmeasured_stages` | Always include aborted/failed attempts in the numerator for cost-per-successful-export. never substitute `$0` for unknown rates |
| **Creative variety** | `art_direction_preset`, `scene_count`, `distinct_primitives_used`, `transitions_used`, `editorial_principles_used`, `creative_variety_note` | Check whether consecutive recordings receive distinct, story-fit pacing/layout instead of one repeating template |
| **B-roll & visuals** | `broll_scene_count`, `visual_source_tiers`, `visual_license_issues`, `object_label_issue_flag` | Track `creator_asset` / `licensed_stock` / `generated` / `fallback`. flag any misleading stock or misread product label |
| **Preferences & memory** | `pref_scope_tested`, `prefs_applied`, `pref_remember_flag`, `cross_clip_transfer_observed`, `pref_error_flag` | Verify `remember=false` stays one-off while `remember=true` transfers across distinct recordings without leaking between owners |
| **Technical QA (auto)** | `av_sync_delta_ms` (`≤50 ms` target), `qa_passed`, `font_parity_locked`, `source_map_valid`, `mistake_removal_precision_note`, `important_content_auto_flag` | Deterministic Python/`ffprobe` checks only — strictly separate from human scores |
| **Human ratings (separate)** | `reviewer_id`, `review_date_utc`, `story_clarity_1_to_5`, `pacing_1_to_5`, `visual_relevance_1_to_5`, `emotional_appropriateness_1_to_5`, `caption_quality_1_to_5`, `professional_appearance_1_to_5`, `publishability_1_to_5`, `would_publish_binary`, `important_content_lost`, `word_timing_issue_flag`, `object_label_issue_flag`, `reviewer_notes` | Rate *after* watching full exported MP4 with audio |

### Earlier English baseline

These five December 31 sessions used local Whisper, Flash 1214 and FFmpeg. The first reused an existing session. The measured total of $0.0171 commercial equivalent and $0 in additional charges excludes the new multilingual and longer recordings.

| # | Prior Session | Plan (`s`) | Live Revision (`s`) | Export (`s`) | Dup Retry (`s`) | A/V Sync (`ms`) | Commercial Equiv (`USD`) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `12.src` (Chirag Maru) | `0.00`* | `0.48` | `20.89` | `0.003` | `0.00` | `$0.0036` |
| 2 | `13.src` (Paper Boat) | `8.22` | `0.38` | `12.44` | `0.003` | `0.00` | `$0.0034` |
| 3 | `2+8+10.src` (Multi-take) | `14.06` | `0.46` | `10.37` | `0.004` | `33.33` | `$0.0042` |
| 4 | `1.src` (Dist Take 1) | `8.82` | `0.52` | `4.81` | `0.003` | `0.00` | `$0.0029` |
| 5 | `3.src` (Dist Take 3) | `8.23` | `0.49` | `4.94` | `0.003` | `0.00` | `$0.0030` |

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
