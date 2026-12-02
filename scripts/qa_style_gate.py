#!/usr/bin/env python3
"""Offline QA + visual verification for a finished RelatiV clip.

The gate is deliberately local and dependency-light: stdlib, ``cv2`` and
``numpy`` only.  It answers the questions a render review actually asks:

* does the file decode, with real video/audio streams and sane metadata?
* is it 9:16 portrait rather than a letterboxed or square export?
* are there enough non-black, moving frames (no black render, no frozen one)?
* does every sampled frame decode, and can a reviewer see them on one sheet?
* when ``edit.json`` is available, do captions/hero words stay in time and in
  the platform safe zone?
* when a built ``index.html`` is available, does it pass the anti-slop DOM
  lint (``scripts/qa_dom_lint.mjs``)?

Frame labels are burned in with OpenCV (``cv2.putText``) because the local
ffmpeg build has no text filter.  No downloaded runtime assets are used.

Usage::

    .venv_edit/bin/python scripts/qa_style_gate.py clip.mp4 --out qa_out
    .venv_edit/bin/python scripts/qa_style_gate.py clip.mp4 --out qa_out \\
        --edit-json edit.json --html-dir build/

Exit codes: 0 PASS (warnings allowed), 1 FAIL, 2 bad usage.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np

SCHEMA = "relativ.qa_style_gate/1"
ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PCTS = (0.0, 0.18, 0.36, 0.54, 0.72, 0.90)
ANALYSIS_W, ANALYSIS_H = 96, 54
ALLOWED_STYLES = {"p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"}

# Motion heuristics, all on a 96x54 luma analysis frame (same scale as
# motionmaxxing/scripts/look.py, so numbers are comparable).
FLAT_STD, FLAT_RANGE = 1.5, 8.0
ACTIVE_DELTA = 0.35
BLACK_MEAN = 6.0
STATIC_DELTA = 0.35


class GateError(RuntimeError):
    """A problem that prevents the gate from producing useful evidence."""


# --------------------------------------------------------------------------- #
# Process helpers
# --------------------------------------------------------------------------- #


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GateError(f"missing executable: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise GateError(f"command timed out after {timeout}s: {cmd[0]}") from exc


def _rate(value: Any) -> float:
    """Parse ffprobe's ``num/den`` frame rates."""
    if not value:
        return 0.0
    text = str(value)
    if "/" in text:
        num, den = text.split("/", 1)
        try:
            return float(num) / float(den) if float(den) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError):
        return default


def probe_media(path: Path) -> dict[str, Any]:
    """Return a small, stable subset of ffprobe's JSON."""
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode:
        raise GateError(f"ffprobe cannot read {path}: {result.stderr.strip()[:400]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise GateError(f"ffprobe returned invalid JSON for {path}") from exc

    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise GateError(f"no video stream in {path}")

    fmt = payload.get("format") or {}
    duration = _number(fmt.get("duration") or video.get("duration"))
    fps = _rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    nframes = int(_number(video.get("nb_frames"))) or (
        int(round(duration * fps)) if duration > 0 and fps > 0 else 0
    )

    return {
        "path": str(path.resolve()),
        "format": fmt.get("format_name"),
        "size_bytes": int(_number(fmt.get("size"))),
        "duration_s": round(duration, 3),
        "fps": round(fps, 3),
        "frame_count": nframes,
        "video": {
            "codec": video.get("codec_name"),
            "profile": video.get("profile"),
            "pix_fmt": video.get("pix_fmt"),
            "width": width,
            "height": height,
            "display_aspect_ratio": video.get("display_aspect_ratio"),
            "bit_rate": int(_number(video.get("bit_rate"))),
        },
        "audio": (
            {
                "codec": audio.get("codec_name"),
                "sample_rate": int(_number(audio.get("sample_rate"))),
                "channels": int(_number(audio.get("channels"))),
                "bit_rate": int(_number(audio.get("bit_rate"))),
            }
            if audio
            else None
        ),
    }


def audio_levels(path: Path) -> dict[str, Any]:
    """Decode audio and read ffmpeg's volumedetect mean/max levels."""
    result = _run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ]
    )
    stderr = result.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", stderr)
    peak = re.search(r"max_volume:\s*(-?[\d.]+|-inf)\s*dB", stderr)
    if not mean and not peak:
        return {
            "ok": False,
            "error": (stderr.strip().splitlines() or ["volumedetect produced no levels"])[-1],
        }

    def _db(match: re.Match[str] | None) -> float | None:
        if not match:
            return None
        raw = match.group(1)
        return None if raw == "-inf" else float(raw)

    mean_db, peak_db = _db(mean), _db(peak)
    return {
        "ok": mean_db is not None and peak_db is not None,
        "mean_db": mean_db,
        "peak_db": peak_db,
    }


# --------------------------------------------------------------------------- #
# Frame decoding / contact sheet
# --------------------------------------------------------------------------- #


def _target_frames(probe: dict[str, Any], frames: int) -> list[int]:
    nframes = max(1, probe["frame_count"] or 1)
    count = max(1, min(frames, nframes))
    if count == len(SAMPLE_PCTS) == 6:
        pcts: Iterable[float] = SAMPLE_PCTS
    else:
        pcts = [(i + 0.5) / count for i in range(count)]
    return sorted({max(0, min(nframes - 1, int(round(p * nframes)))) for p in pcts})


def _frame_stats(gray: np.ndarray, prev: np.ndarray | None) -> dict[str, float]:
    arr = gray.astype(np.float32, copy=False)
    stats = {
        "mean": float(arr.mean()),
        "std": float(arr.std()),
        "range": float(arr.max() - arr.min()),
        "delta": 0.0 if prev is None else float(np.abs(arr - prev).mean()),
    }
    return stats


def _decode_cv2(path: Path, targets: set[int]) -> tuple[list[dict[str, Any]], list[np.ndarray | None]]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return [], []
    stats: list[dict[str, float]] = []
    samples: dict[int, np.ndarray] = {}
    prev: np.ndarray | None = None
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if index in targets and frame is not None:
                samples[index] = frame.copy()
            small = cv2.resize(frame, (ANALYSIS_W, ANALYSIS_H), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            stats.append(_frame_stats(gray, prev))
            prev = gray
            index += 1
    finally:
        cap.release()

    # A wrong nb_frames from ffprobe can leave target indexes unreached.
    if index and len(samples) < len(targets):
        cap = cv2.VideoCapture(str(path))
        try:
            for target in sorted(targets - set(samples)):
                cap.set(cv2.CAP_PROP_POS_FRAMES, target)
                ok, frame = cap.read()
                if ok and frame is not None:
                    samples[target] = frame
        finally:
            cap.release()

    ordered = [samples.get(target) for target in sorted(targets)]
    return stats, ordered


def _decode_ffmpeg(path: Path, targets: set[int], fps: float) -> tuple[list[dict[str, Any]], list[np.ndarray | None]]:
    """Fallback for codecs OpenCV cannot open: tiny raw frames + PNG stills."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-an",
            "-vf",
            f"scale={ANALYSIS_W}:{ANALYSIS_H}:flags=area,format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        timeout=180,
        check=False,
    )
    if result.returncode:
        raise GateError(f"ffmpeg could not decode frames from {path}")

    size = ANALYSIS_W * ANALYSIS_H
    raw = result.stdout
    stats: list[dict[str, float]] = []
    prev: np.ndarray | None = None
    for offset in range(0, len(raw) - size + 1, size):
        gray = np.frombuffer(raw[offset : offset + size], dtype=np.uint8).reshape(
            ANALYSIS_H, ANALYSIS_W
        )
        stats.append(_frame_stats(gray, prev))
        prev = gray

    samples: list[np.ndarray | None] = []
    for target in sorted(targets):
        ts = target / fps if fps else 0.0
        still = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "-",
            ],
            capture_output=True,
            timeout=60,
            check=False,
        )
        frame = cv2.imdecode(np.frombuffer(still.stdout, dtype=np.uint8), cv2.IMREAD_COLOR)
        samples.append(frame if frame is not None else None)
    return stats, samples


def summarize_health(stats: list[dict[str, float]], fps: float, duration: float) -> dict[str, Any]:
    if not stats:
        return {
            "frames_analysed": 0,
            "nonblack_ratio": 0.0,
            "active_ratio": 0.0,
            "static_ratio": 1.0,
            "delta_mean": 0.0,
            "delta_std": 0.0,
            "delta_var": 0.0,
            "longest_static_s": duration,
            "end_hold_s": duration,
            "longest_flat_s": duration,
            "flat_ratio": 1.0,
            "frozen": True,
        }

    means = [s["mean"] for s in stats]
    stds = [s["std"] for s in stats]
    ranges = [s["range"] for s in stats]
    diffs = [s["delta"] for s in stats[1:]]
    diff_arr = np.asarray(diffs, dtype=np.float32) if diffs else np.zeros(1, dtype=np.float32)
    safe_fps = fps if fps > 0 else 30.0
    nonblack = sum(1 for mean in means if mean >= BLACK_MEAN) / len(means)
    active = sum(1 for diff in diffs if diff >= ACTIVE_DELTA) / max(1, len(diffs))
    static = sum(1 for diff in diffs if diff < STATIC_DELTA) / max(1, len(diffs))
    flat = [
        std < FLAT_STD and value_range < FLAT_RANGE
        for std, value_range in zip(stds, ranges)
    ]
    flat_ratio = sum(flat) / len(flat)

    flat_run = best = 0
    for is_flat in flat:
        flat_run = flat_run + 1 if is_flat else 0
        best = max(best, flat_run)
    longest_flat = best

    static_run = best = 0
    for diff in diffs:
        static_run = static_run + 1 if diff < STATIC_DELTA else 0
        best = max(best, static_run)
    longest_static = best

    trailing = 0
    for diff in reversed(diffs):
        if diff >= STATIC_DELTA:
            break
        trailing += 1

    delta_mean = float(diff_arr.mean())
    delta_std = float(diff_arr.std())
    delta_var = float(diff_arr.var())
    frozen = (
        (static >= 0.92 and longest_static / safe_fps >= max(0.8, 0.6 * duration))
        or (duration >= 1.0 and delta_mean < 0.35 and delta_std < 0.02)
        or (nonblack >= 0.5 and active < 0.03 and duration >= 1.0)
    )

    return {
        "frames_analysed": len(stats),
        "nonblack_ratio": round(nonblack, 4),
        "active_ratio": round(active, 4),
        "static_ratio": round(static, 4),
        "delta_mean": round(delta_mean, 3),
        "delta_std": round(delta_std, 3),
        "delta_var": round(delta_var, 4),
        "delta_p95": round(float(np.percentile(diff_arr, 95)), 3),
        "longest_static_s": round(longest_static / safe_fps, 3),
        "end_hold_s": round(trailing / safe_fps, 3),
        "longest_flat_s": round(longest_flat / safe_fps, 3),
        "flat_ratio": round(flat_ratio, 4),
        "frozen": bool(frozen),
    }


def letterbox_metrics(frame: np.ndarray | None) -> dict[str, Any]:
    """Measure hard black bars at the top/bottom of the brightest sample."""
    if frame is None:
        return {"top_bar_pct": 0.0, "bottom_bar_pct": 0.0, "bars": False}
    height, width = frame.shape[:2]
    target_w = ANALYSIS_W
    target_h = max(2, int(round(target_w * height / max(1, width))))
    gray = cv2.cvtColor(
        cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_AREA),
        cv2.COLOR_BGR2GRAY,
    )
    row_means = gray.mean(axis=1)
    threshold = 8.0

    top = 0
    while top < len(row_means) and row_means[top] < threshold:
        top += 1
    bottom = 0
    while bottom < len(row_means) and row_means[len(row_means) - 1 - bottom] < threshold:
        bottom += 1
    middle = row_means[top : len(row_means) - bottom] if top + bottom < len(row_means) else []
    middle_mean = float(np.mean(middle)) if len(middle) else 0.0
    top_pct = top / len(row_means)
    bottom_pct = bottom / len(row_means)
    return {
        "top_bar_pct": round(top_pct, 4),
        "bottom_bar_pct": round(bottom_pct, 4),
        "middle_mean": round(middle_mean, 2),
        "bars": bool(middle_mean > 10.0 and (top_pct >= 0.06 or bottom_pct >= 0.06)),
        "hard_bars": bool(middle_mean > 10.0 and top_pct >= 0.16 and bottom_pct >= 0.16),
    }


def render_contact_sheet(
    samples: list[np.ndarray | None],
    timestamps: list[float],
    out_path: Path,
    header: str,
) -> Path | None:
    frames = [(ts, frame) for ts, frame in zip(timestamps, samples) if frame is not None]
    if not frames:
        return None

    first = frames[0][1]
    aspect = first.shape[0] / max(1, first.shape[1])
    cell_w = 300
    cell_h = int(round(cell_w * aspect))
    cell_h = max(180, min(560, cell_h))
    label_h = 30
    cols = min(3, len(frames))
    rows = int(math.ceil(len(frames) / cols))
    gutter, margin = 6, 18
    header_h = 58
    width = margin * 2 + cols * cell_w + (cols - 1) * gutter
    height = header_h + margin + rows * (cell_h + label_h) + (rows - 1) * gutter + margin
    sheet = np.full((height, width, 3), 18, dtype=np.uint8)

    cv2.putText(
        sheet,
        header,
        (margin, 37),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (245, 245, 245),
        1,
        cv2.LINE_AA,
    )

    for index, (ts, frame) in enumerate(frames):
        row, col = divmod(index, cols)
        x = margin + col * (cell_w + gutter)
        y = header_h + margin + row * (cell_h + label_h + gutter)
        tile = cv2.resize(frame, (cell_w, cell_h), interpolation=cv2.INTER_AREA)
        sheet[y : y + cell_h, x : x + cell_w] = tile
        label_bg = sheet[y + cell_h : y + cell_h + label_h, x : x + cell_w]
        label_bg[:] = (32, 32, 32)
        label = f"#{index + 1}  {ts:6.2f}s"
        cv2.putText(
            sheet,
            label,
            (x + 8, y + cell_h + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (230, 230, 230),
            1,
            cv2.LINE_AA,
        )
        cv2.rectangle(sheet, (x, y), (x + cell_w, y + cell_h), (70, 70, 70), 1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(out_path), sheet):
        raise GateError(f"could not write contact sheet: {out_path}")
    return out_path


# --------------------------------------------------------------------------- #
# edit.json timing + safe-zone checks
# --------------------------------------------------------------------------- #


def _position_for_style(style: str | None) -> dict[str, float]:
    defaults = {
        "safe_top_pct": 6.0,
        "safe_bottom_pct": 22.0,
        "safe_side_pct": 6.0,
        "y_center_pct": 62.0,
        "max_width_pct": 88.0,
    }
    if not style:
        return defaults
    path = ROOT / "templates" / style / "style.json"
    if not path.is_file():
        return defaults
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return defaults
    position = data.get("position") if isinstance(data, dict) else None
    if not isinstance(position, dict):
        return defaults
    return {key: _number(position.get(key), defaults[key]) for key in defaults}


def _interval(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, dict):
        return None
    t0 = _number(value.get("t0"), math.nan)
    t1 = _number(value.get("t1"), math.nan)
    if not math.isfinite(t0) or not math.isfinite(t1):
        return None
    return t0, t1


def check_edit_json(path: Path, duration: float, style_override: str | None = None) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    metrics: dict[str, Any] = {}

    def add(check_id: str, name: str, status: str, detail: str) -> None:
        checks.append({"id": check_id, "name": name, "status": status, "detail": detail})

    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        add("E0", "edit.json readable", "FAIL", f"cannot read {path}: {exc}")
        return {"path": str(path.resolve()), "checks": checks, "metrics": metrics}
    if not isinstance(data, dict):
        add("E0", "edit.json readable", "FAIL", "edit.json root must be an object")
        return {"path": str(path.resolve()), "checks": checks, "metrics": metrics}

    captions = data.get("captions") if isinstance(data.get("captions"), list) else []
    heroes = data.get("hero_text") if isinstance(data.get("hero_text"), list) else []
    doc_duration = _number(data.get("duration"), duration) or duration
    style_names = [
        str(value)
        for value in ([data.get("style")] + [c.get("style") for c in captions if isinstance(c, dict)])
        if isinstance(value, str) and value
    ]
    style = style_override or next((s for s in reversed(style_names) if s in ALLOWED_STYLES), None)
    if style is None and style_names:
        style = style_names[-1]
    metrics.update(
        {
            "style": style,
            "styles_seen": sorted(set(style_names)),
            "document_duration_s": round(doc_duration, 3),
            "caption_count": len(captions),
            "hero_count": len(heroes),
        }
    )

    # ---- caption intervals
    cap_intervals: list[tuple[float, float]] = []
    invalid_caps: list[int] = []
    out_of_bounds: list[int] = []
    word_warnings: list[str] = []
    for index, caption in enumerate(captions):
        interval = _interval(caption)
        if interval is None or interval[1] <= interval[0]:
            invalid_caps.append(index)
            continue
        t0, t1 = interval
        cap_intervals.append((t0, t1))
        if t0 < -0.01 or t1 > doc_duration + 0.10:
            out_of_bounds.append(index)
        words = caption.get("words") if isinstance(caption.get("words"), list) else []
        for word in words:
            word_interval = _interval(word)
            if word_interval is None:
                word_warnings.append(f"caption[{index}] has a word without t0/t1")
                continue
            w0, w1 = word_interval
            if w1 <= w0:
                word_warnings.append(f"caption[{index}] word {word.get('w')!r} has t1 <= t0")
            if w0 < t0 - 0.08 or w1 > t1 + 0.08:
                word_warnings.append(f"caption[{index}] word {word.get('w')!r} falls outside its group")

    if invalid_caps:
        add(
            "E1",
            "caption intervals valid",
            "FAIL",
            f"caption(s) {invalid_caps[:8]} need finite t0 < t1",
        )
    else:
        add("E1", "caption intervals valid", "PASS", f"{len(cap_intervals)} caption interval(s)")

    if out_of_bounds:
        add(
            "E2",
            "captions inside clip duration",
            "FAIL",
            f"caption(s) {out_of_bounds[:8]} exceed {doc_duration:.2f}s",
        )
    else:
        add("E2", "captions inside clip duration", "PASS", f"all captions end by {doc_duration:.2f}s")

    ordered = sorted(cap_intervals)
    overlaps = []
    for (a0, a1), (b0, b1) in zip(ordered, ordered[1:]):
        overlap = a1 - b0
        if overlap > 0.05:
            overlaps.append((round(a1, 3), round(b0, 3), round(overlap, 3)))
    metrics["caption_overlaps"] = overlaps[:12]
    if any(item[2] > 0.20 for item in overlaps):
        add("E3", "caption groups do not overlap", "FAIL", f"overlaps: {overlaps[:6]}")
    elif overlaps:
        add("E3", "caption groups do not overlap", "WARN", f"small overlaps: {overlaps[:6]}")
    else:
        add("E3", "caption groups do not overlap", "PASS", "no caption group overlaps")

    if word_warnings:
        add("E4", "word timings fit caption groups", "WARN", "; ".join(word_warnings[:6]))
    else:
        add("E4", "word timings fit caption groups", "PASS", "all word timings fit")
    metrics["word_warnings"] = word_warnings[:12]

    # ---- hero intervals + intentional caption/hero overlap
    hero_intervals: list[tuple[float, float]] = []
    invalid_heroes: list[int] = []
    for index, hero in enumerate(heroes):
        interval = _interval(hero)
        if interval is None or interval[1] <= interval[0] or not str(hero.get("word") or "").strip():
            invalid_heroes.append(index)
            continue
        hero_intervals.append(interval)
    if invalid_heroes:
        add("E5", "hero intervals valid", "FAIL", f"hero_text {invalid_heroes[:8]} malformed")
    else:
        add("E5", "hero intervals valid", "PASS", f"{len(hero_intervals)} hero interval(s)")

    overlaps_hero = 0.0
    for h0, h1 in hero_intervals:
        for c0, c1 in cap_intervals:
            overlaps_hero += max(0.0, min(h1, c1) - max(h0, c0))
    metrics["hero_caption_overlap_s"] = round(overlaps_hero, 3)
    if overlaps_hero > 0.05:
        add(
            "E6",
            "caption/hero timing overlap",
            "WARN",
            f"{overlaps_hero:.2f}s of hero and caption share the frame "
            f"(expected for text-behind; check it reads)",
        )
    else:
        add("E6", "caption/hero timing overlap", "PASS", "hero and captions do not overlap")

    # ---- safe zone (only when the style is one the product actually ships)
    if style in ALLOWED_STYLES:
        position = _position_for_style(style)
        top = position["safe_top_pct"]
        bottom = 100.0 - position["safe_bottom_pct"]
        side = position["safe_side_pct"]
        y_center = position["y_center_pct"]
        max_width = position["max_width_pct"]
        metrics.update(
            {
                "safe_zone_pct": {
                    "top": top,
                    "bottom": bottom,
                    "left": side,
                    "right": 100.0 - side,
                },
                "caption_y_center_pct": y_center,
                "caption_max_width_pct": max_width,
            }
        )
        problems = []
        if not (top <= y_center <= bottom):
            problems.append(f"caption y_center {y_center:.1f}% outside {top:.0f}-{bottom:.0f}%")
        if max_width > (100.0 - 2.0 * side) + 0.01:
            problems.append(f"caption max_width {max_width:.1f}% exceeds safe width")
        hero_problems = []
        for index, hero in enumerate(heroes):
            if not isinstance(hero, dict):
                continue
            x = _number(hero.get("x_pct"), 50.0)
            y = _number(hero.get("y_pct"), 35.0)
            width = _number(hero.get("width_pct"), 90.0)
            if not (1.0 <= x <= 99.0 and 1.0 <= y <= 99.0):
                hero_problems.append(f"hero[{index}] center ({x:.0f},{y:.0f})% off canvas")
            if x - width / 2.0 < 0.0 or x + width / 2.0 > 100.0:
                hero_problems.append(f"hero[{index}] width {width:.0f}% crosses the side edge")
        if problems or hero_problems:
            add(
                "E7",
                "caption/hero safe zone",
                "FAIL",
                "; ".join((problems + hero_problems)[:8]),
            )
        else:
            add(
                "E7",
                "caption/hero safe zone",
                "PASS",
                f"style {style}: captions centred at {y_center:.0f}% inside "
                f"{top:.0f}-{bottom:.0f}%, side margin {side:.0f}%",
            )
    else:
        add(
            "E7",
            "caption/hero safe zone",
            "WARN",
            f"style {style or 'unknown'} is outside the checked set; safe-zone review skipped",
        )

    return {"path": str(path.resolve()), "checks": checks, "metrics": metrics}


# --------------------------------------------------------------------------- #
# Built HTML anti-slop lint
# --------------------------------------------------------------------------- #


def _html_index(html_dir: Path) -> Path | None:
    candidate = html_dir if html_dir.is_file() else html_dir / "index.html"
    return candidate if candidate.is_file() else None


def check_dom_lint(html_dir: Path) -> dict[str, Any]:
    index = _html_index(html_dir)
    if index is None:
        return {
            "checks": [
                {
                    "id": "G5_dom",
                    "name": "DOM anti-slop lint",
                    "status": "WARN",
                    "detail": f"no index.html under {html_dir}",
                }
            ]
        }
    node = shutil.which("node")
    linter = ROOT / "scripts" / "qa_dom_lint.mjs"
    if not node or not linter.is_file():
        return {
            "checks": [
                {
                    "id": "G5_dom",
                    "name": "DOM anti-slop lint",
                    "status": "WARN",
                    "detail": "node or scripts/qa_dom_lint.mjs unavailable",
                }
            ],
            "index": str(index),
        }
    result = _run([node, str(linter), str(index), "--json"], timeout=90)
    payload: dict[str, Any] | None = None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = None
    if payload is None:
        return {
            "checks": [
                {
                    "id": "G5_dom",
                    "name": "DOM anti-slop lint",
                    "status": "WARN",
                    "detail": (result.stderr or result.stdout).strip()[:400] or "lint produced no JSON",
                }
            ],
            "index": str(index),
        }
    gate = str(payload.get("gate") or "FAIL").upper()
    failed = payload.get("failed") or []
    return {
        "index": str(index),
        "gate": gate,
        "failed": failed,
        "report": payload,
        "checks": [
            {
                "id": "G5_dom",
                "name": "DOM anti-slop lint",
                "status": "PASS" if gate == "PASS" else "FAIL",
                "detail": "GATE G5 PASS" if gate == "PASS" else f"GATE G5 FAIL ({', '.join(failed)})",
            }
        ],
    }


# --------------------------------------------------------------------------- #
# Main gate
# --------------------------------------------------------------------------- #


def run_gate(args: argparse.Namespace) -> dict[str, Any]:
    path = Path(args.mp4).expanduser()
    if not path.is_file():
        raise GateError(f"clip not found: {path}")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise GateError(f"{tool} not found on PATH")

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, str]] = []

    def add(check_id: str, name: str, status: str, detail: str) -> None:
        checks.append({"id": check_id, "name": name, "status": status, "detail": detail})

    probe = probe_media(path)
    duration = probe["duration_s"]
    fps = probe["fps"]
    width, height = probe["video"]["width"], probe["video"]["height"]

    # ---- stream integrity
    missing = []
    if not probe["video"]["codec"]:
        missing.append("video codec")
    if width <= 0 or height <= 0:
        missing.append("frame size")
    if fps <= 0:
        missing.append("fps")
    if duration <= 0:
        missing.append("duration")
    if probe["frame_count"] <= 1:
        missing.append("frame count")
    if missing:
        add("G0_stream", "stream integrity", "FAIL", f"missing/invalid: {', '.join(missing)}")
    else:
        add(
            "G0_stream",
            "stream integrity",
            "PASS",
            f"{probe['video']['codec']} {width}x{height} {fps:.2f}fps "
            f"{duration:.2f}s, {probe['frame_count']} frames",
        )

    # ---- audio
    levels = None
    if probe["audio"]:
        levels = audio_levels(path)
        if not levels.get("ok"):
            add("G0_audio", "audio level", "FAIL", f"cannot measure audio: {levels.get('error')}")
        else:
            mean_db, peak_db = levels.get("mean_db"), levels.get("peak_db")
            if peak_db is None or peak_db <= -60.0 or (mean_db is not None and mean_db <= -70.0):
                add(
                    "G0_audio",
                    "audio level",
                    "FAIL",
                    f"soundtrack is silent (mean {mean_db} dB, peak {peak_db} dB)",
                )
            else:
                add(
                    "G0_audio",
                    "audio level",
                    "PASS",
                    f"{probe['audio']['codec']} {probe['audio']['sample_rate']}Hz "
                    f"{probe['audio']['channels']}ch; mean {mean_db:.1f} dB, peak {peak_db:.1f} dB",
                )
    elif args.require_audio:
        add("G0_audio", "audio level", "FAIL", "no audio stream and --require-audio was set")
    else:
        add("G0_audio", "audio level", "PASS", "no audio stream (allowed)")

    # ---- decode pass
    targets = _target_frames(probe, args.frames)
    try:
        stats, samples = _decode_cv2(path, set(targets))
        if len(stats) < 2:
            stats, samples = _decode_ffmpeg(path, set(targets), fps)
    except GateError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface codec trouble as a gate failure
        raise GateError(f"frame decode failed: {exc}") from exc

    if len(stats) < 2:
        raise GateError(f"could not decode at least 2 frames from {path}")

    health = summarize_health(stats, fps, duration)
    sample_frames = [frame for frame in samples if frame is not None]
    timestamps = [target / fps if fps else 0.0 for target in targets]

    # ---- content / motion / blank gates
    if health["nonblack_ratio"] < 0.50 or max((s["mean"] for s in stats), default=0.0) < 8.0:
        add(
            "G0_content",
            "non-black frames",
            "FAIL",
            f"only {health['nonblack_ratio'] * 100:.0f}% of frames have picture; "
            f"max mean luma {max((s['mean'] for s in stats), default=0.0):.1f}",
        )
    else:
        add(
            "G0_content",
            "non-black frames",
            "PASS",
            f"{health['nonblack_ratio'] * 100:.0f}% of {health['frames_analysed']} frames have picture",
        )

    if health["frozen"]:
        add(
            "G0_motion",
            "motion / frozen render",
            "FAIL",
            f"frozen or stuck: delta mean {health['delta_mean']:.2f}, "
            f"std {health['delta_std']:.2f}, static {health['static_ratio'] * 100:.0f}%, "
            f"longest static {health['longest_static_s']:.2f}s",
        )
    else:
        add(
            "G0_motion",
            "motion / frozen render",
            "PASS",
            f"delta mean {health['delta_mean']:.2f} (std {health['delta_std']:.2f}), "
            f"active {health['active_ratio'] * 100:.0f}%, "
            f"longest static {health['longest_static_s']:.2f}s",
        )

    if health["longest_flat_s"] > 0.5 or health["flat_ratio"] > 0.25:
        add(
            "G0_blank",
            "no flat-field runs",
            "FAIL",
            f"flat frames {health['flat_ratio'] * 100:.0f}%, "
            f"longest flat run {health['longest_flat_s']:.2f}s",
        )
    else:
        add(
            "G0_blank",
            "no flat-field runs",
            "PASS",
            f"longest flat run {health['longest_flat_s']:.2f}s "
            f"({health['flat_ratio'] * 100:.0f}% of frames)",
        )

    if health["end_hold_s"] > 1.4:
        add(
            "G3_end_hold",
            "end hold / CTA share",
            "WARN",
            f"picture held for the final {health['end_hold_s']:.2f}s (> 1.4s): "
            "trim it or keep the exit moving",
        )
    else:
        add(
            "G3_end_hold",
            "end hold / CTA share",
            "PASS",
            f"end hold {health['end_hold_s']:.2f}s (<= 1.4s)",
        )

    # ---- aspect / letterbox
    aspect = width / height if height else 0.0
    aspect_delta = abs(aspect - 9.0 / 16.0) if aspect else 1.0
    if height <= width or aspect_delta > 0.06:
        add(
            "G1_aspect",
            "9:16 portrait aspect",
            "FAIL",
            f"{width}x{height} is {aspect:.3f}, expected 0.5625 (9:16)",
        )
    else:
        add(
            "G1_aspect",
            "9:16 portrait aspect",
            "PASS",
            f"{width}x{height} is {aspect:.3f} (9:16)",
        )

    brightest = max(sample_frames, key=lambda frame: float(frame.mean())) if sample_frames else None
    bars = letterbox_metrics(brightest)
    if bars["hard_bars"]:
        add(
            "G1_letterbox",
            "no hard letterbox bars",
            "FAIL",
            f"top {bars['top_bar_pct'] * 100:.0f}% / bottom "
            f"{bars['bottom_bar_pct'] * 100:.0f}% are black",
        )
    elif bars["bars"]:
        add(
            "G1_letterbox",
            "no hard letterbox bars",
            "WARN",
            f"possible bars: top {bars['top_bar_pct'] * 100:.0f}% / bottom "
            f"{bars['bottom_bar_pct'] * 100:.0f}% (dark design or padding?)",
        )
    else:
        add("G1_letterbox", "no hard letterbox bars", "PASS", "no hard top/bottom bars")

    # ---- sampled frames
    if len(sample_frames) < max(1, len(targets) - 1):
        add(
            "G2_samples",
            "sampled frames decode",
            "FAIL",
            f"only {len(sample_frames)} of {len(targets)} requested frames decoded",
        )
    else:
        add(
            "G2_samples",
            "sampled frames decode",
            "PASS",
            f"{len(sample_frames)} frames at " + ", ".join(f"{ts:.2f}s" for ts in timestamps),
        )

    # ---- optional edit.json
    edit_report = None
    if args.edit_json:
        edit_report = check_edit_json(Path(args.edit_json).expanduser(), duration, args.style)
        checks.extend(edit_report["checks"])
    else:
        add("E0", "edit.json checks", "PASS", "not provided (skipped)")

    # ---- optional built HTML
    dom_report = None
    if args.html_dir:
        dom_report = check_dom_lint(Path(args.html_dir).expanduser())
        checks.extend(dom_report["checks"])
    else:
        add("G5_dom", "DOM anti-slop lint", "PASS", "not provided (skipped)")

    passed = all(check["status"].upper() != "FAIL" for check in checks)
    counts = {
        status.lower(): sum(1 for check in checks if check["status"].upper() == status)
        for status in ("PASS", "WARN", "FAIL")
    }

    header = (
        f"{path.name}  {width}x{height}  {duration:.2f}s  "
        f"{fps:.0f}fps  {'PASS' if passed else 'FAIL'}"
    )
    sheet = render_contact_sheet(
        samples,
        timestamps,
        out_dir / "contact_sheet.png",
        header,
    )

    report: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tool": "scripts/qa_style_gate.py",
        "file": str(path.resolve()),
        "out_dir": str(out_dir.resolve()),
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
        "counts": counts,
        "probe": probe,
        "audio_levels": levels,
        "sampling": {
            "requested_frames": args.frames,
            "frame_indexes": targets,
            "timestamps_s": [round(ts, 3) for ts in timestamps],
            "contact_sheet": str(sheet.resolve()) if sheet else None,
        },
        "frame_health": health,
        "letterbox": bars,
        "edit_json": edit_report,
        "dom_lint": dom_report,
        "checks": checks,
    }
    return report


def _print_report(report: dict[str, Any]) -> None:
    probe = report["probe"]
    print(f"QA STYLE GATE  {report['file']}")
    print(
        f"  {probe['video']['codec']} {probe['video']['width']}x{probe['video']['height']} "
        f"{probe['fps']:.2f}fps  {probe['duration_s']:.2f}s  "
        f"{probe['frame_count']} frames"
    )
    if report["sampling"]["contact_sheet"]:
        print(f"  contact sheet  {report['sampling']['contact_sheet']}")
    print()
    for check in report["checks"]:
        print(f"  {check['status']:<4} {check['id']:<12} {check['name']:<32} {check['detail']}")
    print()
    counts = report["counts"]
    print(
        f"RESULT {report['status']}  "
        f"({counts['fail']} failed, {counts['warn']} warned, {counts['pass']} passed)"
    )
    print(f"report {Path(report['out_dir']) / 'qa_report.json'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline QA and visual verification for a finished clip.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("mp4", help="finished MP4 to inspect")
    parser.add_argument("--out", default="qa_out", help="directory for report + contact sheet")
    parser.add_argument("--edit-json", help="edit.json for caption/hero timing checks")
    parser.add_argument("--html-dir", help="built HyperFrames directory (or index.html) for DOM lint")
    parser.add_argument("--frames", type=int, default=6, help="contact-sheet samples (default 6)")
    parser.add_argument("--style", help="override the caption style used for safe-zone checks")
    parser.add_argument("--require-audio", action="store_true", help="fail when the clip has no audio")
    args = parser.parse_args(argv)

    if args.frames < 1 or args.frames > 24:
        parser.error("--frames must be between 1 and 24")
    if args.style and args.style not in ALLOWED_STYLES:
        parser.error(f"--style must be one of: {', '.join(sorted(ALLOWED_STYLES))}")

    out_dir = Path(args.out).expanduser()
    try:
        report = run_gate(args)
    except GateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        out_dir.mkdir(parents=True, exist_ok=True)
        failure = {
            "schema": SCHEMA,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "tool": "scripts/qa_style_gate.py",
            "file": str(Path(args.mp4).expanduser().resolve()),
            "out_dir": str(out_dir.resolve()),
            "passed": False,
            "status": "FAIL",
            "counts": {"pass": 0, "warn": 0, "fail": 1},
            "checks": [
                {
                    "id": "G0_stream",
                    "name": "clip readable",
                    "status": "FAIL",
                    "detail": str(exc),
                }
            ],
        }
        (out_dir / "qa_report.json").write_text(json.dumps(failure, indent=2) + "\n")
        return 1

    (out_dir / "qa_report.json").write_text(json.dumps(report, indent=2) + "\n")
    _print_report(report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
