"""Matte-gated backdrops for catalog graphics.

Only two catalog backdrops are allowed to sit *behind* the speaker:
``bd_word_behind`` and ``bd_focus_dim``. Both require a selectively matted
range so the speaker can be cut out over the plate. This module is the
deterministic gate between a catalog cue and the renderer:

* the cue window must be covered by a matching range in ``matte_ranges``;
* that range must be enabled and its recorded ``qc`` must be explicitly
  ``accepted is True``;
* the QC metrics must clear the temporal-IoU, mask-area and edge-contact
  thresholds (the same numbers :mod:`backend.pipeline.text_behind` records);
* when any of those fail, the cue falls back cleanly to a foreground overlay
  typography cue instead of shipping a broken plate.

Nothing here mutates its input. Geometry, placement and timings are copied from
the closed catalog snapshot (:mod:`backend.pipeline.graphics_catalog`).
"""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping, Sequence

from .graphics_catalog import (
    BACKDROP_KIND,
    OVERLAY_KIND,
    GraphicsCatalogError,
    load_catalog,
    placement_box,
    resolve_spec,
)

#: Backdrops gated by this module. Other catalog backdrops are not allowed to
#: opt into the selective-matte path through this helper.
GATED_BACKDROPS: tuple[str, ...] = ("bd_word_behind", "bd_focus_dim")

#: Foreground overlay typography used when the underlying matte fails QC.
FALLBACK_OVERLAYS: dict[str, str] = {
    "bd_word_behind": "gfx_quote_card",
    "bd_focus_dim": "gfx_lower_third",
}

#: Default thresholds, matched to ``text_behind._qc`` so an accepted matte
#: range cannot mean one thing to the matte builder and another to the panel.
DEFAULT_MATTE_THRESHOLDS: dict[str, float] = {
    "min_mean_iou": 0.78,
    "min_min_iou": 0.45,
    "min_mask_area": 0.04,
    "max_mask_area": 0.85,
    "max_edge_touch": 0.85,
    "max_side_top_edge": 0.65,
}

#: A range must cover nearly the whole cue interval to count as a match.
DEFAULT_MIN_COVERAGE = 0.95
TIME_EPS = 1e-6


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _thresholds(overrides: Mapping[str, Any] | None = None) -> dict[str, float]:
    merged = dict(DEFAULT_MATTE_THRESHOLDS)
    if isinstance(overrides, Mapping):
        for key, value in overrides.items():
            number = _finite(value)
            if key in merged and number is not None:
                merged[key] = number
    return merged


def evaluate_matte_qc(
    qc: Mapping[str, Any] | None,
    *,
    thresholds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate one matte range's recorded QC against the backdrop thresholds.

    Missing measurements fail closed. ``accepted`` must be the recorded boolean
    ``True``; truthy strings or numbers are rejected (matching render QC).
    """
    limits = _thresholds(thresholds)
    reasons: list[str] = []
    metrics: dict[str, float | None] = {}
    if not isinstance(qc, Mapping):
        return {
            "accepted": False,
            "reason": "matte_qc_missing",
            "reasons": ["matte_qc_missing"],
            "metrics": metrics,
        }

    if qc.get("accepted") is not True:
        reasons.append("matte_qc_not_accepted")

    required = ("mean_iou", "min_iou", "mean_area_ratio", "edge_touch_ratio")
    missing: list[str] = []
    for key in required:
        value = _finite(qc.get(key))
        metrics[key] = value
        if value is None:
            missing.append(key)
    # Optional, but checked when present.
    for key in ("side_top_edge_ratio", "face_coverage", "mask_to_face_ratio"):
        if key in qc:
            metrics[key] = _finite(qc.get(key))

    if missing:
        reasons.append("matte_qc_metrics_missing")
    else:
        mean_iou = float(metrics["mean_iou"])  # type: ignore[arg-type]
        min_iou = float(metrics["min_iou"])  # type: ignore[arg-type]
        area = float(metrics["mean_area_ratio"])  # type: ignore[arg-type]
        edge_touch = float(metrics["edge_touch_ratio"])  # type: ignore[arg-type]
        if mean_iou < limits["min_mean_iou"]:
            reasons.append("temporal_iou_below_threshold")
        if min_iou < limits["min_min_iou"]:
            if "temporal_iou_below_threshold" not in reasons:
                reasons.append("temporal_iou_below_threshold")
            reasons.append("min_temporal_iou_below_threshold")
        if area < limits["min_mask_area"] or area > limits["max_mask_area"]:
            reasons.append("mask_area_out_of_range")
        if edge_touch > limits["max_edge_touch"]:
            reasons.append("edge_contact_too_high")
        side_top = metrics.get("side_top_edge_ratio")
        if side_top is not None and side_top > limits["max_side_top_edge"]:
            if "edge_contact_too_high" not in reasons:
                reasons.append("edge_contact_too_high")

    return {
        "accepted": not reasons,
        "reason": reasons[0] if reasons else "ok",
        "reasons": reasons,
        "metrics": metrics,
    }


def find_matching_matte_range(
    matte_ranges: Sequence[Mapping[str, Any]] | None,
    t0: float,
    t1: float,
    *,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
) -> dict[str, Any] | None:
    """Return the best overlapping matte range for a cue window, if any.

    Coverage is measured as ``overlap / cue_duration``. The selected candidate
    prefers accepted, enabled ranges; otherwise the largest overlap wins so the
    caller can report the real QC rejection reason.
    """
    start = _finite(t0)
    end = _finite(t1)
    if start is None or end is None or end <= start + TIME_EPS:
        return None
    duration = end - start
    best: dict[str, Any] | None = None
    best_score: tuple[float, float, float] | None = None
    for index, item in enumerate(matte_ranges or []):
        if not isinstance(item, Mapping):
            continue
        range_start = _finite(item.get("t0"))
        range_end = _finite(item.get("t1"))
        if range_start is None or range_end is None or range_end <= range_start:
            continue
        overlap = max(0.0, min(end, range_end) - max(start, range_start))
        coverage = overlap / duration
        if overlap <= TIME_EPS or coverage < float(min_coverage) - TIME_EPS:
            continue
        qc = item.get("qc") if isinstance(item.get("qc"), Mapping) else None
        qc_eval = evaluate_matte_qc(qc)
        enabled = item.get("enabled", True) is True
        score = (
            1.0 if enabled and qc_eval["accepted"] else 0.0,
            1.0 if enabled else 0.0,
            coverage,
        )
        candidate = {
            "index": index,
            "range": item,
            "coverage": round(coverage, 4),
            "overlap": round(overlap, 4),
            "enabled": enabled,
            "qc": qc_eval,
        }
        if best_score is None or score > best_score:
            best_score = score
            best = candidate
    return best


def evaluate_matte_gate(
    matte_ranges: Sequence[Mapping[str, Any]] | None,
    t0: float,
    t1: float,
    *,
    thresholds: Mapping[str, Any] | None = None,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
) -> dict[str, Any]:
    """Check whether the cue window has a usable accepted matte range."""
    start = _finite(t0)
    end = _finite(t1)
    if start is None or end is None or end <= start + TIME_EPS:
        return {
            "accepted": False,
            "reason": "invalid_cue_window",
            "reasons": ["invalid_cue_window"],
            "matte_index": None,
            "coverage": 0.0,
            "metrics": {},
        }
    duration = end - start
    candidates: list[dict[str, Any]] = []
    for index, item in enumerate(matte_ranges or []):
        if not isinstance(item, Mapping):
            continue
        range_start = _finite(item.get("t0"))
        range_end = _finite(item.get("t1"))
        if range_start is None or range_end is None or range_end <= range_start:
            continue
        overlap = max(0.0, min(end, range_end) - max(start, range_start))
        coverage = overlap / duration
        if overlap <= TIME_EPS or coverage < float(min_coverage) - TIME_EPS:
            continue
        qc = item.get("qc") if isinstance(item.get("qc"), Mapping) else None
        qc_eval = evaluate_matte_qc(qc, thresholds=thresholds)
        enabled = item.get("enabled", True) is True
        reasons = list(qc_eval["reasons"])
        if not enabled:
            reasons.insert(0, "matte_range_disabled")
        accepted = enabled and qc_eval["accepted"]
        candidates.append(
            {
                "index": index,
                "coverage": round(coverage, 4),
                "overlap": round(overlap, 4),
                "enabled": enabled,
                "qc": qc_eval,
                "accepted": accepted,
                "reasons": reasons,
                "reason": "ok" if accepted else (reasons[0] if reasons else "matte_gate_rejected"),
            }
        )

    if not candidates:
        return {
            "accepted": False,
            "reason": "no_matching_matte_range",
            "reasons": ["no_matching_matte_range"],
            "matte_index": None,
            "coverage": 0.0,
            "metrics": {},
        }

    accepted = next((c for c in candidates if c["accepted"]), None)
    chosen = accepted or max(candidates, key=lambda c: (c["coverage"], c["overlap"]))
    return {
        "accepted": bool(accepted is not None),
        "reason": chosen["reason"],
        "reasons": chosen["reasons"],
        "matte_index": chosen["index"],
        "coverage": chosen["coverage"],
        "metrics": chosen["qc"]["metrics"],
    }


def _clean_slots(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        if value is None:
            continue
        text = str(value).strip()
        if text:
            out[str(key)] = text
    return out


def _first_slot(slots: Mapping[str, str], *keys: str) -> str | None:
    for key in keys:
        value = slots.get(key)
        if value:
            return value
    return None


def fallback_slots(spec_id: str, slots: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Map a backdrop's copy onto the fallback foreground overlay slots."""
    source = _clean_slots(slots)
    if spec_id == "bd_word_behind":
        quote = _first_slot(source, "quote", "word", "headline", "text", "label")
        mapped: dict[str, str] = {}
        if quote:
            mapped["quote"] = quote
        attribution = _first_slot(source, "attribution", "credit")
        if attribution:
            mapped["attribution"] = attribution
        return mapped
    if spec_id == "bd_focus_dim":
        name = _first_slot(source, "name", "label", "title", "word")
        role = _first_slot(source, "role", "subtitle")
        mapped = {}
        if name:
            mapped["name"] = name
        if role:
            mapped["role"] = role
        return mapped
    return source


def fallback_plan(
    spec_id: str,
    slots: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return the foreground overlay spec and copy for a failed backdrop."""
    fallback_id = FALLBACK_OVERLAYS.get(spec_id)
    if fallback_id is None:
        return None
    plan: dict[str, Any] = {
        "spec_id": fallback_id,
        "kind": OVERLAY_KIND,
        "slots": fallback_slots(spec_id, slots),
    }
    try:
        catalog = load_catalog()
        spec = resolve_spec(fallback_id, catalog)["spec"]
        plan["catalog_spec"] = copy.deepcopy(spec)
        plan["placement"] = copy.deepcopy(spec.get("placement"))
        area = catalog.get("nominalSafeArea") or {}
        safe = (
            float(area.get("x", 0.06)),
            float(area.get("y", 0.10)),
            float(area.get("w", 0.88)),
            float(area.get("h", 0.80)),
        )
        placement = spec.get("placement")
        if isinstance(placement, Mapping):
            anchor = str(placement.get("anchor") or "bottom")
            box = placement_box(placement, anchor, safe)
            plan["anchor"] = anchor
            plan["box"] = {
                "x": round(box[0], 4),
                "y": round(box[1], 4),
                "w": round(box[2], 4),
                "h": round(box[3], 4),
            }
    except (GraphicsCatalogError, OSError, TypeError, ValueError, KeyError):
        pass
    return plan


def gate_backdrop(
    spec_id: str,
    *,
    t0: float,
    t1: float,
    matte_ranges: Sequence[Mapping[str, Any]] | None,
    thresholds: Mapping[str, Any] | None = None,
    fallback_slots_override: Mapping[str, Any] | None = None,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
) -> dict[str, Any]:
    """Decide whether ``spec_id`` may use its backdrop treatment for this cue.

    Returns a plain dict (JSON-serialisable) with ``allowed``, ``reason``,
    ``reasons``, ``matte_index``, ``metrics`` and ``fallback``. Non-gated specs
    are passed through with ``reason="not_matte_gated"``.
    """
    if spec_id not in GATED_BACKDROPS:
        kind = OVERLAY_KIND
        try:
            kind = str(resolve_spec(spec_id)["kind"])
        except (GraphicsCatalogError, OSError, KeyError, ValueError):
            return {
                "allowed": False,
                "spec_id": spec_id,
                "kind": BACKDROP_KIND if spec_id.startswith("bd_") else kind,
                "reason": "unknown_graphic",
                "reasons": ["unknown_graphic"],
                "matte_index": None,
                "metrics": {},
                "fallback": None,
            }
        return {
            "allowed": True,
            "spec_id": spec_id,
            "kind": kind,
            "reason": "not_matte_gated",
            "reasons": [],
            "matte_index": None,
            "metrics": {},
            "fallback": None,
        }

    evaluation = evaluate_matte_gate(
        matte_ranges,
        t0,
        t1,
        thresholds=thresholds,
        min_coverage=min_coverage,
    )
    if evaluation["accepted"]:
        return {
            "allowed": True,
            "spec_id": spec_id,
            "kind": BACKDROP_KIND,
            "reason": "ok",
            "reasons": [],
            "matte_index": evaluation["matte_index"],
            "coverage": evaluation["coverage"],
            "metrics": evaluation["metrics"],
            "fallback": None,
        }

    fallback = fallback_plan(spec_id, fallback_slots_override or {})
    return {
        "allowed": False,
        "spec_id": spec_id,
        "kind": BACKDROP_KIND,
        "reason": evaluation["reason"],
        "reasons": evaluation["reasons"],
        "matte_index": evaluation["matte_index"],
        "coverage": evaluation["coverage"],
        "metrics": evaluation["metrics"],
        "fallback": (
            {k: v for k, v in fallback.items() if k != "catalog_spec"}
            if isinstance(fallback, Mapping)
            else None
        ),
    }


def fallback_overlay_cue(cue: Mapping[str, Any], gate: Mapping[str, Any]) -> dict[str, Any]:
    """Build a foreground overlay typography cue from a rejected backdrop cue."""
    original_spec = str(cue.get("spec_id") or "")
    plan = fallback_plan(original_spec, cue.get("slots") if isinstance(cue.get("slots"), Mapping) else {})
    if plan is None:
        raise ValueError(f"no typography fallback for {original_spec!r}")
    out = copy.deepcopy(dict(cue))
    out["spec_id"] = plan["spec_id"]
    out["kind"] = OVERLAY_KIND
    out["slots"] = dict(plan["slots"])
    out["fallback_for"] = original_spec
    out["fallback_reason"] = str(gate.get("reason") or "matte_gate_rejected")
    out["matte_gate"] = {
        "allowed": False,
        "reason": gate.get("reason"),
        "reasons": list(gate.get("reasons") or []),
        "matte_index": gate.get("matte_index"),
    }
    if "anchor" in plan:
        out["anchor"] = plan["anchor"]
    if "box" in plan:
        out["box"] = dict(plan["box"])
    if "placement" in plan and isinstance(plan.get("catalog_spec"), Mapping):
        spec = plan["catalog_spec"]
        motion = spec.get("motion") if isinstance(spec.get("motion"), Mapping) else {}
        incoming = motion.get("in") if isinstance(motion.get("in"), Mapping) else {}
        outgoing = motion.get("out") if isinstance(motion.get("out"), Mapping) else {}
        if incoming or outgoing:
            current = out.get("motion") if isinstance(out.get("motion"), Mapping) else {}
            merged = dict(current)
            merged.setdefault("in_ms", int(incoming.get("durationMs") or 240))
            merged.setdefault("out_ms", int(outgoing.get("durationMs") or 180))
            merged.setdefault("stagger_ms", int(motion.get("staggerMs") or 0))
            out["motion"] = merged
    return out


def apply_matte_gate(
    cues: Sequence[Mapping[str, Any]],
    matte_ranges: Sequence[Mapping[str, Any]] | None,
    *,
    thresholds: Mapping[str, Any] | None = None,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
) -> dict[str, Any]:
    """Gate every matte-dependent backdrop cue in ``cues``.

    Returns ``{"cues", "decisions", "fallbacks", "blocked"}``. Accepted
    backdrops and all other cues are copied unchanged; rejected backdrops are
    replaced by their foreground overlay typography fallback. Inputs are never
    mutated.
    """
    out_cues: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    fallbacks: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for raw in cues or []:
        if not isinstance(raw, Mapping):
            continue
        cue = copy.deepcopy(dict(raw))
        spec_id = str(cue.get("spec_id") or "")
        if spec_id not in GATED_BACKDROPS:
            out_cues.append(cue)
            continue
        try:
            t0 = float(cue.get("t0"))
            t1 = float(cue.get("t1"))
        except (TypeError, ValueError):
            decision_row = {
                "cue_id": cue.get("id"),
                "spec_id": spec_id,
                "allowed": False,
                "reason": "invalid_cue_window",
                "reasons": ["invalid_cue_window"],
                "matte_index": None,
                "fallback_spec_id": FALLBACK_OVERLAYS.get(spec_id),
            }
        else:
            gate = gate_backdrop(
                spec_id,
                t0=t0,
                t1=t1,
                matte_ranges=matte_ranges,
                thresholds=thresholds,
                fallback_slots_override=cue.get("slots") if isinstance(cue.get("slots"), Mapping) else None,
                min_coverage=min_coverage,
            )
            decision_row = {
                "cue_id": cue.get("id"),
                "spec_id": spec_id,
                "allowed": gate["allowed"],
                "reason": gate["reason"],
                "reasons": list(gate["reasons"]),
                "matte_index": gate["matte_index"],
                "coverage": gate.get("coverage"),
                "fallback_spec_id": (gate.get("fallback") or {}).get("spec_id")
                if gate["allowed"] is False
                else None,
            }
            if gate["allowed"]:
                cue["matte_gate"] = {
                    "allowed": True,
                    "reason": "ok",
                    "matte_index": gate["matte_index"],
                }
                out_cues.append(cue)
                decisions.append(decision_row)
                continue
            fallback_cue = fallback_overlay_cue(cue, gate)
            out_cues.append(fallback_cue)
            fallbacks.append(fallback_cue)
            blocked.append(decision_row)
            decisions.append(decision_row)
            continue
        # Invalid cue window fails closed to the typography fallback too.
        gate = {
            "reason": decision_row["reason"],
            "reasons": list(decision_row["reasons"]),
            "matte_index": None,
        }
        try:
            fallback_cue = fallback_overlay_cue(cue, gate)
        except ValueError:
            fallback_cue = None
        if fallback_cue is not None:
            out_cues.append(fallback_cue)
            fallbacks.append(fallback_cue)
        blocked.append(decision_row)
        decisions.append(decision_row)
    return {
        "cues": out_cues,
        "decisions": decisions,
        "fallbacks": fallbacks,
        "blocked": blocked,
    }


__all__ = [
    "DEFAULT_MATTE_THRESHOLDS",
    "DEFAULT_MIN_COVERAGE",
    "FALLBACK_OVERLAYS",
    "GATED_BACKDROPS",
    "apply_matte_gate",
    "evaluate_matte_gate",
    "evaluate_matte_qc",
    "fallback_overlay_cue",
    "fallback_plan",
    "fallback_slots",
    "find_matching_matte_range",
    "gate_backdrop",
]
