"""
S9 Render — Streams frames sequentially, crops with cv2.warpAffine float transforms,
renders SINGLE, STACK (1080x960 x 2), or FIT_BLUR, and pipes BGR to ffmpeg (spec-0.1).
"""

from __future__ import annotations

import time
import logging
import os
import sys
import cv2
import numpy as np
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .config import get_binary_paths
from .debug_overlay import draw_debug_overlay
from .inset_detector import horizontal_overlap_ratio


_BEST_H264_ENCODER = None

def _get_h264_encoder_args(ffmpeg_bin: str, crf: int = 18, preset: str = "medium") -> list:
    """Detect GPU hardware-accelerated H.264 encoder with clean CPU fallback.
    Priority:
      1. h264_nvenc (NVIDIA GPU server / RunPod / EC2) -> ~1.5s render
      2. h264_videotoolbox (Apple Silicon Mac) -> ~2s render
      3. libx264 (Universal CPU fallback) -> ~9s render
    """
    global _BEST_H264_ENCODER
    forced = (os.getenv("FFMPEG_ENCODER") or "").strip().lower()
    if forced in {"libx264", "x264", "cpu", "software"}:
        return ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]
    if forced in {"nvenc", "h264_nvenc"} and _BEST_H264_ENCODER != "nvenc":
        _BEST_H264_ENCODER = "nvenc"
    elif forced in {"videotoolbox", "h264_videotoolbox"}:
        _BEST_H264_ENCODER = "videotoolbox"
    if _BEST_H264_ENCODER is None:
        try:
            res = subprocess.run([ffmpeg_bin, "-encoders"], capture_output=True, text=True, timeout=5)
            stdout = res.stdout or ""
            nvenc_usable = False
            if "h264_nvenc" in stdout:
                probe = subprocess.run(
                    [
                        ffmpeg_bin, "-v", "error", "-f", "lavfi",
                        "-i", "color=c=black:s=128x128:d=0.05",
                        "-c:v", "h264_nvenc", "-f", "null", "-",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                nvenc_usable = probe.returncode == 0
            if nvenc_usable:
                _BEST_H264_ENCODER = "nvenc"
            elif "h264_videotoolbox" in stdout and sys.platform == "darwin":
                _BEST_H264_ENCODER = "videotoolbox"
            else:
                _BEST_H264_ENCODER = "libx264"
        except Exception:
            _BEST_H264_ENCODER = "libx264"

    if _BEST_H264_ENCODER == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", str(crf), "-pix_fmt", "yuv420p"]
    elif _BEST_H264_ENCODER == "videotoolbox":
        return ["-c:v", "h264_videotoolbox", "-b:v", "6500k", "-pix_fmt", "yuv420p"]
    else:
        return ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]


def _crop_subframe(frame: np.ndarray, content_box: Optional[Sequence[float]]) -> np.ndarray:
    """Slice ``frame`` to pixel ``[x, y, w, h]`` when tighter than full canvas."""
    if not content_box or len(content_box) < 4:
        return frame
    src_h, src_w = frame.shape[:2]
    bx, by, bw, bh = (float(v) for v in content_box[:4])
    x1 = max(0, min(src_w - 2, int(round(bx))))
    y1 = max(0, min(src_h - 2, int(round(by))))
    x2 = max(x1 + 2, min(src_w, int(round(bx + bw))))
    y2 = max(y1 + 2, min(src_h, int(round(by + bh))))
    if x1 == 0 and y1 == 0 and x2 == src_w and y2 == src_h:
        return frame
    return frame[y1:y2, x1:x2]


def render_fit_blur_frame(
    frame: np.ndarray,
    target_w: int = 1080,
    target_h: int = 1920,
    blur_sigma: int = 30,
    content_box: Optional[Sequence[float]] = None,
) -> np.ndarray:
    """Render scaled-to-fit video over a blurred, scaled-to-fill copy of itself (fallback style)."""
    src_h, src_w = frame.shape[:2]

    # Background: scale to 1/4 output resolution, crop, blur, and upscale for ~16x faster CPU blur.
    small_w = max(64, target_w // 4)
    small_h = max(64, target_h // 4)
    scale_fill = max(small_w / src_w, small_h / src_h)
    bg_w = max(small_w, int(round(src_w * scale_fill)))
    bg_h = max(small_h, int(round(src_h * scale_fill)))
    bg_resized = cv2.resize(frame, (bg_w, bg_h), interpolation=cv2.INTER_AREA)

    start_x = (bg_w - small_w) // 2
    start_y = (bg_h - small_h) // 2
    bg_cropped = bg_resized[start_y:start_y + small_h, start_x:start_x + small_w]

    small_sigma = max(1.5, blur_sigma / 4.0)
    ksize = max(3, int(round(small_sigma * 2)) | 1)
    blurred_small = cv2.GaussianBlur(bg_cropped, (ksize, ksize), small_sigma)
    blurred_bg = cv2.resize(blurred_small, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

    # Foreground: crop tighter onto interior content box when present so 4-corner
    # reaction shots / inset videos don't shrink tiny inside 16:9 blur_fit.
    fg_src = _crop_subframe(frame, content_box)
    fg_src_h, fg_src_w = fg_src.shape[:2]
    scale_fit = min(target_w / max(1, fg_src_w), target_h / max(1, fg_src_h))
    fg_w = int(round(fg_src_w * scale_fit))
    fg_h = int(round(fg_src_h * scale_fit))
    fg_resized = cv2.resize(fg_src, (fg_w, fg_h), interpolation=cv2.INTER_AREA if scale_fit < 1.0 else cv2.INTER_LINEAR)

    # Composite foreground centered on blurred background
    fg_x = (target_w - fg_w) // 2
    fg_y = (target_h - fg_h) // 2
    blurred_bg[fg_y:fg_y + fg_h, fg_x:fg_x + fg_w] = fg_resized

    return blurred_bg


def render_center_crop_frame(frame: np.ndarray, target_w: int = 1080, target_h: int = 1920) -> np.ndarray:
    """Render direct center crop of source frame to target 9:16 (fallback style AB10)."""
    src_h, src_w = frame.shape[:2]
    crop_h = src_h
    crop_w = crop_h * (target_w / target_h)
    crop_x1 = max(0.0, (src_w - crop_w) / 2.0)
    return warp_crop_affine(frame, crop_x1, 0.0, crop_w, crop_h, target_w, target_h)


def render_scene_panel(
    frame: np.ndarray,
    target_w: int,
    target_h: int,
    anchor: str = "center",
    content_box: Optional[Sequence[float]] = None,
) -> np.ndarray:
    """Fit the source (or tighter content box) into a scene panel without stretching."""
    src_frame = _crop_subframe(frame, content_box)
    src_h, src_w = src_frame.shape[:2]
    scale = min(target_w / max(1, src_w), target_h / max(1, src_h))
    width = max(1, int(round(src_w * scale)))
    height = max(1, int(round(src_h * scale)))
    fitted = cv2.resize(
        src_frame,
        (width, height),
        interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR,
    )
    # A restrained near-black field preserves graphics and HUD readability; a
    # blurred duplicate behind text-heavy content makes small type less legible.
    panel = np.full((target_h, target_w, 3), (14, 14, 16), dtype=np.uint8)
    x = (target_w - width) // 2
    if anchor == "bottom":
        y = target_h - height
    elif anchor == "top":
        y = 0
    else:
        y = (target_h - height) // 2
    panel[y:y + height, x:x + width] = fitted
    return panel


def context_scene_panel_height(
    src_w: int,
    src_h: int,
    target_w: int = 1080,
    target_h: int = 1920,
) -> int:
    """Height needed to show a landscape source edge-to-edge with no void."""
    if src_w <= 0 or src_h <= 0:
        return target_h // 2
    fitted_h = int(round(target_w * (src_h / src_w)))
    return max(1, min(target_h - 1, fitted_h))


def warp_crop_affine(
    frame: np.ndarray,
    crop_x1: float,
    crop_y1: float,
    crop_w: float,
    crop_h: float,
    target_w: int,
    target_h: int,
) -> np.ndarray:
    """
    Apply subpixel crop using float affine matrix mapping crop rect -> target rect.
    Avoids stair-step integer rounding shimmer (Rule V29).
    """
    src_pts = np.float32([
        [crop_x1, crop_y1],
        [crop_x1 + crop_w, crop_y1],
        [crop_x1, crop_y1 + crop_h],
    ])
    dst_pts = np.float32([
        [0.0, 0.0],
        [float(target_w), 0.0],
        [0.0, float(target_h)],
    ])

    M = cv2.getAffineTransform(src_pts, dst_pts)
    interp = cv2.INTER_AREA if (crop_w >= target_w) else cv2.INTER_LINEAR
    return cv2.warpAffine(frame, M, (target_w, target_h), flags=interp, borderMode=cv2.BORDER_REFLECT101)


class _EncoderFailure(RuntimeError):
    pass


def render_grid(frame, plan, width, height, config):
    from .grid import panel_rects

    panels = plan["panels"]
    scene_h = plan.get("scene_height", 0)
    position = plan.get("context_position", "top")
    canvas = np.empty((height, width, 3), dtype=np.uint8)
    if scene_h:
        y = 0 if position == "top" else height - scene_h
        canvas[y:y + scene_h] = render_scene_panel(frame, width, scene_h)
    rects = panel_rects(len(panels), width, height, scene_h, position)
    speaker = plan.get("speaker")
    labels = [panel.get("label", f"P{i+1}") for i, panel in enumerate(panels)]
    emphasize = speaker and speaker in labels and config.get("stack", {}).get("emphasis") == "dim_inactive"
    for panel, label, (x, y, w, h) in zip(panels, labels, rects):
        c = panel["crop"]
        box = ((c["x1"], c["y1"], c["w"], c["h"]) if isinstance(c, dict)
               else (c[0], c[1], c[2] - c[0], c[3] - c[1]))
        tile = warp_crop_affine(frame, *box, w, h)
        if emphasize and label != speaker:
            tile = cv2.convertScaleAbs(tile, alpha=0.85)
        canvas[y:y+h, x:x+w] = tile
    return canvas


def render_video(
    norm_video_path: str | Path,
    plan_frames: List[Dict[str, Any]],
    output_path: str | Path,
    config: Dict[str, Any],
    debug_overlay: bool = False,
    progress_cb: Optional[Callable[[float], None]] = None,
    subtitle_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Replay the same framing/subtitle plan on CPU if hardware encoding fails."""
    global _BEST_H264_ENCODER
    try:
        return _render_video_attempt(
            norm_video_path, plan_frames, output_path, config,
            debug_overlay, progress_cb, subtitle_path,
        )
    except _EncoderFailure as exc:
        # Being compiled in does not prove that the device can open a session.
        logging.getLogger(__name__).warning("Hardware framing encoder failed; retrying libx264: %s", exc)
        _BEST_H264_ENCODER = "libx264"
        return _render_video_attempt(
            norm_video_path, plan_frames, output_path, config,
            debug_overlay, progress_cb, subtitle_path, force_software=True,
        )


def _render_video_attempt(
    norm_video_path: str | Path,
    plan_frames: List[Dict[str, Any]],
    output_path: str | Path,
    config: Dict[str, Any],
    debug_overlay: bool = False,
    progress_cb: Optional[Callable[[float], None]] = None,
    subtitle_path: Optional[str | Path] = None,
    *,
    force_software: bool = False,
) -> Dict[str, Any]:
    """
    Stream source video frame-by-frame, transform per plan_frames, and pipe BGR to FFmpeg.
    """
    norm_video_path = Path(norm_video_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    bins = get_binary_paths()

    cap = cv2.VideoCapture(str(norm_video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video: {norm_video_path}")

    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    # Prefer exact rational fps_str from norm.json if present beside norm_video_path
    fps_arg = f"{fps:.6f}"
    norm_json_path = norm_video_path.parent / "norm.json"
    if norm_json_path.exists():
        try:
            import json as _json
            norm_meta = _json.loads(norm_json_path.read_text(encoding="utf-8"))
            if norm_meta.get("fps_str"):
                fps_arg = str(norm_meta["fps_str"])
        except Exception:
            pass

    out_cfg = config.get("output", {})
    target_w = int(out_cfg.get("width", 1080))
    target_h = int(out_cfg.get("height", 1920))
    crf = int(out_cfg.get("crf", 18))
    preset = (
        os.getenv("FRAMING_FFMPEG_PRESET")
        or os.getenv("FFMPEG_PRESET")
        or str(out_cfg.get("preset", "medium"))
    ).strip() or "veryfast"

    # Spawn FFmpeg receiver process reading rawvideo from stdin pipe
    ffmpeg_cmd = [
        bins["ffmpeg"], "-y",
        "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{target_w}x{target_h}",
        "-r", fps_arg,
        "-i", "-",
        "-i", str(norm_video_path),
        "-map", "0:v",
        "-map", "1:a?",
    ]

    from .impact import opening_filters
    filters = opening_filters(config.get("render", {}).get("opening_impact", True))
    # Subtitle burn-in filter if provided (animated kinetic captions)
    if subtitle_path and Path(subtitle_path).exists() and Path(subtitle_path).stat().st_size > 50:
        escaped_sub = str(Path(subtitle_path).as_posix()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        font_dir = Path(__file__).resolve().parents[1] / "backend" / "assets" / "fonts"
        escaped_fonts = str(font_dir.as_posix()).replace(":", "\\:").replace("'", "\\'")
        filters.append(f"ass='{escaped_sub}':fontsdir='{escaped_fonts}'")
        print(f"[Framing Render] Burning viral subtitles from {subtitle_path}")

    if filters:
        ffmpeg_cmd.extend(["-vf", ",".join(filters)])

    encoder_args = (
        ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]
        if force_software else _get_h264_encoder_args(bins["ffmpeg"], crf=crf, preset=preset)
    )
    ffmpeg_cmd.extend(encoder_args)
    ffmpeg_cmd.extend([
        "-c:a", "aac",
        "-b:a", "160k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_path),
    ])

    stderr_log_path = output_path.parent / f"render_ffmpeg_{output_path.stem}.log"
    err_file = open(stderr_log_path, "wb")

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=err_file,
    )

    t0 = time.time()
    frame_idx = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                break

            plan = plan_frames[frame_idx] if frame_idx < len(plan_frames) else None
            state = plan.get("state", "FIT_BLUR") if plan else "FIT_BLUR"
            active_speaker = plan.get("speaker", "unknown") if plan else "unknown"
            zoom_scale = plan.get("zoom_scale", 1.0) if plan else 1.0

            if debug_overlay:
                crop_boxes_viz = []
                if plan and state == "SINGLE" and "crop" in plan:
                    c = plan["crop"]
                    if isinstance(c, dict):
                        crop_boxes_viz.append((c["x1"], c["y1"], c["x1"] + c["w"], c["y1"] + c["h"]))
                    elif isinstance(c, (list, tuple)) and len(c) >= 4:
                        crop_boxes_viz.append((c[0], c[1], c[2], c[3]))
                elif plan and state == "STACK" and "panels" in plan:
                    for p in plan["panels"]:
                        c = p.get("crop")
                        if isinstance(c, dict):
                            crop_boxes_viz.append((c["x1"], c["y1"], c["x1"] + c["w"], c["y1"] + c["h"]))
                        elif isinstance(c, (list, tuple)) and len(c) >= 4:
                            crop_boxes_viz.append((c[0], c[1], c[2], c[3]))
                elif plan and state == "CONTEXT_STACK" and "crop" in plan:
                    c = plan["crop"]
                    crop_boxes_viz.append((c[0], c[1], c[2], c[3]))

                frame_for_render = draw_debug_overlay(
                    frame=frame,
                    frame_idx=frame_idx,
                    t_sec=frame_idx / fps,
                    layout_state=state,
                    active_speaker=active_speaker,
                    zoom_scale=zoom_scale,
                    face_boxes=plan.get("faces", []) if plan else [],
                    crop_boxes=crop_boxes_viz,
                )
            else:
                frame_for_render = frame

            # Render frame layout
            # Never execute a crop already marked unsafe by the planner, or
            # keep cropping an absent subject during a tracking gap.
            if plan and (
                plan.get("is_unsafe")
                or (state == "SINGLE" and not plan.get("faces") and not plan.get("is_content_crop"))
            ):
                state = "FIT_BLUR"
                plan["state"] = "FIT_BLUR"
                plan["layout_type"] = "blur_fit"
                plan["contains_face"] = True
                plan["contains_face_margin"] = True
            fallback_style = config.get("fallback", {}).get("style", "blur_fit")
            if state == "FIT_BLUR":
                final_frame = render_fit_blur_frame(
                    frame_for_render, target_w, target_h,
                    content_box=plan.get("content_box") if plan else None,
                )
            elif state == "SINGLE":
                c = plan["crop"]
                if isinstance(c, dict):
                    cx1, cy1, cw, ch = c["x1"], c["y1"], c["w"], c["h"]
                else:
                    cx1, cy1, cw, ch = c[0], c[1], c[2] - c[0], c[3] - c[1]
                final_frame = warp_crop_affine(
                    frame_for_render,
                    cx1, cy1, cw, ch,
                    target_w, target_h
                )
            elif state == "STACK" and plan.get("layout_type") == "stack_n":
                final_frame = render_grid(frame_for_render, plan, target_w, target_h, config)
            elif state == "STACK":
                panels = plan.get("panels", [])
                p1_c = panels[0]["crop"] if len(panels) > 0 else {"x1": 0, "y1": 0, "w": src_w, "h": src_h / 2}
                p2_c = panels[1]["crop"] if len(panels) > 1 else {"x1": 0, "y1": src_h / 2, "w": src_w, "h": src_h / 2}

                # Guard against duplicate panels: check IoU between crops
                def _to_box(c):
                    if isinstance(c, dict):
                        return [c["x1"], c["y1"], c["w"], c["h"]]
                    return [c[0], c[1], c[2] - c[0], c[3] - c[1]]
                b1 = _to_box(p1_c)
                b2 = _to_box(p2_c)
                # Compute IoU between the two crops
                inter_x1 = max(b1[0], b2[0])
                inter_y1 = max(b1[1], b2[1])
                inter_x2 = min(b1[0] + b1[2], b2[0] + b2[2])
                inter_y2 = min(b1[1] + b1[3], b2[1] + b2[3])
                inter_w = max(0.0, inter_x2 - inter_x1)
                inter_h = max(0.0, inter_y2 - inter_y1)
                inter_area = inter_w * inter_h
                union_area = (b1[2] * b1[3]) + (b2[2] * b2[3]) - inter_area
                crop_iou = (inter_area / union_area) if union_area > 0 else 0.0

                # Compare downscaled source crops before any speaker emphasis.
                small1 = warp_crop_affine(frame_for_render, *b1, 96, 84)
                small2 = warp_crop_affine(frame_for_render, *b2, 96, 84)
                g1 = cv2.cvtColor(small1, cv2.COLOR_BGR2GRAY).astype(np.float32)
                g2 = cv2.cvtColor(small2, cv2.COLOR_BGR2GRAY).astype(np.float32)
                if g1.std() < 1e-6 or g2.std() < 1e-6:
                    similarity = 1.0 if np.mean(np.abs(g1 - g2)) < 1.0 else 0.0
                else:
                    similarity = float(np.corrcoef(g1.ravel(), g2.ravel())[0, 1])
                # The layout planner only ever pairs co-occurring, disjoint faces
                # (different identities). Two *different* people can still sit in
                # overlapping 9:8 windows, which is not a duplicate panel - so the
                # guard now requires both a near-identical face box AND a
                # near-identical window. Same person twice => collapse.
                f1 = panels[0].get("face_box") if panels else None
                f2 = panels[1].get("face_box") if len(panels) > 1 else None
                face_iou = 0.0
                if f1 and f2:
                    fx1 = max(f1[0], f2[0]); fy1 = max(f1[1], f2[1])
                    fx2 = min(f1[0] + f1[2], f2[0] + f2[2])
                    fy2 = min(f1[1] + f1[3], f2[1] + f2[3])
                    fi = max(0.0, fx2 - fx1) * max(0.0, fy2 - fy1)
                    fu = f1[2] * f1[3] + f2[2] * f2[3] - fi
                    face_iou = (fi / fu) if fu > 0 else 0.0
                plan["panel_face_iou"] = round(face_iou, 4)
                plan["panel_similarity_ssim"] = similarity
                plan["crop_iou"] = crop_iou
                h_overlap = horizontal_overlap_ratio(b1, b2)
                plan["crop_horizontal_overlap"] = round(h_overlap, 4)
                max_h_overlap = float((config.get("layout") or {}).get("stack_max_horizontal_overlap", 0.15))
                max_iou = float((config.get("layout") or {}).get("stack_max_iou", 0.15))
                overlap_blocked = h_overlap > max_h_overlap or crop_iou > max_iou
                duplicate_panel = (face_iou >= 0.60 and crop_iou >= 0.85) or (face_iou >= 0.60 and similarity >= 0.92) or overlap_blocked
                if overlap_blocked and face_iou < 0.60:
                    # Two different people briefly moved together. Preserve both.
                    plan["state"] = "FIT_BLUR"
                    plan["layout_type"] = "blur_fit"
                    plan["fit_reason"] = "overlapping_pair"
                    plan["contains_face"] = True
                    plan["contains_face_margin"] = True
                    plan["stack_collapsed_reason"] = "overlapping_pair"
                    final_frame = render_fit_blur_frame(frame_for_render, target_w, target_h)
                elif duplicate_panel:
                    plan["twin_panel_detected"] = True
                    plan["stack_collapsed_reason"] = (
                        "crop_overlap_exceeded" if overlap_blocked and not (face_iou >= 0.60) else "same_face_same_window"
                    )
                    plan["state"] = "SINGLE"
                    plan["layout_type"] = "single_face"
                    # Re-project b1 (9:8 stack panel) to a valid 9:16 portrait crop
                    # centered on the subject so collapsing never stretches the image.
                    target_aspect = target_w / float(max(1, target_h))
                    sc_h = min(float(src_h), max(float(b1[3]), float(b1[2]) / target_aspect))
                    sc_w = sc_h * target_aspect
                    if sc_w > src_w:
                        sc_w = float(src_w)
                        sc_h = sc_w / target_aspect
                    cx = max(sc_w / 2.0, min(float(src_w) - sc_w / 2.0, float(b1[0]) + float(b1[2]) / 2.0))
                    cy = max(sc_h / 2.0, min(float(src_h) - sc_h / 2.0, float(b1[1]) + float(b1[3]) / 2.0))
                    sx1, sy1 = cx - sc_w / 2.0, cy - sc_h / 2.0
                    # keep the legacy list format [x1, y1, x2, y2] for downstream
                    plan["crop"] = [sx1, sy1, sx1 + sc_w, sy1 + sc_h]
                    plan["faces"] = [panels[0]["face_box"]] if panels and panels[0].get("face_box") else []
                    if plan["faces"]:
                        from .crop_planner import box_inside, clip_to_frame
                        vis = clip_to_frame(plan["faces"][0], src_w, src_h)
                        safe_m = float((config.get("camera") or {}).get("safe_margin_frac", 0.05))
                        plan["contains_face"] = bool(box_inside([sx1, sy1, sc_w, sc_h], vis, 0.0))
                        plan["contains_face_margin"] = bool(box_inside([sx1, sy1, sc_w, sc_h], vis, safe_m))
                    # Collapse to single panel (portrait) to avoid duplicate person or overlapping center crop!
                    final_frame = warp_crop_affine(
                        frame_for_render,
                        sx1, sy1, sc_w, sc_h,
                        target_w, target_h
                    )
                else:
                    final_frame = render_grid(frame_for_render, plan, target_w, target_h, config)
            elif state == "CONTEXT_STACK":
                c = plan.get("crop", [0, 0, src_w, src_h])
                if isinstance(c, dict):
                    cx1, cy1, cw, ch = c["x1"], c["y1"], c["w"], c["h"]
                else:
                    cx1, cy1, cw, ch = c[0], c[1], c[2] - c[0], c[3] - c[1]

                scene_crop = plan.get("scene_crop")
                eff_w = int(round(scene_crop[2])) if scene_crop else src_w
                eff_h = int(round(scene_crop[3])) if scene_crop else src_h
                scene_h = context_scene_panel_height(max(1, eff_w), max(1, eff_h), target_w, target_h)
                tracked_h = target_h - scene_h
                position = plan.get("context_position", "top")
                scene_panel = render_scene_panel(
                    frame_for_render, target_w, scene_h, content_box=scene_crop
                )
                tracked_panel = warp_crop_affine(
                    frame_for_render, cx1, cy1, cw, ch, target_w, tracked_h
                )
                if position == "bottom":
                    final_frame = np.vstack([tracked_panel, scene_panel])
                else:
                    final_frame = np.vstack([scene_panel, tracked_panel])
            else:
                if fallback_style == "center_crop":
                    final_frame = render_center_crop_frame(frame_for_render, target_w, target_h)
                else:
                    final_frame = render_fit_blur_frame(
                        frame_for_render, target_w, target_h,
                        content_box=plan.get("content_box") if plan else None,
                    )

            proc.stdin.write(final_frame.tobytes())
            frame_idx += 1

            if progress_cb and total_frames > 0 and frame_idx % 30 == 0:
                progress_cb(frame_idx / total_frames)

    except BrokenPipeError:
        pass
    finally:
        cap.release()
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
        err_file.close()
        proc.wait(timeout=60)

    stderr_output = ""
    if proc.returncode != 0:
        if stderr_log_path.exists():
            stderr_output = stderr_log_path.read_text(encoding="utf-8", errors="replace")
        error_type = _EncoderFailure if encoder_args[1] != "libx264" else RuntimeError
        raise error_type(f"FFmpeg render pipeline failed (rc={proc.returncode}): {stderr_output[-1000:]}")
    else:
        stderr_log_path.unlink(missing_ok=True)

    render_time_s = time.time() - t0

    return {
        "output_path": str(output_path),
        "frames_rendered": frame_idx,
        "total_source_frames": total_frames,
        "render_time_s": render_time_s,
    }
