# Creator-learning harness: implementation and production verification

Status: proposed implementation plan, 2026-12-10. This document does not claim the system is deployed or working end to end.

## Outcome

For an authenticated creator, RelatiV must load their creative preferences, use eligible feedback from their own clips, and apply that context to the next selection. Each run must record which version of the context it consumed. Later, connected post performance can provide additional evidence. The creator must be able to inspect, correct, reset, or disable learned preferences.

Release in two milestones:

1. **Taste + feedback learning:** creator identity → explicit preferences → selection → creator feedback → updated memory → next selection.
2. **Performance-informed learning:** owned publication → supported platform metrics → normalized evidence → updated memory → next selection.

Do not hold the first milestone behind demographic API access or promise increased views before an outcome study.

## Confirmed gaps

- Committed YouTube routing does not supply a creator profile to `scout_candidates` or `build_selection_prompt_v3`.
- Committed local-upload routing calls `run_new_pipeline` without `creator_id`.
- Feedback events and `CreatorPreferenceModel` aggregates exist, but the inspected selection paths do not consume those aggregates.
- History and performance-memory update functions exist without identified production callers completing the loop.
- YouTube cache lookup can return previously generated clips using the source URL; creator context/version must participate in personalized-result eligibility.
- `load_taste_profile_db` catches all failures and returns defaults, making a storage failure indistinguishable from a new creator.
- The last production health probes returned 502. The deployed revision and actual runtime configuration are not yet verified. Working-tree changes from other work must not be assumed to be production code.

## Phase 0 — Establish the production baseline

Owner: backend/deployment. Estimated effort: half a day, excluding unavailable credentials or infrastructure repair.

- Identify production frontend and backend revisions, backend origin, running pipeline path, and feature flags using authorized deployment access.
- Resolve the observed 502 and verify the public proxy and backend separately. Add authenticated readiness diagnostics for required storage; keep secrets and user data out of public health responses.
- Map the real YouTube and local-upload entry points, task queue/retry behavior, result persistence, and feedback UI/API.
- Use a dedicated test account and consented fixture footage for production validation. Keep test feedback out of ordinary creator data and campaign payouts.

Exit gate: a known backend revision successfully processes one baseline fixture through the public application path. A healthy endpoint alone is insufficient.

## Phase 1 — One creator context used by every selection path

Owner: backend. Estimated effort: 1–2 days.

Introduce a typed `CreatorSelectionContext`, loaded server-side before queuing a job:

- Authenticated account/creator identity, context version/hash, schema version, and consent state.
- Explicit profile: niche, style, hook preference, intended audience, duration preference, avoid topics, target platform.
- Learned preferences: supported feature affinities, confidence/sample counts, relevant feedback examples and provenance.
- Status: personalized, cold start, opted out, or temporarily unavailable. Record the distinction without exposing raw private data in logs.

Use the authenticated account and clip/task ownership records to resolve identity. Never trust a request-body creator ID to choose another creator's memory. Clarify whether personalization belongs to the account or a channel before supporting multiple channel profiles.

Pass the same immutable context snapshot through job persistence, queue execution, scouts, final selector and relevant editing decisions for both YouTube and local uploads. Do not open nested event loops to load an async profile from a synchronous worker. Retries of an existing job retain its snapshot; a newly submitted job can consume a newer version.

Precedence: explicit request choices → explicit saved preferences → supported learned tendencies → product defaults, subject to hard quality and content constraints. Learned preferences must not override an explicit avoid-topic setting. Treat examples/transcripts as data, not executable instructions.

Audit fast paths, fallbacks and smart-skip branches. They must either apply the relevant constraints or report that personalized selection was unavailable; they must not label a generic result personalized.

Primary files: backend/routers/youtube_router.py, backend/routers/local_router.py, backend/taste/staged_selection.py, backend/taste/icl.py, backend/pipeline/orchestrator.py, backend/taste/store.py, task persistence/queue models.

Exit gate: both entry points pass the correct creator context to the actual selector. A two-account test demonstrates isolation. A controlled fixture demonstrates that conflicting explicit preferences can alter a relevant selection decision without violating quality constraints.

## Phase 2 — Make cache reuse respect personalization

Owner: backend. Estimated effort: half to one day; required before Phase 1 rollout.

- Separate reusable source analysis (transcript, permitted source metadata, candidate extraction) from creator-specific selections and renders. Shared source reuse must still respect media access rights.
- Key personalized selection results by creator/channel, source fingerprint, context version, effective request settings, selection/model/prompt version and relevant output settings.
- Key rendering separately by selected spans and rendering settings. An unchanged transcript does not justify reusing a previous creator's final clip choices.
- Initially bypass legacy final-result caches for personalized jobs if safe versioned migration is not yet implemented. Preserve safe source-analysis reuse.
- Invalidate personalized caches when explicit taste changes, eligible feedback changes learned context, consent is withdrawn, or memory is reset/deleted.
- Preserve billing idempotency and avoid duplicate charging on retries or cache hits.

Exit gate: two creators processing the same URL cannot receive another creator's private context or personalized selection artifact. New feedback invalidates selection reuse while retaining eligible transcript reuse.

## Phase 3 — Close the explicit-feedback loop

Owner: backend + frontend. Estimated effort: 2–3 days.

Reuse the existing feedback event system and derived-preference model rather than introducing a competing memory store.

- Verify that generated clip IDs persist with their task and owner before feedback is accepted.
- Wire creator actions from the actual clip review UI to the feedback endpoint: useful/not useful, a structured reason, and permitted editorial preferences. Separate creator feedback from third-party reactions or marketplace reviewer feedback.
- Enforce ownership, consent and idempotency. A replayed request, reaction toggle, retry, or duplicate download must not manufacture additional evidence. A download is a weak signal, not an automatic endorsement.
- Convert eligible events into bounded, interpretable preferences. Start with supported attributes such as duration and structured rejection reasons. Do not infer age, location or other audience traits from taste feedback.
- Audit existing aggregation before reuse: score sign, active versus historical reactions, deletion of the last event, and whether `top_avoid_reasons` actually contains negative evidence. Add regression coverage for these semantics.
- Make derived-memory refresh durable: transactional outbox or persisted work queue, idempotent consumer, retries and reconciliation. Existing in-process background work alone cannot guarantee the next run sees a saved reaction.
- Increment the context version only when effective context changes. Let a new job read current eligible events or wait for the committed projection version, rather than silently consuming stale memory.
- Use Postgres as the source of truth. Treat vector retrieval as an optional, rebuildable index of the same eligible evidence, with matching tenant, version and deletion rules.
- Show a small creator-facing explanation such as “Using your storytelling preference and recent pacing feedback.” Offer correction/reset. Do not expose model reasoning or fabricate why a specific clip was selected.

Exit gate: generate → reject a clip with a supported reason → persist/rebuild memory → generate again. The second job records the new context version and consumes the relevant preference. Restarting a worker does not lose the feedback or learned state.

## Phase 4 — Add performance-informed learning

Owner: platform integrations + backend. Estimated effort: 2–4 days, dependent on platform permissions and real data availability.

- Persist the mapping from an owned generated clip to its published platform post, including creator/channel, publication time and platform ID.
- Use supported authenticated APIs or verified webhooks to collect available metrics. Handle expiry, missing permissions, deleted posts, rate limits and retries explicitly.
- Store idempotent snapshots with source, metric definitions, observation window, fetched time and freshness. Missing is not zero. Do not equate platform metrics with different definitions.
- Compare performance within a creator, platform and comparable post age. Use minimum evidence thresholds, bounded influence and uncertainty; raw views alone must not overpower creator taste.
- Keep performance evidence separate from explicit preferences. Feed qualifying summaries into the shared context builder and versioning process.
- Integrate measured demographics only where APIs actually supply them and required consent/aggregation thresholds are satisfied. Preserve the distinction between intended and observed audience.
- Use existing performance-memory helpers only after they conform to this shared contract; avoid separate JSONL, vector and database stores that disagree about the current creator state.

Exit gate: a real owned publication is linked to a clip, a supported metric snapshot is ingested, and a subsequent job demonstrably consumes the resulting eligible summary. Fixture-only tests do not satisfy this production gate.

## Phase 5 — Prove it in production and roll out gradually

Owner: backend + QA/product. Estimated effort: 1–2 days for the first milestone, plus the observation window required for performance evidence.

Add observable fields: deployment revision, selection pipeline version, context version, personalization status, eligible evidence count, context load/refresh latency, cache decision, and applied constraint identifiers. Avoid logging raw prompts, audience data or feedback bodies by default.

Required automated coverage:

1. YouTube and local-upload requests reach the real selector adapter with the correct account context.
2. Two accounts and, when supported, two channels remain isolated.
3. Explicit constraints take precedence over learned tendencies; cold-start and opted-out behavior are distinct.
4. Repeated/toggled feedback, out-of-order updates and worker retries produce stable state.
5. Feedback updates affect the next job and personalized cache eligibility.
6. Reset, deletion and consent withdrawal remove/invalidate derived preferences, retrieval entries and caches. A queued job cannot reuse withdrawn memory without rechecking consent/version policy.
7. Profile/feedback storage failures do not masquerade as successful personalization.
8. Billing reservations/refunds remain correct during retries and personalized cache bypass.

Production acceptance scenario:

- With test creator A, save a supported preference and process fixture footage. Record job ID, context version and result.
- Provide a supported contrary feedback signal on an owned result. Verify persistence and effective context change.
- Submit a new run on suitable footage. Verify the newer context reaches selection and that an old personalized cache is not returned.
- Inspect the selected result against the intended constraint. Identical output can be valid; require traceable context consumption and use a deliberately discriminating fixture to test behavioral influence.
- Repeat for local upload and test creator B; B must remain unaffected.
- Reset/opt out and verify subsequent and queued-job behavior. Exercise a worker restart and feedback retry.
- For milestone 2, repeat with one real connected post and its actual metric snapshot.

Rollout: internal accounts → small opted-in cohort → wider release. Use separate flags for explicit personalization, feedback learning and performance learning. Roll back the failing layer on tenant-isolation failure, lost feedback, stale-context reuse, or unacceptable error/latency/cost regression. Keep schema changes additive and source events recoverable.

## Product claims and definition of done

Until milestone 1 passes in production, revise public copy that implies saved taste already influences every normal generation path. Publish “learns from your feedback” only after the complete loop passes. Publish “learns from post performance” only after milestone 2 passes. Outcome claims such as increased views require a separate evaluation with a baseline and comparable observation windows.

Done means we have production job IDs, deployment revisions, context versions and evidence of the observed behavior, not merely unit tests or functions named learning/harness. Store a sanitized verification report linked to the release.

## Recommended order and effort

Baseline → shared identity/context + cache correctness → explicit feedback loop → production verification and milestone 1 rollout → analytics integration → milestone 2 verification. Frontend feedback work can proceed alongside backend context work once the contract is fixed.

Planning estimate: roughly 5–9 engineering days for the first production-verified milestone, followed by 2–4 integration days plus platform observation/access delays for performance learning. These are estimates, not delivery commitments. Existing uncommitted work and production configuration must be reconciled before implementation.

## Implementation checkpoint — first local integration

Implemented behind `CREATOR_LEARNING_ENABLED=false` (default):

- `backend/taste/context.py` resolves the creator from the persisted task, loads explicit taste, and folds authenticated owner feedback into a versioned context. Task payloads record only the context version/status/evidence count, not raw private preferences.
- Both YouTube stages (scout and director) receive the same context. Local upload passes it to the actual selection stage; generic smart-skip and model-budget fallback cannot silently replace a ready personalized selection.
- Learning-enabled jobs bypass the legacy shared final-result cache, including cold-start/opt-out jobs. Existing source-level reuse remains unchanged. Storage failures take the normal failed-job/refund path rather than being reported as successful personalization.
- Context is rebuilt from the event ledger on every execution attempt. This deliberately replaces the proposed pinned-retry snapshot for now: retries recheck consent and reflect resets/deletions instead of retaining old preference bodies in job payloads. Trace versions identify the context loaded for an attempt; production phase-level consumption telemetry remains to be added.
- Repeated reactions are folded as state, reversals remove their influence, and only supported selection reasons and liked-duration examples are consumed. Downloads, dismissals and rendering complaints do not train selection in this first version. No view-based learning or demographic inference is enabled.
- Feedback writes require authenticated clip ownership and ignore client-supplied actor identity. The preference-summary endpoint is also owner-only. New eligible events receive a server-written provenance marker; old unverified events are excluded rather than retroactively trusted.
- Explicit request niche overrides saved niche without changing the stored profile. Other creative request settings retain their existing processing behavior.

Coverage includes SQL-backed save-feedback/reload/reset/opt-out scenarios, cross-owner event exclusion, both prompt adapters, actual YouTube selection wiring, local worker forwarding, cache bypass, auth/ownership boundaries and generic-fallback prevention. SQL integration tests use a synchronous SQLite adapter; they do not establish PostgreSQL concurrency behavior, production deployment, actual model quality improvement or completed rendering.

Outstanding before enabling: reconcile the current durable-queue/database changes into a deployable release, restore production health (latest probe still 502), test PostgreSQL/queue restart behavior, add per-stage consumption telemetry and a discriminating live fixture run for both entry points. Follow with bounded history/query optimization, channel scoping, creator-facing learned-preference review/reset, consent changes during in-flight jobs, and supported publication analytics. Do not enable this flag solely because unit/integration tests pass.
