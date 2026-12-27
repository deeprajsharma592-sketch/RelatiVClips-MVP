# RelatiV Motion Templates v2 — implementation contract

Server-side hidden design system + polished Remotion template layer. No template
names or code are exposed to the client as pickers; the pipeline selects and
resolves them automatically.

## Design tokens (`relativ-motion-v2`)

Two fonts, three core colours, fixed type scale and motion rules.

```json
{
  "version": "relativ-motion-v2",
  "template": "editorial_paper",
  "variant": "vivid",
  "fonts": {
    "display": "Anton",
    "text": "Inter",
    "display_file": "Anton-Regular.ttf",
    "text_file": "Inter-ExtraBold.ttf"
  },
  "colors": {
    "ink": "#101114",
    "paper": "#F7F3EA",
    "accent": "#FFD233",
    "muted": "#6B6A63",
    "surface": "#FFFDF7",
    "on_accent": "#101114"
  },
  "type": {
    "hero": 196,
    "display": 148,
    "headline": 92,
    "title": 64,
    "body": 52,
    "caption": 76,
    "label": 30,
    "overline": 26
  },
  "layout": {
    "width": 1080,
    "height": 1920,
    "margin_x": 64,
    "safe_top": 120,
    "safe_bottom": 250,
    "caption_center_y_pct": 78,
    "top_lane_y_pct": 9,
    "max_line_chars": 24
  },
  "motion": {
    "easing": {
      "outExpo": [0.16, 1, 0.3, 1],
      "outQuint": [0.22, 1, 0.36, 1],
      "inOutCubic": [0.65, 0, 0.35, 1],
      "inCubic": [0.32, 0, 0.67, 0]
    },
    "fast_ms": 160,
    "base_ms": 280,
    "slow_ms": 420,
    "stagger_ms": 85,
    "settle_s": 0.55,
    "exit_ms": 160
  },
  "grade": {
    "brightness": 0.97,
    "contrast": 1.16,
    "saturate": 1.02,
    "vignette": 0.28,
    "grain": 0.035
  },
  "opening": {
    "flash": true,
    "flash_ms": 133,
    "zoom_from": 1.15,
    "zoom_ms": 520
  },
  "audio": {
    "target_lufs": -14.0,
    "true_peak_db": -1.5,
    "sfx_palette": ["hit", "whoosh", "pop"]
  }
}
```

## Hidden templates

1. `hook_flash` — opening flash + zoom 115→100 + kicker/headline word masked reveal.
2. `caption_kinetic` — 2–4 word captions, fixed lane at 78%, bold 76px, highlight
   accent, active-word pop, dark plate; continuous from first to last word.
3. `big_number` — huge numeral/value, count-up or pop reveal, grounded label,
   accent underline sweep.
4. `list_reveal` — numbered badges, connector rail, word-anchored sequential
   reveal, earlier items stay visible, accent current item.
5. `comparison_fullscreen` — edge-to-edge takeover scene: dimmed footage, two
   large opposing panels, animated divider/arrow, word-anchored side reveals.
6. `fullscreen_scene` — generic full-screen animated explainer scene (chapter /
   process / data scene) using slots and items; dark/paper takeover treatment.
7. `quote_tagline` — oversized quote glyph, line-mask reveal, attribution slot.
8. `end_card_cta` — final clean lockup/CTA card.

All templates use only the design tokens. Remotion is the canonical renderer for
`motion_cues`; HyperFrames remains the legacy fallback when no `motion_cues`
exist.

## Stored fields (only in `document.meta.style_overrides`)

```jsonc
{
  "motion_design": { /* resolved tokens snapshot + grade/opening/caption/audio */ },
  "motion_cues": [
    {
      "id": "mc_0",
      "template": "comparison_fullscreen",
      "variant": "vivid",
      "t0": 19.32,
      "t1": 23.12,
      "anchor": "fullscreen",
      "slots": {
        "title": "THE REAL PROBLEM",
        "left_label": "ISN'T MANAGING",
        "left_value": "conversation",
        "right_label": "IT'S MANAGING",
        "right_value": "the commitment"
      },
      "items": [
        {"slot": "left", "label": "conversation", "t": 19.32, "emphasis": false},
        {"slot": "right", "label": "the commitment", "t": 21.5, "emphasis": true}
      ],
      "reveals": [
        {"slot": "left_value", "word_id": "w42", "t": 19.32},
        {"slot": "right_value", "word_id": "w52", "t": 21.5}
      ],
      "emphasis_word_ids": ["w52"],
      "accent": "#FFD233",
      "motion": {"in_ms": 280, "stagger_ms": 85, "ease": "outExpo", "settle_s": 0.55},
      "sfx": [{"t": 19.32, "id": "whoosh", "lufs": -18}, {"t": 21.5, "id": "pop", "lufs": -18}],
      "reason": "Show the shift from conversation to commitment."
    }
  ]
}
```

## Backend API (`backend/pipeline/design_system.py`)

```python
DESIGN_SYSTEM_VERSION = "relativ-motion-v2"
TEMPLATE_IDS = ("hook_flash", "caption_kinetic", "big_number", "list_reveal",
                "comparison_fullscreen", "fullscreen_scene", "quote_tagline", "end_card_cta")

def design_tokens(template: str = "editorial_paper", variant: str = "vivid") -> dict
def design_skill_digest() -> str
def apply_motion_design(document: Mapping, *, transcript=None, beats=None,
                        captions=None, style="p3", hook_text=None) -> dict
```

`apply_motion_design` returns a new validated document with:
- `meta.style_overrides.motion_design` and `motion_cues`;
- captions regrouped to 2–4 words, `y_pct = 78`, continuous from first word;
- `fx` containing sentence-timed `punch_zoom` every 3.5–4.5 s (no duplicate
  within 2.2 s) and opening shake;
- `meta.style_overrides.grade` tokens.

## Mapping from existing catalog cues

| catalog spec | motion template |
|---|---|
| `gfx_kinetic_stat` | `big_number` |
| `gfx_list_reveal` / `gfx_path_steps` | `list_reveal` |
| `gfx_two_state_compare` | `comparison_fullscreen` (anchor `fullscreen`) |
| `gfx_quote_card` | `quote_tagline` |
| `gfx_hook_card` | `hook_flash` |
| `gfx_chapter_card` / other | `fullscreen_scene` |

Legacy `director_overlays` `hook_title` → opening `hook_flash` cue (t0=0,
flash + zoom); use supplied hook text or existing overlay text.

## Renderer contract

- Remotion: `RelatiVEditComposition.tsx` renders `motion_cues` via new
  `remotion-renderer/src/templates/` components, applies `motion_design.grade`
  (filter + vignette/grain), opening flash + zoom, upgraded caption template,
  and ignores legacy `EditGraphicsLayer` when `motion_cues` present.
- Final renderer (`backend/pipeline/edit_render.py`): prefer Remotion when
  `meta.style_overrides.motion_cues` exists and Remotion is available (explicit
  `EDIT_RENDER_ENGINE` still wins except default); normalize final audio to
  -14 LUFS / -1.5 dBTP via ffmpeg `loudnorm` post-pass; strip default old cache.
- Browser preview is out of scope for this pass (final output on server matters).
