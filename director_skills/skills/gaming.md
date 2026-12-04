---
name: gaming
title: Gaming
description: High-clarity vertical edits of gameplay, streamer reactions, competitive outplays, funny failures, and mechanical highlights that preserve the decisive game information and the authentic reaction.
tags: [gaming, gameplay, streamer, esports, competitive, reaction, facecam, outplay, clutch, funny_moment, fortnite, fps, battle_royale]
priority: 27
default_weight: 0.10
component_hints: [caption_style, add_scene_node, add_track, zoom, add_transition, add_audio_cue, sfx]
---

## Prompt
Turn the source into one immediately understandable gaming moment: a boast that gets punished, an outplay, a clutch, a mechanical flex, a funny misunderstanding, or a reaction with a clear cause. The gameplay must remain readable enough that a viewer can see what happened, while the facecam, voice chat, and captions explain why it matters. Preserve the real sequence and let the source reaction deliver the personality.

Choose one layout mode from the material. Use **reaction-led** when the streamer's expression or line is the main event; give the facecam roughly `42%–52%` of the frame and keep the cause visible below. Use **gameplay-led** for an outplay, clutch, fail, or tactical exchange; give gameplay `62%–76%` and keep a smaller facecam above or in a corner. Use **pure highlight** when mechanics are the story; let gameplay occupy `80%–100%`, adding a facecam only if its reaction changes the payoff. Switch layout priority only when control of the moment genuinely moves between gameplay and reaction.

## Rules
- Open inside the event during `0.0s–0.8s`: the boast, challenge, visible threat, strange action, or first decisive input. Never begin with a logo, queue screen, long inventory setup, or editor-written recap when the source can hook directly.
- Shape the clip as `premise -> pressure -> decisive play/failure -> reaction -> button`. For compilations, each mini-beat must complete this arc and the strongest beat should close the clip.
- Preserve competitive truth. Never reorder kills, deaths, reactions, voice chat, score changes, or player actions to manufacture a smarter play, worse mistake, or stronger reaction.
- Pick exactly one primary mode—reaction-led, gameplay-led, or pure highlight—before laying out the frame. Do not default to an equal split when one view clearly carries the story.
- Keep the decisive game information visible: crosshair, opponent, character, objective, inventory choice, health/armor, score, minimap, elimination feed, or interaction prompt. Reposition or shorten captions before covering relevant HUD.
- For horizontal source, crop gameplay around the active target or objective, not the geometric center. Use a fit/blur background or extended canvas when a center crop would hide enemies, teammates, UI, or spatial context; never stretch the game image.
- In a stacked facecam/gameplay layout, keep the dividing line stable through an action sequence. Allow a quick priority swap for a major reaction, then return to gameplay before the next input matters.
- Use facecam punch-ins of roughly `1.08x–1.22x` for one real reaction, realization, or overconfident line. Do not continuously zoom the face or add shake to ordinary speech.
- Caption only the words needed to follow the premise, comms, and reaction. Use `1–4` words per cue, heavy white type with a thick dark outline, and at most one emphasis color for the current name, verb, score, or reversal.
- Keep captions in the gap between facecam and gameplay, or in a HUD-safe upper/lower band chosen per game. Move captions dynamically when the kill feed, interaction prompt, inventory, or crosshair becomes important.
- Use player or speaker colors only when multiple voices would otherwise be confusing. Hold the mapping for the full clip; do not rainbow-color every word.
- Preserve useful embedded text such as player names, score, objective, elimination notice, or a short creator watermark. Remove duplicate subtitles, unrelated chat, and clutter that competes with the play.
- Let gameplay run continuously through a mechanical sequence. Cut aggressively around waiting, menus, looting, resets, and dead travel, but never remove inputs needed to understand positioning, aim, timing, or cause and effect.
- Use direct cuts and snap reframes by default. A freeze frame, speed ramp, slow motion, or replay is allowed once for the decisive play or comic failure; keep replay/slow-motion inserts around `0.4s–1.5s` and label a replay when ambiguity is possible.
- Do not use reaction memes, stock GIFs, or unrelated cutaways while a decisive input is happening. A short source-relevant meme insert may bridge dead time in a comedy compilation, but it must not replace the actual payoff.
- Keep source voice, game audio, and comms primary. Duck music under speech and reduce it further during footsteps, shots, engine cues, countdowns, or other sounds the viewer needs to understand the play.
- Add SFX only for a real event: one impact on the decisive hit/fail, one UI click on a meaningful selection, or one short sting on the reaction. Avoid stacking bass hits, whooshes, meme sounds, and screen shake on the same beat.
- End immediately after the final reaction, elimination/result screen, punchline, or one short celebration beat. Do not trail into the next queue, lobby, explanation, or generic follow request.
- Preserve fair context around embarrassment, trash talk, and mistakes. Do not loop or distort a reaction to make a player appear angrier, less skilled, or more humiliated than the source supports.

## Component Hints
- `caption_style`: Bold outlined captions with `1–4` words per cue, one emphasis color, speaker consistency, and per-game HUD avoidance.
- `add_scene_node`: Build stable facecam/gameplay stacks, a minimal replay label, score or player-name callouts, and masks for irrelevant chat or duplicate captions.
- `add_track`: Keep gameplay, facecam, embedded UI, captions, replay, music, source comms, and SFX independently controllable.
- `zoom`: Track the active enemy/objective in gameplay or punch into one authentic facecam reaction; never use continuous random zooms.
- `add_transition`: Prefer direct cuts and snap layout swaps; reserve one freeze, replay, slow-motion beat, or speed ramp for the decisive moment.
- `add_audio_cue`: Preserve game information and comms, duck music under speech, and create a brief dip before a clutch, fail, or reveal when the source supports it.
- `sfx`: One restrained hit, UI click, replay cue, or reaction sting aligned to a real on-screen event.
