---
name: aeos
title: AEOS / Aevy-Style Editorial
description: Presenter-led short explainers that turn a surprising business, policy, or culture claim into a fast evidence-backed editorial story.
tags: [aeos, aevy, editorial, explainer, business, policy, culture, evidence, presenter, news]
priority: 30
default_weight: 0.10
component_hints: [add_scene_node, search_assets, register_asset, editorial_callout, caption_style, add_transition, zoom, sfx]
---

## Prompt
Build a presenter-led vertical explainer around one surprising claim. Open on the speaker with the tension already visible, then alternate between direct-to-camera delivery and full-frame evidence: source excerpts, documentary B-roll, product or place cutouts, maps, and simple data graphics. Every visual must either prove the narration, make an abstract relationship concrete, or reset attention. Use RelatiV branding rather than copying a reference channel's logo or exact identity.

The dominant visual system is editorial paper: warm white or pale gray, faint grid or newsprint texture, black type, and one saturated accent family chosen for the topic. A louder collage mode—cutouts, duotone photography, marker arrows, colored fields, and high-contrast label boxes—may be used for the hook or a high-energy section, but it must remain evidence-led rather than decorative.

## Rules
- Start with a complete question, contradiction, or surprising claim in the first `0.0s–1.5s`; show the presenter or the subject itself immediately, never a logo sting.
- Structure the argument as `hook -> why this is surprising -> 2–4 proof beats -> implication/payoff`; each proof beat must introduce new evidence rather than restating the narration.
- Alternate visual modes every `1.2s–3.5s`: presenter, evidence/B-roll, presenter, then graphic or source. Allow a longer hold only when a source excerpt or chart needs reading.
- Keep the presenter large and clean against a simple background. Use direct cuts and occasional `1.04x–1.10x` punch-ins to intensify delivery; do not decorate every sentence with camera motion.
- Treat screenshots as proof: crop to the relevant passage, keep the publisher or source context visible, highlight only the exact line being discussed, and never invent headlines, quotes, or statistics.
- Reduce each data beat to one comparison. Prefer a large number, a 10- or 20-unit dot grid, a before/after pair, a short bar comparison, or one labeled map; show the denominator and unit when they matter.
- Use one dominant object or cutout per graphic scene with at most two supporting elements. Add paper shadow, halftone, outline, underline, or marker arrow only when it clarifies the relationship.
- Use a bold neutral sans for captions and labels, with an editorial serif reserved for a large number, place, person, or chapter word. Keep display text to `1–6` words and labels to one line.
- Caption spoken phrases in the lower-middle safe band using `1–4` words per cue, white or black with a strong outline/plate. Highlight only numbers, entities, or the current contrast word.
- Prefer hard cuts, snap scales, short directional wipes, paper slides, and `0.18s–0.35s` object entrances. Avoid glass UI, neon trails, slow cinematic dissolves, and continuous floating motion.
- Use a quiet rhythmic music bed under the voice. Add short clicks, paper hits, whooshes, or low impacts only for proof reveals, large numbers, and major argument turns.
- End on the consequence, reversal, or viewer-relevant takeaway. Do not spend the final seconds on a generic recap or copied call-to-action.

## Component Hints
- `add_scene_node`: Build paper/grid stages, cutouts, maps, source crops, marker annotations, dot grids, and large-number scenes.
- `search_assets`: Find the exact company, person, place, product, event, or documentary action named in the current proof beat.
- `register_asset`: Preserve the source identity and usage metadata of every external proof or B-roll asset.
- `editorial_callout`: One high-signal claim, number, place, or entity per scene; it must advance the argument.
- `caption_style`: Compact word-timed captions with a heavy outline or solid plate and selective keyword emphasis.
- `add_transition`: Direct cut by default; use a paper slide, directional wipe, or snap replacement only when the relationship benefits.
- `zoom`: Presenter punch-ins and evidence crop pushes, normally `1.04x–1.10x` and tied to a verbal stress.
- `sfx`: Short editorial click, paper hit, whoosh, or restrained low impact aligned to a proof reveal.
