# SPEC — THE LAST TRANSMISSION

GOAL: After 52 s, a stranger believes RelatiV is the clipper that refuses an incomplete clip, cuts for one creator's taste, and sells clips (not minutes) at 100 / 300 / 1,000 a month; the line they repeat is "your taste comes first."

OUTPUT: HyperFrames, 1920 × 1080, 30 fps, H.264, stereo.

TIME: 52 s = 1560 frames. 120 BPM = 0.5 s a beat = 15 frames a beat. Scenes change on 8-beat bars (4 s): 0 / 8 / 12 / 24 / 40 / 46 bars.

## LOOK

- **Ground**: transmission night `#0A1220`, the real star field at 100% with a flat 22% ink wash (no gradient). Interiors: paper cream `#E8D9B8` walls, ink `#101419` seams, floor teal `#24434C`.
- **Ink**: `#101419`. **Paper**: `#F2E7CA`. **Accent**: `#FFCC00` only on the live signal, the finished clip's sound, the rate card, and the mark. Tower palette borrowed from the real asset: teal `#91DBD7`, pink `#F183A7`, lime `#BADB64`, orange `#D96F32`, cobalt exhaust `#2E5BFF`.
- **Type**: display "Bebas Neue" 400, 104–210 px, tracking +0.015em, line-height 0.88. Labels "Inter Bold" 22–30 px, tracking +0.10em, uppercase. Wordmark "Inter ExtraBold" 86 px, tracking −0.035em.
- **Medium**: a 1970s orbital broadcast service manual — cut paper, screen-printed ink, brass, chipped enamel, 5 px ink outlines, hard 14 px / 0 blur / 22% ink shadows. Halftone dot screens at 14 px pitch. Grain 4%, vignette 7%.
- **Light**: one warm desk lamp in the edit bay, key from upper left; no glow, no bloom, no neon. The tower's cobalt exhaust is the only luminous element and it belongs to the real asset.
- **Camera**: 35 mm flat perspective; 2.5D parallax; one continuous move per world.

## OBJECTS

- **Receiver**: cream enamel cabinet, round speaker grille of 10 px holes, brass VU meter, two knobs, red ON AIR lamp, bent antenna with a ball tip, paper tape slot. Reads without a label.
- **Tape fragments**: torn paper strips, 5 px ink rule, halftone waveform, one phrase each.
- **Studio Tower**: the real `studio-tower.png` (456 × 922), never redrawn.
- **Arc gauges**: four brass dials, HOOK / SETUP / PAYOFF / CLOSER, cream faces, orange needles.
- **Taste console**: three black knobs (TASTE / AUDIENCE / FORMAT), chunky CRT in a cream bezel showing the real `taste-demo.mp4` product UI at 1.6×, six shutter cameras, brass PASS stamp, 9:16 output lens.
- **Rate receipt**: one continuous perforated paper receipt from a brass slot, three sections, stamped prices.
- **Mark**: the real 5-bar + play SVG.

## MOTION

- Camera: `power2.inOut`, 0.8–1.6 s; arrivals `expo.out` 0.45 s; exits `power2.in` 0.25 s; mechanical snaps `power4.out` 0.16–0.22 s.
- Needles: `elastic.out(1, 0.55)` 0.55 s, never idle. Titles land dead still, no drift.
- One hero move a shot; secondary moves 50–70% as far, 100–200 ms later.
- Transitions, each caused by an object: speaker grille → signal tunnel (5.4 s), signal dot → cream flash → tower (10.0 s), tower hatch → teal flood (14.2 s), output lens → the real clip (33.2 s), clip VU bars → end card bars (42.4 s).

## SHOTS

1. **0.0–5.5 Receiver** — frame 0: receiver + caption "AND THEN HE SAID—" cut by the plate edge. Tape extends; caption glitches to "HE WHO?"; antenna jerks; camera pushes into the speaker grille. Sound: static, tape rattle, one sub hit.
2. **5.5–10.5 Trace** — the signal line travels through a tunnel of discarded tape fragments ("SO BASICALLY—", "*LAUGHS*", "WAIT—"). Copy: "Every clipper ships the fragment." → "We trace it back." Camera flies the line; dot flares to cream.
3. **10.5–14.5 Tower** — tower rises through a paper cloud deck over the Earth limb, yellow signal locks to its antenna. Copy: "It came home." → "Where the cut gets made." Camera pushes into the teal hatch; teal flood.
4. **14.5–33.5 Edit bay** — one pan across four workstations. A: dangling strip stamped NO ENDING and dropped. B: complete 4-part strip passes four gauges. C: taste console knobs turn; the real product screen plays. D: six shutters fire, six polaroids drop, PASS stamp. Copy: "No ending? No clip." → "The whole arc. Or nothing." → "Cut for your people." → "Then it checks its own work." Camera pushes through the output lens.
5. **33.5–43 Payoff** — the real delivered clip (`tiktok_clip2`, from 8.0 s) plays at normal speed in the 9:16 receiver screen, with its own audio. The antenna flag pops COMPLETE. Copy: "The whole thought." → "The whole reaction." Camera pulls back; pushes into the VU bars.
6. **43.0–52.0 End** — a paper receipt feeds from a brass slot: 100 / $7.99, 300 / $14.99, 1,000 / $29.99 per month; "CLIPS, NOT MINUTES." Receipt tears off; "YOUR TASTE COMES FIRST." lands; bars lock into the mark + RelatiV + CTA. Hold 3 s.

## FACTS ON SCREEN (traceable)

- 100 / 300 / 1,000 **delivered base clips** per month at `$7.99 / $14.99 / $29.99` — `frontend-next/src/lib/product-facts.ts`.
- Failed jobs and unused reservations refund — same file.
- "Your taste profile captures creative preferences and your intended audience." The film says **your taste / your audience / your format**, never measured analytics or guaranteed views; `product-facts.ts` explicitly separates supplied audience from measured analytics.
- The product UI shown is the real `taste-demo.mp4`; the delivered clip is a real RelatiV output from `clips-for-user/`. No invented screens, no redrawn logo.

## BANNED

- A black void with small elements floating in it; glow, bloom, neon, lens flares, particles.
- Purple/blue gradients, mesh gradients, glass cards; cream + serif + mono caps + numbered labels.
- Three cards in a row; KPI grids; a title over a dimmed screenshot; logo docked in a corner.
- Titles that drift after landing; everything fading and sliding up; the same entrance every scene.
- Claims of measured demographics, connected analytics, or "more views"; any invented UI; any redrawn brand mark.
- A third hard cut: this film is one continuous take with object transitions.

## QA

- 0.0: receiver + broken caption readable as a thumbnail, no logo.
- 2.7: "HE WHO?" lands, antenna tilted, tape torn.
- 8.5: at least 4 tape fragments and the yellow line visible; copy legible.
- 12.0: tower fills ≥40% height, real asset, clouds layered, no glow.
- 16.5: stamp + trapdoor gag reads; strip falling.
- 19.0: four gauges at different angles, strip segmented and labelled.
- 22.5: real product UI legible in the CRT; knobs turned; taste labels.
- 27.0: six shutters/polaroids, PASS.
- 30.0: output lens and 9:16 frame centred; push starts.
- 36.0: real clip playing full height, captions and face visible, audio present.
- 45.0: receipt fully fed; three prices readable; "CLIPS, NOT MINUTES."
- 49.0: claim line; bars begin.
- 51.5: mark + wordmark + CTA, held dead still.
