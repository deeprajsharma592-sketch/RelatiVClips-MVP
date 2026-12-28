---
name: th2
description: >-
  RelatiV Edits TH2 minimal philosophical talking-head skill for RelatiV Edit /
  Remotion: hierarchical Inter + Playfair Display captions, cobalt-paper
  illustrations, accent-blue line interrupts, dark-grid graphs, treated B-roll,
  and classical paintings locked to speech beats. Reverse-engineered from
  frame-by-frame visual and transcript analysis of 9 reference Shorts and
  g9xoKm5DEeU.
---

# TH2 · RelatiV Edits Minimal Talking Head

Canonical minimal educational/philosophical talking-head style for **RelatiV Edits**, reverse-engineered from actual video frames (`HuHj2-y5XCs`, `FZSwmYBdQ9o`, `AIFUBIy9YZQ`, `w1JbvlWmgJs`) and 9 timed transcripts (`39s–106s`, median `58s`, `172–234 WPM`).

Read `references/visual-spec.md` for exact measured hex colors, pixel coordinates, font sizes, and safe-zone geometry on `1080 × 1920` @ `30 fps`.
Read `references/nine-shorts-corpus.md` for the 9-Short corpus telemetry and narrative archetypes.

---

## 1. Core Editorial & Rhythm Laws

1. **Zero-Preamble Hook (`0.00s–3.50s`):** Open immediately on A-roll with either:
   - An enumerated promise (*"There's four big habits…"*),
   - A direct second-person diagnosis/question (*"Want to be a happier person?"*, *"you feel like a loser whenever you're scrolling"*), or
   - A sharp counter-intuitive claim (*"People can literally get divorced because… eye rolling"*).
   - Optional Hook Title Variant (`AIFUBIy9YZQ`): Stack bold condensed uppercase (`Inter` Black/ExtraBold, `#FDFDFD`, `0.90` line-height) at `y: 36%–60%` for the first `2.5s–3.0s`, then drop to lower-third captions.
2. **Announce on A-Roll, Illustrate on Explanation:**
   - Keep/return to the presenter's face whenever introducing a new point, category, or emotional turn (*"Number one…"*, *"Well, here's the beautiful thing…"*).
   - Cut to a graphic plate, treated B-roll, or painting only when *explaining*, *exemplifying*, or *quantifying* that point.
3. **Cut Cadence & Silence Discipline:**
   - Illustrated Minimal (`HuHj2-y5XCs`): ~30–35 cuts/min (~1.7s median shot length), ~55% A-roll / ~45% graphic + treated B-roll.
   - Clean A-Roll + Warm B-Roll (`AIFUBIy9YZQ`): ~6–8 cuts/min, 2–3s warm B-roll inserts, tight face punch-in zoom on the closing nuance (`40s–47s`).
   - Trim silences from millisecond word timestamps leaving **30 ms** of breathing pad (never 0 ms robotic cuts).
4. **Ground Truth Only:** Never fabricate stats, units, or quotes. Every number (`40–52%`, `42 years`, `7–12 years`) must come verbatim from speech. If unsupported, hold on A-roll.

---

## 2. Typography & Hierarchical Gap-Filling

- **Font Pairing:**
  - **Primary Sans:** `Inter` (`400` Regular, `500` Medium, `700` Bold) for supporting words and standard A-roll captions.
  - **Emphasis Serif:** `Playfair Display` (`500–600` Regular/SemiBold and `Italic`) for hero words, emotional verbs (*"divorced"*, *"painful"*, *"rejected"*, *"accidentally"*), and quote cards.
- **Line Budget:** `1–5 words` per beat. Never exceed 2 visual lines on A-roll.
- **Gap-Filling Rule (Signature Look):** On graphic/B-roll plates, set the 1–2 most important words in large `Playfair` (`96–136 px`, tight tracking `-0.03em`), then tuck the supporting words in `Inter` (`36–46 px`) into the negative-space gaps directly *above* or *below* the hero word's ascenders/descenders.

---

## 3. Color Palette & Surface Treatments

- **Electric Cobalt Blue Paper (Primary Graphic Ground):**
  - Center: `#004BF2` / `#003BEE`
  - Edge Vignette: `#00229A` / `#002ECF`
  - Cerulean Backlit Variant (silhouettes): `#1B81EE` (center `#187ADB`)
- **Paper & Ink:**
  - Off-White Chalk/Text: `#EDECF0` / `#F3F6F3` (pure white `#FDFDFD` on dark/B&W plates)
  - Embedded Card Paper: `#E6E8E8` / `#D1D1D1` (with fine grain/halftone)
  - Charcoal Ink (doodles/silhouettes): `#010408` / `#000213`
- **Treated B-Roll (Never Raw Stock):**
  - **Monochrome Dramatic:** High-contrast B&W (`#1B1B1B` shadows, `#3C3C3C` mids, `#FDFDFD` text) + subtle grain + edge vignette.
  - **Moody Warm / Cool Grade:** Amber/ochre or slate-blue grade + edge blur + darkened vignette so the center focal point pops behind white serif text.

---

## 4. Layout Zones & Platform Safe Areas (`1080 × 1920`)

- **A-Roll Captions:** Centered at `y: 68%–74%` (`1305–1420 px`), `x: 10%–90%`, keeping the speaker's mouth (`y: 38%–45%`) and YouTube Shorts bottom chrome (`y > 78%`) completely clear.
- **Graphic Plates (Text + Illustration Separation):**
  - *Split Vertical:* Hierarchical 2-font headline in upper zone (`y: 18%–36%`), chalk/line-art illustration in lower-middle (`y: 45%–90%`).
  - *Centered Card (`HuHj2` brain card):* Square stippled-paper card (`~68%` width = `~734 × 734 px`) at `y: 28%–66%`, `Playfair` label directly below at `y: 69%`.
  - *Podcast Multi-Cam Split (`FZSwmYBdQ9o`):* Top panel `y: 0%–66%` (speaker), bottom panel `y: 66%–100%` (wide 2-shot), captions at `y: 58%–62%` above the seam.
- **Right-Edge Guard:** Keep all text and key graphics inside `x: 8%–86%` in the lower half to avoid YouTube Shorts' right-hand action rail.

---

## 5. Attention-to-Detail Checklist & SFX Pass

1. **Textures move/breathe:** Paper grain and vignette must sit cleanly on the plate without harsh banding; keep embedded card borders crisp.
2. **No text-over-face collisions:** If a graphic or B-roll has a face or focal subject, place the 2-font cluster in the negative space *around* the subject, never over eyes/mouth.
3. **Hard cuts vs. slides:** Cut directly on speech beats for A-roll ↔ graphic switches; use quick `8–12 frame` cubic ease-out (`0.16, 1, 0.3, 1`) slide-ins for paintings and subtle `1.00 → 1.06` slow push-ins on B-roll.
4. **Sound Design Last (after visual timing locks):**
   - Subtle ambient/cinematic music bed (`-24 to -20 LUFS` under speech)
   - Soft mechanical/paper clicks on text & quote reveals
   - Pen/highlighter draw SFX on blue line & dark-grid graph animations
   - Restrained whooshes on camera pans / painting slide-ins
