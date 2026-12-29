"""Validate a RelatiV Edits Faceless plan against anti-slop, mode, language, and timing rules."""
from __future__ import annotations

import math
import re
from typing import Any, Mapping

FACELESS_MODES = {
    "xperiment_diary",
    "noir_thriller",
    "cutaway_explainer",
    "editorial_collage",
    "map_explainer",
    "parallax_story",
    "3d_explainer",
    "roblox_story",
}

CAMERA_MOVES = {
    "push_in",
    "orbit",
    "crane_pull",
    "pan_track",
    "macro_dof",
    "whip_cut",
}

BANNED_OPENERS = (
    "have you ever wondered",
    "have you ever",
    "imagine a world",
    "imagine if",
    "did you know",
    "let's dive in",
    "lets dive in",
    "in today's video",
    "in todays video",
    "in this video",
    "here's why",
    "heres why",
    "and here's the crazy part",
    "hey guys",
    "welcome back",
    "today we're talking about",
    "today we are talking about",
)

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?")


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def check_script_anti_slop(script: str) -> None:
    cleaned = " ".join((script or "").strip().lower().replace("\u2019", "'").split())
    _require(bool(cleaned), "empty faceless script")
    for banned in BANNED_OPENERS:
        _require(not cleaned.startswith(banned), f"banned AI-slop opener: {banned!r}")


def check(source: Mapping[str, Any], plan: Mapping[str, Any]) -> None:
    _require(isinstance(source, Mapping), "source object")
    words = source.get("words")
    _require(isinstance(words, list) and len(words) > 0, "missing words")

    prev_end = 0.0
    for w in words:
        _require(isinstance(w, Mapping) and {"text", "start", "end"}.issubset(w.keys()), "word fields")
        a, b = float(w["start"]), float(w["end"])
        _require(math.isfinite(a) and math.isfinite(b) and prev_end <= a < b, "invalid word timing")
        _require(bool(str(w["text"]).strip()), "empty word text")
        prev_end = b

    _require(plan.get("style") == "FACELESS", "style must be FACELESS")
    _require(plan.get("mode") in FACELESS_MODES, f"invalid faceless mode: {plan.get('mode')!r}")
    _require(bool(str(plan.get("language") or "").strip()), "language required")
    _require(plan.get("sfx") == [], "visual plan must leave sfx empty")

    script_text = " ".join(str(w["text"]) for w in words)
    check_script_anti_slop(script_text)

    runs = plan.get("runs")
    _require(isinstance(runs, list) and len(runs) > 0, "runs required")

    cursor = 0
    prev_sig: tuple[str, str] | None = None
    for idx, run in enumerate(runs):
        _require(isinstance(run, Mapping), "run object")
        for key in ("first", "last", "scene_kind", "camera_move", "palette", "hero_label", "why"):
            _require(key in run, f"missing run.{key}")
        lo, hi = run["first"], run["last"]
        _require(type(lo) is int and type(hi) is int and cursor == lo <= hi < len(words), "contiguous coverage")

        cam = str(run["camera_move"])
        scene_kind = str(run["scene_kind"])
        _require(cam in CAMERA_MOVES, f"invalid camera_move: {cam}")
        sig = (scene_kind, cam)
        if idx > 0:
            _require(sig != prev_sig, f"consecutive identical scene/camera beat at run {idx}")
        prev_sig = sig

        _require(bool(str(run["why"]).strip()), "empty rationale")
        hero_label = str(run.get("hero_label") or "").strip()
        label_nums = set(_NUMBER_RE.findall(hero_label))
        if label_nums:
            spoken_nums = set(_NUMBER_RE.findall(" ".join(str(w["text"]) for w in words[lo : hi + 1])))
            _require(label_nums.issubset(spoken_nums), "ungrounded number in faceless hero_label")

        cursor = hi + 1

    _require(cursor == len(words), "unfinished timeline")
