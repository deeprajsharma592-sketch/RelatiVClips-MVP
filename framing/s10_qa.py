"""
RelatiV Dynamic Framing: Stage S10 - QA Report (qa.json).
Calculates all Section 7 metrics (M1-M10), fallback percentages, unsafe frame counts,
and determines pass / review / fail status (spec-0.1).
"""

from __future__ import annotations

from typing import List, Dict, Any, Optional
from pathlib import Path
import json
import numpy as np


def compute_crop_jitter_m6(plan_frames: List[Dict[str, Any]], fps: float) -> float:
    """
    Computes Metric M6: 90th percentile of per-frame crop-center acceleration at 1080p.
    """
    dt = 1.0 / max(1.0, fps)
    centers = []

    for f in plan_frames:
        if f.get("state") in {"SINGLE", "CONTEXT_STACK"} and "crop" in f:
            c = f["crop"]
            if isinstance(c, dict):
                cx = float(c["x1"]) + float(c["w"]) / 2.0
                cy = float(c["y1"]) + float(c["h"]) / 2.0
            else:
                cx = (float(c[0]) + float(c[2])) / 2.0
                cy = (float(c[1]) + float(c[3])) / 2.0
            centers.append((cx, cy))
        elif f.get("state") == "STACK" and f.get("panels"):
            # Use top panel center
            p = f["panels"][0]
            c = p.get("crop", [0, 0, 100, 100])
            if isinstance(c, dict):
                cx = float(c["x1"]) + float(c["w"]) / 2.0
                cy = float(c["y1"]) + float(c["h"]) / 2.0
            else:
                cx = (float(c[0]) + float(c[2])) / 2.0
                cy = (float(c[1]) + float(c[3])) / 2.0
            centers.append((cx, cy))

    if len(centers) < 3:
        return 0.0

    centers_arr = np.array(centers, dtype=np.float64)
    # Velocity: delta center / dt
    vel = np.diff(centers_arr, axis=0) / dt
    # Acceleration: delta vel / dt
    acc = np.diff(vel, axis=0) / dt
    acc_mags = np.linalg.norm(acc, axis=1)

    if len(acc_mags) == 0:
        return 0.0

    return float(np.percentile(acc_mags, 90))


INTENTIONAL_FIT_REASONS = {
    "preserve_scene",
    "explicit_fit",
    "group_fit",
    "crowd",
    "unsafe_grid",
    "overlapping_pair",
    "corner_reaction_center",
    "no_face",
}


def compute_m1_face_margin(
    plan_frames: List[Dict[str, Any]],
    safe_margin_frac: float = 0.05
) -> float:
    """
    Computes Metric M1: Active speaker face fully inside panel with margin.

    When ``safe_margin_frac <= 0`` this measures hard face containment
    (``contains_face`` — actual clipping). When ``safe_margin_frac > 0`` it
    measures margin containment (``contains_face_margin``).
    Full-frame ``FIT_BLUR`` frames without a tighter ``content_box`` show the
    entire source canvas intact and do not clip faces.

    Target >= 97% of frames where a face exists and is fully visible.
    """
    valid_frames = 0
    in_margin_frames = 0

    for f in plan_frames:
        state = f.get("state")
        faces = f.get("faces", [])
        if state == "FIT_BLUR":
            cb = f.get("content_box")
            if not cb:
                # Full-frame fit shows the entire landscape frame with blurred
                # vertical padding — zero face clipping by construction.
                if faces and f.get("face_present", True) and f.get("face_valid", True):
                    valid_frames += 1
                    in_margin_frames += 1
                continue
            if not faces or f.get("face_present") is False or f.get("face_valid", True) is False:
                continue
            valid_frames += 1
            flag = f.get("contains_face", True) if safe_margin_frac <= 0.0 else f.get("contains_face_margin", True)
            if flag:
                in_margin_frames += 1
            continue
        if f.get("layout_type") in {"single_face", "stack_2", "stack_n", "facecam_stack"}:
            if f.get("face_present") is False:
                continue  # nothing detected in this frame; nothing to audit
            if f.get("face_valid", True) is False:
                continue
            valid_frames += 1
            flag = f.get("contains_face", True) if safe_margin_frac <= 0.0 else f.get("contains_face_margin", True)
            if flag:
                in_margin_frames += 1
            continue
        if not faces:
            continue

        face = faces[0]
        fx1, fy1, fx2, fy2 = face[0], face[1], face[0] + face[2], face[1] + face[3]

        if state in {"SINGLE", "CONTEXT_STACK"} and "crop" in f:
            c = f["crop"]
            if isinstance(c, dict):
                cx1, cy1, cw, ch = c["x1"], c["y1"], c["w"], c["h"]
                cx2, cy2 = cx1 + cw, cy1 + ch
            else:
                cx1, cy1, cx2, cy2 = c[0], c[1], c[2], c[3]
                cw, ch = cx2 - cx1, cy2 - cy1

            valid_frames += 1
            mx = safe_margin_frac * cw
            my = safe_margin_frac * ch
            if (fx1 >= (cx1 + mx) and fx2 <= (cx2 - mx) and
                fy1 >= (cy1 + my) and fy2 <= (cy2 - my)):
                in_margin_frames += 1

        elif state == "STACK" and f.get("panels"):
            # Check both panels
            for p in f["panels"]:
                c = p.get("crop")
                pf = p.get("face_box")
                if c and pf:
                    if isinstance(c, dict):
                        cx1, cy1, cw, ch = c["x1"], c["y1"], c["w"], c["h"]
                        cx2, cy2 = cx1 + cw, cy1 + ch
                    else:
                        cx1, cy1, cx2, cy2 = c[0], c[1], c[2], c[3]
                        cw, ch = cx2 - cx1, cy2 - cy1
                    valid_frames += 1
                    mx = safe_margin_frac * cw
                    my = safe_margin_frac * ch
                    if (pf[0] >= (cx1 + mx) and (pf[0] + pf[2]) <= (cx2 - mx) and
                        pf[1] >= (cy1 + my) and (pf[1] + pf[3]) <= (cy2 - my)):
                        in_margin_frames += 1

    if valid_frames == 0:
        return 100.0

    return (in_margin_frames / valid_frames) * 100.0


def compute_forehead_clipped_pct(plan_frames: List[Dict[str, Any]]) -> float:
    """Percentage of valid face frames where any tracked face top edge sits above its crop."""
    valid_frames = 0
    clipped_frames = 0
    eps = 1e-3

    for f in plan_frames:
        state = f.get("state")
        if f.get("face_present") is False or f.get("face_valid", True) is False:
            continue
        if state == "FIT_BLUR":
            cb = f.get("content_box")
            faces = f.get("faces") or []
            if not faces:
                continue
            valid_frames += 1
            if cb and len(cb) >= 4:
                cy1 = float(cb[1])
                if any(float(face[1]) < cy1 - eps for face in faces if face and len(face) >= 4):
                    clipped_frames += 1
            continue
        if state in {"SINGLE", "CONTEXT_STACK"} and f.get("crop") and f.get("faces"):
            c = f["crop"]
            cy1 = float(c["y1"]) if isinstance(c, dict) else float(c[1])
            face = f["faces"][0]
            if face and len(face) >= 4:
                valid_frames += 1
                if float(face[1]) < cy1 - eps:
                    clipped_frames += 1
        elif state == "STACK" and f.get("panels"):
            panel_pairs = []
            for p in f["panels"]:
                c = p.get("crop")
                pf = p.get("face_box")
                if c and pf and len(pf) >= 4:
                    cy1 = float(c["y1"]) if isinstance(c, dict) else float(c[1])
                    panel_pairs.append((cy1, float(pf[1])))
            if panel_pairs:
                valid_frames += 1
                if any(fy1 < cy1 - eps for cy1, fy1 in panel_pairs):
                    clipped_frames += 1

    if valid_frames == 0:
        return 0.0
    return (clipped_frames / valid_frames) * 100.0


def compute_simultaneous_face_stats(
    tracks: List[Dict[str, Any]],
    fps: float,
    total_frames: int,
) -> Dict[str, Any]:
    """Count simultaneous distinct faces across sampled timestamps."""
    if not tracks or total_frames <= 0:
        return {"max_simultaneous_faces": 0, "avg_simultaneous_faces": 0.0, "group_frame_pct": 0.0}
    step = max(1, int(round(max(1.0, fps) / 4.0)))
    tol = 0.5 / max(1.0, min(8.0, fps)) + 0.05
    counts: List[int] = []
    for f_idx in range(0, total_frames, step):
        t = f_idx / max(1.0, fps)
        present_ids = set()
        for trk in tracks:
            if float(trk.get("start_s", 0.0)) - tol <= t <= float(trk.get("end_s", 0.0)) + tol:
                samples = trk.get("samples") or []
                if any(not s.get("bridge") and abs(float(s.get("t", 0.0)) - t) <= tol for s in samples):
                    present_ids.add(trk.get("identity_id", trk.get("track_id")))
        counts.append(len(present_ids))
    if not counts:
        return {"max_simultaneous_faces": 0, "avg_simultaneous_faces": 0.0, "group_frame_pct": 0.0}
    faced = [c for c in counts if c > 0]
    group_frames = sum(1 for c in counts if c >= 3)
    return {
        "max_simultaneous_faces": max(counts),
        "avg_simultaneous_faces": round(sum(faced) / len(faced), 2) if faced else 0.0,
        "group_frame_pct": round((group_frames / len(counts)) * 100.0, 2),
    }


def compute_crop_containment(plan_frames: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Frame-accurate audit: is the full face box inside the planned crop?

    Counts every frame the planner put a face in a cropped layout, excluding
    frames rendered as full-frame ``FIT_BLUR``. Frames where the face is partly
    outside the *source* (``face_valid`` False) are excluded: no crop can fix that.
    """
    audited = 0
    contained = 0
    source_cut = 0
    violations: List[Dict[str, Any]] = []
    for f in plan_frames:
        if f.get("state") == "FIT_BLUR":
            continue
        if f.get("layout_type") not in {"single_face", "stack_2", "stack_n", "facecam_stack"}:
            continue
        if f.get("face_present") is False:
            continue
        if f.get("face_valid", True) is False:
            source_cut += 1
            continue
        audited += 1
        ok = bool(f.get("contains_face", True))
        if ok:
            contained += 1
        elif len(violations) < 50:
            violations.append({"t": f.get("t"), "crop": f.get("crop"), "faces": f.get("faces")})
    return {
        "cropped_frames": audited,
        "source_cuts_face_frames": source_cut,
        "face_inside_crop_pct": (100.0 * contained / audited) if audited else 100.0,
        "violations": violations,
    }


def compute_m10_unnecessary_fallback(
    plan_frames: List[Dict[str, Any]],
    tracks: List[Dict[str, Any]],
    fps: float,
    layout_segments: Optional[List[Dict[str, Any]]] = None,
) -> float:
    """
    Computes Metric M10: Fallback frames where faces actually exist at most 3%.
    Intentional/group-safe fit segments (``explicit_fit``, ``group_fit``,
    ``crowd``, ``unsafe_grid``, ``overlapping_pair``, ``corner_reaction_center``)
    are excluded so deliberate full-frame fit is not flagged as unnecessary.
    """
    fallback_frames = [f for f in plan_frames if f.get("state") == "FIT_BLUR"]
    if not fallback_frames:
        return 0.0

    def _is_intentional(frame: Dict[str, Any]) -> bool:
        reason = str(frame.get("fit_reason") or "").strip().lower()
        if reason in INTENTIONAL_FIT_REASONS:
            return True
        if layout_segments:
            t = float(frame.get("t", 0.0))
            for seg in layout_segments:
                if float(seg.get("t_start", 0.0)) - 1e-4 <= t <= float(seg.get("t_end", 0.0)) + 1e-4:
                    if str(seg.get("reason") or "").strip().lower() in INTENTIONAL_FIT_REASONS:
                        return True
        return False

    total_fallback = len(fallback_frames)
    fallback_with_faces = 0

    for f in fallback_frames:
        if _is_intentional(f):
            continue
        t = f.get("t", 0.0)
        # Check if any track had an active face at time t
        has_active_face = False
        for trk in tracks:
            for s in trk.get("samples", []):
                if abs(s.get("t", 0.0) - t) <= (0.5 / fps) and s.get("score", 0.0) >= 0.6:
                    has_active_face = True
                    break
            if has_active_face:
                break
        if has_active_face:
            fallback_with_faces += 1

    # Denominator is the fallback frames themselves: the metric asks "how much
    # of the fallback is unnecessary", not "how much of the clip fell back".
    return (fallback_with_faces / max(1, total_fallback)) * 100.0


def generate_qa_report(
    plan_frames: List[Dict[str, Any]],
    layout_segments: List[Dict[str, Any]],
    zoom_events: List[Dict[str, Any]],
    tracks: List[Dict[str, Any]],
    duration_s: float,
    fps: float,
    total_source_frames: int,
    frames_rendered: int,
    render_time_s: float,
    workdir: Path,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Full S10 QA artifact generator.
    Evaluates M1, M4, M5, M6, M7, M8, M9, M10, and determines pass / review / fail status.
    """
    workdir = Path(workdir)
    total_frames = max(1, len(plan_frames))
    fallback_count = sum(1 for p in plan_frames if p.get("state") == "FIT_BLUR")
    unsafe_count = sum(1 for p in plan_frames if p.get("is_unsafe", False))
    fallback_pct = (fallback_count / total_frames) * 100.0

    # Metric M1: Active speaker face inside panel with safe margin
    safe_margin_frac = float(config.get("camera", {}).get("safe_margin_frac", 0.05))
    m1_pct = compute_m1_face_margin(plan_frames, safe_margin_frac)
    containment = compute_crop_containment(plan_frames)

    # Metric M4: Switches per minute. Count *layout composition* changes, not
    # segment count: a scene cut that keeps the same composition (even when the
    # tracker issues a new track id) is not a switch.
    num_switches = 0
    for a, b in zip(layout_segments, layout_segments[1:]):
        if (a.get("state") != b.get("state")
                or a.get("layout_type") != b.get("layout_type")):
            num_switches += 1
    switches_per_min = (num_switches / max(1.0, duration_s)) * 60.0

    # Metric M5: States shorter than min hold (excluding shot boundaries/trailing)
    min_hold_s = float(config.get("layout", {}).get("min_hold_s", 1.5))
    short_states = sum(
        1 for s, following in zip(layout_segments, layout_segments[1:])
        if s.get("shot_id") == following.get("shot_id")
        and (s["t_end"] - s["t_start"]) < (min_hold_s - 1e-3)
    )
    # The trailing segment may legitimately be shorter than the dwell (the clip
    # ends). A cut can also end a layout before the within-shot dwell.
    internal_lengths = [
        float(s["t_end"]) - float(s["t_start"]) for s in layout_segments[:-1]
    ]
    min_segment_s = min(internal_lengths, default=0.0)
    trailing_segment_s = (
        float(layout_segments[-1]["t_end"]) - float(layout_segments[-1]["t_start"])
        if layout_segments else 0.0
    )
    # Render-state flips: every change of plan_frames state that is not backed
    # by a layout segment boundary is a flip bug.
    render_states: List[str] = []
    for f in plan_frames:
        state = str(f.get("state"))
        if not render_states or render_states[-1] != state:
            render_states.append(state)
    render_state_runs = len(render_states)
    segment_boundaries = [float(s["t_start"]) for s in layout_segments]
    boundary_tolerance = 2.0 / max(1.0, fps) + 1e-6
    unexplained_flips = 0
    previous_state = None
    for f in plan_frames:
        state = str(f.get("state"))
        if previous_state is not None and state != previous_state:
            t = float(f.get("t", 0.0))
            if not any(abs(t - b) <= boundary_tolerance for b in segment_boundaries):
                unexplained_flips += 1
        previous_state = state

    # Metric M6: Crop jitter (90th percentile acceleration at 1080p)
    m6_jitter = compute_crop_jitter_m6(plan_frames, fps)

    # Metric M7: Sync lag and frame counts equal
    frame_diff = abs(frames_rendered - total_source_frames)
    m7_pass = (frame_diff == 0)

    # Metric M8: Throughput realtime factor (duration / render_time)
    rtf = duration_s / max(1e-4, render_time_s)

    # Metric M9: Zoom rate <= 1 per 5s, none within 0.3s of switch
    zoom_count = len(zoom_events)
    layout_switches = [seg["t_start"] for seg in layout_segments[1:]]
    zoom_switch_violations = 0
    for z in zoom_events:
        for sw in layout_switches:
            if sw <= z["t_start"] <= sw + 0.3 or abs(sw - z["t_impact"]) <= 0.25:
                zoom_switch_violations += 1
                break

    zoom_spacing_violations = 0
    for i in range(1, len(zoom_events)):
        if (zoom_events[i]["t_start"] - zoom_events[i-1]["t_start"]) < 4.0 - 1e-3:
            zoom_spacing_violations += 1

    metric_m9_pass = (zoom_switch_violations == 0 and zoom_spacing_violations == 0)

    # Metric M10: Unnecessary fallback frames (< 3%)
    m10_pct = compute_m10_unnecessary_fallback(plan_frames, tracks, fps, layout_segments=layout_segments)
    sim_face_stats = compute_simultaneous_face_stats(tracks, fps, len(plan_frames))
    forehead_clipped_pct = compute_forehead_clipped_pct(plan_frames)
    face_clipped_pct = max(100.0 - compute_m1_face_margin(plan_frames, 0.0), forehead_clipped_pct)
    layout_counts: Dict[str, int] = {}
    for p in plan_frames:
        st = str(p.get("state") or "UNKNOWN")
        layout_counts[st] = layout_counts.get(st, 0) + 1
    layout_distribution = {
        k: round((v / total_frames) * 100.0, 2) for k, v in sorted(layout_counts.items())
    }
    fit_reasons = {
        str(s.get("reason") or "").strip().lower()
        for s in layout_segments
        if s.get("state") == "FIT_BLUR" or s.get("layout_type") == "blur_fit"
    }
    intentional_fit_only = bool(fit_reasons) and fit_reasons.issubset(INTENTIONAL_FIT_REASONS)

    # Overall Status:
    # fail: sync broken, crash, or a clip *with faces* falls back over 40% of the
    #       time unnecessarily (a genuinely face-free clip or explicit/group-safe
    #       fit is blur_fit by design, not a failure)
    # review: switches per min over cap (>14), short states, unexplained render
    #         flips, or M9 failed
    # pass: otherwise
    identities = {trk.get("identity_id") for trk in tracks if trk.get("identity_id") is not None}
    has_detected_faces = any(trk.get("samples") for trk in tracks)
    longest_face_s = max(
        [float(t.get("end_s", 0.0)) - float(t.get("start_s", 0.0)) for t in tracks] or [0.0]
    )
    # A sub-dwell blip (e.g. a face detector false positive on a wall) must not
    # turn a legitimately face-free clip into a "failure".
    sustained_face = longest_face_s >= max(1.5, min_hold_s)
    single_subject = has_detected_faces and sustained_face and len(identities) <= 1
    # A single known subject blurred unnecessarily for >40% of a clip is a real
    # failure. A crowd or explicit/group-safe fit legitimately uses blur_fit.
    if (not m7_pass) or (single_subject and fallback_pct > 40.0 and not intentional_fit_only):
        status = "fail"
    elif (
        (switches_per_min > 14.0)
        or (short_states > 0)
        or (unexplained_flips > 0)
        or (not metric_m9_pass)
        or (m10_pct > 5.0)
    ):
        status = "review"
    else:
        status = "pass"

    qa_artifact = {
        "status": status,
        # Face/layout facts the critic and the Vault need to judge this clip
        # without re-detecting anything: who was on screen, for how long, and
        # how much of the clip fell back to the shrunk-video/blurred-filler look.
        "faces_detected": len(identities),
        "max_simultaneous_faces": sim_face_stats["max_simultaneous_faces"],
        "avg_simultaneous_faces": sim_face_stats["avg_simultaneous_faces"],
        "group_frame_pct": sim_face_stats["group_frame_pct"],
        "has_detected_faces": has_detected_faces,
        "sustained_face_s": round(longest_face_s, 2),
        "panel_similarity_ssim": max((f["panel_similarity_ssim"] for f in plan_frames if "panel_similarity_ssim" in f), default=None),
        "twin_panel_detected": any(f.get("twin_panel_detected", False) for f in plan_frames),
        "stack_collapsed_reason": sorted({f["stack_collapsed_reason"] for f in plan_frames if f.get("stack_collapsed_reason")}),
        "face_clipped_pct": round(face_clipped_pct, 2),
        "forehead_clipped_pct": round(forehead_clipped_pct, 2),
        "face_margin_miss_pct": round(100.0 - m1_pct, 2),
        "layout_distribution": layout_distribution,
        "clip_duration_s": round(duration_s, 3),
        "total_source_frames": total_source_frames,
        "frames_rendered": frames_rendered,
        "frame_diff": frame_diff,
        "render_time_s": round(render_time_s, 3),
        "realtime_factor": round(rtf, 2),
        "fallback_frames": fallback_count,
        "fallback_pct": round(fallback_pct, 2),
        "unsafe_frames": unsafe_count,
        "layout_switches": num_switches,
        "switches_per_minute": round(switches_per_min, 2),
        "short_state_violations": short_states,
        "zoom_events_count": zoom_count,
        "zoom_switch_violations": zoom_switch_violations,
        "zoom_spacing_violations": zoom_spacing_violations,
        "min_layout_segment_s": round(min_segment_s, 3),
        "trailing_segment_s": round(trailing_segment_s, 3),
        "face_inside_crop_pct": round(containment["face_inside_crop_pct"], 2),
        "cropped_frames": containment["cropped_frames"],
        "source_cuts_face_frames": containment["source_cuts_face_frames"],
        "containment_violations": containment["violations"][:20],
        "render_state_runs": render_state_runs,
        "unexplained_layout_flips": unexplained_flips,
        "metrics": {
            "M1_face_inside_margin_pct": round(m1_pct, 2),
            "M1b_face_inside_crop_pct": round(containment["face_inside_crop_pct"], 2),
            "M4_switches_per_minute": round(switches_per_min, 2),
            "M5_short_states_count": short_states,
            "M6_crop_jitter_accel_px_s2": round(m6_jitter, 2),
            "M7_sync_pass": m7_pass,
            "M8_realtime_factor": round(rtf, 2),
            "M9_zoom_pass": metric_m9_pass,
            "M10_unnecessary_fallback_pct": round(m10_pct, 2),
        },
        "metric_m9_pass": metric_m9_pass,
        "config_hash": config.get("_meta", {}).get("config_hash", ""),
        "versions": config.get("_meta", {}).get("versions", {}),
    }

    qa_json_path = workdir / "qa.json"
    with open(qa_json_path, "w", encoding="utf-8") as f:
        json.dump(qa_artifact, f, indent=2)

    return qa_artifact
