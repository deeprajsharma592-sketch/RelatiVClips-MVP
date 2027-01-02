# RelatiV Edit — Isolated Staging Deployment Runbook (Step 10 / Phase 7.4)

> **Guardrail:** Preparation & verification runbook ONLY. Do **not** deploy to production, modify live Cloudflare tunnels, or enable public creator access without explicit founder approval.

---

## 1. Infrastructure Topology & Responsibility Split

| Component | Host / Service | Responsibility | Isolation from RelatiV Clips |
|---|---|---|---|
| **Frontend Editor** | Private preview of `integration/talking-head-jan02` | `/edit/talking-head`, `/api/proxy/*`, Supabase SSR auth | Separate route `/edit/talking-head`; Clips (`/dashboard`) untouched |
| **API & Job Coordinator** | Azure staging container (`relativ-backend:<staging-tag>`) | `/api/v1/edit/unified/*`, HTTP `202` durable jobs, owner-isolated store | Mounted independently; gated by `is_edit_beta_user()` |
| **Auth & Preferences** | Supabase Auth + PostgreSQL / isolated store | Verified JWTs (`/auth/v1/user`), confirmed email + cohort check | Reuses existing Supabase Auth; zero bypasses |
| **Local Visual & Speech Inference** | LOQ homelab (`100.65.5.57`) | `faster-whisper` / `whisper-cli`, `qwen3-vl:4b` (structured raw generation, `keep_alive=10m`), LOQ image gen | Serialized via `.relativ-spare-gpu.lock` (`concurrency=1` on 8 GB VRAM) |
| **Creative Direction LLM** | JarvisLabs (`deepseek-v4.1-flash-1214`) | Story-first planning & localized conversational revisions | Strict `allow_offline_fixture=False`; no silent paid escalation |
| **Storage & Exports** | Private POSIX volume for jobs, uploads and exports | Uploaded raw takes, versioned cut-masters, approved MP4s | Signed/authenticated downloads only; never expose filesystem paths |

---

## 2. Feature Flags & Access Controls (Fail-Closed Defaults)

The integration page uses the two confirmed founder accounts from main. It ignores the feature branch's `EDIT_ALLOWED_EMAILS` and `EDIT_PUBLIC_LAUNCH` switches. A configured API test user can access the API and still see the invite screen. Keep this distinction when testing. Never turn off the beta gate to make the browser test pass.

| Setting | Private staging value | Effect |
|---|---|---|
| `EDIT_BETA_GATE` | `1` | Restricts the integrated API to administrators and allowlisted accounts. |
| `EDIT_BETA_EMAILS` | Explicit authorized test addresses | Replaces API defaults. An empty value still permits administrators. |
| `EDIT_PUBLIC_LAUNCH`, `EDIT_ALLOWED_EMAILS` | `0`, empty | Keep public access off on feature builds. These flags do not grant access to the integrated page. |
| `UNIFIED_VLM_ENABLED` | `1` (LOQ connected) / `0` (CPU-only staging) | Set to 0 to skip Qwen on both creation and take restoration. Restoring still removes obsolete observations and reports missing coverage. |
| `SEMANTIC_VLM_KEEP_ALIVE` | `10m` | Keeps `qwen3-vl:4b` resident on LOQ between back-to-back clips |
| `SEMANTIC_VLM_NUM_PREDICT` | `220` | First attempt. One invalid or truncated answer can retry with 1536 tokens within the 80s frame and 170s inference deadlines. |
| `SEMANTIC_VLM_LOCK_WAIT_TIMEOUT_SEC` | `15` | Maximum queue wait per attempt in seconds, subject to the remaining frame and analysis budgets. |
| `SEMANTIC_VLM_TOTAL_DEADLINE_SEC` | `170` | Analysis budget in seconds across extraction, contention, inference and retry. Keep this below the proxy deadline. |
| `RELATIV_GPU_LOCK_FILE` | `~/.relativ-spare-gpu.lock` | Serializes Whisper, Qwen VLM, and image gen on LOQ |

---

## 3. Pre-Deploy Staging Sequence (Zero Production Impact)

1. Use the reviewed integration revision below. From the repository root, with Python 3.12 and frontend dependencies installed, run

   ```bash
   backend/.venv/bin/python -m pytest backend/tests/test_unified*.py backend/tests/test_creative_story_director.py backend/tests/test_narrative_cut.py backend/tests/test_take_edit.py backend/tests/test_visual_director.py -q
   (cd frontend-next && npx tsc --noEmit && npx eslint src/app/edit/talking-head src/lib/unified-* "src/app/api/proxy/[...path]" && npx vitest run && npm run build)
   ```

2. Once a private preview and an isolated API host are authorized, pin both to the reviewed integration revision. Use a staging-only Supabase project and database, a private persistent volume at `UNIFIED_EDIT_STORE_DIR` and a staging-only `BACKEND_BASE_URL`. Verify the effective origins before uploading. Never use the production tunnel, database, bucket or credentials. Verify exclusive advisory locking across processes and atomic rename across the mounted store. Keep both API images available for rollback.
3. **Verify fail-closed unauthenticated gates:**
   - Signed-out `GET /edit/talking-head` renders `<EditComingSoon />`.
   - Signed-out `GET /api/proxy/api/v1/edit/unified/status` returns `401`.
   - Non-cohort confirmed user returns `403` on `/api/v1/edit/unified/*`.
4. From the feature checkout, run the Playwright harness against the private preview with an authorized founder session. The harness and frame verifier live on the feature branch. Use separate private auth state for each environment.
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
   - Test two simultaneous authenticated users. Cross-owner sessions, media, exports and jobs must return 404. Each owner should see only their own preferences.
7. To roll back, restrict preview ingress, stop new submissions and drain active jobs. Restore the previous staging API and frontend images against the same private volume. Verify both owners’ hashes, job counts, stale approval rejection and access denials before reopening ingress. If the old image cannot read the records, keep ingress closed and reconcile from a private snapshot. Changing feature flags alone does not revoke integrated access.

## January 2 recovery checks

Use a private persistent POSIX volume for UNIFIED_EDIT_STORE_DIR. All replicas must share working advisory locks and atomic rename semantics. Job inputs live beside the owner-scoped records. A process exit releases the execution lock. Startup checks active database principals and beta access before replay. Authenticated polling and duplicate submissions also resume abandoned jobs. Never replay a planning call with unknown provider outcome automatically. Check the provider ledger first. This worker does not support independent ephemeral API disks.

Validate with the unified job tests, a process restart while rendering, and a stale approval attempt. Keep the previous image and the same persistent volume for rollback. Drain jobs before switching images. Preserve records and private media for reconciliation.

## January 2 isolated integration evidence

The review branch `integration/talking-head-jan02` starts at main `7a3d7ec8`. The narrow integration `b9531ef7` preserves the main invite checks, Clips proxy validation, dashboard and recording handoff. The earlier full merge had 35 conflicts. The earlier zero-context patch is historical. Check out the branch directly and verify the reviewed revision `6c15c657` before testing.

- The integration passed 120 backend tests, 673 frontend tests, TypeScript, scoped lint and a production build. The feature branch passed 121 backend tests including a benchmark-only test, 600 frontend tests, TypeScript and scoped lint.
- A loopback production Next build and an isolated FastAPI router used two authenticated local Supabase users. Both users obtained owner-only downloads. The signed-out proxy rejected access with 401. Concurrent owner probes returned 404 for each other's sessions, media, exports and jobs. Changing an approved hash returned 409. Concurrent identical resubmissions reused each original export job. Saved caption preferences stayed separate.
- With no pending work, the isolated backend ran `c1a03e12` → `b9531ef7` → `c1a03e12` on the same private volume. Each pass preserved 34 completed jobs and both file hashes. After the audio changes the final preview at `6c15c657` also passed the backend rollback to `b9531ef7` and back in a separate store with 17 completed jobs and both corrected downloads. The frontend stayed on the candidate. This tests local process replacement. Cloud volume failover and a full signed-in integrated founder browser session remain open. No authorized cloud API origin, private preview or lock-capable staging mount was supplied.

### Automatic exports

Both jobs used the normal server planner, live `deepseek-v4.1-flash-1214`, local Whisper large-v3-turbo q5_0, Qwen3-VL 4B and FFmpeg. Each used explicit version and timeline approval. Times run from upload start through plan or export completion, excluding download. The two examples are excluded from the 19 fresh projects.

| Recording | Source and cache | Plan / total seconds | MP4 and browser checks |
|---|---|---|---|
| Distribution | 11 raw takes, 3 selected spans, no transcript or vision cache hits, vision 12.931s | 43.18 / 55.28 | 18.033s, 4 frames, 329 audio samples, 5 seeks |
| Paper Boat | 1 raw take, cached transcript and vision, fresh plan and export | 6.74 / 22.56 | 9.333s, 5 frames, 171 audio samples, 3 seeks |

Both 1080 × 1920 H.264/AAC files decoded with identical audio and video track durations within each file. All sampled frames passed the parity check. The browser showed no sustained gaps on the sampled playback and seek checks. This is not a sample-accurate audio alignment measurement. All 61 and 23 caption words respectively matched the cut transcripts after case and punctuation normalization. Distribution retains the spoken grammar. Paper Boat shows the can during the claim. The caption begins “75 mg” at 4.06s, absent at 3.8s and visible at 4.4s. An earlier uncached vision run took 16.826s. Two frames supported a can, and a conflicting third guess was withheld. Product names and amounts came from speech. The checks do not verify a product label or its real-world contents.

The two original export ledgers recorded zero incremental spend and commercial estimates of $0.012442 and $0.002861 respectively. The latter reflects cache hits. These figures exclude other experimental runs and unmeasured storage. They are not all-in operating costs.

The first Distribution export had equal track lengths but lost a leading audio offset on a phone recording. The same approved automatic timeline and source map were re-exported through the authenticated server in a separate store in 12.19s, with no new planner call. The updated cumulative commercial estimate for that session is $0.013876. In 38 speech windows of 450 ms each, normalized cross-correlation against the original audio, accounting for each stream start time, estimated a maximum absolute lag of 31 ms. The middle span median changed from 67 ms early to 8 ms late. The corresponding maximum for 20 Paper Boat samples was 25 ms. These estimates cover the sampled speech. They cannot measure physical speaker latency.

In local Chrome the audio device reported 304 ms output latency. Before the shared audio change a 1.3s seek-and-play probe crossing the first cut advanced only 0.62–0.72s. With the shared output the same probe advanced 1.32s. Mute and pause produced zero signal in the connected graph, and unmute and replay restored signal. Single-source playback passed three seeks. Other browsers and hardware remain untested.

### Direct LOQ measurements

The benchmark used the same semantic vision source as the branch, verified by file hash. It waited for natural model expiry and checked the Ollama resident list before sampling. No service was stopped or model forcibly unloaded. Each inference run used a new observation directory except the explicit reuse check.

| Run | Valid frames | Wall time | Lock wait | HTTP time including load | Ollama load | Generated tokens |
|---|---:|---:|---:|---:|---:|---|
| Model absent, empty cache | 3/3 | 12.384s | 0 ms | 11823 ms | 2194 ms | 86, 80, 86 |
| Model resident, empty cache | 3/3 | 7.073s | 0 ms | 6528 ms | 4 ms | 87, 77, 86 |
| Reuse previous observations | 3/3 | 0.001s | 0 ms | 0 ms | 0 ms | none |
| Concurrent request B | 1/1 | 2.162s | 0 ms | 1961 ms | 1 ms | 77 |
| Concurrent request A | 1/1 | 4.150s | 1958 ms | 1988 ms | 1 ms | 77 |

No retries, degraded responses or timeouts occurred. The two simultaneous one-frame requests shared the GPU lock. These single observations do not establish tail latency or sustained capacity.

### Changes and rollback

Revert the corresponding commit on the target branch. Remove dependent changes first. Keep the old approved artifacts and job records available. No schema change is required.

| Feature | Integration | Verification and rollback scope |
|---|---|---|
| `e3d4f1fb` | `69c38b80` | 23 API, timing and contention checks. Reverting restores the risk of Qwen calls while disabled. |
| `67f55af1` | `c489c07c` | 28 director, parity and edit checks. Grouped measurement timing extends verbatim alignment. |
| `6685637d` | `05b5620b` | 29 checks. Adjacent lead cleanup preserves spoken repetitions. |
| `633531f8` | `c1a03e12` | 31 checks. Revert rolling window handling first if undoing the caption series. |
| `07f90ddc` | `fea243d3` | Delayed MOV input and real speech checks. Reverting changes the intermediate cache prefix and leaves downloads intact. |
| `49fc0794` | `6c15c657` | Browser and Vitest checks. Revert independently to restore native per-video output. |
| `9cc24853`, `e76830c5`, `6e4b8bcf` | Feature only | Benchmark ledger test and empty 71-column benchmark and 52-column pilot sheets. Revert the pilot document before the benchmark plan. |

### Acceptance evidence and remaining gates

- Qwen on LOQ sampled Distribution at 0.60, 9.01 and 17.42 seconds. With the model resident and an empty observation cache, all three answers validated in 7.525 seconds, using 86, 80 and 86 generated tokens. Warm reuse took 0.001 seconds. Switching the middle source to take 3 returned a new observation in 2.424 seconds. Forced timeout and unreachable endpoint both returned unavailable. Another run took 79.269 seconds with lock contention. A longer experimental prompt exhausted both budgets on all frames. Keep the short prompt. An earlier probe misidentified the coffee can as glass. See the later automatic export checks above. Recognition on unseen products remains open.
- Both Flash releases appeared in the live catalogue. Gateway tests simulated success, 503 failover, both down, rejected input, authorization, quota and billing. Live inference failover during an outage remains unverified.
- Local tests abruptly exited separate processes after saving a session and rendering a real MP4 before job acknowledgement. Recovery reused both artifacts. Planning used a test response. No claim of exactly-once provider charging is possible for a lost acknowledgement. An ambiguous planner interruption is held for reconciliation.
- The live Playwright runner requires a private authorized test account, an empty VLM cache, two or more raw takes with a rejected alternate, and a multi-scene result. It writes caption_y 0.76 to that test account. Run from the feature checkout against the isolated candidate. The verifier needs FFmpeg, ffprobe, NumPy and Pillow. A control using matching decoded frames and simulated audio samples passed. A later loopback run on January 2 passed the complete browser flow with a confirmed local Supabase test user and six raw takes. Local Whisper transcribed all six without cache. Live Qwen3-VL 4B returned three uncached observations. DeepSeek Flash 1214 planned and revised the second scene while the first stayed locked. Restoring a take then undoing restored the source map, scenes and vision. After explicit approval Chrome downloaded an 18.033s MP4 with matching track durations. New edit cleared media and retained the saved caption position. Structural correlations were 0.988, 0.952 and 0.981 at 2.7, 9.0 and 15.3 seconds. The 335 playback samples passed the sustained-gap check. Scrubbing was checked visually. This does not establish sample-level sync or uninterrupted audio during a seek. Use PLAYWRIGHT_CHANNEL=chrome for installed Chrome. Keep the private capture directory outside Git.
- Before rollout, use an isolated backend and private media volume with two authenticated test owners, confirm cross-owner denial during concurrent renders, repeat the signed-in run, and test rollback by draining the candidate and restoring the previous isolated images. Check pending jobs and approved hashes before resuming. Keep production unchanged. The fresh multilingual benchmark, human scoring and pilot remain separate gates.

### Diagnosing Qwen contention

Compare `perf_telemetry.lock_wait_ms_total` with `inference_ms_total`. The latter measures the HTTP request including Ollama startup and response transfer. An SSH bridge that also waits for a remote lock will include that wait in HTTP time. Benchmark directly on LOQ to separate the two. Check `load_ms_total` and the Ollama resident list before calling a run a cold start. Cached hits report zero current inference and lock time. Check `degraded_reason` on partial, timed-out and unavailable runs, including after take restoration. Keep the shared lock across all workers. Rollback can reuse complete version 1.4 cache files.
