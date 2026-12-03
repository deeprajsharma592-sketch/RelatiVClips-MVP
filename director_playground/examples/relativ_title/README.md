# RelatiV title sample

A 6-second, 1080×1920 HyperFrames title card used as the playground's reference
composition and default `new` template.

What it demonstrates:

- a root composition (`data-composition-id="main"`) and three timed clips with
  `class="clip"`, plus static decorative layers;
- CSS gradients, grain and blend modes;
- an SVG orbit group, an animated `stroke-dashoffset` arc, and a moving dot;
- a paused GSAP timeline registered on `window.__timelines["main"]`;
- vendored GSAP (`assets/vendor/gsap.min.js`) so it renders without a CDN.

## Edit

The visible copy is in `index.html`:

- `#eyebrow` — top label;
- `#headline` — the three `#w1` / `#w2` / `#w3` words;
- `#sub` — the format line;
- `#meta` — the bottom-left credits.

The timeline is the final `<script>`. Keep it paused, keep the total at 6s (or
change `data-duration` and the final tween together), and register it under the
composition id.

Text is deliberately inside the 9:16 safe band used by `hyperframes check`
(roughly x 120–888, y 288–1248). Keep it there when editing copy, or run
`check` and let the warnings guide you.

## Run

From the repository root:

```bash
.venv_edit/bin/python -m director_playground lint director_playground/examples/relativ_title
.venv_edit/bin/python -m director_playground validate director_playground/examples/relativ_title --runtime
.venv_edit/bin/python -m director_playground preview director_playground/examples/relativ_title --frames 5
.venv_edit/bin/python -m director_playground render director_playground/examples/relativ_title --end 3
```

To make an editable copy in your workspace:

```bash
.venv_edit/bin/python -m director_playground new my_title
```
