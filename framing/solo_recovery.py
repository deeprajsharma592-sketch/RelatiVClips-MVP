"""Conservative solo framing when normal tracking or speech analysis fails."""
from pathlib import Path
import json

import cv2
import numpy as np

from .caption_geometry import _caption_geometry, _subject_safe_subtitle
from .config import load_config
from .crop_planner import plan_segment_crop_path, quality_floor
from .output_audit import audit_output
from .s9_render import render_video, context_scene_panel_height
from .s10_qa import generate_qa_report
from .vision import YuNetFaceDetector, DEFAULT_MODEL


def _solo_boxes(samples, start, end, fps, width, height):
    """Reject uncertain shots instead of following a stale or competing face."""
    if end - start < .8 * fps or not samples or any(len(faces) > 1 for _, faces in samples):
        return None
    seen = [(i, faces[0]) for i, faces in samples if faces]
    if len(seen) < max(4, .85 * len(samples)):
        return None
    indices, boxes = zip(*seen)
    if indices[0] - start > .2 * fps or end - 1 - indices[-1] > .21 * fps:
        return None
    if max(np.diff(indices)) > .35 * fps:
        return None
    x, y, w, h = np.asarray(boxes).T
    center = x + w / 2
    if (min(h) < .16 * height or max(h) > .62 * height or min(center) < .2 * width
            or max(center) > .8 * width or max(abs(np.diff(center))) > .13 * width):
        return None
    return np.stack([np.interp(np.arange(start, end), indices, col)
                     for col in (x, y, w, h)], axis=1).tolist()


def _detector():
    detector = YuNetFaceDetector(Path(__file__).parent / "models" / DEFAULT_MODEL, score_threshold=.7)
    if not detector.available():
        raise RuntimeError("Solo detector unavailable")
    return detector


def _track(sid, tid, start, end, fps, samples):
    return dict(shot_id=sid, track_id=tid, identity_id=tid, panel_label="P1",
                start_frame=start, end_frame=end - 1, start_s=start/fps, end_s=(end-1)/fps,
                samples=[dict(frame=i, t=i/fps, box=faces[0], score=.7)
                         for i, faces in samples if faces])


def repair_tracks(path, shots, tracks, hints, repairs):
    """Re-check missed faces on just the flagged cuts, preserving other identities."""
    pending = {}
    for shot in shots:
        sid = shot["shot_id"]
        hint = hints[sid]
        correction = repairs.get(str(sid))
        if correction == "fit":
            hint["mode"] = "fit"
        elif (correction == "portrait" and hint["mode"] in {"auto", "portrait", "conversation"}
              and not any(hint.get(k) for k in ("context", "preserve_collage", "preserve_scene",
                                                "has_embedded_portrait", "center_content_box_norm"))
              and sum(t["shot_id"] == sid for t in tracks) <= 1):
            pending[sid] = shot
    if not pending:
        return tracks

    try:
        detector = _detector()
    except RuntimeError:
        return tracks  # Retain the main plan and any targeted fit corrections.
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if not 1 <= fps <= 120 or w <= h:
            return tracks
        tid = 1 + max([t["track_id"] for t in tracks], default=-1)
        for sid, shot in pending.items():
            start, end = shot["start_frame"], shot["end_frame"]
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, start):
                continue
            samples = []
            for i in range(start, end):
                if not cap.grab():
                    break
                if (i-start) % max(1, round(fps/10)) == 0:
                    ok, frame = cap.retrieve()
                    if not ok:
                        break
                    faces = detector.detect_scaled(frame, w, h, 640)
                    samples.append((i, [f.as_list() for f in faces]))
            if _solo_boxes(samples, start, end, fps, w, h):
                tracks = [t for t in tracks if t["shot_id"] != sid]
                tracks.append(_track(sid, tid, start, end, fps, samples))
                tid += 1
    finally:
        cap.release()
    return tracks


def _scan(path, detector):
    """Sample at 6 Hz, resetting at hard cuts even between detection frames."""
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    expected = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if not 1 <= fps <= 120 or width <= height or not 0 < expected <= 36000:
        cap.release()
        raise ValueError("Recovery requires timed landscape footage")
    start = index = 0
    prev = None
    samples, scenes = [], []
    step = max(1, round(fps / 6))
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            thumb = cv2.resize(frame, (80, 45))
            if prev is not None and cv2.absdiff(thumb, prev).mean() > 18:
                scenes.append((start, index, samples))
                start, samples = index, []
            prev = thumb
            if (index - start) % step == 0:
                faces = detector.detect_scaled(frame, width, height, 640)
                samples.append((index, [f.as_list() for f in faces]))
            index += 1
    finally:
        cap.release()
    if index != expected:
        raise ValueError("Incomplete recovery decode")
    scenes.append((start, index, samples))
    return scenes, width, height, fps


def recover(clip_path, output_path, workdir, subtitles_path=None, layout_mode="auto",
            content_hint=None, **_):
    """Use only the original trimmed pixels, never crop a compressed failed render."""
    if layout_mode not in {"auto", "portrait", "conversation"} or any(
        k in (content_hint or "").lower() for k in
        ("gaming", "gameplay", "screen", "tutorial", "reaction", "product", "demonstration",
         "esports", "reacts", "cinematic", "movie", "drama", "landscape")
    ):
        raise ValueError("Requested layout needs context")
    config = load_config()
    scenes, w, h, fps = _scan(clip_path, _detector())
    workdir = Path(workdir) / "solo"
    workdir.mkdir(parents=True, exist_ok=True)
    frames, segments, tracks = [], [], []
    ow, oh = config["output"]["width"], config["output"]["height"]
    for sid, (start, end, samples) in enumerate(scenes):
        boxes = _solo_boxes(samples, start, end, fps, w, h)
        times = [i / fps for i in range(start, end)]
        plan = plan_segment_crop_path(
            boxes, times, w, h, ow / oh, config, .30, fps=fps,
            min_height_frac=quality_floor(h, oh, .9),
        ) if boxes else None
        single = bool(plan and plan["feasible"] and all(
            row["contains_margin"] and row["face_fully_visible"] for row in plan["frames"]))
        if single:
            tracks.append(_track(sid, sid, start, end, fps, samples))
            reason = "one_face"
        elif any(len(fs) > 1 for _, fs in samples):
            reason = "group_fit"
        else:
            reason = "preserve_scene" if any(fs for _, fs in samples) else "no_face"
        state = "SINGLE" if single else "FIT_BLUR"
        segments.append(dict(shot_id=sid, t_start=start/fps, t_end=end/fps, state=state, reason=reason))
        for j, t in enumerate(times):
            frame = dict(frame_idx=start+j, t=t, shot_id=sid, state=state, faces=[], face_present=False,
                         layout_type="blur_fit", fit_reason=reason)
            if single:
                row = plan["frames"][j]
                x, y, cw, ch = row["crop"]
                frame.update(crop=[x, y, x+cw, y+ch], faces=[row["face_box"]], face_present=True,
                             contains_face=True, contains_face_margin=True, layout_type="single_face")
            frames.append(frame)
    if not tracks:
        raise RuntimeError("No stable, safely framed solo shot")
    transitions, subject = _caption_geometry(frames, w, h, ow, oh)
    sub, captions = _subject_safe_subtitle(subtitles_path, workdir, subject, transitions, (ow, oh))
    render = render_video(clip_path, frames, output_path, config, subtitle_path=sub)
    qa = generate_qa_report(frames, segments, [], tracks, len(frames)/fps, fps, len(frames),
                            render["frames_rendered"], render["render_time_s"], workdir, config)
    qa.update(layout_decision=dict(mode="portrait", requested_mode=layout_mode,
                                   reason=", ".join(sorted({s["reason"] for s in segments}))),
              recovery_segments=segments, subject_track=subject, caption_layout=captions,
              output_audit=audit_output(output_path, frames, fps, config, captions,
                                        context_scene_panel_height(w, h, ow, oh)))
    if qa["output_audit"]["status"] != "pass" and qa["status"] == "pass":
        qa["status"] = "review"
    (workdir / "qa.json").write_text(json.dumps(qa), encoding="utf-8")
    return qa
