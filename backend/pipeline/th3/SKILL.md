---
name: th3
description: >-
  RelatiV TH3 ("Joseph Premium Reels") talking-head short-form skill for
  RelatiV Edit / Remotion. Reverse-engineered frame by frame from Joseph |
  Video Editing's "How to Edit Premium Instagram Reels Using ONLY Claude!
  (Full Breakdown)" (7g9Qm1e00zU) and its embedded final reel: two-font
  hierarchical captions (Creator Display + Apple Garamond), blue diamond
  chapter listicles, glass UI pop-ups/counters, three-part hooks, blueprint
  blue full-screen scenes (quote, social proof, rings, chart, raw→edit,
  kinetic words), exact transitions, textures, patterns and sound workflow.
  Use for premium speaking-head Instagram Reels, TikTok or Shorts in the
  Joseph/TH3 style.
---

# TH3 · RelatiV Edits Premium Reels (Joseph Style)

Canonical production skill for Joseph's **premium Instagram Reels** look, reverse-engineered from `7g9Qm1e00zU` (18:22 tutorial) and the complete embedded final reel at **950.0–1001.6 s** (15 scenes, 51.6 s, 216 WPM). Read in this order:

1. `references/visual-spec.md` — measured hex tokens, 1080×1920 geometry, typography, component dimensions, animation frame counts, transition grammar, audio defaults, quality gates.
2. `references/study.md` — content-science evidence: 5-key tutorial lessons, training/live-edit workflow, frame-verified final-reel cut sheet, transitions, textures/patterns, source map, uncertainties. `references/reference-reel-cut-sheet.csv` is the machine-readable scene map.
3. `references/lookbook.md` — scene archetypes, component recipes, surfaces/patterns library, sourcing rules, do/don't.
4. `references/planner.md` — trusted planner system message, allowed JSON schema, speech→scene routing, sound-cue pass, revision/QC workflow.

**Scope guard:** the tutorial's outer YouTube canvas (vertical blue-streak wallpaper, side callout diagrams, "KEY 1" labels, horizontal host framing, phone bezel) is **not** part of the reel style. Reels are full-bleed 1080×1920. The five keys explicitly taught in the video are the source of truth; the final reel is the calibration reference.

---

## The 5 keys (non-negotiable)

1. **Captions** — A-roll broken into thirds; lower third gets **darken + blur**; crisp caption sits in that box. Use two fonts: **Creator Display** sans for regular text and **Apple Garamond** script/serif for the 1–2 highlighted words. Place hero/script words first, then fit supporting words around them. Animate with **pop-up blur fade-in** (opacity + scale + blur from low opacity), word by word; exit with short blur/fade. Fallback fonts: Inter + EB Garamond Italic/Playfair Italic; record substitution.
2. **On-screen UI listicles** — blue rounded **rhombus** with slight blue/purple gradient, thin outer stroke, centered white number. Pop in with a blur/scale fade. Reuse the same diamond with chapter text every time a chapter is announced or called back (3-step row early, then chapter lockups).
3. **On-screen UI pops & counters** — match the spoken context: **Before/After** pair + clean thin arrow; **UI pop-up** (glass notification card with logo, text, amount/state, counting to exact value); **circular timer/counter ring** (track + colored arc + center number); **blurred list card** revealing rows one at a time.
4. **Engaging hooks** — three-piece formula **Speaker + Text + Visual**. Speaker visible with **eyes aligned to upper third**; text names what makes the viewer stop; visual supports the hook (result notification, timer, three-step diamonds). Plan the hook from the viewer's perspective first.
5. **Full-screen animations** — the main body of the edit (~half runtime): **listicle animations** (timeline, UI chapter cards, text, sliding cards); **full-screen scenes** (real profile/UI/screenshots filling the scene); **full-screen text** (flat high-contrast blue or white with single bold kinetic words/phrases); **out-of-screen zooms** (blur/scale out of A-roll into blue canvas/new elements). Blue scenes use the signature blue gradient + soft diagonal light shafts + faint blueprint grid + vignette; flat kinetic scenes use solid blue `#2A78C8` or white `#FFFFFF` with no texture.

---

## Core rhythm & style laws

- **Reference mix:** A-roll ≈ 41%, B&W tracking ≈ 6%, blue/flat full-screen ≈ 52%; median scene ≈ 2.9 s; 180–230 WPM. Start on A-roll; use A-roll for hook promise, chapter announcements, bridges, quotes/turns; blue full-screen for explanation, proof, comparisons, scale, transformation; flat kinetic for rapid emphasis ladders; B&W close-up for a problem/tension twist.
- **Cut grammar:** hard cuts on spoken words; A-roll→blue uses a short **out-of-screen blur/zoom** (with a white card cue); blue pans use **directional motion blur**; raw→edit uses **arrow draw → card exits left → new card enters right**; blue→A-roll is a **hard cut**. No routine flashes, shakes, spins, glitches or decorative wipes.
- **Restraint:** one focal idea per beat; generous blue negative space; white accents may glow softly; no paper grain/noise, no doodles, no particles, no rainbow text. Color is blue/white/dark ink, with brand-native accents only inside UI mock cards (Stripe purple/green, Instagram gradient, alert red for chart mismatch).
- **Ground truth:** every number, stat, quote, name, brand, screenshot or result shown must match the transcript or an approved asset. Missing proof → stay on A-roll or use a neutral procedural component and flag review. Mock DM/notification stacks are allowed only as clearly illustrative payoff (generic names), never as real client proof. Never invent a CTA.
- **Human plans, AI executes:** the editor owns content psychology and what each scene accomplishes; the planner/renderer maps it to TH3 vocabulary and exact speech timing. Do not hand the narrative to AI.

---

## Production workflow

1. **Raw cut + word timing first.** Get a rights-cleared source and word-level timestamps on the final speech cut (30 ms breathing pad, no overlapping words). Remove silences/bad takes with tight cuts; verify joins by listening.
2. **Editorial plan before styling.** Build a planning doc: script lines on the right, edit plan on the left. Optionally ask for four on-style scene designs per line, then the human chooses/directs from the viewer's perspective (~15 min). Mark the hook promise/tension, 2–4 chapters/steps, proof/examples, and closing payoff.
3. **Write TH3 plan JSON.** Follow `references/planner.md` and `references/visual-spec.md`; partition words into contiguous runs; use only allowed layouts/kinds; one hero caption treatment per beat; assign approved asset IDs only where required. Validate with `python3 scripts/check.py references/input.json references/example.json` from this skill folder (or with your job's input/plan paths).
4. **Build in RelatiV Edit / Remotion.** Implement only the planned scenes and components; load fonts/fallbacks; resolve assets server-side; frame timing from word indices; keep 1080×1920@30. Never pass model-generated code into a renderer.
5. **Draft + scoped revisions.** Watch muted for causal clarity, then with speech for sync. Fix with discrete notes (speed/easing, scale, remove icons, smoother zoom, blueprint-grid graph, one-line kinetic fix). Recheck overflow, glyph boxes, safe zones and asset truth after each pass.
6. **Sound design last.** After visuals lock, write the sound cue sheet (event, frame/time, cue family, gain/note); add licensed SFX then music; keep voice dominant; check loudness/peaks; export master. Do not put sound IDs in the visual plan.
7. **Report honestly.** List actual checks run, assets/fonts used or substituted, missing-proof/review flags, and whether the final export was reviewed at phone size muted and with sound. A valid plan is not a render.

---

## Quick rules of thumb

- Eyes at ~30–34% height; caption block ~56–66%; single UI area ~68–80%; notifications can extend lower but are non-critical.
- Caption large hero: 64–76 px sans bold or 76–92 px serif italic; support 36–44 px; max 2 lines, ≤ 8–10 words.
- Blue diamond ~70–84 px, thin outer stroke, white number 30–38 px.
- Stripe/glass card ~68–72% width, radius 20–24 px, dark blur tint, count to exact figure in ~8–12 frames.
- Blue gradient: `#2D7BCC` base, `#5698DB` rays, `#2768B6` deep; grid ~72–78 px at 6–10% white. Flat blue `#2A78C8`; flat white `#FFFFFF` with `#2B79C7` type.
- Caption pop: 8–12 frames, blur 10→0, scale 0.90→1.02→1; token stagger 2–4 frames; exit blur 4–6 frames.
- Out-of-screen zoom: ~8–12 frames blur/scale; rail pan ~0.3–0.5 s; raw→edit total ~1.3 s.
- Kinetic word: one word/phrase per spoken beat, 0.15–0.55 s, hard swap; blue↔white inversion for contrast.
- If a visual could accompany any sentence in the clip, it's decoration: replace it with A-roll or the exact mechanism.

---

## Local files

- `references/visual-spec.md` · measured tokens/geometry/components/motion
- `references/study.md` · frame-by-frame content-science analysis & tutorial evidence
- `references/lookbook.md` · scene archetypes, recipes, surfaces/patterns, sourcing
- `references/planner.md` · planner system message, JSON contract, sound pass, QC
- `references/reference-reel-cut-sheet.csv` · 15-scene final-reel cut map
- `references/input.json`, `references/example.json` · synthetic example fixture
- `scripts/check.py` · structural/timing validator for TH3 plans
- `agents/openai.yaml` · interface metadata
