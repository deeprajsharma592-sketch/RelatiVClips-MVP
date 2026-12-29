"""Local, deterministic motion reference matching for timed Remotion plans."""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from .edit_skills import SKILLS

_CATALOG = Path(__file__).resolve().parents[2] / "shared" / "edit-library.json"
# Seconds between eligible phrases, preferred entrance, duration multiplier.
_PACES = {"slow": (7.0, "trace", 1.15), "balanced": (4.6, "drift", 1.0), "fast": (2.8, "snap", 0.85)}
_NUMBER = re.compile(r"\d")


@lru_cache(maxsize=1)
def catalog() -> list[dict[str, Any]]:
    """The shared catalog is immutable by convention, including its keyword lists."""
    return json.loads(_CATALOG.read_text(encoding="utf-8"))


def _tokens(text: str) -> set[str]:
    # Splitting at punctuation instead of matching ASCII words preserves combining marks.
    return set(re.split(r"[\s.,!?…:;()\[\]/'’\"–—·_-]+", text.casefold())) - {""}


def search_library(query: str, limit: int = 12) -> list[dict[str, Any]]:
    """Rank reference cards by keyword, visual intent and direction."""
    terms = _tokens(query)
    scored = []
    for entry in catalog():
        match = len(terms.intersection(entry["keywords"]))
        title = len(terms & _tokens(entry["name"] + " " + entry["id"]))
        detail = len(terms & _tokens(entry["direction"] + " " + entry["intent"]))
        score = 5 * title + 3 * match + detail
        if score or not terms:
            scored.append((score, entry))
    scored.sort(key=lambda row: row[0], reverse=True)
    return [entry for _, entry in scored[:max(0, limit)]]


def _choose(text: str, preferred: str, previous: str, index: int) -> dict[str, Any]:
    terms = _tokens(text)
    if "%" in text:
        terms.add("percentage")
    elif any(symbol in text for symbol in "$€£₹"):
        terms.add("price")
    elif _NUMBER.search(text):
        terms.add("numbers")
    fallback = ("idea", "quote", "chapter", "target")[index % 4]
    # Vary entrance and foley even when a recurring theme wins consecutive matches.
    alternatives = {"trace": ("trace", "fold", "iris"), "drift": ("drift", "trace", "fold", "iris"),
                    "snap": ("snap", "iris", "drift")}[preferred]
    entrance = alternatives[index % len(alternatives)]

    def rank(item):
        # Prefer a semantic match over novelty, then alternate the choreography.
        score = len(terms.intersection(item["keywords"]))
        return (score, item["family"] != previous, item["family"] == fallback,
                item["motion"] == entrance)

    return max(catalog(), key=rank)


def plan_library(document: Mapping[str, Any], brief: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Bind accents to spoken words of the *edited* timeline. No provider calls."""
    creative = brief.get("creative")
    if not isinstance(creative, Mapping):
        return []
    selection = creative.get("motion", "auto")
    if selection == "off":
        return []
    fixed = next((item for item in catalog() if item["id"] == selection), None)
    if selection != "auto" and not fixed:
        return []
    duration = float(document.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        return []
    overrides = (document.get("meta") or {}).get("style_overrides") or {}
    plan = next((overrides[k] for k in SKILLS if isinstance(overrides.get(k), Mapping)
                 and overrides[k].get("runs")), None)
    if not plan:
        return []
    spacing, preferred, stretch = _PACES.get(str(creative.get("pace")), _PACES["balanced"])
    color = str(creative.get("color", ""))
    words = plan.get("words") or []
    if not words and fixed:
        # Older saved plans can omit word timings. Respect the editor's explicit
        # choice at run boundaries without inventing a transcript.
        words = [{"text": run.get("hero_label") or run.get("title") or run.get("hero_word"),
                  "start": run.get("t0", 0)}
                 for run in plan["runs"] if run.get("hero_label") or run.get("title") or run.get("hero_word")]
    cues = []
    previous = ""
    cursor = 0
    next_at = 0.0
    for run in plan["runs"]:
        begin = max(0.0, float(run.get("t0", 0)))
        stop = min(duration, float(run.get("t1", duration)))
        if stop <= next_at:
            continue
        while cursor < len(words) and words[cursor]["start"] < max(next_at, begin):
            cursor += 1
        while cursor < len(words) and words[cursor]["start"] < stop:
            start = float(words[cursor]["start"])
            phrase = []
            while cursor < len(words) and words[cursor]["start"] < min(stop, start + 2.5) and len(phrase) < 7:
                phrase.append(str(words[cursor]["text"]))
                cursor += 1
            text = " ".join(phrase).strip()
            if not text:
                continue
            # Preserve complete words; never generate new statistics or quotes.
            item = fixed or _choose(text, preferred, previous, len(cues))
            end = min(stop, start + item["duration"] * stretch)
            if end - start < min(0.8, duration) and (cues or not fixed):
                continue
            short = text if len(text) <= 24 else text[:25].rsplit(" ", 1)[0][:24]
            cues.append({
                "id": item["id"], "text": short, "start": round(start, 4), "end": min(duration, round(end, 4)),
                "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else item["color"],
                "sound": "none" if creative.get("sound") == "off" else item["sound"],
            })
            previous = item["family"]
            next_at = start + spacing
            while cursor < len(words) and words[cursor]["start"] < next_at:
                cursor += 1
    return cues
