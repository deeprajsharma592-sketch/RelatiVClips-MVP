# TH3 Visual Spec · Measured Tokens, Geometry, Motion & Components

All coordinates are for a **1080 × 1920 vertical export @ 30 fps**. Measurements below were taken from the embedded final reel in `7g9Qm1e00zU` (520×928 crop, ~2.07× scale to 1080×1920) plus full-frame tutorial demos. Treat px values as calibrated starting values; verify actual glyph boxes after loading licensed fonts.

---

## 1. Canvas & layout zones

- Format: 1080×1920, 30 fps, H.264/AAC standard; square pixel; duration 30–60 s typical (reference 51.6 s, 216 WPM).
- **A-roll framing:** vertical center crop; speaker's **eyes at y ≈ 30–34%** (upper third), head top ≈ 18–22%, chin ≈ 45–50%; mic/chest lower-center. Keep eyes in upper third and mouth clear of captions.
- **Lower-third treatment (A-roll):** apply a darkening gradient + gaussian blur to the lower ~45% of the video, starting softly around y ≈ 52–56% and strongest near bottom. Captions and UI sit **above** this blurred layer and remain sharp.
- **Caption safety band:** centered x, mainly y ≈ 56–66% (primary line around y ≈ 60–63%; secondary around 64–65%). Keep 60–90 px side margin.
- **UI / overlay band:** y ≈ 68–80% for one UI element under captions (Stripe card, step diamonds, chips); notification stacks may extend to y ≈ 86–95% with the lowest items purely supportive.
- **Chapter lockup:** centered variant around y ≈ 51–59% (diamond + ghost "Step N" + label); left-badge variant around y ≈ 53–60% (diamond left at x ≈ 16–20%, text left at x ≈ 24–30%). Optional bottom inset clip card occupies y ≈ 65–100%.
- **Blue full-screen canvas:** all content inside x 6–94%, y 8–92%. Headlines centered around top y ≈ 22–34%; main subject centered around y ≈ 34–74%.
- **Flat kinetic text:** centered at x 50%, y ≈ 50–54%.
- **B-roll/photo/collage:** cards contain-cropped inside rounded masks; never stretch; clean edges.
- **Platform caution:** keep essential copy above y ≈ 86% and left of x ≈ 88% when exporting to Reels/TikTok/Shorts; observed mock DM stacks in the reference extend lower, so treat them as decoration and keep the spoken claim higher.

---

## 2. Color tokens

| Token | Value | Use |
|---|---|---|
| `th3.blue.flat` | `#2A78C8` | Solid-blue kinetic text scenes; base fill |
| `th3.blue.base` | `#2D7BCC` / `#2F76C3` | Blue gradient mid/base |
| `th3.blue.ray` | `#5698DB` / `#65A5DF` | Soft diagonal light shafts / highlight |
| `th3.blue.deep` | `#2768B6` | Edge vignette / deep corners |
| `th3.blue.panel` | `rgba(86, 156, 230, 0.20)` | Blueprint panel tint over blue |
| `th3.white` | `#FFFFFF` / `#F7F8FB` | Primary text, cards, bars, discs |
| `th3.white.muted` | `rgba(255,255,255,0.76)` | Secondary lines/captions |
| `th3.ink` | `#0C0F12` / `#0D0F14` | A-roll dark studio / dark text on white chips |
| `th3.ink.card` | `rgba(24, 27, 33, 0.86)` | Dark glass UI cards on A-roll |
| `th3.ink.stroke` | `rgba(255,255,255,0.14)` | 1–2 px glass/chip borders |
| `th3.diamond.light` | `#3AA9EA` | Rhombus/number-badge gradient start |
| `th3.diamond.dark` | `#2478C8` | Rhombus gradient end (slight purple allowed) |
| `th3.script.blue` | `#2B79C7` | Italic script/sans text on white scene |
| `th3.money.green` | `#2EE6A6` | Stripe amount / success tint |
| `th3.stripe.purple` | `#6255F9` | Stripe logo tile (asset-native) |
| `th3.alert.red` | `#FF3B30` | "Time" bar alert state |
| `th3.chart.line` | `rgba(255,255,255,0.30)` | Blueprint grid/axis lines |
| `th3.chart.grid` | `rgba(255,255,255,0.12)` | Fine grid on blue |

Gradients/textures:

- **Blue canvas:** vertical/radial blue gradient base `#2D7BCC` → `#2A70BE`, light shafts `#5698DB` at ~1–2 broad diagonal bands (approx 12–18° tilt, soft blur 40–80 px, opacity 0.35–0.55), plus bottom-right lighter band; radial vignette to `#2768B6` at corners. Subtle blueprint grid 1 px white at 6–10% opacity, spacing ≈ **72–78 px** (verify at export; approx 7% of width). No grain/noise.
- **Flat blue:** exact `#2A78C8`; no grid/rays/gradient.
- **Flat white:** `#FFFFFF`; blue type `#2B79C7`.
- **White cards:** `#FFFFFF` or `#F7F8FA`, radius 24–32 px, shadow `0 24px 60px rgba(0,0,0,0.18)`, optional 1 px inner border.
- **Glass cards:** backdrop blur 18–26 px; dark tint `rgba(24,27,33,0.84)` on A-roll, blue tint `rgba(72,116,178,0.42)` on blue; 1–2 px border `rgba(255,255,255,0.14–0.22)`; radius 18–24 px; inner content sharp.

---

## 3. Typography

- **Sans (primary):** **Creator Display** (per tutorial). Weights used: Regular/Medium for support, Semibold/Bold for emphasis and headings.
- **Script / serif emphasis:** **Apple Garamond** (per tutorial), primarily regular/italic. Use only for 1–2 highlighted spoken words (caption) or a quoted emphasis word (quote card), plus italic labels ("Raw footage", "Viral edit").
- **Fallbacks when licensed fonts are not installed:** use `Inter` (400/500/600/700) for Creator Display and `EB Garamond Italic` (or `Playfair Display Italic`) for Apple Garamond. Record `font_substitution` in review notes; never bundle proprietary fonts without a licence.
- **Case:** sentence case for captions/headlines/quotes; lowercase for kinetic single words as spoken; small caps/uppercase only for blueprint metadata microcopy and tiny stat labels.

| Role | Font | Size (px) | Weight/Style | Tracking | Line height |
|---|---|---:|---|---|---:|
| Caption large emphasis sans | Creator Display / Inter | 64–76 | 700 Bold | -0.01em | 1.02–1.08 |
| Caption large script/serif | Apple Garamond / EB Garamond Italic | 76–92 | Italic/Regular | 0 | 1.00 |
| Caption supporting sans | Creator Display / Inter | 36–44 | 400–500 | -0.005em | 1.12 |
| Inline oversized numeral/word in caption | Creator Display / Inter | 72–88 | 700 | -0.01em | 1.00 |
| Blue headline (small / large) | Creator Display / Inter | 40–46 / 66–78 | 400–500 / 700 | -0.01em | 1.05 |
| Chapter lockup label | Creator Display / Inter | 42–50 | 700 | -0.01em | 1.08 |
| Ghost "Step N" outline | Creator Display / Inter | 100–130 | 700, stroke only | -0.02em | 1.00 |
| Diamond number | Creator Display / Inter | 30–38 | 700 | 0 | 1.00 |
| UI card title | Creator Display / Inter | 26–30 | 650–700 | 0 | 1.10 |
| UI card subtitle/meta | Creator Display / Inter | 19–22 | 400–500 | 0 | 1.15 |
| UI amount | Creator Display / Inter | 28–34 | 700 tabular | 0 | 1.00 |
| Quote body | Creator Display / Inter | 48–58 | 500–600 | -0.01em | 1.22 |
| Quote italic emphasis | Apple Garamond / EB Garamond Italic | 58–68 | Italic | 0 | 1.05 |
| Quote mark | Apple Garamond / Inter | 80–96 | 700 | 0 | 1.00 |
| Attribution | Creator Display / Inter | 22–26 | 600 | 0 | 1.10 |
| Kinetic word (flat) | Creator Display / Inter | 96–128 | 700 | -0.02em | 1.00 |
| Recap chip number | Creator Display / Inter | 22–26 | 700 | 0 | 1.00 |
| Recap chip label | Creator Display / Inter | 26–30 | 600 | -0.005em | 1.10 |
| DM title / message | Creator Display / Inter | 24–28 / 20–24 | 600 / 400 | 0 | 1.15 |
| Blueprint metadata | monospaced or Inter | 14–18 | 600 uppercase | 0.12em | 1.10 |
| Blueprint axis labels | Creator Display / Inter | 18–22 | 500 | 0.02em | 1.00 |
| Bar labels | Creator Display / Inter | 32–40 | 600 | -0.01em | 1.00 |
| Card italic label | Apple Garamond / EB Garamond Italic | 34–42 | Italic | 0 | 1.00 |

Caption hierarchy rules:

- 1–2 visual lines; total ≤ 8–10 words; keep each word short enough to fit x 8–92%.
- Start by picking the **1–2 hero words**: either a hero sans phrase (large bold) or a script/serif word; set hero at large size, then fit connectors in smaller sans around/above/below. Do not set the whole sentence at hero size.
- Mixed-level examples measured: "Getting **hired** / as a video editor in 2026"; "The problem is **90%** of editors / **give up** after the second step"; "To master the *Viral* / **editing styles** of 2026"; "Treat your clients / like *kings* ♛"; "You'll never need to find clients / *Ever again*".
- Never color captions differently except the white-on-image/blue palette; hierarchy is size/weight/script, not rainbow colors. On flat white scenes use blue type.
- Ensure essential meaning survives if a word is dropped; never swallow negation or qualifiers.

---

## 4. Component catalogue (geometry + motion)

### 4.1 Caption block
- Centered horizontally; block top around 56–59%, bottom around 65–67%; line gap 8–14 px.
- Entrance per word/phrase: 8–12 frames (0.27–0.40 s): opacity 0→1, blur 10→0 px, scale 0.90→1.02→1.0 (tiny pop), translateY 6–12 px→0. Stagger tokens 2–4 frames in spoken order.
- Exit on sentence change: 4–6 frames opacity→0 + blur 0→8 px (optional scale 1→0.98); then next sentence enters. Phrase holds 0.5–2.5 s depending length; don't leave previous line ghosted behind new line.
- On A-roll, captions sit above the blurred lower-third layer. On blue/flat scenes, use same type system for headlines/labels.

### 4.2 Blue diamond badge / chapter listicle
- Shape: rounded square rotated 45° (rounded rhombus), overall ≈ **70–84 px** diagonal at 1080; corner radius 12–16% of side.
- Fill: linear gradient `#3AA9EA` → `#2478C8`, optional slight purple tint on right/bottom; inner subtle highlight; **thin outer stroke** (2–3 px `rgba(255,255,255,0.55)`) offset 5–8 px outside shape; soft shadow.
- Number: white bold 30–38 px centered, "not too big, not too small".
- 3-step row under caption: 3 diamonds centered horizontally, gap 28–44 px, row center y ≈ 72–74%.
- Chapter lockup: reuse same badge with chapter number; text next to it:
  - *centered variant:* ghost outline "Step N" behind badge (white 30–45% stroke, no fill), badge centered above/over ghost, label below in bold sans.
  - *left-badge variant:* badge at x ≈ 16–20%, label block x ≈ 24–30%, 1–2 lines; optional trailing glyph (crown) or italic hero word.
- Entrance: staggered 3–4 frames; each badge 8–12 frames scale 0.65→1.06→1.0 + opacity 0→1 + blur 8→0. Text follows 2–3 frames later with word/phrase pop. Lockup holds while chapter is discussed; no idle wiggle.

### 4.3 Glass UI pop-up (Stripe-style notification)
- Card: centered horizontally, width ≈ 68–72% (x 14–86%), height ≈ 140–170 px, radius 20–24 px, dark glass; 1–2 px light border; soft shadow.
- Layout inside: left logo tile 48–56 px rounded 14–16 px (brand purple `#6255F9` or asset-native), title line + muted subtitle stacked, right-aligned amount (green `#2EE6A6`, tabular) and small success pill below; padding 20–24 px; gap 14–18 px.
- Entrance: 10–14 frames slide-up 18–28 px + scale 0.94→1 + blur 8→0 + opacity 0→1; number counts from a nearby plausible start to exact final value over 8–12 frames (reference $1,441→$1,500). Exit blur/fade 5–8 frames when the sentence moves on.
- Grounding: if the number/app is claimed in speech, display exact spoken value/brand; if illustrative, keep generic (e.g. "New client") and never present as real proof.

### 4.4 Counter / timer ring
- Ring diameter 120–170 px; stroke 8–12 px with rounded caps; track `rgba(255,255,255,0.18)`; foreground white or cyan-blue (`#4CC4FF`/`#2FA8FF`); center number 36–56 px bold white with optional small `%`/unit.
- Animate arc clockwise with ease-out/in-out matching spoken duration; number ticks in sync; hold at final value ≥ 0.5 s. Can sit centered over chest or beside caption/label.

### 4.5 Before / After comparison
- Two matched cards/objects side by side (or stacked on narrow layouts) with equal scale, radius 18–22 px; small labels "Before"/"After" above/below; thin clean arrow between them (white 3–5 px line, simple triangular head 14–18 px).
- Object enters first, arrow draws on the comparison word, second object enters on the contrast word. No bouncy cartoon arrow.

### 4.6 Blurred list card
- Translucent square/rounded card ~300–380 px wide, radius 20–24 px, backdrop blur 16–24 px, border 1 px white 16–20%.
- Title row + 3–5 rows; each row reveals sequentially 3–4 frames apart (line/bullet + text 20–24 px white/soft), optional check icon; hold until list is read.

### 4.7 Instagram / message notification stack
- Dark glass rows: width ≈ 64–70% (staggered slight right offsets ~10–16 px), height 96–124 px, radius 18–22 px, padding 16–20 px, icon tile 44–52 px (Instagram gradient asset), title 24–28 px semibold, message 20–24 px muted white; 1 px border white 12%.
- Stagger entries bottom/downward 8–14 frames apart; each enters blur+up 12–16 px; exit with blur/fade. Keep 1–3 rows readable; never let them cover caption/claim.

### 4.8 Recap chips
- 3 white rounded pills in a row, total width ≈ 86–90%, gap 14–18 px, height ≈ 96–112 px, radius 22–26 px; each: cyan-blue circle 44–48 px with white number, dark label 26–30 px semibold.
- Pop in staggered 4–6 frames each (scale 0.9→1.02→1, opacity, blur 6→0) at y ≈ 68–76%. Keep through end of thought.

### 4.9 Blue listicle rail / horizontal cards
- Blue canvas (grid + beams). Headline centered top around y 24–32%: small line 40–46 px regular + large line 66–78 px bold.
- Card strip: 3+ visible portrait cards, each ≈ **300–360 px wide × 530–620 px tall** at 1080 (rounded 20–28 px, subtle shadow), gap 24–36 px; overflow rail to both edges. Cards are real clip thumbnails/screenshots (rounded/composited) or procedural UI mocks; no generic stock faces.
- Motion: horizontal pan with directional motion blur (0.3–0.5 s), then settle on the hero card centered with a short label below (italic script 34–42 px). Headline lifts/blur-fades above during pan.

### 4.10 Raw → Edit transformation
- Same blue canvas; raw card ≈ 400–460 px wide × 580–660 px tall, rounded 24–30 px; centered; white italic label "Raw footage" below; dark card shows raw vertical clip.
- Arrow: thin white line (3–4 px) from card right edge toward right ~200–260 px, draws left→right over ~0.4–0.5 s with simple head.
- On arrow completion, raw card slides left out with motion blur; "Viral edit" card enters from right with blur, settles centered: white rounded sheet (~480–560 px wide) containing collage of edited stills + nested central raw clip; italic label "Viral edit". Hold ≥ 1 s.

### 4.11 Quote card
- Blue canvas (grid + beams); left-aligned text column x ≈ 9–55%, vertically around y 32–62%; opening quote mark ~80–96 px at x ≈ 9–12%, y ≈ 26–29%; quote text 48–58 px sans medium/semibold line-height 1.2; highlight word in italic serif ~58–68 px; attribution "— Name" 22–26 px semibold at y ≈ 62–65%.
- Right side: rights-cleared cutout/photo of the named person (or supplied image) anchored to right edge, width ≈ 38–46%, top y ≈ 18–24%, bottom fades into blue via gradient mask over lower 25–35%; subtle white rim/glow. If no cleared portrait exists, use a text-only quote panel or stay on A-roll; never use a stock/impostor face.
- Reveal text word-by-word with short blur fade (not all at once if duration allows).

### 4.12 Profile screen / social proof scene
- Blue canvas. White rounded profile card (~660×1080 px at 1080 scale; radius 28–36 px) centered first; header/username/avatar, 3 stats columns, bio lines, blue follow button and gray DM button in asset-accurate layout; 2×3 or 3×2 photo grid of actual clips appears below with small Reels icon.
- Move/zoom/pan card left (~0.3 s blur/slide), then slide in a dark phone card from right (~400×700 px) showing a real clip + white prompt box; later replace/blur into a translucent blue stat/overlay card (e.g. "over 6 hours" typographic card). Use real screenshots only when claim depends on proof; otherwise build clean procedural mock UI with generic handle/numbers and never fake verified facts.

### 4.13 Audience rings
- Blue canvas. Center at x 50%, y ≈ 43–46%. 4 concentric hairline white circles (1–2 px, opacity 0.25–0.4), radii approx 90/130/180/230 px at 1080? Reference outer spans ~70% width; center disc diameter ≈ **160–180 px** white with blue person glyph; satellites ≈ **80–100 px** white discs on rings, pop in one by one (scale 0.6→1.05→1, opacity/blur, 4–6 frames apart). Optional subtle scale pulse; exit blur/zoom if changing scene.
- Counts/satellites are illustrative unless speech specifies a number; never imply real customer count from decorative dots.

### 4.14 Blueprint chart
- Blue canvas. Translucent blueprint panel centered, width ≈ 78–84%, height ≈ 34–40%, y ≈ 31–70%, radius 20–28 px, 1–2 px white border at 35–45%, corner crosshair registration marks, subtle inner grid.
- Header top-left tiny uppercase tracked ("CLIENT WORK · SCALE 1:1"); y-axis labels 100/75/50/25/0, baseline; 2 bars (white rounded top radius 16–22 px, soft glow) with labels below ("Delivery", "Time"); bottom-right tag microcopy; alert bar turns `#FF3B30`.
- Bars animate height on speech beats; keep labels exact to spoken claim; no curve/trend without data.

### 4.15 Kinetic words
- Flat blue `#2A78C8` or flat white `#FFFFFF`; single bold sans word centered at y ≈ 50–54%; size 96–128 px (scale down for long words to fit x 10–90%); sentence case/lowercase as spoken.
- Hard swap per spoken word over 0.15–0.55 s; reference patterns: sequence "And → go → above → beyond → make → clients" (blue) and "actually" (italic serif) → "love" → "you." (sans bold) (white). No grid/rays/particles on flat scenes.
- Entrances may use a subtle 3–5 frame pop/blur if held >0.4 s; mostly direct swaps keep pace.

### 4.16 A-roll collage / inset
- Background clip cards: 2–4 rounded portrait clip cards behind/above speaker's head; slight tilt ±2–4° or straight row; soft shadow; cards show real edited clips; don't cover eyes/face. Slide/drift in with blur 10–16 frames; static hold otherwise.
- Chapter inset card: rounded vertical card rising from bottom at y 65–100% showing secondary clip/caption; safe if it covers only torso/hands, never face; exits with out-of-screen zoom.

---

## 5. Motion defaults

- Frame base: 30 fps.
- Standard ease-out: cubic-bezier `(0.16, 1, 0.3, 1)` for entrances/slides; standard ease-in-out `(0.65, 0, 0.35, 1)` for camera moves/arcs; spring for badge/chip pop: scale `0.65 → 1.06 → 1.0` over 10–14 frames.
- Caption token entrance: 8–12 frames; exit 4–6 frames; stagger 2–4 frames.
- UI pop-up: 10–14 frames up/blur/scale; counter tick 8–12 frames.
- Badge/chip stagger: 3–6 frames; total row intro 0.35–0.55 s.
- Horizontal rail pan: 0.30–0.50 s with directional blur (blur strength 0→12 px→0 or motion blur from translation); settle ≥ 0.6 s to read label.
- Out-of-screen zoom A-roll→blue: 8–12 frames blur/scale ramp after a 2–3 frame white card cue; keep frame continuous, avoid a hard flash unless it serves the white-card motif.
- B&W punch-in: 6–8 frames scale/blur ramp + desaturate; slow push 1.00→1.04 over the scene.
- Hard cuts on speech word boundaries; no random hold on stale text; if a beat is too dense, drop secondary decorations first, never the spoken claim.

---

## 6. Audio defaults (post-visual; unmeasured in source)

The tutorial explicitly does sound design **after visuals lock**: write an event/Q sheet for every animation with timestamp and intended SFX, add SFX, then music, then check levels.

Suggested cue map (adjust by ear; no measured stems exist):

| Visual event | Cue | Level / note |
|---|---|---|
| Caption word/phrase pop | soft UI tick/click or airy pop | -20 to -16 dBFS peak; avoid on every word if dense |
| Diamond/chip pop | short clean pop / tap | -18 to -14 dBFS |
| Stripe / UI card reveal | soft UI chime + tick loop during count | -18 to -14 dBFS; never copy brand sound |
| Counter ring fill | tick / soft sweep | synced to arc; no looping past hold |
| Out-of-screen zoom / rail pan | whoosh with motion | -16 to -12 dBFS, peak at blur |
| Arrow draw | short swish / pen tick | -20 to -16 dBFS |
| Kinetic word swap | dry click/tap or short sub pulse | -18 to -14 dBFS; sparse |
| Rings satellites pop | soft harmonic blips ascending/descending | -18 to -14 dBFS |
| Chart bar growth | low thump/riser; red state low tone | -16 to -12 dBFS |
| DM stack | soft message notification chimes | -18 to -14 dBFS; stagger with rows |
| Music bed | minimal modern electronic/cinematic pulse, licensed | under VO by ~12–18 LU; target voice ~-14 to -16 LUFS integrated; cut/change texture at blue scenes, don't step on speech |

---

## 7. Asset rules

- Rights-cleared only: speaker footage; real screen recordings/UI screenshots from the owner's device; licensed cutout portraits; owned/social proof thumbnails; owned logo tiles pulled from provided assets. Never scrape random stock faces to stand in for proof.
- Mock UI cards/notifications/list rows are allowed visual devices when the script describes a generic outcome (e.g. clients inquiring) — mark them illustrative; don't attach fake real names, verified badges, revenue numbers or quotes to real people/brands.
- Any spoken number/brand/quote shown on screen must match the transcript/asset metadata verbatim. Missing proof → stay on A-roll or use a neutral procedural diagram, and flag for review.
- Preserve platform safe zones and check last frame of every text card for overflow/glyph fallback; no raw file paths or external URLs in deliverables.

---

## 8. Review gates

1. Hook gate (first 3–5 s): eyes visible upper third; caption promise/curiosity clear; UI supports claim; no layout collision.
2. Caption gate: two-level hierarchy present; script/serif words legible; no overflow; word pop timing matches speech; no stale ghost lines; captions clear of face/mouth.
3. Scene gate: no invented claims; blue/flat/A-roll family matches beat role; assets verified; text not over eyes/face; each full-screen scene readable while spoken.
4. Motion gate: transitions match grammar (hard cut on word vs blur zoom vs pan); no random flashes/shakes; badge/chip pops consistent; kinetic swaps synced.
5. Audio gate: cue sheet complete; voice dominant; music/SFX licensed; no clipping; final loudness consistent.
6. Export gate: 1080×1920@30fps; H.264/AAC; duration final; watch once muted (visual logic) and once with sound (timing).
