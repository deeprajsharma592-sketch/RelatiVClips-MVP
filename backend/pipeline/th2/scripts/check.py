"""Validate a TH2 ("Minimal Talking Head") plan against timed speech."""
from __future__ import annotations

import math
import re
from typing import Any, Mapping

LAYOUTS = {
    "aroll",
    "cobalt_plate",
    "cobalt_card",
    "cobalt_line",
    "bw_broll",
    "warm_broll",
    "painting",
    "dark_grid_graph",
    "quote_card",
    "podcast_split",
}

MEDIA_LAYOUTS = {"bw_broll", "warm_broll", "painting", "cobalt_card"}

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?")


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def check(source: Mapping[str, Any], plan: Mapping[str, Any]) -> None:
    _require(isinstance(source, Mapping), "source object")
    words = source.get("words")
    _require(isinstance(words, list) and len(words) > 0, "missing words")
    assets = set(source.get("assets") or [])

    prev_end = 0.0
    for w in words:
        _require(isinstance(w, Mapping) and {"text", "start", "end"}.issubset(w.keys()), "word fields")
        a, b = float(w["start"]), float(w["end"])
        _require(math.isfinite(a) and math.isfinite(b) and prev_end <= a < b, "invalid word timing")
        _require(bool(str(w["text"]).strip()), "empty word text")
        prev_end = b

    _require(plan.get("style") == "TH2", "style must be TH2")
    _require(plan.get("sfx") == [], "visual plan must leave sfx empty")
    runs = plan.get("runs")
    _require(isinstance(runs, list) and len(runs) > 0, "runs required")

    cursor = 0
    for idx, run in enumerate(runs):
        _require(isinstance(run, Mapping), "run object")
        for key in ("first", "last", "layout", "hero_word", "support_words", "why"):
            _require(key in run, f"missing run.{key}")
        lo, hi = run["first"], run["last"]
        _require(type(lo) is int and type(hi) is int and cursor == lo <= hi < len(words), "contiguous coverage")
        layout = run["layout"]
        _require(layout in LAYOUTS, f"invalid layout: {layout}")
        if idx == 0:
            _require(layout in {"aroll", "podcast_split"}, "TH2 must open on speaker A-roll")
        _require(bool(str(run["why"]).strip()), "empty rationale")

        hero = str(run.get("hero_word") or "").strip()
        support = str(run.get("support_words") or "").strip()
        total_words = len((hero + " " + support).split())
        _require(total_words <= 6, "TH2 caption beat exceeds 6 words")

        asset = run.get("asset")
        if asset is not None:
            _require(isinstance(asset, str) and asset in assets, f"unauthorized asset: {asset}")

        # Ground-truth check for numbers in dark_grid_graph or explicit stat labels
        if layout == "dark_grid_graph":
            spoken_chunk = " ".join(str(w["text"]) for w in words[lo : hi + 1])
            spoken_nums = set(_NUMBER_RE.findall(spoken_chunk))
            label_nums = set(_NUMBER_RE.findall(f"{hero} {support}"))
            if label_nums:
                _require(label_nums.issubset(spoken_nums), "ungrounded number in graph")

        cursor = hi + 1

    _require(cursor == len(words), "unfinished timeline")
