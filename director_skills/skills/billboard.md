---
name: billboard
title: Billboard
description: Giant phrase-by-phrase words composited behind a clearly isolated talking-head subject.
tags: [billboard, depth, text_behind, hero_text, subject_cutout, talking_head, speaker, punchy]
priority: 24
default_weight: 0.08
component_hints: [hero_text, matte_ranges, text_behind, caption_style, zoom, sfx]
---

## Prompt
Turn each important spoken phrase into a bold editorial billboard: one enormous word sits behind the speaker while the foreground cutout stays crisp. The word is the set, not a subtitle. Keep the source environment visible enough to preserve identity, use a restrained neutral or acid accent palette, and let the subject overlap the letterforms so the depth reads immediately.

## Rules
- Choose one concrete word per phrase, normally 3–10 letters; do not mirror the full transcript as giant text.
- Set the word in a heavy grotesk at `190px–300px`, tightly tracked, and allow it to crop at the side edges while keeping its readable core inside the safe zone.
- Build every treatment as background/source plate -> `hero_text` -> enabled `matte_ranges` foreground; skip the word if the matte is unstable around the face or hands.
- Replace the word on phrase boundaries with a `0.18s–0.30s` scale/blur snap, then hold it still; avoid continuous bouncing.
- Keep ordinary captions small and in a separate lower band, or suppress them while the billboard word is on screen.
- Use at most one low boom or short whoosh per word change and reserve punch-in zooms for the hook and payoff.

## Component Hints
- `hero_text`: Oversized single-word set piece placed around `y=30%–48%` behind the subject.
- `matte_ranges`: High-confidence speaker mattes spanning only the billboard phrases.
- `text_behind`: Three-layer compositing order that creates the signature subject overlap.
- `caption_style`: Compact lower-safe captions with no competing large emphasis.
- `zoom`: Phrase-opening `1.04x–1.09x` punch-in on the source layer.
- `sfx`: Sparse low boom or clean whoosh aligned to a word replacement.
