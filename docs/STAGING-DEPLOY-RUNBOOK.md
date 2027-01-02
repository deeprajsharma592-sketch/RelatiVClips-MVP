# RelatiV Edit — Isolated Staging Deployment Runbook (Step 10 / Phase 7.4)

> **Guardrail:** Preparation & verification runbook ONLY. Do **not** deploy to production, modify live Cloudflare tunnels, or enable public creator access without explicit founder approval.

---

## 1. Infrastructure Topology & Responsibility Split

| Component | Host / Service | Responsibility | Isolation from RelatiV Clips |
|---|---|---|---|
| **Frontend Editor** | Vercel Preview / Staging (`feat/reels-first-cut`) | `/edit/talking-head`, `/api/proxy/*`, Supabase SSR auth | Separate route `/edit/talking-head`; Clips (`/dashboard`) untouched |
| **API & Job Coordinator** | Azure staging container (`relativ-backend:<staging-tag>`) | `/api/v1/edit/unified/*`, HTTP `202` durable jobs, owner-isolated store | Mounted independently; gated by `is_edit_beta_user()` |
| **Auth & Preferences** | Supabase Auth + PostgreSQL / isolated store | Verified JWTs (`/auth/v1/user`), confirmed email + cohort check | Reuses existing Supabase Auth; zero bypasses |
| **Local Visual & Speech Inference** | LOQ homelab (`100.65.5.57`) | `faster-whisper` / `whisper-cli`, `qwen3-vl:4b` (structured raw generation, `keep_alive=10m`), LOQ image gen | Serialized via `.relativ-spare-gpu.lock` (`concurrency=1` on 8 GB VRAM) |
| **Creative Direction LLM** | JarvisLabs (`deepseek-v4.1-flash-1214`) | Story-first planning & localized conversational revisions | Strict `allow_offline_fixture=False`; no silent paid escalation |
| **Storage & Exports** | Cloudflare R2 / owner-isolated store | Uploaded raw takes, versioned cut-masters, approved MP4s | Signed/authenticated downloads only; never expose filesystem paths |

---

## 2. Feature Flags & Access Controls (Fail-Closed Defaults)

Keep these flags strictly scoped in staging and initial internal beta so any instability can be disabled instantly without affecting RelatiV Clips:

| Env Var | Staging Default | Purpose |
|---|---|---|
| `EDIT_PUBLIC_LAUNCH` | `0` | Locks `/edit/talking-head` strictly to confirmed founder/cohort emails |
| `EDIT_ALLOWED_EMAILS` | *(empty or 5 pilot emails only)* | Adds invited pilot cohort alongside founders (`playgroundAccess`) |
| `UNIFIED_VLM_ENABLED` | `1` (LOQ connected) / `0` (CPU-only staging) | Set to 0 to skip Qwen on both creation and take restoration. Restoring still removes obsolete observations and reports missing coverage. |
| `SEMANTIC_VLM_KEEP_ALIVE` | `10m` | Keeps `qwen3-vl:4b` resident on LOQ between back-to-back clips |
| `SEMANTIC_VLM_NUM_PREDICT` | `220` | First attempt. One invalid or truncated answer can retry with 1536 tokens within the 80s frame and 170s inference deadlines. |
| `SEMANTIC_VLM_LOCK_WAIT_TIMEOUT_SEC` | `15` | Maximum queue wait per attempt in seconds, subject to the remaining frame and analysis budgets. |
| `SEMANTIC_VLM_TOTAL_DEADLINE_SEC` | `170` | Analysis budget in seconds across extraction, contention, inference and retry. Keep this below the proxy deadline. |
| `RELATIV_GPU_LOCK_FILE` | `~/.relativ-spare-gpu.lock` | Serializes Whisper, Qwen VLM, and image gen on LOQ |

---

## 3. Pre-Deploy Staging Sequence (Zero Production Impact)

1. **Verify clean branch & full CI gate:**
   ```bash
   cd frontend-next && npx tsc --noEmit && npx eslint src/app/edit/talking-head src/lib/unified-* "src/app/api/proxy/[...path]" && npx vitest run
   backend/.venv/bin/python -m pytest backend/tests/test_unified*.py backend/tests/test_creative_story_director.py backend/tests/test_take_edit.py backend/tests/test_visual_director.py -q
   ```
2. **Deploy isolated Vercel Preview** from `feat/reels-first-cut` pointing `BACKEND_BASE_URL` strictly to the staging API origin (never `api.relativclips.com`).
3. **Verify fail-closed unauthenticated gates:**
   - Signed-out `GET /edit/talking-head` renders `<EditComingSoon />`.
   - Signed-out `GET /api/proxy/api/v1/edit/unified/status` returns `401`.
   - Non-cohort confirmed user returns `403` on `/api/v1/edit/unified/*`.
4. **Run repeatable authenticated live-AI Playwright E2E:**
   ```bash
   BASE_URL=https://<staging-preview-url> node scripts/e2e-talking-head-live.mjs --save-auth
   BASE_URL=https://<staging-preview-url> node scripts/e2e-talking-head-live.mjs /path/to/take1.mp4 /path/to/take2.mp4 /path/to/take3.mp4
   ```
5. **Run automated browser-vs-export visual parity check:**
   ```bash
   python scripts/check-preview-export-parity.py <2x6-parity-sheet.jpg> --cols 6
   ```
6. **Verify failure & concurrency resilience:**
   - Refresh browser mid-job (`POST /jobs` -> HTTP `202`) and confirm `sessionStorage` + `GET /jobs/{job_id}` resume cleanly.
   - Double-click *Just edit it* and *Export approved video* and confirm `reused_existing_job: true` / `reused_existing_export: true` (zero duplicate spend).
   - Test two simultaneous authenticated users to verify strict cross-user `404` isolation on sessions, media, jobs, and preferences.
7. **Rollback:** Set `EDIT_PUBLIC_LAUNCH=0` and clear `EDIT_ALLOWED_EMAILS` (instant cut-off with zero impact on RelatiV Clips).

## January 2 recovery checks

Use a private persistent POSIX volume for UNIFIED_EDIT_STORE_DIR. All replicas must share working advisory locks and atomic rename semantics. Job inputs live beside the owner-scoped records. A process exit releases the execution lock. Startup checks active database principals and beta access before replay. Authenticated polling and duplicate submissions also resume abandoned jobs. Never replay a planning call with unknown provider outcome automatically. Check the provider ledger first. This worker does not support independent ephemeral API disks.

Validate with the unified job tests, a process restart while rendering, and a stale approval attempt. Keep the previous image and the same persistent volume for rollback. Drain jobs before switching images. Preserve records and private media for reconciliation.

## January 2 isolated integration evidence

The tested candidate combines main at `7a3d7ec8` with the Talking Head files from `220337bf`. The branches have 35 merge conflicts. The candidate preserves main's invite checks, recording handoff, Clips proxy validation and dashboard. It adds the unified API router, editor entry, and extended mutation deadlines. Reproduce only in a clean disposable worktree on this exact base. The patch has zero context and is specific to this revision.

```bash
root=$(git rev-parse --show-toplevel)
candidate=$(mktemp -d)
git worktree add --detach "$candidate" 7a3d7ec8
cd "$candidate"
git restore --source=220337bf --staged --worktree --pathspec-from-file="$root/docs/unified-main-7a3d7ec8.paths"
git apply --index --unidiff-zero "$root/docs/unified-main-7a3d7ec8.patch"
test "$(git write-tree)" = e4e4b8f75f5c02fc3513db4e3bb0f435f5c9e850
```

The combined tree passed 92 focused backend tests, 666 frontend tests, TypeScript, scoped ESLint and Next production build. Two existing tests have trailing blank lines in the combined diff. A loopback Next build and isolated FastAPI router with SQLite showed the signed-out invite screen and four concurrent 401 responses through the proxy. No cloud deployment was performed.

### Acceptance evidence and remaining gates

- Qwen on LOQ sampled Distribution at 0.60, 9.01 and 17.42 seconds. With the model resident and an empty observation cache, all three answers validated in 7.525 seconds, using 86, 80 and 86 generated tokens. Warm reuse took 0.001 seconds. Switching the middle source to take 3 returned a new observation in 2.424 seconds. Forced timeout and unreachable endpoint both returned unavailable. Another run took 79.269 seconds with lock contention. A longer experimental prompt exhausted both budgets on all frames. Keep the short prompt. Object accuracy remains open. The coffee can was described as a glass container in a separate probe.
- Both Flash releases appeared in the live catalogue. Gateway tests simulated success, 503 failover, both down, rejected input, authorization, quota and billing. Live inference failover during an outage remains unverified.
- Local tests abruptly exited separate processes after saving a session and rendering a real MP4 before job acknowledgement. Recovery reused both artifacts. Planning used a test response. No claim of exactly-once provider charging is possible for a lost acknowledgement. An ambiguous planner interruption is held for reconciliation.
- The live Playwright runner requires a private authorized test account, an empty VLM cache, two or more raw takes with a rejected alternate, and a multi-scene result. It writes caption_y 0.76 to that test account. Run from the feature checkout against the isolated candidate. The verifier needs FFmpeg, ffprobe, NumPy and Pillow. A control using matching decoded frames and simulated audio samples passed. A later loopback run on January 2 passed the complete browser flow with a confirmed local Supabase test user and six raw takes. Local Whisper transcribed all six without cache. Live Qwen3-VL 4B returned three uncached observations. DeepSeek Flash 1214 planned and revised the second scene while the first stayed locked. Restoring a take then undoing restored the source map, scenes and vision. After explicit approval Chrome downloaded an 18.033s MP4 with matching track durations. New edit cleared media and retained the saved caption position. Structural correlations were 0.988, 0.952 and 0.981 at 2.7, 9.0 and 15.3 seconds. The 335 playback samples passed the sustained-gap check. Scrubbing was checked visually. This does not establish sample-level sync or uninterrupted audio during a seek. Use PLAYWRIGHT_CHANNEL=chrome for installed Chrome. Keep the private capture directory outside Git.
- Before rollout, use an isolated backend and private media volume with two authenticated test owners, confirm cross-owner denial during concurrent renders, repeat the signed-in run, and test rollback by draining the candidate and restoring the previous isolated images. Check pending jobs and approved hashes before resuming. Keep production unchanged. The fresh multilingual benchmark, human scoring and pilot remain separate gates.

### Diagnosing Qwen contention

Compare `perf_telemetry.lock_wait_ms_total` with `inference_ms_total`. The latter measures the HTTP request including Ollama startup and response transfer. An SSH bridge that also waits for a remote lock will include that wait in HTTP time. Benchmark directly on LOQ to separate the two. Check `load_ms_total` and the Ollama resident list before calling a run a cold start. Cached hits report zero current inference and lock time. Check `degraded_reason` on partial, timed-out and unavailable runs, including after take restoration. Keep the shared lock across all workers. Rollback can reuse complete version 1.4 cache files.
