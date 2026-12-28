# RelatiV Motion Asset Library v1

Hidden, server-side library of curated, license-safe icons, textures, UI/device
shells and original sound effects for **Nightfall** motion templates. Everything
is checked in under [`assets/motion/`](../assets/motion/) with a single
`manifest.json`; templates resolve assets by **id**, never by hotlinking a CDN or
downloading random files at render time.

Current library: **61 assets** — 36 icons, 13 textures, 6 UI shells, 6 SFX
(~1.4 MB). Manifest version `1.0.0`.

Nightfall palette used throughout:

| Token | Hex |
|---|---|
| canvas | `#070B1A` |
| surface | `#111A36` |
| accent (warm gold) | `#FFC857` |
| accent2 (blue glow) | `#6F8BFF` |
| ink | `#F4F6FF` |
| muted | `#8E9AC2` |
| on_accent | `#0A0F1F` |

## Layout

```text
assets/motion/
├── manifest.json                  # version + assets[] (id → path, license, tags…)
├── .gitignore                     # re-includes sfx/*.wav (root .gitignore ignores *.wav)
├── licenses/
│   ├── README.md                  # provenance + exact source URLs
│   └── lucide-LICENSE.txt         # verbatim Lucide ISC + Feather MIT text
├── icons/                         # 36 Lucide stroke SVGs (24x24, currentColor)
│   ├── shopping_bag.svg  package.svg  truck.svg  store.svg  receipt.svg
│   ├── clipboard_list.svg  handshake.svg  check_circle.svg  bell.svg  clock.svg
│   ├── calendar.svg  mic.svg  lock.svg  shield_check.svg  users.svg  user.svg
│   ├── chat.svg  map_pin.svg  arrow_right.svg  sparkles.svg  star.svg
│   ├── trending_up.svg  archive.svg  refresh.svg  zap.svg  play.svg  quote.svg
│   ├── eye.svg  link.svg  wallet.svg  card.svg  home.svg  phone.svg
│   └── search.svg  alert.svg  more.svg
├── textures/                      # 13 original procedural / vector textures
│   ├── navy_radial_glow.png       # 1024x1024, transparent RGBA
│   ├── light_beam_diagonal.png    # 1600x900, transparent RGBA
│   ├── glow_orb_warm.png          # 512x512, transparent RGBA
│   ├── glow_orb_blue.png          # 512x512, transparent RGBA
│   ├── grain_noise_256.png        # 256x256 seamless tile, ~9.5% baked alpha
│   ├── vignette_overlay.png       # 1080x1920 vertical, transparent center
│   ├── dot_grid_tile.svg          # 24px seamless tile
│   ├── fine_grid_tile.svg         # 48px seamless tile
│   ├── perspective_grid.svg       # 1600x900 floor grid, horizon y=330
│   ├── accent_ring.svg            # 160x160
│   ├── accent_corner_brackets.svg # 240x160
│   ├── accent_tick_rail.svg       # 180x24
│   └── accent_pill_frame.svg      # 240x64
├── ui/                            # 6 original text-free SVG shells
│   ├── phone_frame_glossy.svg     # 800x1560
│   ├── ledger_card_shell.svg      # 760x480
│   ├── delivery_receipt_card.svg  # 600x820
│   ├── notification_pill.svg      # 560x112
│   ├── chat_commitment_bubble.svg # 620x240
│   └── order_tile.svg             # 440x136
└── sfx/                           # 6 original synthetic WAVs, 48 kHz mono 16-bit, peak -3 dBFS
    ├── soft_whoosh.wav            # 480 ms
    ├── ui_tick.wav                # 92 ms
    ├── soft_pop.wav               # 150 ms
    ├── subtle_hit.wav             # 280 ms
    ├── riser_short.wav            # 640 ms
    └── sparkle_chime.wav          # 680 ms
```

## Sources and licenses

| Family | Assets | Author | License | License text / source |
|---|---|---|---|---|
| `lucide` icons | 36 SVGs | Lucide Icons and Contributors (portions Feather, © Cole Bemis) | **ISC** (Feather portions MIT) | [`licenses/lucide-LICENSE.txt`](../assets/motion/licenses/lucide-LICENSE.txt), exact copy of <https://unpkg.com/lucide-static@1.96.0/LICENSE>; icons from `https://unpkg.com/lucide-static@1.96.0/icons/<name>.svg` |
| Original textures | 13 PNG/SVG | RelatiV | **original** | Procedural PNGs (offline numpy/Pillow) or hand-authored SVG; no third-party pixels, fonts or trademarks |
| Original UI shells | 6 SVG | RelatiV | **original** | Hand-authored, text-free vectors in the Nightfall palette |
| Original SFX | 6 WAV | RelatiV | **original** | Offline additive/filtered-noise synthesis with numpy/scipy; no samples |

**Open-source vs original.** Only the icons are open source. They were copied
from `lucide-static` v1.96.0 and normalized at the root element only:
`width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
stroke-width="2" stroke-linecap="round" stroke-linejoin="round"` plus a
provenance comment. Path geometry was not modified. Do not mix in a second icon
family (Phosphor, Tabler, Material, emoji); the library is deliberately one
stroke family.

Everything else (`"license": "original"`) was created for this repository and
is exclusive to RelatiV. Every asset in `manifest.json` carries `source`,
`author`, `license`, `attribution`, `allowed_uses` and `tags`; non-original
assets also carry `license_file`.

## Asset IDs

IDs are namespaced as `<kind>.<snake_case>` and match the filename stem:
`icon.truck` → `icons/truck.svg`, `texture.navy_radial_glow` →
`textures/navy_radial_glow.png`, `ui.ledger_card_shell` →
`ui/ledger_card_shell.svg`, `sfx.soft_whoosh` → `sfx/soft_whoosh.wav`.

- **Icons (36):** `icon.shopping_bag`, `icon.package`, `icon.truck`, `icon.store`,
  `icon.receipt`, `icon.clipboard_list`, `icon.handshake`, `icon.check_circle`,
  `icon.bell`, `icon.clock`, `icon.calendar`, `icon.mic`, `icon.lock`,
  `icon.shield_check`, `icon.users`, `icon.user`, `icon.chat`, `icon.map_pin`,
  `icon.arrow_right`, `icon.sparkles`, `icon.star`, `icon.trending_up`,
  `icon.archive`, `icon.refresh`, `icon.zap`, `icon.play`, `icon.quote`,
  `icon.eye`, `icon.link`, `icon.wallet`, `icon.card`, `icon.home`, `icon.phone`,
  `icon.search`, `icon.alert`, `icon.more`.
- **Textures (13):** `texture.navy_radial_glow`, `texture.light_beam_diagonal`,
  `texture.dot_grid_tile`, `texture.fine_grid_tile`, `texture.perspective_grid`,
  `texture.grain_noise_256`, `texture.vignette_overlay`, `texture.glow_orb_warm`,
  `texture.glow_orb_blue`, `texture.accent_ring`, `texture.accent_corner_brackets`,
  `texture.accent_tick_rail`, `texture.accent_pill_frame`.
- **UI shells (6):** `ui.phone_frame_glossy`, `ui.ledger_card_shell`,
  `ui.delivery_receipt_card`, `ui.notification_pill`,
  `ui.chat_commitment_bubble`, `ui.order_tile`.
- **SFX (6):** `sfx.soft_whoosh`, `sfx.ui_tick`, `sfx.soft_pop`,
  `sfx.subtle_hit`, `sfx.riser_short`, `sfx.sparkle_chime`.

The manifest also records geometry hints (e.g. `meta.screen_area` for
`ui.phone_frame_glossy`, `meta.horizon_y` for `texture.perspective_grid`,
`duration_ms`/`peak_dbfs` for SFX) and a short `description` for each asset.

## How templates reference asset IDs

The library is **server-side / hidden**: keep it in the backend and render
pipeline, not on the public marketing CDN. A renderer resolves an id through
`assets/motion/manifest.json` and reads `assets/motion/<path>` from disk (copy
into the render sandbox/static bundle when needed).

```ts
// Resolver contract (illustrative; wire into the template data loader).
import manifest from "../../assets/motion/manifest.json";

const byId = new Map(manifest.assets.map((asset) => [asset.id, asset]));

export function resolveMotionAsset(id: string, root: string) {
  const asset = byId.get(id);
  if (!asset) throw new Error(`Unknown motion asset id: ${id}`);
  return { ...asset, file: `${root}/${asset.path}` };
}
```

Templates should store the **id** (not a path) in cue/config data so assets can
move later:

```json
{
  "surface": "ui.ledger_card_shell",
  "icons": ["icon.truck", "icon.check_circle"],
  "background": ["texture.navy_radial_glow", "texture.fine_grid_tile"],
  "sfx": [{ "asset": "sfx.ui_tick", "at_ms": 300 }]
}
```

Practical notes:

- **Icons are `currentColor`.** Inline the SVG or use a CSS mask so they inherit
  Nightfall ink/accent/muted. An `<img src="icon.svg">` resolves `currentColor`
  to black in browsers — do not use plain `<img>` for icons.
  ```css
  .nf-icon {
    width: 22px; height: 22px;
    background-color: currentColor;            /* #F4F6FF, #FFC857 or #8E9AC2 */
    -webkit-mask: url("/assets/motion/icons/truck.svg") center / contain no-repeat;
            mask: url("/assets/motion/icons/truck.svg") center / contain no-repeat;
  }
  ```
- **UI shells are text-free and scalable.** Never bake placeholder bars into
  readable copy; overlay real template text with HTML/Remotion on top. Keep each
  shell's aspect ratio (use `preserveAspectRatio` defaults / `object-fit: contain`).
- **Phone frame geometry** (`ui.phone_frame_glossy`, 800×1560): phone body
  `x=40 y=40 w=720 h=1480 rx=100`; screen placeholder area
  `x=66 y=66 w=668 h=1428 rx=70`. Either use the full mockup as-is or overlay
  live UI at matching scale inside the screen rect.
- **Tiles** (`dot_grid_tile` 24px, `fine_grid_tile` 48px, `grain_noise_256`
  256px) are seamless; repeat them with `background-repeat: repeat` at the
  stated native size (grain may be tiled at 100% or scaled 1.5–2×).
- **SFX** are mono 48 kHz 16-bit WAV, peak `-3.0 dBFS`, 92–680 ms. Treat peak as
  headroom, not loudness; attenuate under speech and normalise the final mix
  toward the Nightfall target (`-14 LUFS`, true peak `-1.5 dB`).
- **SFX git tracking:** the repo root `.gitignore` ignores all `*.wav`;
  `assets/motion/.gitignore` re-includes `sfx/*.wav`, so keep that file. If SFX
  ever disappear from `git status`, fix the ignore exception rather than
  force-adding silently.

## No-slop usage rules (Nightfall)

1. **Layer budget.** Canvas gradient + at most one glow
   (`navy_radial_glow` **or** a `glow_orb_*`) + one grid
   (`perspective_grid` **or** a tile) + optional `light_beam_diagonal` + subtle
   grain/vignette. Do not stack every texture at once or crank opacities.
2. **Accent discipline.** Gold `#FFC857` marks the one active/primary thing per
   card or scene (one active row, one highlighted number, one CTA). Blue
   `#6F8BFF` is ambient/secondary. Keep lines near `rgba(244,246,255,0.10)`.
3. **One icon family.** Lucide stroke-width 2 only. Sizes: 18–24px in micro
   labels/pills, 32–48px inside icon tiles. Max one or two icons per card; never
   scale icons into illustration-sized heroes or add fills/drop shadows.
4. **Mockup restraint.** One hero device/card plus 2–4 small floating pieces at
   different depths; do not repeat the same shell three times in a scene, do not
   let cards cover faces/eyes, and keep floating mini cards in the top/side
   zones outside the inset video card.
5. **Texture restraint.** Grain stays subtle (baked alpha ≈ 9.5%; lower it if
   layering over video). Vignette goes under captions/UI, never over text.
   Glow sits behind cards, never on top of copy. Perspective grid stays in the
   lower/background zone with the horizon behind content.
6. **Accent marks sparingly.** One of ring / corner brackets / tick rail / pill
   frame per card as a focal detail; they are punctuation, not wallpaper.
7. **UI copy is real.** Shells are placeholders for layout only. Overlay actual
   slot/design copy with the template's Inter/Inter-ExtraBold type; don't ship
   skeleton bars as fake text in a final frame.
8. **SFX is punctuation.** One cue per beat, never on every word or every row.
   Pair intent: `soft_whoosh` → transitions/card fly-ins; `ui_tick` → row/step
   confirm; `soft_pop` → chip/badge pop-in; `subtle_hit` → hero card/big number;
   `riser_short` → build into a reveal; `sparkle_chime` → success/end card.
   Don't stack `ui_tick` + `soft_pop` + `sparkle_chime` on the same frame.
9. **No unlisted assets.** Only manifest ids. No emoji, clip-art, stock watermarks,
   third-party brand logos, random CDN icons or AI-generated pseudo-text in UI.
10. **Keep it cohesive.** Everything lives in the Nightfall palette; if a new
    asset needs a new color, stop and use an existing token instead.

## Validator

```bash
python3 scripts/check_motion_assets.py
python3 scripts/check_motion_assets.py --root assets/motion   # explicitly point at the library root
python3 scripts/check_motion_assets.py --json   # machine-readable summary
```

`scripts/check_motion_assets.py` is **stdlib-only**. It validates the manifest
shape and required fields, unique namespaced IDs, path safety and existence,
completeness (no unlisted files in `icons/`, `textures/`, `ui/`, `sfx/`), license
files for non-original families, SVG well-formedness / no scripts or external
refs, icons at 24×24 `currentColor` with no hardcoded colors, PNG
signature/IHDR dimensions, and WAV format (mono, 16-bit, 44.1/48 kHz, 80–700 ms,
peak near −3 dBFS). It prints per-kind counts and sizes; exit code `0` is valid,
`1` means errors (listed on stderr).

Expected summary:

```text
  icon      36 assets  16.0 KB
  texture   13 assets  1.1 MB
  ui         6 assets  36.2 KB
  sfx        6 assets  217.9 KB
  total     61 assets  1.4 MB
OK: Motion Asset Library is valid.
```

## Footage-card extractor

`scripts/extract_footage_cards.py` turns a source video into deterministic
vertical "footage cards" for Nightfall scenes. It uses only stdlib +
`ffmpeg`/`ffprobe`, reads the source in place and writes:

```text
<out>/
├── manifest.json            # source hash, timestamps, relative card/clip paths
├── cards/card_01.jpg …      # 1080x1920 stills (or WebP with `--format webp`)
└── clips/clip_01.mp4 …      # optional 540x960 muted H.264 clips (default 1.5 s)
```

```bash
# Default: 8 evenly spaced stills + 8 muted 1.5 s, 540x960 clips
python3 scripts/extract_footage_cards.py \
  --source /path/to/source.mp4 \
  --out temp/footage-cards/demo \
  --count 8

# Scene-aware selection, stills only
python3 scripts/extract_footage_cards.py \
  --source /path/to/source.mp4 --out /tmp/relativ-cards/demo \
  --count 8 --scene-aware --no-clips

# Letterbox on Nightfall navy instead of center-cropping, 1.4 s clips
python3 scripts/extract_footage_cards.py \
  --source /path/to/source.mp4 --out temp/footage-cards/demo \
  --count 6 --fit contain --clip-duration 1.4
```

Options: `--count 1..48` (default 8), `--scene-aware` with `--scene-threshold`
(default 0.30; gaps filled with deterministic farthest-point sampling over
evenly spaced candidates), `--format jpg|webp` (default `jpg`), `--card-size`
(1080x1920), `--clip-size` (540x960), `--fit cover|contain`, `--no-clips`,
`--clip-duration 1.2..1.8` (default 1.5), `--fps`, `--crf`, `--force`.

- **JPEG by default** because ffmpeg builds without `libwebp` (including the
  current macOS homebrew build) cannot encode WebP; `--format webp` fails early
  with a clear message and suggests `jpg`.
- **Deterministic**: same source + args produce identical timestamps, frames,
  clips and manifest (no wall-clock fields; `-fflags +bitexact`; source recorded
  by name + sha256, not absolute path). Clip start is centered on the selected
  timestamp and clamped; sources shorter than `--clip-duration` are padded by
  cloning the last frame.
- **Do not commit user footage.** Outputs are local drafts. The script refuses
  to write to tracked repo paths and only allows git-ignored locations inside
  the repo (`temp/`, `outputs/`, `cache/`, `logs/`, `data/renders/`) unless
  `--allow-inside-repo` is passed. Prefer `/tmp/...` for throwaway work.
- Existing non-empty output directories require `--force`; `manifest.json` is
  always the source of truth for what was generated.

## Adding new assets

1. Pick the kind folder (`icons/`, `textures/`, `ui/`, `sfx/`) and a filename in
   `snake_case`; the manifest id must be `<kind>.<filename_stem>`.
2. Only add assets with clean provenance. Original RelatiV work → `"license":
   "original"`. Open-source additions must use one accepted permissive license,
   copy the verbatim license text to `licenses/` (with source URL in
   `licenses/README.md`), and keep attribution accurate. Never add random
   unlicensed downloads or user footage.
3. Keep the design cohesive: Nightfall palette, existing Lucide family for
   icons, no hardcoded icon colors, transparent PNG/SVG edges, SFX mono 16-bit
   44.1/48 kHz, 80–700 ms, peak near −3 dBFS.
4. Add one entry to `assets/motion/manifest.json` with all required fields:
   `id, kind, path, source, author, license, attribution, allowed_uses, tags`
   (plus `license_file` if non-original, and optional `description`, `width`,
   `height`, `duration_ms`, `peak_dbfs`, `meta`).
5. Update `families` in the manifest when introducing a new license family.
6. Run `python3 scripts/check_motion_assets.py` and update this guide's counts
   and inventory. If adding WAVs, confirm `git status --untracked-files=all
   assets/motion/sfx` shows them (the local `.gitignore` exception must remain).

## Caveats

- The library is deliberately hidden/internal; serving it publicly is not part
  of v1.
- UI shells and textures are SVG/PNG meant for Chromium-based rendering
  (Remotion/Remotion player/FFmpeg overlay). Gradients and `feDropShadow` filters
  are used; keep them vector when scaling, or rasterize once at target size.
- SFX peaks are normalized to −3 dBFS, not loudness-normalized; short transients
  have unreliable LUFS readings. Mix by ear and by the existing mixer rules.
- `grain_noise_256.png` has a baked ~9.5% alpha so it is subtle out of the box;
  adjust CSS opacity to taste (0.4–1.0) rather than editing the tile.
- WebP extraction depends on the local ffmpeg having `libwebp`; otherwise use
  the default JPEG output.
