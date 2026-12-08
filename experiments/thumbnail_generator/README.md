# Thumbnail generator (prototype)

A standalone proof of the "bold cutout" cover style: pick a frame, isolate the
speaker, put the subject on a darkened/blurred background, and set a short hook
in heavy condensed type with one accent word.

This is intentionally separate from the render pipeline. It uses the stack the
backend already ships: OpenCV + YuNet face detection, MediaPipe selfie
segmentation, Pillow, Anton/Barlow fonts, ffmpeg for frame extraction.

## Run

On `relativserver` (the venv has Pillow + MediaPipe):

```bash
cd "/home/deeprajsharma/relativ server"

./venv/bin/python experiments/thumbnail_generator/generate.py \
  --video "temp/model_audit/probe-deepseek/cache/ytagent_sources/i0dfntgO7dc.mp4" \
  --out outputs/thumbnails/doctor_raw_cover.jpg \
  --title "DOCTOR|TO *STREAMER*" \
  --timestamp 880 \
  --focus left
```

- `|` forces a line break.
- `*word*` renders in the accent colour.
- `--focus auto|left|right|none` crops a 9:16 region around a face for landscape
  sources. Portrait sources pass through.
- `--timestamp` picks an exact frame; omit it to sample 24 frames and score by
  face area, sharpness, brightness and face position.

Output is 1080x1920 JPEG at quality 93.

## What it does

1. **Frame selection** — samples the clip, detects faces with YuNet, scores face
   area + Laplacian sharpness + face position, and picks the best frame.
2. **9:16 reframe** — for landscape sources, crops around the chosen face with
   headroom.
3. **Subject isolation** — MediaPipe Selfie Segmentation creates a soft mask;
   the subject is composited over a blurred, darkened version of the same frame.
4. **Composition** — heavy Anton type, black stroke, soft shadow, yellow accent,
   top/bottom gradient, face-aware top/bottom placement.
5. **Fallback** — if segmentation fails, the sharp frame is used full-bleed over
   the blurred background.

## Production integration

The drop-in point is after clip selection, before/after render:

- `backend/pipeline/thumbnails.py` — wrap `generate.py` as
  `generate_clip_thumbnail(clip, source_video, output_path)`.
- Use the **source video** at the clip hook, not the rendered clip (rendered
  clips often have burned-in captions and split panels).
- Add `thumbnail_text` to the Director output: 2-4 words, <=22 chars, specific
  to the story, no generic "VIRAL STORY". Parse it in `backend/taste/icl.py`.
- Generate 3 variants per clip:
  - full-bleed frame + text top
  - cutout + text bottom (current default)
  - close-up face + text side
- Pick the best with a cheap QA pass: text inside safe area, no overlap with the
  face box, contrast ratio, face size, OCR legibility. Store the winner as
  `{clip_id}_thumb.jpg` in `OUTPUTS_DIR` so the existing `/thumbnail/{clip_id}`
  route serves it automatically.
- Upload to R2/Supabase with `backend/services/clip_storage.py` and fill
  `thumb_storage_url` (the DB column already exists).
- Optional editor API: `POST /api/v1/clips/{clip_id}/thumbnail` with
  `{text, style, variant}`; return 3 variants for the user to pick.

## Known limits

- The prototype uses manual copy. Production needs the LLM hook + length guard.
- MediaPipe hair edges are soft; a matting model (BiRefNet/SAM) would be better
  for premium covers.
- Multi-person podcasts need a deliberate layout (focus one speaker, or a
  two-panel split) — auto "largest face" is not always the right storyteller.
- Text placement is a top/bottom heuristic; production should use the actual
  face box and avoid overlap.
- 16:9 YouTube covers are not generated yet; the current output is 1080x1920.
