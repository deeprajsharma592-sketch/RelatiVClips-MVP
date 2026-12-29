"""
S9 Render — Streams frames sequentially, crops with cv2.warpAffine float transforms,
renders SINGLE, STACK (1080x960 x 2), or FIT_BLUR, and pipes BGR to ffmpeg (spec-0.1).
"""

from __future__ import annotations

from functools import lru_cache
from fractions import Fraction
import math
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
from .static_spans import plan_spans as _plan_static_spans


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
                        # NVENC rejects 128x128 frames as below its minimum
                        # coded size; probe at the real output scale instead.
                        "-i", "color=c=black:s=256x256:d=0.05",
                        "-pix_fmt", "yuv420p", "-c:v", "h264_nvenc",
                        "-preset", "p4", "-f", "null", "-",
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
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-b:v", "0", "-cq", str(crf), "-pix_fmt", "yuv420p"]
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


_VIGNETTE_CACHE: Dict[Tuple[int, int, float, float], np.ndarray] = {}


def _backdrop_shade_mask(w: int, h: int, darken_alpha: float = 0.56, vignette_strength: float = 0.35) -> np.ndarray:
    """Cached 1/4-res darkening + radial vignette multiplier for blur_fit backdrops."""
    key = (int(w), int(h), round(float(darken_alpha), 3), round(float(vignette_strength), 3))
    cached = _VIGNETTE_CACHE.get(key)
    if cached is not None:
        return cached
    xs = np.linspace(-1.0, 1.0, max(1, w), dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, max(1, h), dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    radial = np.sqrt(xx * xx + yy * yy) / np.float32(np.sqrt(2.0))
    vig = np.clip(1.0 - radial * np.float32(vignette_strength), 0.25, 1.0)
    mask = (vig * np.float32(darken_alpha))[:, :, None]
    _VIGNETTE_CACHE[key] = mask
    return mask


def render_fit_blur_frame(
    frame: np.ndarray,
    target_w: int = 1080,
    target_h: int = 1920,
    blur_sigma: int = 30,
    content_box: Optional[Sequence[float]] = None,
    darken_alpha: float = 0.56,
    vignette_strength: float = 0.35,
    fg_shadow_px: int = 10,
) -> np.ndarray:
    """Render scaled-to-fit video over a darkened, vignetted blurred backdrop."""
    src_h, src_w = frame.shape[:2]

    # Foreground: crop tighter onto interior content box when present so 4-corner
    # reaction shots / inset videos don't shrink tiny inside 16:9 blur_fit.
    fg_src = _crop_subframe(frame, content_box)
    fg_src_h, fg_src_w = fg_src.shape[:2]
    scale_fit = min(target_w / max(1, fg_src_w), target_h / max(1, fg_src_h))
    fg_w = int(round(fg_src_w * scale_fit))
    fg_h = int(round(fg_src_h * scale_fit))
    if fg_w == target_w and fg_h == target_h:
        if fg_src_w == target_w and fg_src_h == target_h:
            return fg_src.copy()
        return cv2.resize(fg_src, (target_w, target_h), interpolation=cv2.INTER_AREA if scale_fit < 1.0 else cv2.INTER_LINEAR)

    # Background: scale to 1/4 output resolution, crop, blur, darken + vignette,
    # and upscale for ~16x faster CPU blur while keeping captions legible.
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
    if darken_alpha < 0.999 or vignette_strength > 0.0:
        mask = _backdrop_shade_mask(small_w, small_h, darken_alpha=darken_alpha, vignette_strength=vignette_strength)
        blurred_small = np.clip(blurred_small.astype(np.float32) * mask, 0, 255).astype(np.uint8)
    blurred_bg = cv2.resize(blurred_small, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

    fg_resized = cv2.resize(fg_src, (fg_w, fg_h), interpolation=cv2.INTER_AREA if scale_fit < 1.0 else cv2.INTER_LINEAR)

    # Composite foreground centered on darkened blurred background with subtle
    # top/bottom edge shadow so the sharp video separates cleanly from bright bars.
    fg_x = (target_w - fg_w) // 2
    fg_y = (target_h - fg_h) // 2
    shadow = max(0, min(int(fg_shadow_px), fg_y, target_h - (fg_y + fg_h)))
    if shadow >= 2 and fg_w == target_w:
        grad = np.linspace(1.0, 0.55, shadow, dtype=np.float32)[:, None, None]
        blurred_bg[fg_y - shadow:fg_y] = (blurred_bg[fg_y - shadow:fg_y].astype(np.float32) * grad).astype(np.uint8)
        blurred_bg[fg_y + fg_h:fg_y + fg_h + shadow] = (
            blurred_bg[fg_y + fg_h:fg_y + fg_h + shadow].astype(np.float32) * grad[::-1]
        ).astype(np.uint8)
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


@lru_cache(maxsize=48)
def _detail_curve(gain):
    delta = np.arange(256, dtype=float)
    return np.clip(np.rint(np.minimum(delta - 1, 24 - delta) * gain), 0, 4).astype(np.uint8)


@lru_cache(maxsize=16)
def _portrait_curve(strength: float) -> np.ndarray:
    # Ignore small fluctuations, taper off on high-contrast edges and cap
    # changes to eight levels per channel to limit halos on hair and eyes.
    d = np.arange(256, dtype=float)
    return np.clip(np.rint(np.minimum((d - 1) * .85, (50 - d) * .4) * strength), 0, 8).astype(np.uint8)


def _apply_bandpass_contrast(
    tile: np.ndarray,
    curve: np.ndarray,
    *,
    blur_sigma: float = 1.8,
) -> np.ndarray:
    """Apply symmetric half-res luminance band-pass contrast in place."""
    h, w = tile.shape[:2]
    if min(w, h) < 128:
        return tile
    half = cv2.resize(
        cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY),
        (max(2, w // 2), max(2, h // 2)),
        interpolation=cv2.INTER_AREA,
    )
    base_half = cv2.GaussianBlur(half, (3, 3), 0.44)
    soft_half = cv2.GaussianBlur(half, (9, 9), blur_sigma)
    pos = cv2.resize(
        cv2.LUT(cv2.subtract(base_half, soft_half), curve),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    )
    neg = cv2.resize(
        cv2.LUT(cv2.subtract(soft_half, base_half), curve),
        (w, h),
        interpolation=cv2.INTER_LINEAR,
    )
    cv2.add(tile, cv2.cvtColor(pos, cv2.COLOR_GRAY2BGR), dst=tile)
    cv2.subtract(tile, cv2.cvtColor(neg, cv2.COLOR_GRAY2BGR), dst=tile)
    return tile


def enhance_portrait(tile: np.ndarray, scale: float, *, crop_fraction: float = 1.0) -> np.ndarray:
    """Restore mid-size edge contrast on enlarged portraits in place, before captions."""
    # A tight crop of a 4K frame may be nearly 1:1 even though the subject
    # fills the portrait. Fade in the same treatment as the field of view narrows.
    crop_strength = max(0., min(.85, (.5 - crop_fraction) * 4))
    strength = min(1., max(crop_strength, (scale - 1.25) * 2), 2.5 / scale)
    if strength <= 0 or min(tile.shape[:2]) < 128:
        return tile
    return _apply_bandpass_contrast(tile, _portrait_curve(round(strength, 2)), blur_sigma=1.8)


def warp_crop_affine(
    frame: np.ndarray,
    crop_x1: float,
    crop_y1: float,
    crop_w: float,
    crop_h: float,
    target_w: int,
    target_h: int,
    *, reaction=False, portrait=False,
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
    scale = max(target_w / crop_w, target_h / crop_h)
    high_quality_cubic = (os.getenv("FRAMING_HIGH_QUALITY_CUBIC") or "").strip() == "1"
    if high_quality_cubic and (scale > 1.05 or (portrait and scale >= .85)):
        interp = cv2.INTER_CUBIC
    else:
        # Subpixel affine bilinear preserves smooth pan interpolation (Rule V29)
        # while running ~4x faster than INTER_CUBIC on CPU.
        interp = cv2.INTER_LINEAR if (scale >= 0.85 or portrait or reaction) else cv2.INTER_AREA
    tile = cv2.warpAffine(frame, M, (target_w, target_h), flags=interp, borderMode=cv2.BORDER_REFLECT101)
    if portrait:
        return enhance_portrait(tile, scale, crop_fraction=crop_w / frame.shape[1])
    if scale <= (1.05 if reaction else 1.5) or min(target_w, target_h) < 128:
        return tile
    gain = min(.45, (scale - (1.05 if reaction else 1.5)) * .9, 1.2 / scale)
    return _apply_bandpass_contrast(tile, _detail_curve(round(gain, 2)), blur_sigma=1.1)


class _EncoderFailure(RuntimeError):
    pass


class _FastPathError(RuntimeError):
    """A static/fit-blur FFmpeg graph fault. Never changes encoder selection."""


def render_grid(frame, plan, width, height, config):
    from .grid import panel_rects

    panels = plan["panels"]
    scene_h = plan.get("scene_height", 0)
    position = plan.get("context_position", "top")
    if plan.get("host_strip"):
        from .grid import reaction_plan_rects
        rects = reaction_plan_rects(plan, width, height)
        _, y, _, scene_h = rects.pop()
        # A low-resolution, dark backdrop fills only unused space.
        bg = cv2.resize(frame[::8, ::8], (36, 64), interpolation=cv2.INTER_AREA)
        bg = cv2.GaussianBlur(bg, (13, 13), 4)
        canvas = cv2.resize(cv2.convertScaleAbs(bg, alpha=.24), (width, height))
        sx, sy, sw, sh = plan["scene_crop"]
        canvas[y:y+scene_h] = warp_crop_affine(frame, sx, sy, sw, sh, width, scene_h, reaction=True)
    else:
        canvas = np.empty((height, width, 3), dtype=np.uint8)
        if scene_h:
            y = 0 if position == "top" else height - scene_h
            canvas[y:y+scene_h] = render_scene_panel(frame, width, scene_h, content_box=plan.get("scene_crop"))
        rects = panel_rects(len(panels), width, height, scene_h, position,
                            balanced=plan.get("balanced", False), host_rows=bool(plan.get("scene_crop")))
    speaker = plan.get("speaker")
    labels = [panel.get("label", f"P{i+1}") for i, panel in enumerate(panels)]
    emphasize = speaker and speaker in labels and config.get("stack", {}).get("emphasis") == "dim_inactive"
    for panel, label, (x, y, w, h) in zip(panels, labels, rects):
        c = panel["crop"]
        box = ((c["x1"], c["y1"], c["w"], c["h"]) if isinstance(c, dict)
               else (c[0], c[1], c[2] - c[0], c[3] - c[1]))
        tile = warp_crop_affine(frame, *box, w, h, reaction=plan.get("host_strip", False))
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


def _can_use_fit_blur_ffmpeg_fast_path(
    norm_video_path: Path,
    plan_frames: List[Dict[str, Any]],
    config: Dict[str, Any],
    *,
    debug_overlay: bool,
    progress_cb: Optional[Callable[[float], None]],
    total_frames: int,
    target_w: int,
    target_h: int,
) -> bool:
    fb_cfg = config.get("fallback") or {}
    if not bool(fb_cfg.get("ffmpeg_fast_path", True)):
        return False
    if debug_overlay or progress_cb is not None:
        return False
    if str(fb_cfg.get("style", "blur_fit")).lower() != "blur_fit":
        return False
    if not norm_video_path.is_file() or total_frames < 10 or target_w < 64 or target_h < 64:
        return False
    if not plan_frames:
        return False
    return all(
        f.get("state") == "FIT_BLUR" and not f.get("content_box")
        for f in plan_frames
    )


def _render_fit_blur_ffmpeg_fast(
    norm_video_path: Path,
    output_path: Path,
    config: Dict[str, Any],
    *,
    ffmpeg_bin: str,
    target_w: int,
    target_h: int,
    total_frames: int,
    crf: int,
    preset: str,
    subtitle_path: Optional[str | Path],
    force_software: bool,
) -> Dict[str, Any]:
    """Native FFmpeg filter_complex fast path for pure full-frame FIT_BLUR clips.

    Eliminates Python per-frame decode, OpenCV resize/blur, and multi-GB raw BGR
    stdin piping while producing the darkened, vignetted blur backdrop + sharp
    centered foreground + opening impact / ASS subtitles in one FFmpeg graph.
    """
    from .impact import opening_filters

    fb_cfg = config.get("fallback") or {}
    blur_sigma = max(1.5, float(fb_cfg.get("blur_sigma", 30)) / 4.0)
    darken_alpha = max(0.0, min(1.0, float(fb_cfg.get("bg_darken_alpha", 0.56))))
    # Map darken_alpha (0.56) into FFmpeg eq brightness/contrast approximation
    # OpenCV darkens multiplicatively then adds a radial vignette; additive
    # eq crushed shadows and read ~31% darker than the reference.
    darken_factor = 1.0  # OpenCV's mask is already carried by blur+overlay
    vignette_strength = max(0.0, min(1.0, float(fb_cfg.get("bg_vignette_strength", 0.35))))
    # Calibrated on a 44 s clip against the OpenCV mask: at strength 0.35 a
    # 0.83 rad angle lands within ~5% of the reference backdrop luma (0.60
    # over-brightens +60%, 1.10 crushes to -59%). Stronger strength => smaller
    # angle (FFmpeg's vignette darkens more as the angle shrinks).
    override_angle = fb_cfg.get("vignette_angle_override")
    vignette_angle = (
        f"{float(override_angle):.6f}" if override_angle is not None
        else f"{max(0.30, min(1.20, 0.83 * (0.35 / max(0.05, vignette_strength)))):.6f}"
    )
    if float(vignette_angle) <= 0.0:
        vignette_filter = ""  # explicit no-vignette baseline
    else:
        vignette_filter = f"vignette=angle={vignette_angle},"
    small_w = max(64, (target_w // 4) & ~1)
    small_h = max(64, (target_h // 4) & ~1)

    post_filters = opening_filters(config.get("render", {}).get("opening_impact", True))
    if subtitle_path and Path(subtitle_path).exists() and Path(subtitle_path).stat().st_size > 50:
        escaped_sub = str(Path(subtitle_path).as_posix()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        font_dir = Path(__file__).resolve().parents[1] / "backend" / "assets" / "fonts"
        escaped_fonts = str(font_dir.as_posix()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        post_filters.append(f"ass='{escaped_sub}':fontsdir='{escaped_fonts}'")

    tail_chain = ("," + ",".join(post_filters)) if post_filters else ""
    filter_complex = (
        f"[0:v]split=2[bg_in][fg_in];"
        f"[bg_in]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,"
        f"crop={small_w}:{small_h},gblur=sigma={blur_sigma:.2f},"
        f"colorchannelmixer=rr={darken_factor}:gg={darken_factor}:bb={darken_factor},{vignette_filter}"
        f"scale={target_w}:{target_h}:flags=bilinear[bg];"
        f"[fg_in]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease:flags=area[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1{tail_chain}[vout]"
    )

    encoder_args = (
        ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]
        if force_software else _get_h264_encoder_args(ffmpeg_bin, crf=crf, preset=preset)
    )
    ffmpeg_cmd = [
        ffmpeg_bin, "-y",
        "-hide_banner", "-loglevel", "error",
        "-i", str(norm_video_path),
        "-filter_complex", filter_complex,
        "-filter_complex_threads", _ffmpeg_thread_budget(),
        "-map", "[vout]",
        "-map", "0:a?",
        *encoder_args,
        "-c:a", "aac",
        "-b:a", "160k",
        "-af", "apad",  # audio can end a frame early after normalization
        "-shortest",
        "-movflags", "+faststart",
        str(output_path),
    ]
    t0 = time.time()
    res = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        error_type = _EncoderFailure if encoder_args[1] != "libx264" else RuntimeError
        raise error_type(f"FFmpeg fast blur_fit failed (rc={res.returncode}): {(res.stderr or '')[-1000:]}")
    render_time_s = time.time() - t0
    return {
        "output_path": str(output_path),
        "frames_rendered": total_frames,
        "total_source_frames": total_frames,
        "render_time_s": render_time_s,
        "fast_path": "ffmpeg_fit_blur",
        "encoder": encoder_args[1],
        "software_retry": bool(force_software),
    }


def _ffmpeg_thread_budget() -> str:
    """Share the existing rendering CPU budget; 0 leaves FFmpeg's default."""
    for name in ("JL_OPENCV_THREADS", "FRAMING_THREADS"):
        raw = (os.getenv(name) or "").strip()
        if raw.isdigit() and int(raw) > 0:
            return raw
    return "0"


def _rational_fps_arg(fps_arg: str, fps: float) -> str:
    """Return an exact rational frame rate for the static-crop FFmpeg graph."""
    raw = str(fps_arg or "").strip()
    if "/" in raw:
        try:
            num_s, den_s = raw.split("/", 1)
            if float(num_s) > 0 and float(den_s) > 0:
                return raw
        except Exception:
            pass
    try:
        value = float(raw)
    except Exception:
        value = float(fps)
    if not (value > 0):
        value = 30.0
    frac = Fraction(value).limit_denominator(1001)
    return f"{frac.numerator}/{frac.denominator}"


def _bounded_duration_arg(total_frames: int, fps_arg: str) -> Optional[str]:
    """Upper-bound audio padding at the exact video duration (rounded up to 1 µs)."""
    try:
        if "/" in fps_arg:
            num_s, den_s = fps_arg.split("/", 1)
            rate = Fraction(num_s) / Fraction(den_s)
        else:
            rate = Fraction(str(fps_arg))
        if rate <= 0:
            return None
        micros = math.ceil(Fraction(total_frames, 1) / rate * 1_000_000)
        return f"{micros / 1_000_000:.6f}"
    except Exception:
        return None


def _static_crop_fast_path_spans(
    norm_video_path: Path,
    plan_frames: List[Dict[str, Any]],
    config: Dict[str, Any],
    *,
    debug_overlay: bool,
    progress_cb: Optional[Callable[[float], None]],
    total_frames: int,
    target_w: int,
    target_h: int,
    src_w: int,
    src_h: int,
) -> Optional[List[Dict[str, Any]]]:
    """Return validated static spans when the opt-in fast path may run."""
    if (os.getenv("FRAMING_STATIC_CROP_FAST_PATH") or "").strip() != "1":
        return None
    fb_cfg = config.get("fallback") or {}
    if not bool(fb_cfg.get("ffmpeg_fast_path", True)):
        return None
    if str(fb_cfg.get("style", "blur_fit")).lower() != "blur_fit":
        return None
    if debug_overlay or progress_cb is not None:
        return None
    if not norm_video_path.is_file() or target_w < 64 or target_h < 64:
        return None
    if not plan_frames or total_frames <= 0 or total_frames != len(plan_frames):
        return None
    spans = _plan_static_spans(plan_frames, src_w, src_h)
    if spans is None and (os.getenv("FRAMING_STATIC_CROP_DECLINE_REASON") or "0") == "1":
        logging.getLogger(__name__).info(
            "Static-crop fast path declined: plan is not all-static "
            "(frames=%d, src=%dx%d)", len(plan_frames or []), src_w, src_h,
        )
    return spans


def _can_use_static_crop_ffmpeg_fast_path(
    norm_video_path: Path,
    plan_frames: List[Dict[str, Any]],
    config: Dict[str, Any],
    *,
    debug_overlay: bool,
    progress_cb: Optional[Callable[[float], None]],
    total_frames: int,
    target_w: int,
    target_h: int,
    src_w: int,
    src_h: int,
) -> bool:
    return bool(_static_crop_fast_path_spans(
        norm_video_path, plan_frames, config,
        debug_overlay=debug_overlay, progress_cb=progress_cb,
        total_frames=total_frames, target_w=target_w, target_h=target_h,
        src_w=src_w, src_h=src_h,
    ))


def _build_static_crop_filter_complex(
    spans: List[Dict[str, Any]],
    config: Dict[str, Any],
    *,
    target_w: int,
    target_h: int,
    fps_arg: str,
    subtitle_path: Optional[str | Path],
) -> str:
    """Build one bounded FFmpeg graph: trim/crop spans -> concat -> global tail."""
    from .impact import opening_filters

    fb_cfg = config.get("fallback") or {}
    blur_sigma = max(1.5, float(fb_cfg.get("blur_sigma", 30)) / 4.0)
    darken_alpha = max(0.0, min(1.0, float(fb_cfg.get("bg_darken_alpha", 0.56))))
    # OpenCV darkens multiplicatively then adds a radial vignette; additive
    # eq crushed shadows and read ~31% darker than the reference.
    darken_factor = 1.0  # OpenCV's mask is already carried by blur+overlay
    vignette_strength = max(0.0, min(1.0, float(fb_cfg.get("bg_vignette_strength", 0.35))))
    # Calibrated on a 44 s clip against the OpenCV mask: at strength 0.35 a
    # 0.83 rad angle lands within ~5% of the reference backdrop luma (0.60
    # over-brightens +60%, 1.10 crushes to -59%). Stronger strength => smaller
    # angle (FFmpeg's vignette darkens more as the angle shrinks).
    override_angle = fb_cfg.get("vignette_angle_override")
    vignette_angle = (
        f"{float(override_angle):.6f}" if override_angle is not None
        else f"{max(0.30, min(1.20, 0.83 * (0.35 / max(0.05, vignette_strength)))):.6f}"
    )
    if float(vignette_angle) <= 0.0:
        vignette_filter = ""  # explicit no-vignette baseline
    else:
        vignette_filter = f"vignette=angle={vignette_angle},"
    small_w = max(64, (target_w // 4) & ~1)
    small_h = max(64, (target_h // 4) & ~1)

    span_count = len(spans)
    parts: List[str] = []
    if span_count == 1:
        only = spans[0]
        parts.append(
            f"[0:v]trim=start_frame={only['start_frame']}:end_frame={only['end_frame']},"
            f"setpts=PTS-STARTPTS[s0]"
        )
    else:
        split_labels = "".join(f"[s{i}]" for i in range(span_count))
        parts.append(f"[0:v]split={span_count}{split_labels}")
        for i, span in enumerate(spans):
            parts.append(
                f"[s{i}]trim=start_frame={span['start_frame']}:end_frame={span['end_frame']},"
                f"setpts=PTS-STARTPTS[t{i}]"
            )

    for i, span in enumerate(spans):
        source_label = f"t{i}" if span_count > 1 else "s0"
        if span["state"] == "SINGLE":
            x1 = int(span["x1"])
            y1 = int(span["y1"])
            w = int(span["w"])
            h = int(span["h"])
            # Approximate the portrait enhancement path with conservative
            # luminance-only sharpening; keep the geometry exact.
            parts.append(
                f"[{source_label}]crop={w}:{h}:{x1}:{y1},"
                f"scale={target_w}:{target_h}:flags=lanczos,"
                f"unsharp=5:5:0.4:5:5:0.0,setsar=1[v{i}]"
            )
        else:
            parts.append(
                f"[{source_label}]split=2[bg{i}_in][fg{i}_in];"
                f"[bg{i}_in]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,"
                f"crop={small_w}:{small_h},gblur=sigma={blur_sigma:.2f},"
                f"colorchannelmixer=rr={darken_factor}:gg={darken_factor}:bb={darken_factor},{vignette_filter}"
                f"scale={target_w}:{target_h}:flags=bilinear[bg{i}];"
                f"[fg{i}_in]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease:flags=area[fg{i}];"
                f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1[v{i}]"
            )

    concat_inputs = "".join(f"[v{i}]" for i in range(span_count))
    parts.append(f"{concat_inputs}concat=n={span_count}:v=1:a=0[vcat]")

    post_filters = opening_filters(config.get("render", {}).get("opening_impact", True))
    if subtitle_path and Path(subtitle_path).exists() and Path(subtitle_path).stat().st_size > 50:
        escaped_sub = str(Path(subtitle_path).as_posix()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        font_dir = Path(__file__).resolve().parents[1] / "backend" / "assets" / "fonts"
        escaped_fonts = str(font_dir.as_posix()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        post_filters.append(f"ass='{escaped_sub}':fontsdir='{escaped_fonts}'")

    tail_filters = ["setsar=1", *post_filters]
    parts.append(f"[vcat]{','.join(tail_filters)}[vout]")
    return ";".join(parts)


def _probe_video_frame_count(path: Path, ffprobe_bin: str) -> Optional[int]:
    try:
        res = subprocess.run(
            [
                ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames",
                "-of", "default=nokey=1:noprint_wrappers=1", str(path),
            ],
            capture_output=True, text=True, timeout=120,
        )
        if res.returncode == 0:
            for line in reversed((res.stdout or "").splitlines()):
                token = line.strip()
                if token.isdigit():
                    return int(token)
    except Exception:
        pass
    try:
        cap = cv2.VideoCapture(str(path))
        if cap.isOpened():
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            if count > 0:
                return count
    except Exception:
        pass
    return None


def _render_static_crop_ffmpeg_fast(
    norm_video_path: Path,
    output_path: Path,
    config: Dict[str, Any],
    *,
    spans: List[Dict[str, Any]],
    ffmpeg_bin: str,
    ffprobe_bin: str,
    target_w: int,
    target_h: int,
    total_frames: int,
    crf: int,
    preset: str,
    subtitle_path: Optional[str | Path],
    force_software: bool,
    fps_arg: str,
) -> Dict[str, Any]:
    """Render static SINGLE/FIT_BLUR spans in one bounded FFmpeg graph."""
    filter_complex = _build_static_crop_filter_complex(
        spans, config,
        target_w=target_w, target_h=target_h,
        fps_arg=fps_arg, subtitle_path=subtitle_path,
    )
    encoder_args = (
        ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]
        if force_software else _get_h264_encoder_args(ffmpeg_bin, crf=crf, preset=preset)
    )
    # Write to a sibling temp file and atomically replace only after the frame
    # count is validated, so a failed graph never leaves a partial output.
    temp_output = output_path.with_name(
        f".{output_path.stem}.static_tmp{output_path.suffix or '.mp4'}"
    )
    try:
        temp_output.unlink(missing_ok=True)
    except OSError:
        pass
    ffmpeg_cmd = [
        ffmpeg_bin, "-y",
        "-hide_banner", "-loglevel", "error",
        "-i", str(norm_video_path),
        "-filter_complex", filter_complex,
        "-filter_complex_threads", _ffmpeg_thread_budget(),
        "-map", "[vout]",
        "-map", "0:a?",
        *encoder_args,
        "-c:a", "aac",
        "-b:a", "160k",
        "-r", fps_arg,
    ]
    duration_arg = _bounded_duration_arg(total_frames, fps_arg)
    if duration_arg:
        # Preserve the original audio timeline from t=0 but bound silence
        # padding to the exact video duration (avoids unbounded apad).
        ffmpeg_cmd.extend(["-af", f"apad,atrim=end={duration_arg}"])
    else:
        ffmpeg_cmd.extend(["-af", "apad"])
    ffmpeg_cmd.extend([
        "-movflags", "+faststart",
        str(temp_output),
    ])
    t0 = time.time()
    try:
        res = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, timeout=600)
        if res.returncode != 0:
            raise _FastPathError(
                f"FFmpeg static-crop fast path failed (rc={res.returncode}): {(res.stderr or '')[-1000:]}"
            )
        actual_frames = _probe_video_frame_count(temp_output, ffprobe_bin)
        # An unmeasurable count must not fail a render that the OpenCV path
        # would finish; only a measured mismatch is fatal.
        if actual_frames is not None and actual_frames != total_frames:
            raise _FastPathError(
                f"FFmpeg static-crop fast path frame count mismatch: "
                f"expected {total_frames}, got {actual_frames}"
            )
        os.replace(temp_output, output_path)
    except Exception:
        try:
            temp_output.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    render_time_s = time.time() - t0
    return {
        "output_path": str(output_path),
        "frames_rendered": actual_frames if actual_frames is not None else total_frames,
        "total_source_frames": total_frames,
        "render_time_s": render_time_s,
        "fast_path": "ffmpeg_static_crop",
        "encoder": encoder_args[1],
        "software_retry": bool(force_software),
    }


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
    Pure full-frame FIT_BLUR clips bypass the Python frame loop via FFmpeg filter_complex.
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

    out_cfg = config.get("output", {})
    target_w = int(out_cfg.get("width", 1080))
    target_h = int(out_cfg.get("height", 1920))
    crf = int(out_cfg.get("crf", 18))
    preset = (
        os.getenv("FRAMING_FFMPEG_PRESET")
        or os.getenv("FFMPEG_PRESET")
        or str(out_cfg.get("preset", "medium"))
    ).strip() or "veryfast"

    if _can_use_fit_blur_ffmpeg_fast_path(
        norm_video_path,
        plan_frames,
        config,
        debug_overlay=debug_overlay,
        progress_cb=progress_cb,
        total_frames=total_frames,
        target_w=target_w,
        target_h=target_h,
    ):
        cap.release()
        return _render_fit_blur_ffmpeg_fast(
            norm_video_path,
            output_path,
            config,
            ffmpeg_bin=bins["ffmpeg"],
            target_w=target_w,
            target_h=target_h,
            total_frames=total_frames,
            crf=crf,
            preset=preset,
            subtitle_path=subtitle_path,
            force_software=force_software,
        )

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

    try:
        static_spans = _static_crop_fast_path_spans(
            norm_video_path,
            plan_frames,
            config,
            debug_overlay=debug_overlay,
            progress_cb=progress_cb,
            total_frames=total_frames,
            target_w=target_w,
            target_h=target_h,
            src_w=src_w,
            src_h=src_h,
        )
    except Exception as exc:  # malformed plans must not escape validation
        logging.getLogger(__name__).warning(
            "Static-crop plan validation failed (%s); using the OpenCV renderer",
            type(exc).__name__,
        )
        static_spans = None
    if static_spans:
        cap.release()
        try:
            return _render_static_crop_ffmpeg_fast(
                norm_video_path,
                output_path,
                config,
                spans=static_spans,
                ffmpeg_bin=bins["ffmpeg"],
                ffprobe_bin=bins.get("ffprobe") or "ffprobe",
                target_w=target_w,
                target_h=target_h,
                total_frames=total_frames,
                crf=crf,
                preset=preset,
                subtitle_path=subtitle_path,
                force_software=force_software,
                fps_arg=_rational_fps_arg(fps_arg, fps),
            )
        except Exception as exc:  # never lose a clip to an optional fast path
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            logging.getLogger(__name__).warning(
                "Static-crop fast path failed (%s): %s; using the OpenCV renderer",
                type(exc).__name__, str(exc)[:300],
            )
            cap = cv2.VideoCapture(str(norm_video_path))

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
        "-af", "apad",  # audio can end a frame early after normalization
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

    import queue
    import threading

    t0 = time.time()
    try:
        render_timeout_s = max(60.0, float(os.getenv("FRAMING_RENDER_TIMEOUT_SECONDS", "420")))
    except ValueError:
        render_timeout_s = 420.0
    render_deadline = time.monotonic() + render_timeout_s
    frame_idx = 0
    decode_q: "queue.Queue[Optional[np.ndarray]]" = queue.Queue(maxsize=4)
    write_q: "queue.Queue[Optional[np.ndarray]]" = queue.Queue(maxsize=4)
    stop_event = threading.Event()
    worker_errors: list[BaseException] = []

    def _put_with_stop(q: "queue.Queue[Optional[np.ndarray]]", item: Optional[np.ndarray]) -> bool:
        while not stop_event.is_set():
            if time.monotonic() >= render_deadline:
                worker_errors.append(TimeoutError(f"Framing render timed out after {render_timeout_s:g}s"))
                stop_event.set()
                return False
            try:
                q.put(item, timeout=0.1)
                return True
            except queue.Full:
                continue
        return False

    def _decode_loop() -> None:
        try:
            while not stop_event.is_set():
                ret, decoded = cap.read()
                if not ret or decoded is None:
                    break
                if not _put_with_stop(decode_q, decoded):
                    break
        except BaseException as exc:
            worker_errors.append(exc)
        finally:
            try:
                decode_q.put(None, timeout=1.0)
            except queue.Full:
                pass

    def _write_loop() -> None:
        try:
            while True:
                buf = write_q.get()
                if buf is None:
                    break
                proc.stdin.write(memoryview(buf).cast("B"))
        except BrokenPipeError:
            stop_event.set()
        except BaseException as exc:
            worker_errors.append(exc)
            stop_event.set()

    reader_thread = threading.Thread(target=_decode_loop, name="framing-decode", daemon=True)
    writer_thread = threading.Thread(target=_write_loop, name="framing-write", daemon=True)
    reader_thread.start()
    writer_thread.start()

    try:
        while True:
            if time.monotonic() >= render_deadline:
                worker_errors.append(TimeoutError(f"Framing render timed out after {render_timeout_s:g}s"))
                stop_event.set()
                break
            try:
                frame = decode_q.get(timeout=0.5)
            except queue.Empty:
                if stop_event.is_set() or not reader_thread.is_alive():
                    break
                continue
            if frame is None or stop_event.is_set():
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
            fb_cfg = config.get("fallback", {})
            fallback_style = fb_cfg.get("style", "blur_fit")
            fb_sigma = int(fb_cfg.get("blur_sigma", 30))
            fb_darken = float(fb_cfg.get("bg_darken_alpha", 0.56))
            fb_vignette = float(fb_cfg.get("bg_vignette_strength", 0.35))
            fb_shadow = int(fb_cfg.get("fg_shadow_px", 10))
            if state == "FIT_BLUR":
                final_frame = render_fit_blur_frame(
                    frame_for_render, target_w, target_h,
                    blur_sigma=fb_sigma,
                    content_box=plan.get("content_box") if plan else None,
                    darken_alpha=fb_darken,
                    vignette_strength=fb_vignette,
                    fg_shadow_px=fb_shadow,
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
                    target_w, target_h, portrait=True,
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
                        blur_sigma=fb_sigma,
                        content_box=plan.get("content_box") if plan else None,
                        darken_alpha=fb_darken,
                        vignette_strength=fb_vignette,
                        fg_shadow_px=fb_shadow,
                    )

            contig = np.ascontiguousarray(final_frame)
            if not _put_with_stop(write_q, contig):
                break
            frame_idx += 1

            if progress_cb and total_frames > 0 and frame_idx % 30 == 0:
                progress_cb(frame_idx / total_frames)

    except BrokenPipeError:
        stop_event.set()
    except BaseException:
        stop_event.set()
        raise
    finally:
        if stop_event.is_set():
            # Drain stale buffered frames so the writer thread sees None immediately.
            while not write_q.empty():
                try:
                    write_q.get_nowait()
                except queue.Empty:
                    break
        else:
            reader_thread.join(timeout=5.0)
        while writer_thread.is_alive():
            try:
                write_q.put(None, timeout=0.5)
                break
            except queue.Full:
                if stop_event.is_set():
                    break
        writer_thread.join(timeout=60.0)
        stop_event.set()
        reader_thread.join(timeout=5.0)
        cap.release()
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
        if worker_errors and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            if not worker_errors:
                worker_errors.append(TimeoutError("FFmpeg render finalization timed out"))
        err_file.close()
    if worker_errors:
        raise worker_errors[0]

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
        "encoder": encoder_args[1],
        "software_retry": bool(force_software),
    }
