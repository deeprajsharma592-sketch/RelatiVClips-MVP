# Reel implementation and test plan

## Execution order

1. Import a short recording into Interactive Studio. Save the original as version 1 in the signed-in user's IndexedDB. Play it immediately.
2. Make one optional base cut by analyzing audio locally. Keep the original when no removable pauses are detected. Preserve Undo. No transcription, model call, upload or encode is required.
3. Offer up to three local directions on the current timeline. Rank by project type and enabled motion preferences. Preview in the existing canvas. Apply creates one revision. Discard leaves the base unchanged.
4. Use Ask Riv for custom scene changes. Local commands stay on device. Free-form requests go to the authenticated director and require a configured provider. Send sampled frames only with explicit sharing. Save review notes through the existing account route when learning is enabled.
5. Export only the chosen timeline. Check the encoded MP4 and keep revision history.

## Browser smoke test

A 12-second portrait fixture produced five scenes, 8.4 seconds on the timeline and a 540 × 960 H.264/AAC MP4 after Steady push. Compare, switch, discard, apply, undo and redo worked in the local Studio fixture. These actions made no edit API requests. A free-form request sent one director POST and displayed the signed-out error. Signed-in success responses were tested with mocks. Live provider output, account sync and speech quality still require tester review.

## Next release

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
