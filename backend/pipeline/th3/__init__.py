"""Opt-in TH3 ("Premium Reels") direction and timeline compiler."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .scripts.check import check

REF = Path(__file__).parent / "references"

TH3_PALETTE = {
    "blueprint_blue_top": "#1B5299",
    "blueprint_blue_bottom": "#0C2955",
    "flat_blue": "#2A78C8",
    "flat_white": "#FFFFFF",
    "diamond_blue": "#2E7CF6",
    "glass_dark": "rgba(18, 24, 38, 0.72)",
    "aroll_blur_scrim": "rgba(8, 10, 14, 0.58)",
}


def requested(brief: Any, style: str | None = None) -> bool:
    if (style or "").strip().lower() == "th3":
        return True
    if isinstance(brief, Mapping):
        if str(brief.get("skill") or "").strip().lower() == "th3":
            return True
        if str(brief.get("prompt") or "").lstrip().upper().startswith("[TH3]"):
            return True
    return False


def _heuristic_th3_plan(words: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Deterministic speech-locked TH3 plan when no LLM planner output is supplied."""
    runs: list[dict[str, Any]] = []
    n = len(words)
    i = 0
    step_idx = 0
    while i < n:
        end = min(n - 1, i + 4)
        chunk = [str(w["text"]).strip() for w in words[i : end + 1]]
        label = " ".join(chunk[:4])
        if step_idx == 0:
            runs.append({
                "first": i,
                "last": end,
                "layout": "aroll",
                "title": label,
                "why": "Open on A-roll with three-part hook",
                "beats": [
                    {"at": i, "kind": "speaker", "key": f"spk_{step_idx}", "action": "reveal", "labels": [], "asset": None},
                    {"at": i, "kind": "captions", "key": f"cap_{step_idx}", "action": "reveal", "labels": chunk[:2], "asset": None},
                ],
            })
        elif step_idx % 3 == 1:
            runs.append({
                "first": i,
                "last": end,
                "layout": "blue",
                "title": label,
                "why": "Illustrate key concept on blueprint blue scene",
                "beats": [
                    {"at": i, "kind": "headline", "key": f"hl_{step_idx}", "action": "reveal", "labels": [label], "asset": None},
                ],
            })
        elif step_idx % 3 == 2:
            runs.append({
                "first": i,
                "last": end,
                "layout": "flat_blue",
                "title": chunk[0],
                "why": "Rapid kinetic emphasis on spoken beat",
                "beats": [
                    {"at": i, "kind": "kinetic_word", "key": f"kw_{step_idx}", "action": "reveal", "labels": chunk[:2], "asset": None},
                ],
            })
        else:
            runs.append({
                "first": i,
                "last": end,
                "layout": "aroll",
                "title": label,
                "why": "Return to A-roll with chapter lockup",
                "beats": [
                    {"at": i, "kind": "speaker", "key": f"spk_{step_idx}", "action": "reveal", "labels": [], "asset": None},
                    {"at": i, "kind": "captions", "key": f"cap_{step_idx}", "action": "reveal", "labels": chunk[:2], "asset": None},
                ],
            })
        i = end + 1
        step_idx += 1

    title = " ".join(str(w["text"]) for w in words[:4]).strip() or "TH3 Reel"
    return {"style": "TH3", "title": title, "sfx": [], "runs": runs}


def compile_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    duration: float,
) -> dict[str, Any]:
    check(source, plan)
    words = source["words"]
    if words[-1]["end"] > duration + 0.001:
        raise ValueError("TH3 transcript exceeds clip duration")
    runs: list[dict[str, Any]] = []
    for row in plan["runs"]:
        lo, hi = row["first"], row["last"]
        t0 = float(words[lo]["start"]) if lo else 0.0
        t1 = float(words[hi + 1]["start"]) if hi + 1 < len(words) else float(duration)
        beats = []
        for b in row["beats"]:
            at = int(b["at"])
            beats.append({
                "at": at,
                "t": round(float(words[at]["start"]) if at else 0.0, 6),
                "kind": b["kind"],
                "key": b["key"],
                "action": b["action"],
                "labels": list(b["labels"]),
                "asset": b.get("asset"),
            })
        runs.append({
            "first": lo,
            "last": hi,
            "t0": round(t0, 6),
            "t1": round(t1, 6),
            "layout": row["layout"],
            "title": row["title"],
            "why": row["why"],
            "beats": beats,
        })
    return {
        "style": "TH3",
        "title": plan["title"],
        "palette": TH3_PALETTE,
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
    """Plan and attach ``meta.style_overrides.th3`` onto ``document``."""
    doc = dict(document)
    duration = float(doc["duration"])
    words = [
        {"text": str(w["w"]), "start": max(0.0, float(w["t0"])), "end": min(duration, float(w["t1"]))}
        for w in timed_words
        if float(w["t0"]) < duration and float(w["t1"]) > 0.0
    ]
    if not words:
        raise ValueError("TH3 requires timed speech")

    source = {"words": words, "assets": list(assets)}
    plan: dict[str, Any] | None = None

    if request_fn is not None:
        planner_prompt = (REF / "planner.md").read_text(encoding="utf-8")
        example_raw = (REF / "example.json").read_text(encoding="utf-8")
        prompt = (
            f"{planner_prompt}\n\nExample output:\n{example_raw}\n\n"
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
        plan = _heuristic_th3_plan(words)

    timeline = compile_plan(source, plan, duration)
    meta = dict(doc.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    overrides["th3"] = timeline
    meta["style_overrides"] = overrides
    doc["meta"] = meta
    doc.update(fx=[], sfx=[], hero_text=[], matte_ranges=[])
    return doc
