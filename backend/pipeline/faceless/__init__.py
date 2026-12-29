"""Opt-in RelatiV Edits Faceless direction & DeepSeek V4.1 1214 3-pass engine."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ...services.faceless_voice import LANGUAGE_SPECS, language_font_stack, normalize_language
from .photos import match_photos
from .scripts.check import CAMERA_MOVES, FACELESS_MODES, check, check_script_anti_slop

REF = Path(__file__).parent / "references"

MODE_PALETTES: dict[str, dict[str, str]] = {
    "map_explainer": {
        "bg": "#0B5CC8",
        "secondary": "#062B3A",
        "accent": "#E6392F",
        "highlight": "#C9F24D",
        "text": "#FFFFFF",
    },
    "parallax_story": {
        "bg": "#1A1612",
        "secondary": "#204E5A",
        "accent": "#C96A2B",
        "highlight": "#D94A38",
        "text": "#F5EFE6",
    },
    "3d_explainer": {
        "bg": "#0D1321",
        "secondary": "#1D2D44",
        "accent": "#38BDF8",
        "highlight": "#F59E0B",
        "text": "#F8FAFC",
    },
    "editorial_collage": {
        "bg": "#FAF8F3",
        "secondary": "#141519",
        "accent": "#FFF200",
        "highlight": "#2546D8",
        "text": "#141519",
    },
    "roblox_story": {
        "bg": "#102542",
        "secondary": "#F87060",
        "accent": "#3B82F6",
        "highlight": "#FACC15",
        "text": "#FFFFFF",
    },
}

_MODE_SCENE_CYCLES: dict[str, list[str]] = {
    "map_explainer": ["satellite_relief", "blueprint_desk", "cutaway_room", "hero_prop"],
    "parallax_story": ["ink_establishing", "parallax_push", "silhouette_clash", "twist_reveal"],
    "3d_explainer": ["pbr_cutaway", "xray_mechanism", "tactical_diorama", "macro_proof"],
    "editorial_collage": ["paper_headline", "highlighter_quote", "animated_chart", "archival_cutout"],
    "roblox_story": ["town_wide", "faction_faceoff", "sprint_chase", "climax_reveal"],
}


def requested(brief: Any, style: str | None = None) -> bool:
    if (style or "").strip().lower() == "faceless":
        return True
    if isinstance(brief, Mapping):
        if str(brief.get("skill") or "").strip().lower() == "faceless":
            return True
        if str(brief.get("faceless_mode") or "").strip().lower() in FACELESS_MODES:
            return True
        if str(brief.get("prompt") or "").lstrip().upper().startswith("[FACELESS"):
            return True
    return False


def resolve_mode(brief: Mapping[str, Any] | None, explicit_mode: str | None = None) -> str:
    raw = (explicit_mode or (brief or {}).get("faceless_mode") or "editorial_collage").strip().lower()
    return raw if raw in FACELESS_MODES else "editorial_collage"


def generate_faceless_script(
    topic_or_prompt: str,
    *,
    mode: str = "editorial_collage",
    language: str = "en",
    request_fn: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Run DeepSeek V4.1 1214 Pass 1 & Pass 2 (3 divergent angles -> sharpen 1 anti-slop script)."""
    resolved_mode = mode if mode in FACELESS_MODES else "editorial_collage"
    lang = normalize_language(language)
    lang_label = LANGUAGE_SPECS[lang]["label"]

    if request_fn is not None:
        engine_doc = (REF / "deepseek-story-and-visual-engine.md").read_text(encoding="utf-8")
        prompt = (
            f"{engine_doc}\n\n"
            f"Target Mode: {resolved_mode}\n"
            f"Target Language: {lang} ({lang_label})\n"
            f"Topic / Brief: {topic_or_prompt.strip()[:800]}\n\n"
            "First pitch 3 distinct angles internally (mechanism, human irony, experimental POV), "
            "reject all banned openers, and return ONLY JSON: "
            "{\"winning_angle\": str, \"hook_type\": str, \"script\": str}."
        )
        raw = request_fn(prompt).strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        parsed = json.loads(cleaned)
        script = str(parsed.get("script") or "").strip()
        check_script_anti_slop(script)
        return {
            "mode": resolved_mode,
            "language": lang,
            "winning_angle": str(parsed.get("winning_angle") or ""),
            "hook_type": str(parsed.get("hook_type") or "anomaly"),
            "script": script,
        }

    # Deterministic offline draft obeying anti-slop rules
    clean_topic = " ".join((topic_or_prompt or "hidden system design").split())
    script = (
        f"In the first two seconds, {clean_topic} looks completely ordinary. "
        "Look closer at the tiny edge where every number flips. "
        "One small constraint changes the entire outcome in real time."
    )
    check_script_anti_slop(script)
    return {
        "mode": resolved_mode,
        "language": lang,
        "winning_angle": "experimental micro-constraint",
        "hook_type": "anomaly",
        "script": script,
    }


def _heuristic_faceless_plan(
    words: Sequence[Mapping[str, Any]],
    *,
    mode: str,
    language: str,
) -> dict[str, Any]:
    cycles = _MODE_SCENE_CYCLES[mode]
    cameras = sorted(CAMERA_MOVES)
    palette = MODE_PALETTES[mode]
    runs: list[dict[str, Any]] = []
    n = len(words)
    i = 0
    step = 0
    while i < n:
        end = min(n - 1, i + 4)
        chunk = words[i : end + 1]
        chunk_text = " ".join(str(w["text"]) for w in chunk)
        nums = re.findall(r"\b\d+(?:\.\d+)?%?", chunk_text)
        hero_label = nums[0] if nums else " ".join(str(w["text"]) for w in chunk[:2])
        scene_kind = cycles[step % len(cycles)]
        camera_move = cameras[step % len(cameras)]
        runs.append({
            "first": i,
            "last": end,
            "scene_kind": scene_kind,
            "camera_move": camera_move,
            "palette": palette["accent"] if step % 2 == 1 else palette["bg"],
            "hero_label": hero_label,
            "why": f"{mode} beat {step} synced to spoken clause",
        })
        i = end + 1
        step += 1

    return {
        "style": "FACELESS",
        "mode": mode,
        "language": language,
        "sfx": [],
        "runs": runs,
    }


def compile_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    duration: float,
) -> dict[str, Any]:
    check(source, plan)
    words = source["words"]
    if words[-1]["end"] > duration + 0.001:
        raise ValueError("Faceless transcript exceeds duration")
    mode = str(plan["mode"])
    language = normalize_language(str(plan["language"]))
    runs: list[dict[str, Any]] = []
    for row in plan["runs"]:
        lo, hi = row["first"], row["last"]
        t0 = float(words[lo]["start"]) if lo else 0.0
        t1 = float(words[hi + 1]["start"]) if hi + 1 < len(words) else float(duration)
        runs.append({
            "first": lo,
            "last": hi,
            "t0": round(t0, 6),
            "t1": round(t1, 6),
            "scene_kind": str(row["scene_kind"]),
            "camera_move": str(row["camera_move"]),
            "palette": str(row["palette"]),
            "hero_label": str(row["hero_label"]),
            "why": str(row["why"]),
        })
    return {
        "style": "FACELESS",
        "mode": mode,
        "language": language,
        "typography": language_font_stack(language),
        "palette": MODE_PALETTES[mode],
        "words": list(words),
        "runs": runs,
    }


def direct(
    document: Mapping[str, Any],
    timed_words: Sequence[Mapping[str, Any]],
    brief: Mapping[str, Any] | None,
    request_fn: Callable[[str], str] | None = None,
    *,
    mode: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Plan and attach ``meta.style_overrides.faceless`` onto ``document``."""
    doc = dict(document)
    duration = float(doc["duration"])
    words = [
        {"text": str(w["w"]), "start": max(0.0, float(w["t0"])), "end": min(duration, float(w["t1"]))}
        for w in timed_words
        if float(w["t0"]) < duration and float(w["t1"]) > 0.0
    ]
    if not words:
        raise ValueError("Faceless requires timed speech")

    resolved_mode = resolve_mode(brief, mode)
    resolved_lang = normalize_language(language or (brief or {}).get("language"))
    source = {"words": words, "mode": resolved_mode, "language": resolved_lang}
    plan: dict[str, Any] | None = None

    if request_fn is not None:
        skill_text = (Path(__file__).parent / "SKILL.md").read_text(encoding="utf-8")
        prompt = (
            f"{skill_text}\n\n"
            f"Mode: {resolved_mode} | Language: {resolved_lang}\n"
            f"Direction: {(brief or {}).get('prompt', '')[:600]}\n"
            "Return ONLY JSON matching: {\"style\":\"FACELESS\",\"mode\":str,\"language\":str,\"sfx\":[],"
            "\"runs\":[{\"first\":int,\"last\":int,\"scene_kind\":str,\"camera_move\":str,\"palette\":str,"
            "\"hero_label\":str,\"why\":str}]}.\n"
            f"Input: {json.dumps(source, ensure_ascii=False)}"
        )
        try:
            raw = request_fn(prompt).strip()
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
            candidate = json.loads(cleaned)
            check(source, candidate)
            plan = candidate
        except Exception:
            plan = None

    if plan is None:
        plan = _heuristic_faceless_plan(words, mode=resolved_mode, language=resolved_lang)

    timeline = compile_plan(source, plan, duration)
    match_photos(timeline, (brief or {}).get("broll") or [])
    meta = dict(doc.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    overrides["faceless"] = timeline
    overrides["faceless_mode"] = resolved_mode
    overrides["faceless_language"] = resolved_lang
    meta["style_overrides"] = overrides
    doc["meta"] = meta
    doc.update(fx=[], sfx=[], hero_text=[], matte_ranges=[])
    return doc
