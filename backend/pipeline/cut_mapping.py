"""Deterministic cut mapping for RelatiV Edit.

Maps source-timeline timestamps (in integer or fractional milliseconds) through
retained ``keep_ms`` intervals and rounds *once* to output frame indexes using
exact ``Fraction`` arithmetic, preventing drift across fractional frame rates
(such as 30000/1001) and deleted middle phrases.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Mapping, Sequence


def parse_fps(fps: int | float | Sequence[int]) -> Fraction:
    """Normalise an integer, float, or ``[num, den]`` frame rate into a Fraction."""
    if isinstance(fps, Sequence) and not isinstance(fps, (str, bytes)):
        if len(fps) != 2:
            raise ValueError("fps pair must have length 2")
        num, den = int(fps[0]), int(fps[1])
        if num <= 0 or den <= 0:
            raise ValueError("fps numerator and denominator must be positive")
        frac = Fraction(num, den)
    elif isinstance(fps, (int, float)) and not isinstance(fps, bool):
        if fps <= 0:
            raise ValueError("fps must be positive")
        frac = Fraction(str(fps))
    else:
        raise ValueError(f"unsupported fps value: {fps!r}")
    if frac > 120:
        raise ValueError(f"fps must be <= 120 (got {float(frac):g})")
    return frac


def normalize_keep_intervals_ms(
    keep_ms: Sequence[Sequence[int | float]],
) -> list[tuple[Fraction, Fraction]]:
    """Validate and normalise half-open ``[start_ms, end_ms)`` retained intervals."""
    intervals: list[tuple[Fraction, Fraction]] = []
    prev_end = Fraction(0)
    for idx, span in enumerate(keep_ms):
        if not isinstance(span, Sequence) or isinstance(span, (str, bytes)) or len(span) != 2:
            raise ValueError(f"keep_ms[{idx}] must be a [start_ms, end_ms] pair")
        start = Fraction(str(span[0]))
        end = Fraction(str(span[1]))
        if start < 0 or end <= start:
            raise ValueError(f"keep_ms[{idx}] must satisfy 0 <= start < end")
        if idx > 0 and start < prev_end:
            raise ValueError(f"keep_ms[{idx}] overlaps or precedes previous interval")
        intervals.append((start, end))
        prev_end = end
    return intervals


def map_source_ms_to_frame(
    source_ms: int | float,
    keep_ms: Sequence[Sequence[int | float]],
    fps: int | float | Sequence[int],
) -> int | None:
    """Map a source timestamp (ms) through ``keep_ms`` to an output frame index.

    Returns ``None`` when ``source_ms`` falls outside every retained half-open
    ``[start, end)`` interval (for example, inside a deleted phrase).
    """
    fps_frac = parse_fps(fps)
    intervals = normalize_keep_intervals_ms(keep_ms)
    t = Fraction(str(source_ms))
    offset = Fraction(0)
    for start, end in intervals:
        if start <= t < end:
            output_ms = offset + (t - start)
            return round(output_ms * fps_frac / 1000)
        offset += end - start
    return None


def map_source_interval_to_frames(
    start_ms: int | float,
    end_ms: int | float,
    keep_ms: Sequence[Sequence[int | float]],
    fps: int | float | Sequence[int],
) -> tuple[int, int] | None:
    """Map a half-open source interval ``[start_ms, end_ms)`` to output frames.

    Returns ``(f0, f1)`` with ``f0 < f1`` covering all retained portions, or
    ``None`` when the entire interval was cut out.
    """
    fps_frac = parse_fps(fps)
    intervals = normalize_keep_intervals_ms(keep_ms)
    s0 = Fraction(str(start_ms))
    s1 = Fraction(str(end_ms))
    if s1 <= s0:
        return None

    offset = Fraction(0)
    out_start: Fraction | None = None
    out_end: Fraction | None = None
    for k0, k1 in intervals:
        ov0 = max(s0, k0)
        ov1 = min(s1, k1)
        if ov0 < ov1:
            mapped0 = offset + (ov0 - k0)
            mapped1 = offset + (ov1 - k0)
            out_start = mapped0 if out_start is None else min(out_start, mapped0)
            out_end = mapped1 if out_end is None else max(out_end, mapped1)
        offset += k1 - k0

    if out_start is None or out_end is None:
        return None
    f0 = round(out_start * fps_frac / 1000)
    f1 = round(out_end * fps_frac / 1000)
    if f1 <= f0:
        return None
    return (f0, f1)


def map_words_through_cuts(
    words: Sequence[Mapping[str, Any]],
    keep_ms: Sequence[Sequence[int | float]],
    fps: int | float | Sequence[int],
) -> list[dict[str, Any]]:
    """Attach output ``frame`` to each word while preserving ``id`` and ``source_ms``."""
    fps_frac = parse_fps(fps)
    intervals = normalize_keep_intervals_ms(keep_ms)
    mapped: list[dict[str, Any]] = []
    for word in words:
        entry = dict(word)
        source_ms = entry.get("source_ms")
        if source_ms is None:
            entry["frame"] = None
        else:
            t = Fraction(str(source_ms))
            offset = Fraction(0)
            frame: int | None = None
            for start, end in intervals:
                if start <= t < end:
                    frame = round((offset + (t - start)) * fps_frac / 1000)
                    break
                offset += end - start
            entry["frame"] = frame
        mapped.append(entry)
    return mapped


def resolve_anchor_frame(
    anchor_id: str,
    mapped_words: Sequence[Mapping[str, Any]],
) -> int | None:
    """Resolve a reveal frame by stable word ``id`` (never by text match)."""
    for word in mapped_words:
        if word.get("id") == anchor_id:
            frame = word.get("frame")
            return int(frame) if isinstance(frame, int) and not isinstance(frame, bool) else None
    return None
