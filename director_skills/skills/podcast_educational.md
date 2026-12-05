---
name: podcast_educational
title: Podcasts & Educational
description: High-retention vertical edits of podcasts, interviews, banter, and educational insights combining active-speaker framing, reaction holds, proof B-roll, topic banners, and concise motion graphics without crowding faces or altering meaning.
tags: [podcast_educational, podcast, podcasts, educational, education, interview, insights, banter, hot_take, reaction, host_guest, multi_speaker, knowledge]
priority: 26
default_weight: 0.10
component_hints: [search_assets, register_asset, add_scene_node, add_track, caption_style, editorial_callout, zoom, add_transition, add_audio_cue, sfx]
---

## Prompt
Turn a long-form podcast, interview, or educational explanation into one self-contained vertical short built around a bold claim, sharp question, confession, funny turn, or counter-intuitive insight. Every camera switch, reaction hold, caption cue, B-roll insert, and motion graphic must either clarify the point, prove a claim, or land the emotional or comedic payoff. Preserve conversational truth and speaker intent; never invent statistics or splice statements into a misleading hot take.

Choose one primary mode from the source material. Use **banter / reaction** for comedy, storytelling, or host-guest exchanges driven by timing (`setup -> unexpected turn -> reaction hold -> button`); cut cleanly on speaker turns or use a split stack (top `45%–52%` visual reference, bottom `48%–55%` side-by-side host and guest crops) when simultaneous reaction and context carry the joke. Use **reference / story** when an anecdote names specific people, films, props, or moments; anchor on the speaker close-up and insert concise visual proof or cultural references before snapping back to the speaker's gesture or punchline. Use **insight / educational** for expert breakdowns, economic or career claims, and "hard lines"; open on the thesis, use a persistent concise topic pill and an optional early guest credential tag, and alternate every `1.5s–3.5s` between tight speaker framing and documentary B-roll with clean single-metric or trend overlays.

## Rules
- Open within `0.0s–1.2s` directly on the bold claim, sharp question, confession, or absurd premise; never begin with a podcast theme song, greeting, housekeeping, or logo bumper.
- Shape the clip to a complete arc: `hook claim -> supporting context or escalation -> proof, reversal, or punchline -> reaction or takeaway button`. End immediately once the final thought, qualifier, or laugh lands; never cut mid-qualifier (`"so what I learned was..."`) or trail into small talk.
- Preserve conversational and factual accuracy. Never reorder dialogue, cut away a crucial qualifier that reverses a claim's meaning, or fabricate metrics, headlines, or guest credentials.
- Select one primary mode—**banter / reaction**, **reference / story**, or **insight / educational**—before laying out the frame. Do not bury dry comedy banter under constant stock video or leave a dense data argument on a static talking head.
- Reframe horizontal wide or multi-camera podcast shots for `1080x1920` around faces, eyes, hands, and microphones; keep heads clear of the top safe margin (`top >= 115px`) and never stretch video.
- In banter or two-person interviews, cut on speaker turns and hold `0.6s–1.5s` on genuine listening disbelief, silence, or laughter. Use a top-reference / bottom two-speaker split (`45%–52%` top, `48%–55%` bottom) only when both the subject photo/clip and two simultaneous reactions are needed to sell the moment.
- In insight/educational mode, change the visual state every `1.5s–3.5s`: speaker close-up, documentary or archival B-roll, single-metric/trend graphic, then back to the speaker for the conclusion.
- Frame landscape (`16:9` or `4:3`) B-roll or archival inserts in a centered letterbox plate or darkened/blurred backdrop so important action or labels are not awkwardly cropped out; skip decorative stock B-roll during calm aphorisms or rapid banter.
- Use a persistent **topic banner/pill** (`<= 7` words on one high-contrast line) and an optional `2s–4s` **speaker credential label** (role/title from the source) only when the topic or speaker expertise sharpens the hook.
- Reduce graphic overlays over B-roll or plates to one clear visual signal: a large metric (`76px–160px`, such as `93%`, `5% TO 7%`, or `80x`), a single directional trend arrow/line, or a short key phrase (`<= 6` words). Keep hero-to-caption scale `>= 3:1` and place all overlays within the `1080x1920` safe zone (`65px–1015px` x, `115px–1498px` y).
- Caption spoken dialogue in bold sans-serif using `1–4` words per cue (max `2` lines) in the lower-middle safe band (`y ≈ 58%–68%`) or along a split-panel divider so mouths, eyes, and mics stay uncovered. Highlight at most `1` focal word, entity, or number per cue, and stack captions cleanly above or below any persistent topic pill without collision.
- Use consistent speaker caption colors only during rapid cross-talk where speaker identity would otherwise blur; otherwise hold one unified caption palette across the clip.
- Use hard cuts by default and restrained `1.04x–1.12x` push-ins on surprising statistics, claims, or punchlines; avoid continuous floating zoom or unmotivated camera shake on ordinary dialogue.
- Reserve a brief desaturated/grayscale freeze or reaction zoom (`0.4s–1.2s`) strictly for a comedic stunned-reaction ending button, never mid-explanation.
- Keep spoken voices primary (`-16 LUFS`) and preserve natural comedic pauses, breaths, and genuine laughter rather than cutting out every silence. Duck ambient or lo-fi music to `-30` to `-34 LUFS` under speech, or omit music altogether when raw silence carries the banter.
- Add sparse, subtle SFX (`whoosh`, muted `pop`, soft `click`, or low `sting` at `-20` to `-18 LUFS`) only on B-roll switches, stat reveals, credential entrances, or the final comedic reaction button.
- Use RelatiV branding or clean unmarked edits; never copy a third-party podcast watermark, sponsor bumper, or channel end-card.

## Component Hints
- `search_assets`: Locate exact named people, cultural references, historical footage, or documentary B-roll matching the current spoken beat.
- `register_asset`: Record source identity and usage metadata for external archival footage, reference photos, or documentary B-roll.
- `add_scene_node`: Build split-screen reaction stacks, letterboxed B-roll plates, persistent topic pills, speaker credential tags, and single-metric trend overlays.
- `add_track`: Keep primary speakers, reaction views, reference B-roll, topic/credential overlays, captions, music, and SFX independently controllable.
- `caption_style`: Bold `1–4` word kinetic captions in the lower-middle safe band or split seam with single-keyword emphasis and topic-pill clearance.
- `editorial_callout`: One large metric, directional trend visual, or `<= 6` word quote callout per educational beat.
- `zoom`: Subtle `1.04x–1.12x` push-ins on numbers, thesis turns, and punchlines without continuous random zoom.
- `add_transition`: Direct cuts by default; brief grayscale/freeze reaction button reserved only for comedic endings.
- `add_audio_cue`: Keep speech primary (`-16 LUFS`), preserve natural pauses and laughter, and duck quiet underscore to `-30` to `-34 LUFS`.
- `sfx`: Sparse `whoosh`, muted `pop`, `click`, or comedic sting aligned to B-roll transitions and key reveals.
