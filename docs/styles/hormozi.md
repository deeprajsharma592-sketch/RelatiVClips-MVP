---
name: hormozi-style
description: Build the "Hormozi-style" short-form edit in Hyperframes for RelatiV clips: big bold 1-3 word captions with a highlighted key word, pop-in text animation, punch-in zooms, a small shake on the hook, and matched SFX. Use this skill whenever the task is to caption, style, animate or render a RelatiV clip in the Hormozi look, to add punchy word-by-word captions, emphasis-colour captions, or "make it look like a Hormozi / business-shorts edit", even if the user does not say "Hormozi". Reads the shared edit JSON and outputs a Hyperframes composition.
---

# Hormozi-style skill (first try)

Goal of the first try: one clean, deterministic style template that turns
`edit.json` + a clip into a finished 9:16 short. Do not build anything outside
the scope below until this works end to end.

## Scope of the first try

IN: captions (1-3 words), emphasis colour, pop-in animation, punch-in zooms,
hook shake, SFX hits, caption safe zones, contact-sheet check.

OUT (later): text-behind-person, b-roll, meme popups, other styles, style
cloning, GUI wiring. Layout and cropping come from `layout_segments` (produced
by the vision agent); this skill only renders them.

## Step 0: use what already exists

1. Install the skills: `npx skills add heygen-com/hyperframes --full-depth --yes`
   and `npx skills add greensock/gsap-skills`.
2. Read the Hyperframes skill for the exact composition syntax (data
   attributes, tracks, timing). Do not guess the syntax from this file.
3. Check the Hyperframes registry for an existing caption or text-animation
   block (`hyperframes add`) and reuse or adapt it before writing your own.
4. Record what you reused and its licence in `docs/oss-decisions.md`.

## Inputs

`edit.json` (shared contract). The fields this skill uses:

- `captions[]`: `{t0, t1, words[], emphasis[], anim}` where `emphasis` is a list
  of word indexes inside that caption group.
- `fx[]`: `{t, type: "shake" | "punch_zoom", intensity, dur, seed}`
- `sfx[]`: `{t, id, lufs}`
- `layout_segments[]`: layout type and crop keyframes (render only, do not alter)

If `captions` has no grouping yet, group words yourself (rules below).

## Style parameters (the style IS this JSON)

Keep every tunable value in `style.json` so the same template can later be
driven by the "copy a video format" analyzer. These are starting values, tune
them against 3-5 reference Hormozi-style clips.

```json
{
  "name": "hormozi",
  "canvas": [1080, 1920],
  "font": {"family": "Montserrat", "weight": 800, "uppercase": true, "size": 104, "line_height": 1.05},
  "text": {"fill": "#FFFFFF", "stroke": "#000000", "stroke_width": 10, "shadow": "0 6px 0 rgba(0,0,0,.35)"},
  "emphasis": {"colors": ["#FFE600", "#00E676"], "scale": 1.08},
  "words_per_group": {"min": 1, "max": 3, "max_chars": 18},
  "position": {"y_center_pct": 62, "max_width_pct": 88},
  "anim": {"in": "pop", "in_dur": 0.18, "ease": "back.out(1.7)", "out": "cut", "stagger": 0.0},
  "zoom": {"punch_scale": 1.08, "dur": 0.2, "ease": "power3.out", "every_sec": [2.5, 4.5]},
  "shake": {"hook_only": true, "intensity": 0.5, "dur": 0.25, "decay": "expo.out"},
  "sfx": {"pop_gain_db": -22, "whoosh_on_layout_change": true, "max_per_sec": 0.7, "hook_lufs": -16}
}
```

## Caption rules

1. Group words into 1-3 word chunks, at most 18 characters, break on natural
   pauses and never split a number from its unit ("$10,000", "30 days").
2. A group appears at its first word's start time and disappears at its last
   word's end time (small hold allowed up to 0.1s). No overlaps. Minimum
   display time 0.25s; merge groups that would flash shorter.
3. One emphasis word per group at most, coloured from `emphasis.colors`
   (alternate colours across groups). Good candidates: numbers, money, strong
   verbs, negatives, the hook's key noun. The LLM supplies indexes; if absent,
   use a simple heuristic (digits/currency first, then longest content word).
4. Text is uppercase, centred, with heavy outline so it reads on any footage.
5. Fit rule: if a group is wider than `max_width_pct`, shrink font size until it
   fits. Text must never touch or cross the frame edge.
6. Keep captions out of the platform UI zone: roughly the bottom 20-25% and a
   side margin. Verify on the contact sheet.

## Animation rules (Hyperframes + GSAP)

Follow the GSAP and Hyperframes skills. Hard requirements:

- Every GSAP timeline is registered **paused** and seekable. Nothing may depend
  on wall-clock time or `Math.random()`. Shake uses seeded noise from `fx.seed`.
- Animate only `transform`, `opacity` and `filter`. No layout properties.
- Fonts and assets are local files, never fetched at render time.
- Pop-in: scale 0.85 to 1.0 with overshoot, plus opacity 0 to 1, over
  `anim.in_dur`. Emphasis word additionally scales to `emphasis.scale`.
- Punch zoom: scale the video container 1.0 to `punch_scale` over `zoom.dur`
  at emphasis beats and roughly every 2.5-4.5s; hold, then ease back at the
  next cut so it alternates tight and wide.
- Hook shake: only in the first 2 seconds, on the hook's key word. Seeded,
  decaying, with a brief blur ramp as fake motion blur.
- Never let two heavy animations overlap on the same element.

Other entrance presets (swipe up/down/left/right, bounce scale, blur scale)
belong to the shared animation library, so implement `pop` as one preset in that
library and read the preset name from `captions[].anim`. Do not hard-code it.

## SFX rules

- Soft "pop" on emphasis words, "whoosh" on layout changes and swipes, a harder
  "hit" on the hook shake. Respect `sfx.max_per_sec`; too many SFX sounds cheap.
- Hook SFX near -16 LUFS; everything else quieter. Music, if used, ducked well
  under the voice.

## Workflow

1. `npx hyperframes init` a project, wire `edit.json` + `style.json` into a
   template (`templates/hormozi/`) and a build script that emits the composition.
2. `hyperframes lint`, then `preview` in the browser and scrub the timeline.
3. Render a short test clip, extract a contact sheet (frames at emphasis beats,
   at the hook, at a layout change, and at the last caption).
4. Check: text inside safe zones, nothing clipped, emphasis colour visible,
   animation present on every group, shake only in the hook.
5. Render twice and confirm the two outputs are identical (determinism).

## Definition of done

- Works on the 6 shared test clips (half-face, no-face, 2-face, 3+ face,
  facecam, fast motion) without clipped text.
- A 30-60s clip renders from `edit.json` with no manual steps.
- Two renders of the same input are identical.
- Changing only `style.json` (font size, colours, zoom cadence) changes the
  look with no template edits.
- Preview in the browser matches the final render (fonts, timing, crop).

## Known unknowns (verify, don't assume)

- Exact font choice: Montserrat ExtraBold is the usual starting point; compare
  against reference clips and check the font licence for commercial use.
- Which parts the registry already covers.
- Whether the final encode step is configurable (hardware encoding) for speed.
