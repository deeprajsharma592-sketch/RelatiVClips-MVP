# Deepraj's agent · backend, direction and integration

Read [the plan](README.md) and AGENTS.md. Begin with wave 0 and hand off each tested revision. Preserve other writers' work. No deployment.

**Own** schemas/, backend/, Python QC, shared fixtures, integration CI, API docs and AGENTS.md. Own edit_render.py and the call to the renderer. Siddharth owns renderer internals, catalog generation and frontend.

1. **D0** Inspect status, identify missing baseline dependencies and coordinate the shared SHA. Trace edit_router, edit_payload, edit_profiles, graphics_catalog, edit_taste and schemas/edit.py. Reconcile API docs with actual routes. Send the first playable document and expected frames immediately, then the remaining fixture groups.
2. **D1** Implement compatible validation, deterministic hashing, cut mapping, sidecar ingestion, revision and correction persistence. Reuse taste storage. Apply idempotent database patches only where needed. Verify ownership and V1 compatibility.
3. **D2** Wire the real Edit path using deepseek-v4.1-flash-1214. Extract story beats first, then choose among feasible graphics. Allow plain footage. Validate evidence, units, negation, word anchors, assets, mouth clearance and whole-span matte coverage. Repair one invalid decision locally, then simplify. Share transcription and proxies across auditions. Cancel stale previews.
4. **D3** Translate conversational requests into scoped operations. Protect locks and unrelated scene hashes. Reject invalid targets. Persist undo, deduplicate retries and record corrections without raw transcript text or signed URLs in analytics.
5. **D4** Add owner-scoped preferences, reference-derived style parameters and sound cues from approved events. Verify GLM 5.4 provider ID and request fields before use. Mock responses first. Pro currently uses an Anthropic adapter. Changing its model string alone is insufficient. Keep Claude and automatic paid fallback out of this trial.
6. **D5** Inspect Siddharth's actual exports and measurements against the rubric. Run blinded trials only with authorized data and budget. Own integration, regression checks, rollback and release recommendation.

Start with Python 3.12 from the repository root. Add new contract and QC suites.

```bash
backend/.venv/bin/python -m pytest -q backend/tests/test_edit_workspace.py backend/tests/test_edit_taste.py backend/tests/test_edit_taste_api.py backend/tests/test_graphics_catalog.py backend/tests/test_production_director.py
```

Return SHA, changed paths, tests, risks and precise handoff to Siddharth.
