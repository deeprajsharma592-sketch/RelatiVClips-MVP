"""Clip-count policy shared by API, LLM selection, cache, and rendering."""

from __future__ import annotations

import math
from typing import Optional


MIN_CLIPS_PER_RUN = 1
MAX_CLIPS_PER_RUN = 4
DEFAULT_ALTERNATE_CLIPS = 2
MAX_ALTERNATE_CLIPS = 3
DEFAULT_SECONDS_PER_CLIP = 5 * 60


def clamp_clip_count(count: Optional[int], default: int = 2) -> int:
    """Clamp a requested primary clip count to the supported 1..4 range."""
    if count is None:
        return max(MIN_CLIPS_PER_RUN, min(MAX_CLIPS_PER_RUN, int(default)))
    try:
        parsed = int(count)
    except (TypeError, ValueError):
        parsed = int(default)
    return max(MIN_CLIPS_PER_RUN, min(MAX_CLIPS_PER_RUN, parsed))


def clamp_alternate_count(
    count: Optional[int],
    default: int = DEFAULT_ALTERNATE_CLIPS,
) -> int:
    """Clamp a requested alternate/backup clip count to 0..MAX_ALTERNATE_CLIPS."""
    if count is None:
        return max(0, min(MAX_ALTERNATE_CLIPS, int(default)))
    try:
        parsed = int(count)
    except (TypeError, ValueError):
        parsed = int(default)
    return max(0, min(MAX_ALTERNATE_CLIPS, parsed))


def director_candidate_cap(
    clip_count: int,
    alternate_count: int = DEFAULT_ALTERNATE_CLIPS,
) -> int:
    """Scale shortlist size with primary + alternate clip targets (12..24)."""
    primary = clamp_clip_count(clip_count)
    alternates = clamp_alternate_count(alternate_count)
    return max(12, min(24, max(primary * 6, (primary + alternates) * 4)))


def selection_max_output_tokens(
    clip_count: Optional[int],
    alternate_count: int = 0,
    *,
    candidate_count: int = 12,
    ceiling: int = 8192,
) -> int:
    """Scale output token budget with requested clip/alternate/candidate counts."""
    ceiling = max(512, int(ceiling or 8192))
    if clip_count is None:
        return ceiling
    primary = clamp_clip_count(clip_count)
    alternates = clamp_alternate_count(alternate_count)
    cands = max(1, min(24, int(candidate_count or 12)))
    estimated = 2400 + (primary + alternates) * 700 + cands * 60
    return min(ceiling, max(min(ceiling, 3072), estimated))


def resolve_target_clip_count(
    duration_s: float,
    requested_clip_count: Optional[int] = None,
) -> int:
    """Return the requested count or the duration-based default, capped at four.

    Automatic policy: one clip per five started minutes. This gives 10 minutes
    -> 2 clips, 15 minutes -> 3 clips, and 20 minutes or longer -> 4 clips.
    """
    if requested_clip_count is not None:
        return clamp_clip_count(requested_clip_count)

    duration = max(0.0, float(duration_s or 0.0))
    if duration <= 0:
        return 2
    return max(
        1,
        min(MAX_CLIPS_PER_RUN, math.ceil(duration / DEFAULT_SECONDS_PER_CLIP)),
    )
