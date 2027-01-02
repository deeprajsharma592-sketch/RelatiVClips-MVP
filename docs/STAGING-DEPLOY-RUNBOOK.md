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
| `UNIFIED_VLM_ENABLED` | `1` (LOQ connected) / `0` (CPU-only staging) | Discloses `unavailable` cleanly when off; never fabricates observations |
| `SEMANTIC_VLM_KEEP_ALIVE` | `10m` | Keeps `qwen3-vl:4b` resident on LOQ between back-to-back clips |
| `SEMANTIC_VLM_NUM_PREDICT` | `220` | First attempt. One invalid or truncated answer can retry with 1536 tokens within the 80s frame and 170s inference deadlines. |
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
   BASE_URL=https://<staging-preview-url> node scripts/e2e-talking-head-live.mjs /path/to/raw_take.mp4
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
