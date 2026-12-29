# Reel implementation and December 31 launch plan

**Target launch date:** December 31, 2026 (Web App at `relativclips.com/edit`, open to signed-in users behind credit/quota caps).  
**Dogfooding start:** December 30, 2026 (post live 2D Faceless story reels from RelatiV Edit to Deepraj's & Siddharth's Instagram Reels and YouTube Shorts accounts).  
**Architecture decision (Siddharth + Deepraj):** Reels-first combined Web App with **strict frontend and backend separation between two modes (no 3D in Faceless for launch)**. Dashboard **Edit** opens a two-card dialog. The direct `/edit` route offers the same choices (`Talking Head Edits` and `Faceless Videos`) so the two workflows never mix:
1. **Talking Head Edits** at `/edit/talking-head` use the uploaded recording. Interactive Studio offers local pause cleanup, up to three directions ranked by project type and taste, and browser MP4 export. Remotion skills use a separate render path.
2. **Faceless Videos** at `/edit/faceless` start from a topic or script. Story planning supports noir, cutaway, editorial and XPERIMENT diary styles. The browser can animate graphic cards or permitted image previews and export with MediaBunny. A batch retry keeps successful frames. Cloud jobs create their own frames from the submitted story settings. They require at least four frames, so a three-frame preview can differ from cloud output. Cloud workers measure narration duration before rendering and reject a generic fallback story when the creator supplied no script. Review the result in Clip Vault before publishing.

## Advancements completed (December 29, 2026)

- **Local base cut + 3 reel directions (`frontend-next/src/app/edit/studio/reel-directions.ts`, `Studio.tsx`, `studio.module.css`):**
  - Import saves version 1 locally in per-account IndexedDB and plays immediately.
  - **Make base cut** trims quiet pauses locally with full Undo/Redo and zero AI API calls.
  - Up to 3 ranked local directions preview on the same canvas timeline, compare against **Base cut**, apply as one revision, or discard cleanly.
  - Export encodes the chosen timeline once via MediaBunny/WebCodecs (verified 12s fixture → 8.4s 540×960 H.264/AAC MP4 with zero `/api/edit/*` calls).
- **Hardened Studio API validation & tests (`frontend-next/src/app/api/edit/director/route.ts`, `reviews/route.ts`):**
  - Tightened scene/playhead/JSON/UUID validation before hitting paid providers or Supabase.
  - Added automated suites (`reel-directions.test.ts`, `director/route.test.ts`, `reviews/route.test.ts`; 514 frontend tests passing, TypeScript and production build passing).
- **Not yet verified live:** Authenticated live DeepSeek response (`RIV_JARVISLABS_API_KEY`) and production Supabase `riv_reviews` sync require signed-in production/tester checks.

## Remaining pre-launch checklist for December 31 (excluding Siddharth's video QC)

### 1. Access, storage and queue rollout

- Default to private. Set the same `EDIT_BETA_EMAILS` on Next and FastAPI to replace
  the founder list. An empty string removes those defaults. `EDIT_ALLOWED_EMAILS`
  adds a cohort on both hosts. The private review policy still has its own list.
- After approval, apply `deploy/playground/reviews_launch.sql` to the existing
  reviews table for owner-only access by non-anonymous users. Reapply
  `deploy/playground/reviews.sql` to restore founder-only access.
- `EDIT_PUBLIC_LAUNCH=1` opens Edit and Remotion skills. The older backend
  `EDIT_BETA_GATE=0` by itself does not open the Next app or Remotion skills.
  Leave `FACELESS_BETA_GATE=1` until both worker pools have the new code. Set
  it to 0 on the API to admit wider metered cloud jobs when Edit is open.
  Direct backend generation and Next image previews stay private.
- `POST /api/v1/faceless/jobs` needs `PIPELINE_ROLE=api`. Reuse the same
  idempotency key on network retries. A completed job appears in Clip Vault.
  Card, Budget and Standard jobs reserve 100, 200 and 500 credits. Incomplete
  image sets fail and return the reservation. Standard usage counts queued,
  processing and complete jobs in the UTC month for Go (35), Pro (80), Max (160).
  Arabic and Japanese graphic cards use browser export until worker fonts ship.
- The optional `LOQ_IMAGE_BASE_URL` must serve `POST /v1/images` privately.
  Configure `LOQ_IMAGE_TOKEN` if required. The client lock at
  `LOQ_IMAGE_LOCK_PATH` coordinates callers on one host only. A remote bridge
  must serialize its own GPU workloads. Local lock contention fails the job
  without paid overflow. Bridge failures can use OpenRouter when configured.
  Validate latency and memory on the actual LOQ before enabling this route.
- Leave `OPENROUTER_TTS_PAID_FALLBACK=0` on web and workers unless paid
  fallback is approved. The admin page reports API settings only. Verify the
  separate web and worker environments during rollout.
- To roll back, close both public gates and let active jobs settle before
  removing worker support. Check signed downloads and owner-only task access.

### 2. Cost guardrails, credits & instrumentation
- Apply `deploy/playground/edit_quota.sql` before opening Edit. It creates a per-account counter and an authenticated RPC. For non-cohort users Director, Faceless planning, narration and the legacy playground share 10 accepted requests per UTC day, including failed provider attempts. Internal retries share the original claim. The RPC returns a decision under a row lock. Routes return 429 on exhaustion or 503 if the counter is unavailable. Existing short cooldowns remain. The limit is a provisional launch default. Adjust it in the migration and reapply before changing the allowance.
- Pro Director and non-DeepSeek playground models remain cohort-only until plan entitlements are wired. Cohort testing skips the daily counter. Metered cloud jobs retain separate credit accounting.
- Instrument per-reel cost, latency, provider fallback rate, and export completion rate from day 1.
- Verify `/api/edit/narration` free OpenRouter TTS (`HeyGen` → `Inworld`) rate-limit/outage UX if Narrated Faceless is public on Dec 31.

### 3. Production environment, deployment order & Jan 1 cutoff check
- **Vercel:** Confirm `RIV_JARVISLABS_API_KEY` (and `OPENROUTER_TTS_API_KEY` + Node 26 runtime if Narrated Faceless ships) is configured in production env.
- **Azure (if recorded Remotion skills ship on Dec 31):** Build and smoke-test `remotion-renderer` (Node 22 + Chromium + `shared/edit-library.json` sprite sheet), deploy **worker** first (with `EDIT_GO_API_KEY` / `EDIT_LLM_API_KEY` and shared `temp/edit-revisions` volume), then **API**, then **Vercel UI**.
- **JarvisLabs safety cutoff:** Review the `2027-01-01 00:00 IST` JarvisLabs Economy cutoff noted in `AGENTS.md` so production renders do not unexpectedly stop hours after a Dec 31 launch.

### 4. Live non-mocked E2E verification before opening the gate
- Authenticated `POST /api/edit/director` → `200` against live DeepSeek on JarvisLabs.
- Authenticated `POST`/`GET`/`DELETE /api/edit/reviews` → `200` against production Supabase.
- End-to-end recorded Remotion export (`TH1`/`TH2`/`TH3`/`Faceless`) on Azure worker → R2 download → playable MP4.
- Cross-browser WebCodecs / MediaBunny check (Chrome, Safari, Firefox) with a clear unsupported-browser fallback message.

## Execution order

1. Import a short recording into Interactive Studio. Save the original as version 1 in the signed-in user's IndexedDB. Play it immediately.
2. Make one optional base cut by analyzing audio locally. Keep the original when no removable pauses are detected. Preserve Undo. No transcription, model call, upload or encode is required.
3. Offer up to three local directions on the current timeline. Rank by project type and enabled motion preferences. Preview in the existing canvas. Apply creates one revision. Discard leaves the base unchanged.
4. Use Ask Riv for custom scene changes. Local commands stay on device. Free-form requests go to the authenticated director and require a configured provider. Send sampled frames only with explicit sharing. Save review notes through the existing account route when learning is enabled.
5. Export only the chosen timeline. Check the encoded MP4 and keep revision history.

## Browser smoke test

A 12-second portrait fixture produced five scenes, 8.4 seconds on the timeline and a 540 × 960 H.264/AAC MP4 after Steady push. Compare, switch, discard, apply, undo and redo worked in the local Studio fixture. These actions made no edit API requests. A free-form request sent one director POST and displayed the signed-out error. Signed-in success responses were tested with mocks. Live provider output, account sync and speech quality still require tester review.

## Saved for January 2027 (Phase 2 — do NOT block Dec 31 launch)

- **RelatiV Local Harness / CLI (VBASE-style on-device rendering & clipping):**
  - Package RelatiV's editing skills (`TH1`, `TH2`, `TH3`, `Faceless`, pause cleanup, captions, clipping) as an optional local CLI/agent harness so rendering and clipping run on the user's own device (`$0` server GPU).
  - Support **two auth paths**: (1) bring-your-own Claude/ChatGPT subscription for developers/power users, and (2) **managed RelatiV API access via the Riv GO plan** for users who do not have a Claude or ChatGPT subscription.
- **Self-hosted 2D image generation on JarvisLabs L4 / LOQ GPU:** Move bulk FLUX 2D scene generation off OpenRouter once paid volume grows, dropping image COGS toward near-zero.
- **Next intelligence steps:** Reuse an owner-scoped recording transcript and source-to-cut time map from the recording worker; selective VLM frame analysis for non-talking-head footage; multi-scene skill mixing; and DeepSeek/proprietary model fine-tuning once accepted edits and review data accumulate.

## Next release (short-term post-launch)

- Reuse an owner-scoped recording transcript and source-to-cut time map from the recording worker. Cache by source, transcription settings and revision. Interactive Studio does not currently transcribe imported footage.
- Add one optional planning request for content-aware direction names and scene anchors. Validate all references and effects against supported shots. Fall back to the local options on failure. Preserve manual edits.
- Before rollout, compare time to playable base, provider calls per accepted edit, export completion and creator choice against direct skill selection. Keep the tester gate until preview and MP4 agree.

## Run the frontend

Use Node 22 in frontend-next. Run npm ci and npm run dev. Sign in with a verified tester account at http://localhost:3000 and open /edit?workspace=studio. Use localhost consistently for sign-in and requests. For live GO editing use the project's existing server-only RIV_JARVISLABS_API_KEY configuration. No provider credentials belong in the browser.

### Siddharth checks the video

1. Import a 10–30 second H.264 MP4 with AAC speech and a clear pause longer than a second. Play version 1.
2. Choose Make base cut. Check that speech survives the pause trim. Undo and Redo should restore the original and cut.
3. Choose a direction, press Play and compare with Base cut. Try a second direction. Discard once, then Apply. Confirm the project reopens with the applied version.
4. Export MP4 and compare the result with the preview. Report the source timestamp, version and exact defect for any missing speech, framing or timing mismatch.

### Deepraj checks the API calls

Open DevTools → Network → Fetch/XHR, filter by /api/edit and preserve the log. Use a synthetic recording.

| Action | Expected |
|---|---|
| Import, base cut, switch directions, apply, export | No director request or cloud render |
| Ask Riv to mute scene | Local command, no director request |
| Ask Riv “Suggest a restrained camera move for this scene” | One POST /api/edit/director. Check scene, playhead, context, tier and empty frames unless shared. Expect 200 with reply and change or beats when applicable. A real provider request can incur charges. |
| Save a test note with learning enabled | POST /api/edit/reviews returns 200. Reopen feedback and verify GET. Delete the test note. |
| Learning off | Note stays local. No review write. |

403 indicates an origin or account access issue. 400 indicates invalid input. 429 means retry after the rate limit. 502 indicates provider or response failure. 503 on reviews indicates storage unavailable. Keep credentials, cookies and recordings out of reports.

Run the offline checks from frontend-next with npx vitest run src/app/edit/studio src/app/api/edit, npx tsc --noEmit and npm run build. These tests mock external providers.
