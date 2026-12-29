---
name: faceless
description: >-
  RelatiV Edits Skill #4 — Pure-2D Faceless Story Video Engine (zero 3D / WebGL).
  Supports 3 active styles (noir_thriller, cutaway_explainer, editorial_collage),
  JarvisLabs deepseek-v4.1-flash-1214 scripting + visual bible, OpenRouter 2D
  keyframes (FLUX.2 Klein 4B / FLUX.1 Schnell), wide+punch-in beat reuse,
  and multi-language voiceover with browser-first rendering.
---

# Faceless · Pure-2D Story Engine

Canonical Skill #4 in RelatiV Edits. Runs strictly as a **pure-2D keyframe pipeline** (zero Three.js / WebGL / 3D engine).

- **Story LLM:** JarvisLabs **`deepseek-v4.1-flash-1214`** (`$0.07/M` in, `$0.49/M` out, ~$0.0015/story) via `backend/pipeline/faceless/story.py`.
- **2D Keyframes:** OpenRouter **`black-forest-labs/flux.2-klein-4b`** (`$0.0145`/img, Standard — 500 credits) or **`black-forest-labs/flux.1-schnell`** (`$0.003`/img, Budget — 200 credits) via `backend/pipeline/faceless/images.py`.
- **BYO Images:** Script + storyboard only (`none` — 100 credits).
- **Redraws:** 100 credits (Klein 4B) / 30 credits (Schnell).
- **Frame Reuse:** 6–7 locked keyframes become **12–14 beats** by pairing each wide shot (`scale=1.0`) with a cropped punch-in beat (`scale=1.35..1.55`).
- **Rendering:** Browser-first 2D composition (`$0` server render) at `9:16` (`1080 × 1920`).

See `references/modes.md` for style tokens and legacy mode mappings.
See `references/voice-and-languages.md` for TTS priority and language stacks.

## Active Styles

| Style ID | Reference Inspiration | Legacy Alias(es) | Core Grammar |
|---|---|---|---|
| `noir_thriller` | `@saveo.house` | `parallax_story`, `roblox_story` | 2nd-person cold open, real-world rule, sharp escalations, twist, optional `A vs B` cliffhanger card |
| `cutaway_explainer` | `Zack D. Films` (2D cutaway stills) | `3d_explainer` | Stylized 2D cross-section stills, cause-and-effect narration, pointer callouts |
| `editorial_collage` | Vox / editorial paper breakdown | `map_explainer` | Warm paper-cutout stills, newsprint textures, stat & quote callouts |

## Hard Anti-Slop Rules

1. Never open with banned clichés (*"Have you ever…"*, *"Did you know…"*, *"Imagine if…"*, *"In today's video…"*, *"Here's why…"*, *"Hey guys"*, *"Welcome back"*, *"Let's dive in"*).
2. Stay inside **60–210 spoken words** (target **80–165 words**); auto-retry once if the opener or word count fails.
3. Lock one `visual_bible` across all 6–7 keyframes for wardrobe, palette, lighting, and lens coherence.
4. Keep captions legible in the safe zone with at most one overlay badge (`stamp`, `stat`, `pointer`, `quote`) per punch-in beat.

## Voiceover Priority

1. Creator uploaded audio (`recording`) — `$0`.
2. OpenRouter `heygen/heygen-voice-1-turbo:free` — `$0`.
3. OpenRouter `inworld/inworld-tts-2-flash-realtime:free` — `$0`.
4. Optional paid fallback (`OPENROUTER_PAID_TTS_FALLBACK=1`, `openai/gpt-4o-mini-tts`, `~$0.015`/story).
5. `edge-tts` with native `WordBoundary` millisecond timings.
