# Motion Templates v4 — Nightfall premium redesign

Competitor reference: dark navy premium hero (`vbase.studio` recording): deep navy
canvas, soft blue glow + light beam, subtle grid, glossy phone mockup with real UI,
small floating cards at different depths with 3D rotation/shadows, tight title-case
Inter-style headline (~56-72px), small eyebrow pill, tiny supporting labels, continuous
ambient motion. No giant white slabs, no giant all-caps walls, no translucent ghost
speaker behind graphics.

## Problems v4 must fix

1. **No ghost masking**: full-screen scenes must use an OPAQUE navy canvas; never
   dim/blur live video behind panels. Speaker video appears either full-bleed
   (no graphic overlapping the face/eyes) or inside a clean rounded inset video card
   on the navy canvas. No half-masked person ever.
2. **No face overlap**: overlay/inset scenes put graphics in the top zone above the
   inset video card (or side/edge micro elements); face stays fully visible.
3. **Smaller supporting elements**: every scene needs micro-typography (overline/
   pill/labels 18-24px), fine lines, index ticks, dot grids, corner brackets, icons,
   floating mini cards, subtle glow/depth — not one giant typographic slab.
4. **Nightfall theme default** for product/tech/startup/explainer/pitch/business.
5. **Design skills actually wired**: `design_skill_digest()` must be included in the
   graphic-direction prompt context (so the model actually reads it), and the
   deterministic design system follows its rules.

## Nightfall tokens

```
template: "nightfall" (hidden id; added to DESIGN_TEMPLATE_IDS)
fonts: display="Inter" (Inter-ExtraBold.ttf), text="Inter" (Inter-Bold.ttf),
       numeric="Anton" (Anton-Regular.ttf)
colors:
  ink        #F4F6FF
  paper      #070B1A   (navy canvas base)
  accent     #FFC857   (warm gold highlight)
  muted      #8E9AC2
  surface    #111A36   (glass card base)
  on_accent  #0A0F1F
  accent2    #6F8BFF   (blue glow / secondary)
  line       rgba(255,255,255,0.10)
type: hero 104, display 88, headline 68, title 46, body 34, caption 58, label 24, overline 20
layout:
  width 1080 height 1920 margin_x 56 safe_top 96 safe_bottom 230
  caption_center_y_pct 82
  video_inset: { scale: 0.67, center_y_pct: 58.5, radius: 36, border: rgba(255,255,255,0.10) }
motion: outExpo/outQuint/inOutCubic/inCubic, base 300ms, slow 520ms, stagger 75ms,
  settle_s 0.6, exit_ms 180
grade: brightness .96, contrast 1.13, saturate 1.03, vignette .34, grain .03
opening: flash true, flash_ms 120, zoom_from 1.12, zoom_ms 520
caption: font_size 58, y_pct 82, max_words 3, plate true, accent "#FFC857", max_lines 2
audio: target_lufs -14, true_peak -1.5
```

Other themes stay; only product/tech/explainer/pitch/business defaults to nightfall.

## Cue additions (backend `design_system.py`)

Each motion cue gets `video_mode`:
- `hook_flash` (opening cue t0 <= 0.5): `video_mode = "hidden"` — opaque Nightfall hero scene.
- `hook_flash` (mid clip): `video_mode = "inset"`.
- `comparison_fullscreen`, `fullscreen_scene`, `quote_tagline`, `end_card_cta`,
  `scene_transition`: `video_mode = "hidden"` — opaque designed scenes.
- `behind_head`: `"behind_head"` only with accepted matte; else `"hidden"`.
- `big_number`, `list_reveal`, `callout_annotation`, `identity_plate`, `progress_rail`,
  `brand_sting`: `video_mode = "inset"`.
- Add `placement` kept in sync (`overlay` for inset, `fullscreen` for hidden).

## Remotion rendering (Nightfall v4)

- Mode lookup at time t from active cue `video_mode`; smooth 220ms transitions.
  * `full`: full-bleed speaker video (existing stage, no inset), grade only.
  * `inset`: video stage scaled 0.67 centered at 58.5% height with 36px rounded
    corners, 1px white/10 border, deep drop shadow, on navy canvas + glow/grid;
    top zone y 4%-24% hosts compact glass graphic card with small elements.
  * `hidden`: opaque Nightfall scene (no live video visible); full-screen designed scene.
- Navy canvas layers behind everything: vertical navy gradient + radial blue glow +
  faint perspective/orthogonal grid + subtle light beam + grain/vignette.
- Opening `hook_flash` (opening): full-screen Nightfall hero:
  * top-left eyebrow pill with small icon + overline text (e.g. PRODUCT CONCEPT);
  * tight title-case Inter ExtraBold headline (~64-76px, 2 lines) with masked line reveal;
  * small supporting line (micro label / tagline) in muted ink;
  * centered/right glossy phone mockup (rounded ~56px, metallic dark bezel, subtle
    screen gradient navy→indigo, inner UI rows: wordmark, status chip, tagline,
    pending/progress ticks, small skeleton rows) with shadow + glow;
  * 3-5 floating mini cards around phone at different depths/rotations (CSS 3D
    rotateY/rotateX/translateZ, shadows, slow float loops), e.g. mini chips/cards
    showing small icon blocks/words from slots or design labels;
  * micro footer row (index ticks `01 — 04`, tiny brand mark, dots).
- Compact glass overlay cards (top zone for inset scenes):
  * `big_number`: left-aligned compact glass card: red/gold micro tag (value label),
    number/value in Inter ExtraBold ~112px (numeric Anton where appropriate), small
    unit, thin accent underline sweep, micro detail row; width <= ~620px, auto height.
  * `list_reveal`: compact glass card ~640px wide, top overline/title ~34px, rows
    with small 22px numbered chip, 38px item text, thin connector rail, active row
    accent glow; word-anchored reveal; no huge white slab.
  * `hook_flash` mid: compact glass card: small pill kicker + 48-56px title-case
    headline, masked reveal; top zone.
- Opaque full-screen Nightfall scenes:
  * `comparison_fullscreen`: navy scene, top small overline, title ~46px left;
    two glass state cards side-by-side (left dark glass with muted red/gray accent
    and small "✕/before" tag; right warm gold accent glass with check/"after" tag),
    animated divider/arrow, each card small overline + 40-48px value, value reveal
    word-anchored, subtle reflection/glow; background floating mini chips/decor;
    captions at bottom.
  * `quote_tagline`: navy scene, giant faint quote glyph outline, quote text
    Inter ExtraBold 54-62px title case centered/left with masked line reveal,
    thin accent rule, small attribution overline, tiny floating cards/dots.
  * `end_card_cta`: navy scene, brand mark tile, title 60px, subtitle 30px, accent
    pill CTA, tiny footer.
  * `fullscreen_scene`: navy scene with overline, title 44-52px, row cards with
    small index chips and icons, subtle grid/glow.
- CaptionKinetic refined: Inter ExtraBold 58px, 2-3 words, max 2 lines, y at 82%,
  compact dark translucent rounded plate (not full-width bar unless needed),
  subtle border/shadow, active word accent pop 1.05, muted inactive words; stays
  continuous from first word to last.
- All scenes: continuous subtle ambient motion (float 2-4px sin/cos, glow breathe),
  but text settles static for reading; smooth exits.
