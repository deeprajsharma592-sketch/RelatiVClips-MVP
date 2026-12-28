# TH1 local B-roll preflight

This offline tool ranks approved video segments before planning. No network requests, scraping, model calls or user uploads. Run from the repository root with Python 3.12, NumPy, FFmpeg with libx264, and ffprobe.

Supply a trusted operator-maintained job. The authenticated owner, private source root, ledger, measurement file and output directory must come from the application or operator, never from the model. Do not expose this CLI directly as an API. The caller verifies approvals, expiry, privacy and provenance and binds each source to the correct owner. Use a fresh private output directory per job and clean up stale files after use.

Example job.json for a local file at /media/demo/screen.mp4

```json
{
  "owner": "demo",
  "requests": [
    {"at": 0, "until": 10, "seconds": 3.7, "purpose": "proof", "tags": ["schedule", "confirm"], "motion": true, "evidence": "demo-1"}
  ],
  "catalog": [
    {"id": "recording", "owner": "demo", "path": "screen.mp4", "type": "video",
     "start": 2, "seconds": 8, "action_at": 5.4, "approved": true,
     "provenance": "creator recording 01", "origin": "vault", "uses": ["proof"],
     "tags": ["schedule", "confirm"], "evidence": "demo-1"}
  ]
}
```

```bash
python3 scripts/th1_media.py index --owner demo --job job.json --root /media/demo --index shots.json
python3 scripts/th1_media.py prepare --owner demo --job job.json --root /media/demo --index shots.json --out prepared
```

- Source start and optional action_at use absolute source seconds. Each approved range lasts up to 600 seconds. Use a separate catalog row for each action. Requests use final-cut word indices [at, until) and the corresponding duration.
- The index samples at 6 fps, rejects low contrast, estimates cuts and measures motion. The tool matches manually verified exact tags and locates the approved action inside a shot. It cannot infer the meaning of unseen footage. Rapid cuts, still images and fine UI changes require review.
- Proof requires the exact evidence ID and origin source or vault. Illustration also permits kit and licensed. Within an origin, prefer contrast and motion. Unknown, stale or missing sources never receive a fabricated match. Reindex after source bytes or approvals change. Missing files stop the job.
- Feed prepared/media-job.json to the TH1 selector and checker. The tool adds per-request tags to keep different trims distinct. Unmatched proof follows the skill's review fallback. More than six matches require replanning.
- Each 32-hex .video file is a muted H.264 MP4. These are private local tokens only. In a server integration, register files through owner-checked asset staging and replace the local IDs with returned tokens before planning. Resolve permissions again at export. Never give the planner raw paths.

## Planning and rendering

Prefix an edit brief prompt with `[TH1]` to select the educational planner.
The stage uses the configured director profile and validates the result against
post-cut words. Run only on content with actual word timing. No automatic online
search runs. Without a provider or a valid plan the preview fails explicitly.
The six layouts use Remotion for final export. Editor preview parity is pending.

For media, supply the trusted output of prepare as Providers.th1_media_job.
The server must register those files against the authenticated owner and pass
resolved asset_paths to final rendering. Browser-supplied catalog flags are
never trusted. The standard upload brief alone cannot supply TH1 proof.
The local workflow below bypasses registration only for an operator-owned job.

Build remotion-renderer using Node 22, npm ci and npm run build. Use the
reference input and plan formats under backend/pipeline/th1/references. Times
must match the already cut source, starting at zero. Input assets must list
the selected pretrimmed IDs. The source needs speech audio.

```bash
python scripts/th1_render.py source.mp4 input.json plan.json reel.mp4 --duration 25.3
python scripts/th1_render.py source.mp4 input.json plan.json proof.mp4 --duration 25.3 --media-job prepared.json --media-root /private/operator/staged
python scripts/th1_render.py source.mp4 input.json plan.json masked.mp4 --duration 25.3 --matte 0.57 0.16
python backend/pipeline/th1/scripts/test_media.py
python -m pytest backend/tests/test_th1_plan.py backend/tests/test_th1_media.py -q
```

The optional matte pass uses EDIT_MATTE_ONNX_PATH or an existing local MODNet model.
It takes normalized horizontal center and top-of-head coordinates for one fixed
landscape camera, with face, dark and light runs only. Check the entire clip for
movement before selecting it. Inspect hair, forehead clearance and the seam
afterward. Other runs use ordinary crops and insets. Online planning does not
automatically enable this prepass. Keep private files outside Git.
