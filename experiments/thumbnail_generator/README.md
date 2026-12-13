# Thumbnail generator (prototype)

A standalone proof of the "bold cutout" cover style: pick a frame, isolate the
speaker, put the subject on a darkened/blurred background, and set a short hook
in heavy condensed type with one accent word.

**Scope for now: one cover per clip.** Variants and an editor picker come later.

This uses the stack the backend already ships: OpenCV + YuNet face detection,
MediaPipe selfie segmentation, Pillow, Anton/Barlow fonts, and ffmpeg.

## Run

On `relativserver`:

```bash
cd "/home/deeprajsharma/relativ server"

./venv/bin/python experiments/thumbnail_generator/generate.py \
  --video "temp/model_audit/probe-deepseek/cache/ytagent_sources/i0dfntgO7dc.mp4" \
  --out outputs/thumbnails/doctor_raw_cover.jpg \
  --title "He Left Medicine to Become a Streamer" \
  --thumb-text "WHY THROW|IT *AWAY*?" \
  --timestamp 880 --focus left
```

- `--title` is the user-facing title. It is **not drawn** on the image.
- `--thumb-text` is the compact cover text. `|` forces a line break, `*word*`
  renders in the accent colour.
- `--focus auto|left|right|none` crops a 9:16 region around a face for landscape
  sources. Portrait sources pass through.
- `--timestamp` picks an exact frame; omit it to sample 24 frames and score by
  face area, sharpness, brightness and face position.
- `--strict` fails the run if the title/thumbnail pair breaks the copy contract.

Output is 1080x1920 JPEG at quality 93.

## Copy contract — title vs thumbnail

They are two different jobs:

| Field | Job | Length | Example |
|---|---|---|---|
| **Title** | Explain what the clip is about | 5–16 words | *He Left Medicine to Become a Streamer* |
| **Thumbnail text** | Add a stake, consequence, contradiction or question the title does not answer | 2–4 words, ≤24 chars, uppercase | **WHY THROW IT AWAY?** |

Together they should create an open loop:

- Title: *He Left Medicine to Become a Streamer*
- Thumbnail: *WHY THROW IT AWAY?*
- The title says what happened; the thumbnail asks what it cost. You need both
  to get the question.

Positive pairs:

- *The Harvard Student Who Quit Medicine for Twitch* → **HIS PARENTS FOUND OUT**
- *She Built a Business From Her Dorm Room* → **THEN IT CHANGED**
- *The Poker Player Who Lost Everything* → **ONE HAND CHANGED IT**
- *Why Did He Leave Medicine?* → **WAS IT WORTH IT?** — a stacked follow-up:
  the title asks why, the cover asks what it cost. This is allowed.

Rejected:

- Title *Doctor to Streamer* → **DOCTOR TO STREAMER** — repeats the title
- **THIS IS CRAZY** — generic, no information
- **HE LEFT MEDICINE TO BECOME A STREAMER** — too long, duplicates the title
- *Why Did He Leave Medicine?* → **WHO IS HIS GIRLFRIEND?** — unrelated second
  question, not a follow-up

`copy_contract.py` enforces:
- thumbnail ≤4 words / ≤24 chars / uppercase
- no generic clickbait words
- no shared content words between title and thumbnail
- one curiosity marker (question, stake, consequence, contradiction)
- one question, or a **stacked follow-up** where the cover question evaluates or
  continues the title question (e.g. *Why did he leave?* → *Was it worth it?*)

Run the contract tests:

```bash
.venv_edit/bin/python -m pytest experiments/thumbnail_generator/test_copy_contract.py -q
```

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
- The Director should return **both** `title` and `thumbnail_text`, generated in
  one pass. Validate them with `copy_contract.validate_copy`; retry once if the
  pair is invalid.
- For now, generate **one** cover per clip. Write it as
  `{clip_id}_thumb.jpg` in `OUTPUTS_DIR` so the existing `/thumbnail/{clip_id}`
  route serves it automatically.
- Upload to R2/Supabase with `backend/services/clip_storage.py` and fill
  `thumb_storage_url` (the DB column already exists).
- Later: add variants (`full-bleed`, `cutout`, `close-up`) and an editor picker.

## Known limits

- The prototype uses manual copy; production needs the LLM pair + validator.
- MediaPipe hair edges are soft; a matting model (BiRefNet/SAM) would be better
  for premium covers.
- Multi-person podcasts need a deliberate layout (focus one speaker, or a
  two-panel split) — auto "largest face" is not always the right storyteller.
- Text placement is a top/bottom heuristic; production should use the actual
  face box and avoid overlap.
- 16:9 YouTube covers are not generated yet; the current output is 1080x1920.
