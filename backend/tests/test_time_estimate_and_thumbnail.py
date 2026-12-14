import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from backend.llm.claude_client import _build_viral_prompt, _parse_claude_response
from backend.taste.icl import build_selection_prompt_v3, parse_moment_response
from backend.utils.task_store import TaskStatus, TaskStore
from backend.utils.time_estimate import (
    build_padded_clip_estimates,
    compute_buffered_time_estimate,
    estimate_initial_task_seconds,
    extract_llm_clip_estimate,
    pad_worst_case_seconds,
    parse_llm_clip_estimate_seconds,
)


def test_initial_estimate_scales_with_clip_count_and_buffers():
    est_1 = estimate_initial_task_seconds(1, enable_editing=True)
    est_2 = estimate_initial_task_seconds(2, enable_editing=True)
    est_3 = estimate_initial_task_seconds(3, enable_editing=True)
    est_4 = estimate_initial_task_seconds(4, enable_editing=True)
    assert est_1 < est_2 < est_3 < est_4
    assert est_2 > (45 + 2 * 45)  # strictly buffered above raw baseline


def test_llm_estimate_parsing_and_worst_case_padding():
    assert parse_llm_clip_estimate_seconds(40) == 40
    assert parse_llm_clip_estimate_seconds("55s") == 55
    assert parse_llm_clip_estimate_seconds(9999) == 600
    assert parse_llm_clip_estimate_seconds(-10) is None
    assert extract_llm_clip_estimate({"estimated_render_seconds": 50}) == {"estimated_render_seconds": 50}
    assert extract_llm_clip_estimate({}) == {}
    assert pad_worst_case_seconds(40) > 40


def test_prompts_and_parsers_include_estimated_render_seconds():
    prompt_v3 = build_selection_prompt_v3([{"start": 0, "end": 35, "snippet": "Hook payoff."}], {})
    assert '"estimated_render_seconds"' in prompt_v3
    assert '"estimated_render_seconds"' in _build_viral_prompt({}, {}, [])

    picks = parse_moment_response(json.dumps({
        "picks": [{
            "moment_index": 1,
            "start": 0.0,
            "end": 32.0,
            "title": "STRONG STORY",
            "caption": "Watch this",
            "description": "A clean breakdown of the moment.",
            "hashtags": ["#Story", "#Breakdown"],
            "estimated_render_seconds": 48,
        }]
    }))
    assert picks[0]["estimated_render_seconds"] == 48

    claude_clips = _parse_claude_response(json.dumps({
        "clips": [{
            "description": "Short takeaway.",
            "hashtags": ["#Takeaway"],
            "estimated_render_seconds": 42,
        }]
    }))
    assert claude_clips[0]["estimated_render_seconds"] == 42


def test_buffered_time_estimate_updates_with_llm_and_never_zeroes_early():
    padded = build_padded_clip_estimates([
        {"estimated_render_seconds": 40, "duration_s": 30},
        {"estimated_render_seconds": 50, "duration_s": 35},
    ])
    assert all(x > 40 for x in padded)

    task = {
        "status": TaskStatus.PROCESSING,
        "progress": 50,
        "clips_requested": 2,
        "enable_editing": True,
        "base_estimate_seconds": 200,
        "clip_render_estimates": padded,
        "partial_clips": [{"clip_id": "c1"}],
    }
    rem, total = compute_buffered_time_estimate(task, elapsed_seconds=90)
    assert rem >= padded[1]
    assert total >= 90 + rem

    # Even if elapsed exceeds base estimate, remaining stays >= 15s while processing
    rem_slow, total_slow = compute_buffered_time_estimate(
        {"status": TaskStatus.PROCESSING, "progress": 80, "clips_requested": 2, "base_estimate_seconds": 150},
        elapsed_seconds=180,
    )
    assert rem_slow >= 15
    assert total_slow >= 180 + rem_slow

    rem_done, total_done = compute_buffered_time_estimate({"status": TaskStatus.COMPLETE, "progress": 100}, 125)
    assert rem_done == 0
    assert total_done == 125


@pytest.mark.asyncio
async def test_persisted_status_recovers_youtube_thumbnail_and_estimate():
    store = TaskStore()
    fake_task = SimpleNamespace(
        task_id="task-yt-1",
        url="YouTube [universal]: https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        status=TaskStatus.PROCESSING.value,
        current_step="Rendering clips",
        progress=70,
        step_number=6,
        step_name="Rendering clips",
        error=None,
        created_at=datetime.now() - timedelta(seconds=60),
        clips_requested=3,
        clips_selected=3,
    )
    session_cm = AsyncMock()
    session_cm.__aenter__.return_value = object()
    session_cm.__aexit__.return_value = False

    with (
        patch("backend.database.session.async_session", return_value=session_cm),
        patch("backend.database.repository.TaskRepository.get", AsyncMock(return_value=fake_task)),
        patch("backend.database.repository.ClipRepository.get_by_task", AsyncMock(return_value=[])),
    ):
        status = await store.get_persisted_status("task-yt-1")

    assert status is not None
    assert status["source_thumbnail_url"] == "https://img.youtube.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    assert status["time_estimate_seconds"] >= 15
    assert status["time_estimate_total_seconds"] >= status["time_elapsed_seconds"]
