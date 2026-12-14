"""Worst-case processing time estimation helpers for clip generation."""
from __future__ import annotations

import math
import re
from typing import Any, Optional

WORST_CASE_MULTIPLIER = 1.35
WORST_CASE_OVERHEAD_SECONDS = 15
MIN_ESTIMATE_SECONDS = 15
MAX_LLM_CLIP_ESTIMATE_SECONDS = 600

TIME_ESTIMATE_FIELD = (
    '"estimated_render_seconds": <int 20-300, conservative seconds needed to crop, caption, and render this clip>'
)

_NUMBER_RE = re.compile(r"(\d+(?:\.\d+)?)")


def pad_worst_case_seconds(raw_seconds: float, *, min_seconds: int = MIN_ESTIMATE_SECONDS) -> int:
    """Apply a worst-case multiplier and flat buffer so estimates err on the safe side."""
    base = max(0.0, float(raw_seconds))
    padded = math.ceil(base * WORST_CASE_MULTIPLIER + 10)
    return max(min_seconds, padded)


def estimate_initial_task_seconds(
    clip_count: int,
    *,
    enable_editing: bool = True,
    video_duration_s: Optional[float] = None,
    is_local: bool = False,
) -> int:
    """Conservative worst-case initial estimate based on requested clip count and source duration."""
    count = max(1, min(10, int(clip_count or 2)))
    pipeline_base = 35 if is_local else 45
    duration_factor = 0
    if isinstance(video_duration_s, (int, float)) and video_duration_s > 0:
        duration_factor = min(90, int(video_duration_s * 0.04))
    per_clip = 45 if enable_editing else 25
    raw_total = pipeline_base + duration_factor + (count * per_clip)
    padded = math.ceil(raw_total * WORST_CASE_MULTIPLIER + WORST_CASE_OVERHEAD_SECONDS)
    # Round up to nearest 5s for clean display
    return max(45, int(math.ceil(padded / 5.0) * 5))


def parse_llm_clip_estimate_seconds(raw_value: Any) -> Optional[int]:
    """Parse an LLM-supplied per-clip render time in seconds, clamping to sane bounds."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, (int, float)):
        val = float(raw_value)
    elif isinstance(raw_value, str):
        m = _NUMBER_RE.search(raw_value.strip())
        if not m:
            return None
        val = float(m.group(1))
    else:
        return None
    if not math.isfinite(val) or val <= 0:
        return None
    return max(MIN_ESTIMATE_SECONDS, min(MAX_LLM_CLIP_ESTIMATE_SECONDS, int(math.ceil(val))))


def extract_llm_clip_estimate(item: dict) -> dict[str, int]:
    """Return {'estimated_render_seconds': int} only when the model provided a valid estimate."""
    if not isinstance(item, dict):
        return {}
    for key in ("estimated_render_seconds", "estimated_seconds", "render_time_seconds"):
        parsed = parse_llm_clip_estimate_seconds(item.get(key))
        if parsed is not None:
            return {"estimated_render_seconds": parsed}
    return {}


def fallback_clip_render_seconds(clip: dict, *, enable_editing: bool = True) -> int:
    """Deterministic per-clip render estimate when an LLM estimate wasn't supplied."""
    dur = clip.get("duration_s")
    if dur is None:
        try:
            dur = float(clip.get("end", 0)) - float(clip.get("start", 0))
        except (TypeError, ValueError):
            dur = 30.0
    dur_f = max(10.0, float(dur or 30.0))
    return int(math.ceil(dur_f * 0.85 + (18 if enable_editing else 8)))


def build_padded_clip_estimates(clips: list[dict], *, enable_editing: bool = True) -> list[int]:
    """Return worst-case padded per-clip render seconds for each selected clip."""
    padded: list[int] = []
    for clip in clips:
        raw = parse_llm_clip_estimate_seconds(clip.get("estimated_render_seconds"))
        if raw is None:
            raw = fallback_clip_render_seconds(clip, enable_editing=enable_editing)
        padded.append(pad_worst_case_seconds(raw))
    return padded


def compute_buffered_time_estimate(task: dict, elapsed_seconds: int) -> tuple[int, int]:
    """Return (remaining_seconds, total_seconds) with worst-case padding while active."""
    status = str(task.get("status") or "")
    progress = float(task.get("progress") or 0)
    elapsed = max(0, int(elapsed_seconds))

    if status == "complete" or progress >= 100:
        return 0, max(1, elapsed)

    requested = int(task.get("clips_requested") or task.get("clips_total") or 2)
    enable_editing = bool(task.get("enable_editing", True))
    base_total = int(
        task.get("base_estimate_seconds")
        or estimate_initial_task_seconds(requested, enable_editing=enable_editing)
    )

    clip_estimates = task.get("clip_render_estimates")
    if isinstance(clip_estimates, list) and clip_estimates:
        ready_list = task.get("partial_clips") or task.get("clips") or []
        ready_count = len(ready_list) if isinstance(ready_list, list) else 0
        remaining_clips = clip_estimates[ready_count:]
        # Keep a small upload/finalization buffer even on the last clip
        clip_remaining = sum(int(x) for x in remaining_clips) + (12 if remaining_clips else 15)
        estimated_total = max(base_total, elapsed + clip_remaining)
        remaining = max(MIN_ESTIMATE_SECONDS, clip_remaining)
    else:
        estimated_total = base_total
        remaining = max(MIN_ESTIMATE_SECONDS, estimated_total - elapsed)

    # If step timing shows the job is running slower than the baseline, widen the worst-case bound
    step_times = task.get("step_times") or []
    if progress >= 25 and len(step_times) >= 2:
        try:
            t_start = step_times[0]["started_at"]
            t_last = step_times[-1]["started_at"]
            observed_span = max(0.0, (t_last - t_start).total_seconds())
            if observed_span > 5:
                pace_total = math.ceil((observed_span * (100.0 / progress)) * 1.15)
                if pace_total > estimated_total:
                    estimated_total = pace_total
                    remaining = max(remaining, int(estimated_total - elapsed))
        except Exception:
            pass

    if elapsed >= estimated_total - MIN_ESTIMATE_SECONDS:
        estimated_total = elapsed + max(MIN_ESTIMATE_SECONDS, remaining)

    remaining = max(MIN_ESTIMATE_SECONDS, int(remaining))
    estimated_total = max(remaining + elapsed, int(estimated_total))
    return remaining, estimated_total
