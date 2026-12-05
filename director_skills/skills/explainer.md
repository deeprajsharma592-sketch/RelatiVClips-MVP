---
name: explainer
title: Explainer
description: Warm paper-board explainers with editorial cards, hand-drawn marks, and clear idea-by-idea progression.
tags: [explainer, education, paper, cards, hand_drawn, tutorial, analysis, story]
priority: 21
default_weight: 0.08
component_hints: [add_scene_node, editorial_callout, popup, add_transition, caption_style, sfx]
---

## Prompt
Explain the script on a warm off-white paper board. Combine a few editorial cards with hand-drawn circles, arrows, underlines, and margin notes so each beat feels actively reasoned through. Use the board as a persistent spatial model: new evidence should extend or revise what the viewer already saw instead of resetting to a fresh template every sentence.

## Rules
- Give each beat one primary card or statement and at most two supporting marks.
- Use charcoal text, warm paper, and one muted accent such as rust, olive, or ink blue; avoid rainbow sticky-note styling.
- Set headlines in a bold grotesk or editorial serif at `76px–130px`; use a neutral sans at `30px–46px` for labels.
- Draw arrows, circles, and underlines over `0.35s–0.7s` after the referenced object appears, not before.
- Move the board with short pans or push-ins between related regions; use a hard cut only for a true chapter change.
- Keep cards on screen for at least `1.5s`, and do not place handwriting behind live captions.
- Use pencil, marker, paper, or soft tap SFX below the voice; no glossy UI pops.

## Component Hints
- `add_scene_node`: Create the paper board, editorial cards, handwritten marks, and labels.
- `editorial_callout`: The one sentence, concept, or metric the current board region explains.
- `popup`: A supporting paper card, never a glass or app-style notification.
- `add_transition`: Board pan, push, direct cut, or paper wipe between ideas.
- `caption_style`: Minimal lower caption track in charcoal or off-white on a quiet strip.
- `sfx`: Pencil draw, marker swipe, paper movement, or muted tap accents.
