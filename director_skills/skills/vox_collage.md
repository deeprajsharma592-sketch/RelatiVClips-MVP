---
name: vox_collage
title: Vox Collage
description: Camera-free editorial story films built from maps, paper textures, cutouts, labels, and simple charts.
tags: [vox_collage, collage, story, documentary, maps, paper, charts, explainer, no_camera]
priority: 23
default_weight: 0.08
component_hints: [search_assets, register_asset, add_scene_node, add_transition, editorial_callout, sfx]
---

## Prompt
Translate the script into a camera-free editorial film. Construct each beat from one dominant visual idea—map, archival image, object cutout, document, or chart—on tactile paper with printed labels and restrained hand-made marks. The result should feel researched and narrated, not like a slideshow of stock images.

## Rules
- Assign one visual thesis to every semantic beat and change the scene only when the narration changes idea.
- Use sourced or registered assets with clear relevance; never fabricate maps, quotations, documents, or data.
- Build depth from paper shadows, torn masks, and 2–4 stacked elements; preserve at least 20% calm negative space.
- Mix an editorial serif for large place/concept names with a neutral sans for labels and captions.
- Animate with `0.35s–0.7s` paper slides, cutout pushes, line draws, or map pans; avoid generic card grids and UI easing.
- Keep charts simple and truthful: one comparison, one highlighted value, and labels readable for at least `1.5s`.
- Use paper, pencil, stamp, and camera-shutter sounds quietly under narration; never let texture SFX become rhythmic noise.

## Component Hints
- `search_assets`: Find relevant archival, geographic, object, or document imagery for a defined beat.
- `register_asset`: Record every chosen asset before it enters the composition.
- `add_scene_node`: Layer images, maps, paper shapes, rules, labels, and chart marks.
- `add_transition`: Prefer paper wipes, direct cuts, and short dissolves motivated by the story.
- `editorial_callout`: One evidence-led statistic, place, or date per beat.
- `sfx`: Low-level paper slide, pencil, stamp, or shutter accents.
