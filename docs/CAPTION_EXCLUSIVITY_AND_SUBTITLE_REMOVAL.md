# Exclusive captions + hardcoded-subtitle removal

Two independent, local tools:

| Tool | Purpose | File |
|---|---|---|
| Caption identity | Remove filler, emphasise the clip's specific words, give every clip a deterministic palette/placement/motion fingerprint | `scripts/caption_identity.py` |
| VSR boundary | Remove old burned-in subtitles from the source before the edit engine renders new captions | `scripts/remove_hardcoded_subs.py` |

Both are stdlib-only. VSR is deliberately run as an external process because it
needs PaddleOCR, Torch and inpainting weights that do not belong in `.venv_edit`.

## 1. Exclusive captions

The default provider keeps every spoken word and highlights the longest one.
`caption_identity.py` keeps the words accurate but changes the editorial layer:

- drops filler (`um`, `you know`, `basically`, `kind of`, ...);
- scores words for specificity: numbers, money, names, rare terms and the
  profile's signature vocabulary, not length;
- refuses to emphasise generic hype (`this`, `thing`, `crazy`, `secret`,
  `wait`, ...);
- derives a 12-character fingerprint from `clip_id + transcript`, then uses it
  for the accent/secondary palette, caption centre, entrance animation and a
  small brightness/contrast/saturation variation;
- writes all of that into `meta.style_overrides`, which is schema-safe and is
  read by both the preview and the final render.

### Post-process an existing `edit.json`

```bash
.venv_edit/bin/python scripts/caption_identity.py \
  --edit-json cache/edit.json \
  --transcript cache/transcript.json \
  --out cache/edit.exclusive.json \
  --json
```

`--transcript` is optional; without it the words already in `edit.json` are
used. The tool validates the generated document against `schemas.edit` before
writing it. `--audit-only` checks an existing document without rewriting.

### Use it as the edit-stage provider

```python
from backend.pipeline.edit_stages import Providers, run_edit_stages
from scripts.caption_identity import exclusive_captions

result = run_edit_stages(
    clip,
    style=style,
    providers=Providers(layout=layout_provider, captions=exclusive_captions),
    cache=cache,
)
```

The provider returns caption groups only. Use the CLI (or call
`apply_to_document`) when you also want the per-clip visual overrides.

### Voice profile

`templates/caption_voices/exclusive.json` is the editable profile. Add brand
words such as `"signature_words": ["retention", "margin", "pipeline"]`, swap the
palette, or tighten `max_words` / `generic_emphasis`. `CAPTION_PROFILE=/path/to.json`
overrides the default for provider calls.

Important: this layer does **not** invent words. Captions remain transcript
accurate and in sync. If a transcript is itself generic, the audit reports the
spoken generic phrase; rewrite the transcript or choose a stronger moment rather
than desynchronising the captions.

## 2. Hardcoded-subtitle removal

VSR's CLI accepts a local checkout or Docker image. The wrapper chooses a local
checkout first, then Docker, and refuses to guess when neither exists.

```bash
# Show the selected backend
.venv_edit/bin/python scripts/remove_hardcoded_subs.py --check

# Local checkout (best for GPU)
VSR_HOME=../video-subtitle-remover \
.venv_edit/bin/python scripts/remove_hardcoded_subs.py source.mp4 \
  --out cache/source.nosubs.mp4 \
  --area-pct 70 92 4 96 \
  --inpaint-mode sttn-det

# CPU Docker fallback
.venv_edit/bin/python scripts/remove_hardcoded_subs.py source.mp4 \
  --docker-image eritpchy/video-subtitle-remover:1.4.0-cpu \
  --area-pct 70 92 4 96 \
  --out cache/source.nosubs.mp4
```

- `--area YMIN YMAX XMIN XMAX` is exact pixels; repeatable.
- `--area-pct TOP BOTTOM LEFT RIGHT` is converted with `ffprobe`; repeatable.
- With no area, VSR auto-detects all text. Prefer an area for social clips: auto
  mode can also erase on-screen titles or graphics.
- `--inpaint-mode` is `sttn-auto` (default), `sttn-det`, `lama`, `propainter` or
  `opencv`.
- Results are cached by source SHA-256 + area + mode + backend. `--no-cache`
  bypasses it; `--dry-run` prints the exact command.
- The output must decode, keep a positive duration, and keep the source audio
  stream (override only with `--allow-missing-audio`).

### Where to call it in the pipeline

Run VSR on the **source window** before `ClipWindow` / `render_final_mp4`:

```python
import subprocess
import sys

subprocess.run(
    [
        sys.executable, "scripts/remove_hardcoded_subs.py", str(source_mp4),
        "--area-pct", "70", "92", "4", "96",
        "--out", str(cleaned_source),
    ],
    check=True,
)
clip = ClipWindow(clip_id, str(cleaned_source), start=start, end=end, transcript=transcript)
```

The wrapper is a subprocess boundary on purpose: VSR's model environment stays
isolated from the product's edit environment, and a missing GPU/Paddle install
fails with an actionable exit 2 instead of breaking a render.

## 3. Verification

```bash
.venv_edit/bin/pytest tests/edit_engine/test_caption_identity.py \
                        tests/edit_engine/test_remove_hardcoded_subs.py -v
```

The VSR tests use a fake local checkout, so they prove the command/area/cache
contract without downloading the inpainting models. The real backend must be
installed once with the upstream instructions or pulled as a Docker image.
