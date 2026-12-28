# Edit Studio verification

Run from the repository root with Node 22, installed dependencies in both JS packages, FFmpeg, Chromium and Python 3.12 with the backend QC dependencies. The browser check uses a temporary profile and mocked API responses. The export tests render synthetic media through real Remotion and Python QC. Neither test submits jobs to live services.

```sh
export EDIT_PYTHON="$PWD/backend/.venv/bin/python"
cd remotion-renderer
npm run typecheck
npm test
node scripts/catalog-json.mjs --check
node scripts/sync-studio-engine.mjs --check
node --test --test-concurrency=1 test/studio-flow.mjs test/render-smoke.mjs test/contract-export.mjs
cd ../frontend-next
npx tsc --noEmit --incremental false
npx vitest run src/lib/edit*
npm run build
```

Set STUDIO_CHROME to the installed Chrome executable if google-chrome is unavailable. The browser test exercises the Studio project hook with real React, XHR events from a test double and a synthetic MP4. It does not verify production credentials or model inference.

## Renderer handoff for the Python owner

The approved document and the media paths used for rendering have distinct roles. The full-recording test verifies the case where the approved source already matches the resolved path. To reproduce the other cases, pass that same document to _remotion_props with a different window path or with an empty asset map for a referenced cutaway. Compare document_hash of the approved document with document_hash of the returned doc. At 0f3d2828 both cases differ.

- Keep the approved document immutable. The renderer already reads the playable window from sourceSrc and resolved cutaways from brollUrls. Avoid replacing source.path, rewriting duration or deleting unavailable cutaways in the document passed to the CLI. Retaining absent references lets the renderer record missing_asset_fallback_speaker.
- Compute document_hash from the approved revision on the trusted server. Pass it as the top-level document_hash prop when serialization changes numeric representations. Never accept a digest supplied by the browser as verification. A changed edit must get its own revision and hash.
- Cache the MP4 and its sidecar together. With require_evidence enabled, validate cached evidence against the approved document before returning a hit. Treat missing or mismatched evidence as a cache miss. The current cache hit returns only an MP4.
- Exercise a trimmed window, a missing proof asset, a cache hit and a deliberately mismatched document in the caller suite. Only the missing-proof case should report a speaker fallback. The deliberately mismatched document must fail strict validation.

## Project recovery

Recent projects store owner-scoped bookmarks and Look settings only. Reopening checks project ownership and the latest revision before fetching the run or owned clip. If both media sources expire, selecting the same filename creates a new draft with the saved Look. Exact recovery across devices or server restarts needs an owner-checked endpoint returning the saved revision document and a durable media reference.

Run `python scripts/make_fixtures.py` and `python scripts/generate_mock_effect_sfx.py` in the isolated test checkout before the Python suite. Keep their synthetic media out of commits. Install the renderer dependencies with `npm ci` and use an installed Chrome browser for the Playwright check. The test waits for the browser to finish reading video metadata before checking the result.

For release, verify the API and premium worker use the reviewed image. Check the beta allowlist, project persistence and signed-in MP4 download with a test account. The offline Studio check uses mocked network responses and cannot establish any of these deployment properties.

The Studio caption smoke test measures lit pixels before, during and after a
caption on black footage. Run it after changing font loading or the renderer
image. A valid measurement sidecar alone cannot confirm that Chromium painted
the text. The prebuilt bundle must include `public/fonts` and the frontend
must serve the same files at `/fonts`.
