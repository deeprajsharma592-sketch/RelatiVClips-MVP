"""Server-side hidden design system for Motion Templates v2.

Contract: ``docs/MOTION-TEMPLATES-V2.md``. No template names are exposed as
client pickers; the pipeline resolves tokens and motion cues deterministically.
"""

from __future__ import annotations

import copy
import math
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

DESIGN_SYSTEM_VERSION = "relativ-motion-v2"
TEMPLATE_IDS: tuple[str, ...] = (
    "hook_flash",
    "caption_kinetic",
    "big_number",
    "list_reveal",
    "comparison_fullscreen",
    "fullscreen_scene",
    "quote_tagline",
    "end_card_cta",
    # Visual Addon v3 — RelatiV shapes, layers and in-between beats
    "behind_head",
    "callout_annotation",
    "identity_plate",
    "progress_rail",
    "scene_transition",
    "brand_sting",
)
VISUAL_ADDON_VERSION = "relativ-visual-v3"
FULLSCREEN_TEMPLATES: frozenset[str] = frozenset(
    {
        "hook_flash",
        "comparison_fullscreen",
        "fullscreen_scene",
        "quote_tagline",
        "end_card_cta",
        "scene_transition",
    }
)
ITEMLESS_TEMPLATES: frozenset[str] = frozenset(
    {
        "hook_flash",
        "caption_kinetic",
        "big_number",
        "quote_tagline",
        "end_card_cta",
        "behind_head",
        "callout_annotation",
        "identity_plate",
        "progress_rail",
        "scene_transition",
        "brand_sting",
    }
)
FACELESS_MARKERS: tuple[str, ...] = (
    "faceless",
    "voiceover",
    "voice_over",
    "voice-over",
    "narrated",
    "narration",
    "audio_only",
    "audio-led",
    "audio_led",
    "broll_only",
    "b_roll_only",
    "animated_explainer",
    "animation_explainer",
)
DESIGN_TEMPLATE_IDS: tuple[str, ...] = (
    "editorial_paper",
    "kinetic_bold",
    "modern_newsroom",
    "soft_premium",
    "clean_mono",
    "nightfall",
)
SKILLS_DIR = Path(__file__).resolve().with_name("design_skills")

# Motion Templates v4: video layer mode per cue template. ``hook_flash`` is
# overridden to ``hidden`` for the opening cue (t0 <= 0.5s) so the hero scene
# stays opaque; mid-clip hook cards use the inset video card.
TEMPLATE_VIDEO_MODES: dict[str, str] = {
    "hook_flash": "inset",
    "caption_kinetic": "full",
    "big_number": "inset",
    "list_reveal": "inset",
    "comparison_fullscreen": "hidden",
    "fullscreen_scene": "hidden",
    "quote_tagline": "hidden",
    "end_card_cta": "hidden",
    "behind_head": "hidden",
    "callout_annotation": "inset",
    "identity_plate": "inset",
    "progress_rail": "inset",
    "scene_transition": "hidden",
    "brand_sting": "inset",
}

GFX_TEMPLATE_MAP: dict[str, str] = {
    "gfx_kinetic_stat": "big_number",
    "gfx_list_reveal": "list_reveal",
    "gfx_path_steps": "list_reveal",
    "gfx_two_state_compare": "comparison_fullscreen",
    "gfx_quote_card": "quote_tagline",
    "gfx_hook_card": "hook_flash",
    "gfx_chapter_card": "fullscreen_scene",
    # Visual Addon v3: every catalog graphic gets a designed RelatiV shape
    "gfx_callout_arrow": "callout_annotation",
    "gfx_screen_magnifier": "callout_annotation",
    "gfx_lower_third": "identity_plate",
    "gfx_name_tag": "identity_plate",
    "gfx_progress_bar": "progress_rail",
    "gfx_transition_wipe": "scene_transition",
    "gfx_logo_sting": "brand_sting",
    "gfx_end_card": "end_card_cta",
    "bd_word_behind": "behind_head",
    "bd_chapter_plate": "fullscreen_scene",
}

MIN_CAPTION_DISPLAY_S = 0.25
CAPTION_GAP_S = 0.005
CAPTION_Y_PCT = 78.0
MAX_CAPTION_WORDS = 4

_EASE_ALIASES = {
    "ease_out": "outQuint",
    "power3.out": "outExpo",
    "power2.out": "outQuint",
    "power2.inOut": "inOutCubic",
    "power2.in": "inCubic",
    "outexpo": "outExpo",
    "outquint": "outQuint",
    "inoutcubic": "inOutCubic",
    "incubic": "inCubic",
}

_STOPWORDS = frozenset(
    "a an the and or but nor so yet for to of in on at by with from into onto over "
    "under about as is are was were be been being am do does did done have has had "
    "having i me my we us our you your he him his she her it its they them their "
    "this that these those there here what which who whom when where why how if then "
    "than too very just not no yes yeah ok okay um uh like".split()
)


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _base_tokens() -> dict[str, Any]:
    return {
        "version": DESIGN_SYSTEM_VERSION,
        "template": "editorial_paper",
        "variant": "vivid",
        "fonts": {
            "display": "Anton",
            "text": "Inter",
            "numeric": "Anton",
            "display_file": "Anton-Regular.ttf",
            "text_file": "Inter-ExtraBold.ttf",
            "numeric_file": "Anton-Regular.ttf",
        },
        "colors": {
            "ink": "#101114",
            "paper": "#F7F3EA",
            "accent": "#FFD233",
            "muted": "#6B6A63",
            "surface": "#FFFDF7",
            "on_accent": "#101114",
            "accent2": "#2546D8",
            "line": "rgba(16,17,20,0.12)",
        },
        "type": {
            "hero": 196,
            "display": 148,
            "headline": 92,
            "title": 64,
            "body": 52,
            "caption": 76,
            "label": 30,
            "overline": 26,
        },
        "layout": {
            "width": 1080,
            "height": 1920,
            "margin_x": 64,
            "safe_top": 120,
            "safe_bottom": 250,
            "caption_center_y_pct": 78,
            "top_lane_y_pct": 9,
            "max_line_chars": 24,
            "video_inset": {
                "scale": 0.67,
                "center_y_pct": 58.5,
                "radius": 36,
                "border": "rgba(255,255,255,0.10)",
            },
        },
        "motion": {
            "easing": {
                "outExpo": [0.16, 1, 0.3, 1],
                "outQuint": [0.22, 1, 0.36, 1],
                "inOutCubic": [0.65, 0, 0.35, 1],
                "inCubic": [0.32, 0, 0.67, 0],
            },
            "fast_ms": 160,
            "base_ms": 280,
            "slow_ms": 420,
            "stagger_ms": 85,
            "settle_s": 0.55,
            "exit_ms": 160,
        },
        "grade": {
            "brightness": 0.97,
            "contrast": 1.16,
            "saturate": 1.02,
            "vignette": 0.28,
            "grain": 0.035,
        },
        "opening": {
            "flash": True,
            "flash_ms": 133,
            "zoom_from": 1.15,
            "zoom_ms": 520,
        },
        "caption": {
            "font_size": 76,
            "y_pct": 78,
            "max_words": 4,
            "plate": True,
            "accent": "#FFD233",
            "max_lines": 2,
        },
        "audio": {
            "target_lufs": -14.0,
            "true_peak_db": -1.5,
            "sfx_palette": ["hit", "whoosh", "pop"],
        },
        "retention": {
            "fullscreen_max_s": 2.8,
            "opening_max_s": 2.0,
            "fullscreen_min_gap_s": 2.5,
        },
    }


_THEME_OVERRIDES: dict[str, dict[str, Any]] = {
    "editorial_paper": {},
    "kinetic_bold": {
        "grade": {"contrast": 1.20, "saturate": 1.08, "vignette": 0.24, "grain": 0.03},
        "opening": {"zoom_from": 1.18, "zoom_ms": 480},
    },
    "modern_newsroom": {
        "grade": {"brightness": 0.98, "contrast": 1.12, "saturate": 0.98, "vignette": 0.22, "grain": 0.03},
        "opening": {"flash_ms": 120, "zoom_from": 1.12, "zoom_ms": 500},
    },
    "soft_premium": {
        "grade": {"brightness": 0.99, "contrast": 1.08, "saturate": 0.98, "vignette": 0.20, "grain": 0.025},
        "opening": {"flash": False, "zoom_from": 1.08, "zoom_ms": 600},
    },
    "clean_mono": {
        "grade": {"brightness": 0.98, "contrast": 1.10, "saturate": 0.90, "vignette": 0.18, "grain": 0.02},
        "opening": {"flash": False, "zoom_from": 1.06, "zoom_ms": 520},
    },
    # Motion Templates v4 — Nightfall premium dark-navy product theme.
    "nightfall": {
        "fonts": {
            "display": "Inter",
            "text": "Inter",
            "numeric": "Anton",
            "display_file": "Inter-ExtraBold.ttf",
            "text_file": "Inter-Bold.ttf",
            "numeric_file": "Anton-Regular.ttf",
        },
        "colors": {
            "ink": "#F4F6FF",
            "paper": "#070B1A",
            "accent": "#FFC857",
            "muted": "#8E9AC2",
            "surface": "#111A36",
            "on_accent": "#0A0F1F",
            "accent2": "#6F8BFF",
            "line": "rgba(255,255,255,0.10)",
        },
        "type": {
            "hero": 104,
            "display": 88,
            "headline": 68,
            "title": 46,
            "body": 34,
            "caption": 58,
            "label": 24,
            "overline": 20,
        },
        "layout": {
            "width": 1080,
            "height": 1920,
            "margin_x": 56,
            "safe_top": 96,
            "safe_bottom": 230,
            "caption_center_y_pct": 82,
            "video_inset": {
                "scale": 0.67,
                "center_y_pct": 58.5,
                "radius": 36,
                "border": "rgba(255,255,255,0.10)",
            },
        },
        "motion": {
            "base_ms": 300,
            "slow_ms": 520,
            "stagger_ms": 75,
            "settle_s": 0.6,
            "exit_ms": 180,
        },
        "grade": {
            "brightness": 0.96,
            "contrast": 1.13,
            "saturate": 1.03,
            "vignette": 0.34,
            "grain": 0.03,
        },
        "opening": {
            "flash": True,
            "flash_ms": 120,
            "zoom_from": 1.12,
            "zoom_ms": 520,
        },
        "caption": {
            "font_size": 58,
            "y_pct": 82,
            "max_words": 3,
            "plate": True,
            "accent": "#FFC857",
            "max_lines": 2,
        },
        "audio": {
            "target_lufs": -14.0,
            "true_peak_db": -1.5,
        },
    },
}


def _merge_tokens(target: dict[str, Any], overrides: Mapping[str, Any]) -> None:
    """Deep-merge theme overrides into base tokens, preserving extra fields."""
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(target.get(key), dict):
            _merge_tokens(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def design_tokens(template: str = "editorial_paper", variant: str = "vivid") -> dict[str, Any]:
    """Resolve the hidden design tokens for a design theme and variant."""
    tpl = str(template or "editorial_paper").strip().lower()
    if tpl not in DESIGN_TEMPLATE_IDS:
        tpl = "editorial_paper"
    var = str(variant or "vivid").strip().lower()
    if var not in {"vivid", "calm"}:
        var = "vivid"
    tokens = _base_tokens()
    tokens["template"] = tpl
    tokens["variant"] = var
    overrides = _THEME_OVERRIDES.get(tpl, {})
    _merge_tokens(tokens, overrides)
    if var == "calm":
        tokens["opening"]["flash"] = False
        tokens["opening"]["zoom_from"] = round(min(float(tokens["opening"]["zoom_from"]), 1.08), 2)
        tokens["opening"]["zoom_ms"] = int(tokens["opening"]["zoom_ms"]) + 80
        grade = tokens["grade"]
        grade["contrast"] = round(1.0 + (float(grade["contrast"]) - 1.0) * 0.55, 3)
        grade["saturate"] = round(1.0 + (float(grade["saturate"]) - 1.0) * 0.5, 3)
        grade["vignette"] = round(float(grade["vignette"]) * 0.55, 3)
        grade["grain"] = round(float(grade["grain"]) * 0.55, 4)
    return tokens


def _compact_markdown(text: str, max_bullets: int = 14) -> str:
    lines = [line.rstrip() for line in text.splitlines()]
    title = ""
    bullets: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#") and not title:
            title = stripped.lstrip("#").strip()
            continue
        if stripped.startswith(("-", "*", "1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.")):
            bullets.append(stripped if stripped.startswith("-") else f"- {stripped.split('. ', 1)[-1]}")
            if len(bullets) >= max_bullets:
                break
    if not bullets:
        bullets = [f"- {line.strip()}" for line in lines if line.strip()][:max_bullets]
    heading = title or "Design rules"
    return "\n".join([f"## {heading}", *bullets])


def design_skill_digest() -> str:
    """Compact markdown digest of ``design_skills/*.md`` for prompt injection."""
    parts = ["# RelatiV Motion Design System v2 — Skill Digest"]
    files: list[Path] = []
    if SKILLS_DIR.is_dir():
        files = sorted(SKILLS_DIR.glob("*.md"), key=lambda p: p.name)
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if text.strip():
            parts.append(_compact_markdown(text))
    return "\n\n".join(parts).strip() + "\n"


def select_design_template(
    *,
    style: str | None = None,
    content_type: str | None = None,
    niche: str | None = None,
    brief: Mapping[str, Any] | str | None = None,
    variant: str | None = None,
) -> str:
    """Deterministic hidden design theme selection."""
    style_key = str(style or "").strip().lower()
    chunks: list[str] = [str(content_type or ""), str(niche or "")]
    if isinstance(brief, Mapping):
        chunks.extend([str(brief.get("content_type") or ""), str(brief.get("niche") or ""), str(brief.get("prompt") or "")])
    elif isinstance(brief, str):
        chunks.append(brief)
    text = " ".join(chunks).lower()

    if style_key in {"p1", "p2", "hormozi", "text-behind"}:
        return "kinetic_bold"
    if style_key in {"clean", "karaoke"}:
        return "clean_mono"
    if any(k in text for k in ("kinetic", "viral", "comedy", "funny", "entertainment", "sports", "gaming", "action", "hype", "reaction", "energetic", "high energy")):
        return "kinetic_bold"
    if any(k in text for k in ("news", "newsroom", "analysis", "analyst", "finance", "financial", "politics", "policy", "economics", "economy", "documentary", "investigat", "report")) or re.search(r"(?<![a-z0-9])markets?(?![a-z0-9])", text):
        return "modern_newsroom"
    if any(k in text for k in ("wellness", "lifestyle", "beauty", "fashion", "luxury", "premium", "calm", "mindful", "relationship", "dating", "self care", "selfcare", "travel", "food", "home")) or re.search(r"(?<![a-z0-9])soft(?![a-z0-9])", text):
        return "soft_premium"

    # Motion Templates v4: Nightfall is the default for product / tech /
    # explainer / pitch / business clips (including content_type explainer and
    # niche/brief "product pitch").
    nightfall_keywords = (
        "product", "tech", "startup", "saas", "app", "explainer", "pitch",
        "business", "demo", "software", "brand", "launch", "marketing",
        "b2b", "b2c", "founder",
    )
    for keyword in nightfall_keywords:
        if keyword == "app":
            if re.search(r"(?<![a-z0-9])apps?(?![a-z0-9])", text):
                return "nightfall"
        elif keyword in text:
            return "nightfall"

    if any(k in text for k in ("minimal", "mono", "monochrome", "design", "architecture", "portfolio")):
        return "clean_mono"
    return "editorial_paper"


def _resolve_variant(document: Mapping[str, Any], style: str | None = None) -> str:
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    for source in (meta, overrides):
        bp = source.get("style_blueprint")
        if isinstance(bp, Mapping):
            if bp.get("reduced_motion") is True:
                return "calm"
            if str(bp.get("look_preset") or "").lower() in {"quiet", "reduced_motion"}:
                return "calm"
            density = _num(bp.get("density"))
            if density is not None and density <= 0.5:
                return "calm"
        for key in ("graphics_density", "density", "motion_density"):
            value = source.get(key)
            density = _num(value)
            if density is not None and density <= 0.5:
                return "calm"
            if str(value or "").strip().lower() in {"quiet", "calm", "low", "minimal", "reduced", "reduced_motion"}:
                return "calm"
    return "vivid"


def _token_context(document: Mapping[str, Any], style: str | None = None) -> tuple[str, str, dict[str, Any]]:
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    variant = _resolve_variant(document, style)
    design_template = select_design_template(
        style=style or document.get("style"),
        content_type=str(meta.get("content_type") or overrides.get("content_type") or "") or None,
        niche=str(meta.get("niche") or overrides.get("niche") or "") or None,
        brief=meta.get("brief") or overrides.get("brief") or overrides.get("style_blueprint"),
        variant=variant,
    )
    return design_template, variant, design_tokens(design_template, variant)


def _duration_of(document: Mapping[str, Any]) -> float:
    duration = _num(document.get("duration"))
    if duration is not None and duration > 0:
        return duration
    return 0.0


def _word_time_map(transcript: Mapping[str, Any] | None, captions: Sequence[Mapping[str, Any]] | None, duration: float) -> dict[str, float]:
    times: dict[str, float] = {}
    try:
        from .story_beats import numbered_words

        words = numbered_words(transcript, captions, duration=duration if duration > 0 else None)
        for word in words:
            wid = str(word.get("id") or "")
            t0 = _num(word.get("t0"))
            if wid and t0 is not None:
                times[wid] = t0
    except Exception:
        pass
    return times


def _norm_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _resolve_hook_text(
    hook_text: Any,
    overrides: Mapping[str, Any],
    captions: Sequence[Mapping[str, Any]],
    duration: float,
    transcript: Mapping[str, Any] | None = None,
) -> str:
    if hook_text is not None and _norm_text(hook_text):
        return _norm_text(hook_text)
    overlays = overrides.get("director_overlays")
    if isinstance(overlays, Sequence) and not isinstance(overlays, (str, bytes)):
        for overlay in overlays:
            if not isinstance(overlay, Mapping):
                continue
            if str(overlay.get("kind") or "").strip().lower() == "hook_title":
                text = overlay.get("text") or overlay.get("headline") or overlay.get("title")
                if _norm_text(text):
                    return _norm_text(text)
    words: list[str] = []
    for caption in captions or []:
        if not isinstance(caption, Mapping):
            continue
        for word in caption.get("words") or []:
            if isinstance(word, Mapping):
                text = _norm_text(word.get("w") or word.get("word"))
            else:
                text = _norm_text(word)
            if text:
                words.append(text)
            if len(words) >= 6:
                break
        if len(words) >= 6:
            break
    if not words and isinstance(transcript, Mapping):
        raw_words: list[Any] = []
        segments = transcript.get("segments")
        if isinstance(segments, Sequence) and not isinstance(segments, (str, bytes)):
            for segment in segments:
                if isinstance(segment, Mapping):
                    raw_words.extend(segment.get("words") or [])
        if not raw_words and isinstance(transcript.get("words"), Sequence):
            raw_words.extend(transcript.get("words") or [])
        for word in raw_words:
            if isinstance(word, Mapping):
                text = _norm_text(word.get("word") or word.get("w"))
            else:
                text = _norm_text(word)
            if text:
                words.append(text)
            if len(words) >= 6:
                break
    if words:
        phrase = " ".join(words[:6])
        if phrase.isupper():
            # Keep derived hooks title-case friendly; never force uppercase.
            phrase = " ".join(
                token[:1].upper() + token[1:].lower() if token.isupper() else token
                for token in phrase.split()
            )
        return phrase
    return "Watch This"


def _dedupe(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _ease_name(raw: Mapping[str, Any], tokens: Mapping[str, Any]) -> str:
    easing = tokens["motion"]["easing"]
    candidate = str(raw.get("ease") or raw.get("gsap_ease") or "outExpo").strip()
    if candidate in easing:
        return candidate
    mapped = _EASE_ALIASES.get(candidate.lower())
    if mapped in easing:
        return mapped
    return "outExpo"


def _cue_motion(raw_motion: Any, tokens: Mapping[str, Any]) -> dict[str, Any]:
    motion = raw_motion if isinstance(raw_motion, Mapping) else {}
    in_ms = _num(motion.get("in_ms"))
    stagger_ms = _num(motion.get("stagger_ms"))
    settle = _num(motion.get("settle_s"))
    defaults = tokens["motion"]
    return {
        "in_ms": int(in_ms) if in_ms and in_ms > 0 else int(defaults["base_ms"]),
        "stagger_ms": int(stagger_ms) if stagger_ms and stagger_ms > 0 else int(defaults["stagger_ms"]),
        "ease": _ease_name(motion, tokens),
        "settle_s": round(settle, 3) if settle is not None and settle >= 0 else float(defaults["settle_s"]),
    }


def _item_slot(template: str, slot: str) -> str:
    if template == "comparison_fullscreen":
        if slot.startswith("left"):
            return "left"
        if slot.startswith("right"):
            return "right"
    return slot


def _normalise_slots(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        return {}
    slots: dict[str, str] = {}
    for key, value in raw.items():
        text = _norm_text(value)
        if text:
            slots[str(key)] = text
    return slots


def _accepted_matte_ranges(document: Mapping[str, Any]) -> list[tuple[float, float]]:
    """Accepted, enabled matte windows available for behind-the-speaker layers."""
    windows: list[tuple[float, float]] = []
    ranges = document.get("matte_ranges")
    if not isinstance(ranges, Sequence) or isinstance(ranges, (str, bytes)):
        return windows
    for raw in ranges:
        if not isinstance(raw, Mapping):
            continue
        if not raw.get("enabled"):
            continue
        qc = raw.get("qc")
        if not isinstance(qc, Mapping) or not qc.get("accepted"):
            continue
        if not (raw.get("cutout_path") or raw.get("proxy_path") or raw.get("content_hash")):
            continue
        r_t0 = _num(raw.get("t0"))
        r_t1 = _num(raw.get("t1"))
        if r_t0 is None or r_t1 is None or r_t1 <= r_t0:
            continue
        windows.append((float(r_t0), float(r_t1)))
    return sorted(windows)


def _has_matte_for_window(windows: Sequence[tuple[float, float]], t0: float, t1: float) -> bool:
    span = max(0.0, t1 - t0)
    if span <= 0:
        return False
    for r_t0, r_t1 in windows:
        overlap = max(0.0, min(t1, r_t1) - max(t0, r_t0))
        if overlap >= max(0.18, span * 0.6):
            return True
    return False


def _is_faceless_document(document: Mapping[str, Any]) -> bool:
    """True when the edit is explicitly audio-led / faceless / B-roll only."""
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    blueprint = overrides.get("style_blueprint") if isinstance(overrides.get("style_blueprint"), Mapping) else {}
    for source in (meta, overrides, blueprint):
        value = source.get("faceless")
        if value is True:
            return True
        if isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "faceless"}:
            return True
    for key in ("content_type", "video_type", "source_kind", "format", "style_kind"):
        raw = overrides.get(key) or meta.get(key)
        text = str(raw or "").strip().lower()
        if text and any(marker in text for marker in FACELESS_MARKERS):
            return True
    brief = overrides.get("brief") or meta.get("brief")
    if isinstance(brief, str):
        text = brief.lower()
        if any(marker in text for marker in FACELESS_MARKERS):
            return True
    elif isinstance(brief, Mapping):
        for key in ("content_type", "video_type", "source_kind", "format", "style_kind", "prompt"):
            text = str(brief.get(key) or "").lower()
            if any(marker in text for marker in FACELESS_MARKERS):
                return True
        if brief.get("faceless") is True:
            return True
    return False


def _build_items(
    template: str,
    slots: Mapping[str, str],
    reveals: Sequence[Mapping[str, Any]],
    emphasis_ids: Sequence[str],
    t0: float,
    t1: float,
    stagger_s: float,
) -> list[dict[str, Any]]:
    if template in ITEMLESS_TEMPLATES:
        return []
    items: list[dict[str, Any]] = []
    if reveals:
        seen_slots: set[str] = set()
        for reveal in sorted(reveals, key=lambda r: (float(r["t"]), str(r["slot"]))):
            slot = str(reveal.get("slot") or "")
            mapped = _item_slot(template, slot)
            label = slots.get(slot)
            if not label:
                label = slots.get(mapped) or ""
            if not label and mapped in seen_slots:
                continue
            seen_slots.add(mapped)
            wid = str(reveal.get("word_id") or "")
            items.append(
                {
                    "slot": mapped,
                    "label": label,
                    "t": round(float(reveal["t"]), 3),
                    "emphasis": bool(wid and wid in emphasis_ids),
                }
            )
        return items
    if not slots:
        return items
    emphasis_set = set(emphasis_ids)
    index = 0
    seen_mapped: set[str] = set()
    for slot_name, label in slots.items():
        if slot_name.endswith("_label") and f"{slot_name[:-6]}_value" in slots:
            continue
        mapped = _item_slot(template, slot_name)
        if mapped in seen_mapped:
            continue
        seen_mapped.add(mapped)
        t = min(t1, t0 + max(0.0, index * stagger_s)) if t1 > t0 else t0
        items.append(
            {
                "slot": mapped,
                "label": label,
                "t": round(t, 3),
                "emphasis": mapped in {"value", "right"} or (mapped in emphasis_set),
            }
        )
        index += 1
    if items and template in {"list_reveal", "comparison_fullscreen"}:
        items[-1]["emphasis"] = True
    return items


def _cue_from_graphic(
    cue: Mapping[str, Any],
    *,
    duration: float,
    variant: str,
    tokens: Mapping[str, Any],
    word_times: Mapping[str, float],
    matte_ranges: Sequence[tuple[float, float]] = (),
) -> dict[str, Any] | None:
    spec_id = str(cue.get("spec_id") or cue.get("graphic") or "").strip()
    template = GFX_TEMPLATE_MAP.get(spec_id, "fullscreen_scene")
    if template not in TEMPLATE_IDS:
        template = "fullscreen_scene"
    t0 = _num(cue.get("t0"))
    t1 = _num(cue.get("t1"))
    if t0 is None or t1 is None or t1 <= t0:
        return None
    t0 = max(0.0, t0)
    if duration > 0:
        t1 = min(t1, duration)
        t0 = min(t0, max(0.0, duration - 0.05))
    if t1 <= t0:
        return None
    slots = _normalise_slots(cue.get("slots"))
    raw_reveals = cue.get("reveals")
    reveals: list[dict[str, Any]] = []
    if isinstance(raw_reveals, Sequence) and not isinstance(raw_reveals, (str, bytes)):
        for raw in raw_reveals:
            if not isinstance(raw, Mapping):
                continue
            slot = str(raw.get("slot") or "").strip()
            wid = str(raw.get("word_id") or raw.get("word") or "").strip()
            if not slot and not wid:
                continue
            reveal_t = _num(raw.get("t"))
            if reveal_t is None and wid in word_times:
                reveal_t = word_times[wid]
            if reveal_t is None:
                reveal_t = t0
            reveal_t = max(t0, min(float(reveal_t), t1))
            reveals.append({"slot": slot, "word_id": wid, "t": round(reveal_t, 3)})
    reveals.sort(key=lambda r: (r["t"], r["slot"], r["word_id"]))

    explicit_emphasis = cue.get("emphasis_word_ids")
    if isinstance(explicit_emphasis, Sequence) and not isinstance(explicit_emphasis, (str, bytes)) and explicit_emphasis:
        emphasis_ids = _dedupe([str(item) for item in explicit_emphasis if str(item)])
    else:
        word_ids = [str(r["word_id"]) for r in reveals if r.get("word_id")]
        if template == "big_number":
            emphasis_ids = _dedupe(word_ids)
        elif word_ids:
            emphasis_ids = [word_ids[-1]]
        else:
            emphasis_ids = []

    video_mode = TEMPLATE_VIDEO_MODES.get(template, "hidden")
    if template == "hook_flash" and t0 <= 0.5:
        video_mode = "hidden"
    if template == "behind_head":
        if _has_matte_for_window(matte_ranges, t0, t1):
            video_mode = "behind_head"
            placement = "behind_head"
            anchor = "behind_head"
        else:
            video_mode = "hidden"
            placement = "fullscreen"
            anchor = "fullscreen"
    elif video_mode == "hidden":
        placement = "fullscreen"
        anchor = "fullscreen"
    elif template == "progress_rail":
        placement = "overlay"
        anchor = "top_lane"
    elif template == "identity_plate":
        placement = "overlay"
        anchor = str(cue.get("anchor") or "bottom")
    elif template == "brand_sting":
        placement = "overlay"
        anchor = str(cue.get("anchor") or "top")
    elif template == "callout_annotation":
        placement = "overlay"
        anchor = str(cue.get("anchor") or "center")
    elif template == "list_reveal":
        placement = "overlay"
        anchor = str(cue.get("anchor") or "top")
    elif template == "hook_flash":
        placement = "overlay"
        anchor = str(cue.get("anchor") or "top")
    else:
        placement = "overlay"
        anchor = str(cue.get("anchor") or "center")

    motion = _cue_motion(cue.get("motion"), tokens)
    items = _build_items(
        template,
        slots,
        reveals,
        emphasis_ids,
        t0,
        t1,
        max(0.0, motion["stagger_ms"] / 1000.0),
    )
    sfx: list[dict[str, Any]] = [{"t": round(t0, 3), "id": "whoosh", "lufs": -18}]
    seen_sfx: set[tuple[float, str]] = {(round(t0, 3), "whoosh")}
    for reveal in reveals:
        rt = round(float(reveal["t"]), 3)
        key = (rt, "pop")
        if key not in seen_sfx:
            seen_sfx.add(key)
            sfx.append({"t": rt, "id": "pop", "lufs": -18})
    sfx.sort(key=lambda item: float(item["t"]))
    return {
        "id": "mc_0",
        "template": template,
        "variant": variant,
        "t0": round(t0, 3),
        "t1": round(t1, 3),
        "anchor": anchor,
        "placement": placement,
        "video_mode": video_mode,
        "slots": slots,
        "items": items,
        "reveals": reveals,
        "emphasis_word_ids": emphasis_ids,
        "accent": str(tokens["colors"]["accent"]),
        "motion": motion,
        "sfx": sfx,
        "reason": str(cue.get("reason") or "").strip()[:240],
    }


def _normalise_cue_windows(cues: list[dict[str, Any]], duration: float) -> list[dict[str, Any]]:
    ordered = sorted(cues, key=lambda c: (c["t0"], c["t1"], c["template"]))
    cleaned: list[dict[str, Any]] = []
    for cue in ordered:
        t0 = max(0.0, float(cue["t0"]))
        t1 = float(cue["t1"])
        if duration > 0:
            t0 = min(t0, max(0.0, duration - 0.05))
            t1 = min(t1, duration)
        t0 = round(t0, 3)
        t1 = round(t1, 3)
        if t1 <= t0:
            continue
        if cleaned and t0 < cleaned[-1]["t1"] + 0.02:
            prev = cleaned[-1]
            trimmed = round(t0 - 0.02, 3)
            if trimmed - prev["t0"] >= 0.25:
                prev["t1"] = trimmed
            else:
                shifted = round(prev["t1"] + 0.02, 3)
                if duration > 0 and shifted >= duration - 0.1:
                    continue
                cue["t0"] = shifted
                t0 = shifted
                if t1 <= t0 + 0.05:
                    continue
        cue["t0"] = t0
        cue["t1"] = t1
        cleaned.append(cue)
    return cleaned


def build_motion_cues(
    document: Mapping[str, Any],
    transcript: Mapping[str, Any] | None = None,
    captions: Sequence[Mapping[str, Any]] | None = None,
    beats: Sequence[Mapping[str, Any]] | None = None,
    hook_text: Any = None,
) -> list[dict[str, Any]]:
    """Map catalog graphics and the hook into deterministic motion cues."""
    doc = document if isinstance(document, Mapping) else {}
    meta = doc.get("meta") if isinstance(doc.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    duration = _duration_of(doc)
    _design_template, variant, tokens = _token_context(doc, style=doc.get("style"))
    caps = list(captions) if captions is not None else list(doc.get("captions") or [])
    word_times = _word_time_map(transcript, caps, duration)
    matte_ranges = _accepted_matte_ranges(doc)

    cues: list[dict[str, Any]] = []
    graphics = overrides.get("graphics")
    if isinstance(graphics, Sequence) and not isinstance(graphics, (str, bytes)):
        for cue in graphics:
            if not isinstance(cue, Mapping):
                continue
            built = _cue_from_graphic(
                cue,
                duration=duration,
                variant=variant,
                tokens=tokens,
                word_times=word_times,
                matte_ranges=matte_ranges,
            )
            if built is not None:
                cues.append(built)
    cues = _normalise_cue_windows(cues, duration)

    hook = _resolve_hook_text(hook_text, overrides, caps, duration, transcript)
    kicker = _norm_text(meta.get("niche") or overrides.get("niche") or "RELATIV")[:24] or "RELATIV"
    opening_t1: float | None = None
    if cues:
        first_t0 = min(float(cue["t0"]) for cue in cues)
        candidate = min(3.0, first_t0 - 0.12)
        if candidate >= 0.3:
            opening_t1 = candidate
        elif first_t0 > 0.12:
            opening_t1 = max(0.12, first_t0 - 0.02)
        else:
            opening_t1 = None
    else:
        opening_t1 = min(2.8, duration) if duration > 0 else 2.8
    if opening_t1 is not None and duration > 0:
        opening_t1 = min(opening_t1, duration)
    if opening_t1 is not None and opening_t1 > 0.1:
        opening_t1 = round(opening_t1, 3)
        if cues and opening_t1 > float(cues[0]["t0"]) - 0.01:
            opening_t1 = None
    if opening_t1 is not None and opening_t1 > 0.1:
        opening = {
            "id": "mc_0",
            "template": "hook_flash",
            "variant": variant,
            "t0": 0.0,
            "t1": opening_t1,
            "anchor": "fullscreen",
            "placement": "fullscreen",
            "video_mode": "hidden",
            "slots": {"kicker": kicker, "headline": hook},
            "items": [],
            "reveals": [],
            "emphasis_word_ids": [],
            "accent": str(tokens["colors"]["accent"]),
            "motion": _cue_motion({}, tokens),
            "sfx": [{"t": 0.0, "id": "hit", "lufs": -16}],
            "reason": "Opening hook: flash + 115→100 zoom + masked headline reveal.",
        }
        cues.insert(0, opening)
    cues.sort(key=lambda cue: (float(cue["t0"]), float(cue["t1"]), str(cue["template"])))

    # Retention guard: full-screen takeovers are pattern interrupts, never long
    # stretches that hide the speaker. Clamp hidden scenes to the retention
    # budget and keep a speaker-visible gap between consecutive takeovers.
    retention = tokens.get("retention") if isinstance(tokens.get("retention"), Mapping) else {}
    fullscreen_max = float(_num(retention.get("fullscreen_max_s")) or 2.8)
    opening_max = float(_num(retention.get("opening_max_s")) or 2.0)
    min_gap = float(_num(retention.get("fullscreen_min_gap_s")) or 2.5)
    hidden_cues = [c for c in cues if str(c.get("video_mode")) == "hidden"]
    for idx, cue in enumerate(hidden_cues):
        t0 = float(cue["t0"])
        t1 = float(cue["t1"])
        is_opening = t0 <= 0.05 and str(cue.get("template")) == "hook_flash"
        limit_s = opening_max if is_opening else fullscreen_max
        allowed_end = t0 + limit_s
        if idx + 1 < len(hidden_cues):
            next_t0 = float(hidden_cues[idx + 1]["t0"])
            if next_t0 - min_gap > t0 + 0.8:
                allowed_end = min(allowed_end, next_t0 - min_gap)
        new_t1 = round(min(t1, allowed_end), 3)
        if new_t1 < t0 + 0.5:
            new_t1 = round(min(t0 + 0.5, t1), 3)
        cue["t1"] = new_t1
        if isinstance(cue.get("reveals"), list):
            cue["reveals"] = [
                r for r in cue["reveals"]
                if not isinstance(r, Mapping) or float(r.get("t", 0.0)) <= new_t1 - 0.12
            ]
        if isinstance(cue.get("items"), list):
            cue["items"] = [
                item for item in cue["items"]
                if not isinstance(item, Mapping) or float(item.get("t", 0.0)) <= new_t1 - 0.12
            ]

    for index, cue in enumerate(cues):
        cue["id"] = f"mc_{index}"
    return cues


def _flatten_caption_words(
    source_captions: Sequence[Mapping[str, Any]] | None,
) -> tuple[list[dict[str, Any]], str | None]:
    raw_words: list[dict[str, Any]] = []
    style_name: str | None = None
    ordinal = 0
    for caption in source_captions or []:
        if not isinstance(caption, Mapping):
            continue
        if style_name is None:
            raw_style = caption.get("style")
            if raw_style and str(raw_style).strip():
                style_name = str(raw_style).strip()
        cap_t0 = _num(caption.get("t0")) or 0.0
        cap_t1 = _num(caption.get("t1"))
        words = caption.get("words")
        if not isinstance(words, Sequence) or isinstance(words, (str, bytes)):
            continue
        for word in words:
            if isinstance(word, Mapping):
                text = _norm_text(word.get("w") or word.get("word"))
                t0 = _num(word.get("t0", word.get("start")))
                t1 = _num(word.get("t1", word.get("end")))
            else:
                text = _norm_text(word)
                t0 = t1 = None
            if not text:
                continue
            if t0 is None:
                t0 = cap_t0
            if t1 is None:
                t1 = cap_t1 if cap_t1 is not None and cap_t1 > t0 else t0 + 0.2
            raw_words.append({"w": text, "t0": float(t0), "t1": float(t1), "_i": ordinal})
            ordinal += 1
    raw_words.sort(key=lambda w: (w["t0"], w["_i"]))
    return raw_words, style_name


def _sanitise_words(raw_words: list[dict[str, Any]], duration: float) -> list[dict[str, Any]]:
    if not raw_words:
        return []
    dur = duration if duration > 0 else max(w["t1"] for w in raw_words) + 0.5
    dur = max(0.05, dur)
    min_t0 = min(w["t0"] for w in raw_words)
    max_t1 = max(w["t1"] for w in raw_words)
    if max_t1 > dur or min_t0 < 0:
        start = max(0.0, min_t0)
        span_src = max(0.01, max_t1 - start)
        span_dst = max(0.01, dur - start)
        scale = span_dst / span_src if span_src > span_dst else 1.0
        for w in raw_words:
            w["t0"] = start + max(0.0, w["t0"] - start) * scale
            w["t1"] = start + max(0.0, w["t1"] - start) * scale
    words: list[dict[str, Any]] = []
    prev_end = 0.0
    last_limit = max(0.0, dur - 0.01)
    for raw in raw_words:
        wt0 = max(0.0, float(raw["t0"]))
        wt1 = max(wt0 + 0.01, float(raw["t1"]))
        wt0 = min(wt0, last_limit)
        if wt0 < prev_end:
            wt0 = prev_end
        if wt0 > last_limit:
            wt0 = last_limit
        wt1 = min(max(wt1, wt0 + 0.01), dur)
        if wt1 <= wt0:
            wt1 = min(dur, wt0 + 0.01)
        if wt1 <= wt0:
            wt0 = max(0.0, round(wt1 - 0.01, 3))
        wt0 = round(wt0, 3)
        wt1 = round(wt1, 3)
        if wt1 <= wt0:
            wt1 = round(min(dur, wt0 + 0.01), 3)
        words.append({"w": raw["w"], "t0": wt0, "t1": wt1})
        prev_end = wt1
    return words


def _emphasis_index(words: Sequence[Mapping[str, Any]]) -> list[int]:
    best_idx = 0
    best_score = (-1, -1)
    for index, word in enumerate(words):
        cleaned = re.sub(r"[^A-Za-z0-9%$₹€£]", "", str(word.get("w") or ""))
        content = 1 if cleaned and cleaned.lower() not in _STOPWORDS else 0
        score = (content, len(cleaned))
        if score > best_score:
            best_score = score
            best_idx = index
    return [best_idx]


def _group_words(words: list[dict[str, Any]], max_words: int = MAX_CAPTION_WORDS) -> list[list[dict[str, Any]]]:
    if not words:
        return []
    cap = max(2, min(int(max_words), 4))
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for word in words:
        if current:
            last = current[-1]
            gap = float(word["t0"]) - float(last["t1"])
            sentence = bool(re.search(r"[.!?…:;]$", str(last["w"])))
            if len(current) >= cap:
                groups.append(current)
                current = []
            elif len(current) == cap - 1 and (sentence or gap >= 0.22):
                groups.append(current)
                current = []
            elif len(current) == cap - 2 and cap >= 4 and (sentence or gap >= 0.32):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    if len(groups) > 1:
        if len(groups[-1]) == 1:
            if len(groups[-2]) < cap:
                groups[-2].extend(groups.pop())
            else:
                groups[-1].insert(0, groups[-2].pop())
        if len(groups[0]) == 1:
            if len(groups[1]) < cap:
                groups[1].insert(0, groups.pop(0))
            else:
                groups[0].append(groups[1].pop(0))
    changed = True
    while changed and len(groups) > 1:
        changed = False
        for index in range(len(groups) - 1):
            if float(groups[index + 1][0]["t0"]) - float(groups[index][0]["t0"]) < MIN_CAPTION_DISPLAY_S + CAPTION_GAP_S:
                if len(groups[index]) + len(groups[index + 1]) <= cap:
                    groups[index].extend(groups.pop(index + 1))
                elif len(groups[index]) < cap and len(groups[index + 1]) > 1:
                    groups[index].append(groups[index + 1].pop(0))
                elif len(groups[index]) > 1 and len(groups[index + 1]) < cap:
                    groups[index + 1].insert(0, groups[index].pop())
                else:
                    groups[index].extend(groups.pop(index + 1))
                changed = True
                break
    return groups


def _regroup_captions(
    source_captions: Sequence[Mapping[str, Any]] | None,
    duration: float,
    style: str,
    tokens: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw_words, style_name = _flatten_caption_words(source_captions)
    if not raw_words:
        return []
    words = _sanitise_words(raw_words, duration)
    if not words:
        return []
    dur = duration if duration > 0 else max(float(w["t1"]) for w in words) + 0.5
    caption_tokens = tokens.get("caption") if isinstance(tokens.get("caption"), Mapping) else {}
    layout_tokens = tokens.get("layout") if isinstance(tokens.get("layout"), Mapping) else {}
    max_words = int(_num(caption_tokens.get("max_words")) or MAX_CAPTION_WORDS)
    y_pct = float(
        _num(caption_tokens.get("y_pct"))
        or _num(layout_tokens.get("caption_center_y_pct"))
        or CAPTION_Y_PCT
    )
    groups = _group_words(words, max_words=max_words)
    if not groups:
        return []
    resolved_style = style_name or (style if style and style != "auto" else "p3")
    captions: list[dict[str, Any]] = []
    # Regrouping changes caption indices. Carry explicit placement by time.
    placements = iter(c for c in source_captions or [] if isinstance(c, Mapping)
                      and _num(c.get("y_pct")) is not None)
    placement = next(placements, None)
    for index, group in enumerate(groups):
        t0 = float(group[0]["t0"])
        while placement is not None and float(placement["t1"]) <= t0:
            placement = next(placements, None)
        group_y = (float(placement["y_pct"]) if placement is not None
                   and float(placement["t0"]) <= t0 else y_pct)
        last_end = max(float(w["t1"]) for w in group)
        min_end = round(t0 + MIN_CAPTION_DISPLAY_S, 3)
        if index + 1 < len(groups):
            next_t0 = float(groups[index + 1][0]["t0"])
            continuous_end = round(next_t0 - CAPTION_GAP_S, 3)
            t1 = continuous_end if continuous_end >= min_end else min(max(last_end, min_end), dur)
            if t1 > next_t0 - CAPTION_GAP_S + 1e-9:
                t1 = max(round(next_t0 - CAPTION_GAP_S, 3), round(t0 + MIN_CAPTION_DISPLAY_S, 3))
        else:
            t1 = min(dur, max(last_end, min_end))
            if t1 - t0 < MIN_CAPTION_DISPLAY_S:
                t0 = max(0.0, round(t1 - MIN_CAPTION_DISPLAY_S, 3))
        if int(round((t1 - t0) * 1000)) < int(round(MIN_CAPTION_DISPLAY_S * 1000)):
            t1 = round(t0 + MIN_CAPTION_DISPLAY_S, 3)
            if dur > 0:
                t1 = min(t1, dur)
                if t1 - t0 < MIN_CAPTION_DISPLAY_S:
                    t0 = max(0.0, round(t1 - MIN_CAPTION_DISPLAY_S, 3))
        t0_r = round(max(0.0, t0), 3)
        t1_r = round(max(t0_r + 0.01, min(t1, dur if dur > 0 else t1)), 3)
        if int(round((t1_r - t0_r) * 1000)) < int(round(MIN_CAPTION_DISPLAY_S * 1000)):
            t1_r = round(t0_r + MIN_CAPTION_DISPLAY_S, 3)
            if dur > 0 and t1_r > dur:
                t1_r = round(dur, 3)
                t0_r = round(max(0.0, t1_r - MIN_CAPTION_DISPLAY_S), 3)
        caption_words = [
            {"w": str(w["w"]), "t0": round(max(t0_r, float(w["t0"])), 3), "t1": round(min(t1_r, max(float(w["t1"]), t0_r + 0.01)), 3)}
            for w in group
        ]
        for idx, word in enumerate(caption_words):
            if word["t1"] <= word["t0"]:
                word["t1"] = round(word["t0"] + 0.01, 3)
            if idx > 0 and word["t0"] < caption_words[idx - 1]["t1"]:
                word["t0"] = caption_words[idx - 1]["t1"]
                if word["t1"] <= word["t0"]:
                    word["t1"] = round(word["t0"] + 0.01, 3)
        captions.append(
            {
                "t0": t0_r,
                "t1": t1_r,
                "words": caption_words,
                "emphasis": _emphasis_index(caption_words),
                "anim": "swipe_up",
                "style": resolved_style,
                "y_pct": group_y,
            }
        )
    return captions


def _apply_punch_cadence(
    document: Mapping[str, Any],
    captions: Sequence[Mapping[str, Any]],
    beats: Sequence[Mapping[str, Any]] | None,
    duration: float,
    tokens: Mapping[str, Any],
    variant: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    existing_fx = [
        copy.deepcopy(dict(item))
        for item in (document.get("fx") or [])
        if isinstance(item, Mapping)
    ]
    existing_sfx = [
        copy.deepcopy(dict(item))
        for item in (document.get("sfx") or [])
        if isinstance(item, Mapping)
    ]
    existing_punch_times: list[float] = []
    fx_intervals: list[tuple[float, float]] = []
    for effect in existing_fx:
        t = _num(effect.get("t"))
        dur = _num(effect.get("dur"))
        if t is None:
            continue
        if str(effect.get("type")) == "punch_zoom":
            existing_punch_times.append(t)
        if dur is not None and dur > 0:
            fx_intervals.append((t, t + dur))
    existing_punch_times.sort()

    starts: set[float] = set()
    for caption in captions or []:
        if isinstance(caption, Mapping):
            t = _num(caption.get("t0"))
            if t is not None and t > 0:
                starts.add(round(t, 3))
    for beat in beats or []:
        if isinstance(beat, Mapping):
            t = _num(beat.get("t0"))
            if t is not None and t > 0:
                starts.add(round(t, 3))
    starts_sorted = sorted(starts)

    all_punch_times = list(existing_punch_times)
    new_punches: list[float] = []

    def valid(t: float) -> bool:
        if duration > 0 and (t < 1.0 or t > duration - 0.45):
            return False
        if any(abs(t - p) < 2.2 - 1e-9 for p in all_punch_times):
            return False
        end = t + 0.30
        for start, stop in fx_intervals:
            if t < stop + 0.01 and start < end + 0.01:
                return False
        return True

    def add(t: float) -> None:
        rounded = round(t, 3)
        new_punches.append(rounded)
        all_punch_times.append(rounded)
        fx_intervals.append((rounded, rounded + 0.30))

    if duration >= 2.0:
        last_punch: float | None = None
        early_existing = [p for p in existing_punch_times if 1.2 <= p <= 3.6]
        if early_existing:
            last_punch = min(early_existing, key=lambda p: abs(p - 2.2))
        if last_punch is None:
            if starts_sorted:
                candidates = [s for s in starts_sorted if 1.4 <= s <= 3.2 and valid(s)]
                if not candidates:
                    candidates = [s for s in starts_sorted if 1.2 <= s <= 4.0 and valid(s)]
                if candidates:
                    chosen = min(candidates, key=lambda s: (abs(s - 2.2), s))
                    add(chosen)
                    last_punch = chosen
            else:
                if valid(2.2):
                    add(2.2)
                    last_punch = 2.2
        iterations = 0
        while (
            last_punch is not None
            and last_punch + 3.5 <= duration - 0.45
            and iterations < 200
        ):
            iterations += 1
            window_low = round(last_punch + 3.5, 3)
            window_high = round(last_punch + 4.5, 3)
            target = last_punch + 4.0
            if starts_sorted:
                options = [
                    s
                    for s in starts_sorted
                    if window_low - 1e-9 <= s <= window_high + 1e-9
                    and s <= duration - 0.45
                    and valid(s)
                ]
                if options:
                    chosen = min(options, key=lambda s: (abs(s - target), s))
                    add(chosen)
                    last_punch = chosen
                    continue
                existing_in_window = [
                    p for p in existing_punch_times if window_low - 1e-9 <= p <= window_high + 1e-9
                ]
                if existing_in_window:
                    last_punch = min(existing_in_window, key=lambda p: abs(p - target))
                    continue
                existing_between = [
                    p
                    for p in existing_punch_times
                    if last_punch + 2.2 - 1e-9 <= p <= window_high + 1e-9
                ]
                if existing_between:
                    last_punch = min(existing_between, key=lambda p: abs(p - target))
                    continue
                break
            else:
                candidate = round(last_punch + 4.0, 3)
                if valid(candidate):
                    add(candidate)
                    last_punch = candidate
                    continue
                break

    new_fx: list[dict[str, Any]] = list(existing_fx)
    combined_sfx: list[dict[str, Any]] = list(existing_sfx)
    existing_whoosh_times = [
        _num(item.get("t"))
        for item in combined_sfx
        if str(item.get("id")) == "whoosh"
    ]
    for index, punch_t in enumerate(new_punches):
        if variant == "calm":
            intensity = round(0.24 + 0.02 * (index % 3), 2)
        else:
            intensity = round(0.26 + 0.02 * (index % 4), 2)
        new_fx.append(
            {
                "t": round(punch_t, 3),
                "type": "punch_zoom",
                "intensity": intensity,
                "dur": 0.30,
                "seed": 0,
            }
        )
        duplicate = any(
            wt is not None and abs(wt - punch_t) < 0.02 for wt in existing_whoosh_times
        )
        if not duplicate:
            combined_sfx.append({"t": round(punch_t, 3), "id": "whoosh", "lufs": -22})
            existing_whoosh_times.append(round(punch_t, 3))
    new_fx.sort(key=lambda item: float(item.get("t", 0.0)))
    combined_sfx.sort(key=lambda item: float(item.get("t", 0.0)))
    return new_fx, combined_sfx


def apply_motion_design(
    document: Mapping[str, Any],
    *,
    transcript: Mapping[str, Any] | None = None,
    captions: Sequence[Mapping[str, Any]] | None = None,
    beats: Sequence[Mapping[str, Any]] | None = None,
    style: str = "p3",
    hook_text: Any = None,
) -> dict[str, Any]:
    """Return a new document with design tokens, cues, captions and fx applied."""
    doc = copy.deepcopy(dict(document))
    meta = dict(doc.get("meta") or {}) if isinstance(doc.get("meta"), Mapping) else {}
    overrides = dict(meta.get("style_overrides") or {}) if isinstance(meta.get("style_overrides"), Mapping) else {}
    duration = _duration_of(doc)
    style_val = str(style or doc.get("style") or "p3")
    if style_val == "auto":
        style_val = "p3"
    work = {**doc, "meta": {**meta, "style_overrides": overrides}}
    design_template, variant, tokens = _token_context(work, style=style_val)

    source_captions = captions if captions is not None else doc.get("captions") or []
    new_captions = _regroup_captions(source_captions, duration, style_val, tokens)
    if new_captions:
        doc["captions"] = new_captions
    effective_captions = new_captions if new_captions else list(source_captions)
    beat_list = list(beats) if beats is not None else list(overrides.get("story_beats") or meta.get("story_beats") or [])

    work = {**doc, "meta": {**meta, "style_overrides": overrides}}
    work["captions"] = doc.get("captions") or []
    cues = build_motion_cues(
        work,
        transcript=transcript,
        captions=effective_captions,
        beats=beat_list,
        hook_text=hook_text,
    )
    new_fx, new_sfx = _apply_punch_cadence(
        doc,
        effective_captions,
        beat_list,
        duration,
        tokens,
        variant,
    )
    doc["fx"] = new_fx
    doc["sfx"] = new_sfx

    faceless = _is_faceless_document(doc)
    canvas_raw = str(overrides.get("canvas") or meta.get("canvas") or "").strip().lower()
    if canvas_raw not in {"paper", "video", "broll"}:
        canvas_raw = "paper" if faceless else "video"
    if canvas_raw == "paper":
        faceless = True
    fonts = tokens["fonts"]
    caption_snapshot = copy.deepcopy(tokens["caption"])
    caption_snapshot.update(
        {
            "font": fonts["display"],
            "font_file": fonts["display_file"],
            "text_font": fonts["text"],
            "text_font_file": fonts["text_file"],
            "numeric_font": fonts.get("numeric", fonts["display"]),
            "numeric_font_file": fonts.get("numeric_file", fonts["display_file"]),
        }
    )
    overrides["motion_design"] = {
        "version": DESIGN_SYSTEM_VERSION,
        "visual_addon": VISUAL_ADDON_VERSION,
        "template": design_template,
        "variant": variant,
        "faceless": faceless,
        "canvas": canvas_raw,
        "tokens": copy.deepcopy(tokens),
        "grade": copy.deepcopy(tokens["grade"]),
        "opening": copy.deepcopy(tokens["opening"]),
        "caption": caption_snapshot,
        "audio": copy.deepcopy(tokens["audio"]),
        "retention": copy.deepcopy(tokens.get("retention") or {}),
    }
    overrides["motion_cues"] = cues
    overrides["grade"] = copy.deepcopy(tokens["grade"])
    meta["style_overrides"] = overrides
    doc["meta"] = meta
    return doc


__all__ = [
    "DESIGN_SYSTEM_VERSION",
    "DESIGN_TEMPLATE_IDS",
    "GFX_TEMPLATE_MAP",
    "TEMPLATE_IDS",
    "TEMPLATE_VIDEO_MODES",
    "apply_motion_design",
    "build_motion_cues",
    "design_skill_digest",
    "design_tokens",
    "select_design_template",
]
