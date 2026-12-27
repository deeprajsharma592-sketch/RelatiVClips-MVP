# Edit pivot — two products, one account

Status: charter · Date: 2026-12-27
Product A: **Clips** (YouTube/local → 9:16 moments, Clip Vault)
Product B: **Edit** (talking-head long upload → post-ready edit, own workspace)

This file is the shared brief for the Edit wave. It is not the edit contract —
that stays in [`AGENTIC_EDIT.md`](AGENTIC_EDIT.md) and [`EDIT_API.md`](EDIT_API.md).
Read this for **product boundaries, what to instrument, what the agents own, and
what "done" means**. If code contradicts this file, report the contradiction;
do not silently pick a side.

---

## 1. Two-product law

The split is already in code: [`backend/services/edit_access.py`](../backend/services/edit_access.py)
gates Edit by email (`EDIT_BETA_GATE`) and states Edit is a separate surface.
Keep it that way.

**May be shared:** Supabase auth, the credit wallet, the proxy, R2 storage,
worker pool, the render queue.

**May never be shared:**

| Concern | Why |
|---|---|
| Nouns | Clip/Vault/Project vs Project/Cut/Scene/Look. Shared nouns make users lose track of which product they are in. |
| Price book | 200 credits/clip is a clip rate. Edit needs its own SKU lines so margin is visible per product. |
| Entry point | Link-paste → clips. File-upload → edit. One input box serving both degrades both. |
| Quality bar | "Is this moment good" ≠ "is this watchable for 8 minutes". Different QC, different refund rule. |
| Deploy coupling | A broken matte model must not take Clips down. Config stays per-surface. |

Nothing in `frontend-next/src/components/edit-workspace/` may import vault,
clip-cloud or folder helpers. If a clip appears in Edit, it arrives as an
explicitly attached asset, never as a synced vault row.

---

## 2. Moat ledger — instrument this before the first user

The only asset here that cannot be rebuilt later is the correction data. Logging
starts before the 5-user test, not after.

Viewed is a differentiator. A moat is data that compounds and leaves with the
user. Sort every feature with that test.

### 2.1 What to log

New append-only table `edit_correction_events`. One row per user action, never
mutated, never aggregated on write. Shape:

```
id, run_id, creator_id, scene_ref, kind, before, after, t_on_timeline,
actor (user|system|model), model_id, doc_hash_before, doc_hash_after, created_at
```

`kind` is a closed set:

`caption_move · caption_text · caption_style · caption_add · caption_delete ·
cut_in · cut_out · graphic_add · graphic_swap · graphic_move · graphic_delete ·
transition_swap · zoom_toggle · broll_swap · audio_swap · matte_disable ·
hero_toggle · layer_order · accept · reject · export`

`before`/`after` are the *minimal changed subtree* of the edit document, not the
whole doc — that is what makes the row readable as a rule later.

Ruling of 2026-12-27, after the ledger agent found that V2 audio and hero edits
were being dropped entirely: a kind that cannot be named is a correction that is
silently lost, and lost data does not come back. Adding a kind costs one literal
and one CHECK constraint; omitting one costs a user's entire audio-edit signal.

Every row must also carry `scene_ref.beat_type` when the run has semantic beats,
and `null` when it does not. A row without a beat is still valuable; a rule built
on its absolute seconds is not — see §2.2.

### 2.2 What it becomes

1. **Correction** — the raw rows.
2. **Rule** — a durable, inspectable predicate per creator, e.g. *"captions
   bottom-third, never over the mouth box; no punch-zoom on sad beats."* Rules
   are plain data, versioned, and shown to the user ("we learned this from your
   last 6 edits"). Stored in their own `edit_taste_rules` table — recomputing on
   read is fine for a demo and wrong for a moat, because a rule you cannot
   version is a rule you cannot show, and one you cannot show is one the user
   will not believe.
3. **Eval** — replay N past documents with the new rule set and score them. No
   eval, no moat: you cannot prove edit N+1 is better than edit N.

**Rules must be content-relative, never absolute-time.** A predicate of the form
"no zoom at 4.2 s of this upload" does not transfer to the next upload and is
therefore noise dressed as a rule. Legal predicates key on things that recur:
beat role (`hook`, `story`, `punchline`, `list_item`), position relative to a
sentence, word count, layout type, presence of emphasis, whether a graphic is
already on screen. Extraction must reject an absolute-time predicate rather than
emit it. When a run supplies no beats, a rule may fall back to *relative* windows
("first 15 % of the clip") and must be marked low-confidence.

Consequence for the pipeline: stamping `beat_type` is a prerequisite for the best
rules, so the edit path must carry `schemas/media_context.SemanticBeat` into the
run. Until it does, the strongest predicates available are structural.

### 2.3 Secondary ledgers (start cheap, weight low for 6 months)

- **Performance**: clip/edit → views, retention, per platform, with explicit
  consent. Lagging and confounded; log it, do not tune on it yet.
- **Creator memory**: glossary (names, catchphrases, taboo topics), intro/outro,
  brand kit (fonts, colors, lower-third, sting). Cheap; impossible to reconstruct.
- **Brand kit as lock-in**: once every export is on-brand, leaving means
  rebuilding the look.

Not moats: model choice, caption styles, templates, 3D effects, a chat-to-edit
box. Ship them, do not defend them.

---

## 3. Agent org

One orchestrator. Builders never grade their own renders.

| Agent | Owns (write scope) | Acceptance |
|---|---|---|
| **Compositor** | `remotion-renderer/src/**`, `schemas/edit.py` (V2 only), `backend/pipeline/edit_render.py` | V2 scene graph renders; layer order background → graphics → person → captions; 8 transitions; byte-identical re-render from the same doc hash |
| **Layer** | `backend/pipeline/text_behind.py`, new `backend/pipeline/layers/` | Matte quality gate: hands / profile / second face detected → range disabled or layout downgraded, never silently wrong |
| **Motion system** | `remotion-renderer/src/graphics/**`, `frontend-next/src/lib/edit-graphics/**` | 12–20 designer-authored graphics **as data** with placement constraints; model may only choose from the closed set |
| **Placement brain** | new `backend/pipeline/edit_layout_brain.py` | Picks graphic + position + entrance from transcript beats, face box and safe zones; never covers the mouth box |
| **Taste ledger** | `backend/database/models.py`, new `backend/services/edit_taste.py`, additive `edit_router` endpoints | `edit_correction_events` written on every action; rule JSON round-trips; replay eval runs |
| **QC** | read-only on product code; owns the scorecard | Reports to the orchestrator, never to a builder |

**Dispatch order:** Taste ledger and Compositor first (they unblock everything
else). Layer and Motion system second, in parallel. Placement brain last — it
needs face boxes and a graphics catalog to place.

**Do not dispatch into a dirty wave.** Concurrent writers on `edit-workspace/`,
`renderer.py` or `edit_render.py` lose work. Wait for the current wave to commit.

### 3.1 Layer law — two graphic classes, not one

Ruling of 2026-12-27, after the Motion system found §3 underspecified.

The product's differentiator is *graphics between the person and the background*.
That is not the same thing as an overlay, and one catalog cannot serve both.

| Class | Where it renders | Needs matte | Mouth-box rule |
|---|---|---|---|
| **Backdrop** | above source, **below the person cutout** | yes, accepted matte required | exempt — the person is composited on top |
| **Overlay** | above the person, below captions | no | applies, hard fail |

Render order, bottom to top:

```
source → backdrop graphics → hero text → person cutout → overlay graphics → captions
```

`hero text` and `person cutout` already exist: [RelatiVEditComposition.tsx:287](../remotion-renderer/src/RelatiVEditComposition.tsx)
draws `matte.cutout_path` as a separate alpha layer above the hero text. A
backdrop drops into the same slot, one band lower.

Consequences, all binding:

- A backdrop is **inside** the mouth-box exemption because the matte restores the
  face. It must instead pass an edge-contrast check against the matte boundary.
- A backdrop **requires** an accepted matte range. No accepted matte, no
  backdrop — degrade to overlay-only. Never render a plate over an uncut face.
- Full-bleed wipes and transitions are backdrops, not overlays. This resolves the
  contradiction between §4.1 and any real transition.
- The twelve shipped graphics are all overlays. Backdrops are a separate,
  separately-authored catalog and are the actual moat surface.

### 3.2 Rulings on the V2 gaps (2026-12-27)

The Compositor found five contradictions. Ruled as follows; these bind all
agents.

1. **V2 cannot express the product.** `EditDocumentV2` omits `matte_ranges` and
   `hero_text`, and `EditModel` forbids extras — so the person cutout and the
   text-behind trick are unrepresentable in V2. §3.1 is therefore impossible in
   V2 as written. **Ruling: V2 is a superset of V1.** Carry `matte_ranges` and
   `hero_text` into V2 unchanged. V2 is already outside `EDIT_CONTRACTS`, so this
   does not touch the frozen manifest.
2. **Band order beats array order.** `Track` documents "index 0 renders first";
   §3 mandates a semantic order. **Ruling: semantic band wins.** Do not infer the
   band from `(track.kind, node.kind)` — inference silently mis-assigns an
   overlay track that happens to hold a video node. Add an explicit
   `band: Literal["background","graphics","person","text","overlay","captions"]`
   to `Track`, defaulted for legacy documents. Within a band: array order, then
   `Transform2D.z`.
3. **B-roll is source, not graphics.** V1 draws cutaways at z=8, above the
   panels and below the hero text. That is correct for a shot replacement and is
   *not* a §3 violation. Cutaways are class `source` and sit below every
   backdrop. Do not "fix" V1's z=8.
4. **FPS: narrow the schema, not the renderer.** `Root.tsx` clamps 1–120, the
   schema allows 1–240. **Ruling: schema narrows to 120.** No product need
   justifies 240, and it doubles frame count against the 90 s render budget.
5. **Legibility is a gate, not a preference.** Any backdrop text that lands on
   the person's edge must be rejected at submit, not nudged at render.

### 3.3 Backdrop contract

Ruled after the backdrop catalog landed (6 specs, 26 JS + 11 Python tests green).

1. **`matteCovering(doc, t0, t1)` is required.** `edit-math.ts` only matches a
   matte range at an exact `t0` (±1 frame) for heroes. A backdrop spans seconds,
   so it needs a helper that returns a range only when `enabled && qc.accepted`
   and it covers the *whole* span. No covering matte, no backdrop — degrade to
   overlay-only.
2. **The Python gate mirrors it.** Today `validate_graphic_choice` takes
   `matte_accepted` as a proxy. A gate that can only say "a matte exists
   somewhere" is not the same gate, and a gate that runs after the GPU spent
   minutes is not a gate. Parity is required before the 5-user test.
3. **The `avoidMouthBox: true` literal stays.** It makes an overlay structurally
   incapable of claiming a backdrop's exemption. Keep it, and add
   `GraphicsEntry = GraphicSpec | BackdropSpec` for the picker. Do not loosen the
   literal to a boolean to "unify" the types.
4. **Quota is per class.** Reading "12–20 graphics" as a single total lets you
   ship 12 overlays and zero backdrops — which is exactly the failure this
   section exists to prevent. Floor: **≥10 overlays, ≥5 backdrops.**

### 3.4 Environment pin

Remotion and HyperFrames require **Node 22**; this dev machine runs Node 26.13.1,
where both suites pass. Passing locally on 26 is not evidence about 22, and the
render hosts run 22. Pin it — `.nvmrc`, `engines`, and CI on 22 — before trusting
a green typecheck.

---

## 4. QC gates

Deterministic first. Model judges second. A vision judge alone is theatre.

### 4.0 The renderer emits evidence

Ruled 2026-12-27, after the QC agent showed the gate cannot certify the mouth-box
or safe-area checks from a document alone: a caption has a centre override and
no measured bounds.

**The renderer must emit a measurement sidecar next to the MP4** — per-caption
and per-graphic rendered bounding boxes in canvas pixels, the face box used, the
matte boundary, and the exact frame count. `render_qc.py` then checks evidence,
not intentions. This is cheaper and stricter than sampling frames and guessing
with a vision model, and it makes every geometry gate reproducible.

Two consequences:

- A document that cannot produce measurements **fails closed**. No sidecar, no
  approval.
- The gate moves from "trust the layout maths" to "check what was drawn". Those
  diverge exactly when there is a bug.

**Known divergence, found by the gate on day one:** the renderer reserves
`CAPTION_BOTTOM_PX = 250`
([edit-math.ts:20](../remotion-renderer/src/edit-math.ts)) while the composer
reserves a 22 % bottom margin ([presets.py:26](../composer/presets.py)), which is
422 px on a 1920-tall canvas. **172 px of caption can sit under the TikTok/Reels
UI.** The composer is right and the renderer is wrong; fix the renderer, do not
widen the gate.

### 4.1 Hard gates (no model, must pass or the render never reaches the user)

- document validates against the schema version it claims
- renderer exit 0, no stderr traceback
- duration, fps, size exact to the doc
- no black frame > 0.5 s
- integrated loudness within −16 ± 2 LUFS, no clipping
- every caption box inside the platform safe area
- no **overlay** graphic or caption overlapping the mouth box (backdrops are
  exempt per §3.1, and instead must clear the edge-contrast check)
- no face cropped through the eye line
- no matte range enabled without `qc.accepted`
- p95 render under 90 s for a 60 s output

### 4.2 Model gates

Three sampled frames + one audio sample per render. Structured rubric only:
legibility, subject framing, graphic taste, timing. Weekly calibration against
human labels, or it drifts into vibes.

### 4.3 Product gates

time-to-first-edit · edit completion rate · re-render rate · export rate ·
refund rate · cost per exported minute.

---

## 5. What the 5-user test proves

Passes only if **both** hold:

1. ≥ 3 of 5 say *"I would post this with small changes."*
2. Median time-to-postable < 20 min for a 20-min upload.

If (1) fails but users still export, the problem is taste, not capability — go
back to the graphics catalog. If (2) fails, the problem is queue and render
cost, not the model.

---

## 6. What would change this plan

- If V2 cannot render deterministically at 1080p inside budget, drop the scene
  graph and extend V1's flat stack by one layer (graphics behind person, ahead
  of background). Less elegant, ships in a week, and §2 is unaffected.
- If segmentation holds 95% of edges on real footage without flicker, remove the
  hands/profile gate and widen the effect.
- If the first 5 users never touch a manual control, there is no correction
  delta to learn from — the moat thesis moves to performance data and brand kit.
