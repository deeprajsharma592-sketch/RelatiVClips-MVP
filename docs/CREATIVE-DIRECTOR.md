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

## 5. Phase Execution Tracker

| Phase | Scope | Exit Gate / Verified Proof | Status |
|---|---|---|---|
| **Phase 1 & 1.5** | **Unified 6-Primitive Python/FFmpeg Compositor + Bundled OFL Fonts + Parity Lock** (`backend/pipeline/unified_edit/`) | Pure JSON renders on LOQ (~20s, `0.0ms` A/V sync) across distinct `ArtDirectionLock` presets; cross-OS Mac vs. LOQ `SSIM = 0.9945` with identical font SHA-256 manifests (`12/12` tests) | ✅ Done |
| **Phase 2** | **3-Tier Shared Visual Director + Audio Polish & SFX Track** (`visual_director.py`, `audio_polish.py`) | `43/43` tests passing; live LOQ run sourced `CC0` coffee beans + `CC BY 2.0` sunrise metaphor via Openverse + local `qwen3-vl:4b`, rendered unseen Paper Boat clip with `fit_width`, un-mirrored label, `75 mg` counter, and `--polish-audio` (`0.0ms` sync) | ✅ Done |
| **Phase 2.5** | **Narrative / Automatic Best-Take Selection & Mistake Removal** (`narrative_cut.py` + `take_edit.py`) | Verified on LOQ across 4 real-footage suites (`55/55` tests): 11-take distribution `92.3s → 18.0s` (`0.0ms` sync), single-file rough take `30.2s → 14.8s` (`0.33ms`), unseen Clip 12 `17.4s → 17.4s` (`0.0ms`), unseen Paper Boat Clip 13 `10.4s → 9.3s` (`0.33ms`), lossless `SourceCutMap` | ✅ Done |
| **Phase 3 & 4** | **Story-First Unified Creative Director (`deepseek-v4.1-flash-1214` default) + Time-Aligned Semantic VLM + 3-Scope Memory + Reversible Revisions + Editorial Principles + Cost Ledger + Deterministic QA Gate** (`director.py`, `story_plan.py`, `semantic_vision.py`, `editorial_principles.py`, `memory.py`, `revisions.py`, `cost_ledger.py`, `qa_gate.py`) | `67/67` unified backend tests passing; isolated LOQ end-to-end proofs verified with LIVE `qwen3-vl:4b` semantic observations (cached), StoryPlan-driven adaptive presence/callbacks/transitions (`cut`/`crossfade`/`dip_dark`/`dip_paper`), VLM timeout & unavailable-VLM product-visibility guards (`vlm_partial_timeout_guard` / `vlm_unavailable_guard` re-proved on LOQ Paper Boat `clip13_phase3_protected.mp4`, `0.33ms` sync, `card_over_speaker` keeping can visible across all tiles), Video-1→Video-2 memory, reversible take-restore/undo/locks/explicit-export, deterministic QA, and full actual-vs-commercial cost ledger. *(JarvisLabs `/v1/models` gateway verified live with `HTTP 401` when unauthenticated; live DeepSeek inference remains explicitly **pending authorized API key** — zero silent fixture fallback in product.)* | ✅ Implemented & Proved (Live DeepSeek Pending Key) |
| **Phase 5** | **Authenticated Talking-Head Web Slice (`/api/v1/edit/unified/*` + `/edit/talking-head`) & Pilot Instrumentation** | **Milestone 1 Verified:** authenticated per-user isolated sessions (`unified_edit_router.py`, `unified_edit_store.py`) + `/edit/talking-head` (`UnifiedTalkingHeadWorkspace.tsx`, `unified-edit-api.ts`) wired end-to-end from **"Just edit it"** → live 9:16 browser preview → per-scene lock & localized conversational revision (zero full render) + undo/redo + editable 3-scope memory → explicit Export matching exact `approved_version_id` & `approved_timeline_hash` with automated preview/export parity verification (`test_unified_edit_api.py` + `unified-edit-api.test.ts` + `UnifiedTalkingHeadWorkspace.test.tsx`). **Next:** live DeepSeek planning verification once authorized key is provided + pilot measurement dashboard (5 creators × 2 posts); keep Faceless in limited beta | 🟢 **Milestone 1 Done · Pilot Next** |
