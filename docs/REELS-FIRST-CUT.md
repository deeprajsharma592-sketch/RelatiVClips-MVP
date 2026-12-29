# Reel implementation and December 31 launch plan

**Target launch date:** December 31, 2026 (Web App at `relativclips.com/edit`, open to signed-in users behind credit/quota caps).  
**Dogfooding start:** December 30, 2026 (post live 2D Faceless story reels from RelatiV Edit to Deepraj's & Siddharth's Instagram Reels and YouTube Shorts accounts).  
**Architecture decision (Siddharth + Deepraj):** Reels-first combined Web App with **strict frontend and backend separation between two modes (no 3D in Faceless for launch)**. Clicking **Edit** in the dashboard opens `/edit` — a dedicated **2-card mode selector screen** (`Talking Head Edits` and `Faceless Videos`) so the two workflows never mix:
1. **Talking Head Edits (`/edit/talking-head`):** Upload → instant local pause-trimmed base cut → 3 directions ranked by **acquired creator taste + niche + goal** (backed by `TH1`, `TH2`, `TH3` + manual override) → 1 Remotion render. Isolated API/pipeline boundary: `/api/edit/director`, `/api/edit/reviews`, `backend/routers/edit_router.py`, `backend/pipeline/{th1,th2,th3}.py`.
2. **Faceless Videos (`/edit/faceless`, `@saveo.house` + `Zack D. Films` 2D-still pipeline — zero 3D engine):** 1-line idea or script → **`deepseek-v4.1-flash-1214` (JarvisLabs)** (optional Claude Sonnet 5.6 Showrunner pass for flagship story scripts) generates viral story + locked `visual_bible` + storyboard JSON (supports `@saveo.house` noir comic + binary `A/B` cliffhanger, `Zack D. Films` stylized 3D cutaway look rendered as 2D stills, and editorial collage) → 6–7 consistent 9:16 2D illustrations via OpenRouter (`FLUX.2 Klein` / `FLUX.1 Schnell`, verified via `usage.cost`) → pure 2D motion (Ken Burns push/pan, detail punch-in crops, grain, vignette, evidence/callout/choice cards, word-synced captions, suspense score, SFX) rendered **browser-first via MediaBunny/WebCodecs (`$0` server render cost)** with Azure/LOQ Remotion fallback + reliable TTS fallback + 1-click IG/YT Shorts publish. Isolated API/pipeline boundary: `/api/edit/faceless/*`, `/api/edit/narration`, and dedicated backend router `backend/routers/faceless_router.py` (`/api/v1/faceless/*`) + `backend/pipeline/faceless/`.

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

### 1. Access gates, RLS & entry point (currently locked to 2 founder emails in 4 places)
- `frontend-next/src/lib/playground-access.ts`: Replace the 2-email allowlist with the launch gate (all verified signed-in users, plan check, or launch cohort) for `/edit`, `/edit?workspace=studio`, and `/api/edit/{director,faceless,narration,reviews}`.
- `backend/services/edit_access.py`: Set `EDIT_BETA_GATE=0` (or launch cohort) on Azure AND lift the hardcoded `_DEFAULT_BETA_EMAILS` check on `remotion_skills` / `check_skill_access` if recorded Remotion skills (`TH1`/`TH2`/`TH3`/`Faceless`) are included at launch.
- `deploy/playground/reviews.sql`: Apply migration in production Supabase and update `riv_review_owner` RLS policy to `owner_id = auth.uid()` (currently hardcodes the 2 founder emails in `USING` and `WITH CHECK`).
- `frontend-next/src/app/edit/page.tsx` & `EditWorkspace.tsx`: Unify the default `/edit` entry path (users currently hit 3 split paths: `/edit`, `/edit?workspace=studio`, `/edit?workspace=classic`), remove expired `exportDeadline` (`2026-12-28T21:00:00Z`) dead LOQ UI, and update `robots: { index: false, follow: false }` + invite-only metadata when going public.

### 2. Cost guardrails, credits & instrumentation
- Add durable per-user quotas or credit checks to `/api/edit/director`, `/api/edit/faceless`, and `/api/edit/narration` (currently only an in-memory 4–5s cooldown per serverless instance, which does not cap spend across Vercel instances).
- Keep `tier: "pro"` (Claude Opus 5.6 via AI Gateway) restricted to paid/admin plans so free traffic cannot trigger Pro spend.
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
