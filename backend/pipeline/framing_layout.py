"""Layout provider bridge: Agent 1's framing engine -> Agent 3's edit stages.

The product pipeline needs the same ``layout_segments`` the framing renderer
uses, without rendering a framed MP4 first. This adapter runs the cheap half of
``framing.run`` (YuNet detection + tracking, PySceneDetect shots, the hysteresis
layout engine) on the approved clip window and returns the frozen §0.1 shape.

It is deliberately small: the vision and layout code stays in ``framing/`` and
this file only trims the window, wires the stages and converts the planner
output. If ``framing`` cannot import (missing OpenCV model, optional dependency),
``edit_stages`` keeps its safe ``blur_fit`` fallback.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any, Mapping

log = logging.getLogger("relativ.edit_layout")


def _trim(source: str, start: float, duration: float, workdir: Path) -> Path:
    from .edit_render import _trim_window

    return Path(_trim_window(Path(source), float(start), float(duration), workdir))


def full_frame_layout(duration):
    return [{"t0": 0, "t1": duration, "type": "single_face",
             "crops": [{"track_id": 0, "keyframes": [{"t": 0, "x": 0, "y": 0, "w": 1, "h": 1}]}]}]


def framing_layout_provider(clip: Any, transcript: Mapping[str, Any], progress: Any) -> dict[str, Any]:
    """Return ``{"layout_segments": [...], "detections": [...]}`` for one clip."""
    if (getattr(clip, "clip_context", None) or {}).get("preframed"):
        return {"layout_segments": full_frame_layout(clip.duration), "provenance": "preframed"}
    from framing.config import load_config
    try:
        from framing.layout_policy import shot_context
    except ImportError:  # older framing branch has no semantic shot hints
        def shot_context(*_args, **_kwargs):
            return None
    from framing.layout_engine import build_edit_segments, edit_json_segments
    from framing.s2_shots import detect_shots
    from framing.vision import detect_and_track

    workdir = Path(tempfile.mkdtemp(prefix=f"edit_layout_{str(getattr(clip, 'clip_id', 'clip'))[:12]}_"))
    try:
        progress("detecting faces and shots")
        window = _trim(str(clip.source_path), float(clip.start), float(clip.duration), workdir)
        config = load_config()

        shots_dir = workdir / "shots"
        shots_result = detect_shots(window, shots_dir, config)
        shots = shots_result if isinstance(shots_result, list) else shots_result.get("shots", [])

        tracks_payload = detect_and_track(window, shots, config)
        tracks = list(tracks_payload.get("tracks") or [])
        meta = tracks_payload.get("_meta") or {}
        src_w = int(meta.get("source_width") or 0)
        src_h = int(meta.get("source_height") or 0)
        fps = float(meta.get("fps") or 30.0)
        if not src_w or not src_h:
            # detect_and_track always reports the source; if it did not, the
            # planner cannot build 9:16 windows safely.
            raise RuntimeError("framing detector did not report source dimensions")


        progress("planning layout")
        plan_result = build_edit_segments(
            tracks=tracks,
            shots=shots,
            src_w=src_w,
            src_h=src_h,
            fps=fps,
            config=config,
            speech_frames=(),
            content_hints=shot_context(window, shots, tracks, hint=(getattr(clip, "clip_context", None) or {}).get("niche")) or None,
        )
        planned = plan_result.get("planned") or []
        segments = edit_json_segments(planned)
        return {
            "layout_segments": segments,
            "detections": tracks,
            "provenance": "framing-vision-layout",
            "diagnostics": plan_result.get("diagnostics") or {},
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


__all__ = ["framing_layout_provider"]
