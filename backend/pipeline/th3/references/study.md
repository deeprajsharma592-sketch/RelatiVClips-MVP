# TH3 · Frame-by-Frame Content-Science Study

Source: [How to Edit Premium Instagram Reels Using ONLY Claude! (Full Breakdown)](https://www.youtube.com/watch?v=7g9Qm1e00zU) by **Joseph | Video Editing** (`@josephvideoediting`), posted 2026-11-05, 1101.9 s (18:22), 1920×1080 @ 30 fps, 633 English caption segments. Workspace capture: 2026-12-28.

Evidence collected:

- Metadata and timed transcript from **Monid free API** (`sft /free/youtube/video` and `sft /free/youtube/transcript`, $0/call). No paid endpoints used.
- Source video downloaded at 1080p/30 fps. Final embedded reel cropped at `x 700–1220, y 83–1011` (520×928, essentially 9:16) and inspected across 1,576 consecutive frames from 949.5–1002.0 s. All cuts verified by frame-difference spikes plus contact sheets at 0.1–0.15 s around transitions.
- Tutorial layout and demonstration frames inspected from 950+ full frames. Text values come from the timed transcript, cross-checked visually; exact spelling in the final reel is listed in the cut sheet.
- Scope limit: the tutorial exposes **one complete final reel** (950.0–1001.6 s) plus partial demos from Joseph's reference edits in the five-key section. It does not provide his private 14-video reference folder, the 120-image Figma board, or his 200-animation reference library. This study is a reverse-engineered production spec from the public evidence, not a copy of that private pack.
- Audio: tutorial speech and the final reel are mixed; SFX/music stems are not isolated. No claim below treats an inferred SFX choice as a measured stem. Recommended mix levels are clearly marked as defaults to verify.

---

## 1. What the tutorial explicitly teaches

### 1.1 The 5 Keys (source 1:27–4:31)

| Key | Exact lesson from transcript | Production meaning |
|---|---|---|
| **1 · Captions** | Start with A-roll, break the scene into **thirds**, add **darkness and blur to the lower third**, put the caption in that box. Use **two fonts**: simple sans **Creator Display** for regular text and special script **Apple Garamond** for highlighted text. Place **one or two script words first**, find gaps around them, then fit the rest of the sentence in sans. Animate with a **pop-up blur fade-in** (pops up, fades from low opacity, starts blurred). | Captions are a designed two-level typographic lockup, not a uniform subtitle track. Lower-third video is softened; type stays crisp above it. |
| **2 · On-screen UI listicles** | Chapter-based videos show three chapters early. Design: a **rhombus** with a **slight blue/purple gradient**, a **thin stroke around the outside**, and a **number in the middle** ("not too big, not too small"). Introduce each with a **pop-up fade**; reuse the same badge throughout the video whenever that chapter is mentioned, with **text next to it to name the chapter**. | Persistent chapter diamond system that appears as a 3-step row and then recurs as chapter lockups. |
| **3 · On-screen UI pops & counters** | Different UI components match what is said: **Before/After layout** (object left, object right, clean arrow between); **UI pop-up animation** when mentioning software/event (blurred background, software logo, notification text); **timer/counter circular animation** (gray stroke background, colored foreground, number in the middle); **list of multiple things** (blurred square that lists elements in sequence). | Contextual UI inserts: compare, notify, count/time, or enumerate. Never decorative. |
| **4 · Engaging hooks** | Three-piece formula: **Speaker + Text + Visual**. Align the speaker's **eyes to the upper third** so the viewer sees and connects with the speaker. Read the script and ask *"What about this makes the viewer want to watch?"*, then emphasize that with text. Ask *"What can we show on screen that supports the text in hooking the viewer?"* — e.g. pop up the styles being discussed or a timer. | Hook is a coordinated face/caption/UI event in the first ~2–4 s, not a title card. |
| **5 · Full-screen animations** | "The bread and butter… take up half the edit, but have the most impact." Four types: **listicle animations** (timeline + UI chapter cards + text + elements sliding by); **full-screen scenes** (one element takes the entire scene: screen recording/sample/UI); **full-screen text** (background and text contrast to deliver a point); **out-of-screen zooms** (take the viewer out of A-roll and introduce new elements/edits/showcases). | Full-screen scenes are where most runtime lives. They must be speech-driven and use the blue system or real screenshots. |

### 1.2 Training / production process (source 5:26–15:50)

- Collect a **reference folder** of best-performing edits (Joseph downloaded 14).
- Split screen in Figma: references on one side, breakdown board on the other. Screenshot every good text scene, on-screen animation and full-screen animation until **120+ images**; then group by the five keys and break down fonts, placement, animation logic, timing relative to script.
- Train Claude with the reference videos + Figma board: ask for word-by-word transcript, frame-by-frame breakdown, design principles (colors/layout/effects), animation logic (pop/fade/blur reveal), and placement/timing relative to speech. Output pack = **rulebook** (font sizes, spacing, layout, curves, speed), **lookbook** (shapes, colors, gradients, icon styles, assets), and **reference library** (screenshot + keyframe sheet + animation breakdown per animation, almost 200).
- Live edit workflow: raw footage → word-level transcript → remove silences and bad takes with tight cuts → **human** plans the edit in a document (script on right, plan box on left; optionally ask AI for **four recommended designs per scene** based on the studied style) → human spends ~15 min directing from the viewer's perspective → hand full plan + skill to Claude/Remotion → first draft ~40 min → review and send scoped revisions → second render ~10 min → **sound design + music pass last** (Claude writes a sound-event sheet, then adds SFX and music) → master.
- Explicit philosophy: **do not let AI plan the content**; "the real secret… planning out the editing yourself and having AI do the work." The editor supplies content psychology; AI supplies execution. Total live demo edit time: ~1.5 h.

### 1.3 Live-demo planning decisions worth reusing (source 12:08–14:00)

- Hook "Getting hired as a video editor in 2026 comes down to three simple steps": plan a **Stripe notification** showing an editor earning, then a **three-chapter listical** when "three steps" is said.
- Problem twist "90% of editors give up after the second step": ask for **tracking** (tip of nose centered), **desaturation**, and **reverb**; cut to a B&W tracked close-up.
- Chapter 1 "Step one is become a viral editor": **chapter-one listical with chapter text**.
- Point about businesses wanting editors who turn raw footage into viral edits: **out-of-screen zoom** through low-quality edits → pan past **raw videos** → resolve on the **final editing showcase**.
- Feedback/revision vocabulary: speed up slide-down; increase chapter-title scale; remove unwanted animations from the tracking scene; show a viral edit in a given scene; smoothen a zoom-out; change a design; reduce user icons; change graph to a **blueprint-grid** background; replace a mistaken scene with a **one-line text scene**.

---

## 2. Reference final reel telemetry

Final reel window: **950.00–1001.60 s** inside the tutorial; 15 scenes; 51.60 s; 186 spoken words ≈ **216 WPM**.

| Layout family | Scenes | Runtime | Share |
|---|---|---:|---:|
| A-roll (normal, chapter, collage, recap) | S01, S03, S05, S06, S08, S10, S15 | 21.37 s | 41.4% |
| B&W tracking A-roll | S02 | 3.37 s | 6.5% |
| Blue full-screen / flat text | S04, S07, S09, S11, S12, S13, S14 | 26.91 s | 52.1% |

- Median scene length: **2.87 s**. Longest: S04 (8.93 s blue listicle/raw→edit sequence). Shortest: S14 (0.77 s white kinetic text).
- Cut rhythm: mostly **hard cuts on speech beats**; A-roll↔blue transitions use an **out-of-screen blur/zoom**; inside blue scenes, horizontal **speed-blur pans** and arrow/card swaps; captions transition via **blur/fade**, not hard subtitle swaps.
- Caption band measured on the 520×928 crop: primary line ~31 px tall at y 552–582 (→ about 64 px glyph height at 1920, centered y ≈ 60–63%); secondary line ~17–18 px at y 590–607 (→ about 36 px, y ≈ 64–65%). UI rows sit ~y 670–740 in crop (≈ 69–80% of height).
- Layout inventory: 7 A-roll scenes, 1 B&W tracking scene, 4 blue-gradient full-screen scenes (S04, S07, S09, S11/S12), 1 solid-blue kinetic scene, 1 solid-white kinetic scene. Every A-roll caption has a two-level hierarchy; highlight words switch between large bold sans and italic serif/script.

The exact scene map is also saved as `reference-reel-cut-sheet.csv`.

---

## 3. Final reel scene-by-scene (frame-verified)

Times rounded to nearest 0.03 s from frame-difference boundaries; all copy checked visually against frames.

### S01 · 950.00–954.57 (4.57 s) · A-roll hook
- **Copy / audio:** "Getting hired / as a video editor in 2026" → "Comes down to / three simple steps".
- **Visual:** centered speaker in black tee, dark slat wall, plant left, mic centered; eyes around upper third. Lower ~45% progressively darkened/blurred; type and UI remain crisp.
- **Stripe UI pop-up:** dark glass rounded card centered at ~70–79% height; purple square logo, "Stripe · now", "New client · Video editing", green **+$1,500.00**, green **Succeeded** pill. Value counts **$1,441 → $1,496 → $1,500** over ~8 frames (951.10–951.37). Card exits with blur/fade at ~952.43–952.60.
- **Caption animation:** "Getting" blurs/fades in at 950.27–950.47; second line builds word by word ("as" → "a video editor" → "in 2026") from ~951.2–952.0; whole block blurs away ~952.4–952.6 before next sentence. Line 1 large bold sans, line 2 smaller regular sans.
- **Step diamonds:** three ~70–80 px blue rhombi numbered **1 2 3** pop in staggered ~953.53 / 953.67 / 953.80 / 953.93 beneath "three simple steps", at ~69–76% height. Scale/opacity pop with short blur; they remain through the cut.
- **Transition out:** hard cut at 954.52–954.57 into a blurred scale punch.

### S02 · 954.57–957.93 (3.37 s) · B&W tracked close-up
- **Copy:** "The problem is 90% of editors / give up after the second step."
- **Visual:** full desaturation, close-up face pinned upper-center; entry is a ~6–8 frame blurred zoom/punch; slow continued push. Caption line 1 mixes small sans with oversized **90%**; line 2 mixes oversized bold **give up** with smaller "after the second step". Words blur/fade in on speech. No UI card.
- **Transition out:** hard cut back to color A-roll at 957.93.

### S03 · 957.93–959.83 (1.90 s) · A-roll chapter 1
- **Visual:** clean A-roll; blue diamond **1** pops in at chest (~53–58% height) over a large outlined ghost **"Step 1"** word; bold white line "Become a viral editor" under it.
- **Inset preview:** rounded vertical clip card rises from bottom at ~65–100% height, showing a secondary hook frame with caption "You won't believe / how he does it" (script "believe"); creates a layered "next clip" tease.
- **Transition out:** white rounded card flashes at bottom at ~959.9; whole frame blurs/scales out over ~8–12 frames into blue full-screen.

### S04 · 959.83–968.77 (8.93 s) · Blue full-screen listicle → raw→edit transition
- **Canvas:** saturated blue gradient (base ~#2D7BCC, light shafts ~#5698DB, deep corners ~#2768B6), faint blueprint grid, diagonal light beams from top-left/bottom-right, edge vignette.
- **Headline:** "Don't want to hire" small sans / "average editors" large bold sans, centered above a horizontal rail of portrait clip cards (~295×520 px at 1080 scale, rounded ~20 px, soft shadow). Rail contains 3 visible cards (editor at desk, Joseph A-roll, another creator); cards slide horizontally with strong directional motion blur 964.1–964.6; headline lifts/blur-fades away.
- **Raw footage card:** settles centered at ~965.0; dark portrait-card with raw dark studio clip; white italic serif label "Raw footage" below. A thin white arrow draws left→right from the card to the right side (~965.9–966.4, ~14 frames); card slides out left with blur.
- **Viral edit card:** enters from right ~966.9–967.45, settles centered; white rounded collage sheet with nested thumbnails and raw footage in a central window, label white italic serif "Viral edit". Holds ~1 s.
- **Transition out:** hard cut to A-roll at 968.77.

### S05 · 968.77–973.50 (4.73 s) · A-roll with background collage cards
- **Visual:** A-roll returns with 3 tilted/overlapping vertical clip cards in upper background behind the speaker's head; they shift/hold as proof of his viral edits.
- **Copy:** "That's why it's more important than ever / To master the Viral editing styles of 2026." Caption hierarchy: small sans connectors, italic script **Viral**, large bold sans **editing styles**, smaller "of 2026".
- **Transition out:** hard cut to clean A-roll at 973.50.

### S06 · 973.50–975.10 (1.60 s) · A-roll chapter 2
- **Visual:** clean A-roll; blue diamond **2** and text "Build your brand" pop/type in as a horizontal lockup around mid-frame (diamond left, text right, subtle blur/opacity pop, ~0.5 s).
- **Transition out:** hard cut to blue quote scene at 975.10.

### S07 · 975.10–979.27 (4.17 s) · Blue quote card
- **Canvas:** blue gradient + grid + light beams + vignette.
- **Left column:** large white opening quote mark at ~9% x; quote text left-aligned:
  "You can't build / something *amazing* / and expect people / to find it." Sans medium/semibold white, with **amazing** in white italic serif; words build in sequentially with short blur fade.
- **Attribution:** "— Russell Brunson" small bold sans lower-left.
- **Right column:** cutout portrait of Russell Brunson in light blue shirt, anchored to right edge, large (~40% width × 50% height), soft white rim/glow, lower body fades smoothly into the blue background.
- **Transition out:** hard cut to A-roll at 979.27.

### S08 · 979.27–981.57 (2.30 s) · A-roll bridge
- Clean A-roll; copy "You need to market / your Editing skills" with italic/serif emphasis on "Editing" and two-level sans hierarchy. Hard cut to blue at 981.57.

### S09 · 981.57–987.13 (5.57 s) · Blue full-screen Instagram proof → phone UI
- **Canvas:** blue gradient + grid + light beams.
- **White profile card:** rounded white card (measured ~317×521 px in 520×928 crop → about 660×1080 px at 1080, centered, later shifted left) with "josephswork", avatar, stats **79 posts / 40K followers / 801 following**, bio lines, blue **Follow** button, gray **Message** button. Card scales/zooms in; photos grid tiles (6+ thumbnails with Reels icons) pop in below.
- **Second card / phone screen:** at ~984.4 a dark phone-style card slides in from right showing a creator clip and a white prompt input ("I ask it to / create a viral thumbnail"); at ~986.5 it is replaced/fades into a translucent blue card with **"over 6 hours"** typography and small icons. Camera pans/zooms left-to-right across the card grouping.
- **Transition out:** hard cut to A-roll at 987.13.

### S10 · 987.13–990.00 (2.87 s) · A-roll chapter 3
- **Visual:** clean A-roll; blue diamond **3** at left; text lockup "Treat your clients / like *kings* ♛" (sans bold line 1, script/italic **kings** + white crown glyph line 2). Badge + text pop in around upper-middle (~55–60% height).
- **Transition out:** hard cut to blue rings at 990.00.

### S11 · 990.00–992.67 (2.67 s) · Blue audience rings
- Blue gradient + grid + rays. Concentric hairline white circles (4 rings, center around 50% x / 43% y) fade in; central large white disc with blue person icon; small white satellite discs with blue person icons pop onto rings one by one (measured ~3 satellites by 991.0, 4+ by 991.5, 6 by 992.0); slight scale pulses. Exit is a fast soft blur/zoom-out at 992.5–992.67.

### S12 · 992.67–994.80 (2.13 s) · Blue blueprint bar chart
- Blue gradient + grid; translucent blueprint panel (~81% width, ~37% height) with thin white border and corner crosshair registration marks.
- Header microcopy: **CLIENT WORK · SCALE 1:1**; y-axis labels **100 / 75 / 50 / 25 / 0**; fine grid.
- Two rounded bars: **Delivery** tall white glow bar (~90–95 value), **Time** white bar (~75) then it shrinks/turns alert red (sampled ~#FF3B30) around ~994.4–994.5 while Delivery stays high. Labels **Delivery** / **Time** below axis; bottom-right microtag **SHEET 01 · DELIVERY / TIME**. Bars animate by height/scale on speech.
- Hard cut at 994.80.

### S13 · 994.80–997.47 (2.67 s) · Flat blue kinetic words
- Solid blue **#2A78C8**, no grid/rays/gradient. Single bold white lowercase sans words center-frame: "And" → "go" → "above" → "beyond" → "make" → "clients"; hard swaps on spoken word beats (some words flash/hold ~0.1–0.5 s; verified sequence 994.90–997.4). Type ~239×67 px in crop → about 500 px wide glyph block, cap height ~140 px at 1080 scale.
- Hard cut at 997.47.

### S14 · 997.47–998.23 (0.77 s) · Flat white kinetic words
- Solid white **#FFFFFF**; centered blue type **#2B79C7**: italic script **actually** → bold sans **love** → bold sans **you.** Hard swaps on speech; high contrast inversion from previous scene.

### S15 · 998.23–1001.60 (3.37 s) · A-roll recap + chips + DM stack
- Clean A-roll; captions "And if you just do / these three things" → "You'll never need to find clients / *Ever again*" (italic script "Ever again" builds/fades; "Ever" visible by ~1001.0).
- **Recap chips:** three white rounded pills in a row around ~68–76% height, each with cyan-blue numbered circle (1/2/3) and dark text: **Viral editor**, **Your brand**, **Clients = kings**. They pop in staggered 998.7–999.7, hold through end.
- **DM notification stack:** three dark glass rounded rows stagger downward off-center below chips (from ~1000.2–1001.2): Instagram gradient icon; **Sarah · Coastal Fitness** / "Hey! Are you taking on new clients?"; **Mike · Peak Realty** / "Loved your edits. Can we book a call?"; **Dena · Glow Studio** / "What are your rates for 6 reels a month?" (mock/illustrative UI; not spoken claims). Rows slightly step right/down and blur/fade in.
- Ends on the cut back to the tutorial host at ~1001.6.

---

## 4. Transition & animation grammar (measured / observed)

| Transition | Where observed | Frame behaviour | Production rule |
|---|---|---|---|
| Caption word build | S01 950.2–952.1; S09 etc. | 8–12 frames per word/phrase: opacity 0→1, blur ~8–12 px→0, scale ~0.88–0.94→1, tiny upward pop; ~2–4 frame stagger per word | Build phrase in speech order; keep settled tokens fixed; never re-enter whole block per word |
| Caption exit / sentence change | S01 952.4–952.6; S02 | 4–6 frames blur + fade out (sometimes slight scale), then next phrase enters | Blur-fade between sentences rather than snapping subtitles |
| Hard cut on speech | S02 entry, S05→S06, S07→S08, S09→S10, S12→S13, S13→S14 | Direct cut on word onset/beat, 0–1 frame | Cut on the spoken word, not on music beat |
| Blur/scale punch into B&W | 954.52–954.80 | ~6–8 frame fast zoom/blur ramp into desaturated close-up | Use only for the "problem/tension" turn; never routine on every cut |
| A-roll → blue full-screen | 959.83–961.2 | White rounded card flashes/slides up from bottom (~2–3 frames), frame blurs/zooms out ~8–12 frames, blue canvas resolves with card rail already moving | Out-of-screen zoom: keep A-roll visible through blur until blue canvas fills frame |
| Horizontal rail pan | 963.7–965.2 | Card strip moves horizontally with directional motion blur (~0.3–0.5 s), settles on target card centered; headline lifts/blur-fades | Motion blur on fast pans; hold target card + label long enough to read |
| Raw → edit transformation | 965.8–968.5 | Label + card settle → thin arrow draws L→R over ~0.4–0.5 s → old card exits left with blur → new card enters from right blur → settles; total ~1.3 s | One arrow, one transform; keep arrow and card timing sequential, not simultaneous chaos |
| Blue scene → A-roll | 968.77, 987.13, 998.23 | Hard cut, speaker already talking; no transition wipe | Return to speaker at speech turn; no decorative wipe |
| Blue internal cuts | 975.10, 990.00, 992.67, 994.80, 997.47 | Hard cut with elements fading/building in; occasional soft blur/zoom-out exit (~8 frames) | Let content contrast carry the cut; don't reuse one transition everywhere |
| Kinetic word cut | 994.8–998.2 | Hard one-word swap, hold per spoken word (~0.1–0.5 s); white scene inverts palette | One concept per card; cut on word; no crossfade between words |
| Staggered badge/UI pop | 953.53–953.93; 999.0 chips | Scale ~0.6–0.8→1.04→1, blur/opacity fade, 3–4 frame stagger; ~8–12 frames total | Use same spring language for all diamond/chip/notification entries |
| Counter value tick | Stripe 951.10–951.37 | ~8–12 frames to final value; final value exact to speech/claim; card exits blur-fade | UI numbers must match grounded values; mock values clearly illustrative |

---

## 5. Elements, textures and patterns observed

### Present in the reel style

- **A-roll:** vertical center crop; speaker eyes near upper third (~31–34% height); natural dark studio (charcoal slats, plant, mic); lower ~45–50% darkened + soft blur; crisp captions/UI on top.
- **Blue canvas:** saturated mid-blue gradient with soft diagonal light shafts, faint blueprint grid, soft edge vignette, subtle glow behind white bars/discs; used for quote, profile proof, audience rings, blueprint chart, listicle rail.
- **Flat canvases:** solid `#2A78C8` blue or `#FFFFFF` white for kinetic words; no grid/rays on flat scenes.
- **Cards/surfaces:** white rounded cards (profile, mental quote/photos), dark glass notification/card surfaces, translucent blue glass UI pop-ups, blueprint panel, white recap chips.
- **Shapes/icons:** blue rounded rhombus (rotated rounded square) with gradient, thin outer stroke and white number; thin white arrow with simple triangular head; concentric hairline rings + white disc avatars; rounded vertical bars; rounded pill chips; quote mark; crown glyph; arrow/chevron; corner registration crosshairs.
- **Typography:** Creator Display (sans) + Apple Garamond (script/serif italic); white on dark/blue; blue on white; dark on white chips; tiny uppercase tracked metadata labels on blueprint/scorecards.
- **Patterns:** blueprint grid; diagonal light beams; concentric rings; horizontal card rails; stacked DM notifications; repeating chapter diamond; clean white caption lockups; subtle glow, no paper grain/noise.

### Deliberately not part of the reel style (outer tutorial canvas)

The YouTube tutorial wraps embedded clips in a dark navy canvas with vertical blue light-streak wallpaper, side callout diagrams, white/red annotation arrows, "KEY 1" headings and a horizontal host camera. Those are **tutorial presentation layers**, not inside the final reel. Do not add side callout columns, tutorial labels, vertical light-streak wallpaper, or rounded phone-bezel borders to a TH3 reel export.

### Not observed / do not invent

- No hand-drawn doodles/paper texture/paintings (that is TH2/TH1 territory).
- No random particles, emoji storms, flash frames, spin transitions, glitch, VHS, stock-meme collages or animated emoji stickers.
- No fabricated statistics, screenshots, logos or testimonials presented as fact. Mock DMs/notifications are allowed as illustrative UI only when the script supports the idea (e.g. clients lining up), never as evidence of real named clients.

---

## 6. Tutorial evidence map (source timestamps)

| Source time | Evidence |
|---|---|
| 0:00–1:27 | Hook, 12 reels/90k-view proof, promise of 5 keys + training + live edit; embedded reel snippets |
| 1:27–2:07 | Key 1 captions: thirds, lower-third darken+blur, Creator Display + Apple Garamond, 1–2 script words then fit sans, pop-up blur fade; side diagram + script card demo |
| 2:07–2:34 | Key 2: blue/purple rhombus, thin outer stroke, centered number, pop-up fade, reuse with chapter text; 3-reel chapter strip demo |
| 2:34–3:14 | Key 3: Before/After + arrow; glass UI pop-up (logo/notification); circular timer/counter ring; blurred list card sequential |
| 3:14–3:46 | Key 4: Speaker/Text/Visuals three-column breakdown; upper-third red guide line; script highlight "Getting hired"; visual examples (4-card grid, 2 vertical example reels) |
| 3:46–4:31 | Key 5: listicle animations (timeline/UI chapter cards/text/sliding elements); full-screen scenes (Instagram grid, AI prompt UI); full-screen text; out-of-screen zooms |
| 5:26–9:20 | Training: 14 references; Figma split-screen board 120+ images; breakdown by 5 keys; Claude prompt; rulebook + lookbook + reference folder (~200 animations) |
| 10:20–15:50 | Live Claude Code demo: Opus 5.5/extra effort; word-level transcript + raw cut; human plan; hook planning; 4 design suggestions; full plan; Remotion build ~40 min; revision pass ~10 min; sound design + music last; ~1.5 h total |
| 15:50–16:41 | Final reel embedded in portrait frame: 950.0–1001.6 s, the 15-scene cut sheet above |
| 16:41–18:22 | Closing: editor still needs content psychology + ability to direct AI; course pitch |

---

## 7. Known uncertainties

- Font sizes/positions come from a 520×928 embedded render scaled to 1080×1920; expect ±4–8% drift after loading Creator Display/Apple Garamond. Measure real glyph boxes before export.
- Exact easing curves are inferred from frame sequences; use the defaults in `visual-spec.md` as starting values and lock after previewing motion.
- SFX/music are mixed into the tutorial audio; no stem isolation. Sound design is specified as a workflow and cue map, not as measured library presets.
- Only one full final reel is publicly shown. The five-key demos show additional components (before/after, timer rings, list cards, white listicle timeline) without complete scenes. Treat those components as part of the vocabulary but prefer the final reel's measured styling when in conflict.
