# RelatiV Taste Learning-Loop & Offline Evaluation Harness Design

## Current State & Gaps

RelatiV already captures clip reactions and runs multi-stage LLM selection, but the learning loop is split across disconnected paths and has no offline harness proving selection improves:

- **Live production path** (`backend/routers/youtube_router.py:820`): `_run_moment_pipeline` runs `scout_candidates` (`backend/taste/staged_selection.py:51`), `prefilter_candidates` (`backend/taste/prefilter.py:415`, top 12), and `build_selection_prompt_v3` (`backend/taste/icl.py:629`) via `director_generate` (`backend/taste/staged_selection.py:22`). It passes no `creator_profile`, `creator_history`, `CreatorPreferenceModel`, or `rag_context`. Worse, `youtube_router.py:740` builds a V2 `build_relativsauce_prompt` that `_run_moment_pipeline` ignores and overwrites at `youtube_router.py:1080`.
- **Secondary path** (`backend/pipeline/orchestrator.py:247-411`): `_run_stage_6_taste_select` loads `taste_store.load_history` (`backend/taste/store.py:49`), `load_taste_profile_db` (`backend/taste/store.py:176`), `rag_store.retrieve` (`backend/database/rag_store.py:198`), and `build_archetype_aware_prompt` (`backend/taste/icl.py:143`). However, `taste_store.append_history`, `taste_store.update_metrics` (`backend/taste/store.py:86,129`), and `rag_store.process_clip_snapshot` (`backend/database/rag_store.py:371`) have zero production callers.
- **Write-only feedback**: `POST /clips/{clip_id}/feedback` (`backend/routers/feedback_router.py:123`) writes `ClipFeedbackEventModel` and refreshes `ClipScoreModel` and `CreatorPreferenceModel` (`backend/feedback/service.py:88,218`). Nothing in `backend/taste/` reads `CreatorPreferenceModel`.
- **Unpersisted candidate sets**: `_run_moment_pipeline` logs dropped/rejected candidates (`chosen=false`, `refine_clip_candidate`, `apply_length_policy`, `run_clip_check_pass` at `youtube_router.py:1138-1198`) to transient status strings and only persists rendered `ClipModel` rows (`backend/database/models.py:67`). Without rejected alternatives from the same video, ranking quality cannot be evaluated offline.
- **Contract-only tests**: `tests/edit_engine/test_selection_prompt.py` checks `SELECTION_RULE_IDS` and `prefilter_candidates`; `backend/tests/test_clip_selection_v2.py` mocks LLM outputs; `scripts/clip_bench.py` validates JSON/verbatim quotes and exports `blind_review.csv`, with no golden set or ranking metrics.

---

## 1. Operational Definition of Taste

Here, **taste** is a creator- and niche-conditioned ranking function $R_\theta(c \mid V, u)$ over candidate windows $c \in \mathcal{C}(V)$ from video $V$ for creator $u$. It orders candidates so the clips creator $u$ keeps, minimally edits, and publishes outrank near-misses and rejects.

Ground-truth preference $y(u, V, c)$ combines three signal tiers:

1. **Explicit feedback** (`backend/feedback/weights.py:23-40`): `like` (+1), `dislike` (-2), `dismiss_popup` (-2), reversals (`unlike` -1, `undislike` +2), and `DISLIKE_REASONS`. Only selection-relevant codes (`hook_bad`, `no_context`, `length_bad`) should penalize taste selection; render/framing defects (`face_track_bad`, `captions_bad`) must route to `critic.py` and `editor_router.py` so visual bugs do not corrupt narrative taste.
2. **Implicit behavioral signals**:
   - `download` (+3, capped at once per `(user, clip)` in `record_feedback_event`, `backend/feedback/service.py:180-195`).
   - **Edit delta** from `remake_clip` (`POST /api/v1/clips/{clip_id}/remake`, `backend/routers/editor_router.py:187`): boundary trim delta ($|\Delta \text{start}| + |\Delta \text{end}|$) and deleted word ratio signal boundary misses; caption/layout-only remakes signal moment acceptance.
   - **Publish/schedule** (`ScheduledPostModel` in `backend/database/models.py:450`, `CampaignClipModel` at `models.py:381`): strongest pre-analytics approval signal.
   - **Regenerate**: re-running a source URL without downloading or scheduling any clip from the prior batch is an implicit batch rejection.
3. **Published clips & outcomes**: analytics pulled via `get_analytics` (`backend/routers/socials_router.py:670`) or onboarding `best_clip_url` (`backend/routers/taste_router.py:55`), normalized by the creator's trailing median views/retention so small and large channels sit on one scale.

---

## 2. Minimum Data Model

Reuse `tasks`, `clips`, `creator_profiles`, `clip_feedback_events`, `clip_scores`, `creator_preferences`, `scheduled_posts`, and `campaign_clips` (`backend/database/models.py`) and add three minimal gaps:

| Table | Role | Minimum Columns / Changes |
|---|---|---|
| `clip_selection_runs` *(new)* | Links a `TaskModel` run to prompt, rubric, and model versions | `id` (PK), `task_id` (FK `tasks.task_id`), `creator_id` (FK `users.id`), `video_id`, `niche`, `archetype`, `prompt_version` (`selection-v3` / `sauce-0.3`), `rubric_sha256`, `scout_model`, `director_model`, `provider`, `is_experiment` (bool), `icl_example_clip_ids` (JSONB list for leakage checks), `created_at` |
| `clip_candidates` *(new)* | Full candidate set $\mathcal{C}(V)$ scored by prefilter & director (chosen + rejected) | `id` (PK), `run_id` (FK), `clip_id` (nullable FK `clips.clip_id`), `moment_index`, `start_s`, `end_s`, `hook_quote`, `payoff_quote`, `prefilter_score`, `llm_score`, `llm_confidence`, `chosen` (bool), `reject_stage` (`prefilter` \| `director` \| `refinement` \| `length_policy` \| `check_pass` \| `null`), `reject_reason`, `features` (JSONB: `CANDIDATE_FEATURES` + `RetentionFeatures` + `hook_type`, `content_type`), `rank_position` (int, UI order) |
| `clip_outcomes` *(new)* | Implicit edit/publish actions and post-publish outcomes | `id` (PK), `clip_id` (FK), `candidate_id` (FK), `creator_id`, `downloaded_at`, `edited_at`, `edit_boundary_delta_s`, `deleted_word_ratio`, `published_at`, `platform`, `views_7d`, `retention_pct`, `ctr`, `channel_median_views`, `normalized_perf`, `captured_at` |
| `clip_feedback_events` *(existing, `models.py:478`)* | Action ledger | Keep schema; emit `edit_remake`, `publish_scheduled`, `regenerate_batch` events and extend `get_clip_metadata` (`service.py:59`) to snapshot `hook_type`, `archetype`, `niche`, `prompt_version`, and `candidate_id` into `clip_features`. |

Replace `backend/taste/store.py`'s ephemeral `temp/creator_history/*.jsonl` writes with SQL queries over `clip_selection_runs`, `clip_candidates`, and `clip_outcomes`.

---

## 3. Offline Evaluation Harness

### Frozen Golden Set
Maintain a versioned manifest (e.g. `eval/golden_taste_v1.jsonl` + SHA lock) stratified across niches (`podcast`, `tech`/`founders`, `livestream_comedy`, `education`, `news` per `backend/taste/RelatiVSauce.md:229-314`):
- **Composition**: $M \ge 30$ transcripts initially ($\ge 10$ per repeat creator once volume allows), each with 8–15 candidate windows generated by `moment_detector.py` + `scout_candidates` + `prefilter_candidates`, plus any human-spotted positive windows missed by the scout.
- **Labels**: graded relevance $r \in \{0, 1, 2, 3\}$ (`0` = invalid/context-debt/weak hook, `1` = watchable filler, `2` = creator-acceptable, `3` = top pick / published-grade) collected via `scripts/clip_bench.py`'s blind-review flow and verified `clip_outcomes`.
- **Temporal split**: for any creator in the golden set, the earliest 70% of videos are eligible for ICL/training and the latest 30% are frozen for evaluation.

### Offline Replay & Ranking Metrics
`eval/run_taste_eval.py` replays the frozen transcripts through `prefilter_candidates`, `backend/taste/icl.py`, `parse_moment_response`, `refine_clip_candidate`, `apply_length_policy`, and `run_clip_check_pass` in two modes: (a) **candidate rerank replay** (fixed $\mathcal{C}(V)$, fast/cheap) and (b) **end-to-end replay** (scout + director).

**Why raw "clip score" is not a metric**: `score` (0–100) and `prefilter_score` are self-graded outputs of the model or heuristic under test. Prompt wording changes shift mean scores without changing clip order (score inflation, warned against in `RelatiVSauce.md:173`), and raw scores cannot distinguish a creator-preferred clip from an average one. Evaluate ranking and calibration instead:

- **$\text{NDCG}@k$ ($k=3, 5$)**: listwise ranking quality over graded labels $r \in \{0..3\}$, matching `target_clip_count=2..3`.
- **Pairwise Preference Accuracy**: fraction of label-distinct pairs $(c_i, c_j)$ within a transcript ($r_i > r_j$) correctly ordered by the selector.
- **Top-1 Agreement**: fraction of transcripts whose #1 pick attains $\max_{c \in \mathcal{C}(V)} r(c)$.
- **Calibration (ECE & Spearman $\rho$)**: agreement between `score / 100` (or `confidence`) and empirical `normalized_perf` / $r / 3$, paired with **contract pass rates** (100% verbatim `hook_quote`/`payoff_quote`, zero $>20\%$ overlaps).

---

## 4. Regression Gates

Changes to `RelatiVSauce.md`, `build_selection_prompt_v3`, `prefilter.py` weights (`SCORE_WEIGHTS`), `rag_store` retrieval, or `PROVIDER_PRIORITY` (`backend/taste/providers/__init__.py:127`) must beat or match the incumbent before shipping:

1. **Hard invariants (zero tolerance)**: JSON parse rate $\ge 99\%$, verbatim quote verification $= 100\%$, word-boundary and length-policy violations $= 0\%$.
2. **Ranking lift**: $\Delta \text{NDCG}@3 \ge +0.015$ (or $\ge 0.0$ for cost-saving changes), Top-1 Agreement drop $\le 0.01$, and a paired-bootstrap 95% CI lower bound $> -0.01$ across transcripts, backed by $\ge 50$ discordant candidate pairs.
3. **Small-$N$ caveat**: at $N=30$ transcripts, one flipped video moves Top-1 Agreement by $3.3\%$ and $\text{NDCG}@3$ by $\sim 0.015$. Small-$N$ runs block clear regressions; subtle prompt claims require expanding the golden set first.

---

## 5. Learning Loop, Overfitting Control & Leakage Rule

Feedback improves selection across three stages:
1. **Dynamic ICL / RAG**: classify `clip_outcomes` + `clip_feedback_events` into `hit` (downloaded + scheduled/published, or `normalized_perf >= 1.25` baseline) and `miss` (disliked with `hook_bad`/`no_context`, or regenerated without action). Upsert via `rag_store.process_clip_snapshot` and unify `youtube_router.py` with `orchestrator.py` so `build_selection_prompt_v3` consumes `taste_profile`, `CreatorPreferenceModel` avoid-reasons, and `rag_context`.
2. **Weekly rubric edits**: cluster `reason_codes` and `reason_other_text` by niche/archetype to refine `RelatiVSauce.md` rules and bump `rubric_ver` / `SELECTION_PROMPT_VERSION`.
3. **Pairwise reranker ($\ge 500$ pairs)**: train a regularized logistic/ridge ranker over `CANDIDATE_FEATURES` (`icl.py:518`) + `RetentionFeatures` (`retention.py:84`) + creator-affinity deltas before considering LLM fine-tuning.

**Avoiding overfitting to one creator**: apply hierarchical shrinkage $\alpha_u = \frac{n_u}{n_u + \tau}$ ($\tau = 20$ events) so low-volume creators lean on niche and global priors; cap prompt ICL examples at 2 hits + 2 misses (`rag_store.py:296-300`); keep the **5% exploration policy** (`youtube_router.py:729`) unpersonalized to prevent filter bubbles.

**Leakage Rule**:
> **Never evaluate on examples used in the prompt or derived from the eval fold.**  
> Before replaying golden video $V_i$, the harness must filter `rag_store`, `CreatorClipHistory`, and `CreatorPreferenceModel` by `created_at < split_timestamp(V_i)` and assert `eval_clip_ids.isdisjoint(icl_example_clip_ids)` and `eval_video_id != example_video_id`. Any overlap flags the run `LEAKED` and fails CI.

---

## 6. Cost and Cadence

Based on `backend/taste/providers/__init__.py:100-116` and `docs/PIPELINE_V3_REVIEW.md:17-21` (~$0.001–$0.0015/run for DeepSeek scout + Haiku 5.5 director):
- **Rerank-only eval (30 transcripts, 12 candidates each)**: ~51K total tokens $\rightarrow$ **~$0.02–$0.05/run** on Haiku 5.5, **<$0.005/run** on DeepSeek V4.1 Flash.
- **End-to-end eval (scout + director + recovery)**: **~$0.05–$0.15/run** across 30 transcripts.
- **Cadence**:
  - **Every PR touching `backend/taste/`, `moment_detector.py`, `retention.py`, or `postcheck.py`**: deterministic `pytest` invariants ($0) + rerank eval if prompts/weights changed (~$0.04).
  - **Nightly**: roll up `clip_feedback_events`, `remake_clip`, `scheduled_posts`, and `socials_router.py` analytics into `clip_outcomes`; refresh `rag_store` and `CreatorPreferenceModel`; run end-to-end eval and store metrics per `prompt_version`.
  - **Weekly**: audit worst errors and `is_experiment` picks; append newly verified clips to a new golden version (`golden_taste_v{k+1}`) while keeping `v1` frozen for historical trendlines.

---

## 7. Phased Build Plan

- **Week 1 (existing schema, immediate impact)**:
  1. Remove the dead V2 prompt at `youtube_router.py:725-750` and extend `build_selection_prompt_v3` to accept `taste_profile`, `CreatorPreferenceModel` avoid-reasons, and `rag_context`.
  2. Split selection vs. render reasons in `refresh_derived_feedback` (`backend/feedback/service.py:296-339`) and record `prompt_version`/`rubric_ver` in `ClipFeedbackEventModel.clip_features`.
  3. Ship `eval/run_taste_eval.py` with `NDCG@3`, Pairwise Accuracy, Top-1 Agreement, and quote/boundary checks over 20–30 transcripts from `scripts/clip_bench.py`.
- **Weeks 2–3 (new tables + implicit signals)**:
  1. Migrate `clip_selection_runs`, `clip_candidates`, and `clip_outcomes`; persist all prefiltered and rejected candidates in `_run_moment_pipeline`.
  2. Emit implicit events from `remake_clip` (`editor_router.py`), `schedule_post` (`socials_router.py`), and `get_analytics` (`fetch_youtube_analytics` / `fetch_instagram_analytics`), calling `rag_store.process_clip_snapshot`.
- **Weeks 4+ (human labeling + CI gates)**:
  1. Label 10–15 transcripts per active creator via `scripts/clip_bench.py`'s blind-review CSV to freeze `golden_taste_v1`.
  2. Enforce CI regression gates, nightly eval tracking, and hierarchical shrinkage reranking once $\ge 500$ labeled pairs accumulate.

---

## 8. Honest Limitations

- **Small-sample bias**: new creators have 1–5 videos; tuning prompts on 2–3 dislikes overfits to one video's topic or mood.
- **Feedback sparsity**: most users download or bounce without clicking `like`/`dislike`, and external retention data only exists for OAuth-connected creators (`socials_router.py`). Engagement proxies (`download`, `edit`) are noisy substitutes for viewer retention.
- **Position bias**: creators disproportionately download clip #1 (`rank_position=1`), and LLMs favor early/late candidate indices `[1..12]`. Offline eval must permute candidate order across seeds and track position-adjusted acceptance.
- **Evidence bar**: until the frozen golden set shows statistically significant lift (paired bootstrap CI excluding zero over $\ge 50$ discordant pairs without leakage), "the system learns the creator's taste and gets better" remains a hypothesis, not a proven fact.
