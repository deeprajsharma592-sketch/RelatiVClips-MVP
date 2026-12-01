"""Selection, selective matting, head-anchored placement and QC for text-behind-head.

Permissive matting backends (Apache-2.0):
  1. MODNet ONNX via ``onnxruntime`` when an explicit/local ``modnet.onnx`` is
     configured/present (never downloads weights inside request handlers).
  2. MediaPipe Selfie Segmentation (Apache-2.0) when ``mediapipe`` is installed.

Unsupported environments fail closed (``enabled=False``) and leave ordinary
captions untouched. Only requested hero intervals on ``single_face`` layouts are
decoded and matted.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import cv2
import numpy as np

import engine_config
from .edit_cache import EditCache

HERO_ANIMS = (
    "slam_scale",
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "had", "has", "have", "he", "her", "his", "i", "if", "in", "is", "it",
    "its", "me", "my", "of", "on", "or", "our", "she", "so", "that", "the",
    "their", "them", "they", "this", "to", "was", "we", "were", "with", "you",
    "your",
}

_gpu_slots = threading.BoundedSemaphore(max(1, int(os.environ.get("EDIT_MATTE_GPU_CONCURRENCY", "1"))))
_MODNET_CACHE: dict[str, Any] = {}
_YUNET_CACHE: dict[str, Any] = {}


def _modnet_candidates() -> list[Path]:
    explicit = os.environ.get("EDIT_MATTE_ONNX_PATH", "").strip()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    root = engine_config.REPO_ROOT
    candidates.extend(
        [
            root / "data" / "models" / "modnet.onnx",
            root / "framing" / "models" / "modnet.onnx",
            root / "temp" / "models" / "modnet.onnx",
        ]
    )
    return candidates


def _modnet_segmenter() -> tuple[Callable[[np.ndarray], np.ndarray], str] | None:
    model_path = next((p for p in _modnet_candidates() if p.is_file()), None)
    if model_path is None:
        return None
    import onnxruntime as ort  # type: ignore[import-not-found]

    key = str(model_path.resolve())
    session = _MODNET_CACHE.get(key)
    if session is None:
        avail = set(ort.get_available_providers())
        providers = [p for p in ("CUDAExecutionProvider", "CoreMLExutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider") if p in avail]
        if "CPUExecutionProvider" not in providers:
            providers.append("CPUExecutionProvider")
        session = ort.InferenceSession(key, providers=providers)
        _MODNET_CACHE[key] = session
    input_name = session.get_inputs()[0].name

    def predict(rgb: np.ndarray) -> np.ndarray:
        h, w = rgb.shape[:2]
        # MODNet requires dimensions divisible by 32. 384x672 preserves 9:16 closely.
        in_w, in_h = 384, 672
        resized = cv2.resize(rgb, (in_w, in_h), interpolation=cv2.INTER_AREA)
        tensor = (resized.astype(np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None, ...]
        out = session.run(None, {input_name: tensor})[0]
        matte = np.squeeze(out).astype(np.float32)
        if matte.shape != (h, w):
            matte = cv2.resize(matte, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(matte, 0.0, 1.0)

    return predict, "modnet-onnx"


def _mediapipe_segmenter() -> tuple[Callable[[np.ndarray], np.ndarray], str]:
    import mediapipe as mp  # type: ignore[import-not-found]

    model = mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1)

    def predict(rgb: np.ndarray) -> np.ndarray:
        return np.asarray(model.process(rgb).segmentation_mask, dtype=np.float32)

    return predict, "mediapipe-selfie-segmentation"


def resolve_segmenter() -> tuple[Callable[[np.ndarray], np.ndarray], str]:
    """Return a permissively licensed portrait segmenter and its identifier."""
    modnet = _modnet_segmenter()
    if modnet is not None:
        return modnet
    return _mediapipe_segmenter()


def active_matte_model_name() -> str:
    if any(p.is_file() for p in _modnet_candidates()):
        try:
            import onnxruntime  # noqa: F401
            return "modnet-onnx"
        except Exception:
            pass
    try:
        import mediapipe  # noqa: F401
        return "mediapipe-selfie-segmentation"
    except Exception:
        return "unavailable"


def _yunet_detector() -> Any | None:
    model_path = engine_config.REPO_ROOT / "framing" / "models" / "face_detection_yunet_2023mar.onnx"
    if not model_path.is_file():
        return None
    cached = _YUNET_CACHE.get(str(model_path))
    if cached is not None:
        return cached
    try:
        from framing.vision import YuNetFaceDetector

        detector = YuNetFaceDetector(model_path, score_threshold=0.55)
        _YUNET_CACHE[str(model_path)] = detector
        return detector
    except Exception:
        return None


def _detect_face_norm(bgr: np.ndarray) -> tuple[float, float, float, float] | None:
    detector = _yunet_detector()
    if detector is None or bgr.size == 0:
        return None
    h, w = bgr.shape[:2]
    try:
        faces = detector.detect(bgr, w, h, min(360, w))
    except Exception:
        return None
    if not faces:
        return None
    best = max(faces, key=lambda f: float(f.w * f.h))
    return (
        max(0.0, float(best.x) / max(1, w)),
        max(0.0, float(best.y) / max(1, h)),
        min(1.0, float(best.w) / max(1, w)),
        min(1.0, float(best.h) / max(1, h)),
    )


def _words(transcript: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    sources = list(transcript.get("words") or [])
    if not sources:
        for segment in transcript.get("segments") or []:
            if isinstance(segment, Mapping):
                sources.extend(segment.get("words") or [])
    for raw in sources:
        if not isinstance(raw, Mapping):
            continue
        word = str(raw.get("word") or raw.get("w") or "").strip(" \t\n.,!?;:\"'()[]{}")
        try:
            t0 = float(raw.get("start", raw.get("t0", 0.0)))
            t1 = float(raw.get("end", raw.get("t1", t0 + 0.12)))
        except (TypeError, ValueError):
            continue
        if word and t1 > t0:
            out.append({"word": word, "t0": t0, "t1": t1})
    return sorted(out, key=lambda item: (item["t0"], item["t1"]))


def _single_face_segment(segments: Sequence[Mapping[str, Any]], t: float) -> Mapping[str, Any] | None:
    return next(
        (
            segment for segment in segments
            if segment.get("type") == "single_face"
            and float(segment.get("t0", 0.0)) <= t < float(segment.get("t1", 0.0))
        ),
        None,
    )


def select_hero_text(
    transcript: Mapping[str, Any],
    layout_segments: Sequence[Mapping[str, Any]],
    *,
    duration: float,
    fps: int = 30,
    max_items: int | None = None,
) -> list[dict[str, Any]]:
    """Deterministic JSON-only fallback selector aligned to transcript words."""
    candidates: list[dict[str, Any]] = []
    for item in _words(transcript):
        token = item["word"]
        lowered = token.lower()
        is_number = any(ch.isdigit() for ch in token)
        if lowered in STOPWORDS or (not is_number and len(token) < 3) or not any(ch.isalnum() for ch in token):
            continue
        segment = _single_face_segment(layout_segments, item["t0"])
        if segment is None:
            continue
        end = min(float(segment["t1"]), duration, max(item["t1"] + 0.65, item["t0"] + 0.8))
        if end - item["t0"] < 0.35:
            continue
        candidates.append({**item, "t1": end})

    selected: list[dict[str, Any]] = []
    limit = max_items if max_items is not None else max(1, int(duration // 4.5) + 1)
    for item in candidates:
        if selected and item["t0"] - selected[-1]["t0"] < 3.0:
            continue
        digest = hashlib.sha256(f"{item['word']}:{item['t0']:.3f}".encode()).digest()
        selected.append(
            {
                "t0": round(item["t0"] * fps) / fps,
                "t1": round(item["t1"], 3),
                "word": item["word"].upper(),
                "anim": "slam_scale" if not selected else HERO_ANIMS[digest[0] % len(HERO_ANIMS)],
                "color_idx": digest[1] % 4,
                "enabled": True,
                "x_pct": 50.0,
                "y_pct": 28.0,
                "width_pct": 90.0,
            }
        )
        if len(selected) >= limit:
            break
    return selected


def requested_matte_ranges(hero_text: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"t0": float(hero["t0"]), "t1": float(hero["t1"]), "enabled": True}
        for hero in hero_text if hero.get("enabled", True)
    ]


def _interp_crop(segment: Mapping[str, Any], t: float) -> tuple[float, float, float, float]:
    crops = segment.get("crops") or []
    frames = (crops[0].get("keyframes") or []) if crops else []
    if not frames:
        return 0.0, 0.0, 1.0, 1.0
    frames = sorted(frames, key=lambda item: float(item.get("t", 0.0)))
    if t <= float(frames[0].get("t", 0.0)):
        frame = frames[0]
        return tuple(float(frame[key]) for key in ("x", "y", "w", "h"))
    for left, right in zip(frames, frames[1:]):
        lt, rt = float(left["t"]), float(right["t"])
        if t <= rt:
            ratio = 0.0 if rt <= lt else (t - lt) / (rt - lt)
            return tuple(float(left[key]) + (float(right[key]) - float(left[key])) * ratio for key in ("x", "y", "w", "h"))
    frame = frames[-1]
    return tuple(float(frame[key]) for key in ("x", "y", "w", "h"))


def _power1_in_out(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 2.0 * p * p if p < 0.5 else 1.0 - 2.0 * (1.0 - p) ** 2


def _final_crop(frame: np.ndarray, segment: Mapping[str, Any], t: float, size: tuple[int, int]) -> np.ndarray:
    """Apply the exact same GSAP + 4096px-capped transform as composer/edit_document.py."""
    from composer.edit_document import CANVAS_H, CANVAS_W, _keyframes, _panel_scale, _panel_transform

    src_h, src_w = frame.shape[:2]
    crops = segment.get("crops") or []
    crop = crops[0] if crops and isinstance(crops[0], Mapping) else {"keyframes": []}
    frames = _keyframes(crop, (0.0, 0.0, 1.0, 1.0))
    base = frames[0]
    k0 = _panel_scale(CANVAS_W, CANVAS_H, float(src_w), float(src_h), base)

    if t <= frames[0]["t"] or len(frames) == 1:
        tx, ty, scale = _panel_transform(frames[0], base, CANVAS_W, CANVAS_H, float(src_w), float(src_h))
    else:
        tx, ty, scale = _panel_transform(frames[-1], base, CANVAS_W, CANVAS_H, float(src_w), float(src_h))
        for left, right in zip(frames, frames[1:]):
            lt, rt = float(left["t"]), float(right["t"])
            if rt <= lt:
                continue
            if t <= rt:
                dur = max(0.05, rt - lt)
                e = _power1_in_out((t - lt) / dur)
                tx0, ty0, s0 = _panel_transform(left, base, CANVAS_W, CANVAS_H, float(src_w), float(src_h))
                tx1, ty1, s1 = _panel_transform(right, base, CANVAS_W, CANVAS_H, float(src_w), float(src_h))
                tx = tx0 + (tx1 - tx0) * e
                ty = ty0 + (ty1 - ty0) * e
                scale = s0 + (s1 - s0) * e
                break

    eff_k = k0 * scale
    sx = size[0] / float(CANVAS_W)
    sy = size[1] / float(CANVAS_H)
    mat = np.float32([[eff_k * sx, 0.0, tx * sx], [0.0, eff_k * sy, ty * sy]])
    return cv2.warpAffine(frame, mat, size, flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))


def _ffmpeg_rgba(path: Path, width: int, height: int, fps: float) -> subprocess.Popen:
    command = [
        shutil.which("ffmpeg") or "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", f"{fps:.6f}", "-i", "-",
        "-an", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0",
        "-g", "1", "-keyint_min", "1",
        "-row-mt", "0", "-threads", "1", "-deadline", "good", "-cpu-used", "2",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-map_metadata", "-1", str(path),
    ]
    return subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def _mask_metrics(
    masks: Sequence[np.ndarray],
    face_boxes: Sequence[tuple[int, tuple[float, float, float, float]]] = (),
) -> dict[str, float | None]:
    if not masks:
        return {
            "mean_iou": 0.0,
            "min_iou": 0.0,
            "mean_area_ratio": 0.0,
            "edge_touch_ratio": 1.0,
            "side_top_edge_ratio": 1.0,
            "face_coverage": None,
            "mask_to_face_ratio": None,
        }
    binary = [mask >= 0.5 for mask in masks]
    ious: list[float] = []
    for left, right in zip(binary, binary[1:]):
        union = np.logical_or(left, right).sum()
        ious.append(float(np.logical_and(left, right).sum() / union) if union else 1.0)
    areas = [float(mask.mean()) for mask in binary]
    edge: list[float] = []
    side_top: list[float] = []
    for mask in binary:
        border = np.concatenate((mask[0], mask[-1], mask[:, 0], mask[:, -1]))
        edge.append(float(border.mean()))
        st = np.concatenate((mask[0], mask[:, 0], mask[:, -1]))
        side_top.append(float(st.mean()))

    face_covs: list[float] = []
    area_ratios: list[float] = []
    for idx, box in face_boxes:
        if 0 <= idx < len(binary):
            m = binary[idx]
            mh, mw = m.shape[:2]
            fx, fy, fw, fh = box
            x0 = max(0, int(round(fx * mw)))
            x1 = min(mw, max(x0 + 1, int(round((fx + fw) * mw))))
            y0 = max(0, int(round((fy - 0.12 * fh) * mh)))
            y1 = min(mh, max(y0 + 1, int(round((fy + fh) * mh))))
            head_roi = m[y0:y1, x0:x1]
            if head_roi.size > 0:
                face_covs.append(float(head_roi.mean()))
            face_area = max(1.0, (fw * mw) * (fh * mh))
            area_ratios.append(float(m.sum()) / face_area)

    return {
        "mean_iou": float(np.mean(ious)) if ious else 1.0,
        "min_iou": float(np.min(ious)) if ious else 1.0,
        "mean_area_ratio": float(np.mean(areas)),
        "edge_touch_ratio": float(np.mean(edge)),
        "side_top_edge_ratio": float(np.mean(side_top)),
        "face_coverage": float(np.mean(face_covs)) if face_covs else None,
        "mask_to_face_ratio": float(np.mean(area_ratios)) if area_ratios else None,
    }


def _qc(
    metrics: Mapping[str, float | None],
    sampled_frames: int,
    elapsed: float,
    *,
    model_name: str = "mediapipe-selfie-segmentation",
) -> dict[str, Any]:
    reason = "ok"
    accepted = True
    mean_area = float(metrics["mean_area_ratio"] or 0.0)
    mean_iou = float(metrics["mean_iou"] or 0.0)
    min_iou = float(metrics["min_iou"] or 0.0)
    edge_touch = float(metrics["edge_touch_ratio"] or 0.0)
    side_top = float(metrics.get("side_top_edge_ratio") or 0.0)
    face_cov = metrics.get("face_coverage")
    mask_to_face = metrics.get("mask_to_face_ratio")

    if sampled_frames < 2:
        accepted, reason = False, "too_few_frames"
    elif mean_area < 0.04 or mean_area > 0.85:
        accepted, reason = False, "mask_area_out_of_range"
    elif mean_iou < 0.78 or min_iou < 0.45:
        accepted, reason = False, "temporal_flicker"
    elif side_top > 0.65 or edge_touch > 0.85:
        accepted, reason = False, "mask_touches_frame_edge"
    elif face_cov is not None and face_cov < 0.55:
        accepted, reason = False, "missing_head_region"
    elif mask_to_face is not None and mask_to_face < 1.35:
        accepted, reason = False, "mask_area_below_face"

    out: dict[str, Any] = {
        "accepted": accepted,
        "reason": reason,
        "model": model_name,
        "sampled_frames": sampled_frames,
        "processing_seconds": round(elapsed, 4),
    }
    for key in ("mean_iou", "min_iou", "mean_area_ratio", "edge_touch_ratio", "side_top_edge_ratio", "face_coverage", "mask_to_face_ratio"):
        val = metrics.get(key)
        if val is not None:
            out[key] = round(float(val), 4)
    return out


def _failed_range(t0: float, t1: float, reason: str, elapsed: float = 0.0, *, model_name: str = "unavailable") -> dict[str, Any]:
    return {
        "t0": t0, "t1": t1, "enabled": False,
        "qc": {"accepted": False, "reason": reason, "model": model_name, "sampled_frames": 0, "processing_seconds": round(elapsed, 4)},
    }


def _hero_font_size(word: str, width_pct: float, configured_size: int = 360) -> int:
    return min(int(configured_size), int(1080.0 * width_pct / 100.0 / max(1.0, len(word) * 0.62)))


def _render_hero_mask(
    word: str,
    width: int,
    height: int,
    *,
    x_pct: float,
    y_pct: float,
    width_pct: float,
    configured_size: int = 360,
) -> np.ndarray:
    """Render an approximate binary glyph mask matching the composer's layout box."""
    mask = np.zeros((height, width), dtype=np.uint8)
    font_px_1080 = _hero_font_size(word, width_pct, configured_size)
    scale_to_proxy = width / 1080.0
    font_px = max(12, int(round(font_px_1080 * scale_to_proxy)))

    font_path = engine_config.REPO_ROOT / "backend" / "assets" / "fonts" / "Montserrat-ExtraBold.ttf"
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore[import-not-found]

        if font_path.is_file():
            pil_img = Image.new("L", (width, height), 0)
            draw = ImageDraw.Draw(pil_img)
            font = ImageFont.truetype(str(font_path), font_px)
            bbox = draw.textbbox((0, 0), word, font=font)
            tw = max(1, bbox[2] - bbox[0])
            cx = int(round(x_pct / 100.0 * width))
            top = int(round(y_pct / 100.0 * height))
            draw.text((cx - tw // 2 - bbox[0], top - bbox[1]), word, fill=255, font=font)
            return np.asarray(pil_img) >= 128
    except Exception:
        pass

    # Deterministic OpenCV fallback matched to the composer's CSS box.
    face = cv2.FONT_HERSHEY_DUPLEX
    thickness = max(2, int(round(font_px * 0.16)))
    (tw0, th0), _ = cv2.getTextSize(word, face, 1.0, thickness)
    target_w = min(width * (width_pct / 100.0), max(12.0, font_px * len(word) * 0.62))
    font_scale = max(0.35, min(target_w / max(1, tw0), (font_px * 0.82) / max(1, th0)))
    (tw, th), _ = cv2.getTextSize(word, face, font_scale, thickness)
    cx = int(round(x_pct / 100.0 * width))
    top = int(round(y_pct / 100.0 * height))
    x0 = max(0, min(width - 1, cx - tw // 2))
    y_base = max(th, min(height - 1, top + th))
    cv2.putText(mask, word, (x0, y_base), face, font_scale, 255, thickness, cv2.LINE_AA)
    return mask >= 128


def _measure_occlusion(
    word: str,
    masks: Sequence[np.ndarray],
    *,
    x_pct: float,
    y_pct: float,
    width_pct: float,
    configured_size: int = 360,
) -> float:
    if not masks or not word.strip():
        return 0.0
    mh, mw = masks[0].shape[:2]
    text_mask = _render_hero_mask(
        word, mw, mh, x_pct=x_pct, y_pct=y_pct, width_pct=width_pct, configured_size=configured_size
    )
    total = int(text_mask.sum())
    if total == 0:
        return 0.0
    indices = sorted({0, len(masks) // 2, len(masks) - 1})
    fractions = [float((text_mask & (masks[i] >= 0.5)).sum()) / total for i in indices]
    return float(np.mean(fractions))


def _place_hero_with_occlusion(
    hero: Mapping[str, Any],
    masks: Sequence[np.ndarray],
    face_box: tuple[float, float, float, float] | None,
    *,
    max_occlusion: float = 0.40,
    configured_size: int = 360,
) -> dict[str, Any]:
    """Anchor hero text to the speaker head/shoulders and enforce occlusion <= 40%."""
    word = str(hero.get("word") or "").strip().upper()
    if not masks:
        return {**hero, "enabled": False}

    mh, mw = masks[0].shape[:2]
    if face_box is not None:
        fx, fy, fw, fh = face_box
        face_cx_pct = (fx + fw * 0.5) * 100.0
        head_y_pct = max(10.0, min(48.0, (fy + fh * 0.12) * 100.0))
        crown_y_pct = max(10.0, min(44.0, (fy - fh * 0.06) * 100.0))
        shoulder_y_pct = max(12.0, min(52.0, (fy + fh * 0.62) * 100.0))
    else:
        # Derive an approximate head/shoulder anchor from the upper third of the matte.
        mid = masks[len(masks) // 2] >= 0.5
        ys, xs = np.where(mid)
        if len(ys):
            top_y = float(ys.min()) / max(1, mh)
            upper_xs = xs[ys <= ys.min() + max(4, int(0.18 * mh))]
            cx = float(upper_xs.mean()) / max(1, mw) if len(upper_xs) else 0.5
            face_cx_pct = cx * 100.0
            head_y_pct = max(10.0, min(48.0, top_y * 100.0 + 4.0))
            crown_y_pct = max(10.0, min(44.0, top_y * 100.0 - 2.0))
            shoulder_y_pct = max(12.0, min(52.0, top_y * 100.0 + 16.0))
        else:
            face_cx_pct = 50.0
            head_y_pct, crown_y_pct, shoulder_y_pct = 24.0, 14.0, 34.0

    # Keep clear of bottom caption safe zone (caption area starts around ~68% down).
    def clamp_y(val: float, w_pct: float) -> float:
        f_px = _hero_font_size(word, w_pct, configured_size)
        word_h_pct = (f_px * 0.90 / 1920.0) * 100.0
        max_top = max(10.0, min(52.0, 64.0 - word_h_pct))
        return round(max(10.0, min(max_top, val)), 2)

    def clamp_x(val: float, w_pct: float) -> float:
        half = w_pct / 2.0
        lo = max(5.0, half + 4.0)
        hi = min(95.0, 100.0 - half - 4.0)
        if lo > hi:
            return 50.0
        return round(max(lo, min(hi, val)), 2)

    width_candidates = [90.0, 86.0, 80.0, 72.0]
    y_candidates = [head_y_pct, crown_y_pct, shoulder_y_pct, 12.0, 18.0]
    best_valid: tuple[float, float, float, float] | None = None
    lowest_overall: tuple[float, float, float, float] | None = None

    for w_pct in width_candidates:
        cx = clamp_x(face_cx_pct, w_pct)
        x_shifts = [cx]
        if w_pct <= 82.0:
            x_shifts.extend([clamp_x(cx - 12.0, w_pct), clamp_x(cx + 12.0, w_pct)])
        for y_raw in y_candidates:
            cy = clamp_y(y_raw, w_pct)
            for x_cand in x_shifts:
                occ = _measure_occlusion(
                    word, masks, x_pct=x_cand, y_pct=cy, width_pct=w_pct, configured_size=configured_size
                )
                cand = (occ, x_cand, cy, w_pct)
                if lowest_overall is None or occ < lowest_overall[0]:
                    lowest_overall = cand
                if occ <= max_occlusion + 1e-6:
                    # Prefer candidates with visible overlap (0.04..max_occlusion) so the
                    # word genuinely interacts behind the speaker rather than floating clear.
                    if occ >= 0.04:
                        best_valid = cand
                        break
                    if best_valid is None:
                        best_valid = cand
            if best_valid is not None and best_valid[0] >= 0.04:
                break
        if best_valid is not None and best_valid[0] >= 0.04:
            break

    chosen = best_valid or lowest_overall
    if chosen is None:
        return {**hero, "enabled": False}
    occ, x_pct, y_pct, width_pct = chosen
    return {
        **hero,
        "x_pct": x_pct,
        "y_pct": y_pct,
        "width_pct": width_pct,
        "occlusion": round(float(occ), 4),
        "enabled": bool(hero.get("enabled", True)) and occ <= max_occlusion + 1e-6,
    }


def _load_sampled_masks(matte_path: Path, sample_count: int = 3) -> list[np.ndarray]:
    if not matte_path.is_file():
        return []
    cap = cv2.VideoCapture(str(matte_path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total <= 0:
        frames: list[np.ndarray] = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            gray = frame[:, :, 0] if frame.ndim == 3 else frame
            frames.append(gray.astype(np.float32) / 255.0)
        cap.release()
        return frames
    idxs = sorted({0, total // 2, max(0, total - 1)}) if sample_count >= 3 else [0]
    out: list[np.ndarray] = []
    for idx in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if ok:
            gray = frame[:, :, 0] if frame.ndim == 3 else frame
            out.append(gray.astype(np.float32) / 255.0)
    cap.release()
    return out


def build_matte_ranges(
    source_path: str | Path,
    ranges: Sequence[Mapping[str, Any]],
    layout_segments: Sequence[Mapping[str, Any]],
    *,
    clip_start: float,
    source_sha: str,
    cache: EditCache,
    fps: int = 30,
    segmenter: Callable[[np.ndarray], np.ndarray] | None = None,
    final_size: tuple[int, int] = (1080, 1920),
    proxy_width: int = 360,
) -> tuple[list[dict[str, Any]], str, bool]:
    """Build cached matte/cutout assets for only ``ranges``.

    Returns ``(range documents, content key, cache_hit)``. A missing optional
    runtime is represented as disabled ranges rather than an exception.
    """
    normalized = [{"t0": round(float(item["t0"]), 4), "t1": round(float(item["t1"]), 4)} for item in ranges]
    model_tag = "custom-segmenter" if segmenter is not None else active_matte_model_name()
    key = cache.key(
        "matte",
        source_sha=source_sha,
        start=clip_start,
        end=clip_start + max((item["t1"] for item in normalized), default=0.0),
        params={
            "ranges": normalized,
            "model": model_tag,
            "ema": 0.65,
            "alpha_codec": "vp9-g1",
            "final_size": final_size,
            "proxy_width": proxy_width,
            "qc_v": 2,
        },
        deps={"layout": hashlib.sha256(repr(list(layout_segments)).encode()).hexdigest()},
    )
    payload, hit = cache.get_json("matte", key)
    if hit:
        cached_ranges = list(payload.get("matte_ranges") or [])
        root = cache.stage_dir(key)
        for item in cached_ranges:
            for field in ("matte_path", "cutout_path", "proxy_path"):
                if item.get(field) and not Path(str(item[field])).is_absolute():
                    item[field] = str(root / str(item[field]))
        return cached_ranges, key, True

    started = time.perf_counter()
    if not normalized:
        cache.put_json("matte", key, {"matte_ranges": []}, elapsed_s=0.0)
        return [], key, False
    try:
        if segmenter is not None:
            predictor, model_name = segmenter, "custom-segmenter"
        else:
            predictor, model_name = resolve_segmenter()
    except Exception as error:
        reason = f"model_unavailable:{type(error).__name__}"
        failed = [_failed_range(item["t0"], item["t1"], reason) for item in normalized]
        cache.put_json("matte", key, {"matte_ranges": failed}, elapsed_s=time.perf_counter() - started)
        return failed, key, False

    temp = Path(tempfile.mkdtemp(prefix="relativ_matte_"))
    results: list[dict[str, Any]] = []
    files: dict[str, Path] = {}
    try:
        with _gpu_slots:
            for index, item in enumerate(normalized):
                t0, t1 = item["t0"], item["t1"]
                segment = _single_face_segment(layout_segments, t0)
                if segment is None or t1 > float(segment.get("t1", 0.0)) + 1e-6:
                    results.append(_failed_range(t0, t1, "layout_not_single_face", model_name=model_name))
                    continue
                range_started = time.perf_counter()
                cap = cv2.VideoCapture(str(source_path))
                source_fps = cap.get(cv2.CAP_PROP_FPS) or fps
                start_frame = max(0, int(round((clip_start + t0) * source_fps)))
                cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
                frame_count = max(1, int(round((t1 - t0) * source_fps)))
                proxy_h = int(round(proxy_width * final_size[1] / final_size[0]))
                full_path = temp / f"cutout_{index}.webm"
                proxy_path = temp / f"cutout_{index}_proxy.webm"
                matte_path = temp / f"matte_{index}.mkv"
                full = _ffmpeg_rgba(full_path, final_size[0], final_size[1], source_fps)
                proxy = _ffmpeg_rgba(proxy_path, proxy_width, proxy_h, source_fps)
                matte = subprocess.Popen(
                    [shutil.which("ffmpeg") or "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{proxy_width}x{proxy_h}", "-r", f"{source_fps:.6f}", "-i", "-", "-an", "-c:v", "ffv1", "-threads", "1", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-map_metadata", "-1", str(matte_path)],
                    stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                )
                masks: list[np.ndarray] = []
                face_boxes: list[tuple[int, tuple[float, float, float, float]]] = []
                sample_indices = {0, frame_count // 2, max(0, frame_count - 1)}
                ema: np.ndarray | None = None
                try:
                    for frame_index in range(frame_count):
                        ok, frame = cap.read()
                        if not ok:
                            break
                        local_t = t0 + frame_index / source_fps
                        cropped = _final_crop(frame, segment, local_t, final_size)
                        low = cv2.resize(cropped, (proxy_width, proxy_h), interpolation=cv2.INTER_AREA)
                        if frame_index in sample_indices:
                            fb = _detect_face_norm(low)
                            if fb is not None:
                                face_boxes.append((len(masks), fb))
                        alpha = np.clip(predictor(cv2.cvtColor(low, cv2.COLOR_BGR2RGB)), 0.0, 1.0)
                        if ema is None:
                            ema = alpha
                        else:
                            # Smooth static jitter strongly, but follow real head/hand
                            # motion immediately so leading edges never go semi-transparent.
                            delta = np.abs(alpha - ema)
                            adapt = np.clip((delta - 0.12) / 0.25, 0.35, 0.96).astype(np.float32)
                            ema = ema * (1.0 - adapt) + alpha * adapt
                        masks.append(ema.copy())
                        high_alpha = cv2.resize(ema, final_size, interpolation=cv2.INTER_LINEAR)
                        high_alpha = np.clip((high_alpha - 0.12) / 0.68, 0.0, 1.0)
                        core = cv2.erode((high_alpha >= 0.96).astype(np.uint8), np.ones((5, 5), np.uint8))
                        high_alpha = cv2.GaussianBlur(high_alpha, (0, 0), 1.2)
                        high_alpha = np.where(core > 0, 1.0, high_alpha)
                        rgba = cv2.cvtColor(cropped, cv2.COLOR_BGR2RGBA)
                        rgba[:, :, 3] = np.uint8(np.clip(high_alpha * 255.0, 0, 255))
                        proxy_alpha = np.clip((ema - 0.12) / 0.68, 0.0, 1.0)
                        proxy_rgba = cv2.cvtColor(low, cv2.COLOR_BGR2RGBA)
                        proxy_rgba[:, :, 3] = np.uint8(np.clip(proxy_alpha * 255.0, 0, 255))
                        assert full.stdin and proxy.stdin and matte.stdin
                        full.stdin.write(rgba.tobytes())
                        proxy.stdin.write(proxy_rgba.tobytes())
                        matte.stdin.write(np.uint8(np.clip(ema * 255.0, 0, 255)).tobytes())
                finally:
                    cap.release()
                    for process in (full, proxy, matte):
                        if process.stdin:
                            process.stdin.close()
                        process.wait(timeout=120)
                metrics = _mask_metrics(masks, face_boxes)
                qc = _qc(metrics, len(masks), time.perf_counter() - range_started, model_name=model_name)
                if not qc["accepted"] or any(process.returncode != 0 for process in (full, proxy, matte)):
                    reason = qc["reason"] if not qc["accepted"] else "alpha_encode_failed"
                    results.append({"t0": t0, "t1": t1, "enabled": False, "qc": {**qc, "accepted": False, "reason": reason}})
                    continue
                names = {
                    "matte_path": f"matte_{index}.mkv",
                    "cutout_path": f"cutout_{index}.webm",
                    "proxy_path": f"cutout_{index}_proxy.webm",
                }
                files.update({name: temp / name for name in names.values()})
                range_doc: dict[str, Any] = {"t0": t0, "t1": t1, "enabled": True, "content_hash": key, "qc": qc, **names}
                if face_boxes:
                    range_doc["_face_box"] = list(face_boxes[len(face_boxes) // 2][1])
                results.append(range_doc)

        # Strip transient private keys before persisting into EditDocument-facing JSON,
        # while keeping face metadata in meta.extra for cache-hit placement.
        face_meta = {
            str(i): r.pop("_face_box")
            for i, r in enumerate(results)
            if "_face_box" in r
        }
        entry = cache.put(
            "matte",
            key,
            json_data={"matte_ranges": results, "face_boxes": face_meta},
            files=files,
            elapsed_s=time.perf_counter() - started,
            meta={"source_sha256": source_sha, "range": [clip_start, clip_start + max(item["t1"] for item in normalized)]},
        )
        for item in results:
            for field in ("matte_path", "cutout_path", "proxy_path"):
                if item.get(field):
                    item[field] = str(entry.root / item[field])
        return results, key, False
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def apply_occlusion_gate(
    hero_text: Sequence[Mapping[str, Any]],
    matte_ranges: Sequence[Mapping[str, Any]],
    *,
    max_occlusion: float = 0.40,
    configured_size: int = 360,
    cache: EditCache | None = None,
) -> list[dict[str, Any]]:
    """Anchor hero words to the face/matte, measure pixel occlusion, and fail closed."""
    out: list[dict[str, Any]] = []
    face_boxes_by_hash: dict[str, dict[str, Any]] = {}
    for raw in hero_text:
        hero = dict(raw)
        match_pair = next(
            (
                (idx, item)
                for idx, item in enumerate(matte_ranges)
                if abs(float(item["t0"]) - float(hero["t0"])) <= 1 / 30 + 1e-6 and item.get("enabled")
            ),
            None,
        )
        if match_pair is None:
            hero["enabled"] = False
            out.append(hero)
            continue

        range_idx, matching = match_pair
        matte_file = Path(str(matching.get("matte_path") or "")).expanduser()
        if matte_file.is_file():
            masks = _load_sampled_masks(matte_file, sample_count=3)
            chash = str(matching.get("content_hash") or "")
            face_box: tuple[float, float, float, float] | None = None
            if chash and cache is not None:
                if chash not in face_boxes_by_hash:
                    payload, ok = cache.get_json("matte", chash)
                    face_boxes_by_hash[chash] = (payload or {}).get("face_boxes") or {} if ok else {}
                fb = face_boxes_by_hash[chash].get(str(range_idx))
                if isinstance(fb, (list, tuple)) and len(fb) == 4:
                    face_box = tuple(float(v) for v in fb)  # type: ignore[assignment]
            if masks:
                if hero.get("occlusion") is not None and float(hero["occlusion"]) > max_occlusion:
                    hero["enabled"] = False
                else:
                    hero = _place_hero_with_occlusion(
                        hero, masks, face_box, max_occlusion=max_occlusion, configured_size=configured_size
                    )
                    out.append(hero)
                    continue

        if float(hero.get("occlusion", 0.0) or 0.0) > max_occlusion:
            hero["enabled"] = False
        out.append(hero)
    return out


__all__ = [
    "active_matte_model_name",
    "apply_occlusion_gate",
    "build_matte_ranges",
    "requested_matte_ranges",
    "resolve_segmenter",
    "select_hero_text",
]
