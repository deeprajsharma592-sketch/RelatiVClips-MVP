"""Wave 4 (D4) owner-scoped preferences, Look reuse, reference style, and sound cues."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence


def build_look_snapshot(
    document: Mapping[str, Any],
    *,
    look_version: str = "1.0.0",
    name: str = "Custom Look",
) -> dict[str, Any]:
    """Extract content-free Look parameters from an approved document.

    Never copies transcript words, source paths, clip IDs, asset IDs, or
    numeric claims—only reusable visual/timing preferences.
    """
    captions = document.get("captions") or []
    first_cap = captions[0] if captions and isinstance(captions[0], Mapping) else {}
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}

    return {
        "look_version": look_version,
        "name": str(name or "Custom Look")[:80],
        "style": document.get("style") or "hormozi",
        "caption_anim": first_cap.get("anim") or "pop",
        "caption_y_pct": first_cap.get("y_pct"),
        "motion_density": str(overrides.get("motion_density") or "balanced"),
        "sfx_lufs": float(overrides.get("sfx_lufs") if overrides.get("sfx_lufs") is not None else -18.0),
        "brand_accent": overrides.get("brand_accent"),
    }


def apply_look_to_document(
    document: Mapping[str, Any],
    look: Mapping[str, Any],
) -> dict[str, Any]:
    """Apply a saved Look snapshot to a new document without altering its content."""
    doc = copy.deepcopy(dict(document))
    if look.get("style") and doc.get("style") is None:
        doc["style"] = look["style"]

    for cap in doc.get("captions") or []:
        if isinstance(cap, dict):
            if look.get("caption_anim") and not cap.get("anim"):
                cap["anim"] = look["caption_anim"]
            if look.get("caption_y_pct") is not None and cap.get("y_pct") is None:
                cap["y_pct"] = float(look["caption_y_pct"])

    meta = dict(doc.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    if look.get("motion_density"):
        overrides.setdefault("motion_density", look["motion_density"])
    if look.get("sfx_lufs") is not None:
        overrides.setdefault("sfx_lufs", float(look["sfx_lufs"]))
    if look.get("brand_accent"):
        overrides.setdefault("brand_accent", look["brand_accent"])
    meta["style_overrides"] = overrides
    meta["look_version"] = str(look.get("look_version") or "1.0.0")
    doc["meta"] = meta
    return doc


def derive_reference_style(reference: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalise reference-derived style parameters into safe bounded values."""
    if not isinstance(reference, Mapping):
        return {"motion_density": "balanced", "caption_y_pct": 78.0, "pacing_ms": 450}
    y_pct = float(reference.get("caption_y_pct") or 78.0)
    y_pct = max(55.0, min(88.0, y_pct))
    pacing = int(reference.get("pacing_ms") or 450)
    pacing = max(200, min(1500, pacing))
    density = str(reference.get("motion_density") or "balanced")
    if density not in {"quiet", "balanced", "illustrated"}:
        density = "balanced"
    return {
        "motion_density": density,
        "caption_y_pct": y_pct,
        "pacing_ms": pacing,
    }


def derive_sound_cues(
    approved_events: Sequence[Mapping[str, Any]],
    *,
    fps: int = 30,
    lufs: float = -18.0,
    quiet: bool = False,
) -> list[dict[str, Any]]:
    """Generate frame-aligned sound cues from approved graphic/reveal events."""
    if quiet:
        return []
    clamped_lufs = max(-40.0, min(-12.0, float(lufs)))
    cues: list[dict[str, Any]] = []
    seen_frames: set[int] = set()
    for idx, event in enumerate(approved_events):
        if not isinstance(event, Mapping):
            continue
        if event.get("kind") == "speaker":
            continue
        t0 = float(event.get("t0") or 0.0)
        frame = round(t0 * fps)
        if frame in seen_frames:
            continue
        seen_frames.add(frame)
        cues.append({
            "id": f"cue_{idx}",
            "sfx": "pop_reveal" if "stat" in str(event.get("spec_id") or "") else "whoosh_soft",
            "t": round(frame / fps, 6),
            "lufs": clamped_lufs,
        })
    return cues
