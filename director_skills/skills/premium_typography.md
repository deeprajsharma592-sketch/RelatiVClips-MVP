---
name: premium_typography
title: Premium Kinetic Typography
description: High-clarity kinetic captioning and punchy emphasis typography for speech-driven vertical clips.
tags: [typography, captions, kinetic, talking_head, podcast, punchy, high_energy]
priority: 10
default_weight: 0.25
component_hints: [caption_style, bounce_scale, pop, swipe_up, zoom, shake, sfx]
---

## Prompt
Drive viewer retention through crisp, high-contrast kinetic captions synced tightly to word timestamps. Keep 1–3 words per cue inside the lower-middle safe zone (`y` centered around 62%, never below 78% of frame height). Highlight at most one focal keyword per cue using accent color + subtle emphasis scale (`1.12x–1.22x`), and pair hook transitions or beat peaks with clean `bounce_scale` or `swipe_up` entrances and matched `whoosh` / `pop` SFX.

## Rules
- Chunk captions to 1–3 words per cue and at most 2 lines so every phrase reads in a single eye fixation.
- Highlight only 1 focal keyword per cue (number, verb, or emotional noun); never highlight every word.
- Keep caption font size between 54px and 68px with weight >= 700 and WCAG AA contrast (>= 4.5:1) against a subtle scrim or drop-shadow.
- Animate entrances only with `transform`, `opacity`, and `filter` over 0.18s–0.32s; never animate layout properties.
- Align punch-in zooms (`1.06x–1.12x`) and micro-shakes to hook openings or audio onset peaks rather than arbitrary intervals.
- Keep all text strictly inside the 9:16 platform safe zone (`left >= 65px`, `right <= 1015px`, `top >= 115px`, `bottom <= 1498px`).

## Component Hints
- `caption_style`: Primary word-timed kinetic caption track with single-keyword emphasis color.
- `bounce_scale`: High-energy entrance preset for hook and payoff phrases.
- `pop`: Fast 1–2 word impact pop for punchlines or numeric callouts.
- `swipe_up`: Clean directional entrance for steady conversational flow.
- `zoom`: Subtle punch-in (`1.06x–1.10x`) on hook or high-energy beat peaks.
- `shake`: Micro-impact camera shake strictly on hook or peak onset (`<= 0.25s`).
- `sfx`: Matched `whoosh` / `pop` cues normalized around -16 to -20 LUFS.
