#!/usr/bin/env python3
"""Exclusive caption identity for a RelatiV clip.

The default caption provider keeps every spoken word and emphasises the longest
one. That is accurate, but it makes every clip feel the same. This module adds
an editorial layer that is deterministic and local:

* removes filler words ("um", "you know", "basically", ...);
* scores each remaining word for specificity (numbers, money, names, rare
  terms, the clip's own signature vocabulary) instead of "longest";
* never emphasises generic hype words;
* derives a per-clip visual identity from the clip id + transcript: accent
  palette, caption centre, entrance animation and a small grade variation;
* writes the identity into ``meta.style_overrides`` (a schema-safe field) so
  the same ``edit.json`` drives the preview and the final render;
* audits the result for filler, generic emphasis, timing and signature terms.

Two ways to use it
------------------

1. Post-process an existing document (also applies the visual identity)::

       .venv_edit/bin/python scripts/caption_identity.py \\
           --edit-json cache/edit.json --transcript transcript.json \\
           --out cache/edit.exclusive.json

2. Use it as the captions provider in the edit stage::

       from scripts.caption_identity import exclusive_captions
       run_edit_stages(clip, providers=Providers(captions=exclusive_captions), ...)

The provider only replaces caption groups; use the CLI (or call
:func:`apply_to_document`) when you also want the per-clip visual overrides.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE_PATH = ROOT / "templates" / "caption_voices" / "exclusive.json"
ALLOWED_STYLES = {"p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"}

DEFAULT_PROFILE: dict[str, Any] = {
    "name": "exclusive",
    "version": 1,
    "max_words": 3,
    "min_display_s": 0.25,
    "max_group_s": 2.0,
    "gap_s": 0.55,
    "drop_generic_groups": True,
    "filler_words": [
        "um",
        "uh",
        "erm",
        "hmm",
        "basically",
        "literally",
        "actually",
        "honestly",
        "obviously",
        "just",
        "really",
        "very",
        "kind of",
        "sort of",
        "you know",
        "i mean",
        "at the end of the day",
        "to be honest",
    ],
    "generic_phrases": [
        "wait for it",
        "watch this",
        "you won't believe",
        "mind blown",
        "game changer",
        "let's go",
        "no way",
        "this is crazy",
        "trust me",
        "here's the thing",
        "the truth is",
        "nobody talks about",
        "secret sauce",
    ],
    "generic_emphasis": [
        "this",
        "that",
        "these",
        "those",
        "it",
        "thing",
        "things",
        "stuff",
        "people",
        "everyone",
        "nobody",
        "video",
        "clip",
        "content",
        "crazy",
        "insane",
        "wild",
        "amazing",
        "epic",
        "shocking",
        "secret",
        "truth",
        "wait",
        "literally",
        "actually",
        "really",
        "very",
    ],
    "stopwords": [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "she",
        "so",
        "that",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "was",
        "we",
        "were",
        "with",
        "you",
        "your",
    ],
    "signature_words": [],
    "palette": ["#FFE45E", "#38BDF8", "#FF6B6B", "#A78BFA", "#34D399", "#F472B6"],
    "anim_pool": ["pop", "swipe_up", "bounce_scale", "blur_scale"],
    "y_center_range": [60, 68],
    "grade": {
        "brightness": [0.98, 1.04],
        "contrast": [1.0, 1.08],
        "saturate": [0.94, 1.06],
    },
}

_PUNCT_EDGE = "\"'“”‘’()[]{}<>.,;:!?—–"


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    out = {key: copy.deepcopy(value) for key, value in base.items()}
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_profile(path: str | Path | None = None) -> dict[str, Any]:
    """Load a profile, merging it over the built-in exclusive defaults."""
    candidate: Path | None
    if path:
        candidate = Path(str(path)).expanduser()
    else:
        env = os.environ.get("CAPTION_PROFILE", "").strip()
        candidate = Path(env).expanduser() if env else DEFAULT_PROFILE_PATH
    raw: dict[str, Any] = {}
    if candidate and candidate.is_file():
        try:
            value = json.loads(candidate.read_text())
            if isinstance(value, Mapping):
                raw = dict(value)
        except (OSError, json.JSONDecodeError):
            raw = {}
    profile = _deep_merge(DEFAULT_PROFILE, raw)
    for key in (
        "filler_words",
        "generic_phrases",
        "generic_emphasis",
        "stopwords",
        "signature_words",
        "palette",
        "anim_pool",
    ):
        if not isinstance(profile.get(key), list):
            profile[key] = list(DEFAULT_PROFILE[key])
    profile["filler_phrases"] = sorted(
        {str(item).strip().lower() for item in profile["filler_words"] if str(item).strip()},
        key=lambda item: (-len(item.split()), item),
    )
    profile["generic_phrase_list"] = [
        str(item).strip().lower() for item in profile["generic_phrases"] if str(item).strip()
    ]
    profile["generic_emphasis_set"] = {
        str(item).strip().lower() for item in profile["generic_emphasis"] if str(item).strip()
    }
    profile["stopword_set"] = {
        str(item).strip().lower() for item in profile["stopwords"] if str(item).strip()
    }
    profile["signature_set"] = {
        str(item).strip().lower() for item in profile["signature_words"] if str(item).strip()
    }
    return profile


# --------------------------------------------------------------------------- #
# Transcript normalisation
# --------------------------------------------------------------------------- #


def _clean_word(token: Any) -> str:
    text = str(token or "").strip()
    text = text.strip(_PUNCT_EDGE)
    text = re.sub(r"^[\-–—]+", "", text).strip()
    text = re.sub(r"[.,;:!?]+$", "", text).strip()
    return text


def _word_interval(raw: Mapping[str, Any]) -> tuple[float, float] | None:
    try:
        t0 = float(raw.get("t0", raw.get("start", 0.0)) or 0.0)
        t1 = float(raw.get("t1", raw.get("end", 0.0)) or 0.0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(t0) or not math.isfinite(t1) or t1 <= t0:
        return None
    return t0, t1


def transcript_words(transcript: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Return clean ``{w,t0,t1}`` words from Whisper or YouTube transcripts."""
    if not isinstance(transcript, Mapping):
        return []
    words: list[dict[str, Any]] = []
    raw_words = transcript.get("words")
    if isinstance(raw_words, list):
        for raw in raw_words:
            if not isinstance(raw, Mapping):
                continue
            interval = _word_interval(raw)
            token = _clean_word(raw.get("word") or raw.get("w"))
            if token and interval:
                words.append({"w": token, "t0": interval[0], "t1": interval[1]})
    if not words:
        for segment in transcript.get("segments") or []:
            if not isinstance(segment, Mapping):
                continue
            segment_words = segment.get("words")
            if isinstance(segment_words, list):
                for raw in segment_words:
                    if not isinstance(raw, Mapping):
                        continue
                    interval = _word_interval(raw)
                    token = _clean_word(raw.get("word") or raw.get("w"))
                    if token and interval:
                        words.append({"w": token, "t0": interval[0], "t1": interval[1]})
            elif segment.get("text"):
                tokens = [token for token in str(segment["text"]).split() if _clean_word(token)]
                if not tokens:
                    continue
                try:
                    start = float(segment.get("start", 0.0) or 0.0)
                    end = float(segment.get("end", start) or start)
                except (TypeError, ValueError):
                    continue
                span = max(0.1, end - start)
                weight = sum(max(2, len(token)) for token in tokens) or 1
                cursor = start
                for token in tokens:
                    step = span * max(2, len(token)) / weight
                    words.append(
                        {
                            "w": _clean_word(token),
                            "t0": cursor,
                            "t1": min(end, cursor + step),
                        }
                    )
                    cursor += step
    words = [word for word in words if word["w"]]
    words.sort(key=lambda item: (item["t0"], item["t1"]))
    return words


def words_from_document(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for caption in document.get("captions") or []:
        if not isinstance(caption, Mapping):
            continue
        for raw in caption.get("words") or []:
            if not isinstance(raw, Mapping):
                continue
            interval = _word_interval(raw)
            token = _clean_word(raw.get("w") or raw.get("word"))
            if token and interval:
                words.append({"w": token, "t0": interval[0], "t1": interval[1]})
    words.sort(key=lambda item: (item["t0"], item["t1"]))
    return words


# --------------------------------------------------------------------------- #
# Filler removal / grouping
# --------------------------------------------------------------------------- #


def _phrase_at(words: Sequence[Mapping[str, Any]], index: int, phrase: str) -> bool:
    parts = phrase.split()
    if index + len(parts) > len(words):
        return False
    for offset, part in enumerate(parts):
        if _clean_word(words[index + offset]["w"]).lower() != part:
            return False
    return True


def strip_fillers(
    words: Sequence[Mapping[str, Any]], profile: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Drop filler tokens/phrases without changing the remaining timings."""
    phrases = list(profile.get("filler_phrases") or [])
    kept: list[dict[str, Any]] = []
    index = 0
    while index < len(words):
        matched = next((phrase for phrase in phrases if _phrase_at(words, index, phrase)), None)
        if matched:
            index += len(matched.split())
            continue
        current = dict(words[index])
        # A stutter ("I I think") is visual noise; keep the first instance.
        if kept:
            lower = _clean_word(current["w"]).lower()
            previous = _clean_word(kept[-1]["w"]).lower()
            if lower == previous and current["t0"] - kept[-1]["t1"] <= 0.20:
                index += 1
                continue
        kept.append(current)
        index += 1
    return kept or [dict(word) for word in words]


def _specificity(
    token: str,
    *,
    index: int,
    frequency: Mapping[str, int],
    used: Mapping[str, int],
    profile: Mapping[str, Any],
) -> float:
    cleaned = _clean_word(token)
    lower = cleaned.lower()
    if not cleaned:
        return -99.0
    score = 0.0
    if lower in profile["signature_set"]:
        score += 12.0
    if any(character.isdigit() for character in cleaned):
        score += 8.0
    if re.search(r"[$€£%#@]", cleaned):
        score += 7.0
    if cleaned[:1].isupper() and lower not in profile["stopword_set"]:
        score += 4.0
    if len(cleaned) >= 8:
        score += 3.0
    elif len(cleaned) >= 6 and lower not in profile["stopword_set"]:
        score += 2.0
    if frequency.get(lower, 0) == 1:
        score += 2.0
    if lower in profile["generic_emphasis_set"]:
        score -= 12.0
    if lower in profile["stopword_set"]:
        score -= 8.0
    if lower in {"thing", "things", "stuff", "people", "video", "clip", "content"}:
        score -= 4.0
    if index == 0 and lower in {"this", "that", "it", "the", "a", "an"}:
        score -= 2.0
    if used.get(lower, 0) >= 2:
        score -= 3.0
    return score


def build_captions(
    words: Sequence[Mapping[str, Any]],
    *,
    duration: float,
    clip_id: str,
    style: str = "p1",
    profile: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Group clean words into 1-3 word captions with specific emphasis."""
    profile = profile or load_profile()
    duration = max(0.0, float(duration or 0.0))
    cleaned = [
        {"w": _clean_word(word["w"]), "t0": max(0.0, float(word["t0"])), "t1": float(word["t1"])}
        for word in words
        if _clean_word(word.get("w"))
    ]
    cleaned = [word for word in cleaned if word["t1"] > word["t0"] and word["t0"] < duration]
    if not cleaned:
        return []
    cleaned = strip_fillers(cleaned, profile)
    cleaned = [
        word for word in cleaned if word["t0"] < duration and word["t1"] > 0
    ]
    for word in cleaned:
        word["t0"] = max(0.0, min(duration, word["t0"]))
        word["t1"] = max(word["t0"] + 0.01, min(duration, word["t1"]))
    if not cleaned:
        return []

    frequency: dict[str, int] = {}
    for word in cleaned:
        lower = _clean_word(word["w"]).lower()
        frequency[lower] = frequency.get(lower, 0) + 1

    max_words = max(1, int(profile.get("max_words") or 3))
    gap_s = max(0.0, float(profile.get("gap_s") or 0.55))
    max_group_s = max(0.5, float(profile.get("max_group_s") or 2.0))
    min_display = max(0.05, float(profile.get("min_display_s") or 0.25))
    anims = list(profile.get("anim_pool") or ["pop"])

    groups: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        if not current:
            return
        t0 = max(0.0, current[0]["t0"])
        t1 = min(duration, max(word["t1"] for word in current))
        if t1 - t0 < min_display:
            t1 = min(duration, t0 + min_display)
        if t1 - t0 < min_display - 1e-6:
            current.clear()
            return
        text = " ".join(word["w"] for word in current)
        digest = hashlib.sha256(f"{clip_id}:{t0:.3f}:{text}".encode("utf-8")).hexdigest()
        anim = anims[int(digest[:8], 16) % len(anims)] if anims else "pop"
        groups.append(
            {
                "t0": round(t0, 3),
                "t1": round(t1, 3),
                "words": [
                    {
                        "w": word["w"],
                        "t0": round(max(t0, word["t0"]), 3),
                        "t1": round(min(t1, word["t1"]), 3),
                    }
                    for word in current
                ],
                "emphasis": [],
                "anim": anim,
                "style": style,
            }
        )
        current.clear()

    for word in cleaned:
        if current:
            gap = word["t0"] - current[-1]["t1"]
            span = word["t1"] - current[0]["t0"]
            if gap > gap_s or len(current) >= max_words or span > max_group_s:
                flush()
        current.append(word)
    flush()

    # Reconcile any overlap introduced by extending a too-short last word.
    previous_end = 0.0
    reconciled: list[dict[str, Any]] = []
    for group in groups:
        group["t0"] = max(group["t0"], previous_end)
        if group["t1"] <= group["t0"] + 1e-6:
            continue
        previous_end = group["t1"]
        reconciled.append(group)

    # A caption that only says "WAIT FOR IT" is exactly the generic chrome this
    # layer exists to remove. Drop pure hype groups; keep at least one caption.
    if bool(profile.get("drop_generic_groups", True)):
        generic_phrases = set(profile.get("generic_phrase_list") or [])
        generic_words = set(profile["generic_emphasis_set"])
        stopwords = set(profile["stopword_set"])

        def _is_generic_group(group: Mapping[str, Any]) -> bool:
            lower_words = [_clean_word(word.get("w") or "").lower() for word in group.get("words") or []]
            lower_words = [word for word in lower_words if word]
            phrase = " ".join(lower_words)
            if phrase in generic_phrases:
                return True
            return bool(lower_words) and all(
                word in generic_words or word in stopwords for word in lower_words
            )

        specific = [group for group in reconciled if not _is_generic_group(group)]
        if specific:
            reconciled = specific

    used_emphasis: dict[str, int] = {}
    for group in reconciled:
        scores = [
            _specificity(
                word["w"],
                index=index,
                frequency=frequency,
                used=used_emphasis,
                profile=profile,
            )
            for index, word in enumerate(group["words"])
        ]
        best_index = max(range(len(scores)), key=lambda index: scores[index]) if scores else -1
        if best_index >= 0 and scores[best_index] > 2.0:
            token = group["words"][best_index]["w"]
            group["emphasis"] = [best_index]
            lower = _clean_word(token).lower()
            used_emphasis[lower] = used_emphasis.get(lower, 0) + 1
    return reconciled


# --------------------------------------------------------------------------- #
# Per-clip visual identity
# --------------------------------------------------------------------------- #


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _seeded_range(digest: str, low: float, high: float, offset: int = 0) -> float:
    if high <= low:
        return low
    span = high - low
    fraction = int(digest[offset : offset + 8] or "0", 16) / 0xFFFFFFFF
    return round(low + span * fraction, 4)


def visual_identity(
    clip_id: str,
    text: str,
    profile: Mapping[str, Any],
    *,
    style: str = "p1",
) -> dict[str, Any]:
    """Return deterministic per-clip palette/placement/grade overrides."""
    digest = _digest(str(clip_id), str(text)[:4000], str(profile.get("name") or "exclusive"))
    palette = list(profile.get("palette") or DEFAULT_PROFILE["palette"])
    index = int(digest[:8], 16) % len(palette)
    accent = palette[index]
    secondary = palette[(index + 2) % len(palette)] if len(palette) > 1 else accent
    if secondary == accent and len(palette) > 1:
        secondary = palette[(index + 1) % len(palette)]
    anims = list(profile.get("anim_pool") or DEFAULT_PROFILE["anim_pool"])
    anim = anims[int(digest[8:16], 16) % len(anims)] if anims else "pop"
    y_low, y_high = profile.get("y_center_range") or DEFAULT_PROFILE["y_center_range"]
    grade = profile.get("grade") or DEFAULT_PROFILE["grade"]
    y_center = int(round(_seeded_range(digest, float(y_low), float(y_high), 16)))
    brightness = _seeded_range(digest, *grade.get("brightness", [1.0, 1.0]), 24)
    contrast = _seeded_range(digest, *grade.get("contrast", [1.0, 1.0]), 32)
    saturate = _seeded_range(digest, *grade.get("saturate", [1.0, 1.0]), 40)
    identity = {
        "profile": str(profile.get("name") or "exclusive"),
        "version": int(profile.get("version") or 1),
        "fingerprint": digest[:12],
        "accent": accent,
        "secondary": secondary,
        "anim": anim,
        "y_center_pct": y_center,
    }
    overrides: dict[str, Any] = {
        "emphasis": {"colors": [accent, secondary]},
        "position": {"y_center_pct": y_center},
        "anim": {"in": anim},
        "grade": {
            "brightness": brightness,
            "contrast": contrast,
            "saturate": saturate,
        },
        "caption_identity": identity,
    }
    if style == "p3":
        overrides["callout"] = {"colors": [accent, secondary]}
    return {"identity": identity, "overrides": overrides}


# --------------------------------------------------------------------------- #
# Audit + document application
# --------------------------------------------------------------------------- #


def audit_document(
    document: Mapping[str, Any], profile: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    profile = profile or load_profile()
    captions = [caption for caption in document.get("captions") or [] if isinstance(caption, Mapping)]
    text = " ".join(
        str(word.get("w") or "")
        for caption in captions
        for word in caption.get("words") or []
        if isinstance(word, Mapping)
    )
    lower_text = f" {text.lower()} "
    filler_hits: list[str] = []
    for phrase in profile.get("filler_phrases") or []:
        if f" {phrase} " in lower_text:
            filler_hits.append(phrase)
    generic_spoken = [
        phrase for phrase in profile.get("generic_phrase_list") or [] if f" {phrase} " in lower_text
    ]
    emphasis_terms = [
        str(caption["words"][index].get("w") or "")
        for caption in captions
        for index in caption.get("emphasis") or []
        if isinstance(index, int) and 0 <= index < len(caption.get("words") or [])
    ]
    generic_emphasis = [
        term
        for term in emphasis_terms
        if _clean_word(term).lower() in profile["generic_emphasis_set"]
    ]
    signature_hits = [
        term for term in emphasis_terms if _clean_word(term).lower() in profile["signature_set"]
    ]
    timing_issues: list[str] = []
    previous_end = 0.0
    for index, caption in enumerate(captions):
        try:
            t0 = float(caption.get("t0", 0.0))
            t1 = float(caption.get("t1", 0.0))
        except (TypeError, ValueError):
            timing_issues.append(f"caption[{index}] has non-numeric bounds")
            continue
        if t1 <= t0:
            timing_issues.append(f"caption[{index}] has t1 <= t0")
        if t1 - t0 < float(profile.get("min_display_s") or 0.25) - 0.01:
            timing_issues.append(f"caption[{index}] is shorter than the minimum display")
        if t0 < previous_end - 0.01:
            timing_issues.append(f"caption[{index}] overlaps the previous group")
        previous_end = max(previous_end, t1)
    repeated_emphasis = [
        term for term in set(emphasis_terms) if emphasis_terms.count(term) > 2
    ]
    unique_terms = [
        word
        for word in {
            _clean_word(word.get("w") or "")
            for caption in captions
            for word in caption.get("words") or []
            if isinstance(word, Mapping)
        }
        if len(word) >= 6
    ]
    passed = not filler_hits and not generic_emphasis and not timing_issues
    score = 100.0
    score -= 12 * len(filler_hits)
    score -= 10 * len(generic_emphasis)
    score -= 6 * len(timing_issues)
    score -= 3 * len(repeated_emphasis)
    score += min(12, 2 * len(signature_hits))
    return {
        "passed": passed,
        "score": max(0, min(100, round(score))),
        "caption_count": len(captions),
        "filler_hits": filler_hits[:12],
        "generic_spoken": generic_spoken[:12],
        "generic_emphasis": generic_emphasis[:12],
        "emphasis_terms": emphasis_terms[:24],
        "signature_hits": signature_hits[:12],
        "repeated_emphasis": repeated_emphasis[:12],
        "timing_issues": timing_issues[:12],
        "unique_terms": sorted(unique_terms)[:24],
    }


def _document_style(document: Mapping[str, Any], override: str | None) -> str:
    if override in ALLOWED_STYLES:
        return str(override)
    explicit = document.get("style")
    if isinstance(explicit, str) and explicit in ALLOWED_STYLES:
        return explicit
    for caption in document.get("captions") or []:
        if isinstance(caption, Mapping) and caption.get("style") in ALLOWED_STYLES:
            return str(caption["style"])
    return "p1"


def apply_to_document(
    document: Mapping[str, Any],
    *,
    transcript: Mapping[str, Any] | None = None,
    profile: Mapping[str, Any] | None = None,
    style: str | None = None,
    visual: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Replace captions and (optionally) add per-clip visual overrides."""
    profile = profile or load_profile()
    out = copy.deepcopy(dict(document))
    chosen_style = _document_style(out, style)
    duration = float(out.get("duration") or 0.0)
    words = transcript_words(transcript) if transcript else []
    if not words:
        words = words_from_document(out)
    if duration <= 0 and words:
        duration = max(word["t1"] for word in words)
    if duration <= 0:
        raise ValueError("document has no positive duration")
    clip_id = str(out.get("clip_id") or "clip")
    captions = build_captions(
        words,
        duration=duration,
        clip_id=clip_id,
        style=chosen_style,
        profile=profile,
    )
    if not captions:
        raise ValueError("no caption words found")
    out["captions"] = captions
    out["style"] = chosen_style
    if visual:
        text = " ".join(word["w"] for word in words)
        visual_data = visual_identity(clip_id, text, profile, style=chosen_style)
        meta = out.get("meta") if isinstance(out.get("meta"), Mapping) else {}
        meta = copy.deepcopy(dict(meta))
        overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
        meta["style_overrides"] = _deep_merge(
            dict(overrides), visual_data["overrides"]
        )
    else:
        meta = out.get("meta") if isinstance(out.get("meta"), Mapping) else {}
        meta = copy.deepcopy(dict(meta))
    audit = audit_document(out, profile)
    overrides = meta.setdefault("style_overrides", {})
    identity = dict(overrides.get("caption_identity") or {})
    identity["audit"] = audit
    overrides["caption_identity"] = identity
    meta.setdefault("schema_version", "1.0.0")
    meta.setdefault("hashes", {})
    out["meta"] = meta
    return out, audit


def exclusive_captions(clip: Any, transcript: Mapping[str, Any], style: str) -> list[dict[str, Any]]:
    """Provider compatible with ``edit_stages.Providers(captions=...)``."""
    profile = load_profile()
    duration = float(getattr(clip, "duration", 0.0) or 0.0)
    clip_id = str(getattr(clip, "clip_id", "clip"))
    words = transcript_words(transcript)
    if duration <= 0 and words:
        duration = max(word["t1"] for word in words)
    return build_captions(
        words,
        duration=duration,
        clip_id=clip_id,
        style=style,
        profile=profile,
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"error: cannot read {path}: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply a deterministic, per-clip exclusive caption identity.",
    )
    parser.add_argument("--edit-json", required=True, help="base edit.json to post-process")
    parser.add_argument("--transcript", help="optional transcript JSON (defaults to edit.json words)")
    parser.add_argument("--out", help="output edit.json (default: <stem>.exclusive.json)")
    parser.add_argument("--profile", help="caption voice profile JSON")
    parser.add_argument("--style", choices=sorted(ALLOWED_STYLES), help="override caption style")
    parser.add_argument("--no-visual", action="store_true", help="copy-only; keep the base visual style")
    parser.add_argument("--audit-only", action="store_true", help="audit without rewriting")
    parser.add_argument("--fail-on-generic", action="store_true", help="exit 1 when spoken generic phrases remain")
    parser.add_argument("--json", action="store_true", help="print the audit/result as JSON")
    args = parser.parse_args(argv)

    source = Path(args.edit_json).expanduser()
    document = _read_json(source)
    if not isinstance(document, Mapping):
        print("error: edit.json root must be an object", file=sys.stderr)
        return 1
    profile = load_profile(args.profile)
    transcript = _read_json(Path(args.transcript).expanduser()) if args.transcript else None

    if args.audit_only:
        audit = audit_document(document, profile)
        payload = {"ok": audit["passed"], "audit": audit}
        print(json.dumps(payload, indent=2) if args.json else _format_audit(audit))
        if not audit["passed"] or (args.fail_on_generic and audit["generic_spoken"]):
            return 1
        return 0

    try:
        result, audit = apply_to_document(
            document,
            transcript=transcript if isinstance(transcript, Mapping) else None,
            profile=profile,
            style=args.style,
            visual=not args.no_visual,
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    # Validate when the product schema is importable; a caption tool must not
    # write a document the renderer will reject.
    try:
        from schemas.edit import validate_edit_document

        errors = validate_edit_document(result)
        if errors:
            print("error: generated document is invalid:\n" + "\n".join(f"- {item}" for item in errors), file=sys.stderr)
            return 1
    except ImportError:
        pass

    target = Path(args.out).expanduser() if args.out else source.with_name(f"{source.stem}.exclusive.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n")
    payload = {
        "ok": audit["passed"],
        "source": str(source.resolve()),
        "out": str(target.resolve()),
        "style": result.get("style"),
        "profile": profile.get("name"),
        "fingerprint": (result.get("meta", {}).get("style_overrides", {}).get("caption_identity") or {}).get("fingerprint"),
        "audit": audit,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"wrote {target}")
        print(_format_audit(audit))
    if not audit["passed"] or (args.fail_on_generic and audit["generic_spoken"]):
        return 1
    return 0


def _format_audit(audit: Mapping[str, Any]) -> str:
    lines = [
        f"exclusive caption audit: {'PASS' if audit['passed'] else 'FAIL'}  score {audit['score']}",
        f"  captions {audit['caption_count']}  emphasis {audit['emphasis_terms'][:8]}",
        f"  filler {audit['filler_hits'] or 'none'}",
        f"  generic spoken {audit['generic_spoken'] or 'none'}",
        f"  generic emphasis {audit['generic_emphasis'] or 'none'}",
        f"  signature hits {audit['signature_hits'] or 'none'}",
        f"  timing {audit['timing_issues'] or 'clean'}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
