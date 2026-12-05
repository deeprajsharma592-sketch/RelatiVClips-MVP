# Director playground

A sandbox for authoring **arbitrary HyperFrames compositions** — raw
HTML/CSS/SVG/GSAP — then linting, previewing and rendering them without going
near the product's database, routers or edit-engine tables.

The package imports only the Python standard library. It runs the same pinned
HyperFrames CLI as the edit engine (`npx -y hyperframes@0.9.104`) and owns one
workspace:

```text
temp/director_playground/          # default; override with DIRECTOR_PLAYGROUND_HOME
├── projects/                      # scaffolded source projects
├── runs/                          # throwaway staged copies used by preview/render/check
└── outputs/                       # PNG frames, contact sheets, MP4s
```

`preview`, `render` and `validate --runtime` always copy the project into
`runs/` first. HyperFrames' `.hyperframes/` state therefore lands in the
workspace, never in the source project.

## Quick start

Run from the repository root. The package does not need the edit-engine
dependencies, but `.venv_edit/bin/python` is the repo's known-good interpreter.

```bash
# 1. scaffold the sample composition
.venv_edit/bin/python -m director_playground new my_title

# 2. lint it (pinned CLI, JSON parsed into a readable report)
.venv_edit/bin/python -m director_playground lint my_title

# 3. static validation: media, clip windows, timeline, GSAP selectors, JS syntax
.venv_edit/bin/python -m director_playground validate my_title

# 4. preview PNGs at exact seconds
.venv_edit/bin/python -m director_playground preview my_title --at 0.5,1.5,3,5.5

# 5. render a short draft MP4
.venv_edit/bin/python -m director_playground render my_title --end 3

# 6. optional: HyperFrames' own lint + headless Chrome + layout gate
.venv_edit/bin/python -m director_playground validate my_title --runtime
```

A bare project name resolves under `projects/`. A path to any directory with an
`index.html` also works, so you can validate the checked-in example directly:

```bash
.venv_edit/bin/python -m director_playground lint director_playground/examples/relativ_title
.venv_edit/bin/python -m director_playground preview director_playground/examples/relativ_title --frames 3
```

## Commands

| Command | What it does | Writes |
| --- | --- | --- |
| `new NAME` | Scaffold `projects/NAME` (default template `relativ_title`, or `--template blank`) | `projects/NAME` |
| `lint PROJECT` | `hyperframes lint PROJECT --json`; warnings do not fail unless `--strict` | none |
| `preview PROJECT` | `hyperframes snapshot` — exact `--at 0.5,2` or evenly spaced `--frames` PNGs | `outputs/<name>/frames` |
| `render PROJECT` | `hyperframes render` — short MP4/WebM/MOV/GIF preview | `outputs/<name>/<name>.mp4` |
| `validate PROJECT` | Static media/timeline/GSAP validation; `--runtime` adds `check` + `timeline` | `runs/` (runtime only) |

Useful options:

```bash
# exact preview times (the CLI still appends a readable end frame unless --no-end)
preview my_title --at 0.4,1.2,2.8 --no-end

# choose an output directory inside the workspace (relative paths start at the workspace root)
preview my_title --frames 8 --out outputs/my_title/review

# a 2-second draft from 1.5s to 3.5s
render my_title --start 1.5 --end 3.5 --fps 30 --quality draft

# a transparent WebM overlay
render my_title --format webm --end 4 --out outputs/my_title/overlay.webm

# validation gate: fail on warnings too, or require every asset to be local
validate my_title --runtime
lint my_title --strict
validate my_title --offline

# take a HTML file directly instead of a project directory
lint director_playground/examples/relativ_title/index.html

# resolve a non-index entry inside a project
validate my_title --entry compositions/intro.html
lint my_title --entry compositions/intro.html
```

`preview` capture needs `index.html` as the project entry (HyperFrames `snapshot`
has no file-level selector). For a standalone sub-composition, `render --entry`
renders it with `-c`, while `lint`/`validate --entry` inspect it in place.

Every command accepts `--json` and prints a single JSON object. Exit codes are
`0` success, `1` validation/lint/render failure, `2` refused path or usage error.

## Authoring contract

A project is a directory with an `index.html` and the usual HyperFrames files:

```text
my_title/
├── index.html          # the composition
├── hyperframes.json    # registry/paths
├── meta.json           # { "id": "..." }
├── package.json
└── assets/             # local media, fonts, vendored GSAP
```

The root element declares the film:

```html
<div
  data-composition-id="main"
  data-start="0"
  data-duration="6"
  data-width="1080"
  data-height="1920"
  data-fps="30"
>
```

Timed children declare a window and should carry `class="clip"`:

```html
<div class="clip" id="title" data-start="0" data-duration="6">MAKE THE CUT</div>
```

GSAP must be created paused and registered so HyperFrames can seek it:

```js
window.__timelines = window.__timelines || {};
const tl = gsap.timeline({ paused: true });
tl.from("#title", { y: 40, opacity: 0, duration: 1 });
window.__timelines["main"] = tl;
```

Rules of thumb enforced by the static validator:

- root composition has a finite positive `data-duration` and positive size;
- every `data-start`/`data-duration` is finite, starts at or after 0, and stays
  inside the composition (overruns are warnings);
- every local `src`, `href`, CSS `url()` and `<link rel="stylesheet">` exists
  inside the project;
- inline JavaScript parses (`node --check`, module fallback);
- GSAP is loaded if it is called; a timeline is paused and registered on
  `window.__timelines` under the composition id;
- simple GSAP `#id` / `.class` selectors exist in the DOM;
- `duration: NaN/Infinity` is an error;
- `--offline` turns every `http(s)` reference into an error.

`validate --runtime` additionally runs:

```bash
npx -y hyperframes@0.9.104 check PROJECT --json --no-cache
npx -y hyperframes@0.9.104 timeline PROJECT --json
```

and compares the runtime timeline duration and row bounds with the composition.
`check` covers headless Chrome errors, missing assets, safe zones, contrast,
layout, craft, and motion; the timeline command proves HyperFrames actually
mounted the clips the HTML declares.

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `DIRECTOR_PLAYGROUND_HOME` | `<repo>/temp/director_playground` | workspace root |
| `DIRECTOR_PLAYGROUND_HYPERFRAMES_CLI` | `npx -y hyperframes@<version>` | full CLI override, e.g. a local binary |
| `DIRECTOR_PLAYGROUND_HYPERFRAMES_VERSION` | `0.9.104` | pin a different CLI version |

The CLI override is split with shell rules, so a wrapper script can be used in
tests or on a machine without `npx`.

## Sample composition

`examples/relativ_title/` is a 6-second 1080×1920 title card that exercises the
whole surface: CSS gradients and grain, an SVG orbit/arc/dot, a three-line
kinetic headline, and a paused GSAP timeline. GSAP is vendored at
`assets/vendor/gsap.min.js`, so previews and renders work offline. The checked-in
sample passes `lint` with zero errors and zero warnings, and passes
`validate --runtime` with zero findings.

Copy it with:

```bash
.venv_edit/bin/python -m director_playground new my_title --template relativ_title
```

## Tests

The smoke test lives in `tests/edit_engine/test_playground.py`:

```bash
.venv_edit/bin/pytest tests/edit_engine/test_playground.py -v
```

It covers the sample's static validation, scaffolding and path-escape refusal,
a fake CLI that proves lint/snapshot/render command contracts and output
isolation, a broken composition that must fail validation, and a real pinned
`npx` lint pass (skipped only when the CLI cannot be bootstrapped). Real
HyperFrames snapshot/render integration is opt-in:

```bash
PLAYGROUND_LIVE=1 .venv_edit/bin/pytest tests/edit_engine/test_playground.py -v
```

## Troubleshooting

- **`HyperFrames CLI not found`** — `npx` is missing, or
  `DIRECTOR_PLAYGROUND_HYPERFRAMES_CLI` points at a bad path. Run
  `npx -y hyperframes@0.9.104 doctor`.
- **Headless Chrome failures on `--runtime`** — run
  `npx -y hyperframes@0.9.104 browser ensure` once, or keep using static
  validation and `lint`.
- **Preview is slow the first time** — `npx` downloads the pinned package and
  Chrome warms up; subsequent runs use the cache.
- **`--out` is refused** — outputs must stay inside the workspace. Use a
  relative path (workspace-relative) or set `DIRECTOR_PLAYGROUND_HOME`.
- **A source project is never modified** — previews and renders run from
  `runs/<name>-<hash>`; inspect that copy to see exactly what rendered.
