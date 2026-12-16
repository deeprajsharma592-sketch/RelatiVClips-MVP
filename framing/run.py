"""
RelatiV Dynamic Framing — CLI Orchestration Entrypoint (spec-0.1).
Usage:
  python -m framing.run --clip clip.mp4 --workdir ./work --out out.mp4 [--words words.json] [--impact impact.json] [--debug-overlay]
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import load_config
from .s1_normalize import normalize_media, rebase_timestamps
from .s2_shots import detect_shots
from .s3_faces import detect_and_track_faces
from .s4_speech import attribute_speech_pipeline
from .s5_turns import compute_turns
from .layout_engine import build_edit_document, build_edit_segments
from .layout_policy import shot_context
from .crop_planner import box_inside, clip_to_frame
from . import vision as _vision
from .layout_policy import analyze_visual_context, choose_layout
from .s8_zoom import (
    validate_impact_words,
    detect_loudness_peaks,
    plan_zoom_events,
    compute_frame_zoom_scale,
    apply_zoom_to_crop,
)
from .s9_render import context_scene_panel_height, render_video
from .s10_qa import generate_qa_report


def compute_source_sha256(path: str | Path) -> str:
    """Content hash of the source clip (used by edit.json + the artefact cache)."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]



def _face_to_output(face, crop, out_w, out_h, y_offset=0):
    """Map a source [x,y,w,h] face through the exact final crop."""
    if not face or not crop:
        return None
    if isinstance(face, dict):
        fx = float(face.get("x") or face.get("x1") or 0)
        fy = float(face.get("y") or face.get("y1") or 0)
        fw = float(face.get("w") or 0)
        fh = float(face.get("h") or 0)
    elif len(face) >= 4:
        fx, fy, fw, fh = map(float, face[:4])
    else:
        return None

    if isinstance(crop, dict):
        cx = float(crop.get("x1") or crop.get("x") or 0)
        cy = float(crop.get("y1") or crop.get("y") or 0)
        cw = float(crop.get("w") or 0)
        ch = float(crop.get("h") or 0)
    elif len(crop) >= 4:
        cx, cy, x2, y2 = map(float, crop[:4])
        cw, ch = x2 - cx, y2 - cy
    else:
        return None

    if cw <= 0 or ch <= 0:
        return None

    pad_x, pad_y = fw * 0.12, fh * 0.12
    x1 = (fx - pad_x - cx) * out_w / max(1.0, cw)
    y1 = (fy - pad_y - cy) * out_h / max(1.0, ch) + y_offset
    x2 = (fx + fw + pad_x - cx) * out_w / max(1.0, cw)
    y2 = (fy + fh + pad_y - cy) * out_h / max(1.0, ch) + y_offset
    return [round(max(0.0, x1), 1), round(max(y_offset, y1), 1), round(min(out_w, x2), 1), round(min(y_offset + out_h, y2), 1)]


def _build_subject_track(plan_frames, fps, out_w, out_h, scene_h):
    """Extract a cached 5fps face track in final 1080x1920 coordinates."""
    step = max(1, int(round(fps / 5.0)))
    track = []
    for item in plan_frames[::step]:
        faces = item.get("faces") or []
        box = None
        if faces:
            if item.get("state") == "CONTEXT_STACK":
                tracked_h = out_h - scene_h
                offset = scene_h if item.get("context_position") == "top" else 0
                box = _face_to_output(faces[0], item.get("crop"), out_w, tracked_h, offset)
            elif item.get("state") == "SINGLE":
                box = _face_to_output(faces[0], item.get("crop"), out_w, out_h)
            elif item.get("state") == "STACK" and item.get("panels"):
                from .grid import panel_rects
                panels = item["panels"]
                rects = panel_rects(len(panels), out_w, out_h, item.get("scene_height", 0),
                                    item.get("context_position", "top"))
                for panel, (x, y, w, h) in zip(panels, rects):
                    face = _face_to_output(panel.get("face_box"), panel.get("crop"), w, h, y)
                    if face:
                        face[0] += x
                        face[2] += x
                        track.append({"t": round(float(item["t"]), 3), "face_box": face, "person_box": None})
        if box:
            track.append({"t": round(float(item.get("t", 0)), 3), "face_box": box, "person_box": None})
    return track


def _subject_safe_subtitle(subtitle_path, workdir, subject_track):
    if not subtitle_path or not Path(subtitle_path).exists() or not subject_track:
        return subtitle_path, []
    source = Path(subtitle_path)
    lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    indexed, groups, current, visible = [], [], [], None
    def seconds(value):
        h, m, rest = value.split(":"); s, cs = rest.split(".")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(cs) / 100
    for index, line in enumerate(lines):
        if not line.startswith("Dialogue:"):
            continue
        fields = line.split(",", 9)
        if len(fields) != 10:
            continue
        plain = re.sub(r"\{[^}]*\}", "", fields[9]).replace(r"\N", " ").strip()
        if current and plain != visible:
            groups.append(current); current = []
        visible = plain; current.append((index, fields, seconds(fields[1]), seconds(fields[2])))
    if current: groups.append(current)
    placement_groups = [{"start": g[0][2], "end": g[-1][3], "block_size": (860, 230)} for g in groups]
    from backend.captioning.placement import choose_layout
    layout = choose_layout(placement_groups, subject_track, "impact")
    for group, position in zip(groups, layout):
        for index, fields, _, _ in group:
            fields[9] = re.sub(r"\\pos\([^)]*\)", rf"\\pos({int(position['x'])},{int(position['y'])})", fields[9])
            lines[index] = ",".join(fields)
    adjusted = workdir / "captions_subject_safe.ass"
    adjusted.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (workdir / "subject_track.json").write_text(json.dumps(subject_track, indent=2), encoding="utf-8")
    return adjusted, layout


def _ass_timestamp_to_seconds(value: str) -> float | None:
    try:
        h, m, rest = value.strip().split(":")
        s, cs = rest.split(".")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(cs) / 100.0
    except Exception:
        return None


def _caption_safe_subtitle(
    subtitle_path: str | Path | None,
    workdir: Path,
    layout_mode: str,
    context_position: str,
    seam_y: int | None = None,
    context_intervals: list[tuple[float, float]] | None = None,
) -> str | Path | None:
    """Pin captions to the seam between scene and tracked panels.

    When ``context_intervals`` is provided, only dialogue lines whose midpoint
    falls inside an actual context-stack segment are pinned to ``seam_y``;
    lines during portrait/single-face/grid/fit segments keep their subject-safe
    placement instead of cutting across a close-up speaker's face.
    """
    if layout_mode != "context" or not subtitle_path or not Path(subtitle_path).exists():
        return subtitle_path
    if context_intervals is not None and not context_intervals:
        return subtitle_path
    source = Path(subtitle_path)
    text = source.read_text(encoding="utf-8", errors="replace")
    pin_all = context_intervals is None
    style_lines = []
    for line in text.splitlines():
        if pin_all and line.startswith("Style: Default,"):
            prefix, payload = line.split(": ", 1)
            fields = payload.split(",")
            if len(fields) >= 23:
                fields[18] = "5"
                fields[21] = "0"
                line = f"{prefix}: {','.join(fields)}"
        elif line.startswith("Dialogue:") and seam_y is not None:
            prefix, payload = line.split(":", 1)
            fields = payload.lstrip().split(",", 9)
            if len(fields) == 10:
                should_pin = pin_all
                if not pin_all and context_intervals:
                    start_s = _ass_timestamp_to_seconds(fields[1])
                    end_s = _ass_timestamp_to_seconds(fields[2])
                    if start_s is not None and end_s is not None:
                        mid = 0.5 * (start_s + end_s)
                        should_pin = any((a - 0.05) <= mid <= (b + 0.05) for a, b in context_intervals)
                if should_pin:
                    body = fields[9]
                    if re.search(r"\\pos\([^)]*\)", body):
                        body = re.sub(r"\\pos\([^)]*\)", rf"\\pos(540,{int(seam_y)})", body)
                        if r"\an" not in body:
                            body = r"{\an5}" + body
                    else:
                        body = rf"{{\an5\pos(540,{int(seam_y)})}}" + body
                    fields[9] = body
                    line = f"{prefix}: {','.join(fields)}"
        style_lines.append(line)
    adjusted = workdir / "captions_context_safe.ass"
    adjusted.write_text("\n".join(style_lines) + "\n", encoding="utf-8")
    return adjusted


def run_pipeline(
    clip_path: str | Path,
    output_path: str | Path,
    workdir: str | Path,
    config_path: str | Path | None = None,
    words_path: str | Path | None = None,
    impact_path: str | Path | None = None,
    debug_overlay: bool = False,
    subtitles_path: str | Path | None = None,
    layout_mode: str = "auto",
    context_position: str = "top",
    content_hint: str | None = None,
    drop_secondary_track: bool = False,
    speaker_turns=(),
) -> Dict[str, Any]:
    """Execute the framing pipeline end-to-end writing artifacts to workdir."""
    config = load_config(config_path)
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    # ── Stage 1: Normalize
    norm_result = normalize_media(clip_path, workdir, config)
    norm_video = norm_result["normalized_video_path"]
    audio_path = norm_result["audio_wav_path"]
    fps = norm_result["fps"]
    duration_s = norm_result["duration_s"]
    total_frames = norm_result.get("frame_count") or int(round(duration_s * fps))
    src_w = norm_result["width"]
    src_h = norm_result["height"]

    # Rebase optional words.json if provided
    words_rebased = []
    if words_path and Path(words_path).exists():
        with open(words_path, "r", encoding="utf-8") as f:
            raw_words = json.load(f)
        words_rebased = rebase_timestamps(raw_words, norm_result.get("clip_start_s", 0.0))
        with open(workdir / "words.json", "w", encoding="utf-8") as f:
            json.dump(words_rebased, f, indent=2)

    # ── Stage 2: Shot Detection
    shots_res = detect_shots(norm_video, workdir, config)
    shots = shots_res if isinstance(shots_res, list) else shots_res.get("shots", [])

    # ── Stage 3: Face Detection & Tracking
    faces_res = detect_and_track_faces(norm_video, shots, workdir, config)
    tracks = faces_res if isinstance(faces_res, list) else faces_res.get("tracks", [])

    if drop_secondary_track:
        tracks = [track for track in tracks if track.get("panel_label") != "P2"]

    # ── Stage 4: Speech & Diarization
    speech_data = attribute_speech_pipeline(
        wav_path=audio_path,
        tracks_data=tracks,
        speaker_turns=speaker_turns,
        total_frames=total_frames,
        fps=fps,
        workdir=workdir,
        config=config,
    )

    # ── Stage 5: Turns
    turns_data = compute_turns(
        speech_intervals=speech_data.get("intervals", []),
        workdir=workdir,
        config=config,
    )

    # ── Stage 6: Layout Planner (single source of truth)
    # Profile: choose_layout is only a coarse content hint now (captions/QA use
    # it); the actual layout is decided per shot by layout_engine with real
    # co-occurring identities and the configured within-shot dwell.
    context_signals = analyze_visual_context(norm_video, tracks)
    embedded_hints = shot_context(norm_video, shots, tracks, layout_mode, content_hint)
    layout_decision = choose_layout(
        requested_mode=layout_mode,
        context_position=context_position,
        content_hint=content_hint,
        signals=context_signals,
    )

    plan_result = build_edit_segments(
        tracks=tracks,
        shots=shots,
        src_w=src_w,
        src_h=src_h,
        fps=fps,
        config=config,
        speech_frames=speech_data.get("frames", []),
        scene_position=layout_decision.context_position,
        content_hints=embedded_hints,
    )
    planned = plan_result.get("planned", [])
    layout_segments = plan_result.get("legacy", [])
    layout_diagnostics = plan_result.get("diagnostics", {})
    for seg in layout_segments:
        seg.setdefault("t_start", seg.get("t0", 0.0))
        seg.setdefault("t_end", seg.get("t1", 0.0))
        seg.setdefault("state", "FIT_BLUR")
        seg["t_start"] = round(float(seg["t_start"]), 4)
        seg["t_end"] = round(float(seg["t_end"]), 4)

    # Keep the historical layout.json artefact for older tooling/tests. The
    # authoritative document is edit.json (written below).
    with open(workdir / "layout.json", "w", encoding="utf-8") as f:
        json.dump({
            "_meta": {
                "config_hash": config.get("_meta", {}).get("config_hash"),
                "versions": config.get("_meta", {}).get("versions"),
                "planner": "layout_engine",
                "diagnostics": layout_diagnostics,
            },
            "layout_segments": layout_segments,
        }, f, indent=2)

    # ── Stage 8: Zoom Planner (impact words / loudness peaks)
    impact_candidates = []
    if impact_path and Path(impact_path).exists():
        with open(impact_path, "r", encoding="utf-8") as f:
            impact_candidates.extend(json.load(f))
    elif (workdir / "impact.json").exists():
        with open(workdir / "impact.json", "r", encoding="utf-8") as f:
            try:
                impact_candidates.extend(json.load(f))
            except Exception:
                pass

    zoom_cfg = config.get("zoom", {})
    if words_rebased and zoom_cfg.get("validate_impact_words", True):
        impact_candidates = validate_impact_words(impact_candidates, words_rebased)

    use_loudness = zoom_cfg.get("loudness_peaks", True)
    if use_loudness and (not impact_candidates or zoom_cfg.get("mode") == "both"):
        if audio_path and Path(audio_path).exists():
            loudness_candidates = detect_loudness_peaks(
                audio_path,
                min_separation_s=float(zoom_cfg.get("min_spacing_s", 4.0)),
            )
            impact_candidates.extend(loudness_candidates)

    layout_switches = [seg["t_start"] for seg in layout_segments[1:]]
    zoom_events = plan_zoom_events(
        candidate_words=impact_candidates,
        layout_switches=layout_switches,
        clip_duration_s=duration_s,
        config=config,
    )

    with open(workdir / "zoom_events.json", "w", encoding="utf-8") as f:
        json.dump(zoom_events, f, indent=2)

    # ── Stage 7: per-frame plan from the edit segments
    # Frames are derived from the segments, never re-classified per frame: that
    # is what caused the old SINGLE/STACK/FIT_BLUR flashing every 1-2 frames.
    safe_margin_frac = float(config.get("camera", {}).get("safe_margin_frac", 0.05))
    min_source_h_frac = float(config.get("camera", {}).get("min_source_height_frac", 0.90))
    output_cfg = config.get("output", {})
    output_w = int(output_cfg.get("width", 1080))
    output_h = int(output_cfg.get("height", 1920))

    seg_starts = [float(item["segment"].t0) for item in planned]

    def _segment_for(t: float) -> Dict[str, Any]:
        if not planned:
            return {}
        # 1e-6 tolerance: segment starts are frame-snapped, frame times come
        # from f_idx/fps, so the two can differ by float representation error.
        idx = max(0, min(len(planned) - 1, bisect.bisect_right(seg_starts, t + 1e-6) - 1))
        return planned[idx]

    def _panel_frame(panel: Optional[Dict[str, Any]], local_idx: int) -> Optional[Dict[str, Any]]:
        if not panel:
            return None
        frames = panel.get("frames") or []
        if not frames:
            return None
        return frames[max(0, min(len(frames) - 1, local_idx))]

    def _last_face_box(panel: Optional[Dict[str, Any]], local_idx: int) -> Optional[List[float]]:
        """Nearest known face box so the renderer never sees an empty face list
        inside a single/stack segment (that used to trigger a blur flash)."""
        if not panel:
            return None
        frames = panel.get("frames") or []
        if not frames:
            return None
        local_idx = max(0, min(len(frames) - 1, local_idx))
        if frames[local_idx].get("face_box"):
            return frames[local_idx]["face_box"]
        for offset in range(1, len(frames)):
            for j in (local_idx - offset, local_idx + offset):
                if 0 <= j < len(frames) and frames[j].get("face_box"):
                    return frames[j]["face_box"]
        return None

    labels = {tr["track_id"]: tr.get("panel_label") for tr in tracks}
    plan_frames: List[Dict[str, Any]] = []
    all_norm_crops: List[Dict[str, Any]] = []
    for f_idx in range(total_frames):
        t = f_idx / fps
        item = _segment_for(t)
        seg = item.get("segment") if item else None
        layout_type = seg.type if seg else "blur_fit"
        local_idx = int(round((t - seg.t0) * fps)) if seg else f_idx
        active_speaker = (
            speech_data["frames"][f_idx]["speaker"]
            if f_idx < len(speech_data.get("frames", [])) else "unknown"
        )

        if layout_type == "single_face" and item.get("panels"):
            panel = item["panels"][0]
            pf = _panel_frame(panel, local_idx) or {}
            face_box = _last_face_box(panel, local_idx)
            _cx, _cy, _cw, _ch = (float(v) for v in (pf.get("crop") or [0, 0, src_w, src_h]))
            # plan_frames/s9_render use the legacy [x1, y1, x2, y2] crop format.
            crop = [_cx, _cy, _cx + _cw, _cy + _ch]
            contains_face = bool(pf.get("contains_face", True))
            contains_margin = bool(pf.get("contains_margin", True))
            zoom_scale = compute_frame_zoom_scale(t, zoom_events)
            if zoom_scale > 1.0001 and face_box:
                zoomed, zoom_unsafe = apply_zoom_to_crop(
                    crop=crop,
                    zoom_scale=zoom_scale,
                    face_box=face_box,
                    src_w=src_w,
                    src_h=src_h,
                    safe_margin_frac=safe_margin_frac,
                    min_source_height_frac=min_source_h_frac,
                )
                # Only keep the punch-in when it still contains the full face and
                # does not violate safe margin when the base crop satisfied it.
                zoomed_xywh = [zoomed[0], zoomed[1], zoomed[2] - zoomed[0], zoomed[3] - zoomed[1]]
                vis_face = clip_to_frame(face_box, src_w, src_h)
                zoom_margin_ok = box_inside(zoomed_xywh, vis_face, safe_margin_frac)
                if zoom_unsafe or not box_inside(zoomed_xywh, vis_face, 0.0) or (contains_margin and not zoom_margin_ok):
                    zoom_scale = 1.0
                else:
                    crop = zoomed
                    contains_face = True
                    contains_margin = zoom_margin_ok
            plan_frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "SINGLE",
                "layout_type": "single_face",
                "crop": [round(float(v), 3) for v in crop],
                "speaker": active_speaker,
                "is_unsafe": False,
                "contains_face": contains_face,
                "contains_face_margin": contains_margin,
                "face_valid": bool(pf.get("face_fully_visible", True)),
                "face_present": bool(pf.get("face_present", bool(face_box))),
                "is_content_crop": bool(pf.get("is_content_crop", item.get("is_content_crop", False))),
                "faces": [face_box] if face_box else [],
                "track_id": panel.get("track_id"),
                "zoom_scale": round(zoom_scale, 4),
            })

        elif layout_type in {"stack_2", "stack_n"} and len(item.get("panels") or []) >= 2:
            panels_out = []
            faces_out = []
            contains = True
            margin_ok = True
            any_present = False
            all_visible = True
            for index, panel in enumerate(item["panels"]):
                name = ("top", "bottom")[index] if layout_type == "stack_2" else f"cell_{index}"
                pf = _panel_frame(panel, local_idx) or {}
                face_box = _last_face_box(panel, local_idx)
                crop = pf.get("crop") or [0, 0, src_w, src_h]
                panels_out.append({
                    "panel": name,
                    "label": labels.get(panel["track_id"]),
                    "track": f"T{panel.get('track_id')}",
                    "track_id": panel.get("track_id"),
                    "crop": {
                        "x1": round(float(crop[0]), 3),
                        "y1": round(float(crop[1]), 3),
                        "w": round(float(crop[2]), 3),
                        "h": round(float(crop[3]), 3),
                    },
                    "face_box": face_box,
                    "is_unsafe": False,
                })
                if face_box:
                    faces_out.append(face_box)
                contains = contains and bool(pf.get("contains_face", True))
                margin_ok = margin_ok and bool(pf.get("contains_margin", True))
                any_present = any_present or bool(pf.get("face_present", bool(face_box)))
                all_visible = all_visible and bool(pf.get("face_fully_visible", True))
            plan_frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "STACK",
                "layout_type": layout_type,
                "scene_height": item.get("scene_height", 0),
                "context_position": seg.scene_position,
                "panels": panels_out,
                "speaker": active_speaker,
                "is_unsafe": False,
                "contains_face": contains,
                "contains_face_margin": margin_ok,
                "face_valid": all_visible,
                "face_present": any_present,
                "faces": faces_out,
                "zoom_scale": 1.0,
            })

        elif layout_type == "facecam_stack" and item.get("panels"):
            panel = item["panels"][0]
            pf = _panel_frame(panel, local_idx) or {}
            face_box = _last_face_box(panel, local_idx)
            _cx, _cy, _cw, _ch = (float(v) for v in (pf.get("crop") or [0, 0, src_w, src_h]))
            crop = [_cx, _cy, _cx + _cw, _cy + _ch]
            plan_frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "CONTEXT_STACK",
                "layout_type": "facecam_stack",
                "crop": [round(float(v), 3) for v in crop],
                "context_position": seg.scene_position if seg else "top",
                "speaker": active_speaker,
                "is_unsafe": False,
                "contains_face": bool(pf.get("contains_face", True)),
                "contains_face_margin": bool(pf.get("contains_margin", True)),
                "face_valid": bool(pf.get("face_fully_visible", True)),
                "face_present": bool(pf.get("face_present", bool(face_box))),
                "faces": [face_box] if face_box else [],
                "scene_crop": item.get("scene_crop"),
                "track_id": panel.get("track_id"),
                "zoom_scale": 1.0,
            })

        else:
            fit_faces = []
            for trk in tracks:
                box = _vision.track_box_at(trk, t)
                if box is not None:
                    fit_faces.append([round(float(v), 2) for v in box[:4]])
            content_box = item.get("content_box")
            fit_contains = True
            if content_box and fit_faces:
                fit_contains = all(
                    box_inside(content_box, clip_to_frame(fb, src_w, src_h), 0.0)
                    for fb in fit_faces
                )
            plan_frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "FIT_BLUR",
                "layout_type": "blur_fit",
                "fit_reason": seg.reason if seg else "blur_fit",
                "content_box": content_box,
                "speaker": active_speaker,
                "faces": fit_faces,
                "is_unsafe": False,
                "contains_face": fit_contains,
                "contains_face_margin": fit_contains,
                "face_valid": True,
                "face_present": bool(fit_faces),
                "zoom_scale": 1.0,
            })

    # ── Edit document (§0.1): the single source of truth for preview + render
    try:
        source_sha = compute_source_sha256(clip_path)
    except OSError:
        source_sha = ""
    edit_document = build_edit_document(
        clip_id=Path(clip_path).stem,
        fps=fps,
        duration_s=duration_s,
        source={
            "path": str(clip_path),
            "sha256": source_sha,
            "hashes": {
                "transcript": _stable_hash(words_rebased),
                "detections": _stable_hash(tracks),
                "layout": _stable_hash([s.get("layout_type") for s in layout_segments]),
            },
        },
        planned=planned,
        src_w=src_w,
        src_h=src_h,
        out_size=(output_w, output_h),
        extra={
            "layout_diagnostics": layout_diagnostics,
        },
    )
    with open(workdir / "edit.json", "w", encoding="utf-8") as f:
        json.dump(edit_document, f, indent=2)
    edit_json_path = workdir / "edit.json"

    # Frame-accurate containment audit (honest, before any renderer fallback).
    audited = [
        f for f in plan_frames
        if f.get("faces") and f.get("face_present", True)
        and f.get("layout_type") in {"single_face", "stack_2", "stack_n", "facecam_stack"}
    ]
    source_cut = [f for f in audited if f.get("face_valid", True) is False]
    contained = [f for f in audited if f.get("contains_face")]
    margin_contained = [f for f in audited if f.get("contains_face_margin")]
    face_audit = {
        "cropped_frames": len(audited),
        "face_inside_crop_pct": round(100.0 * len(contained) / max(1, len(audited)), 3),
        "face_inside_margin_pct": round(100.0 * len(margin_contained) / max(1, len(audited)), 3),
        "source_cuts_face_frames": len(source_cut),
        "violations": [
            {"t": f["t"], "layout_type": f.get("layout_type"), "crop": f.get("crop") or [p["crop"] for p in f.get("panels", [])], "faces": f.get("faces")}
            for f in audited if not f.get("contains_face")
        ][:20],
    }

    plan_json_path = workdir / "plan.json"
    with open(plan_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "frames": plan_frames,
            "layout_segments": layout_segments,
            "edit_json_path": str(edit_json_path),
            "layout_decision": asdict(layout_decision),
            "layout_diagnostics": layout_diagnostics,
            "face_audit": face_audit,
            "zoom_events": zoom_events,
            "config_hash": config.get("_meta", {}).get("config_hash"),
            "versions": config.get("_meta", {}).get("versions"),
        }, f, indent=2)

    # ── Stage 9: Render Output
    scene_h = context_scene_panel_height(src_w, src_h, output_w, output_h)
    subject_track = _build_subject_track(plan_frames, fps, output_w, output_h, scene_h)
    subject_safe_subtitles, caption_layout = _subject_safe_subtitle(subtitles_path, workdir, subject_track)
    # The effective layout mode now comes from the planned frames, not from the
    # coarse hint. Both facecam_stack and a host grid may contain the scene.
    has_context_stack = any(f.get("state") == "CONTEXT_STACK" or f.get("scene_height") for f in plan_frames)
    effective_layout_mode = "context" if has_context_stack else "portrait"

    context_intervals = [
        (float(item["segment"].t0), float(item["segment"].t1))
        for item in planned
        if item["segment"].type == "facecam_stack" or item.get("scene_height")
    ]
    seam_y = scene_h if layout_decision.context_position == "top" else output_h - scene_h
    render_subtitles = _caption_safe_subtitle(
        subject_safe_subtitles,
        workdir,
        effective_layout_mode,
        layout_decision.context_position,
        seam_y,
        context_intervals=context_intervals,
    )
    render_result = render_video(
        norm_video_path=norm_video,
        plan_frames=plan_frames,
        output_path=output_path,
        config=config,
        debug_overlay=debug_overlay,
        subtitle_path=render_subtitles,
    )

    # Persist any render-time stack collapses alongside the QA report.
    with open(plan_json_path, "r", encoding="utf-8") as f:
        rendered_plan = json.load(f)
    rendered_plan["frames"] = plan_frames
    with open(plan_json_path, "w", encoding="utf-8") as f:
        json.dump(rendered_plan, f, indent=2)

    # ── Stage 10: Generate QA Report (Metrics M1-M10, Status pass/review/fail)
    qa_artifact = generate_qa_report(
        plan_frames=plan_frames,
        layout_segments=layout_segments,
        zoom_events=zoom_events,
        tracks=tracks,
        duration_s=duration_s,
        fps=fps,
        total_source_frames=total_frames,
        frames_rendered=render_result["frames_rendered"],
        render_time_s=render_result.get("render_time_s", 1.0),
        workdir=workdir,
        config=config,
    )

    actual = effective_layout_mode
    if not has_context_stack and any(f["state"] == "STACK" for f in plan_frames):
        actual = "conversation"
    elif all(f["state"] == "FIT_BLUR" for f in plan_frames):
        actual = "fit"
    qa_artifact["layout_decision"] = {
        **asdict(layout_decision), "mode": actual,
        "requested_mode": layout_mode,
        "reason": ", ".join(sorted({s["reason"] for s in layout_segments})),
    }
    qa_artifact["diarized_frames"] = speech_data.get("diarized_frames", 0)
    qa_artifact["subject_track"] = subject_track
    qa_artifact["caption_layout"] = caption_layout
    qa_artifact["edit_document"] = edit_document
    qa_artifact["edit_json_path"] = str(edit_json_path)
    qa_artifact["face_audit"] = face_audit
    qa_artifact["layout_diagnostics"] = layout_diagnostics
    with open(workdir / "qa.json", "w", encoding="utf-8") as f:
        json.dump(qa_artifact, f, indent=2)

    return qa_artifact


def main():
    parser = argparse.ArgumentParser(description="RelatiV Dynamic Framing (spec-0.1)")
    parser.add_argument("--clip", required=True, help="Input video clip path")
    parser.add_argument("--out", required=True, help="Output 1080x1920 MP4 path")
    parser.add_argument("--workdir", default="./work", help="Working directory for artifacts")
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    parser.add_argument("--words", default=None, help="Path to words.json")
    parser.add_argument("--impact", default=None, help="Path to impact.json")
    parser.add_argument("--debug-overlay", action="store_true", help="Draw debug HUD, faces, and crop rects")
    parser.add_argument("--layout-mode", choices=["auto", "portrait", "context", "conversation", "fit"], default="auto")
    parser.add_argument("--context-position", choices=["top", "bottom"], default="top")
    parser.add_argument("--content-hint", default=None)

    args = parser.parse_args()
    run_pipeline(
        clip_path=args.clip,
        output_path=args.out,
        workdir=args.workdir,
        config_path=args.config,
        words_path=args.words,
        impact_path=args.impact,
        debug_overlay=args.debug_overlay,
        layout_mode=args.layout_mode,
        context_position=args.context_position,
        content_hint=args.content_hint,
    )


if __name__ == "__main__":
    main()
