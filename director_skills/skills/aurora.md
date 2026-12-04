---
name: aurora
title: Aurora
description: Gold depth words behind a speaker paired with clean word-timed karaoke captions.
tags: [aurora, gold, depth, text_behind, karaoke, captions, premium, talking_head, speaker]
priority: 23
default_weight: 0.08
component_hints: [hero_text, matte_ranges, text_behind, caption_style, zoom, sfx]
---

## Prompt
Combine a single luminous gold word behind the speaker with compact karaoke captions in front. The gold word establishes the idea; the karaoke line carries the speech. Keep the background nearly black with a faint warm halo so both layers remain legible and the overall feel is polished rather than flashy.

## Rules
- Choose one gold hero word for a hook or major beat, then leave at least `3s` before the next one.
- Set hero words in a refined serif or condensed display face at `180px–280px`; keep karaoke captions in a bold neutral sans at `54px–66px`.
- Render the hero behind a reliable speaker matte and the karaoke captions in front at `y=62%–72%`; never place both in the same reading band.
- Highlight only the currently spoken karaoke word in warm gold; keep the remaining words ivory or soft gray.
- Fade/scale the hero in over `0.28s–0.45s`; advance karaoke highlighting on word timestamps without bouncing every word.
- Use slow source pushes and warm tonal swells; avoid blue neon, hard shakes, or frequent bass slams.

## Component Hints
- `hero_text`: One gold concept word behind the speaker for a major narrative beat.
- `matte_ranges`: Foreground speaker isolation covering each gold-word hold.
- `text_behind`: Background halo -> gold word -> subject -> karaoke captions.
- `caption_style`: Word-timed `karaoke` captions with a single active gold word.
- `zoom`: Restrained `1.03x–1.06x` push across the phrase.
- `sfx`: Warm shimmer or low tonal swell at the hero-word reveal.
