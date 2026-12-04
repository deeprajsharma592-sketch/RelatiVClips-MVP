---
name: irl_streaming
title: IRL Streaming
description: Fast vertical edits of spontaneous live-stream interactions that preserve context, reactions, overlapping personalities, and the authenticity of the captured moment; not for gameplay-led gaming edits.
tags: [irl_streaming, streaming, livestream, reaction, spontaneous, social, prank, streamer, live]
priority: 28
default_weight: 0.10
component_hints: [caption_style, add_scene_node, add_track, zoom, add_transition, add_audio_cue, sfx]
---

## Prompt
Turn an unscripted stream moment into a clear social sequence without sanding away what made it feel live. Establish who is present and what is happening, preserve the line or action that triggers the moment, hold long enough to read the real reaction, then land on the response or visual payoff. The edit should feel immediate and funny or tense because of the people—not because unrelated graphics were added.

Reframe the source actively for vertical viewing. Follow the current speaker, the person receiving the line, or the physical action that controls the moment. Use split-screen only when two simultaneous views are necessary, such as streamer reaction plus remote action. Preserve stream UI, chat, or alerts only when they explain or change the interaction.

## Rules
- Open on the triggering line, surprising visual, or reaction within `0.0s–1.0s`. Keep the minimum preceding context needed to understand why it matters; do not add a narrator recap when the source can explain itself.
- Shape the moment as `micro-setup -> trigger -> reaction hold -> response/escalation -> button`. Do not cut directly from trigger to outcome and erase the hesitation, confusion, laughter, or eye contact that sells the moment.
- Preserve conversational causality. Never reorder dialogue, splice separate statements into a new meaning, or hide a response that materially changes how the interaction should be understood.
- Follow the active subject with vertical reframing rather than leaving everyone tiny. Keep faces, hands, phones, and the relevant object visible; avoid crops that remove the physical cause of a reaction.
- For horizontal source, use a tracked center crop when one subject dominates. Use a blurred or extended background when the important action needs the full source width; never stretch footage.
- Use a two-panel stack only when action and reaction are simultaneous and both are essential. Give the more important view roughly `58%–68%` of the frame and switch priority when control of the moment changes.
- Keep raw handheld motion and ordinary exposure changes when they communicate live presence. Stabilize only distracting jitter, and do not apply a cinematic grade that makes separate cameras look falsely identical.
- Caption dialogue in uppercase or heavy sentence case using `1–4` words per cue, a thick outline, and a consistent color per speaker. Maintain the same speaker-color mapping for the entire clip.
- Use stage-direction captions such as `*LAUGHS*`, `*CONFUSED*`, or `*NOTICES*` only when the nonverbal beat would otherwise be missed. Do not label every facial expression.
- Keep captions near the lower-middle safe band but move them away from mouths, phones, hands, and embedded chat. Never cover the object or person being discussed.
- Preserve stream chat, viewer counts, donation alerts, and usernames only when they cause or clarify the moment. Crop, mask, or blur unrelated UI, private messages, addresses, license plates, and bystanders who are not part of the interaction.
- Prefer source cuts, tracked reframes, and short punch-ins. Reserve freeze frames, replay, micro-shake, or a fast zoom for one decisive reveal or reaction; do not stack them on ordinary dialogue.
- Keep natural room tone, laughter, crowd noise, and cross-talk. Use music lightly or not at all; never bury the live voices or remove the silence before a reaction.
- Add SFX only to support an existing action or one major reaction. Avoid meme-sound chains that replace the source's own comedic timing.
- End immediately after the final reaction, reversal, exit line, or physical payoff. Do not overstay with a recap once the social moment has landed.
- Do not intensify harassment, dangerous behavior, humiliation, or conflict through deceptive repetition or framing. Preserve enough context to avoid making a person appear more threatening, impaired, or foolish than the source supports.

## Component Hints
- `caption_style`: Speaker-colored, word-timed captions with heavy outline plus rare nonverbal stage directions.
- `add_scene_node`: Add privacy masks, speaker labels, restrained reaction callouts, or a split-screen frame only when needed.
- `add_track`: Keep source cameras, reaction views, captions, privacy masks, UI, and audio independently controllable.
- `zoom`: Track the active speaker or decisive physical detail; use one stronger punch-in for the payoff.
- `add_transition`: Direct cuts by default, with rare freeze/replay or snap reframe for the decisive beat.
- `add_audio_cue`: Preserve source audio as primary; add only a quiet bed when it genuinely helps continuity.
- `sfx`: One restrained hit, whoosh, or replay cue tied to an existing reveal or reaction.
