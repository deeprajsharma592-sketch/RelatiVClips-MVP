# RelatiV Visual Addon v3

The visual layer that turns RelatiV Edits from "captions on a cut" into a designed,
sellable edit. It is not a wrapper around a generic template library or a copy of any
reference style: it is RelatiV's own house grammar built from the existing
`relativ-motion-v2` tokens (Anton + Inter, ink/paper/accent, fixed type scale, closed
easing set) and the existing word-anchored cue pipeline.

## What we took from reference editing systems (and what we did not)

Distilled craft rules, adapted to RelatiV's tokens and vertical 1080×1920 safe zones:

- **Evidence → annotation → conclusion.** One hero per frame; a supporting label/tag and
  at most one shape call attention to the spoken evidence. No decorative motion for its
  own sake.
- **Layer depth.** Subject sharp and colourful, paper evidence card/tag above it,
  low-contrast marker shapes/grid behind or beside it. Never two competing focal subjects.
- **Controlled imperfection inside strict order.** 0–3° tag tilt, one shadow direction,
  grain/dot-grid texture, geometric accent shapes (marker ring, slab, underline, curved
  arrow, focus brackets, progress rail, play-mark tile). No clip-art, emoji, or generic
  "idea" icons.
- **In-between beats.** Short chapter/transition bumpers (`scene_transition`) bridge
  sections with a designed paper/accent wipe instead of hard jumps.
- **Faceless / audio-led storytelling.** When there is no speaker to return to, the
  RelatiV paper canvas becomes the stage and full-screen beats (`fullscreen_scene`,
  `comparison_fullscreen`, `quote_tagline`, `behind_head` fallback, `scene_transition`)
  carry the visual rhythm every 3–5 seconds.

Explicitly rejected: copying third-party palettes/fonts/identities, generic icon packs,
chat-style components, invented facts/numbers, and effects that ignore safe zones or
caption legibility.

## Layer modes

| Mode | Where it renders | Use |
|---|---|---|
| `overlay` | Above camera stage, below captions | Paper cards, tags, rails, nameplates |
| `fullscreen` | Full-frame takeover above stage, below captions | Hook, comparison, explainer scene, quote, transition, end card |
| `behind_head` | Inside camera stage, below speaker cutout (matte z-index) | Giant word/number/marker slab playing behind the speaker |
| faceless canvas | Base layer under stage | Audio-led / B-roll-only edits with no face dependency |

Behind-head rule: only when an accepted matte range covers ≥60% of the cue window
(backend places it); otherwise the cue is placed `fullscreen` and the renderer draws the
full-screen typographic hero. The cutout is rendered for the matte range even when no
legacy `hero_text` is present.

Faceless rule: documents flagged `faceless` (explicit flag or faceless/voiceover/audio-led
content type) get `motion_design.faceless = true` and `canvas = "paper"`; the renderer
draws a token paper canvas (dot grid drift, accent geometry, paper rules) beneath the
stage, and the renderer also auto-enables it when a motion document has no source video.

## Shape and template roster

| Template | Shape / mechanic | Catalog mapping |
|---|---|---|
| `hook_flash` | Flash + 115→100 zoom + masked Anton words + kicker chip | `gfx_hook_card`, opening |
| `caption_kinetic` | Continuous 2–4 word Inter plate, active word pop 1.06 | captions |
| `big_number` | Huge count-up numeral, unit preserved, underline sweep | `gfx_kinetic_stat` |
| `list_reveal` | Numbered rows, connector rail, clip-path card growth | `gfx_list_reveal`, `gfx_path_steps` |
| `comparison_fullscreen` | Dimmed takeover, opposing large cards, divider + arrow | `gfx_two_state_compare` |
| `fullscreen_scene` | Chapter/process/data takeover with accent geometry | `gfx_chapter_card` |
| `quote_tagline` | SVG quote glyph, line-mask quote reveal, attribution | `gfx_quote_card` |
| `end_card_cta` | Clean lockup, accent CTA pill | `gfx_end_card` |
| `behind_head` | Giant Anton word + marker slab + kicker behind cutout | `bd_word_behind` |
| `callout_annotation` | Marker ring + underline + curved arrow + tag; focus card with brackets + detail | `gfx_callout_arrow`, `gfx_screen_magnifier` |
| `identity_plate` | Paper nameplate with accent rail, masked name + role | `gfx_lower_third`, `gfx_name_tag` |
| `progress_rail` | Top-lane rail parsing literal `step 3 of 5` / `42%` | `gfx_progress_bar` |
| `scene_transition` | Paper/ink wipe bumper with trailing accent strip | `gfx_transition_wipe` |
| `brand_sting` | Compact paper label + accent play-mark tile | `gfx_logo_sting` |

All geometry/timings are deterministic: transform/opacity/clip-path animation, closed
easing tokens, entrances settled before the next reveal, exits completed by cue `t1`, and
no random or clock-based variation. Every template uses resolved design tokens only.

## Sellable positioning

- **"Edits that look like a motion designer touched them"**: speaker-aware behind-head
  typography, editorial paper cards, marker annotations, data/progress rails and
  designed transitions — the exact things missing from raw caption-on-clip output.
- **Works for talking heads and faceless**: one engine covers podcast clips (speaker
  cutout layers), voiceover explainers (paper canvas + full-screen beats) and B-roll.
- **No extra picker complexity**: the pipeline selects templates/tokens automatically
  from the same word-anchored beats; creators see polished output, not a template menu.
- **Extensible hidden catalog**: new RelatiV shapes can be added behind the same cue
  contract (`template`, `placement`, `slots`, `items`, `reveals`, `motion`, `sfx`) without
  changing Studio or the client schema.

## Key files

- `backend/pipeline/design_system.py` — tokens, mappings, placement/matte gating,
  faceless flag, skill digest.
- `backend/pipeline/design_skills/*.md` — house rules injected as the model digest.
- `remotion-renderer/src/templates/` — all template components, layer dispatcher,
  faceless canvas, fonts and token resolver.
- `remotion-renderer/src/RelatiVEditComposition.tsx` — stage/overlay split, matte cutout
  for behind-head cues, faceless base, grade/opening/captions.
- `remotion-renderer/src/edit-math.ts` — active matte range helpers + grade fallback.
