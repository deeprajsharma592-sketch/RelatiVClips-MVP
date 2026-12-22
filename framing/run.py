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
import os
from time import monotonic
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import analysis_cache
from .caption_layout import place_ass
from .caption_geometry import _caption_geometry, _face_to_output, _subject_safe_subtitle
from .output_audit import audit_output, shot_repairs
from .config import load_config
from .s1_normalize import normalize_media, rebase_timestamps
from .s2_shots import detect_shots
from .s3_faces import detect_and_track_faces
from .s4_speech import attribute_speech_pipeline
from .s5_turns import compute_turns
from .layout_engine import build_edit_document, build_edit_segments
from .layout_policy import LayoutSamples, shot_context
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
from . import preflight as _preflight


def compute_source_sha256(path: str | Path) -> str:
    """Streaming SHA-256 of the source clip (kept for callers/tests that hash
    standalone; run_pipeline reuses its content fingerprint instead)."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _source_fingerprint(path: str | Path) -> str:
    """Content identity of the trimmed input; "" disables reuse for this run."""
    try:
        return analysis_cache.fingerprint_file(path)
    except OSError:
        return ""


def _capture_layout_samples(samples, video_path: str | Path) -> None:
    """Populate layout thumbnails when face tracking came from the cache.

    A fresh run captures these inside the tracking decode loop. Re-reading the
    same indices here keeps ``analyze_visual_context`` and ``shot_context``
    bit-identical on a retry without re-running detection: same frames, same
    resize path, same inset/context sets.
    """
    import cv2

    wanted = sorted(samples.context | samples.inset)
    if not wanted:
        return
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return
    try:
        for idx in wanted:
            if samples.remaining <= 0:
                break
            # Seek like the analysis fallback does: a handful of frames, not a
            # second full decode pass.
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if ok and frame is not None:
                samples.capture(int(idx), frame)
    finally:
        cap.release()


def _caption_safe_subtitle(
    subtitle_path: str | Path | None,
    workdir: Path,
    layout_mode: str,
    context_position: str,
    seam_y: int | None = None,
    context_intervals: list[tuple[float, float]] | None = None,
) -> str | Path | None:
    """Compatibility path for callers supplying only context intervals."""
    if (layout_mode != "context" or not subtitle_path or not Path(subtitle_path).exists()
            or seam_y is None or context_intervals == []):
        return subtitle_path
    transitions = {0: (context_position, seam_y)}
    if context_intervals is not None:
        transitions = {}
        for start, end in sorted(context_intervals):
            if end > start:
                transitions[round(start*100)] = (context_position, seam_y)
                transitions[round(end*100)] = ("portrait", None)
    return place_ass(subtitle_path, workdir / "captions_context_safe.ass",
                     transitions, [], (1080, 1920), seams_only=True)[0]


def _qa_layout_decision(
    layout_decision,
    layout_segments: List[Dict[str, Any]],
    plan_frames: List[Dict[str, Any]],
    layout_mode: str,
):
    """Layout payload shared by the pre-encode probe and the post-render QA.

    Returns ``(payload, has_context_stack, actual_mode)`` so the probe and the
    final report describe the same clip identically.
    """
    has_context_stack = any(
        f.get("state") == "CONTEXT_STACK" or f.get("scene_height") for f in plan_frames
    )
    actual = "context" if has_context_stack else "portrait"
    if not has_context_stack and any(f["state"] == "STACK" for f in plan_frames):
        actual = "conversation"
    elif all(f["state"] == "FIT_BLUR" for f in plan_frames):
        actual = "fit"
    payload = {
        **asdict(layout_decision),
        "mode": actual,
        "requested_mode": layout_mode,
        "reason": ", ".join(sorted({s["reason"] for s in layout_segments})),
    }
    return payload, has_context_stack, actual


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
    repair_shots=None,
    preflight_fail_fast: bool = False,
) -> Dict[str, Any]:
    """Execute the framing pipeline end-to-end writing artifacts to workdir."""
    config = load_config(config_path)
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    # Input-only analysis (normalise, shots, faces, speech) is the expensive
    # part and does not depend on the layout decision. QA retries reuse it from
    # the per-clip workdir; only planning/render/QA run again. See
    # analysis_cache for the content keys, bounds and validation.
    source_sha = _source_fingerprint(clip_path)
    analysis_reuse = {"normalize": False, "shots": False, "faces": False, "speech": False}

    # ── Stage 1: Normalize
    stage_ms = {}
    started = monotonic()
    norm_key = analysis_cache.stage_key("normalize", source_sha, config, {
        "preset": os.getenv("FRAMING_FFMPEG_PRESET", os.getenv("FFMPEG_PRESET", "veryfast")),
        "encoder": os.getenv("FFMPEG_ENCODER", ""),
    })
    norm_result = analysis_cache.load_normalization(workdir, norm_key)
    if norm_result is not None:
        analysis_reuse["normalize"] = True
    else:
        norm_result = normalize_media(clip_path, workdir, config)
        analysis_cache.save_normalization(workdir, norm_key, norm_result)
    stage_ms["normalize"] = round((monotonic() - started) * 1000)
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
    shots_started = monotonic()
    shots_key = analysis_cache.stage_key("shots", source_sha, config, {
        "fps": fps,
        "duration_s": duration_s,
        "size": [src_w, src_h],
    })
    shots_res = analysis_cache.load(workdir, "shots", shots_key, list)
    if shots_res is not None:
        analysis_reuse["shots"] = True
    else:
        shots_res = detect_shots(norm_video, workdir, config)
        analysis_cache.save(workdir, "shots", shots_key,
                            shots_res if isinstance(shots_res, list) else shots_res.get("shots", []))
    stage_ms["shots"] = round((monotonic() - shots_started) * 1000)
    shots = shots_res if isinstance(shots_res, list) else shots_res.get("shots", [])
    # Plan frames previously carried shot_id=None whenever no edit segment
    # covered them, so tracking drift looked like movement inside one shot and
    # static-span grouping could never fire. Keep the detected shot id.
    _shot_ranges = sorted(
        (int(s.get("start_frame", 0)), int(s.get("end_frame", 0)), s.get("shot_id"))
        for s in shots
        if isinstance(s, dict)
    )

    def _shot_id_at(frame_idx: int):
        for start, end, shot_id in _shot_ranges:
            if start <= frame_idx < end:
                return shot_id
        return None

    # ── Stage 3: Face Detection & Tracking
    samples = LayoutSamples(shots, total_frames, fps)
    started = monotonic()
    faces_key = analysis_cache.stage_key("faces", source_sha, config, {
        "fps": fps,
        "total_frames": int(total_frames),
        "size": [src_w, src_h],
        "shots": [[int(s.get("shot_id", 0)), int(s.get("start_frame", 0)),
                   int(s.get("end_frame", 0))] for s in shots],
        "detector": getattr(_vision, "DETECTOR_VERSION", ""),
    })
    faces_res = analysis_cache.load(workdir, "faces", faces_key, list)
    if faces_res is not None:
        analysis_reuse["faces"] = True
        tracks = faces_res
    else:
        faces_res = detect_and_track_faces(norm_video, shots, workdir, config, samples)
        tracks = faces_res if isinstance(faces_res, list) else faces_res.get("tracks", [])
        # Cache the unfiltered detections: drop_secondary_track is a layout
        # decision and must not poison a later retry without it.
        analysis_cache.save(workdir, "faces", faces_key, tracks)
    stage_ms["tracking"] = round((monotonic() - started) * 1000)

    if drop_secondary_track:
        tracks = [track for track in tracks if track.get("panel_label") != "P2"]

    if analysis_reuse["faces"]:
        # Keep the later visual context / inset analysis identical to a fresh
        # run even though the tracking decode loop was skipped.
        _capture_layout_samples(samples, norm_video)

    # ── Stage 4: Speech & Diarization
    # Materialise once: the digest and the attribution call must see the same
    # turns even if a caller passed an iterable.
    speaker_turns = list(speaker_turns or [])
    tracks_digest = analysis_cache.structure_digest(tracks)
    speaker_digest = analysis_cache.structure_digest(speaker_turns)
    speech_key = analysis_cache.stage_key("speech", source_sha, config, {
        "fps": fps,
        "total_frames": int(total_frames),
        "has_audio": bool(audio_path and Path(audio_path).exists()),
        "tracks": tracks_digest,
        "speaker_turns": speaker_digest,
    }) if tracks_digest and speaker_digest else ""
    speech_data = analysis_cache.load(workdir, "speech", speech_key, dict)
    if speech_data is not None:
        analysis_reuse["speech"] = True
    else:
        speech_data = attribute_speech_pipeline(
            wav_path=audio_path,
            tracks_data=tracks,
            speaker_turns=speaker_turns,
            total_frames=total_frames,
            fps=fps,
            workdir=workdir,
            config=config,
        )
        analysis_cache.save(workdir, "speech", speech_key, speech_data)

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
    context_signals = analyze_visual_context(norm_video, tracks, samples=samples)
    embedded_hints = shot_context(norm_video, shots, tracks, layout_mode, content_hint, samples)
    if repair_shots:
        from .solo_recovery import repair_tracks
        tracks = repair_tracks(norm_video, shots, tracks, embedded_hints["by_shot"], repair_shots)
    del samples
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
    from .crop_planner import quality_floor
    min_source_h_frac = quality_floor(src_h, config.get("output", {}).get("height", 1920),
                                      float(config.get("camera", {}).get("min_source_height_frac", 0.90)))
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
                if zoom_unsafe or vis_face[3] > .65 * zoomed_xywh[3] or not box_inside(zoomed_xywh, vis_face, 0.0) or (contains_margin and not zoom_margin_ok):
                    zoom_scale = 1.0
                else:
                    crop = zoomed
                    contains_face = True
                    contains_margin = zoom_margin_ok
            plan_frames.append({
                "frame_idx": f_idx,
                "shot_id": seg.shot_id if seg else _shot_id_at(f_idx),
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
            scene_faces = []
            scene_crop = item.get("scene_crop")
            if scene_crop:
                for tr in tracks:
                    if tr.get("shot_id") != seg.shot_id:
                        continue
                    face = _vision.track_box_at(tr, t)
                    if face is None or face[1] + face[3] / 2 < scene_crop[1]:
                        continue
                    visible = clip_to_frame(face, src_w, src_h)
                    scene_faces.append(visible)
                    any_present = True
                    contains = contains and box_inside(scene_crop, visible)
                    margin_ok = margin_ok and box_inside(scene_crop, visible, safe_margin_frac)
            faces_out.extend(scene_faces)
            plan_frames.append({
                "frame_idx": f_idx,
                "shot_id": seg.shot_id if seg else _shot_id_at(f_idx),
                "t": round(t, 6),
                "state": "STACK",
                "layout_type": layout_type,
                "scene_height": item.get("scene_height", 0),
                "scene_crop": item.get("scene_crop"),
                "host_strip": item.get("host_strip", False),
                "scene_faces": scene_faces,
                "context_position": seg.scene_position,
                "panels": panels_out,
                "balanced": seg.reason == "group" and len(panels_out) == 3 and not item.get("scene_height"),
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
                "shot_id": seg.shot_id if seg else _shot_id_at(f_idx),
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
                "shot_id": seg.shot_id if seg else _shot_id_at(f_idx),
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
    # The reuse fingerprint is the same SHA-256 the edit document records, so
    # the clip is read once per run instead of twice.
    if not source_sha:
        source_sha = _source_fingerprint(clip_path)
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

    # ── Stage 9a: cheap pre-encode preflight
    # ``deterministic_qa`` rejects plans the framing stage can already prove are
    # wrong (fit fallback above the critic threshold, twin panels, scoped shot
    # repairs) — evaluating that *after* a ~200 s encode wastes the encode and
    # then spends another one on the retry. A probe over a few decoded frames
    # plus the provisional QA report decides whether the full render is worth
    # starting. Fail-fast is opt-in per attempt: the critic only enables it
    # while another attempt remains, so the last attempt always encodes a real
    # MP4. Nothing here touches ``output_path``.
    probe_layout, _has_context_stack, _actual_mode = _qa_layout_decision(
        layout_decision, layout_segments, plan_frames, layout_mode,
    )
    fail_fast = _preflight.resolve_fail_fast(config, requested=preflight_fail_fast)
    sampled: Dict[str, Any] = {}
    preflight_verdict: Dict[str, Any] = {"status": "disabled", "should_abort_full_render": False}
    if os.getenv("FRAMING_PREFLIGHT_QA", "1") == "0":
        stage_ms["preflight"] = 0
    else:
        started = monotonic()
        try:
            sampled = _preflight.sampled_audit(
                norm_video, plan_frames,
                output_size=(output_w, output_h), src_size=(src_w, src_h),
            )
            probe_qa: Optional[Dict[str, Any]] = None
            if fail_fast:
                # Provisional QA. M1-M10 and the layout decision come from the
                # plan, not from the encode. ``frames_rendered`` mirrors the
                # plan length so M7 (a render-count metric) does not fail a
                # plan that has not encoded yet; the full render re-checks it.
                probe_qa = generate_qa_report(
                    plan_frames=plan_frames,
                    layout_segments=layout_segments,
                    zoom_events=zoom_events,
                    tracks=tracks,
                    duration_s=duration_s,
                    fps=fps,
                    total_source_frames=total_frames,
                    frames_rendered=len(plan_frames),
                    render_time_s=0.0,
                    workdir=workdir,
                    config=config,
                )
                probe_qa["layout_decision"] = probe_layout
                probe_qa["shot_repairs"] = shot_repairs(plan_frames, {})
                probe_qa["output_audit"] = {"status": "unavailable", "reason": "preflight"}
                probe_qa["face_audit"] = face_audit
                probe_qa["preflight_only"] = True
            preflight_verdict = _preflight.evaluate_preflight(
                qa_artifact=probe_qa,
                sampled=sampled,
                plan_frames=plan_frames,
                fail_fast_enabled=fail_fast,
            )
            stage_ms["preflight"] = round((monotonic() - started) * 1000)
            if preflight_verdict.get("should_abort_full_render"):
                aborted = _preflight.abort_result(
                    verdict=preflight_verdict,
                    qa_artifact=probe_qa or {},
                    sampled=sampled,
                    stage_ms=stage_ms,
                )
                aborted["analysis_reuse"] = dict(analysis_reuse)
                aborted["face_audit"] = face_audit
                with open(workdir / "qa.json", "w", encoding="utf-8") as f:
                    json.dump(aborted["framing_qa"], f, indent=2)
                with open(workdir / "preflight.json", "w", encoding="utf-8") as f:
                    json.dump(preflight_verdict, f, indent=2)
                return aborted
            preflight_verdict["stage_ms"] = stage_ms["preflight"]
        except Exception as exc:  # a probe must never block a render
            stage_ms["preflight"] = round((monotonic() - started) * 1000)
            preflight_verdict = {
                "status": "unavailable",
                "reason": f"{type(exc).__name__}: {exc}",
                "should_abort_full_render": False,
            }

    # ── Stage 9: Render Output
    transitions, subject_track = _caption_geometry(plan_frames, src_w, src_h, output_w, output_h)
    render_subtitles, caption_layout = _subject_safe_subtitle(
        subtitles_path, workdir, subject_track, transitions, (output_w, output_h),
    )

    started = monotonic()
    render_result = render_video(
        norm_video_path=norm_video,
        plan_frames=plan_frames,
        output_path=output_path,
        config=config,
        debug_overlay=debug_overlay,
        subtitle_path=render_subtitles,
    )

    stage_ms["composition"] = round((monotonic() - started) * 1000)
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

    started = monotonic()
    audit = audit_output(output_path, plan_frames, fps, config, caption_layout,
                         context_scene_panel_height(src_w, src_h, output_w, output_h))
    stage_ms["audit"] = round((monotonic() - started) * 1000)
    qa_artifact["render_metrics"] = {
        "stage_ms": stage_ms,
        "path": render_result.get("fast_path", "opencv"),
        "encoder": render_result.get("encoder", "unknown"),
        "software_retry": bool(render_result.get("software_retry", False)),
    }
    qa_artifact["analysis_reuse"] = dict(analysis_reuse)
    qa_artifact["output_audit"] = audit
    qa_artifact["shot_repairs"] = shot_repairs(plan_frames, audit)
    if audit.get("persistent_duplicate"):
        qa_artifact["twin_panel_detected"] = True
        qa_artifact["status"] = "fail"
    elif audit["status"] in {"review", "unavailable"} and qa_artifact.get("status") == "pass":
        qa_artifact["status"] = "review"

    qa_artifact["layout_decision"] = _qa_layout_decision(
        layout_decision, layout_segments, plan_frames, layout_mode,
    )[0]
    qa_artifact["preflight"] = preflight_verdict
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
