# Optional copyright check for YouTube clips

In **Get clips → Clip Settings → Finishing**, turn on **Copyright risk review** for YouTube jobs. It starts off. All three Finishing switches save immediately per account in this browser. Editing a running job does not change these defaults. Turning it on leaves clip count, price and the saved YouTube upload preference unchanged. Direct file uploads and manually scheduled posts keep their existing behavior.

## What the results mean

* **Lower risk** requires a match between the source channel ID and the connected YouTube account confirmed via an OAuth channel lookup. The scan must complete without other warning signals. These clips retain the normal duration and follow existing automatic upload preferences. A channel match cannot establish rights to everything in the video.
* **Review rights** covers missing or mismatched channel information, incomplete media analysis, possible music, third-party media clues, added assets and attribution concerns. An overlapping claim report or local fingerprint match also triggers review. The creator can read the reasons in the clip inspector. Automatic YouTube upload is held, including private uploads. Manual publishing remains available after review.
* For clips under review, the renderer reduces the optional outro first, then prefers a sentence or segment boundary near the limit. The target is 58.75 seconds with a hard measured maximum of 59 seconds. A late warning or overrun triggers an extra encode and duration check. If duration cannot be verified, the clip is not delivered. An editor remake invalidates the previous assessment and cancels any queued automatic upload. Review the edited export separately.
* **Report a claim** in the inspector records the checked clip's source interval for future checks by the same account on that same YouTube video. The most recent 100 reported intervals are checked during generation. If more exist, the clip goes to review. Automatic posting also checks current reports immediately before publishing. Reporting cancels a queued automatic upload if one still exists. Undo removes the flag from future lookups. It does not requeue posts or change earlier assessments. An upload already in progress cannot be recalled.

[YouTube's rules](https://support.google.com/youtube/answer/15424877) block Shorts over one minute with active Content ID claims. Shorter clips can still be claimed or blocked. RelatiV cannot query YouTube's private matching catalog. Its language cues, YAMNet audio labels and optional local hashes are approximate and can miss content or flag original works. No score grants rights or predicts a specific enforcement outcome.

## Deployment

1. Apply the idempotent startup schema patch for the nullable JSONB column `clips.copyright_check` before running new workers. During a rolling deploy, apply the column separately if needed.

   ```sql
   ALTER TABLE clips ADD COLUMN IF NOT EXISTS copyright_check JSONB;
   ```

2. Drain and update all free and premium workers before enabling the new API route. A checked job passes a separate context argument so older workers reject it before rendering. Keep the rollout in order to avoid job failures. Use FFmpeg with libx264, ffprobe and the existing NumPy and ONNX Runtime dependencies.
3. The backend Dockerfile installs [Google YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) from a [pinned Apache-2.0 ONNX conversion](https://huggingface.co/zeropointnine/yamnet-onnx/tree/ac2ca3bd45d12ec1f19f1144205ea529b4e9dedf). The setup command checks its SHA-256. On non-Docker workers run this once under the worker account from the repository root.

   ```bash
   backend/.venv/bin/python -m backend.rights_setup
   ```

   The default path is `~/.cache/relativ/yamnet.onnx`. Set `YAMNET_PATH` consistently at setup and runtime to relocate the model. The Docker build uses `--allow-offline` to let unrelated services build during a network outage. A checksum mismatch still fails the download. A missing or corrupt model triggers review. Before activating the switch, verify the model on each worker with the command below.

   ```bash
   python -c 'import numpy as np; from backend.pipeline.rights_media import music_detected; assert not music_detected(np.zeros(32000, dtype=np.float32))'
   ```

   No weights are downloaded during a job. The classifier checks for music locally and cannot identify the song or license.
4. Deploy the API, then the frontend. Checked requests use `POST /process/youtube/checked` so an older API rejects them. Standard jobs keep their normal endpoint. The API sends channel IDs and prior reported intervals to workers. OAuth credentials stay on the API server.

## Optional reference library

The service ships without reference footage. Only index local material authorised for reference matching. Each reference should be a 2–180 second excerpt with both video and audio. Use a small set of up to 100 excerpts that should trigger review. Store the generated JSON outside the repository and mount it read-only for every worker.

```bash
backend/.venv/bin/python -m backend.rights_setup --references /path/to/authorised-excerpt.mp4 > /tmp/rights-references.json
```

Point `RIGHTS_REFERENCE_FILE` at the deployed JSON path, then restart workers. Omit this setting to disable reference comparison. The tool emits visual difference hashes and audio frequency-band signatures sampled twice per second. Four aligned similar samples can trigger a match. Cropping, edits, timing changes and noisy audio can affect results. These fingerprints are separate from YouTube Content ID. Customer footage and claim reports are never automatically added to the shared file.

## Local checks

```bash
backend/.venv/bin/python -m pytest backend/tests/test_copyright_check.py backend/tests/test_social_publishing_queue.py
cd frontend-next && npx vitest run src/lib/api.test.ts src/lib/studioAutoUpload.test.ts
```

Use synthetic media and mocked provider calls. Verify that unchecked requests keep the existing payload, checked batches hold only flagged clips, channel lookup failures produce a review, and reports are isolated by user. Check the final MP4 with ffprobe, including any outro.
