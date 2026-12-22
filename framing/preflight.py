"""Cheap pre-encode framing preflight.

A full ``render_video`` pass costs ~200 s for a 60 s clip (≈1860 frames) and the
critic's deterministic QA then rejects the plan on facts that were already
provable *before* the encode: the layout decision, the fallback rate, twin
panels and plan-level shot repairs all come from ``plan_frames`` /
``layout_segments`` / ``tracks`` (see ``framing/s10_qa.py``). Only the decoded
pixels need confirming, and a handful of frames is enough to do that.

This module samples ~10 decoded source frames (clean seek by frame index) and
reports whether the plan is worth encoding at all. It never writes
``output_path`` and it never re-encodes anything; the caller decides whether to
abort the full render. Every check is fail-open: a probe that cannot run simply
reports ``unavailable``.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_PROBE_LIMIT = 10
# Longest edge used when comparing panel crops; enough signal, tiny cost.
_PANEL_MATCH_SIZE = 64
# Two panel crops this similar are the same person twice (twin-panel defect).
_DUPLICATE_MATCH = 0.94
# Flat crop below this std is a blank/black panel, not a face.
_BLANK_STD = 2.0
# A fitted scene this short inside a blur_fit canvas is the "shrunk video".
_TINY_FIT_FRACTION = 0.15

PROBE_STATES = ("FIT_BLUR", "SINGLE", "STACK", "CONTEXT_STACK", "SPLIT")
# Fit reasons that legitimately shrink the video into blurred filler.
INTENTIONAL_FIT_REASONS = {
    "preserve_scene", "explicit_fit", "group_fit", "crowd", "unsafe_grid",
    "overlapping_pair", "corner_reaction_center", "no_face",
}

# Critic retries opt in to fail-fast. ``None`` means "use config/kwarg".
_FAIL_FAST: ContextVar[Optional[bool]] = ContextVar("framing_preflight_fail_fast", default=None)


def fail_fast_override() -> Optional[bool]:
    """Current retry-scoped override, ``None`` when the caller did not set one."""
    return _FAIL_FAST.get()


@contextmanager
def fail_fast(enabled: bool):
    """Scope fail-fast for one render attempt (a retry must be able to opt in)."""
    token = _FAIL_FAST.set(bool(enabled))
    try:
        yield bool(enabled)
    finally:
        _FAIL_FAST.reset(token)


def resolve_fail_fast(config: Optional[Dict[str, Any]] = None, requested: bool = False) -> bool:
    """Effective fail-fast flag: retry scope > config/kwarg, with an env kill switch."""
    if os.getenv("FRAMING_PREFLIGHT_FAIL_FAST", "1") == "0":
        return False
    override = fail_fast_override()
    if override is not None:
        return override
    return bool(requested) or bool((config or {}).get("preflight_fail_fast", False))


def _state(frame: Dict[str, Any]) -> str:
    return str(frame.get("state") or "").upper()


def _signature(frame: Dict[str, Any]) -> Tuple[Any, ...]:
    return (_state(frame), frame.get("shot_id"), frame.get("layout_type"),
            len(frame.get("panels") or ()))


def select_probe_frames(plan_frames: Sequence[Dict[str, Any]],
                        limit: int = DEFAULT_PROBE_LIMIT) -> List[int]:
    """Pick up to ``limit`` representative frame indices, ascending.

    Order of preference: the hook frame, the midpoint of every layout/shot run,
    the first frame of each render state in use, then uniform fill. Always
    ascending so the caller can seek forward in one decode pass.
    """
    total = len(plan_frames)
    if total <= 0 or limit <= 0:
        return []
    limit = min(int(limit), total)
    ordered: List[int] = [0]

    runs: List[int] = []
    start = 0
    for i in range(1, total + 1):
        if i == total or _signature(plan_frames[i]) != _signature(plan_frames[i - 1]):
            runs.append((start + i - 1) // 2)
            start = i
    ordered.extend(runs)

    seen_states = set()
    for i, frame in enumerate(plan_frames):
        state = _state(frame)
        if state in PROBE_STATES and state not in seen_states:
            seen_states.add(state)
            ordered.append(i)

    chosen: List[int] = []
    for idx in ordered:
        if idx not in chosen:
            chosen.append(int(idx))
        if len(chosen) >= limit:
            break
    if len(chosen) < limit:
        step = max(1, total // limit)
        for idx in range(0, total, step):
            if idx not in chosen:
                chosen.append(int(idx))
            if len(chosen) >= limit:
                break
    return sorted(chosen)


def _crop_box(crop: Any) -> Optional[Tuple[float, float, float, float]]:
    """Normalise a planned crop to ``(x, y, w, h)``; renders accept both forms."""
    if isinstance(crop, dict):
        try:
            return (float(crop["x1"]), float(crop["y1"]), float(crop["w"]), float(crop["h"]))
        except (KeyError, TypeError, ValueError):
            return None
    try:
        x1, y1, x2, y2 = (float(v) for v in list(crop)[:4])
    except (TypeError, ValueError):
        return None
    return (x1, y1, x2 - x1, y2 - y1)


def read_frames(video_path: str | Path, indices: Iterable[int]) -> Tuple[Dict[int, Any], str]:
    """Decode only ``indices`` (ascending seek, one read each). Never raises."""
    wanted = sorted({int(i) for i in indices if int(i) >= 0})
    if not wanted:
        return {}, "no_indices"
    try:
        import cv2
    except Exception:
        return {}, "cv2_unavailable"
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {}, "unreadable"
    frames: Dict[int, Any] = {}
    try:
        for idx in wanted:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, image = cap.read()
            if not ok or image is None:
                continue
            frames[idx] = image
    except Exception:
        return frames, "decode_error"
    finally:
        cap.release()
    return frames, "" if frames else "decode_error"


def _panel_patch(image, box: Tuple[float, float, float, float]):
    import cv2

    src_h, src_w = image.shape[:2]
    x, y, w, h = box
    x1 = max(0, min(src_w - 2, int(round(x))))
    y1 = max(0, min(src_h - 2, int(round(y))))
    x2 = max(x1 + 2, min(src_w, int(round(x + w))))
    y2 = max(y1 + 2, min(src_h, int(round(y + h))))
    patch = image[y1:y2, x1:x2]
    if patch.size == 0 or patch.shape[0] < 8 or patch.shape[1] < 8:
        return None
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (_PANEL_MATCH_SIZE, _PANEL_MATCH_SIZE), interpolation=cv2.INTER_AREA)


def _panels_look_identical(patches: List[Any]) -> bool:
    """Twin-panel detection on sampled pixels (two panels showing the same face)."""
    import cv2

    usable = [p for p in patches if p is not None and float(p.std()) > 12]
    for i in range(len(usable)):
        for j in range(i + 1, len(usable)):
            score = cv2.matchTemplate(usable[i], usable[j], cv2.TM_CCOEFF_NORMED)[0, 0]
            if float(score) >= _DUPLICATE_MATCH:
                return True
    return False


def _audit_frame(index: int, image, plan: Dict[str, Any], src_size, output_size) -> List[Dict[str, Any]]:
    """Geometry + pixel checks for one sampled frame (no encode).

    Returns issues shaped ``{"kind", "hard", "frame", "detail"}``. Hard issues
    are provable render defects; soft ones are worth a review, not an abort.
    """
    import numpy as np

    issues: List[Dict[str, Any]] = []
    src_h, src_w = image.shape[:2]

    def flag(kind: str, hard: bool, detail: str) -> None:
        issues.append({"kind": kind, "hard": bool(hard), "frame": int(index), "detail": detail})

    if src_size:
        want_w, want_h = int(src_size[0]), int(src_size[1])
        if want_w and want_h and (abs(src_w - want_w) > 1 or abs(src_h - want_h) > 1):
            flag("source_size_mismatch", True, f"{src_w}x{src_h} decoded vs {want_w}x{want_h} planned")
            return issues

    target_w, target_h = int(output_size[0]), int(output_size[1])
    state = _state(plan)

    if state == "STACK":
        boxes = [_crop_box(panel.get("crop")) for panel in plan.get("panels") or []]
        valid = []
        for box in boxes:
            if box is None or box[2] < 8 or box[3] < 8:
                flag("invalid_crop", True, "stack panel has an unusable crop")
                continue
            if box[0] < -2 or box[1] < -2 or box[0] + box[2] > src_w + 2 or box[1] + box[3] > src_h + 2:
                flag("invalid_crop", True, "stack panel crop leaves the source frame")
            valid.append(box)
        if len(valid) >= 2:
            patches = [_panel_patch(image, box) for box in valid]
            if _panels_look_identical(patches):
                flag("duplicate_panels", True, "two panels show the same pixels (twin panel)")
            for patch in patches:
                if patch is not None and float(patch.std()) < _BLANK_STD:
                    flag("blank_panel", True, "a stacked panel is blank")
                    break
        return issues

    if state in {"SINGLE", "CONTEXT_STACK"}:
        box = _crop_box(plan.get("crop"))
        if box is None or box[2] < 8 or box[3] < 8:
            flag("invalid_crop", True, "crop is missing or degenerate")
            return issues
        x, y, w, h = box
        if x < -2 or y < -2 or x + w > src_w + 2 or y + h > src_h + 2:
            flag("invalid_crop", True, "crop leaves the source frame")
        if (w * h) < 0.02 * src_w * src_h:
            flag("extreme_crop", True, f"crop keeps {100.0 * w * h / max(1, src_w * src_h):.1f}% of the frame")
        target_aspect = target_w / max(1, target_h)
        if abs((w / max(1.0, h)) / target_aspect - 1.0) > 0.35:
            flag("aspect_skew", False, f"crop aspect {w / max(1.0, h):.2f} vs output {target_aspect:.2f}")
        for face in plan.get("faces") or []:
            try:
                fh = float(face[3])
            except (TypeError, IndexError, ValueError):
                continue
            if fh > 0.90 * h:
                flag("oversized_face", True, "crop is tighter than the tracked face")
        patch = _panel_patch(image, box)
        if patch is not None and float(patch.std()) < _BLANK_STD:
            flag("blank_panel", True, "crop is blank")
        return issues

    if state == "FIT_BLUR":
        gray = image
        try:
            gray = image.reshape(-1, image.shape[-1]).mean(axis=0)
        except Exception:
            gray = None
        if gray is not None and float(np.mean(gray)) < 6.0:
            flag("dark_source", False, "sampled source frame is nearly black")
        content = _crop_box(plan.get("content_box"))
        if content is not None and content[2] >= 8 and content[3] >= 8:
            fitted_h = target_w * content[3] / max(1.0, content[2])
            if fitted_h < _TINY_FIT_FRACTION * target_h:
                flag("tiny_fit_content", True,
                     f"fit canvas shows only {100.0 * fitted_h / target_h:.0f}% of the height")
            if content[0] < -2 or content[1] < -2 or content[0] + content[2] > src_w + 2 or content[1] + content[3] > src_h + 2:
                flag("invalid_crop", True, "fit content box leaves the source frame")
        reason = str(plan.get("fit_reason") or "").strip().lower()
        if plan.get("faces") and reason not in INTENTIONAL_FIT_REASONS:
            flag("solo_in_blurred_frame", False, "a tracked face is rendered as blurred filler")
        return issues

    return issues


def sampled_audit(
    video_path: str | Path,
    plan_frames: Sequence[Dict[str, Any]],
    *,
    output_size: Tuple[int, int] = (1080, 1920),
    src_size: Optional[Tuple[int, int]] = None,
    limit: int = DEFAULT_PROBE_LIMIT,
) -> Dict[str, Any]:
    """Decode a few planned frames and report provable geometry/pixel defects."""
    frames = list(plan_frames or [])
    indices = select_probe_frames(frames, limit)
    if not indices:
        return {"status": "unavailable", "reason": "no_plan", "samples": 0,
                "indices": [], "issues": [], "reasons": []}
    images, error = read_frames(video_path, indices)
    if not images:
        return {"status": "unavailable", "reason": error or "unreadable", "samples": 0,
                "indices": indices, "issues": [], "reasons": []}

    issues: List[Dict[str, Any]] = []
    for index in sorted(images):
        if index >= len(frames):
            continue
        try:
            issues.extend(_audit_frame(index, images[index], frames[index], src_size, output_size))
        except Exception as exc:  # a probe must never break the pipeline
            issues.append({"kind": "probe_error", "hard": False, "frame": int(index),
                           "detail": f"{type(exc).__name__}"})

    counts: Dict[str, int] = {}
    for issue in issues:
        counts[issue["kind"]] = counts.get(issue["kind"], 0) + 1
    reads = len(images)
    # Geometry/size defects are provable from one frame. Pixel similarity and
    # flat-panel checks need two observations before they cost a re-render.
    single_hit = {"invalid_crop", "source_size_mismatch", "tiny_fit_content", "extreme_crop", "oversized_face"}
    hard = [kind for kind, count in counts.items()
            if (kind in single_hit and count >= 1)] + [
        kind for kind, count in counts.items()
        if kind not in single_hit and count >= 2]
    reasons = []
    for issue in issues:
        text = f"{issue['kind']}: {issue['detail']}"
        if text not in reasons:
            reasons.append(text)
    if hard:
        status = "fail"
    elif issues:
        status = "review"
    else:
        status = "pass"
    return {
        "status": status,
        "samples": reads,
        "indices": list(indices),
        "counts": counts,
        "hard": sorted(set(hard)),
        "issues": issues,
        "reasons": reasons,
        "src_size": [int(src_size[0]), int(src_size[1])] if src_size else None,
        "output_size": [int(output_size[0]), int(output_size[1])],
    }


def _blur_threshold() -> float:
    try:
        return float(os.getenv("RENDER_BLUR_FALLBACK_MAX_PCT", "") or 40.0)
    except ValueError:
        return 40.0


def evaluate_preflight(
    *,
    qa_artifact: Optional[Dict[str, Any]] = None,
    sampled: Optional[Dict[str, Any]] = None,
    plan_frames: Optional[Sequence[Dict[str, Any]]] = None,
    fail_fast_enabled: bool = False,
) -> Dict[str, Any]:
    """Combine the provisional QA report and the sampled audit into a verdict.

    ``should_abort_full_render`` is only true when the caller allowed fail-fast
    *and* a deterministic, retryable framing defect is proven. The verdict is
    telemetry otherwise.
    """
    qa = dict(qa_artifact or {})
    audit = dict(sampled or {})
    layout = qa.get("layout_decision") if isinstance(qa.get("layout_decision"), dict) else {}
    status = str(qa.get("status") or "").lower()
    action = str(layout.get("action") or "").lower()
    reasons: List[str] = []
    codes: List[str] = []

    def add(code: str, text: str) -> None:
        if code not in codes:
            codes.append(code)
        if text not in reasons:
            reasons.append(text)

    if status == "fail":
        add("qa_status_fail", "provisional QA status is fail")
    if bool(qa.get("twin_panel_detected")):
        add("twin_panel", "provisional QA detected duplicate panels")
    try:
        fallback_pct = float(qa.get("fallback_pct") or 0.0)
    except (TypeError, ValueError):
        fallback_pct = 0.0
    mode = str(layout.get("mode") or "").lower()
    threshold = _blur_threshold()
    if mode == "fit" and fallback_pct >= threshold:
        add("fit_fallback_above_threshold",
            f"{fallback_pct:.0f}% of the clip is fit/blurred filler (>= {threshold:.0f}%)")
    repairs = qa.get("shot_repairs") if isinstance(qa.get("shot_repairs"), dict) else {}
    if not action and repairs:
        action = "repair_shots"
    elif not action and (status == "fail" or qa.get("twin_panel_detected")):
        action = "reframe"
    if action in {"reframe", "repair_shots"}:
        add(f"layout_action_{action}", f"planned layout asks for {action}")
    if repairs:
        add("plan_shot_repairs", f"{len(repairs)} shot(s) need a scoped repair")

    audit_status = str(audit.get("status") or "").lower()
    if audit_status == "fail":
        for text in audit.get("reasons") or ["sampled audit failed"]:
            add("sampled_audit_fail", f"sampled audit: {text}")
    elif audit_status == "review":
        for text in audit.get("reasons") or ["sampled audit needs review"]:
            add("sampled_audit_review", f"sampled audit: {text}")

    # ``mode == fit`` alone is legitimate (face-free footage, crowd scenes), so
    # only the fallback threshold above, the plan's own repairs, a provisional
    # QA failure or a failed pixel probe can reject the encode.
    blocking = [code for code in codes if code != "sampled_audit_review"]
    should_abort = bool(fail_fast_enabled and blocking)
    return {
        "status": "fail" if blocking else "pass",
        "should_abort_full_render": should_abort,
        "fail_fast": bool(fail_fast_enabled),
        "codes": codes,
        "reasons": reasons,
        "blocking": blocking,
        "layout_action": action,
        "qa_status": status,
        "fallback_pct": round(fallback_pct, 2),
        "mode": mode,
        "sampled_audit": audit,
        "plan_frames": len(plan_frames or []),
    }


def abort_result(
    *,
    verdict: Dict[str, Any],
    qa_artifact: Dict[str, Any],
    sampled: Optional[Dict[str, Any]],
    stage_ms: Dict[str, Any],
) -> Dict[str, Any]:
    """Result dict for an aborted preflight: no ``output_path`` was written."""
    qa = dict(qa_artifact)
    qa["preflight_aborted"] = True
    # The sampled audit already lives on the report; keep qa.json lean.
    qa["preflight"] = {key: value for key, value in verdict.items() if key != "sampled_audit"}
    qa["sampled_audit"] = sampled or {}
    stage_ms["composition"] = 0
    return {
        "status": "fail",
        "preflight_aborted": True,
        "preflight": verdict,
        "framing_qa": qa,
        "sampled_audit": sampled or {},
        "layout_decision": qa.get("layout_decision") or {},
        "stage_ms": stage_ms,
        "frames_rendered": 0,
        "render_time_s": 0.0,
    }
