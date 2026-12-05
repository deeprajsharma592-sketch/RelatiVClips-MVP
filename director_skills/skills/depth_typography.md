---
name: depth_typography
title: Depth Typography (Text Behind Subject)
description: Giant hero display typography layered behind a segmented foreground speaker cutout for dramatic hooks and reveals.
tags: [depth, text_behind, hero_text, subject_cutout, portrait, speaker, hook, reveal]
priority: 20
default_weight: 0.15
component_hints: [hero_text, matte_ranges, text_behind, blur_scale, sfx, caption_style]
---

## Prompt
Create dimensional depth by placing oversized 1–2 word hero typography behind the primary speaker's foreground matte (`matte_ranges` + `hero_text`). Reserve this treatment for strong opening hooks, valley-to-peak reveals, or dramatic pauses where the speaker is clearly framed and unobstructed. Keep ordinary spoken captions suppressed or tucked cleanly below the hero band so the depth sandwich reads effortlessly at a glance.

## Rules
- Use `hero_text` only for 1–2 short uppercase words (max 8 characters per line) at >= 3.0x the ordinary caption size (`192px–240px`).
- Place the hero word behind the primary tracked subject (`matte_ranges`) only when subject confidence is high and framing keeps the head/shoulders clear of the upper safe margin.
- Never overlap giant `hero_text` with active `caption_style` cues in the same vertical band; offset captions to the safe bottom anchor or pause them during the 1.2s–2.5s hero hold.
- Use `blur_scale` or depth-fade entrances (`0.22s–0.35s`) and anchor the onset to a `hook`, `reveal`, or `dramatic_pause` beat.
- Maintain >= 3.0:1 large-text contrast between the hero word and the background plate behind the subject.

## Component Hints
- `hero_text`: Giant 1–2 word display layer rendered behind the foreground subject matte.
- `matte_ranges`: Time-bounded `[t0, t1]` foreground segmentation intervals for the primary speaker.
- `text_behind`: Sandwich compositor uniting background plate, hero typography, and foreground cutout.
- `blur_scale`: Smooth depth-of-field reveal for hero words entering behind the speaker.
- `sfx`: Low-end `boom` or `riser` cue at `-16 LUFS` aligned to the hero reveal timestamp.
