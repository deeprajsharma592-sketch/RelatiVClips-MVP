# OSS decisions — motion layer (Agent 2)

Date: 2026-12-01 · Scope: `composer/`, `blocks/`, `hyperframes/`, `docs/styles/`,
`templates/`, the Hyperframes body of `backend/pipeline/renderer.py`.

## Pinned toolchain

| Piece | Version / source | Licence | Decision |
|---|---|---|---|
| Hyperframes CLI | `0.9.104` via `npx -y hyperframes@0.9.104` (pinned by `EDIT_HYPERFRAMES_VERSION`) | Apache-2.0 | Kept. Do **not** bump. |
| Hyperframes installed locally under `hyperframes/node_modules` | `0.9.95` (pre-existing checkout symlink) | Apache-2.0 | Only used as a local dev dependency for `catalog`; all product renders call the pinned `npx` version. |
| GSAP | `3.15.1`, vendored into each project from `hyperframes/node_modules/gsap` | GreenSock standard licence (free for this use) | Vendored locally; no CDN at render time. |
| Montserrat ExtraBold | `backend/assets/fonts/Montserrat-ExtraBold.ttf` | SIL OFL 1.1 | Copied into each project as `assets/fonts/` and loaded with `@font-face`; no Google Fonts fetch. |
| SFX placeholders | `data/assets/sfx/*.wav` from `data/assets/manifest.json` | "synthesised placeholder (CC0-equivalent)" | Installed locally per project; ids kept stable (`whoosh_soft`, `impact_boom`, `pop_tick`). |
| Anatomy/registry components | `camera-shake`, `caption-editorial-emphasis` (inspected with `npx hyperframes add`) | see below | Inspected, **not reused**. |

## Registry inspection (STEP 1)

`npx hyperframes catalog --query ...` and `npx hyperframes add ...` were run
against the local 0.9.95 CLI. 448 items are searchable; the closest matches were:

- **`camera-shake`** (component): procedural handheld/telephoto/rig profiles,
  seek-safe. Not reused because:
  - its `rig-6d-*` profile is described as derived from a Unity Companion
    Licence asset ("NOT permissive"), which is incompatible with a hosted SaaS;
  - it targets 1920×1080 and loads GSAP from a CDN.
- **`caption-editorial-emphasis`** (component): dual-font editorial caption
  style. Not reused because it loads Inter/Playfair from Google Fonts at render
  time (non-deterministic, network dependency) and is authored for 1920×1080.
- Other caption components (`caption-emoji-pop`, `caption-matrix-decode`,
  `caption-pill-karaoke`, `soft-blur-in`) are useful references for easing and
  per-word treatment, but none matches the 9:16 + local-font + one-paused-
  timeline + `captions[].anim` contract, so no source was copied.

The motion library here is original code. The registry remains available for
future *blocks* (e.g. a specific transition) as long as the item is 9:16-safe,
uses local assets, and does not require a CLI newer than 0.9.104.

## Version conflict note

The registry catalogue is served by the installed `0.9.95`, while renders use
the pinned `0.9.104`. No inspected block required `0.10.x`, so no conflict was
hit. If a future registry item requires `0.10.x`, it must not be installed until
`EDIT_HYPERFRAMES_VERSION` is deliberately bumped by the owner; keep a 0.9.104
compatible path in that case.

## Deliberate non-choices

- No Google Fonts, no CDN GSAP, no `Math.random`, no `Date.now`, no
  `setTimeout`/intervals in any composition script.
- No third-party caption/animation code was copied; all seven presets live in
  `composer/presets.py` (Python metadata) and
  `blocks/animation/presets.js` (GSAP runtime).
