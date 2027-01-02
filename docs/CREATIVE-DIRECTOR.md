# RelatiV Edit — Unified Creative Director Strategy & Execution Roadmap

Status: **Active (Updated 2026-12-31 — Six Reevaluation Decisions Locked)**  
Repo: `RelatiV-reels` (`feat/reels-first-cut`) · Render verification host: **LOQ (`relativserver`)**  
Commercial milestone: **5-creator validation pilot (3/5 paying & returning early signal) → 10–20 paying customers** · Mid-January decision point for local CLI/agent harness based on evidence of need.

This document is the single source of truth for RelatiV Edit's unified scene-by-scene talking-head editing architecture.

---

## 1. Locked Strategic Decisions (2026-12-31 Reevaluation)

1. **Launch Focus — Recurring Talking-Head Edits First:**
   - Core product path for educational, personal-brand, and product creators: **best-take selection → intelligent cuts → relevant visuals & captions → conversational corrections → editable creator preferences → instant browser preview → explicit export**.
   - Keep **Faceless generation in limited beta** (do not let it block or dilute talking-head reliability).
   - **Defer** autonomous creative AI critique loops, advanced 3D/Three.js animation, and custom model training.
   - Keep **deterministic technical QA + creator feedback/approval** as the quality gate.
2. **Unseen Footage Consistency Benchmark (15–20 Authorized Recordings):**
   - Test consistency across 15–20 genuinely unseen, authorized recordings spanning speakers, lighting, languages (including **Hindi/Hinglish**), products, recording styles, and longer multi-take sessions.
   - Start with available unseen material and explicitly record footage gaps (see `docs/PILOT-VALIDATION-PLAN.md`).
   - Track creator-judged first-cut publishability, correction count, active time saved vs. usual workflow, important content mistakenly removed, and actual publication.
   - **Always keep verified technical metrics strictly separate from human outcome metrics.**
3. **Editable, Resettable 3-Scope Memory:**
   - Separate **project-only directions**, **per-creator defaults**, and **content-type preferences** (`educational`, `personal_brand`, `product_showcase`).
   - Distinguish one-off corrections (`remember=False`) from explicit *"remember this"* choices (`remember=True`).
   - Keep private correction signals strictly consent-based (`consent_private_signals`). Verify improvement on a follow-up second video.
4. **Reversible AI Decisions (Prioritized Over Extra Model Integration):**
   - Preserve original raw footage, rejected alternate takes (`take_scores`/`rejected_takes`), lossless bidirectional `source_map`, and immutable timeline version history (`TimelineVersion`).
   - Allow restoring a specific take, replacing one visual, locking scenes, and undoing/redoing any change without altering unrelated decisions.
   - Reuse unchanged assets and narration, preview changes in browser, and **export the exact approved timeline only on explicit request**.
5. **Full Unit Economics & Cost-Per-Successful-Export Telemetry:**
   - Track every stage: transcription, visual analysis, planning, chat revisions, retrieval, generation, failures/retries, storage, and rendering.
   - Distinguish **actual spend** (e.g., `$0` on existing free/prepaid credits or local LOQ compute) from **normal commercial cost**, and **explicitly label unknowns**.
6. **Customer Validation Pilot Alongside Development (Prep Only — No Outreach/Billing Yet):**
   - 5 creators × 2 real posts each, editing independently (see `docs/PILOT-VALIDATION-PLAN.md`).
   - Observe corrections and improvements on video 2, actual publication, willingness to pay, and repeat paid use (`3/5` paying & returning = early signal → `10–20` paying customers).
   - Mid-January is a **decision point** (not an automatic commitment) for the local CLI/agent harness based on pilot evidence.

---

## 2. Core Pipeline Architecture (Story-First, Semantic Vision, Reversible)

```text
Raw Recordings (single rough take OR multiple raw takes with stumbles/retakes/products)
  ↓
Stage 1: UNDERSTAND FOOTAGE & NARRATIVE CUT (Phase 2.5 ✅ Done)
  - Cached Whisper word timestamps + adaptive audio envelope + lightweight 2-fps visual cues
  - Automatic best-take selection, abandoned-start & stumble removal, natural pause preservation
  - Preserves original footage paths, rejected alternate takes, and lossless SourceCutMap
  ↓
Stage 1.5: BOUNDED TIME-ALIGNED SEMANTIC VISION (`semantic_vision.py` ✅ Done)
  - Bounded keyframes (<= 6 frames, 384px, disk-cached by video fingerprint) via local `qwen3-vl:4b`
  - Captures visible products, gestures, expressions, demonstrations, and framing notes tied to
    (t_cut, source_id, source_t) with confidence & uncertainty; honest `available=False` fallback
  - Strictly distinguishes unseen reference URL/notes (`metadata_only_unseen`) from analyzed references
  ↓
Stage 2: WHOLE-STORY PLAN → UNIFIED CREATIVE DIRECTION & MEMORY (Phase 3 ✅ Implemented & Proved)
  - Plans WHOLE STORY FIRST (`StoryPlan`: message, viewer feeling, strongest moment, attention shifts,
    visual metaphor, protected human/product moments, opening/ending loop, intensity curve,
    adaptive speaker presence with NO rigid 55% floor, and 2–3 relevance-selected editorial principles)
  - Full-ending transcript windowing guarantees visibility of the ending even on 5–10 min recordings
  - Default planner: DeepSeek v4.1 Flash 1214 (existing authorized credits, reasoning_effort="none")
  - Expensive models (e.g. Sonnet 5.6) reserved ONLY for explicitly authorized needs with verified ID
  - Zero silent paid fallbacks, zero automatic Opus calls
  - Consumes Phase 2.5 source_map + cached transcript + sampled frames + semantic VLM + 3-scope memory
  - Default flow: "Just edit it", optional directions/references, selective TH1/TH2/TH3 influences,
    dynamic intensity (`quiet|steady|rising|peak|reflective`), meaning-driven transitions
    (`cut|crossfade|dip_dark|dip_paper`), and optional visual callbacks (`callback_of`)
  - Emits ONE cohesive, editable, versioned UnifiedTimeline + full Cost Ledger
  ↓
Stage 3: VISUAL SOURCING (Phase 2 ✅ Done — 3-Tier Shared Visual Director)
  - Priority: 1) Approved creator assets/archives (especially for personal claims!)
    → 2) Commercial-safe licensed stock + Metaphor Ideation
    → 3) Selective authorized generation → 4) Graceful kinetic_typo/speaker_camera fallback
  - Preserves License Whitelist, Agency Blocklist, magic-byte/resolution & watermark checks
  ↓
Stage 4: DETERMINISTIC TECHNICAL QA GATE (`qa_gate.py` ✅ Done — Zero Autonomous AI Critic Loops)
  - Deterministic checks: schema validity, beat coverage/contiguity, 0ms A/V sync, caption
    safe-zone clearance, protected-moment integrity, asset existence/license, source_map integrity,
    bundled font parity
  ↓
Stage 5: REVERSIBLE REVISIONS, INTERACTIVE BROWSER PREVIEW & EXPLICIT EXPORT (Phase 5 — Next)
  - EditSessionState: immutable timeline versions, scene locks, replace-one-visual, restore-take,
    patch-only-affected-scenes, undo/redo, reuse unchanged assets & narration
  - Interactive browser preview throughout /edit chat; NO full server render on every tweak
  - Final LOQ/cloud Python+FFmpeg export ONLY on explicit Export button or unambiguous chat request
    using the exact approved timeline snapshot & locked assets (bundled OFL fonts, 0ms sync)
```

### Lightweight Editorial Principles & Progressive Visual Craft Roadmap
- **Shared editorial principles (`editorial_principles.py`):** 6 reusable, relevance-selected principles (*show scale through creator archive*, *shift pace for reflection*, *repeat opening motif for payoff*, *protect human/product proof*, *metaphor over literal stock*, *earned visual restraint*). No TH4 template, no copying any Reel, no bulky library or training.
- **Progressive craft roadmap (post-validation):**
  - *Next craft tier (progressive):* depth-aware typography (clean subject/foreground separation behind hero typography where subject masks are reliable).
  - *Explicitly deferred until after customer validation (10–20 paying customers):* multimedia walls, independent 3D layers, reflections, virtual cameras, Three.js scenes, and custom model training.

---

## 3. The 6 Shared, Configurable Scene Primitives

Every beat renders through one of 6 composable primitives governed by a single Global `ArtDirectionLock` (`minimal_editorial`, `high_energy_premium`, `educational_explainer`, `warm_documentary`, or `custom`):

1. `speaker_camera` — `cover` or `fit_width` (for 3:4 product clips), `flip_x`, `push_in`/`punch_in`/`drift`, readability scrim, captions & accent strokes.
2. `editorial_cutout` — textured canvas + defringed zero-halo etching/cutout + rise/dissolve motion + headline typography.
3. `kinetic_typo` — high-contrast staggered typography card with auto-measured inline prefix lockups and underline/strike strokes.
4. `concept_diagram` — `arc_flow`, `step_cards`, `comparison`, `counter` (composable with cutouts).
5. `full_bleed_broll` — full-screen color-graded photo/video with Ken Burns motion, focal centering, and readability scrim.
6. `split_overlay` — `top_visual_bottom_speaker`, `top_speaker_bottom_visual`, or `card_over_speaker`.

---

## 4. Server & Deployment Parity Guarantee (Locked in Phase 1.5)

1. **Bundled Static SIL OFL Fonts** (`backend/pipeline/unified_edit/fonts/`: `PlayfairDisplay-Italic.ttf`, `Inter-Bold.ttf`, `Inter-ExtraBold.ttf`, `Anton-Regular.ttf` + `OFL-*.txt`) resolved FIRST before OS fonts, logged via `font_manifest` SHA-256 prefixes on every render.
2. **Cross-OS Parity Verifier** (`backend/pipeline/unified_edit/parity.py`): macOS vs. LOQ Linux verified at **`SSIM = 0.9945`** (`mean_abs_diff = 0.67/255`).
3. **Single Production Path & Zero Silent Downgrades:** Workers execute the exact same `render_unified_timeline()` + `UnifiedTimeline` JSON; never silently swap failed model calls into ugly heuristic templates or unauthorized paid models.
4. **Preview-to-Export Parity:** Interactive browser preview must match the exact approved `UnifiedTimeline` and locked assets used at explicit final export.

---

## 4.5. Locked Cost, Model Routing & Unit Economics Policy (2026-12-31)

1. **Zero Paid VLM Critique in Production:** Production QA uses **$0 deterministic Python/`ffprobe` checks** (`qa_gate.py`: A/V sync, safe zones, overlap, missing assets, font parity). VLM visual critique is kept **offline for R&D / evaluation only** (saves ~$0.018/video).
2. **Hybrid Model Split (`deepseek-v4.1-flash-1214` + prompt-cached `Sonnet 5.6`):**
   - **Edit Go:** `deepseek-v4.1-flash-1214` (JarvisLabs) primary + minimal prompt-cached `Sonnet 5.6` strictly when needed (with tight output cap); benchmark pure DeepSeek + 20–30 Pro Technique Cards for Go.
   - **Edit Studio:** `deepseek-v4.1-flash-1214` for mechanical steps (`take_edit.py`, metaphor/stock queries, JSON repair) + prompt-cached `Sonnet 5.6` for full Creative Direction.
   - **Hard routing guardrail:** Never route `take_edit.py` or stock/metaphor filtering to Sonnet; zero automatic Opus calls.
3. **Homelab (LOQ) Image Model Primary ($0) + OpenRouter Failover:**
   - Wire `backend/pipeline/visual_director.py` Tier 3 to reuse `backend/pipeline/faceless/images.py`'s `LOQ_IMAGE_BASE_URL` / `LOQ_IMAGE_TOKEN` + `.relativ-spare-gpu.lock` (`concurrency=1` for 8 GB VRAM) with automatic OpenRouter failover, sharing one `$0` homelab-first image path across Talking-Head Edit and Faceless.
4. **LOQ-First Whisper + Audio-Hash Caching (subsequent optimization):** Prefer LOQ `faster-whisper` with RunPod only for burst overflow + transcript hash caching to remove ~$0.004–$0.010 RunPod cost on re-edits.
5. **Variable COGS & SaaS Gross Margin Targets (60s Talking-Head Edit, 100% credit burn, before ~5% Polar fee):**
   - **Edit Go (DeepSeek + minimal Sonnet 5.6):** `~$0.020/video` → at **400 cr** (+100 cr/extra min): **Go 92% | Pro 88% | Max (125k cr) 88%**
   - **Edit Go (Pure DeepSeek + LOQ Whisper):** `~$0.005/video` → at **400 cr** (+100 cr/extra min): **Go 98% | Pro 97% | Max (125k cr) 97%**
   - **Edit Studio (DeepSeek + full Sonnet 5.6):** `~$0.041/video` → at **600 cr** (+100 cr/extra min): **Go 89% | Pro 84% | Max (125k cr) 83%**
   - **Pricing levers:** Dedicated Edit SKU (`400 cr` Go / `600 cr` Studio + `100 cr/extra min` replacing inherited flat 250 cr Clip charge) + tighten Creator Max from 200k cr → **125k–140k cr** (or $59–$69/mo). Fixed infra: `~$65–$135/mo`.

---

## 5. Phase Execution Tracker

| Phase | Scope | Exit Gate / Verified Proof | Status |
|---|---|---|---|
| **Phase 1 & 1.5** | **Unified 6-Primitive Python/FFmpeg Compositor + Bundled OFL Fonts + Parity Lock** (`backend/pipeline/unified_edit/`) | Pure JSON renders on LOQ (~20s, `0.0ms` A/V sync) across distinct `ArtDirectionLock` presets; cross-OS Mac vs. LOQ `SSIM = 0.9945` with identical font SHA-256 manifests (`12/12` tests) | ✅ Done |
| **Phase 2** | **3-Tier Shared Visual Director + Audio Polish & SFX Track** (`visual_director.py`, `audio_polish.py`) | `43/43` tests passing; live LOQ run sourced `CC0` coffee beans + `CC BY 2.0` sunrise metaphor via Openverse + local `qwen3-vl:4b`, rendered unseen Paper Boat clip with `fit_width`, un-mirrored label, `75 mg` counter, and `--polish-audio` (`0.0ms` sync) | ✅ Done |
| **Phase 2.5** | **Narrative / Automatic Best-Take Selection & Mistake Removal** (`narrative_cut.py` + `take_edit.py`) | Verified on LOQ across 4 real-footage suites (`55/55` tests): 11-take distribution `92.3s → 18.0s` (`0.0ms` sync), single-file rough take `30.2s → 14.8s` (`0.33ms`), unseen Clip 12 `17.4s → 17.4s` (`0.0ms`), unseen Paper Boat Clip 13 `10.4s → 9.3s` (`0.33ms`), lossless `SourceCutMap` | ✅ Done |
| **Phase 3 & 4** | **Story-First Unified Creative Director (`deepseek-v4.1-flash-1214` default) + Time-Aligned Semantic VLM + 3-Scope Memory + Reversible Revisions + Editorial Principles + Cost Ledger + Deterministic QA Gate** (`director.py`, `story_plan.py`, `semantic_vision.py`, `editorial_principles.py`, `memory.py`, `revisions.py`, `cost_ledger.py`, `qa_gate.py`) | **`68/68` unified backend tests passing; LIVE `deepseek-v4.1-flash-1214` + LIVE LOQ `qwen3-vl:4b` end-to-end verified on real footage!** Isolated LOQ renders: Distribution (`dist_phase3_live_deepseek.mp4`: 9 scenes, 9 captions, `15.32s` render, `0.33 ms` sync, 0 QA errors/warnings, editorial paper/dark cards + animated `Your brain → Distribution → Customer's hand` arc + closing callback) & Paper Boat Clip 13 (`clip13_phase3_live_deepseek.mp4`: 5 scenes, 9 captions, `25.25s` render, `0.33 ms` sync, 0 QA errors/warnings, unobstructed opening product hold + animated `20→73→75mg` dark counter + unobstructed closing smile), plus live localized revision (`0.75s`, `$0.000104` commercial cost, locked scene untouched, undo verified) and VLM timeout/unavailable product-visibility guards (`clip13_phase3_protected.mp4`). | ✅ Done (Live DeepSeek + LOQ Verified) |
| **Phase 5** | **Authenticated Talking-Head Web Slice (`/api/v1/edit/unified/*` + `/edit/talking-head`) — P0 Media Correctness, Preview/Export Animation Parity, Automatic Uncached LOQ VLM & Cross-Clip Memory** | **Milestone 1 & Milestone 2 P0 + Automatic Uncached LOQ VLM + Preview/Export Parity + Cross-Clip Memory Verified:** (1) Server-validated opaque `media_ids` (`POST /media`, owner-isolated `/sessions/{id}/media/{source_id}` & `/assets/{asset_id}`); (2) `restore_alternate_take` respects locks (`409`), matches cluster span, realigns shorter/longer duration, words, captions, camera tracks & scenes, binds approval hash to BOTH timeline AND `source_map`, and `/export` materializes the exact versioned cut-master so exported frames & audible speech genuinely change (`mean_abs_diff=154.5/255`) and revert on undo; (3) **Preview/Export Animation & Transition Parity (`unified-preview-math.ts` + bundled `Inter-ExtraBold.ttf` / `Anton-Regular.ttf` / `Inter-Bold.ttf` / `PlayfairDisplay-Italic.ttf`):** matches `_draw_counter` (`easeOutCubic(rel / max(0.25, dur * 0.72))`, prefixes/thousands/units), `surface_colors` (`paper` uses `primary` cobalt accent), true `crossfade` alpha blend without dark wash vs V-curve `dip_dark`/`dip_paper`, plus `arc_flow`/`step_cards`/`comparison` and transcript-number audit; visually verified across 6 matched browser-vs-MP4 frames during & after motion (`browser_vs_export_parity_v3.jpg`: `t=2.90s` mid-crossfade, `t=5.90s` mid-dip_paper `26mg`, `t=6.22s` during counter `72mg=72mg`, `t=6.55s` settled `75mg=75mg`) plus 1.0× continuous narration playback across graphic cards; (4) **Automatic Uncached LOQ VLM on Unseen Clip 12 (`12.src`, zero manual cache copy):** cold run automatically called LOQ `qwen3-vl:4b` (`82.5s`, `status=live_vlm`, `cache_hit=false`, detected `laughing` at `16.76s` driving `protected_moments` in live `deepseek-v4.1-flash-1214` + `clip12_live_vlm.mp4` rendered at `1.66 ms` sync), warm run (`0.000s`, `cached_vlm`, `cache_hit=true`), explicit unavailable run (`0.118s`, `available=false`, `observations=[]`), plus LLM schema guards for non-dict `camera_tracks` and timestamp-less `captions`; (5) **Cross-Clip Remembered Preference Transfer (`Clip 13 → Unseen Clip 12`, `$0.000876` commercial equiv):** `high_energy_premium`, `default_flip_x=False`, and `caption_y=0.76` transferred deterministically across completely different footage; (6) **Next.js `/edit/talking-head` + `/api/proxy/*` fail-closed auth verified live** (`<EditComingSoon />` signed out, `401` on proxy and invalid Bearer against live Supabase `/auth/v1/user`). **Remaining P0 blocker:** full signed-in Next.js `/edit/talking-head` browser click-through requires an authenticated founder browser session (`siddharthc050505@gmail.com` or `deeprajsharma592@gmail.com` signed in via `/login?next=/edit/talking-head`). **Next:** complete signed-in browser click-through once logged in, then expand unseen Hindi/Hinglish footage benchmark (12–17 more clips) before 5-creator pilot. | 🟢 **P0 #2 & #3 Closed · Signed-In Next.js Click-Through Awaits Founder Login** |

---

## 12-Step Launch Execution Tracker (Approved Plan — Updated 2026-12-31)

| Step | Task | Status | Scoped Commit(s) & Evidence | Open Gap / Next Action |
|---:|---|---|---|---|
| **1** | Finish and commit pending fixes | ✅ **Done** | `153a9e65` (`semantic_vision.py`, `unified_edit_router.py`, `unified_transcription.py`, `test_unified_source_timing.py`, proxy 240s timeout, `speakerWindow` / `FittedLine` / `<canvas>` backdrop, `New edit` reset, `parsePreferenceValue`) | None |
| **2** | Verify transcription accuracy & source-aware VLM | ✅ **Done** | `aa37624c` (`validate_word_timestamps` rejecting synthetic/reversed times, config-keyed `.words-v2.json` cache, `invalidate_and_refresh_span_observations` on `restore_take`; verified real word timestamps on `12.src` & `13.src`: `min=90–110ms`, `median=380–500ms`, `synthetic_detected=False`) | Human-annotated word-timing error benchmark on Hindi/Hinglish once recordings arrive |
| **3** | Complete authenticated live AI editing | 🟡 **Core Live Done · Browser Login Open** | `0f04846d` (`idempotency_key` dedupe on `/sessions`, duplicate `/export` reuse, locked-scene `409` fail-fast, unknown LLM pref guard, `scripts/e2e-talking-head-live.mjs`; **5/5 consecutive live DeepSeek sessions** passed with `max_av_sync=33.33ms`, `$0.0034/video` commercial equiv, `$0.00` actual) | Run `scripts/e2e-talking-head-live.mjs --save-auth` once with an authorized confirmed Supabase account so browser Playwright E2E runs against live Next.js + live AI |
| **4** | Fix browser and export consistency | ✅ **Done** | `0f04846d` (`requestVideoFrameCallback` mediaTime sync for playback & blurred `<canvas>` backdrop, `scripts/check-preview-export-parity.py` passing **6/6 tiles** on `signed_local/preview-vs-export.jpg` with `worst_mae=13.45/255`, `struct_corr=0.91–0.98`) | Add Playwright snapshot check to staging CI |
| **5** | Introduce durable background editing jobs | ✅ **Done** | `964a16da` (HTTP `202` `POST /jobs` & `POST /sessions/{id}/export-jobs`, `GET /jobs/{id}`, atomic owner-isolated job store, stage progress checklist UI, duplicate-job dedupe, failure preservation, `sessionStorage` refresh recovery; `test_unified_edit_jobs.py` green) | Wire into Azure Postgres/worker pool during Step 10 staging deploy |
| **6** | Optimize LOQ performance & caching | 🟡 **Code Done · Live LOQ Re-Bench Open** | `5df0ebf6` (`think: False`, `keep_alive: "10m"`, `num_predict: 220`, selective redundant-frame skipping, `perf_telemetry` load/prompt/eval ms breakdown, cross-process `.relativ-spare-gpu.lock`; unit tests green) | LOQ (`100.65.5.57`) timed out on SSH during Step 6; re-run live BEFORE (`82.54s`) vs AFTER benchmark once LOQ is awake |
| **7** | Verify personalization & contextual visuals | ✅ **Done** | `474758e9` (`test_unified_personalization.py` covering all 7 personalization matrix scenarios + user isolation + 6-tier visual priority & fallback; fixed live `visual_sourcing_report` capture in `director.py`) | Track reduction in repeated corrections on real Video 1 → Video 2 creator sessions |
| **8** | Run the 19-recording benchmark | 🟡 **Harness Done · Footage Gap** | `scripts/benchmark-unified-edit.py` + `5/5` live baseline on available English clips (`1.src`, `3.src`, `12.src`, `13.src`, `2+8+10.src`) | Only 3 distinct authorized sessions on disk (all English); collect 16 more authorized Hindi, Hinglish, long multi-take, outdoor & low-light recordings |
| **9** | Measure quality, speed, and actual costs | 🟡 **Technical Baseline Done · Human Rubric Pending** | Recorded in `docs/PILOT-VALIDATION-PLAN.md` (`$0.0034` commercial equiv / `$0.00` actual per export across 5 live sessions; `0.38–0.52s` live revisions; `0–33.3ms` sync) | Complete human 1–5 creative scoring once 19-clip benchmark runs |
| **10** | Deploy an isolated staging build | 🟡 **Runbook Ready · Awaiting Approval** | `docs/STAGING-DEPLOY-RUNBOOK.md` (Vercel preview + Azure staging + LOQ GPU lock + fail-closed `EDIT_PUBLIC_LAUNCH=0` feature flags + rollback) | Execute isolated staging deployment once founder approves staging target |
| **11** | Conduct the five-creator pilot | 🟡 **Materials Ready · Hold Outreach** | `docs/PILOT-VALIDATION-PLAN.md` (5-creator cohort mix, Video 1/Video 2 moderated protocol, separated technical vs human outcome gates) | Do not invite creators until Steps 3/6/8/10 gates clear and Siddharth approves |
| **12** | Expand towards 10–20 paying customers | ⏸️ **Pending Pilot Signal** | Expansion gate locked in `docs/PILOT-VALIDATION-PLAN.md` (≥4/5 complete first edit, ≥3/5 return & willing to pay; mid-Jan local CLI gate conditional on web evidence) | Hold billing & broader rollout until Step 11 pilot evidence clears |

### January 2 P0 recheck

See [staging evidence and recovery instructions](STAGING-DEPLOY-RUNBOOK.md#january-2-isolated-integration-evidence). Qwen returned 3/3 schema-valid observations with the short prompt. Object identification still needs review. Both Flash releases were listed. Failover tests used simulated provider failures. Process recovery reused persisted sessions and MP4s in isolated tests. The signed-in live browser run, two-account cloud staging, 19 fresh recordings and creator pilot remain open. The next acceptance run needs a private signed-in test session on isolated infrastructure.

- Take history now restores visual observations by source map. Older histories without a snapshot disclose missing vision. The real-pixel restore test checks undo and redo. Reverting this change leaves stored snapshots unused.

- Arc previews use the compositor canvas and fit headings on one line. The 11.3s Distribution frame reached 0.937 structural correlation. Revert the math and workspace together.

- Kinetic headline layout and stroke timing now follow the compositor. Fourteen focused tests passed. Distribution correlation reached 0.991 during entry and 0.981 after settling. Independent of the arc geometry change.

- Speaker shading follows the timeline texture and gradient stops. The 2.7s caption region error dropped from 33.58 to 7.75. Fifteen focused checks passed. The optional texture field is backwards compatible.

- Product showcase sampling uses 640px frames, project orientation and a distinct observation cache. Object type requires visual interaction. Treat packaging as unverified and use speech for claims. Paper Boat identified a can in two frames and misclassified the last frame. Label reading remains unreliable.

- A singleton category conflicting with repeated observations in one take is withheld while preserving gestures. A real second product seen once can therefore require human review. Packaging text must also match nearby speech. Cache version 1.4.

- Kinetic headlines measure italic overhang with TextMetrics. At 15.3 seconds in the dark Distribution cut, browser to export correlation improved from 0.596 to 0.991. The paper variant and the other four sampled frames also passed.

- Automatic captions now remove a repeated highlight when the transcript supports the phrase once and contains no matching repetition. The Paper Boat regression covered “Zero Dark Roast” and “of caffeine”. Source audio and previously approved edits remain unchanged.

- Full verbatim caption tracks align to cut-relative word timings. The observed 75 mg caption moved from 3.25s to the spoken onset at 4.06s. Incomplete, paraphrased or overlapping tracks keep their original timings. Revert this independently of repeated-highlight cleanup.

- When a verbatim caption ends with a standalone number and its unit opens the next caption, the two stay together from the spoken number. This depends on verbatim alignment. Explicitly underlined captions and long pauses are left intact.

- The director checks generated paper, dark and primary surfaces against their default headline text before approval. A contrast ratio below 3 falls back to the selected preset palette. Saved timelines and explicit line colors are unchanged.

- Anchored kinetic kickers use the same case, vertical position and single-line fit as the compositor. This only affects browser display. The mixed-case product title is covered by a render test.

- Product-showcase planning keeps the source visible at protected demonstration samples, including uncertain objects. An overlapping full-screen graphic becomes a fit-width speaker shot with captions. This guard applies to the initial automatic plan only. Sparse sampling can still miss brief gestures.

- Benchmark cost reporting includes the final cumulative ledger for failed plans and exports. A missing ledger or unknown item suppresses complete totals and per-success figures. Known subtotals and unmeasured stages remain visible. The harness uses an isolated test principal and cannot prove browser authentication.

- The caption renderer shows both lines together. If an exact transcript match includes introductory words before a measurement, the intro gets a separate cue. On the saved Paper Boat input this moves the grouped “75 mg” from 3.25 to 4.06 seconds. Previously approved timelines and explicitly underlined cues stay unchanged.

- When a new caption repeats the previous highlight as its opening line, omit that repeated line only if the full track then matches the transcript. Keep spoken repetitions and paraphrases. This addresses a repeated product name across two cues in an automatic January 2 edit.

- Rolling captions can repeat context on both sides of the intended phrase. Trim those windows only when the timed cues map unambiguously to the complete spoken sequence in order. If only one cue contains a word, keep it with that cue. Preserve ambiguous, incomplete and explicitly underlined tracks.

- Some phone recordings begin audio after video. Preserve that offset before trimming, and compensate for the splice limiter’s lookahead. New intermediate files use the cut_v2 cache prefix. Existing approved downloads remain unchanged. In a separate private store, re-exporting the original automatic Distribution plan reduced the middle take’s median speech offset from 67 ms early to 8 ms late relative to source timestamps.

- Multi-take preview now connects selected same-origin recordings to one Web Audio output on Play. This prevents Chrome from restarting a high-latency output at each splice. Single-source projects and external media retain native playback. Verify mute, pause, replay, seeks across source boundaries and cleanup on project change. The MP4 renderer is independent of this change.
