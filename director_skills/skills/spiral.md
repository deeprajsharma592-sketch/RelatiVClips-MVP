---
name: spiral
title: Spiral
description: Violet-green glass ribbon art direction with luminous trails and compact cards layered behind a speaker.
tags: [spiral, ribbon, glass, violet, neon, cards, tech, creator, talking_head]
priority: 20
default_weight: 0.07
component_hints: [add_scene_node, add_track, blur_scale, popup, caption_style, sfx]
---

## Prompt
Place the speaker inside a dark luminous world crossed by one continuous translucent ribbon. The ribbon may pass behind the body and carry compact glass cards, creating depth without turning the frame into a dashboard. Use near-black, violet, and electric chartreuse with soft bloom, sharp white type, and generous empty space.

## Rules
- Use one primary ribbon path with a broad S-curve; never fill the frame with multiple unrelated neon trails.
- Keep the ribbon behind the face and captions, and limit bloom so text edges remain crisp at phone size.
- Attach at most two glass cards at a time; each card gets one short label and optionally one real number.
- Use a modern sans with lowercase or sentence case for cards and one larger `72px–120px` keyword for emphasis.
- Animate the ribbon as a smooth `0.7s–1.4s` travelling reveal and cards with `0.28s–0.42s` blur/scale entrances.
- Pair motion with soft electronic swells or glass ticks; avoid heavy impacts that fight the floating material.

## Component Hints
- `add_scene_node`: Create ribbon curves, glows, glass panels, labels, and accent dots.
- `add_track`: Keep ribbon, cards, source, and captions independently timed.
- `blur_scale`: Frosted-card entrance with a small depth shift.
- `popup`: Compact glass fact card anchored to the ribbon.
- `caption_style`: White lower captions with a violet or chartreuse keyword accent.
- `sfx`: Airy riser, glass tick, or soft synth pulse synchronized to material reveals.
