# Faceless · Voiceover Stack & Multi-Language Spec

## 1. Voice Resolution Order

Resolve the narration track before visual timing locks:

1. **Creator Upload (`recording`):** User-supplied `.m4a` / `.wav` / `.mp3` inside the project. Zero API cost, maximum authenticity (recommended for founder X/LinkedIn posts).
2. **Primary Free Beta TTS (`openrouter_heygen`):** OpenRouter `heygen/heygen-voice-1-turbo:free` (`44.1 kHz` mono PCM, natural narration such as voice `bram`).
3. **Fallback Free Beta TTS (`openrouter_inworld`):** OpenRouter `inworld/inworld-tts-2-flash-realtime:free` (`~50 ms` TTFA) when HeyGen hits rate limits or errors.
4. **Offline / Deterministic Fallback (`edge_tts` / `kokoro`):**
   - `edge-tts` (Python) for multi-language neural voices + native `WordBoundary` millisecond timestamps.
   - Local Kokoro (`npx hyperframes tts`) when offline or inside HyperFrames.
5. **Optional Pro Narrator (`elevenlabs`):** Monid `elevenlabs /text-to-speech` (`~$0.04–$0.08 / 1K chars`) or user key when dramatic storytelling nuance is explicitly requested.

## 2. Word-Timestamp Alignment (`timings.json`)

- **If `edge-tts`:** Capture `WordBoundary` events directly into `[{ "id": "w_0", "w": "...", "t0": 0.12, "t1": 0.44 }, ...]`.
- **If OpenRouter TTS / Creator Upload / ElevenLabs:** Run `faster-whisper` (or Parakeet) with `word_timestamps=True` on the generated `.wav` to produce identical `timings.json` word intervals.
- **Cut Padding:** Trim long TTS/recording pauses leaving **30–60 ms** natural breathing room; never overlap word intervals.

## 3. Multi-Language Support & Typography Matrix

When the user selects a language, configure script writing, TTS voice, font stack, and QC checks together:

| Language Code | Display Label | Script / TTS Notes | Font Stack (Primary + Fallback) |
|---|---|---|---|
| `en` | English | Write numbers/units naturally (*"forty percent"*, *"two billion"*) | `Inter`, `Playfair Display`, `JetBrains Mono` |
| `hi` | Hindi (Devanagari) | Keep sentences crisp (`6–12 words`); write numbers in Devanagari/Hindi words for clean TTS | `Noto Sans Devanagari`, `Inter` |
| `hi-en` | Hinglish (Hindi + English) | Bilingual script switching; render mixed Latin + Devanagari runs with unified baseline | `Inter` + `Noto Sans Devanagari` |
| `es` / `fr` / `pt` / `de` | European Languages | Account for ~15–25% longer word expansion in caption wrap; keep ≤5 words/caption | `Inter`, `Playfair Display` (Latin-ext) |
| `ar` | Arabic | Enable `dir="rtl"` on caption containers; keep numbers/units cleanly shaped | `Noto Sans Arabic`, `Inter` |
| `ja` | Japanese | Tighten tracking (`0em`), break on phrase particles, verify CJK width | `Noto Sans JP`, `Inter` |

## 4. Audio Mastering Targets (All Modes, All Languages)

- **Integrated Loudness:** `-14 LUFS` (valid QC window `-18` to `-14 LUFS`)
- **Loudness Range (LRA):** `<= 4 LU`
- **True Peak:** `<= -1.0 dBTP` (strictly `<= 0 dBTP` per `render_qc.py`)
- **Ducking:** Duck background underscore ~`56%` (`-6 dB`) under active VO and `82%` during pre-drop tension gaps.
