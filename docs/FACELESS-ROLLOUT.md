# Faceless private release

Only the two verified Edit testers may use /edit/faceless. Keep FACELESS_BETA_GATE enabled. The browser and API must both enforce access. Do not widen access as part of a renderer deployment.

## Dashboard quick render

Invited testers submit Make video to reserve 500 credits for a Standard cloud story.
The dashboard sends up to 500 characters as a topic, or 501–3,200 as a script.
Only text is submitted. Retry an uncertain submission with the same key.
Open the accepted task in the workspace and resume by task ID on refresh.
The phone starts muted. Open editor takes the in-memory brief to FilmMaker for a separate edit.
Choosing a workflow or visiting a workspace URL never starts a render.

## Editor request flow

1. Start with a topic or a script. Planning uses JarvisLabs through the server-only RIV_JARVISLABS_API_KEY. Without this key, Next selects the authenticated Azure story endpoint before submission. A failed submission never triggers a second request to another provider.
2. Review the script and six planned stills. The images route uses OPENROUTER_IMAGE_API_KEY or OPENROUTER_API_KEY when configured. Otherwise it delegates to authenticated Azure. Budget requests use Azure. A provider may reject an image. Retry individual frames, supply local stills or continue with graphic cards.
3. Preview free narration using OPENROUTER_TTS_API_KEY or choose a WAV recording. Local WAV timing is estimated. Local storyboard, local pictures and a recording work without provider calls. Browser media stays on the device.
4. Browser preview and MP4 export share the 2D scene painter. Use a browser with WebCodecs H.264 and AAC support. Cloud Render creates a separate FFmpeg edit from the script on Azure. It does not upload local files or reproduce browser changes. Cloud output goes to Clip Vault. Remotion also supports the recorded 2D composition separately.

## Deployment and cost controls

Apply [the daily quota migration](../deploy/playground/faceless_quota.sql) to Supabase before Azure and Vercel. Keep the SQL function and backend batch limit aligned. The two services share a daily allowance of 36 preview units per account, resetting at midnight UTC. A story or narration request uses one unit and a batch counts each image. Attempts can count even when an upstream request fails. The service making the provider call reserves the quota. Keep session identity server-derived. Cloud jobs use credit reservations separately. Graphic cards cost 100 credits, Budget 200 and Standard 500. Reuse the submission key after ambiguous failures.

Keep the Azure worker capable of faceless_story before deploying the API. Only the Azure premium pool runs private cloud stories. Deploy the Next client last. On rollback restore the prior frontend and API images, retain the quota table and let leased workers finish.

## Verification without spending

Run the backend Faceless tests, frontend Studio and route tests, and the Remotion render smoke suite. Open the private Faceless page, paste a script, choose Use local storyboard, supply ordered JPG or PNG stills and a WAV recording, and open local preview. Export and check for a vertical H.264 stream at 30 fps and an AAC track. Verify that the first and last frames differ and captions follow the narration. Exercise cloud image errors and quota failures with fixtures. Provider spending requires separate approval.
