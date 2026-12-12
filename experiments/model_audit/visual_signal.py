"""Cheap visual-activity signal for selection ablations.

Decodes the source video at 2 fps, 160x90 grayscale, and derives per-5 s
motion (mean absolute frame difference) and hard-cut counts. This is a
selection-time proxy for "video" input: it measures shot activity and cuts
without running the full framing pipeline.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FRAME_W = 160
FRAME_H = 90
FRAME_BYTES = FRAME_W * FRAME_H

# A frame-difference above this (0-1 scale) counts as a hard cut.
CUT_THRESHOLD = 0.10


@dataclass
class VisualActivity:
    series: list[tuple[float, float, float]] = field(default_factory=list)
    cues: list[list[float]] = field(default_factory=list)


def find_source_video(video_id: str, base_dir: str | Path = "temp/model_audit") -> Path | None:
    """Return the newest cached source MP4 for a video id, if one exists."""
    base = Path(base_dir)
    if not base.exists():
        return None
    matches = sorted(
        base.glob(f"*/cache/ytagent_sources/{video_id}.mp4"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def compute_visual_activity(
    video_path: str | Path,
    *,
    bucket_s: float = 5.0,
    fps: float = 2.0,
) -> VisualActivity:
    """Return per-bucket motion/cut series and compact cue rows.

    Uses an ffmpeg rawvideo pipe so memory stays bounded on long sources.
    """
    cmd = [
        "ffmpeg", "-v", "error", "-nostdin",
        "-i", str(video_path),
        "-vf", f"fps={fps},scale={FRAME_W}:{FRAME_H},format=gray",
        "-f", "rawvideo", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    buckets: dict[int, list[float]] = {}
    diffs: list[tuple[float, float]] = []
    prev: np.ndarray | None = None
    frame_idx = 0
    try:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(FRAME_BYTES)
            if len(buf) < FRAME_BYTES:
                break
            frame = np.frombuffer(buf, dtype=np.uint8)
            if prev is None or len(prev) != len(frame):
                prev = frame
                frame_idx += 1
                continue
            diff = float(np.mean(np.abs(frame.astype(np.int16) - prev.astype(np.int16)))) / 255.0
            t = frame_idx / fps
            buckets.setdefault(int(t // bucket_s), []).append(diff)
            diffs.append((t, diff))
            prev = frame
            frame_idx += 1
    finally:
        try:
            proc.stdout and proc.stdout.close()
        finally:
            proc.wait(timeout=30)

    # Cuts are rare, high-magnitude frame changes relative to this source.
    cut_threshold = CUT_THRESHOLD
    if diffs:
        cut_threshold = max(CUT_THRESHOLD, float(np.percentile([d for _, d in diffs], 99.0)))
    cut_buckets: dict[int, int] = {}
    for t, diff in diffs:
        if diff >= cut_threshold:
            b = int(t // bucket_s)
            cut_buckets[b] = cut_buckets.get(b, 0) + 1

    n_buckets = (max(buckets) + 1) if buckets else 0
    series: list[tuple[float, float, float]] = []
    cues: list[list[float]] = []
    for b in range(n_buckets):
        vals = buckets.get(b) or [0.0]
        motion = round(float(np.mean(vals)), 4)
        cuts = int(cut_buckets.get(b, 0))
        start = b * bucket_s
        end = start + bucket_s
        series.append((start, end, motion))
        cues.append([round(start, 1), round(end, 1), motion, cuts])
    return VisualActivity(series=series, cues=cues)


def cues_in_window(cues: list[list[float]], start: float, end: float) -> list[list[float]]:
    return [c for c in cues if float(c[1]) > start and float(c[0]) < end]
