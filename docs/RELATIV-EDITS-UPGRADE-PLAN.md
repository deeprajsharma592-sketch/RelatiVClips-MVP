# RelatiV Edits upgrade plan — storytelling, motion graphics and the DeepSeek 1214 direction loop

28 December 2026 · Implementation plan for the talking-head editor (`/edit`)

This plan turns the recommendations in
[`RELATIV-EDIT-MOTION-STUDY.md`](RELATIV-EDIT-MOTION-STUDY.md) into shippable
slices. Each slice lists the files it touches, the deterministic invariants it
must hold, and the proof required before the next slice starts.

**North star:** a creator uploads a recording, auditions a Look on a short
passage, corrects one word-anchored reveal, and exports — without rebuilding
the rest of the cut. The model chooses *what* to show; deterministic code owns
geometry, timing, validation and rendering.

---

## Current state (verified 28 Dec 2026)

| Layer | What exists | Gap |
|---|---|---|
| Edit stages | `backend/pipeline/edit_stages.py` — cached, cheap-first stages producing the V1 `EditDocument` (`layout_segments`, `captions`, `hero_text`, `fx`, `sfx`, `meta.style_overrides`). | No story/intent pass; no catalog graphic cues; `plan_director_overlays` is a heuristic hook/stat card planner that ignores reactions, confessions and word anchors. |
| Model profiles | `backend/pipeline/edit_profiles.py` defaults Go to `deepseek-v4.1-flash-1214` (JarvisLabs), Pro to Anthropic. | The JSON model loop (`edit_llm.py`) and profiles are not wired into the `/edit` stage runner or a direction stage. |
| Graphics catalog | Closed catalog of 12 overlays + 6 backdrops authored in `remotion-renderer/src/graphics/`, snapshotted to `frontend-next/src/lib/edit-graphics/catalog.json`, Python validator in `backend/pipeline/graphics_catalog.py` (mouth-box + matte gates). | No producer emits catalog cues; Remotion composition, browser preview and HyperFrames composer do not render `gfx_*` cues. |
| Renderers | Remotion (`remotion-renderer/src/RelatiVEditComposition.tsx`), browser preview (`frontend-next/src/components/studio/RemotionEditPreview.tsx`), HyperFrames (`composer/edit_document.py`). | Three renderers must agree on any new graphic layer. |

---

## Slice 1 — Two-pass story → word-anchored direction (implemented this turn)

**Why first:** it is the smallest slice that changes how every video *thinks*
before it moves, and it is fully testable offline because the model is behind
a strict JSON contract with a deterministic fallback.

### Pass 1 — story beats (`backend/pipeline/story_beats.py`)

- Number the aligned transcript words `w0…wN` (clip-relative, monotonically
  timed). Caption words are the fallback when transcript words are absent.
- Split into beats at sentence ends, pauses ≥ 0.55 s, 26-word or 6.5 s caps.
- Classify each beat conservatively:
  - `confession` / `reaction` → **hold on the speaker** (no graphic). A
    confession or reaction is the story; covering the face with a card is the
    bug this slice removes.
  - `sequence` → list candidates extracted from clauses (2–3 items, ≤ 42
    chars, each anchored to the word where it is spoken).
  - `stat` → literal number/unit token (≤ 7 chars) plus a grounded label from
    neighbouring spoken words. Units are never rewritten.
  - `chapter` → explicit `chapter / part / section / step <n>` markers.
  - everything else → plain A-roll by default; only the model may propose a
    catalog overlay for it.
- Every beat carries `purpose`, `evidence_word_ids`, `hold_on_speaker` and a
  one-line `reason`.

### Pass 2 — catalog-constrained direction (`backend/pipeline/graphic_direction.py`)

- **Closed catalog only.** Decisions name a catalog `spec_id`; geometry,
  placement, duration bounds, slot length limits and motion timings come from
  the catalog snapshot, never from the model.
- **Word-anchored reveals.** Items reveal at the `t0` of their evidence word
  ID; earlier items stay visible; reveals are sorted and must sit inside the
  cue.
- **Grounding gate (deterministic).** Every slot token and every number must
  appear in the beat's spoken words. Values like `90%`, `$0.30`, `3x` survive
  verbatim; invented metrics, quotes, dates and attributions are rejected
  before they reach a document.
- **Placement gate.** Reuse `graphics_catalog.validate_graphic_choice`
  (safe area + mouth-box clearance + class kind) and reject any box that
  enters the caption band. If no anchor fits, the cue is skipped and the
  speaker stays visible — never a broken plate.
- **Reading settle.** The cue is sized from the catalog `durationSec` bounds,
  the last entrance animation plus a minimum static hold, so text stops moving
  before the viewer has to read it.
- **DeepSeek V4.1 Flash 1214 path.** `generate_graphic_direction(request_fn,
  context)` sends numbered words, beats, allowed overlays, slot limits and
  locked spans; expects strict JSON; feeds validator errors back for one local
  repair; falls back to the deterministic heuristic on exhaustion or empty
  answers. `resolve_direction_request_fn` picks the Edit Go profile
  (`deepseek-v4.1-flash-1214`, `reasoning_effort: "none"`) when a key is
  configured and the environment is not offline/test.
- Output lives in `document["meta"]["style_overrides"]["graphics"]` plus
  `story_beats` provenance. No frozen schema field was added; strict
  `EditDocument` validation is unchanged.

### Pipeline integration (`backend/pipeline/edit_stages.py`)

- New cached `graphics` entry keyed by source sha + range + transcript/layout/
  captions hashes + style + brief hash + version. Skipped on `enable_editing:
  false`.
- `Providers.graphics` allows a test/runtime injection; default calls
  `plan_graphics_for_clip`.
- `preview_ready` payload now reports `graphics` and `story_beats` counts.
- Existing `director_overlays` stay for backwards compatibility; renderers
  suppress any legacy overlay overlapping a catalog cue window.

### Renderer parity

- **Remotion final render:** `remotion-renderer/src/EditGraphicsLayer.tsx`
  renders overlay cues (list-reveal progressive word-anchored items, kinetic
  stat, chapter card, generic card for any other overlay) above the person and
  below captions, outside the camera-shake stage.
- **Browser preview:** `frontend-next/src/components/studio/EditGraphicsLayer.tsx`
  mirrors the same motion helpers from `frontend-next/src/lib/edit-composition.ts`
  (`activeGraphics`, `graphicItemReveal`).
- **HyperFrames composer:** `composer/edit_document.py::_graphics_html_and_js`
  emits deterministic DOM + GSAP tweens in `#overlay-layer` with the same
  reveal times, settle and exit fade.

### Proof (tests added)

- `tests/edit_engine/test_story_beats.py` — word numbering, sentence/pause
  splitting, confession/reaction hold, sequence/list extraction, literal stat,
  chapter marker.
- `tests/edit_engine/test_graphic_direction.py` — happy-path list reveal with
  word anchors, invented-number rejection, reaction hold enforcement, invalid
  graphic repair loop + heuristic fallback, no-placement graceful skip,
  density cap, `story_beats`/`graphics` in document + cache warm equality.
- `tests/edit_engine/test_compose_graphics.py` — HyperFrames HTML/GSAP contains
  word-anchored reveal timings and skips overlapping legacy overlays.
- `frontend-next/src/lib/edit-composition.test.ts` — `activeGraphics` and
  reveal opacity/timing helpers.

---

## Slice 2 — Look audition + density dial + surgical range edits

**Goal:** the "first session" loop from the motion study.

1. **Audition passage endpoint:** pick a 10–15 s claim → example → pause window
   (`POST /api/v1/edit/runs/{run_id}/audition`), run the same stage runner with
   `quiet` / `illustrated` / `original` Look overrides, return three document
   deltas on one time range with synced proxy audio.
2. **Look tokens:** a project-level Look pins palette, type scale, easing
   curve, SFX palette and **graphic density** (`0–1`). Lowering density removes
   `gfx_list_reveal`/`gfx_kinetic_stat`/`gfx_chapter_card` first (in that
   order), then collapses to plain A-roll; captions and factual callouts stay.
   Feeds `plan_graphics_for_clip(density=...)`.
3. **Range-scoped edits:** `apply_patch` receives a highlighted `[t0, t1]` and
   only rebuilds unlocked decisions whose beats intersect the range. Locked
   intervals (`meta.style_overrides.locks`) are hard-filtered in the direction
   validator. Recompute output times from the final cut map and drop cues
   whose anchored word was deleted.
4. **Reversible history:** store accepted document snapshots per run
   (`edit_run_history`) so Studio Undo and the correction ledger share one
   source of truth.

**Proof:** deleting the middle sentence of the 12 s audition removes its
attached reveals, keeps locked neighbours, and yields a valid document; density
change produces a strict subset of cues.

## Slice 3 — Missing explanation primitives and harder QA

1. Add `gfx_two_state_compare`, `gfx_path_steps` (stepped path with word
   anchors) and `gfx_screen_magnifier` (zooms a real uploaded screenshot
   region, never covers the demonstrated control) to the catalog + all three
   renderers, each in quiet and expressive treatments.
2. **Matte-gated backdrops:** enable `bd_word_behind` / `bd_focus_dim` only
   when the matching matte range has `qc.accepted` and temporal IoU / edge
   contact pass thresholds; otherwise fall back to overlay typography.
3. **Rendered-keyframe QA:** extend `render_qc.py` / `visual_feedback.py` to
   sample actual exported frames at cue entrances, settles and exits: caption
   vs graphic collision, face occlusion during motion, contrast, safe zones.
4. **Accessibility:** reduced-motion Look (shorter entrances, no camera
   punches) and independent decorative-SFX mute.

**Proof:** frame contact sheets for each new primitive on vertical and
landscape sources, long names, Hindi-English speech, two-face and poor-matte
clips; no blocked frame ships.

## Slice 4 — STYLE_BLUEPRINT persistence and blind model comparison

1. **Blueprint memory:** save approved Look + accepted/rejected decisions as
   an explicit creator `STYLE_BLUEPRINT` (never inferred from one rejection).
   Feed it to Pass 2 as fixed constraints; keep inferred taste rules in
   `edit_taste_rules` separate.
2. **Blind benchmark:** 24 consented passages, hold transcript/assets/renderer/
   Look constant, randomize DeepSeek V4.1 Flash 1214 vs Opus/GLM/captions-only.
   Measure time to first playable comparison, time to approved export, edits
   per minute, graphics kept unchanged, undo rate, model cost per approved
   minute, timed-out drafts, and zero tolerance for invented claims or lost
   locks.
3. **Model policy:** keep `Edit Go = deepseek-v4.1-flash-1214` as the workhorse
   for standard direction, revision and repair; keep `Edit Pro` on Anthropic
   for paid top-tier taste. No automatic paid fallback. Revisit only on
   benchmark evidence.

---

## Immediate next steps after Slice 1

- Run `npx tsc --noEmit`, `npx vitest run`, Remotion typecheck and the focused
  backend suites (`test_story_beats`, `test_graphic_direction`,
  `test_compose_graphics`, `test_edit_stages`, `test_graphics_catalog`).
- Record one real 12 s audition render with a `gfx_list_reveal` cue across
  Remotion, preview and HyperFrames to verify parity visually.
- Only then start Slice 2 (audition endpoint + density dial).
