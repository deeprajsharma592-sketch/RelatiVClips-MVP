"""Deterministic, pure-CV reference-format analyser for "Copy Video Format".

Measured ingredients
--------------------
``media``   ffprobe metadata + an ffmpeg rawvideo pipe (no model, no CPU kernels).
``shots``   colour-histogram + pixel-difference shot boundaries with a local
            activity threshold (hard cuts, jump cuts, fades).
``motion``  per-cell frame activity -> continuous-layer share and event rate.
``grade``   per-frame Lab/HSV measurements -> saturation, contrast, black/white
            level, warm/cool split and a named look.

The scan window is hard-capped at :data:`MAX_SCAN_S` seconds so a 10-minute
reference still costs the same as a 60-second one.  Nothing here imports ML
runtimes, requests, PIL or jsonschema: the module runs in the lightweight
``.venv_edit`` and in deployment with only ffmpeg/ffprobe + OpenCV + NumPy.

Adapted from the Apache-2.0 ``rea-video`` project's pure-OpenCV/FFmpeg modules
(``rea_video.media``, ``rea_video.shots``, ``rea_video.motion`` and
``rea_video.aspects.grade``).  See ``docs/oss-decisions.md`` for the licence
section and the exact list of adapted components.  The heavy rea-video
pipeline / visual / overlay / audio / speech modules are NOT imported.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

from schemas.format_blueprint import (
    FormatBlueprint,
    GradeTokens,
    PacingMetrics,
    StyleOverride,
)

MAX_SCAN_S = 60.0
THUMB_W = 128
MAX_ANALYSIS_FPS = 12.0
GRADE_SAMPLE_FPS = 2.0
MAX_GRADE_FRAMES = 60
CELL = 4
MOTION_DIFF = 10.0
CONT_SHARE = 0.70
MIN_SHOT_S = 0.35
CUT_THRESHOLD = 0.30
MAX_ZOOM_POINTS = 16
JUMP_MIN_CHANGED, JUMP_RATIO, JUMP_QUIET, JUMP_MIN_RETURN = 0.17, 2.5, 2, 0.7
FLAT_STD = 8.0

TRANSITION_KINDS = ("cut", "jump", "fade", "dissolve")


class MediaError(RuntimeError):
    """ffmpeg/ffprobe could not read the reference clip."""


# --------------------------------------------------------------------------- #
# media (adapted from rea_video.media)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class VideoInfo:
    path: str
    width: int
    height: int
    fps: float
    duration: float
    nb_frames: int
    vcodec: str
    has_audio: bool
    rotation: int


def _ratio(value: str | None) -> float:
    if not value or value in ("0/0", "N/A"):
        return 0.0
    if "/" in value:
        numerator, denominator = value.split("/", 1)
        try:
            return float(numerator) / float(denominator) if float(denominator) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(value)
    except ValueError:
        return 0.0


def probe_video(path: str | Path) -> VideoInfo:
    """Read stream metadata; raise :class:`MediaError` when there is no video stream."""
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    try:
        completed = subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8")
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", "") or str(error)
        raise MediaError(f"ffprobe failed: {detail.strip()[-300:]}") from error
    try:
        data = json.loads(completed.stdout or "{}")
    except ValueError as error:
        raise MediaError("ffprobe returned invalid JSON") from error

    streams = data.get("streams") or []
    videos = [s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    if not videos:
        raise MediaError(f"no video stream in {path}")
    video = videos[0]
    fmt = data.get("format") or {}
    duration = float(video.get("duration") or fmt.get("duration") or 0.0)
    nb_raw = int(video.get("nb_frames") or 0)
    avg = _ratio(video.get("avg_frame_rate"))
    real = _ratio(video.get("r_frame_rate"))
    fps = avg or (nb_raw / duration if nb_raw and duration > 0 else 0.0) or (real if 0 < real <= 120 else 30.0)

    rotation = 0
    for side_data in video.get("side_data_list") or []:
        if "rotation" in side_data:
            try:
                rotation = int(abs(float(side_data["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    if "rotate" in (video.get("tags") or {}):
        try:
            rotation = int(video["tags"]["rotate"]) % 360
        except (TypeError, ValueError):
            pass

    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if rotation in (90, 270):
        width, height = height, width
    if width <= 0 or height <= 0:
        raise MediaError(f"invalid video dimensions in {path}")
    if duration <= 0:
        duration = nb_raw / fps if nb_raw and fps > 0 else 0.0
    if duration <= 0:
        raise MediaError(f"invalid video duration in {path}")

    return VideoInfo(
        path=str(path),
        width=width,
        height=height,
        fps=fps,
        duration=duration,
        nb_frames=nb_raw or int(round(duration * fps)),
        vcodec=str(video.get("codec_name") or ""),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        rotation=rotation,
    )


def _scaled_size(info: VideoInfo, width: int) -> tuple[int, int]:
    width = min(width, info.width) if info.width else width
    width -= width % 2
    height = int(round(info.height * width / info.width)) if info.width else width
    height -= height % 2
    return max(2, width), max(2, height)


def _iter_frames(
    path: str | Path,
    info: VideoInfo,
    width: int,
    *,
    start: float = 0.0,
    duration: float | None = None,
    fps: float | None = None,
    gray: bool = False,
) -> Iterator[np.ndarray]:
    """Yield decoded frames from an ffmpeg rawvideo pipe at ``width``.

    ``fps`` resamples to a fixed rate (frame ``i`` is at ``start + i / fps``).
    Without it every decoded frame is passed through untouched.
    """
    out_w, out_h = _scaled_size(info, width)
    filters: list[str] = []
    if fps and fps > 0:
        if start > 0:
            filters.append("setpts=PTS-STARTPTS")
        filters.append(f"fps={fps:g}")
    filters.append(f"scale={out_w}:{out_h}:flags=area")

    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start > 0:
        cmd += ["-ss", f"{max(start - 0.5 / info.fps, 0.0) if info.fps > 0 else start:.4f}"]
    cmd += ["-i", str(path)]
    if duration is not None:
        cmd += ["-t", f"{max(duration, 0.01):.4f}"]
    pix_fmt = "gray" if gray else "bgr24"
    passthrough = [] if fps else ["-fps_mode", "passthrough"]
    cmd += ["-an", "-sn", "-vf", ",".join(filters), *passthrough, "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"]

    frame_bytes = out_w * out_h * (1 if gray else 3)
    # stderr to a temp file: an unread PIPE can fill on a damaged file and block ffmpeg.
    stderr = tempfile.TemporaryFile()
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr)
    except OSError as error:
        stderr.close()
        raise MediaError(f"ffmpeg not available: {error}") from error
    assert proc.stdout is not None
    count = 0
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            pixels = np.frombuffer(buf, dtype=np.uint8)
            count += 1
            yield pixels.reshape((out_h, out_w)) if gray else pixels.reshape((out_h, out_w, 3))
        if count == 0:
            proc.wait()
            stderr.seek(0)
            detail = stderr.read()[-2000:].decode(errors="ignore").strip()
            raise MediaError(f"ffmpeg decoded no frames: {detail[:300]}")
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
        stderr.close()


# --------------------------------------------------------------------------- #
# shot / pacing analysis (adapted from rea_video.shots)
# --------------------------------------------------------------------------- #


@dataclass
class _Track:
    fps: float
    hist_dist: np.ndarray
    pix_diff: np.ndarray
    changed: np.ndarray
    luma: np.ndarray
    duration: float
    motion_events_per_s: float
    cont_layer_share: float
    thumbs: list[np.ndarray]

    @property
    def n(self) -> int:
        return len(self.luma)


def _hist(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256])
    cv2.normalize(hist, hist, alpha=1.0, norm_type=cv2.NORM_L1)
    return hist.flatten().astype(np.float32)


def _local_median(values: np.ndarray, radius: int) -> np.ndarray:
    """Median of each value's neighbours (self excluded), as the rea-video shot rule uses."""
    out = np.empty_like(values)
    n = len(values)
    for i in range(n):
        lo, hi = max(0, i - radius), min(n, i + radius + 1)
        window = np.concatenate([values[lo:i], values[i + 1:hi]]) if hi - lo > 1 else values[lo:hi]
        out[i] = np.median(window) if len(window) else 0.0
    return out


def _build_track(path: str, info: VideoInfo, scan_s: float) -> _Track:
    hist_d: list[float] = []
    pix_d: list[float] = []
    changed: list[float] = []
    luma: list[float] = []
    thumbs: list[np.ndarray] = []
    active_frac: list[float] = []
    prev_hist = prev_gray = prev_bgr = None
    cell_active: np.ndarray | None = None
    cell_pairs = 0

    analysis_fps = min(info.fps or 30.0, MAX_ANALYSIS_FPS)
    for bgr in _iter_frames(path, info, THUMB_W, duration=scan_s, fps=analysis_fps):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        hist = _hist(bgr)
        if prev_hist is None:
            hist_d.append(0.0)
            pix_d.append(0.0)
            changed.append(0.0)
        else:
            difference = np.abs(gray - prev_gray)
            hist_d.append(float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)))
            pix_d.append(float(difference.mean() / 255.0))
            threshold = max(6.0, 0.35 * float(min(gray.std(), prev_gray.std())))
            # Flat cards (solid backgrounds, titles) are counted on colour, not luma:
            # two cards of equal luminance but different hue still are a cut.
            if gray.std() < 8.0 or prev_gray.std() < 8.0:
                colour_delta = np.abs(bgr.astype(np.float32) - prev_bgr).max(axis=2)
                changed.append(float((colour_delta > threshold).mean()))
            else:
                changed.append(float((difference > threshold).mean()))

            grid_h, grid_w = difference.shape[0] // CELL, difference.shape[1] // CELL
            if grid_h > 0 and grid_w > 0:
                cells = difference[: grid_h * CELL, : grid_w * CELL].reshape(grid_h, CELL, grid_w, CELL).mean(axis=(1, 3))
                active = cells > MOTION_DIFF
                if cell_active is None:
                    cell_active = np.zeros_like(active, dtype=np.int32)
                cell_active += active.astype(np.int32)
                cell_pairs += 1
                active_frac.append(float(active.mean()))

        luma.append(float(gray.mean()))
        thumbs.append(gray.astype(np.uint8))
        prev_hist, prev_gray, prev_bgr = hist, gray, bgr.astype(np.float32)

    if not luma:
        raise MediaError(f"no decodable frames in {path}")

    fps = analysis_fps if analysis_fps > 0 else 30.0
    cont_share = 0.0
    if cell_active is not None and cell_pairs > 0:
        cont_share = float((cell_active > CONT_SHARE * cell_pairs).mean())

    motion_events = _motion_events(active_frac, fps, scan_s)
    return _Track(
        fps=fps,
        hist_dist=np.asarray(hist_d, dtype=np.float32),
        pix_diff=np.asarray(pix_d, dtype=np.float32),
        changed=np.asarray(changed, dtype=np.float32),
        luma=np.asarray(luma, dtype=np.float32),
        duration=float(scan_s),
        motion_events_per_s=motion_events,
        cont_layer_share=cont_share,
        thumbs=thumbs,
    )


def _motion_events(active_frac: list[float], fps: float, scan_s: float) -> float:
    """Activity bursts per second: a burst is a run of frames changing at a high rate."""
    if len(active_frac) < 3 or scan_s <= 0:
        return 0.0
    series = np.asarray(active_frac, dtype=np.float32)
    baseline = _local_median(series, max(2, int(round(fps * 0.5))))
    bursts = series > np.maximum(0.01, 1.8 * baseline)
    gap = max(1, int(round(0.12 * fps)))
    events = 0
    last = -gap - 1
    for i, fired in enumerate(bursts):
        if fired and i - last > gap:
            events += 1
        if fired:
            last = i
    return round(events / scan_s, 3)


def _returns(thumbs: list[np.ndarray], i: int, span: int = 4) -> float:
    """How far the picture stays away after frame ``i``, relative to the jump into it.

    ~1 for a cut (the new shot never looks like the old one), well below 1 when
    a flash or strobe fades back.
    """
    n = len(thumbs)
    if i < 1 or i + 1 >= n:
        return 1.0
    current = thumbs[i].astype(np.float32)
    first = float(np.abs(current - thumbs[i - 1].astype(np.float32)).mean()) + 1e-6
    best = float("inf")
    for j in range(max(0, i - 3), i):
        before = thumbs[j].astype(np.float32)
        jump = float(np.abs(current - before).mean()) + 1e-6
        if jump < 0.2 * first:
            continue
        later = min(
            float(np.abs(thumbs[k].astype(np.float32) - before).mean())
            for k in range(i + 1, min(n, i + 1 + span))
        )
        best = min(best, later / jump)
    return best if best != float("inf") else 1.0


def _jump_cut(track: _Track, i: int) -> bool:
    """Same camera, subject position jumps (talking-head jump cut / punch-in)."""
    n = track.n
    if i < 4 or i + 4 > n:
        return False
    c, d = track.changed, track.pix_diff
    if c[i] < JUMP_MIN_CHANGED:
        return False
    side_c = max(float(np.median(c[max(0, i - 6):i])), float(np.median(c[i + 1:i + 7])))
    side_d = max(float(np.median(d[max(0, i - 6):i])), float(np.median(d[i + 1:i + 7])))
    if c[i] < JUMP_RATIO * (side_c + 0.02) or d[i] < 2.0 * (side_d + 0.004):
        return False
    near = np.concatenate([c[i - JUMP_QUIET:i], c[i + 1:i + 1 + JUMP_QUIET]])
    if float(near.max()) > 0.5 * float(c[i]):
        return False
    return _returns(track.thumbs, i) >= JUMP_MIN_RETURN


def _is_fade(track: _Track, i: int) -> bool:
    """A dip to black/white between two brighter sides, not a cut in dark footage."""
    radius = max(2, int(round(track.fps * 0.35)))
    left = track.luma[max(0, i - radius):max(0, i)]
    right = track.luma[i + 1:min(track.n, i + 1 + radius)]
    window = track.luma[max(0, i - radius):min(track.n, i + radius + 1)]
    if window.size == 0 or left.size == 0 or right.size == 0:
        return False
    side = min(float(np.median(left)), float(np.median(right)))
    dark = window.min() < max(6.0, side * 0.5) and window.min() < 20.0
    bright = window.max() > 240.0 and window.max() > side + 40.0
    return bool(dark or bright)


def _detect_boundaries(track: _Track) -> list[tuple[int, str]]:
    """Return ``(frame_index, kind)`` boundaries between shots."""
    n = track.n
    if n == 0:
        return []
    score = 0.6 * track.hist_dist + 0.4 * np.clip(track.pix_diff * 4.0, 0, 1)
    score[0] = 0.0
    radius = max(4, int(round(track.fps * 0.5)))
    base = _local_median(score, radius)
    changed_base = _local_median(track.changed, radius)

    boundaries: dict[int, float] = {}
    for i in range(1, n):
        strong = score[i] > CUT_THRESHOLD and score[i] > base[i] * 2.5 + 0.06 and track.changed[i] > 0.25
        relative = track.changed[i] > 0.45 and track.changed[i] > changed_base[i] * 3 + 0.2 and score[i] > base[i] * 4 + 0.03
        jump = _jump_cut(track, i)
        if strong or relative or jump:
            boundaries[i] = float(max(score[i], track.changed[i]))

    # Boundaries closer than the minimum shot length are one transition:
    # keep the strongest instead of the first.
    min_len = max(1, int(round(MIN_SHOT_S * track.fps)))
    kept: list[int] = []
    for i in sorted(boundaries):
        if not kept or i - kept[-1] >= min_len:
            kept.append(i)
        elif boundaries[i] > boundaries[kept[-1]]:
            kept[-1] = i
    if kept and n - kept[-1] < min_len:
        kept.pop()

    kinds: list[tuple[int, str]] = []
    for i in kept:
        if _is_fade(track, i):
            kinds.append((i, "fade"))
        elif _jump_cut(track, i):
            kinds.append((i, "jump"))
        else:
            kinds.append((i, "cut"))
    return kinds


# --------------------------------------------------------------------------- #
# grade (adapted from rea_video.aspects.grade)
# --------------------------------------------------------------------------- #


def _frame_grade(bgr: np.ndarray) -> dict[str, float]:
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    lightness = lab[..., 0] * (100.0 / 255.0)
    b_channel = lab[..., 2] - 128.0
    value, saturation, hue = hsv[..., 2], hsv[..., 1].astype(np.float32) / 255.0, hsv[..., 0]
    lit = value > 40
    lo, hi = np.percentile(lightness, 20), np.percentile(lightness, 80)
    # Grade tints near-neutral pixels; coloured objects would otherwise fake a teal-orange split.
    neutral = np.hypot(lab[..., 1] - 128.0, b_channel) < 20

    def tint(mask: np.ndarray) -> float:
        return float(b_channel[mask].mean()) if mask.sum() > 0.02 * mask.size else 0.0

    return {
        "sat": float(saturation[lit].mean()) if lit.any() else 0.0,
        "contrast": float(lightness.std() / 100.0),
        "black": float(np.percentile(lightness, 2)),
        "white": float(np.percentile(lightness, 98)),
        "shadow_b": tint((lightness <= lo) & (lightness > 3) & neutral),
        "highlight_b": tint((lightness >= hi) & neutral),
        "mean_b": float(b_channel.mean()),
        "mean_l": float(lightness.mean()),
        "bright_share": float((lightness > 80).mean()),
        "dark_share": float((lightness < 11).mean()),
    }


def _measure_grade(path: str, info: VideoInfo, scan_s: float) -> dict[str, float]:
    frames = list(
        _iter_frames(path, info, 256, duration=scan_s, fps=min(GRADE_SAMPLE_FPS, max(info.fps, 1.0)))
    )
    if not frames:
        raise MediaError(f"no frames sampled from {path}")
    if len(frames) > MAX_GRADE_FRAMES:
        picks = np.linspace(0, len(frames) - 1, MAX_GRADE_FRAMES).round().astype(int)
        frames = [frames[i] for i in picks]
    per_frame = [_frame_grade(frame) for frame in frames]
    keys = per_frame[0].keys()
    return {key: round(float(np.median([m[key] for m in per_frame])), 3) for key in keys}


def _grade_look(measured: dict[str, float]) -> tuple[str, str]:
    sat, contrast, black = measured["sat"], measured["contrast"], measured["black"]
    lifted = black > 12
    split = measured["shadow_b"] < -5 and measured["highlight_b"] > 8
    warm = measured["mean_b"] > 12
    if sat < 0.06:
        look = "black and white"
    elif split:
        look = "teal-orange cinematic (teal shadows, warm highlights)"
    elif lifted and measured["mean_l"] > 55 and sat < 0.3:
        look = "airy Japanese-style (bright, low saturation, lifted blacks)"
    elif lifted and warm:
        look = "vintage film (lifted blacks, warm)"
    elif measured["mean_l"] < 35 and sat < 0.3:
        look = "dark and desaturated (cinematic)"
    elif sat > 0.45 and contrast > 0.2:
        look = "vivid, high saturation"
    else:
        look = "natural (close to the original colours)"
    tone = "warm" if warm else "cool" if measured["mean_b"] < 2 else "neutral"
    return look, tone


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _grade_tokens(measured: dict[str, float]) -> GradeTokens:
    look, tone = _grade_look(measured)
    return GradeTokens(
        sat=round(measured["sat"], 3),
        contrast=round(measured["contrast"], 3),
        black=round(measured["black"], 3),
        white=round(measured["white"], 3),
        mean_l=round(measured["mean_l"], 3),
        mean_b=round(measured["mean_b"], 3),
        look=look,
        tone=tone,
        css_brightness=round(_clamp(1.0 + (measured["mean_l"] - 42.0) / 140.0, 0.88, 1.15), 3),
        css_contrast=round(_clamp(0.84 + measured["contrast"] * 0.9, 0.88, 1.25), 3),
        css_saturate=round(_clamp(0.78 + measured["sat"] * 0.9, 0.80, 1.32), 3),
    )


# --------------------------------------------------------------------------- #
# style mapping
# --------------------------------------------------------------------------- #

_PUNCH_SCALE = {"p1": 1.08, "p2": 1.04, "p3": 1.06}
_CAPTION_ANIM = {"p1": "pop", "p2": "swipe_up", "p3": "blur_scale"}


def _recommend_style(pacing: PacingMetrics, grade: GradeTokens) -> tuple[str, str]:
    """Deterministic cut / saturation / motion -> ``p1`` | ``p2`` | ``p3``.

    ``p1`` is the rapid, high-saturation edit; ``p3`` is the motion-led /
    low-desaturated / multi-beat format; everything steady (the common
    talking-head cadence) is ``p2``.
    """
    gradual = pacing.transition_mix.get("fade", 0) + pacing.transition_mix.get("dissolve", 0)
    if pacing.cuts_per_min >= 18 or grade.sat >= 0.45:
        triggers: list[str] = []
        if pacing.cuts_per_min >= 18:
            triggers.append(f"rapid cuts ({pacing.cuts_per_min:g}/min)")
        if grade.sat >= 0.45:
            triggers.append(f"high saturation ({grade.sat:g})")
        return "p1", f"{' and '.join(triggers)} match a fast, punchy edit"

    reasons: list[str] = []
    if pacing.cont_layer_share >= 0.30:
        reasons.append(f"dense continuous motion (layer {pacing.cont_layer_share:g})")
    if grade.sat < 0.18 and pacing.cuts_per_min >= 4:
        reasons.append(f"low saturation ({grade.sat:g})")
    if pacing.motion_events_per_s >= 1.5:
        reasons.append(f"{pacing.motion_events_per_s:g} motion events/s")
    if gradual >= 3 and pacing.cuts_per_min >= 12:
        reasons.append(f"{gradual} gradual transitions at {pacing.cuts_per_min:g} cuts/min")
    if reasons:
        return "p3", f"{'; '.join(reasons)} match a motion-led edit"

    return (
        "p2",
        f"steady cadence ({pacing.cuts_per_min:g} cuts/min, median shot "
        f"{pacing.median_shot_s:g}s) matches a clean captioned edit",
    )


def _zoom_points(boundaries: list[tuple[int, str]], track: _Track, style: str) -> list[float] | None:
    if style == "p2":
        return None
    points = sorted({round(i / track.fps, 2) for i, _ in boundaries if i > 0})
    return points[:MAX_ZOOM_POINTS] or None


# --------------------------------------------------------------------------- #
# public entry point
# --------------------------------------------------------------------------- #


def extract_format_blueprint(path: str | Path, max_scan_s: float = MAX_SCAN_S) -> FormatBlueprint:
    """Measure ``path`` and return a deterministic :class:`FormatBlueprint`.

    Only the first ``max_scan_s`` seconds are scanned.  Raises
    :class:`MediaError` when ffmpeg/ffprobe cannot read a video stream.
    """
    source = Path(path)
    if not source.is_file():
        raise MediaError(f"reference file not found: {source}")
    info = probe_video(source)
    scan_s = min(info.duration, max(1.0, float(max_scan_s)))

    track = _build_track(str(source), info, scan_s)
    boundaries = _detect_boundaries(track)
    measured = _measure_grade(str(source), info, scan_s)
    grade = _grade_tokens(measured)

    shot_count = len(boundaries) + 1
    cut_times = [0.0, *(i / track.fps for i, _ in boundaries), scan_s]
    shot_durations = [max(0.0, cut_times[i + 1] - cut_times[i]) for i in range(len(cut_times) - 1)]
    median_shot = float(np.median(shot_durations)) if shot_durations else scan_s
    cuts_per_min = round(len(boundaries) / scan_s * 60.0, 2) if scan_s > 0 else 0.0

    mix = {kind: 0 for kind in TRANSITION_KINDS}
    for _, kind in boundaries:
        mix[kind] = mix.get(kind, 0) + 1

    pacing = PacingMetrics(
        cuts_per_min=cuts_per_min,
        median_shot_s=round(median_shot, 2),
        shot_count=shot_count,
        transition_mix=mix,
        motion_events_per_s=track.motion_events_per_s,
        cont_layer_share=round(track.cont_layer_share, 3),
    )
    style, reason = _recommend_style(pacing, grade)
    overrides = StyleOverride(
        style=style,
        zoom_every_sec=_zoom_points(boundaries, track, style),
        punch_scale=_PUNCH_SCALE[style],
        caption_anim=_CAPTION_ANIM[style],
        grade=grade,
    )

    return FormatBlueprint(
        duration_s=round(scan_s, 3),
        width=info.width,
        height=info.height,
        fps=round(info.fps, 3),
        pacing=pacing,
        grade=grade,
        recommended_style=style,
        match_reason=reason,
        style_overrides=overrides,
    )


__all__ = [
    "MAX_SCAN_S",
    "MediaError",
    "VideoInfo",
    "extract_format_blueprint",
    "probe_video",
]
