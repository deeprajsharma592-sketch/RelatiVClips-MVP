"""Worst-case processing time estimation helpers for clip generation."""
from __future__ import annotations

import math
import re
from datetime import datetime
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
        duration_factor = int(video_duration_s * 0.04)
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


STAGE_WORST_CASE = {
    # step: (fixed_s, per_source_minute_s, per_clip_s)
    1: (75.0, 1.6, 0.0),    # fetch + captions/audio
    2: (15.0, 0.5, 0.0),    # audio analysis
    3: (30.0, 3.2, 0.0),    # transcript (whisper worst case)
    4: (25.0, 0.0, 12.0),   # LLM selection + critic
    5: (20.0, 2.2, 0.0),    # face tracking
    6: (70.0, 0.7, 70.0),   # render (per clip handled below)
}

# 9-stage pipeline used by PIPELINE_VERSION=2 (local uploads + pool workers):
# analyze, energy, hooks, surgical, transcribe, taste, faces, render, captions.
STAGE_WORST_CASE_9 = {
    1: (30.0, 1.6, 0.0),    # analyze source
    2: (10.0, 0.5, 0.0),    # energy peaks
    3: (15.0, 1.5, 0.0),    # hooks / moment candidates
    4: (15.0, 1.0, 0.0),    # surgical extraction
    5: (15.0, 3.2, 0.0),    # per-segment transcription
    6: (15.0, 0.0, 12.0),   # taste / LLM selection
    7: (15.0, 2.2, 0.0),    # face tracking
    8: (60.0, 0.7, 60.0),   # render
    9: (15.0, 0.5, 0.0),    # captions / finalize
}

RENDER_STEP = {6: 6, 9: 8}


def stage_budget_seconds(
    step: int,
    *,
    duration_min: float,
    clips: int,
    total_steps: int = 6,
    is_local: bool = False,
) -> float:
    table = STAGE_WORST_CASE_9 if total_steps >= 9 else STAGE_WORST_CASE
    render_step = RENDER_STEP[9 if total_steps >= 9 else 6]
    fixed, per_min, per_clip = table.get(step, (90.0, 0.0, 0.0))
    d = max(0.0, min(duration_min, 90.0))
    n = max(1, min(clips, 4))
    if step == render_step:
        # Uploads render on CPU (ffmpeg + edit engine) and are markedly
        # slower per clip than URL jobs that can use the GPU path.
        if is_local:
            fixed *= 1.8
        return fixed * n + per_min * d
    return fixed + per_min * d + per_clip * n


# Progress (%) windows per pipeline step. 6-step = weighted legacy ranges
# (mirrors PIPELINE_STEPS in task_store); 9-step workers heartbeat step*10.
_STEP_PROGRESS = {
    1: (0.0, 10.0),
    2: (10.0, 20.0),
    3: (20.0, 60.0),
    4: (60.0, 70.0),
    5: (70.0, 85.0),
    6: (85.0, 100.0),
}
_STEP_PROGRESS_9 = {s: (s * 10.0, (s + 1) * 10.0) for s in range(1, 10)}


def step_progress_fraction(step: int, progress: float, total_steps: int = 6) -> float:
    """How far through `step` the job is, using that pipeline's progress ranges."""
    table = _STEP_PROGRESS_9 if total_steps >= 9 else _STEP_PROGRESS
    start, end = table.get(step, (0.0, 100.0))
    span = max(1.0, end - start)
    return min(1.0, max(0.0, (progress - start) / span))


def _round_eta(seconds: float) -> int:
    """Round UP to the next display bucket — a worst-case bound must not shrink."""
    if seconds >= 300:
        return int(math.ceil(seconds / 30.0) * 30)
    if seconds >= 60:
        return int(math.ceil(seconds / 15.0) * 15)
    return int(math.ceil(seconds / 5.0) * 5)


def compute_buffered_time_estimate(task: dict, elapsed_seconds: int) -> tuple[int, int]:
    """Return (remaining_seconds, total_seconds) — worst-case and held stable.

    Blends three signals and takes the widest bound:
      1. stage budgets scaled by real source duration + clip count (queue-aware)
      2. per-clip render estimates from the LLM when available
      3. the buffered baseline estimator
    The displayed number is held for 20s, capped at ±20/25% per refresh and
    rounded to 15/30s buckets so it stops twitching on every poll.
    """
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

    # ── stage-budget bound (duration-aware) ────────────────────────────────
    duration_s = float(task.get("source_duration_s") or 0)
    # Before step 1 reports the real duration, assume 30 min (≈p90 of finished
    # 2-clip jobs) so the first number shown is never optimistic.
    duration_min = duration_s / 60.0 if duration_s > 0 else 30.0
    step = int(task.get("step_number") or 0) or 1
    total_steps = 9 if int(task.get("total_steps") or 6) >= 9 else 6
    last_step = 9 if total_steps == 9 else 6
    render_step = RENDER_STEP[total_steps]
    is_local = bool(task.get("is_local"))
    stage_total = sum(
        stage_budget_seconds(s, duration_min=duration_min, clips=requested,
                             total_steps=total_steps, is_local=is_local)
        for s in range(1, last_step + 1)
    )
    frac = step_progress_fraction(step, progress, total_steps)
    if step == render_step:
        frac = max(frac, min(1.0, int(task.get("delivered_count") or 0) / max(1, requested)))
    stage_remaining = sum(
        stage_budget_seconds(s, duration_min=duration_min, clips=requested,
                             total_steps=total_steps, is_local=is_local)
        for s in range(step + 1, last_step + 1)
    )
    stage_remaining += stage_budget_seconds(
        step, duration_min=duration_min, clips=requested,
        total_steps=total_steps, is_local=is_local,
    ) * (1.0 - frac)

    # Worker heartbeats report stage boundaries. If completed stages took
    # longer than budgeted, carry that pace forward, excluding queue time.
    if total_steps == 9 and status == "processing" and 1 < step <= render_step:
        active = max(0.0, elapsed - float(task.get("queue_seconds") or 0))
        through_current = stage_total - stage_remaining + stage_budget_seconds(
            step, duration_min=duration_min, clips=requested,
            total_steps=total_steps, is_local=is_local,
        ) * (1 - frac)
        stage_remaining *= max(1.0, min(2.0, active / max(1, through_current)))

    # Renders run in parallel. During the render stage, scale the per-clip
    # budget by how much of the stage is left instead of pinning the ETA to
    # the full remaining clip sum until the very last frame.
    if step > render_step:
        # Clips are already encoded; only captions/finalization remain.
        remaining = max(stage_remaining, MIN_ESTIMATE_SECONDS)
    elif step >= render_step and isinstance(clip_estimates, list) and clip_estimates:
        remaining = max(float(remaining) * (1.0 - frac), stage_remaining, MIN_ESTIMATE_SECONDS)
    else:
        remaining = max(remaining, stage_remaining, MIN_ESTIMATE_SECONDS)
    estimated_total = max(estimated_total, stage_total, elapsed + remaining)

    # ── queue: jobs ahead × pessimistic per-job budget + this job ──────────
    if status == "queued":
        position = int(task.get("position") or 1)  # 1 = first in line
        jobs_ahead = max(0, position - 1)
        per_job = 600.0 + 60.0 * requested
        remaining = jobs_ahead * per_job + stage_total
        estimated_total = elapsed + remaining

    # ── hold the displayed number steady ───────────────────────────────────
    now = datetime.now()
    prev = task.get("_eta_remaining")
    prev_at = task.get("_eta_at")
    prev_step = task.get("_eta_step")
    raw = remaining
    if isinstance(prev, (int, float)) and isinstance(prev_at, datetime) and prev > 0:
        age = (now - prev_at).total_seconds()
        if prev_step == step and status != "queued" and age < 20:
            held_total = int(task.get("_eta_total") or estimated_total)
            return int(prev), max(held_total, elapsed + int(prev))
        if prev_step == step and status != "queued":
            raw = min(prev * 1.25, max(prev * 0.8, raw))

    shown_remaining = max(MIN_ESTIMATE_SECONDS, _round_eta(raw))
    shown_total = max(elapsed + shown_remaining, _round_eta(estimated_total))

    task["_eta_remaining"] = shown_remaining
    task["_eta_total"] = shown_total
    task["_eta_at"] = now
    task["_eta_step"] = step
    return int(shown_remaining), int(shown_total)
