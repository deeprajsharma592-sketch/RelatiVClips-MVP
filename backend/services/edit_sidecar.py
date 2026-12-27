"""Renderer sidecar ingestion and verification for RelatiV Edit.

The renderer supplies a sidecar JSON tied to the rendered document's hash with
canvas dimensions, exact frame count, per-frame or constant measured caption and
graphic bounds, face/mouth geometry, matte boundaries, and fallback reasons.
Python verifies coverage and fails closed when evidence is missing or mismatched.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from ..pipeline.render_qc import decision, document_checks
from .edit_taste_store import document_hash


def _expected_frame_count(document: Mapping[str, Any]) -> int | None:
    fps = document.get("fps")
    duration = document.get("duration")
    if isinstance(fps, (int, float)) and not isinstance(fps, bool) and fps > 0:
        if isinstance(duration, (int, float)) and not isinstance(duration, bool) and duration > 0:
            return round(float(duration) * float(fps))
    return None


def validate_sidecar_payload(
    sidecar: Mapping[str, Any] | None,
    *,
    document: Mapping[str, Any],
    expected_doc_hash: str | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Verify a renderer sidecar against ``document`` and run deterministic QC.

    Returns ``(passed, errors, report)``.
    """
    if not isinstance(sidecar, Mapping):
        report = {
            "verdict": "FAIL",
            "errors": ["sidecar_missing"],
            "checks": [],
        }
        return False, ["sidecar_missing"], report

    errors: list[str] = []
    doc_hash = expected_doc_hash or document_hash(document)
    sidecar_hash = sidecar.get("document_hash")
    if not isinstance(sidecar_hash, str) or not sidecar_hash:
        errors.append("sidecar_hash_missing")
    elif doc_hash and sidecar_hash != doc_hash:
        errors.append("sidecar_hash_mismatch")

    canvas = sidecar.get("canvas")
    doc_size = document.get("size")
    if not isinstance(canvas, (list, tuple)) or len(canvas) != 2:
        errors.append("sidecar_canvas_missing")
    elif doc_size and list(canvas) != list(doc_size):
        errors.append("sidecar_canvas_mismatch")

    expected_frames = _expected_frame_count(document)
    actual_frames = sidecar.get("frame_count")
    if not isinstance(actual_frames, int) or isinstance(actual_frames, bool) or actual_frames <= 0:
        errors.append("sidecar_frame_count_invalid")
    elif expected_frames is not None and actual_frames != expected_frames:
        errors.append("sidecar_frame_count_mismatch")

    evidence: dict[str, Any] = {
        "overlay_boxes": sidecar.get("overlay_boxes") if isinstance(sidecar.get("overlay_boxes"), Mapping) else {},
        "face_boxes": sidecar.get("face_boxes") if isinstance(sidecar.get("face_boxes"), list) else [],
    }
    if "face_boxes" not in sidecar:
        # Preserve render_qc's explicit missing-evidence check when omitted.
        evidence.pop("face_boxes", None)

    checks = document_checks(dict(document), evidence)
    qc_decision = decision(checks)
    qc_passed = bool(qc_decision.get("passed"))
    if not qc_passed:
        for item in checks:
            if not item.get("passed"):
                reason = item.get("reason") or item.get("check") or "qc_failed"
                errors.append(f"qc:{reason}")

    passed = len(errors) == 0 and qc_passed
    report = {
        "verdict": "PASS" if passed else "FAIL",
        "document_hash": doc_hash,
        "sidecar_hash": sidecar_hash,
        "canvas": list(canvas) if isinstance(canvas, (list, tuple)) else None,
        "frame_count": actual_frames,
        "expected_frame_count": expected_frames,
        "matte_boundaries": sidecar.get("matte_boundaries") or [],
        "fallback_reasons": sidecar.get("fallback_reasons") or [],
        "errors": errors,
        "checks": checks,
    }
    return passed, errors, report


def parse_sidecar_json(raw: str | bytes | Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """Decode a JSON sidecar string/bytes into a mapping, returning None on invalid input."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, Mapping) else None
    return None
