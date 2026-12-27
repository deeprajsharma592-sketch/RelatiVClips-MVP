"""Wave 2 (D2) two-stage Edit director: story beats -> feasible graphics.

Uses ``deepseek-v4.1-flash-1214`` via :mod:`backend.pipeline.edit_profiles`
when online credentials are available, or accepts an injected ``request_fn``
for deterministic offline testing.

Flow:
1. Extract story beats from transcript words/segments.
2. Propose graphic choices per beat (allowing plain ``speaker`` footage).
3. Validate evidence, units, negation, word anchors, asset ownership,
   mouth clearance, and whole-span matte coverage.
4. Repair at most one invalid decision locally; if still invalid, simplify
   to plain ``speaker`` footage so A-roll is always usable.
5. Apply learned creator taste rules (:mod:`backend.services.edit_taste`)
   so preferences carry across uploads.
"""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Callable, Mapping, Sequence

from ..services.edit_taste import apply_rules
from .edit_profiles import resolve_profile
from .graphics_catalog import (
    load_catalog,
    spec_class,
    spec_ids,
    validate_graphic_choice,
)

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\d+(?:[.,]\d+)?)\s*"
    r"(%|per\s*cent\b|percent\b|dollars?\b|usd\b|\$|x\b|k\b|m\b|b\b|ms\b|"
    r"seconds?\b|secs?\b|s\b|minutes?\b|mins?\b|min\b|hours?\b|hrs?\b)?",
    re.IGNORECASE,
)
_UNIT_ALIASES = {
    "percent": "%",
    "per cent": "%",
    "dollar": "$",
    "dollars": "$",
    "usd": "$",
    "second": "s",
    "seconds": "s",
    "sec": "s",
    "secs": "s",
    "minute": "min",
    "minutes": "min",
    "mins": "min",
    "hour": "hr",
    "hours": "hr",
    "hrs": "hr",
}
_NEGATION_RE = re.compile(r"\b(not|never|no\s+longer|don't|doesn't|didn't|isn't|aren't|won't|can't|cannot|zero|without)\b", re.IGNORECASE)
_NON_REPAIRABLE = frozenset({"missing_evidence", "unit_mismatch", "negated_claim", "foreign_asset"})


def _normalize_unit(raw: Any) -> str:
    unit = " ".join(str(raw or "").lower().split())
    return _UNIT_ALIASES.get(unit, unit)


def _extract_numbers_and_units(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for match in _NUMBER_RE.finditer(text or ""):
        num = match.group(1).replace(",", "")
        unit = _normalize_unit(match.group(2) or "")
        found.append((num, unit))
    return found


def extract_story_beats(
    transcript: Mapping[str, Any],
    *,
    duration: float | None = None,
    max_pause_s: float = 0.6,
) -> list[dict[str, Any]]:
    """Segment a transcript into ordered story beats with word IDs and evidence cues."""
    raw_segments = transcript.get("segments") or []
    flat_words: list[dict[str, Any]] = []
    for seg_idx, seg in enumerate(raw_segments):
        if not isinstance(seg, Mapping):
            continue
        seg_words = seg.get("words") or []
        if seg_words:
            for w_idx, w in enumerate(seg_words):
                if isinstance(w, Mapping):
                    flat_words.append({
                        "id": str(w.get("id") or f"w_{seg_idx}_{w_idx}"),
                        "w": str(w.get("w") or w.get("word") or w.get("text") or "").strip(),
                        "t0": float(w.get("t0") if w.get("t0") is not None else w.get("start", 0.0)),
                        "t1": float(w.get("t1") if w.get("t1") is not None else w.get("end", 0.0)),
                    })
        elif seg.get("text"):
            flat_words.append({
                "id": str(seg.get("id") or f"seg_{seg_idx}"),
                "w": str(seg.get("text") or "").strip(),
                "t0": float(seg.get("t0") if seg.get("t0") is not None else seg.get("start", 0.0)),
                "t1": float(seg.get("t1") if seg.get("t1") is not None else seg.get("end", 0.0)),
            })

    if not flat_words and transcript.get("words"):
        for w_idx, w in enumerate(transcript["words"]):
            if isinstance(w, Mapping):
                flat_words.append({
                    "id": str(w.get("id") or f"w_{w_idx}"),
                    "w": str(w.get("w") or w.get("word") or w.get("text") or "").strip(),
                    "t0": float(w.get("t0") if w.get("t0") is not None else w.get("start", 0.0)),
                    "t1": float(w.get("t1") if w.get("t1") is not None else w.get("end", 0.0)),
                })

    if not flat_words:
        return []

    beats: list[dict[str, Any]] = []
    bucket: list[dict[str, Any]] = [flat_words[0]]
    for word in flat_words[1:]:
        prev = bucket[-1]
        gap = word["t0"] - prev["t1"]
        ends_sentence = prev["w"].endswith((".", "!", "?"))
        if gap >= max_pause_s or ends_sentence or len(bucket) >= 14:
            beats.append(_build_beat(len(beats), bucket, duration))
            bucket = [word]
        else:
            bucket.append(word)
    if bucket:
        beats.append(_build_beat(len(beats), bucket, duration))
    return beats


def _build_beat(index: int, words: list[dict[str, Any]], duration: float | None) -> dict[str, Any]:
    t0 = max(0.0, float(words[0]["t0"]))
    t1 = max(t0 + 0.1, float(words[-1]["t1"]))
    if duration is not None:
        t1 = min(float(duration), t1)
    text = " ".join(w["w"] for w in words if w["w"]).strip()
    numbers = _extract_numbers_and_units(text)
    negated = bool(_NEGATION_RE.search(text))
    role = "hook" if index == 0 else ("proof" if numbers else "plain")
    return {
        "beat_id": f"beat_{index}",
        "t0": round(t0, 4),
        "t1": round(t1, 4),
        "text": text,
        "word_ids": [w["id"] for w in words],
        "numbers": numbers,
        "negated": negated,
        "role": role,
    }


def validate_beat_decision(
    decision: Mapping[str, Any],
    *,
    beat: Mapping[str, Any],
    document: Mapping[str, Any],
    owned_assets: Sequence[str] = (),
    face_boxes: Sequence[tuple[float, float, float, float]] = (),
    mouth_boxes: Sequence[tuple[float, float, float, float]] = (),
    snapshot: Mapping[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate one D2 beat decision against evidence, units, negation, anchors, assets, mouth, and matte."""
    kind = str(decision.get("kind") or "speaker")
    spec_id = decision.get("spec_id")
    if kind == "speaker" or not spec_id:
        return True, []

    errors: list[str] = []
    catalog = snapshot or load_catalog()
    if spec_id not in spec_ids(catalog):
        return False, [f"unknown_spec:{spec_id}"]

    # 1. Asset ownership
    asset_id = decision.get("asset_id")
    if asset_id and str(asset_id) not in set(owned_assets):
        errors.append("foreign_asset")

    # 2. Evidence & units
    stat_val = decision.get("stat_value")
    stat_unit = _normalize_unit(decision.get("stat_unit"))
    beat_numbers = _extract_numbers_and_units(str(beat.get("text") or ""))
    if stat_val is not None:
        val_norm = str(stat_val).replace(",", "").strip()
        if not any(num == val_norm for num, _ in beat_numbers):
            errors.append("missing_evidence")
        elif stat_unit and not any(num == val_norm and unit == stat_unit for num, unit in beat_numbers):
            errors.append("unit_mismatch")
    elif "stat" in str(spec_id) and not beat_numbers:
        errors.append("missing_evidence")

    # 3. Negation
    if bool(beat.get("negated")) and ("stat" in str(spec_id) or "proof" in str(spec_id)):
        if not bool(decision.get("negated")):
            errors.append("negated_claim")

    # 4. Word anchors
    anchor_id = decision.get("anchor_word_id")
    if anchor_id and str(anchor_id) not in set(beat.get("word_ids") or ()):
        errors.append("invalid_word_anchor")

    # 5 & 6. Mouth clearance + whole-span matte coverage via graphics_catalog
    t0 = float(decision.get("t0") if decision.get("t0") is not None else beat["t0"])
    t1 = float(decision.get("t1") if decision.get("t1") is not None else beat["t1"])
    resolved_kind = spec_class(str(spec_id), catalog)
    safe_area = (0.06, 0.06, 0.88, 0.72)
    face_box = face_boxes[0] if face_boxes else None
    mouth_box = mouth_boxes[0] if mouth_boxes else None
    ok, reason = validate_graphic_choice(
        str(spec_id),
        resolved_kind,
        face_box,
        safe_area,
        mouth_box,
        doc=document,
        t0=t0,
        t1=t1,
    )
    if not ok and reason:
        errors.append(reason)
    elif resolved_kind == "overlay" and mouth_box is not None:
        anchor = str(decision.get("anchor") or "bottom")
        mx, my, mw, mh = mouth_box
        if anchor == "bottom" and (my + mh) > 0.70:
            errors.append("mouth_overlap")
        elif anchor == "top" and my < 0.25:
            errors.append("mouth_overlap")

    return len(errors) == 0, errors


def repair_or_simplify_decision(
    decision: Mapping[str, Any],
    *,
    beat: Mapping[str, Any],
    document: Mapping[str, Any],
    owned_assets: Sequence[str] = (),
    face_boxes: Sequence[tuple[float, float, float, float]] = (),
    mouth_boxes: Sequence[tuple[float, float, float, float]] = (),
    snapshot: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], bool, list[str]]:
    """Validate, attempt at most one local repair, or simplify to plain ``speaker``."""
    ok, errors = validate_beat_decision(
        decision,
        beat=beat,
        document=document,
        owned_assets=owned_assets,
        face_boxes=face_boxes,
        mouth_boxes=mouth_boxes,
        snapshot=snapshot,
    )
    if ok:
        return dict(decision), False, []

    if any(err in _NON_REPAIRABLE for err in errors):
        return _speaker_fallback(beat, reasons=errors), False, errors

    candidate = dict(decision)
    if "invalid_word_anchor" in errors and beat.get("word_ids"):
        candidate["anchor_word_id"] = beat["word_ids"][0]
    if "matte_required" in errors:
        # Downgrade a backdrop without full-span matte to a safe overlay if text exists.
        candidate["spec_id"] = "gfx_lower_third" if "gfx_lower_third" in spec_ids(snapshot) else None
        candidate["kind"] = "overlay" if candidate["spec_id"] else "speaker"
    if "mouth_overlap" in errors or "outside_safe_area" in errors:
        current_anchor = str(candidate.get("anchor") or "bottom")
        candidate["anchor"] = "top" if current_anchor == "bottom" else "bottom"

    repaired_ok, repaired_errors = validate_beat_decision(
        candidate,
        beat=beat,
        document=document,
        owned_assets=owned_assets,
        face_boxes=face_boxes,
        mouth_boxes=mouth_boxes,
        snapshot=snapshot,
    )
    if repaired_ok:
        candidate["repaired"] = True
        return candidate, True, []
    return _speaker_fallback(beat, reasons=repaired_errors or errors), False, repaired_errors or errors


def _speaker_fallback(beat: Mapping[str, Any], *, reasons: Sequence[str]) -> dict[str, Any]:
    return {
        "beat_id": beat["beat_id"],
        "t0": beat["t0"],
        "t1": beat["t1"],
        "kind": "speaker",
        "spec_id": None,
        "fallback_reasons": list(reasons),
    }


def _heuristic_beat_proposals(beats: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    proposals: list[dict[str, Any]] = []
    for beat in beats:
        if beat.get("numbers") and not beat.get("negated"):
            num, unit = beat["numbers"][0]
            proposals.append({
                "beat_id": beat["beat_id"],
                "t0": beat["t0"],
                "t1": beat["t1"],
                "kind": "overlay",
                "spec_id": "gfx_kinetic_stat",
                "stat_value": num,
                "stat_unit": unit,
                "text": f"{num}{unit}",
                "anchor": "bottom",
                "anchor_word_id": beat["word_ids"][0] if beat.get("word_ids") else None,
            })
        else:
            proposals.append({
                "beat_id": beat["beat_id"],
                "t0": beat["t0"],
                "t1": beat["t1"],
                "kind": "speaker",
                "spec_id": None,
            })
    return proposals


def _build_d2_prompt(
    beats: Sequence[Mapping[str, Any]],
    available_specs: Sequence[str],
    brief: Mapping[str, Any] | None = None,
) -> str:
    lines = [
        "You are the RelatiV Edit director. Given story beats, choose feasible graphics "
        "or plain 'speaker' footage. Never invent numbers, units, or foreign assets.",
        f"Allowed spec_ids: {json.dumps(list(available_specs))}",
        f"Beats: {json.dumps(list(beats), ensure_ascii=False)}",
    ]
    if isinstance(brief, Mapping):
        direction = " ".join(str(brief.get("prompt") or "").split())[:800]
        if direction:
            lines.append(
                "Creator direction (follow unless it breaks the evidence or safety rules): "
                + direction
            )
        reference = brief.get("reference_url")
        if isinstance(reference, str) and reference.strip():
            lines.append("Reference cut to match in energy and pacing: " + reference.strip()[:300])
    lines.append(
        "Return a JSON array of objects with beat_id, kind ('speaker'|'overlay'|'backdrop'), "
        "spec_id (or null), anchor ('top'|'bottom'), anchor_word_id, stat_value, stat_unit, text. "
        "Keep overlay text to 1-5 words (the exact statistic for stat specs). "
        "Prefer plain 'speaker' over an unsupported or uncertain graphic."
    )
    return "\n".join(lines)


def decision_overlays(
    decisions: Sequence[Mapping[str, Any]],
    beats: Sequence[Mapping[str, Any]],
    *,
    base_overlays: Sequence[Mapping[str, Any]] = (),
    hero_windows: Sequence[tuple[float, float]] = (),
    duration: float = 0.0,
) -> list[dict[str, Any]]:
    """Map validated D2 overlay decisions to ``director_overlays`` document entries.

    Hook titles from the deterministic style planner are preserved; beat
    callouts are replaced by the decisions so a ``speaker`` choice removes a
    callout instead of leaving the heuristic one behind. If no decisions were
    produced at all (e.g. no transcript), the legacy planner output is kept.
    Backdrop decisions are intentionally not forced into V1 overlays; the
    caller keeps them in the director receipt/decisions for renderer support.
    """
    hooks = [
        dict(item)
        for item in base_overlays
        if isinstance(item, Mapping) and str(item.get("kind") or "") == "hook_title"
    ]
    if not decisions:
        return [dict(item) for item in base_overlays if isinstance(item, Mapping)]
    by_beat = {
        str(item.get("beat_id") or ""): item
        for item in beats
        if isinstance(item, Mapping)
    }
    limit = float(duration or 0.0)
    overlays: list[dict[str, Any]] = list(hooks)
    windows: list[tuple[float, float]] = [
        (float(item.get("t0", 0.0)), float(item.get("t1", 0.0))) for item in overlays
    ]
    windows.extend((float(a), float(b)) for a, b in hero_windows)
    accents = ["#FFE600", "#38BDF8"]

    for decision in decisions:
        if not isinstance(decision, Mapping):
            continue
        if str(decision.get("kind") or "") != "overlay":
            continue
        spec_id = str(decision.get("spec_id") or "").strip()
        if not spec_id:
            continue
        beat_id = str(decision.get("beat_id") or "")
        beat = by_beat.get(beat_id) or {}
        try:
            t0 = float(decision.get("t0", beat.get("t0", 0.0)) or 0.0)
            t1 = float(decision.get("t1", beat.get("t1", t0)) or t0)
        except (TypeError, ValueError):
            continue
        t0 = max(0.0, t0)
        if limit > 0:
            if t0 >= limit - 0.15:
                continue
            t1 = min(limit, max(t1, t0 + 1.2))
        if t1 - t0 < 0.45:
            t1 = min(limit, t0 + 1.2) if limit > 0 else t0 + 1.2
            if t1 - t0 < 0.45:
                continue
        if any(t0 < w1 + 0.15 and w0 - 0.15 < t1 for w0, w1 in windows):
            continue

        is_stat = "stat" in spec_id
        anchor = str(decision.get("anchor") or "bottom").strip().lower()
        if anchor not in {"top", "bottom"}:
            anchor = "bottom"
        if is_stat and decision.get("stat_value") is not None:
            # A stat card is always the validated number/unit, never the model's
            # full sentence.
            text = f"{decision.get('stat_value')}{_normalize_unit(decision.get('stat_unit'))}"
        else:
            text = str(decision.get("text") or "").strip()
            if not text:
                text = str(beat.get("text") or "").strip()
            words = text.split()
            text = " ".join(words[:5])
            if len(text) > 32:
                text = text[:32].rstrip()
        text = text.upper()
        if len(text) < 2:
            continue

        index = len(overlays)
        overlays.append(
            {
                "kind": "stat_callout" if is_stat else "beat_callout",
                "text": text,
                "t0": round(t0, 3),
                "t1": round(t1, 3),
                "y_pct": 16.0 if anchor == "top" else 26.0,
                "anim": "pop" if is_stat else ("swipe_up" if anchor == "top" else "swipe_down"),
                "accent_color": accents[index % len(accents)],
                "theme": "solid_accent" if is_stat else "dark_glass",
                "font_size": 74 if is_stat else 58,
                "spec_id": spec_id,
                "beat_id": beat_id,
                "anchor": anchor,
            }
        )
        windows.append((t0, t1))

    overlays.sort(key=lambda item: float(item.get("t0", 0.0)))
    return overlays


def direct_edit_v2(
    document: Mapping[str, Any],
    *,
    transcript: Mapping[str, Any],
    owned_assets: Sequence[str] = (),
    face_boxes: Sequence[tuple[float, float, float, float]] = (),
    mouth_boxes: Sequence[tuple[float, float, float, float]] = (),
    taste_rules: Sequence[Mapping[str, Any]] = (),
    tier: str = "go",
    effort: str = "medium",
    request_fn: Callable[[str], str] | None = None,
    brief: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Run two-stage D2 direction: beats -> DeepSeek/heuristic -> validate/repair -> taste rules."""
    doc = copy.deepcopy(dict(document))
    duration = float(doc.get("duration") or 0.0) or None
    beats = extract_story_beats(transcript, duration=duration)
    catalog = load_catalog()
    available_specs = spec_ids(catalog)

    model_used = "heuristic"
    offline = os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
    proposals: list[dict[str, Any]] | None = None

    caller = request_fn
    if caller is None and not offline:
        profile = resolve_profile(tier, effort)
        if profile.available:
            caller = profile.request_fn(effort)
            model_used = profile.model

    if caller is not None and beats:
        if model_used == "heuristic":
            model_used = resolve_profile(tier, effort).model
        attempted_model = model_used
        try:
            raw = caller(_build_d2_prompt(beats, available_specs, brief=brief))
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, list):
                proposals = [item for item in parsed if isinstance(item, dict)]
            else:
                proposals = None
        except Exception:
            proposals = None
        if proposals is None:
            model_used = f"{attempted_model}:fallback_heuristic"

    if proposals is None:
        proposals = _heuristic_beat_proposals(beats)

    by_beat = {str(p.get("beat_id") or ""): p for p in proposals}
    final_decisions: list[dict[str, Any]] = []
    repaired_count = 0
    simplified_count = 0
    for beat in beats:
        prop = by_beat.get(beat["beat_id"]) or _speaker_fallback(beat, reasons=["no_proposal"])
        resolved, repaired, reasons = repair_or_simplify_decision(
            prop,
            beat=beat,
            document=doc,
            owned_assets=owned_assets,
            face_boxes=face_boxes,
            mouth_boxes=mouth_boxes,
            snapshot=catalog,
        )
        if repaired:
            repaired_count += 1
        if reasons:
            simplified_count += 1
        final_decisions.append(resolved)

    if taste_rules:
        doc = apply_rules(doc, taste_rules)

    receipt = {
        "model": model_used,
        "beat_count": len(beats),
        "repaired_count": repaired_count,
        "simplified_count": simplified_count,
        "taste_rules_applied": len(taste_rules),
    }
    return doc, beats, final_decisions, receipt
