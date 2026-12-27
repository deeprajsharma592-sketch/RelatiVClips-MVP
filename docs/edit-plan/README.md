# RelatiV Edit delivery plan

Read [the charter](../EDIT-PIVOT.md), [motion study](../RELATIV-EDIT-MOTION-STUDY.md), [Edit API](../EDIT_API.md) and [QC rubric](../edit-qc/RUBRIC.md). Keep Edit upload-first and separate from Clips. Preserve beta access controls. Use Project, Cut, Scene and Look.

## First handoff

At planning time HEAD was 450dcec0. The workspace, Go profile, graphics catalog, taste service and tests include untracked work. A fresh checkout may lack them. Twelve overlays and six backdrops are registered. Verify actual playback before counting them as shipped.

1. Deepraj identifies current writers and coordinates a reviewed Edit-only baseline including these briefs, dependencies, generated catalog and tests. Exclude unrelated billing and Clips changes, credentials, media and runtime data. Never stage the whole checkout. Verify a clean checkout and share the exact SHA via the approved private repository workflow. Avoid pushing main for coordination.
2. Use separate clean branches edit/director and edit/studio from that SHA. Until available, inspect only. Deepraj inventories schemas and endpoints while Siddharth maps preview and export paths. Avoid concurrent edits in the dirty checkout.
3. Deepraj publishes one playable document first. Siddharth builds against local fixtures while backend work proceeds. Owners change interfaces additively with fixtures first. Each handoff includes SHA, fixture version, test results, sample locations outside Git, limitations and next dependency.

## Parallel milestones

Estimated working days after baseline handoff. Re-estimate after the first export. Each row ends with a working demo.

| Wave | [Deepraj](DEEPRAJ.md) | [Siddharth](SIDDHARTH.md) | Exit test |
|---|---|---|---|
| 0 · 0.5–1 day | Publish API and schema fixtures, expected frames and CI versions | Verify clean builds and typed Player input | Both read the same document |
| 1 · 2–3 days | V2 validation, cut mapping, render bridge, revision storage and correction events | List, stat and behind-person word in Player and export, measured bounds and safe zones | 12-second fixture exports and passes independent QC. V1 still renders |
| 2 · 2–3 days | Transcript beats, DeepSeek direction, placement, matte gate and cached previews | Upload, progress, synchronized Original/Quiet/Illustrated comparison and Look selection | One consented local recording reaches editable draft and export. Failure still gives usable A-roll |
| 3 · 3–4 days | Scoped patches, undo, locks, ownership and range invalidation | Transcript editing, graphic controls, word timing and scoped chat | Edit only the second example, reload and undo. Locked neighbors unchanged |
| 4 · 3–5 days | Evidence and asset rules, preferences, cue sheets, reference analysis and GLM trial | Comparison, stepped graph, magnifier, sound mix, brand kit, timeline and export review | Reuse a Look on a second upload without copying content or inventing figures |
| 5 · 2–3 days plus sessions | Audit exports, evaluate models, cost, recovery and regressions | Audit director decisions, accessibility, mobile UX and creator sessions | Five creators attempt upload through export. Deepraj reviews release evidence |

First milestone ends at wave 2. Use Remotion for shared preview and export. Defer additional engines, 3D and a large preset library until creators validate the core flow. Next expand the same Look system into Minimal, Cinematic, Explainer, Podcast, Editorial, Tech and Custom. Require tests for each before exposure.

## Contract and acceptance fixtures

Deepraj owns proposed tests/fixtures/relativ-edit/. Map these semantics to existing schemas before adding fields. No new route is implied.

- Stable project, revision, scene and word IDs. Preserve source timestamps. Map through cuts once to half-open output frame intervals with explicit fps and canvas. Include asset ownership, Look version, graphic class and ID, reveal anchors, locks, face/mouth tracks, matte intervals and fallback reasons.
- Model proposes intent, evidence and allowed choices. Python compiles. Preview and export consume identical approved data, fonts, assets and animation seed. Scope caches by owner, document hash, renderer and asset versions.
- A patch identifies base revision, unique operation and target IDs. Reject stale writes, show refresh, deduplicate retries, require explicit unlock and preserve undo history. Avoid duplicate charges.
- Renderer supplies a sidecar tied to document hash with canvas, exact frame count, per-frame measured caption and graphic bounds, face/mouth geometry, matte boundaries and fallback reasons. Python verifies coverage. Missing evidence blocks approval.

| Fixture | Required result |
|---|---|
| 12 s at 30 fps | 360 frames. Face 0–59, list reveals at 60, 100 and 150, proof 180–269, face 270–359. Missing proof returns to speaker |
| Repeated verb, deleted middle phrase and fractional fps | Correct occurrence drives motion. No orphan reveals or drift |
| Accepted matte, partial coverage, moving hand and two faces | Behind-person graphic only with full accepted coverage. Unsafe scenes simplify |
| Hindi-English, long names, 9:16 and 16:9 | No missing glyphs, covered mouths or clipped text throughout motion |
| Missing data, foreign asset and unsupported chart | No fabricated numbers or unauthorized media |
| Conflict, retry, cancel and foreign project | No lost updates, duplicate charges or cross-owner access |
| Malformed JSON, timeout and absent sidecar | One bounded repair or deterministic draft. Unverified export blocked |

## Review and launch

Merge fixtures first, then producer and consumer against that revision. Deepraj integrates on a clean branch. Each agent reviews the other's evidence. Builders never certify their own renders. Run focused tests then repository quality gates. Verify earlier Edit and Clips flows, beta denial, job recovery and credit accounting. No paid operations or production changes during development.

Use 24 consented passages split evenly across teaching, interviews, demos and personal stories. Randomize captions-only, DeepSeek and GLM outputs under identical conditions when authorized. Record blind preference, time to playable comparison, time to approved export, corrections per minute, graphics retained, timeout rate and cost per approved minute. Report counts and medians. Avoid declaring a winner from inconclusive results.

Proposed beta gate requires every charter hard check, zero invented claims, lost locks or ownership failures and at least four of five creators exporting unaided. Repeat failed cases after fixes. Keep pricing and deployment separate decisions. On regression disable new generation for the affected version, drain active jobs and preserve existing drafts, readers and previous renderer. Update AGENTS.md and runbooks with implementation changes.
