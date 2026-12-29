"""Pure-2D viral story engine for RelatiV Faceless (zero 3D / WebGL engine).

Active styles:
- ``noir_thriller``: @saveo.house-inspired 2nd-person cold open, real-world rule,
  tight escalations, twist, and optional A-vs-B cliffhanger choice card.
- ``cutaway_explainer``: Zack D. Films-inspired stylized 2D cutaway stills with
  cause-and-effect narration and pointer callouts.
- ``editorial_collage``: warm paper-cutout stills + stat/quote callouts for
  business, money, policy, and history breakdowns.
- ``xperiment_diary``: raw high-contrast dark-grain hostel founder diary beats
  with harsh flash monochrome grit and a single amber LED accent.

Each generated plan locks 6-7 keyframes and reuses every frame as both a wide
shot and a punch-in crop beat (12-14 beats total) for half the image cost.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Callable, Mapping

from ...services.entitlements import (
    FACELESS_BUDGET_STORY_CREDITS,
    FACELESS_FRAME_REDRAW_KLEIN_CREDITS,
    FACELESS_FRAME_REDRAW_SCHNELL_CREDITS,
    FACELESS_SCRIPT_ONLY_CREDITS,
    FACELESS_STANDARD_STORY_CREDITS,
)
from ...services.faceless_voice import normalize_language
from .images import ALLOWED_IMAGE_MODELS, BUDGET_IMAGE_MODEL, DEFAULT_IMAGE_MODEL
from .scripts.check import check_script_anti_slop

logger = logging.getLogger(__name__)

# Verified unit rates (USD).
DEEPSEEK_MODEL_ID = "deepseek-v4.1-flash-1214"
DEEPSEEK_INPUT_USD_PER_M = 0.07
DEEPSEEK_OUTPUT_USD_PER_M = 0.49
ESTIMATED_INPUT_TOKENS = 2800
ESTIMATED_OUTPUT_TOKENS = 2650
PAID_TTS_USD_PER_STORY = 0.015
BROWSER_RENDER_USD = 0.0

_MIN_SCRIPT_WORDS = 60
_MAX_SCRIPT_WORDS = 210
_ALLOWED_MOTIONS = {"push_in", "pull_out", "pan_left", "pan_right", "drift_up", "punch_in"}
_ALLOWED_FOCUS = {"center", "top", "bottom", "left", "right"}
_ALLOWED_OVERLAY_KINDS = {"stamp", "stat", "pointer", "quote"}
_ALLOWED_SFX = {"whoosh", "hit", "paper", "tick", "shutter", "click", "rise", "pop"}
_ALLOWED_ENDINGS = {"cliffhanger_ab", "standalone_twist"}
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_SOFT_SLOP_PHRASES = (
    "follow for more",
    "like and subscribe",
    "hit the subscribe",
    "drop a follow",
    "let that sink in",
    "in conclusion",
)

STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "noir_thriller": {
        "id": "noir_thriller",
        "label": "Noir Thriller",
        "legacy_mode": "parallax_story",
        "inspired_by": "@saveo.house",
        "description": "2nd-person cold open, real-world rule, sharp escalations, twist, and optional A-vs-B cliffhanger.",
        "palette": {
            "bg": "#111318",
            "secondary": "#1D2430",
            "accent": "#E6392F",
            "highlight": "#F4B942",
            "text": "#F5EFE6",
        },
        "art_direction": "Gritty illustrated 2D neo-noir comic still, crisp ink contours, layered rain/fog depth, high-contrast chiaroscuro",
        "lighting": "Hard sodium-vapor amber key light against midnight-blue rim shadow, readable darks never crushed flat black",
        "character_anchor": "Consistent silhouette wardrobe across every frame, sharp eyes, weathered coat or uniform matching the premise",
        "lens": "35mm cinematic vertical framing, foreground occluder edge for depth, clean upper-third headroom for stamps",
        "negative_rules": "no 3D glossy CGI, no cartoon mascot grins, no text bubbles, no blurry anatomy, no neon cyber clutter",
        "default_overlay": "stamp",
        "default_sfx": ["hit", "tick", "rise", "shutter"],
    },
    "cutaway_explainer": {
        "id": "cutaway_explainer",
        "label": "Cutaway Explainer",
        "legacy_mode": "3d_explainer",
        "inspired_by": "Zack D. Films (2D cutaway stills)",
        "description": "Stylized 2D cross-section stills showing hidden cause-and-effect mechanics with crisp pointer callouts.",
        "palette": {
            "bg": "#0D1321",
            "secondary": "#1D2D44",
            "accent": "#38BDF8",
            "highlight": "#F59E0B",
            "text": "#F8FAFC",
        },
        "art_direction": "Clean stylized 2D scientific cutaway illustration, smooth matte shading, sliced cross-section layers, crisp diagram clarity",
        "lighting": "Bright studio overhead key light with subtle cool rim separation and warm amber highlight on the active failure point",
        "character_anchor": "Consistent neutral anatomical or mechanical diagram proportions across frames",
        "lens": "Orthographic-feeling macro cutaway framing, centered focal mechanism with open margin for pointer callouts",
        "negative_rules": "no cluttered backgrounds, no illegible tiny text labels, no blood/gore shock imagery, no messy sketch lines",
        "default_overlay": "pointer",
        "default_sfx": ["click", "pop", "whoosh", "hit"],
    },
    "editorial_collage": {
        "id": "editorial_collage",
        "label": "Editorial Collage",
        "legacy_mode": "editorial_collage",
        "inspired_by": "Vox / editorial paper breakdown",
        "description": "Warm tactile paper-cutout stills paired with stat badges, highlighter accents, and grounded quote cards.",
        "palette": {
            "bg": "#FAF8F3",
            "secondary": "#141519",
            "accent": "#2546D8",
            "highlight": "#FFF200",
            "text": "#141519",
        },
        "art_direction": "Warm off-white editorial paper-collage illustration, torn newsprint textures, flat archival cutouts, bold ink highlights",
        "lighting": "Even diffused tabletop editorial daylight with crisp soft paper drop shadows",
        "character_anchor": "Consistent editorial cutout scale, halftone print texture, unified cobalt/yellow/ink palette",
        "lens": "Flat-lay vertical magazine layout, clean negative space around hero prop for stat and quote callouts",
        "negative_rules": "no glossy 3D renders, no dark neon glow, no watermarks, no illegible paragraphs inside the artwork",
        "default_overlay": "stat",
        "default_sfx": ["paper", "click", "tick", "pop"],
    },
    "xperiment_diary": {
        "id": "xperiment_diary",
        "label": "XPERIMENT · Hostel Diary",
        "legacy_mode": "parallax_story",
        "inspired_by": "XPERIMENT / raw dark-grain hostel founder diary",
        "description": "Raw high-contrast monochrome flash grain, late-night hostel room dispatch, and 1st-person founder diary beats.",
        "palette": {
            "bg": "#0E0F12",
            "secondary": "#1D2028",
            "accent": "#E8A849",
            "highlight": "#F2EFE9",
            "text": "#F2EFE9",
        },
        "art_direction": "Raw high-contrast 2D dark-grain flash illustration, stark xerox monochrome shadows, harsh clipped highlights, late-night hostel desk/hallway documentary grit, single amber LED accent",
        "lighting": "Harsh direct on-camera flash cutting through midnight hostel darkness with a single warm amber desk-lamp edge",
        "character_anchor": "Consistent 1st-person nocturnal builder aesthetic, oversized dark hoodie silhouette, glowing laptop screen reflections, raw concrete walls",
        "lens": "28mm handheld raw vertical documentary framing, off-center candid tilt, negative dark headroom for stark timestamp stamps",
        "negative_rules": "no glossy 3D CGI, no polished corporate stock smiles, no bright pastel backgrounds, no text bubbles, no watermarks",
        "default_overlay": "stamp",
        "default_sfx": ["shutter", "hit", "tick", "rise"],
    },
}

LEGACY_MODE_MAP: dict[str, str] = {
    "3d_explainer": "cutaway_explainer",
    "roblox_story": "noir_thriller",
    "parallax_story": "noir_thriller",
    "map_explainer": "editorial_collage",
    "xperiment": "xperiment_diary",
    "hostel_diary": "xperiment_diary",
}


def normalize_style(mode: str | None) -> str:
    """Map legacy or active mode ids to one of the active pure-2D story styles."""
    raw = (mode or "").strip().lower()
    if raw in STYLE_PRESETS:
        return raw
    if raw in LEGACY_MODE_MAP:
        return LEGACY_MODE_MAP[raw]
    return "noir_thriller"


def estimate_story_cost(
    image_model: str = DEFAULT_IMAGE_MODEL,
    keyframe_count: int = 6,
    *,
    paid_tts: bool = False,
    redraws: int = 0,
) -> dict[str, Any]:
    """Estimate USD unit cost and credit charge for one pure-2D Faceless story."""
    raw_model = (image_model or "none").strip().lower()
    frames = max(0, int(keyframe_count))
    extra_redraws = max(0, int(redraws))

    llm_usd = round(
        (ESTIMATED_INPUT_TOKENS / 1_000_000.0) * DEEPSEEK_INPUT_USD_PER_M
        + (ESTIMATED_OUTPUT_TOKENS / 1_000_000.0) * DEEPSEEK_OUTPUT_USD_PER_M,
        4,
    )
    tts_usd = round(PAID_TTS_USD_PER_STORY if paid_tts else 0.0, 4)
    render_usd = BROWSER_RENDER_USD

    if raw_model in {"", "none", "byo"}:
        resolved_model = "none"
        image_tier = "byo"
        images_usd = 0.0
        credits = FACELESS_SCRIPT_ONLY_CREDITS
    elif raw_model == BUDGET_IMAGE_MODEL:
        resolved_model = BUDGET_IMAGE_MODEL
        image_tier = "budget"
        unit = float(ALLOWED_IMAGE_MODELS[BUDGET_IMAGE_MODEL]["cost_per_image_usd"])
        images_usd = round((frames + extra_redraws) * unit, 4)
        credits = FACELESS_BUDGET_STORY_CREDITS + extra_redraws * FACELESS_FRAME_REDRAW_SCHNELL_CREDITS
    elif raw_model in ALLOWED_IMAGE_MODELS:
        resolved_model = raw_model
        image_tier = "standard"
        unit = float(ALLOWED_IMAGE_MODELS[raw_model]["cost_per_image_usd"])
        images_usd = round((frames + extra_redraws) * unit, 4)
        credits = FACELESS_STANDARD_STORY_CREDITS + extra_redraws * FACELESS_FRAME_REDRAW_KLEIN_CREDITS
    else:
        raise ValueError(f"Unsupported image model for cost estimate: {image_model!r}")

    total_usd = round(llm_usd + images_usd + tts_usd + render_usd, 4)
    return {
        "llm_usd": llm_usd,
        "images_usd": images_usd,
        "tts_usd": tts_usd,
        "render_usd": render_usd,
        "total_usd": total_usd,
        "credits": int(credits),
        "image_tier": image_tier,
        "image_model": resolved_model,
    }


def _env_offline() -> bool:
    return os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}


def _script_anti_slop_issues(script: str, *, enforce_length: bool = True) -> list[str]:
    issues: list[str] = []
    text = " ".join((script or "").split()).strip()
    try:
        check_script_anti_slop(text)
    except ValueError as exc:
        issues.append(str(exc))

    lower = text.lower()
    for phrase in _SOFT_SLOP_PHRASES:
        if phrase in lower:
            issues.append(f"cliche ending/filler phrase: {phrase!r}")

    if enforce_length and text:
        word_count = len(text.split())
        if word_count < _MIN_SCRIPT_WORDS:
            issues.append(f"script too short ({word_count} words; target {_MIN_SCRIPT_WORDS}-{_MAX_SCRIPT_WORDS})")
        elif word_count > _MAX_SCRIPT_WORDS:
            issues.append(f"script too long ({word_count} words; target {_MIN_SCRIPT_WORDS}-{_MAX_SCRIPT_WORDS})")
    return issues


def _default_visual_bible(style: str) -> dict[str, Any]:
    preset = STYLE_PRESETS[style]
    return {
        "style_name": preset["label"],
        "art_direction": preset["art_direction"],
        "palette": dict(preset["palette"]),
        "lighting": preset["lighting"],
        "character_anchor": preset["character_anchor"],
        "lens": preset["lens"],
        "negative_rules": preset["negative_rules"],
    }


def _split_into_segments(script: str, target_segments: int) -> list[str]:
    """Split narration into target_segments contiguous spoken chunks preserving order."""
    words = [w for w in script.split() if w.strip()]
    if not words:
        return [""] * target_segments
    count = max(1, min(target_segments, len(words)))
    out: list[str] = []
    base, rem = divmod(len(words), count)
    cursor = 0
    for idx in range(count):
        size = base + (1 if idx < rem else 0)
        out.append(" ".join(words[cursor : cursor + size]))
        cursor += size
    while len(out) < target_segments:
        out.append(out[-1])
    return out


def _build_keyframes_and_beats(
    *,
    topic: str,
    script: str,
    style: str,
    keyframe_count: int,
    ending_type: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str] | None]:
    preset = STYLE_PRESETS[style]
    clean_topic = " ".join((topic or "the locked-room anomaly").split())[:100]
    k_count = max(4, min(7, int(keyframe_count)))
    beat_count = k_count * 2
    segments = _split_into_segments(script, beat_count)

    mood_cycle = (
        ["cold open tension", "rule reveal", "first crack", "cornered", "twist flash", "knife-edge choice", "aftershock"]
        if style == "noir_thriller"
        else ["hook mechanism", "hidden layer", "pressure build", "failure point", "domino reaction", "proof frame", "takeaway"]
        if style == "cutaway_explainer"
        else ["3am hostel dispatch", "desk lamp grind", "broken build wall", "cold hallway pace", "amber breakthrough", "shipped or busted", "daybreak log"]
        if style == "xperiment_diary"
        else ["front-page hook", "archival clue", "number spike", "system bottleneck", "reversal", "verdict", "aftermath"]
    )
    focus_cycle = ["center", "top", "left", "right", "bottom", "center", "top"]
    wide_motions = ["push_in", "pan_right", "drift_up", "pan_left", "pull_out", "push_in", "pull_out"]
    punch_motions = ["punch_in", "push_in", "punch_in", "pan_left", "punch_in", "drift_up", "punch_in"]
    sfx_cycle = preset["default_sfx"]

    keyframes: list[dict[str, Any]] = []
    beats: list[dict[str, Any]] = []
    for i in range(k_count):
        fid = f"k{i + 1}"
        wide_text = segments[i * 2]
        punch_text = segments[i * 2 + 1]
        mood = mood_cycle[i % len(mood_cycle)]
        focus = focus_cycle[i % len(focus_cycle)]

        if style == "noir_thriller":
            prompt = (
                f"Beat {i + 1} of {clean_topic}: {wide_text}. "
                f"Mood: {mood}. Illustrated neo-noir keyframe with crisp silhouette, atmospheric rain/shadow depth, single focal prop."
            )
        elif style == "cutaway_explainer":
            prompt = (
                f"Cross-section cutaway diagram of {clean_topic}: {wide_text}. "
                f"Mood: {mood}. Sliced open 2D mechanical/physical layers showing cause and effect clearly with clean empty margins."
            )
        elif style == "xperiment_diary":
            prompt = (
                f"1st-person late-night hostel founder diary frame about {clean_topic}: {wide_text}. "
                f"Mood: {mood}. Raw dark-grain monochrome flash illustration, concrete dorm desk and glowing laptop screen, harsh shadows, single amber LED accent."
            )
        else:
            prompt = (
                f"Editorial paper-collage scene about {clean_topic}: {wide_text}. "
                f"Mood: {mood}. Warm tactile newsprint cutout composition, halftone details, single clear visual metaphor."
            )

        keyframes.append({
            "id": fid,
            "label": f"Scene {i + 1}",
            "prompt": prompt[:500],
            "subject": wide_text[:80] or clean_topic,
            "mood": mood,
            "default_focus": focus,
        })

        # Wide beat
        beats.append({
            "id": f"b{i * 2 + 1}",
            "frame_id": fid,
            "text": wide_text,
            "camera": wide_motions[i % len(wide_motions)],
            "is_punch_in": False,
            "focus": focus,
            "crop": {"x": 0.5, "y": 0.5, "scale": 1.0},
            "sfx": sfx_cycle[(i * 2) % len(sfx_cycle)],
        })

        # Punch-in crop beat reusing the exact same keyframe
        crop_x = 0.38 if i % 3 == 0 else (0.62 if i % 3 == 1 else 0.5)
        crop_y = 0.36 if i % 2 == 0 else 0.48
        overlay_kind = preset["default_overlay"]
        nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", punch_text)
        overlay_label = (
            nums[0]
            if nums
            else (
                "RULE"
                if style == "noir_thriller"
                else (
                    "KEY"
                    if style == "cutaway_explainer"
                    else ("LOG" if style == "xperiment_diary" else "FACT")
                )
            )
        )
        overlay: dict[str, Any] = {
            "kind": overlay_kind,
            "label": overlay_label[:24],
            "detail": punch_text[:64],
        }
        if overlay_kind == "pointer":
            overlay["target_x"] = round(crop_x, 2)
            overlay["target_y"] = round(crop_y, 2)

        beats.append({
            "id": f"b{i * 2 + 2}",
            "frame_id": fid,
            "text": punch_text,
            "camera": punch_motions[i % len(punch_motions)],
            "is_punch_in": True,
            "focus": focus,
            "crop": {"x": crop_x, "y": crop_y, "scale": 1.42},
            "overlay": overlay,
            "sfx": sfx_cycle[(i * 2 + 1) % len(sfx_cycle)],
        })

    choice_card: dict[str, str] | None = None
    if ending_type == "cliffhanger_ab":
        if style == "xperiment_diary":
            choice_card = {
                "prompt": f"3:42 AM call on {clean_topic[:44]}?",
                "option_a": "Ship the raw build tonight",
                "option_b": "Rip it down & rewrite",
                "cta": "Comment A or B for Day 2",
            }
        else:
            choice_card = {
                "prompt": f"Your move on {clean_topic[:48]}?",
                "option_a": "Play it safe & report it",
                "option_b": "Push the loophole wider",
                "cta": "Comment A or B for Part 2",
            }
    return keyframes, beats, choice_card


def _fallback_script(
    topic: str,
    *,
    style: str,
    ending_type: str,
    part_number: int,
    previous_choice: str,
) -> tuple[str, str, str, str]:
    clean_topic = " ".join((topic or "a midnight ledger anomaly").split()).strip().rstrip(".")
    part_tag = f"Part {part_number}: " if part_number > 1 else ""
    choice_lead = f"You picked {previous_choice.strip()}, so the trap snapped shut twice as fast. " if previous_choice.strip() else ""

    if style == "noir_thriller":
        title = f"{part_tag}{clean_topic[:56]}"
        winning_angle = "2nd-person real-world rule escalation"
        hook_type = "world_rule"
        ending = (
            "Now you hold two keys under the counter: lock the door and call it in, or slip the spare into your pocket. Which one do you pick?"
            if ending_type == "cliffhanger_ab"
            else "The signature on the release form was never the intruder's. It was yours, dated twenty minutes before you arrived."
        )
        script = (
            f"{choice_lead}At 2:14 AM, one quiet rule governs {clean_topic}: never sign the second slip without checking the stamp. "
            "Your shift is twelve minutes from ending when a courier slides a warm envelope across the glass. "
            "The ink looks fresh, the seal is intact, and the vault counter ticks down from forty to thirty-nine. "
            "You flip the paper over and notice a single pinprick beside the serial number—the exact warning your trainer swore meant an inside swap. "
            f"The hallway lights drop for three seconds, leaving only the red exit bar humming above your shoulder. {ending}"
        )
    elif style == "cutaway_explainer":
        title = f"{part_tag}Inside {clean_topic[:52]}"
        winning_angle = "hidden cross-section failure cascade"
        hook_type = "immediate_consequence"
        ending = (
            "Do you vent the pressure valve early or clamp the seal shut until morning?"
            if ending_type == "cliffhanger_ab"
            else "That invisible millimeter gap—not the loud impact outside—is what forces the entire structure to surrender."
        )
        script = (
            f"{choice_lead}Slice straight through {clean_topic} and the problem starts at a gap thinner than a fingernail. "
            "Under normal load, the outer shell spreads pressure evenly across six locked ribs. "
            "The second heat spikes past the margin, one inner gasket swells just enough to choke the return channel. "
            "Trapped pressure has nowhere left to bleed, so it hammers the weakest seam four times per second. "
            f"From the outside nothing moves until the hairline fracture rips clear across the housing. {ending}"
        )
    elif style == "xperiment_diary":
        diary_lead = (
            f"You voted {previous_choice.strip()}, so I locked the hostel door and ran with it. "
            if previous_choice.strip()
            else ""
        )
        title = f"{part_tag}3AM Log: {clean_topic[:48]}"
        winning_angle = "1st-person late-night hostel founder diary"
        hook_type = "timestamp_confession"
        ending = (
            "It is 3:42 AM and the power inverter just beeped twice: do I push this ugly build live to twelve beta users right now, or rip out the core and miss sunrise?"
            if ending_type == "cliffhanger_ab"
            else "At 4:09 AM the first real user signed in from three time zones away, proving the messy dorm-room build beat six months of polite pitch decks."
        )
        script = (
            f"{diary_lead}Day 14, 2:47 AM in hostel room 308, and {clean_topic} just broke my third deploy in a row. "
            "The ceiling fan rattles over a lukewarm coffee mug while my laptop screen throws hard white glare across bare concrete walls. "
            "Everyone in the corridor is asleep, the Wi-Fi drops every eleven minutes, and I have thirty-four dollars left on the server card. "
            "I pull up the raw crash log, delete four hundred lines of clever code nobody asked for, and wire the stripped-down workflow straight to a single amber status light. "
            f"The terminal turns green just as the hallway bulb flickers off. {ending}"
        )
    else:
        title = f"{part_tag}How {clean_topic[:54]} Broke"
        winning_angle = "paper-trail incentive paradox"
        hook_type = "paradox"
        ending = (
            "Would you freeze the payout rule or bet the reserve on one more quarter?"
            if ending_type == "cliffhanger_ab"
            else "On paper every quarter looked undefeated—until one unpaid footnote forced the whole ledger to reprice overnight."
        )
        script = (
            f"{choice_lead}On the front page, {clean_topic} looked like a textbook win. "
            "Buried in footnote four, a single rebate clause quietly shifted every risk off the balance sheet. "
            "Growth tripled for three straight cycles, headlines piled up, and nobody checked who funded the spread. "
            "When one tiny supplier demanded cash on delivery instead of paper credit, the loop jammed in forty-eight hours. "
            f"Every margin that looked effortless turned out to be borrowed from next month's invoice. {ending}"
        )
    return title, winning_angle, hook_type, script


def _strip_code_fence(raw: str) -> str:
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.DOTALL).strip()


def _clamp_float(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN
        return default
    return max(lo, min(hi, num))


def _normalize_visual_bible(raw: Any, style: str) -> dict[str, Any]:
    defaults = _default_visual_bible(style)
    if not isinstance(raw, Mapping):
        return defaults
    raw_palette = raw.get("palette") if isinstance(raw.get("palette"), Mapping) else {}
    palette: dict[str, str] = {}
    for key, fallback_hex in defaults["palette"].items():
        candidate = str(raw_palette.get(key) or "").strip()
        palette[key] = candidate if _HEX_COLOR_RE.fullmatch(candidate) else fallback_hex
    return {
        "style_name": str(raw.get("style_name") or raw.get("styleName") or defaults["style_name"]).strip()[:80],
        "art_direction": str(raw.get("art_direction") or raw.get("artDirection") or defaults["art_direction"]).strip()[:400],
        "palette": palette,
        "lighting": str(raw.get("lighting") or defaults["lighting"]).strip()[:300],
        "character_anchor": str(raw.get("character_anchor") or raw.get("characterAnchor") or defaults["character_anchor"]).strip()[:300],
        "lens": str(raw.get("lens") or defaults["lens"]).strip()[:300],
        "negative_rules": str(raw.get("negative_rules") or raw.get("negativeRules") or defaults["negative_rules"]).strip()[:300],
    }


def _normalize_overlay(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in _ALLOWED_OVERLAY_KINDS:
        return None
    label = " ".join(str(raw.get("label") or "").split()).strip()[:32]
    if not label:
        return None
    out: dict[str, Any] = {"kind": kind, "label": label}
    detail = " ".join(str(raw.get("detail") or "").split()).strip()[:90]
    if detail:
        out["detail"] = detail
    if "target_x" in raw or "targetX" in raw:
        out["target_x"] = round(_clamp_float(raw.get("target_x", raw.get("targetX")), 0.05, 0.95, 0.5), 3)
    if "target_y" in raw or "targetY" in raw:
        out["target_y"] = round(_clamp_float(raw.get("target_y", raw.get("targetY")), 0.05, 0.95, 0.5), 3)
    return out


def _normalize_choice_card(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping):
        return None
    prompt = " ".join(str(raw.get("prompt") or "").split()).strip()[:100]
    opt_a = " ".join(str(raw.get("option_a") or raw.get("optionA") or "").split()).strip()[:60]
    opt_b = " ".join(str(raw.get("option_b") or raw.get("optionB") or "").split()).strip()[:60]
    if not (prompt and opt_a and opt_b):
        return None
    cta = " ".join(str(raw.get("cta") or "Comment A or B").split()).strip()[:60]
    return {"prompt": prompt, "option_a": opt_a, "option_b": opt_b, "cta": cta}


def validate_story_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and return a normalized pure-2D Faceless v2 story plan."""
    if not isinstance(plan, Mapping):
        raise ValueError("story plan must be a mapping")

    version = plan.get("version", 2)
    if int(version) != 2:
        raise ValueError(f"unsupported story plan version: {version!r}")

    style = normalize_style(str(plan.get("style") or plan.get("legacy_mode") or ""))
    preset = STYLE_PRESETS[style]
    title = " ".join(str(plan.get("title") or "").split()).strip()[:120]
    if not title:
        raise ValueError("story plan requires a non-empty title")

    script = " ".join(str(plan.get("script") or "").split()).strip()
    if not script:
        raise ValueError("story plan requires a non-empty script")

    visual_bible = _normalize_visual_bible(plan.get("visual_bible"), style)

    raw_kfs = plan.get("keyframes")
    if not isinstance(raw_kfs, list) or not (4 <= len(raw_kfs) <= 8):
        raise ValueError("story plan requires 4 to 8 keyframes")

    keyframes: list[dict[str, Any]] = []
    frame_ids: set[str] = set()
    for idx, kf in enumerate(raw_kfs):
        if not isinstance(kf, Mapping):
            raise ValueError(f"keyframe {idx} must be an object")
        fid = str(kf.get("id") or f"k{idx + 1}").strip()
        if not fid or fid in frame_ids:
            raise ValueError(f"invalid or duplicate keyframe id: {fid!r}")
        prompt = " ".join(str(kf.get("prompt") or "").split()).strip()[:600]
        if not prompt:
            raise ValueError(f"keyframe {fid} missing prompt")
        focus = str(kf.get("default_focus") or kf.get("defaultFocus") or "center").strip().lower()
        keyframes.append({
            "id": fid,
            "label": " ".join(str(kf.get("label") or f"Scene {idx + 1}").split()).strip()[:48],
            "prompt": prompt,
            "subject": " ".join(str(kf.get("subject") or prompt[:80]).split()).strip()[:120],
            "mood": " ".join(str(kf.get("mood") or "dramatic").split()).strip()[:60],
            "default_focus": focus if focus in _ALLOWED_FOCUS else "center",
        })
        frame_ids.add(fid)

    raw_beats = plan.get("beats")
    if not isinstance(raw_beats, list) or not (4 <= len(raw_beats) <= 18):
        raise ValueError("story plan requires 4 to 18 beats")

    beats: list[dict[str, Any]] = []
    motion_order = ["push_in", "pan_right", "punch_in", "pan_left", "drift_up", "pull_out"]
    prev_sig: tuple[str, str, bool] | None = None
    for idx, beat in enumerate(raw_beats):
        if not isinstance(beat, Mapping):
            raise ValueError(f"beat {idx} must be an object")
        fid = str(beat.get("frame_id") or beat.get("frameId") or "").strip()
        if fid not in frame_ids:
            raise ValueError(f"beat {idx} references unknown frame_id: {fid!r}")
        text = " ".join(str(beat.get("text") or "").split()).strip()[:280]
        if not text:
            raise ValueError(f"beat {idx} missing spoken text")
        is_punch_in = bool(beat.get("is_punch_in", beat.get("isPunchIn", False)))
        camera = str(beat.get("camera") or ("punch_in" if is_punch_in else "push_in")).strip().lower()
        if camera not in _ALLOWED_MOTIONS:
            camera = "punch_in" if is_punch_in else "push_in"
        if prev_sig == (fid, camera, is_punch_in):
            camera = next(m for m in motion_order if m != camera)
        prev_sig = (fid, camera, is_punch_in)

        focus = str(beat.get("focus") or "center").strip().lower()
        if focus not in _ALLOWED_FOCUS:
            focus = "center"
        raw_crop = beat.get("crop") if isinstance(beat.get("crop"), Mapping) else {}
        default_scale = 1.42 if is_punch_in else 1.0
        crop = {
            "x": round(_clamp_float(raw_crop.get("x"), 0.0, 1.0, 0.5), 3),
            "y": round(_clamp_float(raw_crop.get("y"), 0.0, 1.0, 0.42 if is_punch_in else 0.5), 3),
            "scale": round(_clamp_float(raw_crop.get("scale"), 1.0, 2.2, default_scale), 3),
        }

        norm_beat: dict[str, Any] = {
            "id": str(beat.get("id") or f"b{idx + 1}").strip()[:24],
            "frame_id": fid,
            "text": text,
            "camera": camera,
            "is_punch_in": is_punch_in,
            "focus": focus,
            "crop": crop,
        }
        overlay = _normalize_overlay(beat.get("overlay"))
        if overlay is not None:
            norm_beat["overlay"] = overlay
        sfx = str(beat.get("sfx") or "").strip().lower()
        if sfx in _ALLOWED_SFX:
            norm_beat["sfx"] = sfx
        beats.append(norm_beat)

    ending_type = str(plan.get("ending_type") or "cliffhanger_ab").strip().lower()
    if ending_type not in _ALLOWED_ENDINGS:
        ending_type = "cliffhanger_ab"
    choice_card = _normalize_choice_card(plan.get("choice_card")) if ending_type == "cliffhanger_ab" else None

    language = normalize_language(str(plan.get("language") or "en"))
    image_model = str((plan.get("cost_estimate") or {}).get("image_model") or DEFAULT_IMAGE_MODEL)
    cost_estimate = (
        dict(plan["cost_estimate"])
        if isinstance(plan.get("cost_estimate"), Mapping)
        and {"llm_usd", "images_usd", "tts_usd", "render_usd", "total_usd", "credits", "image_tier", "image_model"}.issubset(
            plan["cost_estimate"].keys()
        )
        else estimate_story_cost(image_model=image_model, keyframe_count=len(keyframes))
    )

    anti_slop_issues = [str(x) for x in (plan.get("anti_slop_issues") or []) if str(x).strip()]
    return {
        "version": 2,
        "style": style,
        "legacy_mode": str(plan.get("legacy_mode") or preset["legacy_mode"]),
        "title": title,
        "niche": str(plan.get("niche") or "crime_heist").strip()[:48],
        "goal": str(plan.get("goal") or "max_views").strip()[:32],
        "ending_type": ending_type,
        "language": language,
        "part_number": max(1, int(plan.get("part_number") or 1)),
        "winning_angle": " ".join(str(plan.get("winning_angle") or "").split()).strip()[:160],
        "hook_type": " ".join(str(plan.get("hook_type") or "anomaly").split()).strip()[:48],
        "script": script,
        "visual_bible": visual_bible,
        "keyframes": keyframes,
        "beats": beats,
        "choice_card": choice_card,
        "anti_slop_issues": anti_slop_issues,
        "fallback": bool(plan.get("fallback", False)),
        "provider": str(plan.get("provider") or "deterministic"),
        "model": str(plan.get("model") or DEEPSEEK_MODEL_ID),
        "cost_estimate": cost_estimate,
    }


def _build_messages(
    *,
    topic: str,
    user_script: str,
    style: str,
    niche: str,
    goal: str,
    ending_type: str,
    language: str,
    part_number: int,
    previous_choice: str,
    keyframe_count: int,
    taste_context: Mapping[str, Any] | list[str] | str | None,
) -> list[dict[str, str]]:
    preset = STYLE_PRESETS[style]
    beat_count = keyframe_count * 2
    system = (
        "You are RelatiV's pure-2D Faceless short-form story architect.\n"
        f"Style: {style} ({preset['label']} — {preset['inspired_by']}).\n"
        "ZERO 3D/WebGL instructions. Every keyframe must describe a crisp 2D still illustration.\n"
        "Hard anti-slop rules:\n"
        "- Never open with: 'Have you ever', 'Did you know', 'Imagine', 'In this video', "
        "'In today's video', 'Let's dive in', 'Here's why', 'Hey guys', 'Welcome back'.\n"
        "- Start mid-action or with a sharp rule/consequence in sentence 1.\n"
        "- Target 80-165 spoken words (strictly within 60-210 words).\n"
        "- Never end with 'Follow for more' or 'Like and subscribe'.\n"
        f"- Output EXACTLY {keyframe_count} keyframes (ids k1..k{keyframe_count}) and {beat_count} beats "
        "(reuse each keyframe once wide scale=1.0 is_punch_in=false, once cropped punch-in scale=1.35..1.55 is_punch_in=true).\n"
        "- Return ONLY valid JSON with keys: title, winning_angle, hook_type, script, visual_bible, "
        "keyframes, beats, choice_card (null if ending_type is standalone_twist)."
    )

    taste_line = ""
    if taste_context:
        if isinstance(taste_context, Mapping):
            taste_line = f"\nCreator Taste Preferences: {json.dumps(dict(taste_context), ensure_ascii=False)[:600]}"
        elif isinstance(taste_context, (list, tuple)):
            items = [str(item).strip() for item in taste_context if str(item).strip()]
            if items:
                taste_line = "\nCreator Taste Preferences:\n" + "\n".join(f"- {item}" for item in items)[:600]
        elif isinstance(taste_context, str):
            cleaned_taste = taste_context.strip()
            if cleaned_taste:
                taste_line = f"\nCreator Taste Preferences: {cleaned_taste[:600]}"

    script_block = (
        f"\nUser-provided script (preserve verbatim, build storyboard around it):\n{user_script[:3200]}"
        if user_script
        else "\nWrite an original punchy spoken script obeying the anti-slop rules."
    )
    continuation = (
        f"\nContinuation: Part {part_number}, audience chose: {previous_choice[:200]}"
        if part_number > 1 or previous_choice
        else ""
    )

    user = (
        f"Topic: {(topic or 'hidden high-stakes rule')[:600]}\n"
        f"Niche: {niche} | Goal: {goal} | Ending: {ending_type} | Language: {language}{continuation}"
        f"{taste_line}{script_block}\n\n"
        f"Palette hint: {json.dumps(preset['palette'])}\n"
        f"Art direction: {preset['art_direction']}"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _parse_llm_story_response(
    raw: str,
    *,
    topic: str,
    user_script: str,
    style: str,
    niche: str,
    goal: str,
    ending_type: str,
    language: str,
    part_number: int,
    previous_choice: str,
    keyframe_count: int,
    provider: str,
    model: str,
    cost_estimate: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    parsed = json.loads(_strip_code_fence(raw))
    if not isinstance(parsed, Mapping):
        raise ValueError("LLM returned non-object JSON")

    script = user_script or " ".join(str(parsed.get("script") or "").split()).strip()
    issues = _script_anti_slop_issues(script, enforce_length=not bool(user_script))

    title = " ".join(str(parsed.get("title") or topic or f"{STYLE_PRESETS[style]['label']} Story").split()).strip()[:120]
    winning_angle = str(parsed.get("winning_angle") or "high-stakes rule").strip()[:160]
    hook_type = str(parsed.get("hook_type") or "anomaly").strip()[:48]

    raw_kfs = parsed.get("keyframes")
    raw_beats = parsed.get("beats")
    if isinstance(raw_kfs, list) and 4 <= len(raw_kfs) <= 8 and isinstance(raw_beats, list) and 4 <= len(raw_beats) <= 18:
        keyframes = raw_kfs
        beats = raw_beats
        choice_card = parsed.get("choice_card")
    else:
        # Gracefully synthesize 2D keyframes/beats if a caller/model only returned script JSON.
        keyframes, beats, choice_card = _build_keyframes_and_beats(
            topic=topic or title,
            script=script or " ".join(_fallback_script(topic, style=style, ending_type=ending_type, part_number=part_number, previous_choice=previous_choice)[3].split()),
            style=style,
            keyframe_count=keyframe_count,
            ending_type=ending_type,
        )
        if isinstance(parsed.get("choice_card"), Mapping):
            choice_card = dict(parsed["choice_card"])

    plan = validate_story_plan({
        "version": 2,
        "style": style,
        "legacy_mode": STYLE_PRESETS[style]["legacy_mode"],
        "title": title,
        "niche": niche,
        "goal": goal,
        "ending_type": ending_type,
        "language": language,
        "part_number": part_number,
        "winning_angle": winning_angle,
        "hook_type": hook_type,
        "script": script,
        "visual_bible": parsed.get("visual_bible"),
        "keyframes": keyframes,
        "beats": beats,
        "choice_card": choice_card,
        "anti_slop_issues": issues,
        "fallback": False,
        "provider": provider,
        "model": model,
        "cost_estimate": cost_estimate,
    })
    return plan, issues


def _resolve_default_llm() -> tuple[Callable[[list[dict[str, str]]], str] | None, str, str]:
    if _env_offline():
        return None, "deterministic", "offline-fallback"
    try:
        from ..edit_profiles import resolve_profile

        profile = resolve_profile("go")
        if not profile.available:
            return None, "deterministic", "offline-fallback"
        gateway = profile.gateway("medium")
        max_tokens = profile.tokens_for("medium")

        def _call(messages: list[dict[str, str]]) -> str:
            resp = gateway.complete(messages, max_tokens=max_tokens, temperature=0.55)
            text = (resp.text or "").strip()
            if not text:
                raise RuntimeError("story model returned an empty response")
            return text

        return _call, profile.provider, profile.model
    except Exception as exc:
        logger.warning("Faceless story model unavailable; using deterministic fallback: %s", exc)
        return None, "deterministic", "offline-fallback"


def generate_story_plan(
    topic: str = "",
    *,
    script: str = "",
    style: str = "noir_thriller",
    niche: str = "crime_heist",
    goal: str = "max_views",
    ending_type: str = "cliffhanger_ab",
    language: str = "en",
    part_number: int = 1,
    previous_choice: str = "",
    image_model: str = DEFAULT_IMAGE_MODEL,
    keyframe_count: int = 6,
    taste_context: Mapping[str, Any] | list[str] | str | None = None,
    request_fn: Callable[[list[dict[str, str]]], str] | None = None,
) -> dict[str, Any]:
    """Generate a validated pure-2D Faceless v2 story plan with anti-slop retry."""
    resolved_style = normalize_style(style)
    resolved_lang = normalize_language(language)
    resolved_ending = ending_type.strip().lower() if ending_type.strip().lower() in _ALLOWED_ENDINGS else "cliffhanger_ab"
    resolved_part = max(1, int(part_number or 1))
    k_count = max(4, min(7, int(keyframe_count)))
    user_script = " ".join((script or "").split()).strip()
    cost_estimate = estimate_story_cost(image_model=image_model, keyframe_count=k_count)

    if request_fn is not None:
        llm_fn: Callable[[list[dict[str, str]]], str] | None = request_fn
        provider, model = "custom", DEEPSEEK_MODEL_ID
    else:
        llm_fn, provider, model = _resolve_default_llm()

    if llm_fn is not None:
        messages = _build_messages(
            topic=topic,
            user_script=user_script,
            style=resolved_style,
            niche=niche,
            goal=goal,
            ending_type=resolved_ending,
            language=resolved_lang,
            part_number=resolved_part,
            previous_choice=previous_choice,
            keyframe_count=k_count,
            taste_context=taste_context,
        )
        last_plan: dict[str, Any] | None = None
        last_raw = ""
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                raw = llm_fn(messages)
                last_raw = raw
                plan, issues = _parse_llm_story_response(
                    raw,
                    topic=topic,
                    user_script=user_script,
                    style=resolved_style,
                    niche=niche,
                    goal=goal,
                    ending_type=resolved_ending,
                    language=resolved_lang,
                    part_number=resolved_part,
                    previous_choice=previous_choice,
                    keyframe_count=k_count,
                    provider=provider,
                    model=model,
                    cost_estimate=cost_estimate,
                )
                last_plan = plan
                if not issues or attempt == 1:
                    return plan
                messages = list(messages) + [
                    {"role": "assistant", "content": last_raw[:4000]},
                    {
                        "role": "user",
                        "content": (
                            "Fix these anti-slop issues and return the complete JSON again: "
                            + "; ".join(issues)
                            + ". Target 80-165 crisp spoken words and open directly inside action or a hard rule."
                        ),
                    },
                ]
            except Exception as exc:
                last_error = exc
                logger.warning("Faceless story generation attempt %d failed: %s", attempt + 1, exc)
                if attempt == 0:
                    messages = list(messages) + [
                        {
                            "role": "user",
                            "content": f"Previous output was invalid ({exc}). Return ONLY valid JSON matching the requested schema.",
                        }
                    ]
        if last_plan is not None:
            return last_plan
        if last_error is not None:
            logger.warning("Falling back to deterministic story plan after errors: %s", last_error)

    # Graceful deterministic fallback
    fb_title, fb_angle, fb_hook, fb_script = _fallback_script(
        topic,
        style=resolved_style,
        ending_type=resolved_ending,
        part_number=resolved_part,
        previous_choice=previous_choice,
    )
    final_script = user_script or fb_script
    issues = _script_anti_slop_issues(final_script, enforce_length=not bool(user_script))
    keyframes, beats, choice_card = _build_keyframes_and_beats(
        topic=topic or fb_title,
        script=final_script,
        style=resolved_style,
        keyframe_count=k_count,
        ending_type=resolved_ending,
    )
    return validate_story_plan({
        "version": 2,
        "style": resolved_style,
        "legacy_mode": STYLE_PRESETS[resolved_style]["legacy_mode"],
        "title": fb_title,
        "niche": niche,
        "goal": goal,
        "ending_type": resolved_ending,
        "language": resolved_lang,
        "part_number": resolved_part,
        "winning_angle": fb_angle,
        "hook_type": fb_hook,
        "script": final_script,
        "visual_bible": _default_visual_bible(resolved_style),
        "keyframes": keyframes,
        "beats": beats,
        "choice_card": choice_card,
        "anti_slop_issues": issues,
        "fallback": True,
        "provider": "deterministic",
        "model": "offline-fallback",
        "cost_estimate": cost_estimate,
    })


__all__ = [
    "LEGACY_MODE_MAP",
    "STYLE_PRESETS",
    "estimate_story_cost",
    "generate_story_plan",
    "normalize_style",
    "validate_story_plan",
]
