---
name: faceless
description: >-
  RelatiV Edits Skill #4 — Unified Faceless Video skill for RelatiV Edit /
  Remotion / Three.js. Supports 5 selectable visual modes (map_explainer,
  parallax_story, 3d_explainer, editorial_collage, roblox_story) and
  multi-language narration (en, hi, hi-en, es, fr, pt, etc.) using User
  Upload, OpenRouter HeyGen Voice Turbo (free), Inworld Realtime TTS-2 Flash
  (free), or edge-tts/Kokoro fallback with millisecond word alignment and
  -14 LUFS mastering.
---

# Faceless · RelatiV Edits Unified Faceless Skill

Canonical Skill #4 in the core RelatiV Edits lineup (`th1`, `th2`, `th3`, `faceless`). **DeepSeek V4.1 Flash 1214** (`deepseek-v4.1-flash-1214`) owns the entire end-to-end flow—from experimental story ideation and anti-slop scripting to clause-locked visual scene choreography and final Remotion/Three.js render spec.

When a creator selects **Faceless**, they choose:
1. **Mode (1 of 5):** `map_explainer`, `parallax_story`, `3d_explainer`, `editorial_collage`, or `roblox_story`
2. **Language:** `en`, `hi`, `hi-en` (Hinglish), `es`, `fr`, `pt`, `de`, `ja`, etc.
3. **Aspect Ratio:** `9:16` (`1080 × 1920`, default for Shorts/Reels), `16:9` (`1920 × 1080`), or `1:1` (`1080 × 1080`) at `30 fps` CFR.

Read `references/deepseek-story-and-visual-engine.md` first for the 3-pass **DeepSeek V4.1 1214** script, anti-slop hook, and visual excellence engine.
Read `references/modes.md` for exact color tokens, typography, camera rules, and layer stacks for all 5 modes.
Read `references/voice-and-languages.md` for the voice synthesis fallback chain, multi-language font/glyph gates, and TTS script formatting rules.

---

## 1. Core Faceless Laws (Non-Negotiable)

1. **Frame-0 Visual Hook (`0.0s–1.7s`):** Never open on black, fade-ins, or logos. Frame 0 must already show a lit, moving 3D world, tactical map, collage, or scene set-piece paired with an immediate curiosity gap or high-stakes rule.
2. **Living Camera & 1.5–3.5s Visual Cadence:** Never hold a static frame `> 4.0s`. Every beat uses continuous camera push/drift (`3–7%`), camera flight, or pose/prop change locked to spoken clauses.
3. **One Hero Text Group + Clean Captions:** Keep at most one hero focal text group (giant number, rubber stamp, or highlight callout) per beat plus lower-center captions (`1–2 lines`, `3–8 words`, inside `y: 68%–74%` / `x: 8%–86%` safe margins).
4. **Zero-Slop Restraint & Grounded Claims:** Never fabricate numbers, quotes, dates, or maps. If a claim lacks data, tell the story visually without fake stats or fake UI badges.
5. **Deterministic Timeline & Independent QC:** Render via deterministic frame-accurate timelines (`1080 × 1920 @ 30 fps`) synced to millisecond word timestamps (`timings.json`), pass `render_qc.py` (`0` missing glyphs, `0` clipped captions, `-18` to `-14 LUFS`, `TP <= 0 dBTP`), and inspect actual keyframes before master export.

---

## 2. The 5 Selectable Faceless Modes

| Mode ID | Label | Best Platform Fit | Core Visual Grammar |
|---|---|---|---|
| `map_explainer` | **3D Map Explainer** | Reels, Shorts, X, LinkedIn | Satellite/relief maps on cobalt blueprint desk (`#0B5CC8`), die-cut stickers with white borders, glowing route arcs, red rubber stamps (`#E6392F`), shallow-DOF hero props |
| `parallax_story` | **2.5D Parallax Story** | Instagram Reels, TikTok | Multi-plane Z-depth ink-wash cutouts (Foreground → Midground → Background), warm sepia/teal/burnt ochre chiaroscuro lighting, true-story twists |
| `3d_explainer` | **3D Explainer** | Shorts, Reels, Science/Tech | Stylized PBR/cutaway 3D models & physics simulations (X-ray shells, force indicators) OR moody noir 3D dioramas & tactical HUDs |
| `editorial_collage` | **Editorial Collage** | X, LinkedIn, Business/Policy | Tactile paper/newsprint grounds, yellow highlighter swipes (`#FFF200`), animated bar/line charts, map zooms, archival cutouts |
| `roblox_story` | **Blocky 3D Story** | Shorts, TikTok, Storytelling | Articulated blocky 3D character rigs with swappable 2D expressive faces, faction-colored modular towns (`Blue` vs `Orange`), dramatic camera cuts |

---

## 3. Voiceover & Multi-Language Pipeline

1. **Voice Source Resolution Order:**
   - **Option A (Creator Recording):** Use uploaded voiceover (`m4a`/`wav`) directly for maximum authenticity.
   - **Option B (Primary Free Beta TTS):** OpenRouter **`heygen/heygen-voice-1-turbo:free`** (`44.1 kHz PCM`).
   - **Option C (Fallback Free Beta TTS):** OpenRouter **`inworld/inworld-tts-2-flash-realtime:free`** (`~50 ms` TTFA).
   - **Option D (Offline / Rate-Limit Fallback):** **`edge-tts`** (emits native `WordBoundary` ms timestamps) or local **Kokoro** (`npx hyperframes tts`).
   - **Option E (Optional Pro Narrator):** **ElevenLabs** (via Monid or direct key) when dramatic storytelling nuance is requested.
2. **Word-Level Timing:** If the voice source is `edge-tts`, consume `WordBoundary` millisecond events directly; for user recordings or OpenRouter PCM/WAV audio, run `faster-whisper` / Parakeet alignment to produce `timings.json`.
3. **Multi-Language Formatting:** Write scripts in the target language with numbers/acronyms written cleanly for TTS, load matching fallback fonts (`Noto Sans`, `Noto Sans Devanagari`, `Noto Serif`, `Noto Sans Arabic`, etc.), and verify `missing_glyphs == 0` in QC.

---

## 4. Production Workflow

1. **Select Mode, Language & Aspect Ratio:** Lock `mode`, `language`, `aspect_ratio`, and runtime (`35–55s` tight hook or `60–90s` full arc).
2. **Beat Sheet (Clause-by-Clause):** Break narration into `1.5–4.0s` visual beats, alternating layouts/grades every `3–5s` and assigning exact camera moves and anchor words.
3. **Voiceover & Word Timing:** Generate or ingest voice track → extract `timings.json` → mix sound design & ducked underscore to **`-14 LUFS`** (`TP <= -1 dBTP`).
4. **Deterministic Build & Keyframe QA:** Build scenes synced to `timings.json`, verify frame 0 lit motion, grade shifts, safe-zone captions, zero WebGL/console errors, and exact A/V sync.
5. **Final Render & Review:** Export `H.264 High / yuv420p / 30 fps CFR / AAC 160–192k +faststart`, run `scripts/edit_qc.py`, and spot-check muted + with sound.
