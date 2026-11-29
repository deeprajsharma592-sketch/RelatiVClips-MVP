# Multi-Agent Quality Reset — Execution Plan

Status: ready to launch
Date: 2026-11-29
Orchestrator thread: `5aa31c71-3146-4516-8acd-4973d35331d8`
Agents: **Codex** (low effort), **Antigravity** (low effort), **OpenCode** (DeepSeek V4.1 Flash Free; Jarvislabs fallback)

This document is the single source of truth for all three agents. Read your section fully before touching code. If something here contradicts the code, report the contradiction; do not silently pick a side.

---

## 0. What is actually broken (evidence, not guesses)

### 0.1 Hyperframes is not in the product render path at all

`backend/pipeline/renderer.py` renders every clip with **plain ffmpeg**: crop/scale, ASS captions, optional `framing.run.run_pipeline(...)` for dynamic framing. A repo-wide search finds **zero imports of `composer`, `blocks`, `editor`, `judge`, or `loop` under `backend/`**.

The edit engine at the repo root is real and working (`loop run --clip demo_01` produces a Hyperframes render), but the product never calls it. That is why "the Hyperframes animation is not working at all" in the app: the app is not running Hyperframes.

There is a second, independent possibility: even inside the edit engine, some blocks may render static if `anim.js` is not registered on the paused timeline or if the composer does not emit the block's `data-*` attributes. Agent A must verify both the wiring **and** the animation itself, not assume one explains the other.

### 0.2 Clip selection is silently heuristic in this environment

`backend/llm/chain.py` builds its provider chain from `ANTHROPIC_API_KEY` and `OPENROUTER_API_KEY`. The repo `.env` currently contains **neither** (10 keys total: DB, JWT, Razorpay, Supabase, and the edit-engine `EDIT_LLM_*` keys). With an empty chain, `call_with_fallback()` returns `(None, None)` and `_run_moment_pipeline` falls back to top-N moments by score.

The code even documents it:

- `backend/routers/youtube_router.py:744` — "NOTE: the LLM key is INVALID in this env, so this will fail and the energy/moment fallback will be used."
- `backend/routers/youtube_router.py:793` — "LLM key is currently INVALID (per 2026-06-14 audit)…"

So the complaint "the clips selected by Haiku 5.5 aren't that good" has two layers:

1. In this checkout Haiku is not being called at all.
2. Even when it is called, the selector gets a flat list of moments and a prompt with no hard narrative rules, no candidate features, and no feedback from how the rendered clip actually performed.

Also stale: `backend/utils/config.py:42` defaults `DEEPSEEK_MODEL` to `deepseek-chat`, which was retired on 2026-07-24.

### 0.3 Duplicate stacked panels are a layout-policy bug

`framing/layout_policy.py` chooses layouts from coarse signals:

- `context` mode stacks a full landscape "scene" panel with a tracked-face panel whenever the content hint looks like gameplay/slides/tutorial and `face_count >= 1`.
- `conversation` mode stacks two panels whenever `face_count >= 2`.

`face_count` is just `len({panel_label})`, i.e. "P1"/"P2". It does not prove the two panels are different people. And `context` mode is worse: the scene panel is the full frame, so if the subject is a talking head on a whiteboard, the same person appears in **both** panels by construction. A whiteboard also trips the `edge_density >= 0.08` "context-rich" heuristic, which is exactly how a talking-head clip gets stacked with itself.

`framing/s3_faces.py` already tries to avoid duplicate tracks (simultaneous overlap + 0.12×width separation), but that check can still pair two tracks of the same person when the tracker breaks/re-acquires, and it does not carry an identity signal into the layout decision.

### 0.4 The judge is mock and not decisive

`judge/judge.py` is a single-shot rubric judge. With no `EDIT_JUDGE_*` key it returns canned scores (`hook:8, arc:8, readability:9, overload:10, audio:8`), so every variant ties at 8.5 and selection falls back to "kept the earlier variant." It has no verdict, no executable instructions, and no loop back into the editor. It cannot tell the editor "move the caption off the face at 1.9s" or "this is the same person twice — reframe."

---

## 1. Target architecture

```
YouTube source
  │
  ├─ transcript + signals ──► selection (Haiku 5.5 primary, DeepSeek fallback)
  │                              │  top 2–5 self-contained story beats
  │                              ▼
  │                         StoryPlan (hook, setup, payoff, words)
  │                              │
  │                              ▼
  │                    editor (DeepSeek V4.1 Flash, reasoning_effort=none)
  │                              │  EDL JSON: blocks + params only
  │                              ▼
  │                    composer ──► Hyperframes project
  │                              │
  │                              ▼
  │                    render (workers=1, deterministic)
  │                              │
  │                              ▼
  │                    critic (DeepSeek V4.1 Flash vision, reasoning_effort=low)
  │                       │ approve ──► publish
  │                       │ refine  ──► editor.generate_edl(refine_context, refine_edl)
  │                       │            └─ recompose/re-render (max 2 rounds)
  │                       └ reject  ──► re-cut: pick the next candidate window
  │
  └─ fallback: existing ffmpeg renderer, untouched, if any stage fails
```

### Model assignment (answer to "DeepSeek or Haiku?")

| Stage | Model | Reasoning | Why |
|---|---|---|---|
| Clip selection / taste | `claude-haiku-5-5` (Anthropic or OpenRouter) | none | Best nuance per dollar for transcript taste; keep it, but give it better candidates and a hard prompt. |
| Selection fallback | `deepseek-v4.1-flash-1017` via Jarvislabs | `none` | Same JSON contract, 1M context, cheaper, keeps the chain alive when Anthropic/OpenRouter keys are absent. |
| EDL author (the "Hyperframes code") | `deepseek-v4.1-flash-1017` via Jarvislabs | `none` | It only selects blocks and fills params. No reasoning bloat, fast repairs, native JSON. GLM-5.3 burned ~5.7k reasoning tokens per EDL; DeepSeek with `none` does not. |
| Critic / refine director | `deepseek-v4.1-flash-1017` via Jarvislabs | `low` | Native vision (386 image tokens per 512px frame), sees 6 frames + EDL + transcript, returns strict JSON. |
| Optional final taste rank | `claude-haiku-5-5` | none | Only for the shortlist (≤15) when budget allows; not in the hot path. |

**Do not** use Haiku to author EDLs. It is a taste model, not a layout/JSON model, and it is the wrong cost/latency profile for the repair loop. **Do not** use GLM-5.3 as the default EDL author: its reasoning tokens dominate the bill and the latency.

### Cost / time envelope

- EDL generation + up to 2 repairs: ~3–6k input, 1–2k output → **≈ ₹0.10–0.25**.
- Critic pass: 6 frames (~2.3k image tokens) + ~2k text, ~500 output → **≈ ₹0.05**.
- +30 s wall per clip is accepted. Render is the long pole, not the model.

---

## 2. Shared contracts (freeze these; do not redesign in a silo)

### 2.1 Product bridge result

```python
# backend/pipeline/edit_engine_bridge.py
@dataclass
class EditEngineResult:
    ok: bool
    mp4_path: str = ""
    edl: dict | None = None
    critique: dict | None = None
    error: str = ""
    elapsed_s: float = 0.0

def render_with_edit_engine(
    source_mp4: str,
    clip_id: str,
    transcript: dict | list,
    story_plan: dict | None = None,
    *,
    out_dir: str | None = None,
    max_critic_rounds: int = 2,
    critic_hook: Callable[..., dict] | None = None,
) -> EditEngineResult:
    ...
```

Rules:

- Never raise. Every failure returns `ok=False` with a one-line `error`.
- `critic_hook` is optional. When `None`, render once and return. This lets Agent A land before Agent C.
- `transcript` accepts either `{"words": [...]}` or a list of `{word,start,end}`. Normalize inside the bridge.
- `story_plan` may be `None`; the bridge synthesizes a minimal valid `StoryPlan` from the transcript and clip metadata.
- Output mp4 must have the same duration as the source clip (within 0.1 s) and keep the original audio.

### 2.2 Critique schema

```python
# critic/schema.py
class Defect(TypedDict):
    ts: float                 # seconds into the clip
    kind: str                 # framing | stacking | caption | effect | pacing | audio | selection
    severity: str             # blocker | major | minor
    evidence: str             # what is visible/audible, no speculation
    fix: str                  # one imperative sentence

class Instruction(TypedDict):
    action: str               # reframe | re_edit | re_cut | re_render | reject
    target: str               # block id, layout, caption, moment, ...
    params: dict
    why: str

class Critique(TypedDict):
    verdict: str              # approve | refine | reject
    scores: dict              # hook, story, readability, technical (1–10)
    defects: list[Defect]
    instructions: list[Instruction]
    editor_note: str          # <= 600 chars, imperative
```

Rules:

- `approve` only when there is no `blocker` and the weighted score is ≥ 8.0.
- `reject` only when the source moment cannot be saved by editing (wrong story beat, no hook, unusable framing). A reject returns a `re_cut` instruction with the next candidate window, not a retry of the same window.
- Max 3 instructions, ordered by impact.
- Every visual defect must name a timestamp. If the frames are ambiguous, say so in `evidence`; do not invent.

### 2.3 Clip payload keys the bridge expects

The product `clip` dict may carry:

```python
clip["edit_engine"] = {
    "transcript": {"words": [{"word": "...", "start": 0.0, "end": 0.2}, ...]},
    "story_plan": {...},          # optional; bridge synthesizes if absent
    "niche": "livestream_comedy",
    "style_direction": "punchy",
    "source_duration_s": 30.0,
}
```

Agent C populates these in `_run_moment_pipeline`. Agent A reads them but must tolerate their absence.

### 2.4 Environment

```bash
# Product path
HYPERFRAMES_ENABLED=1                 # 0 disables the bridge entirely
HYPERFRAMES_CRITIC_ROUNDS=2
HYPERFRAMES_FALLBACK_ON_ERROR=1       # fall back to legacy ffmpeg

# Editor (already live)
EDIT_LLM_BASE_URL=https://models.jarvislabs.net/v1
EDIT_LLM_API_KEY=<secret>
EDIT_LLM_MODEL=deepseek-v4.1-flash-1017
EDIT_LLM_REASONING_EFFORT=none
EDIT_LLM_MAX_TOKENS=4096

# Critic (vision)
EDIT_JUDGE_BASE_URL=https://models.jarvislabs.net/v1
EDIT_JUDGE_API_KEY=<secret>
EDIT_JUDGE_MODEL=deepseek-v4.1-flash-1017
EDIT_JUDGE_REASONING_EFFORT=low
EDIT_JUDGE_MAX_TOKENS=1200

# Product selection chain (add these; do not commit the values)
JARVISLABS_BASE_URL=https://models.jarvislabs.net/v1
JARVISLABS_API_KEY=<secret>
JARVISLABS_MODEL=deepseek-v4.1-flash-1017
```

Never print, commit, or paste a key into a test fixture. Read the parent checkout's `.env` by absolute path for live checks; do not copy it into a worktree.

---

## 3. Ownership matrix

| Area | Agent | Files (own only these) |
|---|---|---|
| Hyperframes bridge + block animation | **Codex** | `backend/pipeline/edit_engine_bridge.py` (new), `backend/pipeline/renderer.py`, `composer/**`, `blocks/**`, `tests/edit_engine/test_product_bridge.py` (new), `tests/edit_engine/test_block_animation.py` (new) |
| Face tracking + stacking | **Antigravity** | `framing/**`, `backend/pipeline/face_detection.py`, `tests/edit_engine/test_framing_guards.py` (new) |
| Selection + critic + model routing | **OpenCode** | `critic/**` (new), `judge/**`, `editor/llm.py`, `engine_config.py`, `backend/llm/**`, `backend/taste/**`, `backend/utils/config.py`, `backend/routers/youtube_router.py`, `tests/edit_engine/test_critic.py` (new), `tests/edit_engine/test_selection_prompt.py` (new) |

Do **not** edit another agent's files. Do **not** edit `backend/auth_utils.py`, `backend/database/**`, `backend/routers/admin_router.py`, `frontend-next/**`, or the payment files — another process is working there.

Integration is the orchestrator's job after all three branches land.

---

## 4. Agent A — Codex (lowest effort): make Hyperframes actually render in the product

### Mission

Make one real product clip render through the edit engine with visible, correct Hyperframes animation, while keeping the legacy ffmpeg path as a safe fallback. Then prove the blocks animate, not just that an mp4 exists.

### A1. Reproduce the current state (30 min)

1. Run the edit engine on the known-good fixture:

   ```bash
   .venv_edit/bin/python -m loop.cli run --clip demo_01 --variants 1 --styles punchy
   ```

   (If the CLI entry is different, read `EDIT_ENGINE.md`; do not guess flags.)
2. Extract frames at 0.5 s and 1.5 s from the winner mp4. Confirm at least one block changes pixels between them.
3. Open `data/renders/demo_01/winner.edl.json`. Note which effects were authored.
4. Render the product path for the same source through `backend/pipeline/renderer.py` (or a minimal harness) and confirm it has **no** Hyperframes effects. Record both outputs.

### A2. Audit block animation correctness

For every block in `blocks/{shake,caption_style,popup,sfx,zoom}`:

- `fragment.html` contains the `data-*` attributes the anim expects.
- `anim.js` registers `window.HF_BLOCKS["<name>"]` and uses the shared paused timeline `tl`.
- The composer emits the fragment **and** the script, in the right order, before `_render_index` seeks.
- The timeline is paused and seekable; no `requestAnimationFrame`-only animation that ignores `tl.seek`.
- `sfx` is an audio layer, not a visual; verify it does not silently no-op.

Add `tests/edit_engine/test_block_animation.py` that renders each `blocks/<name>/demo.html` (or composes a one-effect project) and asserts sampled frames differ. If a block is legitimately static (e.g., a caption style), assert the expected visual property instead of motion.

### A3. Build the bridge

Create `backend/pipeline/edit_engine_bridge.py` with the contract in §2.1. Implementation order:

1. Normalize transcript words and clip duration.
2. Build a minimal `StoryPlan` if none is supplied. Required fields are in `schemas/models.py`; validate with `schemas.validate`.
3. Resolve the editor config from `engine_config.llm_config("editor")`. If `mock_mode("editor")`, return `ok=False` with `error="editor not configured"` — the product must fall back, never ship a mock edit.
4. Call `editor.generate_edl(...)` with `niche`, `style_direction`, `use_mock=False`.
5. If the EDL is invalid or the editor fails, return `ok=False`.
6. `composer.compose(edl, source_mp4, transcript, out_dir=...)`.
7. `composer.render.render(project_dir, mp4, workers=1)` — **workers must be 1** for determinism.
8. If `critic_hook` is provided, call it with `(mp4, edl, transcript, story_plan)` and, on `verdict == "refine"`, pass `critique["editor_note"]` and the previous EDL back into `generate_edl`, then recompose/re-render. Max `max_critic_rounds`.
9. Return `EditEngineResult`.

Never raise. Log a single line per failure with the stage and the first 200 chars of the error.

### A4. Wire into the product renderer

In `backend/pipeline/renderer.py`, after the clip is trimmed and before the legacy `build_ffmpeg_command` path:

```python
if os.getenv("HYPERFRAMES_ENABLED", "1") == "1":
    result = render_with_edit_engine(...)
    if result.ok:
        output_path = result.mp4_path
        dynamic_rendered = True   # reuse the existing "skip legacy" flag
    elif os.getenv("HYPERFRAMES_FALLBACK_ON_ERROR", "1") == "1":
        log and continue to legacy ffmpeg
    else:
        fail the clip with result.error
```

Requirements:

- Do not double-apply captions. If the EDL includes `caption_style`, the legacy ASS subtitle must not also be burned in.
- Preserve the original audio. Verify with `ffprobe` that the output has an audio stream and the expected duration.
- The bridge must not run for still-image/audio-only clips (`used_still_audio`).
- The bridge must not run when the source clip is shorter than ~3 s or has no words.

### A5. Tests

`tests/edit_engine/test_product_bridge.py`:

- happy path with a fake editor + fake composer/render;
- editor failure → `ok=False`, no exception;
- composer failure → `ok=False`;
- render failure → `ok=False`;
- `HYPERFRAMES_ENABLED=0` → renderer never calls the bridge;
- critic hook refine path calls the editor twice and stops at `max_critic_rounds`.

Run:

```bash
.venv_edit/bin/python -m pytest tests/edit_engine -q -m "not slow"
.venv_edit/bin/python -m pytest tests/edit_engine/test_product_bridge.py tests/edit_engine/test_block_animation.py -q
```

### A6. Acceptance

- A real product-path clip renders through Hyperframes with **at least one visible effect** (attach frame paths and the EDL).
- The legacy ffmpeg path still works when the bridge is disabled or fails.
- `scripts/hello_render.sh` still produces a 5 s 1080×1920 h264+aac file.
- No secrets committed. No edits outside your ownership.
- Report: branch, commit SHA, files, commands, frame paths, failures.

---

## 5. Agent B — Antigravity (lowest effort): stop the duplicate stacks and fix framing

### Mission

A rendered clip must never show the same person twice in two stacked panels. Face tracking must keep the subject inside the crop with smooth motion, and the legacy single-crop path must not lose the face.

### B1. Reproduce with a real clip

Find a landscape talking-head clip (whiteboard, podcast, interview) in `data/`, `e2e_youtube_run/`, or `clips-for-user/`. Run:

```bash
.venv_edit/bin/python -m framing.run --clip <path> --out /tmp/framing_repro --layout auto
```

(Read `framing/run.py` for the real CLI; do not guess. If there is no CLI, write a 20-line harness that calls `run_pipeline`.)

Inspect `layout.json` / `decision` and extract 3 frames. Identify:

- which mode was chosen (`context`, `conversation`, `portrait`, `fit`);
- which panels were stacked;
- whether both panels contain the same face/shot.

### B2. Fix the layout policy (primary)

In `framing/layout_policy.py`:

1. Add a `same_subject_in_scene` signal: for `context` mode, sample the tracked face boxes and estimate whether the face is visible inside the scene panel. If yes, the context stack is a duplicate → choose `portrait` (or `fit` if the scene is the point, e.g. gameplay with no face).
2. Tighten `context` mode: require `face_coverage < 0.05` (a small face in a larger scene), not `< 0.14`. A talking head at 10% coverage is not a context clip.
3. For `conversation` mode, require **two distinct identities**, not just two `panel_label`s. Use the identity id from B3 (appearance histogram + spatial continuity + co-occurrence). If the two tracks are the same identity, collapse to `portrait`.
4. Keep the decision deterministic and log the reason string with the signal values.

### B3. Fix track identity

In `framing/s3_faces.py`:

- Add an `identity_id` to each track. Merge tracks when they overlap in time and their face boxes have high IoU, or when their appearance descriptors (small HSV histogram around the face box) are close and their gap is short.
- Only assign `P1`/`P2` when two **distinct identities** co-occur with horizontal separation. Never label two tracks of the same identity as two panels.
- Preserve the existing `panel_label` field for downstream code, but make it truthful.

### B4. Guard at render time

In `framing/s6_layout.py` / `framing/s9_render.py`:

- Before painting a two-panel stack, verify the two panel crops resolve to different source regions/timestamps. If IoU > 0.6 or the same frame region, collapse to a single panel.
- For `context` mode, if the scene panel and the tracked panel share the same source frame, either crop the scene panel to exclude the tracked face or fall back to portrait. Do not paint the same pixels twice.
- Keep the caption seam logic (`run.py` pins captions between panels) correct after the collapse.

### B5. Fix the legacy crop path

In `backend/pipeline/face_detection.py`:

- Sample 5 frames across the clip, not one.
- Use the median x of confident detections; apply EMA smoothing (`alpha=0.3`) across samples.
- Clamp to `[0, width - CROP_WIDTH]`; if no face, center.
- Never let the crop cut a detected face in half: if the face box is wider than the crop, center on the face and accept the tighter crop.

### B6. Tests

`tests/edit_engine/test_framing_guards.py`:

- `choose_layout` with synthetic `ContextSignals`: one face + whiteboard edge density + high coverage → `portrait`, not `context`.
- two tracks with the same `identity_id` → `portrait`, not `conversation`.
- two distinct identities, separated, co-occurring → `conversation`.
- render-time guard: same region IoU > 0.6 → single panel.
- legacy crop: face at x=0.1/0.5/0.9 → crop stays in bounds and contains the face center.

Run:

```bash
.venv_edit/bin/python -m pytest tests/edit_engine/test_framing_guards.py -q
.venv_edit/bin/python -m pytest tests/edit_engine -q -m "not slow"
```

### B7. Acceptance

- The reproduction clip renders with **one** panel per person; attach 3 frame paths and the `layout.json` decision.
- No duplicate stack in any sampled frame.
- Face remains inside the crop in all sampled frames.
- Existing framing tests still pass (or the changed expectations are justified in the report).
- Report: branch, commit SHA, files, commands, frame paths, before/after decisions.

---

## 6. Agent C — OpenCode (DeepSeek V4.1 Flash Free; Jarvislabs fallback): selection + critic + routing

### Mission

1. Make the product selection chain actually run, with a hard narrative prompt and deterministic pre-filtering.
2. Build the decisive, iterative critic with a distilled system prompt and a real loop back into the editor.
3. Route each stage to the right model at the right cost.

### C1. Fix the provider chain

`backend/llm/chain.py` currently builds an empty chain when Anthropic/OpenRouter keys are absent. Add a Jarvislabs OpenAI-compatible provider:

- `backend/utils/config.py`: add `JARVISLABS_BASE_URL`, `JARVISLABS_API_KEY`, `JARVISLABS_MODEL` (default `deepseek-v4.1-flash-1017`); change `DEEPSEEK_MODEL` default from `deepseek-chat` to `deepseek-v4.1-flash-1017` (or `deepseek-flash` for native).
- `backend/llm/chain.py`: `_build_jarvislabs_callable()` using the same strict-JSON contract. Chain order:
  1. Anthropic Haiku 5.5 (quality primary, when key exists)
  2. OpenRouter Haiku 5.5
  3. Jarvislabs DeepSeek V4.1 Flash 1017
  4. OpenRouter DeepSeek V4.1 Flash 1017
- If a provider is unconfigured, skip it. If **all** are unconfigured, log one clear line (`selection chain empty: no LLM key configured`) and return `(None, None)`; the heuristic fallback is then expected, not silent.
- `call_with_fallback` must return the provider name used; `_run_moment_pipeline` must log it and store it in the task result (`llm_provider`).
- Add `reasoning_effort: "none"` for the selection calls where the provider supports it. Do not send unknown fields to Anthropic.

### C2. Upgrade the selection prompt

`backend/taste/icl.py` (keep the existing V2 file and add a V3 builder; do not break callers):

Hard rules the prompt must state:

1. The first 1.5 s must contain a complete hook: a claim, conflict, reveal, or question. No throat-clearing, no "so anyway", no mid-sentence start.
2. The clip must be self-contained: a viewer with zero context understands who/what/why.
3. Prefer setup → payoff. A clip that only sets up and never lands is a reject.
4. Prefer conflict, reversal, confession, strong opinion, absurd specificity, emotional spike.
5. Penalize clips that need the previous 30 s, inside jokes, sponsor reads, intro banter, and "watch the full video" endings.
6. Return exact transcript quotes for the hook and the payoff, plus `start`/`end` snapped to word boundaries.
7. Diversity: no two picks may overlap more than 20%; cover different beats of the video.

Add candidate features to the prompt: `hook_score`, `energy`, `replay`, `narrative_unit`, `words_per_second`, `pause_before`, `pause_after`. These already exist in the signal layer; pass them instead of a bare timestamp list.

Add a golden test that the prompt contains the version marker and all required rule IDs, so a future edit cannot silently drop them.

### C3. Deterministic pre-filter

In `backend/taste/selector.py` (or `backend/segmentation/`):

- Snap every candidate to word boundaries; drop candidates that start/end mid-word.
- Deduplicate windows with IoU > 0.5; keep the one with the higher hook score.
- Score: `0.35 * hook_density(first 3s) + 0.25 * payoff + 0.20 * novelty + 0.10 * energy + 0.10 * pause_quality`.
- Drop candidates with < 6 words in the first 3 s or > 40% silence.
- Return the top 12 to the LLM, not the top 8; the LLM should choose from a richer set.

### C4. Build the critic

Create `critic/`:

```
critic/__init__.py
critic/schema.py          # Critique, Defect, Instruction + strict validator
critic/critic.py          # critique(mp4, edl, transcript, story_plan) -> Critique
critic/prompts/v1/system.md
critic/loop.py            # run_critique_loop(...)
```

Implementation:

- Frame sampling: reuse `judge/frames.py`. Sample 6 frames: 0.3 s, 25%, 50%, 75%, last 0.3 s, and the timestamp of the highest-impact EDL effect. Downscale to 512 px on the long edge.
- Call `judge/llm_vision.py` `VisionClient` with `engine_config.llm_config("judge")`.
- Add `reasoning_effort` to `editor/llm.py` `LLMClient.chat` payload, read from `EDIT_LLM_REASONING_EFFORT` / `EDIT_JUDGE_REASONING_EFFORT`. Default: none for editor, low for judge.
- Parse and validate strict JSON. On parse failure, retry once with the validator errors; then return `verdict="reject"` with `error`.
- Store every critique in the `judgments` table (reuse `judge/judge.py` persistence if practical) and in the run memory.

`run_critique_loop` contract:

```python
def run_critique_loop(
    mp4_path: str,
    edl: dict,
    transcript: dict,
    story_plan: dict,
    *,
    max_rounds: int = 2,
    render_fn: Callable[[dict], tuple[str, dict]] | None = None,
) -> dict:
    """Returns {"approved": bool, "critique": dict, "rounds": int, "mp4_path": str, "edl": dict}."""
```

- `approve` → return immediately.
- `refine` and `rounds < max_rounds` → call `editor.generate_edl(..., refine_context=critique["editor_note"], refine_edl=edl)`, then `render_fn(new_edl)` (or compose+render if `None`), then re-critique.
- `reject` → return `approved=False` with a `re_cut` instruction; do not retry the same window.
- Any exception → return `approved=False` with the error; never crash the pipeline.

### C5. Distilled critic system prompt

Put this in `critic/prompts/v1/system.md` (refine wording, keep the contract):

```text
You are RelatiV's edit director. You see six keyframes from a rendered 9:16 clip,
the EDL that produced it, the transcript, and the story plan. Decide whether the
clip is ready to publish. If it is not, give the editor exact, executable fixes.

Judge only what the frames and the EDL prove. Never invent a defect you cannot
point to. Every visual defect names a timestamp; every instruction names a target.

Return strict JSON:
{
  "verdict": "approve" | "refine" | "reject",
  "scores": {"hook": 1-10, "story": 1-10, "readability": 1-10, "technical": 1-10},
  "defects": [
    {"ts": 0.0, "kind": "framing|stacking|caption|effect|pacing|audio|selection",
     "severity": "blocker|major|minor", "evidence": "...", "fix": "..."}
  ],
  "instructions": [
    {"action": "reframe|re_edit|re_cut|re_render|reject",
     "target": "...", "params": {}, "why": "..."}
  ],
  "editor_note": "<= 600 chars, imperative, no praise"
}

Rules:
- approve only if no blocker and weighted score >= 8.0.
- reject only if the source moment cannot be saved by editing.
- max 3 instructions, ordered by impact.
- duplicate/stacked panels -> action "reframe", params {"layout": "portrait"}.
- caption on a face or outside safe area -> action "re_edit", params {"move": "caption", "avoid": [...]}.
- effect hides the subject or fires on the wrong word -> action "re_edit", params {"effect_id": "...", "retime": ...}.
- weak first 1.5 s -> action "re_cut" with the next candidate window, not a re-render of the same window.
- If the frames are ambiguous, say so in evidence. Do not guess.
```

### C6. Live verification (required)

Use the parent checkout's `.env` by absolute path; never print the key.

1. `deepseek-v4.1-flash-1017` vision smoke test on the user's screenshot: it must return `panels: 2, same_person_twice: true`.
2. Critic on `data/renders/demo_01/winner.mp4`: valid JSON, verdict, scores, at least one actionable instruction or a justified approve.
3. Critic on a deliberately bad render (duplicate stack or caption-on-face): must catch the defect and return `reframe` / `re_edit`.
4. Refine loop with a fake renderer: first critique `refine`, second `approve`, editor called exactly once with `refine_context`.
5. Cost/latency: record tokens and wall time per critique.

### C7. Tests

- `tests/edit_engine/test_critic.py`: schema validation, parse retry, approve/refine/reject paths, loop max rounds, exception safety.
- `tests/edit_engine/test_selection_prompt.py`: golden prompt contains V3 marker, rule IDs, candidate features; word-boundary snapping; IoU dedupe.
- `tests/edit_engine/test_provider_chain.py`: with only `JARVISLABS_API_KEY` set, chain is non-empty and returns the Jarvislabs provider; with no keys, returns `(None, None)` and logs once.
- Run `.venv_edit/bin/python -m pytest tests/edit_engine -q -m "not slow"`.

### C8. Docs

Update `EDIT_ENGINE.md` and `.env.example` with the model table, `reasoning_effort`, the critic loop, and the selection chain. Do not commit secrets.

### C9. Acceptance

- Selection never silently falls back when a key is configured; the provider name is logged and stored.
- The critic returns strict JSON on a live render and catches the duplicate-panel defect.
- The refine loop calls the editor with `refine_context` and stops at the round cap.
- Tests green; live evidence attached (tokens, latency, verdicts).
- Report: branch, commit SHA, files, commands, token/latency numbers, failures.

---

## 7. Integration order (orchestrator)

1. Merge Agent B first (framing is independent; unblocks honest visual QA).
2. Merge Agent A second (bridge + block animation).
3. Merge Agent C third (selection + critic), then wire `critic_hook=run_critique_loop` into the bridge call in `renderer.py`.
4. Run the end-to-end acceptance:
   - one product clip with Hyperframes effects and an approved critique;
   - one clip where the critic forces a refine and the second render is better;
   - one clip where the critic rejects and the pipeline re-cuts;
   - legacy fallback with `HYPERFRAMES_ENABLED=0`.
5. Update `EDIT_ENGINE.md` with the final model assignment and measured cost/clip.

---

## 8. Verification matrix

| Check | Command | Pass |
|---|---|---|
| Fast edit-engine tests | `.venv_edit/bin/python -m pytest tests/edit_engine -q -m "not slow"` | all pass |
| Full edit-engine tests | `.venv_edit/bin/python -m pytest tests/edit_engine -q` | all pass (slow included) |
| Hyperframes hello | `bash scripts/hello_render.sh` | 5 s, 1080×1920, h264+aac |
| One live EDL | `.venv_edit/bin/python -m loop.cli run --clip demo_01 --variants 1 --styles punchy` | valid EDL, render, no error |
| Product bridge | harness calling `render_with_edit_engine` | mp4 with ≥1 visible effect, audio intact |
| Framing duplicate | `framing` repro + 3 frames | one panel per person |
| Critic live | `critic.critic.critique(...)` on `winner.mp4` | strict JSON, verdict, actionable |
| Critic loop | fake renderer test | refine → approve, editor called with `refine_context` |
| Selection chain | `test_provider_chain.py` | non-empty with one key; clear log when empty |

---

## 9. Reporting format (every agent, final message)

```
AGENT: <Codex | Antigravity | OpenCode>
BRANCH: <branch>
COMMIT: <sha>
STATUS: done | partial | blocked
FILES: <list>
WHAT CHANGED: <3–6 bullets, concrete>
EVIDENCE: <commands + key output + frame/mp4 paths>
TESTS: <command -> pass/fail counts>
LIVE COST (if any): <tokens, latency, ₹>
FAILURES / RISKS: <honest list>
NEXT STEP FOR ORCHESTRATOR: <one line>
```

Do not open a PR. Do not push. Do not post outside this thread. Your final message is delivered to the orchestrator thread.

---

## 10. Guardrails

- Work only in your worktree. Do not touch another agent's files.
- Do not edit `.env` or commit secrets. Read the parent `.env` by absolute path for live checks.
- Do not run the product test suite (`tests/unit`, `tests/integration`); it needs `yaml`/`numpy` and is out of scope. Use `.venv_edit/bin/python`.
- Do not guess Hyperframes CLI flags. Read `EDIT_ENGINE.md` and `hyperframes --help`.
- Deterministic renders: `--workers 1`. Never `auto`.
- Every network call must have a timeout and a mock path.
- If you cannot reproduce a bug, say so with the exact command and output. Do not "fix" by speculation.
- Keep the legacy path working. A failed experiment must degrade to the current behavior, not break the product.

---

## Appendix A — Why these models (short version)

- **DeepSeek V4.1 Flash 1017** is the only model in this stack that is simultaneously cheap, 1M-context, native-JSON, and native-vision. Verified live on Jarvislabs: image input returns `multimodal_tokens.image = 386` for a 512 px frame; `reasoning_effort="none"` returns 0 reasoning tokens; `"low"` returns ~125. It caught the duplicate-panel screenshot on the first try.
- **Haiku 5.5** is still the best taste model per dollar for transcript selection, but it is not a layout model and should not author EDLs.
- **GLM-5.3 Flash** is a reasoning model; it works but burns ~5.7k reasoning tokens per EDL and is slower. Keep it as an alternate, not the default.
- The critic is the only stage that needs vision. Putting vision on the editor too is fine, but the editor's job is block selection, not judgment. Separation keeps the prompts honest and the costs attributable.

## Appendix B — What "done" looks like for the user

A clip goes in. The selector picks a self-contained story beat. DeepSeek writes an EDL that names words and blocks. Hyperframes renders it with visible, deterministic animation. The critic looks at six frames, says "approve" or "move the caption off the face at 1.9 s and re-render," and the loop executes that instruction. If anything fails, the old ffmpeg render still ships. The user sees a better clip, not a stack trace.
