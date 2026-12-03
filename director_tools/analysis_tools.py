"""Analysis tools: inspect the source clip's beats, frames and audio.

These are the director's eyes and ears: everything an editing agent needs to
decide *where* cuts, hooks and impacts go, derived deterministically from the
source file itself (ffprobe + ffmpeg-decoded PCM + numpy).  No model calls, no
network, no product imports beyond :mod:`composer.media`.

Every tool returns a JSON-serialisable dict with an ``ok`` key and never raises
for expected failures (missing file, no audio stream, bad arguments).
"""

from __future__ import annotations

import hashlib
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from composer import media

# 50 ms analysis hop: fine enough for beat placement, cheap to decode.
_HOP_SECONDS = 0.05
_ANALYSIS_SR = 22050


# --------------------------------------------------------------------------- #
# inspect_source
# --------------------------------------------------------------------------- #


def inspect_source(video_path: str, *, include_sha256: bool = False) -> dict[str, Any]:
    """Probe a source file: duration, dimensions, fps, streams and codecs."""
    path = Path(str(video_path)).expanduser()
    if not path.is_file():
        return {"ok": False, "error": f"source file not found: {path}"}
    try:
        info = media.ffprobe(path)
    except media.MediaError as exc:
        return {"ok": False, "error": f"could not probe {path.name}: {exc}"}

    fmt = info.get("format") or {}
    video_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    audio_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    first_video = video_streams[0] if video_streams else {}
    first_audio = audio_streams[0] if audio_streams else {}
    try:
        duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    payload: dict[str, Any] = {
        "ok": True,
        "path": str(path.resolve()),
        "duration_s": round(duration, 3),
        "has_video": bool(video_streams),
        "has_audio": bool(audio_streams),
        "width": int(first_video.get("width") or 0),
        "height": int(first_video.get("height") or 0),
        "video_codec": str(first_video.get("codec_name") or ""),
        "audio_codec": str(first_audio.get("codec_name") or ""),
        "size_bytes": int(fmt.get("size") or path.stat().st_size),
    }
    fps_value = _stream_fps(first_video)
    if fps_value:
        payload["fps"] = round(fps_value, 3)
    if include_sha256:
        payload["sha256"] = _sha256(path)
    return payload


def _stream_fps(stream: dict[str, Any]) -> float:
    raw = str(stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "")
    numerator, _, denominator = raw.partition("/")
    try:
        denominator_value = float(denominator or 0)
        if denominator_value <= 0:
            return 0.0
        return float(numerator) / denominator_value
    except (TypeError, ValueError):
        return 0.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------- #
# PCM decoding + energy analysis (shared by find_beats / audio_overview)
# --------------------------------------------------------------------------- #


def _decode_mono_pcm(path: Path) -> np.ndarray:
    """Decode mono float32 PCM at the analysis rate; raises ``MediaError``.

    Direct subprocess call (not :func:`composer.media.run`, which decodes text
    and would corrupt binary PCM output).
    """
    ffmpeg = media._require("ffmpeg")
    try:
        proc = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(_ANALYSIS_SR),
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-",
            ],
            capture_output=True,
            timeout=300.0,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise media.MediaError(f"ffmpeg audio decode timed out for {path}") from exc
    except OSError as exc:
        raise media.MediaError(f"could not start ffmpeg: {exc}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-4:]
        raise media.MediaError(f"ffmpeg audio decode failed for {path}: {'; '.join(tail)}")
    raw = proc.stdout or b""
    if not raw:
        return np.zeros(0, dtype=np.float32)
    samples = np.frombuffer(raw, dtype=np.float32).astype(np.float64)
    return np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)


def _energy_curve(samples: np.ndarray) -> tuple[np.ndarray, float]:
    """RMS energy per hop, normalised to a 0..1 peak; returns (curve, hop_s)."""
    hop = max(1, int(_ANALYSIS_SR * _HOP_SECONDS))
    if samples.size == 0:
        return np.zeros(0, dtype=np.float64), hop / _ANALYSIS_SR
    usable = samples.size - (samples.size % hop)
    frames = samples[:usable].reshape(-1, hop)
    rms = np.sqrt(np.mean(np.square(frames), axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    if peak > 0:
        rms = rms / peak
    return rms, hop / _ANALYSIS_SR


# --------------------------------------------------------------------------- #
# find_beats
# --------------------------------------------------------------------------- #


def find_beats(
    path: str,
    *,
    max_beats: int = 24,
    min_gap_s: float = 0.25,
    threshold: float = 0.25,
    include_energy: bool = False,
    energy_bucket_s: float = 0.5,
) -> dict[str, Any]:
    """Detect musical/energy onsets in a video or audio file.

    Returns frame-accurate candidate beat times (seconds, clip-relative) with a
    0..1 strength, strongest-first selection under a minimum gap, sorted by
    time. Deterministic: identical input always yields identical beats.
    """
    file_path = Path(str(path)).expanduser()
    if not file_path.is_file():
        return {"ok": False, "error": f"file not found: {file_path}"}
    max_beats = max(1, min(200, int(max_beats)))
    min_gap_s = max(0.05, float(min_gap_s))
    threshold = min(1.0, max(0.0, float(threshold)))

    try:
        has_audio = media.has_audio(file_path)
    except media.MediaError as exc:
        return {"ok": False, "error": f"could not probe {file_path.name}: {exc}"}
    if not has_audio:
        return {
            "ok": True,
            "path": str(file_path.resolve()),
            "has_audio": False,
            "beats": [],
            "note": "source has no audio stream; place beats by transcript instead",
        }

    try:
        samples = _decode_mono_pcm(file_path)
    except media.MediaError as exc:
        return {"ok": False, "error": f"could not decode audio: {exc}"}

    energy, hop_s = _energy_curve(samples)
    if energy.size < 2:
        return {
            "ok": True,
            "path": str(file_path.resolve()),
            "has_audio": True,
            "beats": [],
            "note": "audio too short to analyse",
        }

    # Positive spectral-flux surrogate on the energy curve: a beat is a sharp
    # local rise. Strengths are normalised against the strongest rise.
    flux = np.maximum(energy[1:] - energy[:-1], 0.0)
    peak_flux = float(flux.max()) if flux.size else 0.0
    if peak_flux <= 0:
        return {
            "ok": True,
            "path": str(file_path.resolve()),
            "has_audio": True,
            "beats": [],
            "note": "flat audio; no onsets found",
        }
    flux = flux / peak_flux

    candidates: list[tuple[float, float]] = []
    for index in range(1, flux.size - 1):
        value = float(flux[index])
        if value < threshold:
            continue
        if value < flux[index - 1] or value < flux[index + 1]:
            continue
        candidates.append((round((index + 1) * hop_s, 3), round(value, 4)))

    # Strongest first, then enforce the minimum gap, then restore time order.
    candidates.sort(key=lambda item: (-item[1], item[0]))
    min_gap = min_gap_s
    kept: list[tuple[float, float]] = []
    for time_s, strength in candidates:
        if len(kept) >= max_beats:
            break
        if any(abs(time_s - other_t) < min_gap for other_t, _ in kept):
            continue
        kept.append((time_s, strength))
    kept.sort(key=lambda item: item[0])

    payload: dict[str, Any] = {
        "ok": True,
        "path": str(file_path.resolve()),
        "has_audio": True,
        "beats": [{"t": t, "strength": s} for t, s in kept],
    }
    if include_energy:
        payload["energy"] = _energy_buckets(energy, hop_s, energy_bucket_s)
    return payload


def _energy_buckets(
    energy: np.ndarray, hop_s: float, bucket_s: float
) -> list[dict[str, float]]:
    bucket_s = max(hop_s, float(bucket_s or 0.5))
    per_bucket = max(1, int(round(bucket_s / hop_s)))
    buckets: list[dict[str, float]] = []
    for start in range(0, energy.size, per_bucket):
        window = energy[start : start + per_bucket]
        if window.size == 0:
            continue
        t0 = start * hop_s
        t1 = min((start + window.size) * hop_s, t0 + bucket_s)
        buckets.append(
            {
                "t0": round(t0, 3),
                "t1": round(t1, 3),
                "level": round(float(window.mean()), 4),
            }
        )
    return buckets


# --------------------------------------------------------------------------- #
# audio_overview
# --------------------------------------------------------------------------- #


def audio_overview(path: str, *, bucket_s: float = 1.0) -> dict[str, Any]:
    """Summarise a file's audio: presence, integrated loudness and energy curve."""
    file_path = Path(str(path)).expanduser()
    if not file_path.is_file():
        return {"ok": False, "error": f"file not found: {file_path}"}
    try:
        has_audio = media.has_audio(file_path)
        duration = media.duration_s(file_path)
    except media.MediaError as exc:
        return {"ok": False, "error": f"could not probe {file_path.name}: {exc}"}

    payload: dict[str, Any] = {
        "ok": True,
        "path": str(file_path.resolve()),
        "has_audio": has_audio,
        "duration_s": round(duration, 3),
    }
    if not has_audio:
        payload["note"] = "no audio stream"
        return payload

    try:
        lufs = media.measure_lufs(file_path)
        payload["lufs"] = round(lufs, 2) if math.isfinite(lufs) else None
    except media.MediaError as exc:
        payload["lufs"] = None
        payload["warnings"] = [f"loudness measurement failed: {exc}"]

    try:
        samples = _decode_mono_pcm(file_path)
        energy, hop_s = _energy_curve(samples)
        payload["energy"] = _energy_buckets(energy, hop_s, bucket_s)
    except media.MediaError as exc:
        payload["warnings"] = payload.get("warnings", []) + [f"energy decode failed: {exc}"]
    return payload


# --------------------------------------------------------------------------- #
# extract_frame
# --------------------------------------------------------------------------- #


def extract_frame(
    video_path: str,
    t: float,
    *,
    out_path: str = "",
    width: int = 720,
) -> dict[str, Any]:
    """Extract a still frame at ``t`` seconds for the agent (or judge) to look at."""
    file_path = Path(str(video_path)).expanduser()
    if not file_path.is_file():
        return {"ok": False, "error": f"video file not found: {file_path}"}
    time_s = max(0.0, float(t))
    width = min(3840, max(64, int(width)))

    destination = Path(str(out_path)).expanduser() if out_path else _default_frame_path(file_path, time_s)
    try:
        saved = media.extract_frame(file_path, time_s, destination, width=width)
    except media.MediaError as exc:
        return {"ok": False, "error": f"frame extraction failed: {exc}"}
    return {
        "ok": True,
        "frame_path": str(saved.resolve()),
        "t": round(time_s, 3),
        "width": width,
    }


def _default_frame_path(source: Path, t: float) -> Path:
    import engine_config

    frames_dir = engine_config.settings().renders_dir / "director_frames"
    stamp = f"{t:.3f}".replace(".", "_")
    return frames_dir / f"{source.stem}_at_{stamp}s.jpg"
