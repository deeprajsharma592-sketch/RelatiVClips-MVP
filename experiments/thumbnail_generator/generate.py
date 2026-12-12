#!/usr/bin/env python3
"""RelatiV thumbnail generator — working prototype.

Input: a vertical clip (or source video), a short hook, and an optional frame
timestamp. Output: a 1080x1920 cover in the bold cutout style.

This is deliberately standalone: it uses the same Pillow/OpenCV/MediaPipe stack
already present in the backend image, so it can later become a pipeline stage
without new infrastructure.

Usage:
  ./venv/bin/python experiments/thumbnail_generator/generate.py \
    --video source.mp4 \
    --out outputs/thumbnails/cover.jpg \
    --title "He Left Medicine to Become a Streamer" \
    --thumb-text "WHY THROW|IT *AWAY*?" \
    --timestamp 880 --focus left

`*word*` is rendered in the accent colour. `|` forces a line break. The title
is the user-facing title and is deliberately NOT drawn on the cover; the
thumbnail gets its own compact, complementary text.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT_DIR = ROOT / "backend" / "assets" / "fonts"
FACE_MODEL = ROOT / "framing" / "models" / "face_detection_yunet_2023mar.onnx"

W, H = 1080, 1920
SAFE_X = 64
TEXT_MAX_W = W - 2 * SAFE_X


def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"font not found: {path}")
    return ImageFont.truetype(str(path), size=size)


def _cover(img: Image.Image, width: int, height: int) -> Image.Image:
    scale = max(width / img.width, height / img.height)
    resized = img.resize(
        (max(1, int(img.width * scale)), max(1, int(img.height * scale))),
        Image.LANCZOS,
    )
    x = (resized.width - width) // 2
    y = (resized.height - height) // 2
    return resized.crop((x, y, x + width, y + height))


def _faces(frame: np.ndarray) -> list[tuple[float, float, float, float]]:
    if not FACE_MODEL.is_file():
        return []
    h, w = frame.shape[:2]
    sw = 480
    sh = max(1, int(sw * h / w))
    small = cv2.resize(frame, (sw, sh))
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (sw, sh), 0.6, 0.3, 5000)
    _, faces = detector.detect(small)
    if faces is None:
        return []
    return [(float(f[0]), float(f[1]), float(f[2]), float(f[3])) for f in faces]


def _focus_crop(frame: np.ndarray, focus: str) -> np.ndarray:
    """Crop a landscape frame to a 9:16 region around one face.

    Portrait frames and ``focus=none`` pass through untouched.
    """
    h, w = frame.shape[:2]
    if focus == "none" or h >= w:
        return frame
    faces = _faces(frame)
    if not faces:
        # Centre crop as a safe fallback.
        crop_w = min(w, int(h * 9 / 16))
        x0 = max(0, (w - crop_w) // 2)
        return frame[:, x0 : x0 + crop_w]

    if focus == "left":
        box = min(faces, key=lambda f: f[0])
    elif focus == "right":
        box = max(faces, key=lambda f: f[0] + f[2])
    else:
        box = max(faces, key=lambda f: f[2] * f[3])

    crop_w = min(w, max(int(h * 9 / 16), int(box[2] * 2.4)))
    crop_h = min(h, int(crop_w * 16 / 9))
    cx = box[0] + box[2] / 2
    x0 = int(cx - crop_w / 2)
    x0 = max(0, min(w - crop_w, x0))
    y0 = max(0, min(h - crop_h, int(box[1] - crop_h * 0.12)))
    return frame[y0 : y0 + crop_h, x0 : x0 + crop_w]


def _read_frame(
    video: Path, timestamp: float | None, focus: str = "auto"
) -> tuple[np.ndarray, float]:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open video: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total / fps if total else 0.0

    if timestamp is not None:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, timestamp) * 1000.0)
        ok, frame = cap.read()
        cap.release()
        if not ok:
            raise RuntimeError(f"cannot read timestamp {timestamp}s")
        return _focus_crop(frame, focus), float(timestamp)

    # Sample across the clip, biased away from the first/last half-second.
    n = 24
    end = max(0.6, duration - 0.4) if duration else 1.0
    times = np.linspace(0.4, end, n)
    frames: list[tuple[float, np.ndarray]] = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
        ok, frame = cap.read()
        if ok:
            frames.append((float(t), frame))
    cap.release()
    if not frames:
        raise RuntimeError("no frames decoded")

    frame, used_t = _pick_best_frame(frames)
    return _focus_crop(frame, focus), used_t


def _pick_best_frame(frames: list[tuple[float, np.ndarray]]) -> tuple[np.ndarray, float]:
    detector = None
    if FACE_MODEL.is_file():
        detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (320, 320), 0.6, 0.3, 5000)

    best: tuple[float, float, np.ndarray] | None = None
    for t, frame in frames:
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(gray.mean())
        face_area = 0.0
        face_y = 0.5
        if detector is not None:
            sw = 320
            sh = max(1, int(sw * h / w))
            small = cv2.resize(frame, (sw, sh))
            detector.setInputSize((sw, sh))
            _, faces = detector.detect(small)
            if faces is not None:
                for f in faces:
                    x, y, fw, fh = [float(v) for v in f[:4]]
                    area = (fw * fh) / float(sw * sh)
                    if area > face_area:
                        face_area = area
                        face_y = (y + fh / 2) / sh

        # Prefer a large, sharp face in the upper-middle of the frame.
        face_score = math.sqrt(face_area) * 3.0
        center_bonus = 0.25 if 0.12 < face_y < 0.62 else 0.0
        bright_penalty = 0.35 if brightness < 35 or brightness > 225 else 0.0
        score = face_score + min(sharpness / 400.0, 1.0) * 0.8 + center_bonus - bright_penalty
        if best is None or score > best[0]:
            best = (score, t, frame)

    assert best is not None
    return best[2], best[1]


def _person_mask(frame: np.ndarray) -> np.ndarray | None:
    """Soft person mask via MediaPipe selfie segmentation; None on failure."""
    try:
        import mediapipe as mp

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        with mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1) as seg:
            result = seg.process(rgb)
        if result.segmentation_mask is None:
            return None
        mask = (result.segmentation_mask > 0.35).astype(np.uint8) * 255
        kernel = np.ones((13, 13), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.GaussianBlur(mask, (0, 0), 7)
        return mask
    except Exception as exc:  # pragma: no cover - environment fallback
        print(f"[thumb] segmentation unavailable: {exc}", file=sys.stderr)
        return None


def _gradient_overlay(width: int, height: int) -> Image.Image:
    """Top/bottom darkening so text stays readable over any frame."""
    grad = Image.new("L", (1, height), 0)
    px = grad.load()
    for y in range(height):
        top = max(0.0, 1.0 - y / (height * 0.46))
        bottom = max(0.0, (y - height * 0.58) / (height * 0.42))
        px[0, y] = int(min(1.0, top * 0.92 + bottom * 0.72) * 190)
    grad = grad.resize((width, height))
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    black = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    layer.putalpha(grad)
    return Image.composite(black, layer, grad)


def _parse_lines(title: str) -> list[list[tuple[str, bool]]]:
    """Split on | and *accent* markers into [(text, is_accent), ...]."""
    lines = []
    for raw_line in title.split("|"):
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        parts = re.split(r"(\*[^*]+\*)", raw_line)
        segments = []
        for part in parts:
            if not part:
                continue
            accent = part.startswith("*") and part.endswith("*") and len(part) > 2
            text = part.strip("*").strip()
            if text:
                segments.append((text, accent))
        if segments:
            lines.append(segments)
    return lines


def _fit_text(
    draw: ImageDraw.ImageDraw,
    title: str,
    max_width: int,
    max_height: int,
) -> tuple[list[list[tuple[str, bool]]], ImageFont.FreeTypeFont, int]:
    lines = _parse_lines(title)
    for size in range(210, 64, -6):
        font = _load_font("Anton-Regular.ttf", size)
        # Hard line breaks first; if a line is too wide, wrap by words.
        wrapped: list[list[tuple[str, bool]]] = []
        for line in lines:
            current: list[tuple[str, bool]] = []
            for text, accent in line:
                words = text.split()
                for word in words:
                    candidate = (current + [(word, accent)]) if current else [(word, accent)]
                    trial = " ".join(t for t, _ in candidate)
                    if draw.textlength(trial, font=font) <= max_width or not current:
                        current = candidate
                    else:
                        wrapped.append(current)
                        current = [(word, accent)]
            if current:
                wrapped.append(current)
        line_h = int(size * 1.02)
        total_h = line_h * len(wrapped)
        widest = max(
            (draw.textlength(" ".join(t for t, _ in line), font=font) for line in wrapped),
            default=0,
        )
        if widest <= max_width and total_h <= max_height:
            return wrapped, font, line_h
    font = _load_font("Anton-Regular.ttf", 64)
    return lines, font, int(64 * 1.02)


def _draw_text_block(
    img: Image.Image,
    title: str,
    accent: tuple[int, int, int],
    place: str,
) -> None:
    draw = ImageDraw.Draw(img)
    lines, font, line_h = _fit_text(draw, title, TEXT_MAX_W, int(H * 0.32))
    total_h = line_h * len(lines)
    y = 96 if place == "top" else H - total_h - 150

    # Soft shadow layer.
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    for i, line in enumerate(lines):
        text = " ".join(t for t, _ in line)
        sdraw.text((SAFE_X + 3, y + i * line_h + 10), text, font=font, fill=(0, 0, 0, 210))
    shadow = shadow.filter(ImageFilter.GaussianBlur(10))
    img.alpha_composite(shadow)

    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        x = SAFE_X
        for text, is_accent in line:
            fill = accent if is_accent else (255, 255, 255)
            draw.text(
                (x, y + i * line_h),
                text,
                font=font,
                fill=fill,
                stroke_width=max(6, font.size // 13),
                stroke_fill=(0, 0, 0),
            )
            x += int(draw.textlength(text + " ", font=font))
        # Keep the baseline tidy; no extra spacing beyond line_h.


def _face_center_y(frame: np.ndarray) -> float:
    if not FACE_MODEL.is_file():
        return 0.5
    h, w = frame.shape[:2]
    sw = 320
    sh = max(1, int(sw * h / w))
    small = cv2.resize(frame, (sw, sh))
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (sw, sh), 0.6, 0.3, 5000)
    _, faces = detector.detect(small)
    if faces is None or len(faces) == 0:
        return 0.5
    best = max(faces, key=lambda f: float(f[2]) * float(f[3]))
    return float((best[1] + best[3] / 2) / sh)


def _compose(frame: np.ndarray, title: str, accent: tuple[int, int, int]) -> Image.Image:
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    base = Image.fromarray(rgb).convert("RGB")

    background = _cover(base, W, H)
    background = background.filter(ImageFilter.GaussianBlur(26))
    background = ImageEnhance.Brightness(background).enhance(0.52)
    background = ImageEnhance.Color(background).enhance(1.18)
    canvas = background.convert("RGBA")
    canvas.alpha_composite(_gradient_overlay(W, H))

    mask = _person_mask(frame)
    if mask is not None:
        # Foreground cutout, scaled to leave room for the background.
        fg = base.copy()
        fg_scale = min(2.2, (W * 0.92) / fg.width)
        fg = fg.resize((int(fg.width * fg_scale), int(fg.height * fg_scale)), Image.LANCZOS)
        fg_mask = Image.fromarray(mask).resize(fg.size, Image.LANCZOS)
        # Let the subject sit slightly below centre.
        x = (W - fg.width) // 2
        y = H - fg.height + int(H * 0.035)
        y = max(0, min(H - fg.height, y))

        # Drop shadow behind the cutout.
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        silhouette = Image.new("RGBA", fg.size, (0, 0, 0, 255))
        shadow.paste(silhouette, (x, y + 18), fg_mask)
        shadow = shadow.filter(ImageFilter.GaussianBlur(22))
        shadow.putalpha(shadow.getchannel("A").point(lambda a: int(a * 0.55)))
        canvas.alpha_composite(shadow)

        fg_rgba = fg.convert("RGBA")
        fg_rgba.putalpha(fg_mask)
        canvas.alpha_composite(fg_rgba, (x, y))
    else:
        # Fallback: full-frame foreground over the blurred background.
        fg = _cover(base, int(W * 0.92), int(H * 0.92))
        x = (W - fg.width) // 2
        y = H - fg.height
        canvas.alpha_composite(fg.convert("RGBA"), (x, y))

    # Re-apply the gradient above the subject so the title always reads.
    canvas.alpha_composite(_gradient_overlay(W, H))
    place = "bottom" if _face_center_y(frame) < 0.42 else "top"
    _draw_text_block(canvas, title, accent, place)
    return canvas.convert("RGB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="", help="User-facing title (not drawn on the image).")
    ap.add_argument(
        "--thumb-text",
        default="",
        help="Compact all-caps text drawn on the cover; 2-4 words.",
    )
    ap.add_argument("--accent", default="#FFD400")
    ap.add_argument("--timestamp", type=float, default=None)
    ap.add_argument(
        "--focus",
        choices=["auto", "left", "right", "none"],
        default="auto",
        help="For landscape sources, crop a 9:16 region around this face.",
    )
    ap.add_argument("--strict", action="store_true", help="Fail if the title/thumbnail pair breaks the copy contract.")
    args = ap.parse_args()

    drawn_text = (args.thumb_text or args.title).strip()
    if not drawn_text:
        ap.error("pass --thumb-text (and optionally --title)")

    if args.title and args.thumb_text:
        try:
            from .copy_contract import validate_copy
        except ImportError:
            from copy_contract import validate_copy  # type: ignore
        check = validate_copy(args.title, args.thumb_text)
        if not check.ok:
            message = "copy contract: " + "; ".join(check.issues)
            if args.strict:
                print(f"[thumb] FAIL {message}", file=sys.stderr)
                return 2
            print(f"[thumb] WARN {message}", file=sys.stderr)

    video = Path(args.video)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    accent_hex = args.accent.lstrip("#")
    accent = tuple(int(accent_hex[i : i + 2], 16) for i in (0, 2, 4))
    frame, used_t = _read_frame(video, args.timestamp, args.focus)
    cover = _compose(frame, drawn_text, accent)
    cover.save(out, quality=93, optimize=True)
    print(
        f"[thumb] wrote {out} frame={used_t:.2f}s size={cover.size} "
        f"title={args.title!r} thumb_text={drawn_text!r}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
