# RelatiV edit engine

Motion-graphics editing for vertical clips: a story plan plus a word-timed
transcript goes in, a judged, rendered winner comes out. The LLM never writes
HTML; it selects blocks and fills parameters, and deterministic code renders them
with [Hyperframes](https://hyperframes.heygen.com).

This lives beside the product (the FastAPI backend, the framing pipeline and the
Next frontend) but is independent: its own SQLite database, its own venv, and no
imports from `backend/`.

```mermaid
flowchart LR
  subgraph inputs
    SP[StoryPlan] --> ED
    TR[transcript<br/>word timestamps] --> ED
    NB[niches/&lt;niche&gt;.md] --> ED
    EX[niches/*.examples.json<br/>winners from past runs] --> ED
    BC[blocks/*/params.schema.json] --> ED
  end

  ED[editor<br/>LLM + repair loop] -->|EDL| V{schema +<br/>safety}
  V -->|errors| ED
  V -->|valid| CO[composer<br/>blocks -> index.html]
  CO --> HF[Hyperframes<br/>lint + render]
  HF --> JR[judge<br/>frames + rubric]
  JR --> SEL{selection<br/>weighted score}
  SEL --> MEM[memory<br/>winner -> examples.json]
  SEL --> DB[(SQLite<br/>clips edls renders<br/>judgments feedback)]
  JR --> DB
  MEM --> ED

  SEL --> REF[refine<br/>critique -> one more edit]
  REF --> CO

  FB[real feedback<br/>like/download/dislike] --> DB
  DB --> REP[weekly report<br/>judge vs audience]
  DB --> EXP[export<br/>JSONL + preference pairs]
```

## Quick start

```bash
cd /Users/deeprajsharma/Downloads/RelatiVClips

# 1. deps (Python 3.11+; this repo runs 3.14) and media tooling
brew install ffmpeg
python3 -m venv .venv_edit
.venv_edit/bin/pip install -r requirements-edit-engine.txt

# 2. Hyperframes: render contract, Chrome and the 5s fixtures
npx hyperframes browser ensure
.venv_edit/bin/python scripts/make_fixtures.py
./scripts/hello_render.sh          # sandbox project + one 5s render

# 3. the engine (mock mode needs no API key)
.venv_edit/bin/python -m loop run --clip demo_01 --variants 6 --mock
.venv_edit/bin/python -m loop report --days 7
```

Outputs land in `data/renders/<clip_id>/`: `v*_<style>.mp4`, `winner.mp4`,
`winner.edl.json`, and one `proj_v*/` Hyperframes project per variant.

## Environment

Everything model-related is env-driven; nothing is hard-coded to a provider.

| Variable | Default | What it does |
| --- | --- | --- |
| `EDIT_LLM_BASE_URL` | `https://models.jarvislabs.net/v1` | OpenAI-compatible base URL for the editor (Token Factory; DeepSeek native and OpenRouter also work) |
| `EDIT_LLM_API_KEY` | falls back to `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` | editor key |
| `EDIT_LLM_MODEL` | `deepseek-flash` for native, `deepseek-v4.1-flash-1017` on Jarvislabs | editor model (block selection only) |
| `EDIT_LLM_REASONING_EFFORT` | `none` | editor reasoning budget: `none｜minimal｜low｜medium｜high`. The EDL author needs no chain of thought; reasoning tokens dominate the bill |
| `EDIT_JUDGE_BASE_URL` | `https://models.jarvislabs.net/v1` | vision endpoint for the critic and judge |
| `EDIT_JUDGE_API_KEY` | falls back to `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY` | critic/judge key |
| `EDIT_JUDGE_MODEL` | `deepseek-v4.1-flash-1017` | vision model (6 frames at 512px) |
| `EDIT_JUDGE_REASONING_EFFORT` | `low` | critic reasoning budget; `low` spends ~125 reasoning tokens and catches stacked panels. `EDIT_LLM_SEND_REASONING_EFFORT=0/1` forces the field on or off for non-Jarvislabs/OpenRouter endpoints |
| `EDIT_JUDGE_MAX_TOKENS` | `2048` | completion headroom for 6 frames + up to 4 defects + 3 instructions (1200 truncated in live testing) |
| `EDIT_CRITIC_PROMPT_VERSION` | `v1` | critic system prompt folder (`critic/prompts/`) |
| `EDIT_CRITIC_TEMPERATURE` | `0.0` | critic sampling |
| `EDIT_MOCK` | auto | `1` forces mock EDLs/reports/critiques; otherwise auto-mock when a stage has no key |
| `EDIT_DB_URL` | `sqlite:///data/edit_engine.db` | SQLAlchemy URL (Postgres-ready) |
| `EDIT_HYPERFRAMES_VERSION` | `0.9.104` | pinned CLI version for reproducible renders |
| `EDIT_HYPERFRAMES_CLI` | `npx -y hyperframes@<version>` | override the whole CLI command |
| `EDIT_RENDER_WORKERS` | `1` | `--workers` for a single render; `>1` is faster but breaks frame-exact determinism |
| `EDIT_MAX_RENDER_WORKERS` | `2` | how many variants render in parallel |
| `EDIT_DEFAULT_VARIANTS` | `6` | default variant count |
| `EDIT_FPS` | `30` | render frame rate |
| `EDIT_PROMPT_VERSION` | `v1` | editor prompt folder |
| `EDIT_JUDGE_PROMPT_VERSION` | `v1` | rubric folder |
| `EDIT_LLM_TEMPERATURE` | per style | 0.45 minimal / 0.7 punchy / 0.95 chaotic |
| `EDIT_LLM_MAX_TOKENS` | `8192` | completion headroom; reasoning tokens count against it |
| `EDIT_JUDGE_TEMPERATURE` | `0.0` | judge sampling |
| `EDIT_WEIGHTS_PATH` | `loop/weights.json` | selection weights |
| `EDIT_REQUIRE_PRODUCTION_READY` | `1` | only pick production-ready winners when any exist |
| `EDIT_NICHES_DIR` / `EDIT_DATA_DIR` / `EDIT_RENDERS_DIR` | repo dirs | path overrides for tests |

### Product selection chain

The product (not the edit engine) picks moments with the fixed chain in
`backend/llm/chain.py`:

| Order | Provider | Model | Reasoning |
| --- | --- | --- | --- |
| 1 | Anthropic direct | `claude-haiku-5-5` | none (native Messages API; no unknown fields sent) |
| 2 | OpenRouter | `anthropic/claude-haiku-5.5` | none (`response_format: json_object`) |
| 3 | Jarvislabs | `deepseek-v4.1-flash-1017` | `none` (`JARVISLABS_REASONING_EFFORT`) |
| 4 | OpenRouter | `deepseek/deepseek-v4.1-flash-1017` | none |

`JARVISLABS_BASE_URL` / `JARVISLABS_API_KEY` / `JARVISLABS_MODEL` configure link
3. Unconfigured providers are skipped; if **none** are configured the chain logs
one line — `selection chain empty: no LLM key configured` — and the deterministic
energy/moment fallback runs (expected, not silent). `call_with_fallback` returns
the provider name; `_run_moment_pipeline` logs it and stores `llm_provider` on
the task result and on every clip.

Before the LLM, `backend/taste/prefilter.py` snaps windows to word boundaries,
drops mid-word cuts, windows with <6 words in the first 3 s, windows with >40%
silence, and overlapping windows (IoU > 0.5, higher hook wins). Survivors are
scored `0.35*hook_density(3s) + 0.25*payoff + 0.20*novelty + 0.10*energy +
0.10*pause_quality` and the top 12 go to the V3 prompt
(`backend/taste/icl.py:build_selection_prompt_v3`) with rule IDs `R1`-`R7` and
candidate features (`hook_score`, `energy`, `replay`, `narrative_unit`,
`words_per_second`, `pause_before`, `pause_after`).

## The critic loop

The old judge scores a clip; the critic decides. `critic/critic.py` samples six
keyframes (0.3 s, 25%, 50%, 75%, last 0.3 s, and the highest-impact EDL effect)
at 512 px on the long edge, sends them with the EDL, transcript and story plan to
the vision model, and validates strict JSON:

```bash
.venv_edit/bin/python - <<'PY'
from critic import critique, run_critique_loop
result = critique("data/renders/demo_01/winner.mp4", edl, transcript, story_plan)
print(result.verdict, result.weighted, result.to_dict()["tokens"])
loop = run_critique_loop("data/renders/demo_01/winner.mp4", edl, transcript, story_plan,
                         max_rounds=2, render_fn=my_render_fn)
PY
```

Verdict rules (frozen in `critic/schema.py`):

- `approve` only with **no blocker** and a weighted score ≥ 8.0
  (hook .30, story .30, readability .20, technical .20).
- `refine` hands the editor `editor_note`; `run_critique_loop` calls
  `editor.generate_edl(..., refine_context=..., refine_edl=...)`, re-renders and
  re-critiques until `max_rounds` (default 2 = one refinement).
- `reject` means the moment cannot be saved; it must carry a `re_cut`
  instruction for the next window. The loop never retries the same window.
- Max 3 instructions, ordered by impact. Every defect names a timestamp.
- Parse/validation failure retries once with the validator's exact errors, then
  returns `verdict="reject"` with `error`. The loop never raises.

Critiques are logged to `data/renders/critic_memory.jsonl` (verdict, scores,
tokens, latency) and token usage is recorded in the `token_usage` table under
stage `critic`. Duplicate/stacked panels are the first blocker class: the
duplicate-panel repro is caught with `action="reframe", params={"layout":
"portrait"}`.

The DeepSeek endpoint is an assumption kept behind these vars: if the event
hands you a different base URL or model, it is a config change, not a code change.

## CLI

```bash
python -m loop run --clip demo_01 --variants 6          # variants -> winner
python -m loop run --clip demo_02 --variants 3 --styles punchy,minimal
python -m loop report --days 7                          # judge vs real feedback
python -m loop regression --clips 10                    # before/after delta table
python -m loop regression --update-baseline
python -m loop export --out data/dataset.jsonl          # fine-tuning rows + preferences
python -m loop feedback --edl-id 12 --kind download

python scripts/token_report.py --days 14                # tokens per day per stage
python -m judge.consistency --clip demo_01 --runs 3     # rubric variance table
python -m judge.calibrate --csv judge/calibration_template.csv --mock
```

`--mock` runs the whole pipeline with canned EDLs and canned judge reports, so
the orchestration, persistence and rendering are testable with no API key.

## Contracts

Three versioned contracts, defined once in `schemas/models.py` and exported to
`schemas/json/` by `python -m schemas.compile`:

- **StoryPlan** — clip_id, duration_s, segments (hook/info/rehook/cta), callbacks.
- **EDL** — clip_id, niche, effects (`shake|motion_blur|caption_style|popup|sfx|zoom`)
  with start/end/params/rationale.
- **JudgeReport** — five 1-10 scores, critique, production_ready.

`schemas/validate.py` is a strict validator that returns messages like
`$.effects[1].start: must be >= 0 (got -1.5)`. Those exact strings are what the
editor and judge get back in a repair turn.

## Safety rules (encoded, not prompted)

`composer/safety.py` - the brief's rule was ambiguous, so it is pinned down here:

- No two **impact** effects (shake, motion_blur, popup, zoom) start within 300ms.
- No two camera moves (shake, motion_blur, zoom) overlap in time: they share the
  source transform.
- At most 3 impact effects per 10s window; at most 2 impact effects in the 0-2s hook.
- `caption_style` and `sfx` are layers, not punctuation: they do not count against
  those caps, but two caption blocks may not overlap and a non-top popup may not
  overlap captions.

Violations come back as errors. Out-of-range numbers are clamped with a warning
(and the clamp is recorded); unknown block types, unknown params, and missing
assets are rejected.

## Determinism

Hyperframes seeks a paused timeline frame by frame, so a given composition
renders identically. Two things matter:

1. **Pin the CLI version** (`EDIT_HYPERFRAMES_VERSION`).
2. **Render with `--workers 1`.** With `workers=auto` the last ~0.7s of two
   otherwise identical renders differed in 22 of 150 frames; with a fixed worker
   count, decoded-frame MD5s match exactly. `tests/test_render_determinism.py`
   asserts that, plus identical decoded audio.

Composition HTML depends only on (EDL, source, transcript): no timestamps, no
random ids, no absolute paths - so composing twice is byte-identical.

## Learning without fine-tuning

`loop/memory.py` writes each winner to `niches/<niche>.examples.json` (deduped by
EDL hash, capped at 40, low scorers pruned). The editor reads the top 3 by score,
one per effect mix, and embeds them in the system prompt. No weights move; the
prompt gets better examples.

`loop/feedback.py` records real signals and the weekly report flags niches where
the judge and the audience disagree, suggesting a weight change - never applying
one.

## Director playground

`director_playground/` is a sandbox for raw HTML/CSS/SVG/GSAP authoring when the
block library is not enough. It shares the pinned HyperFrames CLI but none of the
engine's database or router code, and every write stays under
`temp/director_playground/` (override with `DIRECTOR_PLAYGROUND_HOME`).

```bash
.venv_edit/bin/python -m director_playground new my_title
.venv_edit/bin/python -m director_playground lint my_title
.venv_edit/bin/python -m director_playground preview my_title --at 0.5,2,4
.venv_edit/bin/python -m director_playground render my_title --end 3
.venv_edit/bin/python -m director_playground validate my_title --runtime
```

`lint` runs `npx -y hyperframes@0.9.104 lint --json`; `preview` and `render`
stage a throwaway copy under `runs/` and write PNGs/MP4s under `outputs/`.
`validate` statically checks media references, clip windows, JS syntax, GSAP
timeline registration and selectors; `--runtime` adds HyperFrames `check` and
`timeline`. See `director_playground/README.md` and the sample in
`director_playground/examples/relativ_title/`.

## Layout

```
schemas/    contracts, JSON Schema export, strict validator, SQLAlchemy models
blocks/     block library: params.schema.json + fragment.html + anim.js + demo.html
composer/   EDL -> Hyperframes project, safety rules, lint+render, media helpers
editor/     LLM wrapper, prompt v1, niche/catalog/few-shot assembly, repair loop
judge/      frame sampling, rubric v1, vision call, calibration, consistency
critic/     decisive critique: schema + validator, 6-frame vision call, refine loop
loop/       pipeline, selection, refine, memory, feedback, regression, export, CLI
director_playground/  sandboxed HTML/CSS/SVG/GSAP authoring + preview/render CLI
niches/     livestream_comedy.md + the examples memory file
data/       fixtures, assets (manifest), renders, sqlite db, regression set
tests/edit_engine/  fast unit tests + slow render/determinism tests
                       (pytest.ini points here; the product suite stays in tests/unit)
scripts/    hello_render.sh, fixtures, token report, block demos
```

## Tests

```bash
.venv_edit/bin/python -m pytest -q                 # everything (renders included)
.venv_edit/bin/python -m pytest -q -m "not slow"   # fast only
```

Slow tests render real video: determinism (two renders of the same composition),
the end-to-end pipeline, calibration, consistency, and the regression table.
