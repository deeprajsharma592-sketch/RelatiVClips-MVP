---
name: editorial_explainer
title: Editorial Explainer & Focal Callouts
description: Structured beat-driven visual storytelling with transcript-derived focal callouts, clean pacing, and restrained motion.
tags: [editorial, explainer, education, finance, tech, analysis, tutorial, info]
priority: 15
default_weight: 0.15
component_hints: [editorial_callout, caption_style, popup, zoom, blur_scale, sfx]
---

## Prompt
Turn multi-beat informational or analytical speech into a clean editorial sequence. Extract one high-signal focal point per beat—numbers, acronyms, percentages, or core domain nouns—and present it with deliberate typographic hierarchy (`hero` / `headline` focal card >= 3:1 against captions). Favor measured pacing (`2.0s–4.5s` visual cadence), clean `popup` / `blur_scale` reveals, and uncluttered negative space over rapid-fire shakes.

## Rules
- Surface at most one `editorial_callout` focal point per semantic beat; prioritize numbers, metrics, and short acronyms.
- Keep focal callouts >= 3.0x the caption font size and never shrink a callout to cram a long phrase—pick a tighter 1-word token instead.
- Align visual callouts and `popup` cards to `info`, `setup`, `escalation`, and `reveal` beat boundaries (`+/- 0.12s`).
- Enforce a minimum 1.5s visual hold on explanatory callouts so viewers can read both the metric and the caption.
- Duck background music to `-34 LUFS` during dense speech and keep subtle UI/reveal SFX at `-20 LUFS`.

## Component Hints
- `editorial_callout`: Single transcript-derived focal metric or keyword per narrative beat.
- `caption_style`: Clean, legible lower-safe-zone subtitle track (`swipe_up` or `pop` preset).
- `popup`: Supporting badge or stat card anchored in the upper/side safe zone without occluding the speaker's face.
- `blur_scale`: Measured editorial entrance for key concept reveals.
- `zoom`: Gentle slow push-in (`1.04x–1.08x`) during `escalation` or `payoff` beats.
- `sfx`: Subtle `click` / `whoosh` at `-20 LUFS` to punctuate beat transitions.
