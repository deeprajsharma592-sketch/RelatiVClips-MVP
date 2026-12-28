"""Opt-in TH2 ("Minimal Talking Head") direction and timeline compiler."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .scripts.check import LAYOUTS, check

REF = Path(__file__).parent / "references"

TH2_PALETTE = {
    "cobalt_core": "#003BEE",
    "cobalt_center": "#004BF2",
    "cobalt_vignette": "#00229A",
    "cerulean_backlit": "#1B81EE",
    "paper_card": "#E6E8E8",
    "chalk_white": "#EDECF0",
    "pure_white": "#FDFDFD",
    "ink_black": "#010408",
    "bw_shadow": "#1B1B1B",
    "studio_charcoal": "#282A30",
}

TH2_TYPOGRAPHY = {
    "sans": "Inter",
    "serif": "Playfair Display",
    "aroll_y_pct": 71.0,
    "safe_x_range": [0.08, 0.86],
}


def requested(brief: Any, style: str | None = None) -> bool:
    if (style or "").strip().lower() == "th2":
        return True
    if isinstance(brief, Mapping):
        if str(brief.get("skill") or "").strip().lower() == "th2":
            return True
        if str(brief.get("prompt") or "").lstrip().upper().startswith("[TH2]"):
            return True
    return False


def _heuristic_th2_plan(words: Sequence[Mapping[str, Any]], assets: Sequence[str]) -> dict[str, Any]:
    """Deterministic speech-locked TH2 plan when no LLM planner output is supplied."""
    runs: list[dict[str, Any]] = []
    n = len(words)
    i = 0
    step_idx = 0
    cobalt_cycle = ["cobalt_plate", "cobalt_line", "cobalt_card"]
    while i < n:
        end = min(n - 1, i + 4)
        chunk = words[i : end + 1]
        chunk_text = " ".join(str(w["text"]) for w in chunk)
        has_num = bool(re.search(r"\d+", chunk_text))

        if step_idx == 0:
            layout = "aroll"
            why = "Open on A-roll to anchor viewer with speaker"
        elif has_num and any(tok.isdigit() or "%" in tok for tok in chunk_text.split()):
            layout = "dark_grid_graph"
            why = "Spoken figure drives dark-grid graph"
        elif step_idx % 2 == 1:
            layout = cobalt_cycle[(step_idx // 2) % len(cobalt_cycle)]
            why = "Illustrate spoken explanation on cobalt paper plate"
        else:
            layout = "aroll"
            why = "Return to A-roll for next rhetorical turn"

        # Pick longest/most meaningful word as hero serif word; remainder as support
        clean_words = [str(w["text"]).strip() for w in chunk]
        hero_idx = max(range(len(clean_words)), key=lambda idx: len(clean_words[idx].strip(".,!?")))
        hero_word = clean_words[hero_idx]
        support_words = " ".join(w for idx, w in enumerate(clean_words) if idx != hero_idx)
        runs.append({
            "first": i,
            "last": end,
            "layout": layout,
            "hero_word": hero_word,
            "support_words": support_words,
            "asset": assets[0] if (layout == "bw_broll" and assets) else None,
            "why": why,
        })
        i = end + 1
        step_idx += 1

    return {"style": "TH2", "sfx": [], "runs": runs}


def compile_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    duration: float,
) -> dict[str, Any]:
    check(source, plan)
    words = source["words"]
    if words[-1]["end"] > duration + 0.001:
        raise ValueError("TH2 transcript exceeds clip duration")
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
            "layout": row["layout"],
            "hero_word": str(row["hero_word"]),
            "support_words": str(row["support_words"]),
            "asset": row.get("asset"),
            "why": str(row["why"]),
        })
    return {
        "style": "TH2",
        "palette": TH2_PALETTE,
        "typography": TH2_TYPOGRAPHY,
        "words": list(words),
        "runs": runs,
    }


def direct(
    document: Mapping[str, Any],
    timed_words: Sequence[Mapping[str, Any]],
    brief: Mapping[str, Any] | None,
    request_fn: Callable[[str], str] | None = None,
    *,
    assets: Sequence[str] = (),
) -> dict[str, Any]:
    """Plan and attach ``meta.style_overrides.th2`` onto ``document``."""
    doc = dict(document)
    duration = float(doc["duration"])
    words = [
        {"text": str(w["w"]), "start": max(0.0, float(w["t0"])), "end": min(duration, float(w["t1"]))}
        for w in timed_words
        if float(w["t0"]) < duration and float(w["t1"]) > 0.0
    ]
    if not words:
        raise ValueError("TH2 requires timed speech")

    source = {"words": words, "assets": list(assets)}
    plan: dict[str, Any] | None = None

    if request_fn is not None:
        skill_text = (Path(__file__).parent / "SKILL.md").read_text(encoding="utf-8")
        prompt = (
            f"{skill_text}\n\n"
            "Return ONLY one JSON object: {\"style\":\"TH2\",\"sfx\":[],\"runs\":[{\"first\":int,\"last\":int,"
            f"\"layout\":one of {sorted(LAYOUTS)},\"hero_word\":str,\"support_words\":str,\"asset\":null|id,\"why\":str}}]}}.\n"
            f"Direction: {(brief or {}).get('prompt', '')[:600]}\n"
            f"Input data: {json.dumps(source, ensure_ascii=False)}"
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
        plan = _heuristic_th2_plan(words, list(assets))

    timeline = compile_plan(source, plan, duration)
    meta = dict(doc.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    overrides["th2"] = timeline
    meta["style_overrides"] = overrides
    doc["meta"] = meta
    doc.update(fx=[], sfx=[], hero_text=[], matte_ranges=[])
    return doc
