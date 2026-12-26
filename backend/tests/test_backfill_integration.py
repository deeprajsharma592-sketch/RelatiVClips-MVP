"""Offline YouTube selection, render retries and progressive delivery."""
import json
from threading import Event, current_thread

import pytest

from backend.segmentation.recovery import bounded_story


@pytest.fixture
def render_batch(monkeypatch, tmp_path):
    from backend import segmentation, signals
    from backend.pipeline import cache, critic, surgical
    from backend.routers import youtube_router
    from backend.services import jarvis_render
    from backend.taste import prefilter, staged_selection
    from backend.utils import social_copy

    for name, value in {
        "PIPELINE_ROLE": "premium", "PIPELINE_CLIP_PARALLELISM": "1",
        "RENDER_BACKFILL_ENABLED": "true", "RENDER_BACKFILL_RESERVES": "2",
        "RENDER_MAX_BACKFILLS_PER_SLOT": "2", "RENDER_BACKFILL_TIMEOUT_SECONDS": "30",
        "RENDER_BATCH_TIMEOUT_SECONDS": "60", "SCOUT_DOWNLOAD_AUDIO": "false",
    }.items():
        monkeypatch.setenv(name, value)
    media = tmp_path / "fixture.mp4"
    media.write_bytes(b"fixture")
    stories = [
        dict(start=start, end=start + 35, score=90 - 5 * i, chosen=True,
             moment_index=i + 1, snippet=f"Story number {i} has a complete setup and a payoff.")
        for i, start in enumerate((10, 60, 120, 180))
    ]
    monkeypatch.setattr(signals, "fetch_youtube_replay_signal", lambda url: None)
    monkeypatch.setattr(staged_selection, "scout_candidates", lambda *a, **kw: stories)
    monkeypatch.setattr(prefilter, "prefilter_candidates", lambda candidates, **kw: candidates)
    monkeypatch.setattr(staged_selection, "director_generate",
                        lambda *a, **kw: (json.dumps({"picks": stories}), "fixture"))
    monkeypatch.setattr(segmentation, "refine_clip_candidate", lambda p, units: (p, None))
    monkeypatch.setattr(segmentation, "run_clip_check_pass", lambda p, units: (True, p))
    monkeypatch.setattr(social_copy, "ensure_clips_social_copy", lambda clips, **kw: clips)
    monkeypatch.setattr(jarvis_render, "eligible", lambda clip: False)
    monkeypatch.setattr(youtube_router.task_store, "update_task", lambda *a, **kw: None)
    monkeypatch.setattr(youtube_router.task_store, "set_partial_clips", lambda *a: None)
    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: media)
    monkeypatch.setattr(surgical, "surgical_download_video_youtube", lambda *a, **kw: [])
    monkeypatch.setattr("backend.captioning.proofread.proofread_clip_captions", lambda clip: 0)

    def run(render, on_clip=None, *, count=2, gpu_lease=None, render_settings=None, durable_task_id=None):
        monkeypatch.setattr(critic, "run_critic_loop", render)
        transcript = {"segments": [dict(start=p["start"], end=p["end"], text=p["snippet"]) for p in stories]}
        return youtube_router._run_moment_pipeline(
            "https://example.invalid", "backfill-fixture", [], [], "", {}, 240,
            lambda *a, **kw: None, {"transcript": transcript, "audio_path": str(media)},
            target_clip_count=count, explicit_clip_request=count, enable_editing=False, on_clip=on_clip, gpu_lease=gpu_lease,
            render_settings=render_settings, durable_task_id=durable_task_id,
            creative_options={"source_window": (5, 230)},
        )
    return run


def test_failed_first_reserve_retries_same_rank_with_unique_paths(render_batch):
    attempts, published = [], []

    def render(clip, clip_index, **kw):
        attempts.append((clip["start"], clip_index, clip["enable_editing"]))
        if clip["start"] in (10, 120):
            return None
        return {"file_path": f"render-{clip_index}.mp4"}

    result = render_batch(render, lambda i, c: published.append((i, c["start"])))
    assert attempts == [(10, 1, False), (60, 2, False), (120, 3, False), (180, 4, False)]
    assert published == [(1, 60), (0, 180)]
    assert [c["file_path"] for c in result["clips"]] == ["render-4.mp4", "render-2.mp4"]
    assert result["backfill_count"] == 2
    assert result["clips_requested"] == result["clips_selected"] == 2


@pytest.mark.parametrize("control,value,attempts", [
    ("RENDER_BACKFILL_ENABLED", "false", 2),
    ("RENDER_BACKFILL_RESERVES", "0", 2),
    ("RENDER_BACKFILL_TIMEOUT_SECONDS", "0", 2),
    ("RENDER_MAX_BACKFILLS_PER_SLOT", "1", 3),
    ("RENDER_BACKFILL_RESERVES", "1", 3),
])
def test_controls_bound_attempts(monkeypatch, render_batch, control, value, attempts):
    monkeypatch.setenv(control, value)
    seen = []

    def render(clip, **kw):
        seen.append(clip["start"])
        return {"file_path": "ok.mp4"} if clip["start"] == 10 else None

    result = render_batch(render)
    assert len(seen) == attempts
    assert len(result["clips"]) == 1


def test_expired_download_cannot_start_render_or_publish(monkeypatch, render_batch, tmp_path):
    from backend.pipeline import cache, surgical

    monkeypatch.setenv("RENDER_BACKFILL_TIMEOUT_SECONDS", "0.1")
    media = tmp_path / "fixture.mp4"
    release, started, finished = Event(), Event(), Event()
    published, rendered, workers = [], [], []

    def download(*args, **kwargs):
        workers.append(current_thread())
        started.set()
        release.wait(3)
        finished.set()
        return [{"video_path": str(media)}]

    def render(clip, **kwargs):
        rendered.append(clip["start"])
        return {"file_path": "ok.mp4"} if clip["start"] == 10 else None

    monkeypatch.setattr(cache, "get_cached_segment", lambda url, start, end: media if start < 100 else None)
    monkeypatch.setattr(cache, "save_segment_cache", lambda *a: None)
    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)
    try:
        result = render_batch(render, lambda rank, clip: published.append(rank))
        assert started.is_set() and not finished.is_set()
    finally:
        release.set()
    workers[0].join(timeout=2)
    assert not workers[0].is_alive()
    assert rendered == [10, 60]
    assert published == [0]
    assert len(result["clips"]) == 1


@pytest.mark.parametrize("role", ["free", "premium"])
def test_worker_never_substitutes_audio_for_missing_video(monkeypatch, render_batch, role):
    from backend.pipeline import cache

    monkeypatch.setenv("PIPELINE_ROLE", role)
    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    with pytest.raises(RuntimeError, match="Video segment download unavailable"):
        render_batch(lambda **kw: pytest.fail("worker rendered audio-only fallback"))


def test_bounds_recheck_length_after_clamping():
    assert bounded_story(dict(start=10, end=65), (40, 100), 120, None) is None
    assert bounded_story(dict(start=10, end=85), (5, 100), 120, 59) is None
    assert bounded_story(dict(start=80, end=115), None, 90, None) is None
    story = bounded_story(dict(start=10, end=85), (20, 80), 70, 59)
    assert (story["start"], story["end"], story["duration_s"]) == (20, 70, 50)


def test_overlapping_reserve_skipped_even_when_primary_fails(monkeypatch, render_batch):
    from backend.segmentation import recovery

    def picks(*args, **kwargs):
        return [
            dict(start=s, end=s + 35, moment_index=i + 1, score=90 - i, chosen=True)
            for i, s in enumerate((10, 60, 85, 180))
        ]

    monkeypatch.setattr(recovery, "select_checked_stories", picks)
    attempted = []

    def render(clip, **kw):
        attempted.append(clip["start"])
        return None if clip["start"] == 60 else {"file_path": "ok.mp4"}

    result = render_batch(render)
    assert attempted == [10, 60, 180]
    assert [c["start"] for c in result["clips"]] == [10, 180]


def test_actual_critic_drops_clipped_group_then_backfills_second_slot(render_batch):
    from backend.pipeline.critic import run_critic_loop
    from backend.pipeline.render_integrity import RenderIntegrity

    attempts, delivered = [], []

    def encode(clip, clip_index, **kwargs):
        layout = clip.get("layout_mode", "auto")
        attempts.append((clip_index, layout))
        failed = clip_index == 2
        return dict(file_path=f"clip-{clip_index}.mp4", framing_qa={
            "status": "review" if failed else "pass",
            "max_simultaneous_faces": 9,
            "faces_detected": 9,
            "face_clipped_pct": (21.62 if layout == "auto" else 24.59) if failed else 0,
            "layout_decision": {"mode": layout, "reason": "group"},
        })

    def review(**kwargs):
        kwargs.update(render_fn=encode, integrity_fn=lambda _: RenderIntegrity(True),
                      enabled=False, max_loops=2)
        return run_critic_loop(**kwargs)

    batch = render_batch(review, lambda i, clip: delivered.append((i, clip["start"])))
    assert attempts == [(1, "auto"), (2, "auto"), (2, "fit"), (3, "auto")]
    assert delivered == [(0, 10), (1, 120)]
    assert [c["file_path"] for c in batch["clips"]] == ["clip-1.mp4", "clip-3.mp4"]
    assert batch["backfill_count"] == 1


@pytest.mark.parametrize("parallel", [1, 2, 3])
@pytest.mark.parametrize("warm", [True, False])
def test_prefetch_and_replacement_use_own_media_and_one_lease(
    render_batch, monkeypatch, tmp_path, parallel, warm,
):
    from unittest.mock import Mock
    from backend.services import jarvis_render
    from backend.pipeline import cache, surgical

    monkeypatch.setenv("PIPELINE_CLIP_PARALLELISM", str(parallel))
    lease = Mock()
    acquire = Mock(return_value=lease)
    monkeypatch.setattr(jarvis_render, "eligible", lambda clip: True)
    monkeypatch.setattr(jarvis_render, "acquire", acquire)
    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    monkeypatch.setattr(cache, "save_segment_cache", lambda *a: None)
    fetched = []

    def download(url, candidates, task_id, **kwargs):
        candidate, = candidates
        start = int(candidate["start"])
        fetched.append(start)
        path = tmp_path / f"segment-{start}.mp4"
        path.write_text(str(start))
        return [{"video_path": str(path), "source_start": start, "source_end": start + 35}]

    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)
    rendered = []

    def render(clip, clip_index, video_path, **kwargs):
        from pathlib import Path
        rendered.append((int(clip["start"]), int(Path(video_path).read_text()), clip_index))
        if clip_index > 2:
            return {"file_path": f"out-{clip_index}.mp4"}

    batch = render_batch(render, gpu_lease=lease if warm else None)
    assert sorted(fetched) == [10, 60, 120, 180]
    assert sorted(rendered) == [(10, 10, 1), (60, 60, 2), (120, 120, 3), (180, 180, 4)]
    assert len(batch["clips"]) == batch["backfill_count"] == 2
    if warm:
        acquire.assert_not_called()
        lease.close.assert_not_called()
    else:
        acquire.assert_called_once_with(through_publication=False)
        lease.close.assert_called_once_with()


def test_live_render_options_shared_across_parallel_clips_and_reserve(render_batch, monkeypatch):
    monkeypatch.setenv("PIPELINE_CLIP_PARALLELISM", "2")
    consumed, seen = [], []

    def settings(phase):
        consumed.append(phase)
        if phase == "segments":
            return {"tail_buffer_seconds": 5, "thumbnail_outro_seconds": 0}
        return {"caption_style": {"preset": "minimal"}, "creative_options": {"aspect_ratio": "1:1"}}

    def render(clip, clip_index, **kwargs):
        seen.append((clip["style"]["preset"], clip["creative_options"]["aspect_ratio"],
                     clip["end"] - clip["start"], clip["thumbnail_outro_seconds"]))
        return None if clip_index == 1 else {"file_path": f"{clip_index}.mp4"}

    result = render_batch(render, render_settings=settings)
    assert result["backfill_count"] == 1
    assert consumed == ["segments", "render"]
    assert seen == [("minimal", "1:1", 40, 0)] * 3

@pytest.mark.parametrize("durable_id", [None, "stable-job"])
def test_render_transport_uses_durable_id_when_available(monkeypatch, render_batch, durable_id):
    seen = []
    monkeypatch.setattr("backend.services.runpod_render.enabled", lambda task_id: seen.append(task_id) or False)
    render_batch(lambda **kw: {"file_path": "ok.mp4"}, durable_task_id=durable_id)
    assert seen == [durable_id or "backfill-fixture"]


def test_four_requested_published_and_returned_in_rank_order(render_batch):
    published = []
    result = render_batch(lambda clip_index, **kw: {"file_path": f"{clip_index}.mp4"},
                          lambda i, c: published.append((i, c["start"])), count=4)
    assert sorted(published) == [(0, 10), (1, 60), (2, 120), (3, 180)]
    assert [c["start"] for c in result["clips"]] == [10, 60, 120, 180]
    assert result["clips_requested"] == result["clips_selected"] == len(result["clips"]) == 4


def test_partial_format_drop_promotes_checked_reserve(monkeypatch, render_batch):
    from backend import segmentation
    original = segmentation.deduplicate_preserving_order

    def drop_after_format(clips, **kw):
        checked = original(clips, **kw)
        if len(checked) == 4 and checked[0].get("_platform_adjustment"):
            return checked[1:]
        return checked

    monkeypatch.setattr(segmentation, "deduplicate_preserving_order", drop_after_format)
    def render(clip, clip_index, **kw):
        assert not clip.get("backfill_reserve")
        return {"file_path": f"{clip_index}.mp4"}

    result = render_batch(render, count=3)
    assert [c["start"] for c in result["clips"]] == [60, 120, 180]
    assert result["backfill_count"] == 0



def test_retryable_download_recovers_primary_slot(monkeypatch, tmp_path, render_batch):
    from backend.pipeline import cache, surgical

    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    monkeypatch.setattr(cache, "save_segment_cache", lambda *a: None)

    calls = {}

    def download(url, candidates, task_id, **kwargs):
        start = int(candidates[0]["start"])
        calls[start] = calls.get(start, 0) + 1
        if start == 10 and calls[start] == 1:
            return [{
                "video_path": None,
                "source_start": start,
                "source_end": start + 35,
                "error_code": "RATE_LIMITED",
                "error": "http 429 busy",
                "retryable": True,
            }]
        path = tmp_path / f"seg-{start}-{calls[start]}.mp4"
        path.write_bytes(b"mp4")
        return [{"video_path": str(path), "source_start": start, "source_end": start + 35}]

    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)
    result = render_batch(lambda clip, clip_index, **kw: {"file_path": f"out-{clip_index}.mp4"}, count=2)
    assert calls[10] == 2
    assert result["backfill_count"] == 0
    assert [c["start"] for c in result["clips"]] == [10, 60]


def test_persistent_download_failure_records_code_and_backfills_from_recover_unused(monkeypatch, tmp_path, caplog):
    import logging
    from backend import segmentation, signals
    from backend.pipeline import cache, critic, surgical
    from backend.routers import youtube_router
    from backend.services import clip_diagnostics, jarvis_render
    from backend.taste import prefilter, staged_selection
    from backend.utils import social_copy

    for name, value in {
        "PIPELINE_ROLE": "premium",
        "PIPELINE_CLIP_PARALLELISM": "3",
        "RENDER_BACKFILL_ENABLED": "true",
        "RENDER_BACKFILL_RESERVES": "2",
        "RENDER_MAX_BACKFILLS_PER_SLOT": "2",
        "RENDER_BACKFILL_TIMEOUT_SECONDS": "30",
        "RENDER_BATCH_TIMEOUT_SECONDS": "60",
        "SCOUT_DOWNLOAD_AUDIO": "false",
    }.items():
        monkeypatch.setenv(name, value)

    audio = tmp_path / "audio.m4a"
    audio.write_bytes(b"audio")
    picks = [
        dict(start=s, end=s + 35, score=90 - 5 * i, chosen=True,
             moment_index=i + 1, snippet=f"Primary story {i} setup and payoff.")
        for i, s in enumerate((10, 60, 120))
    ]
    extra_unit = {
        "start": 180.0,
        "end": 215.0,
        "text": "Unused strong backup story with a clear opening hook and resolution.",
        "snapped_text": "Unused strong backup story with a clear opening hook and resolution.",
        "word_count": 12,
        "words": [],
    }
    class _Moment(dict):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.__dict__ = self

    units = [
        _Moment(start=float(p["start"]), end=float(p["end"]), text=p["snippet"], snapped_text=p["snippet"], word_count=8, words=[])
        for p in picks
    ] + [_Moment(**extra_unit)]

    recorded = []
    orig_record = clip_diagnostics.record

    def spy_record(*args, **kwargs):
        recorded.append(args[:3])
        return orig_record(*args, **kwargs)

    monkeypatch.setattr(clip_diagnostics, "record", spy_record)
    monkeypatch.setattr(signals, "fetch_youtube_replay_signal", lambda url: None)
    monkeypatch.setattr(staged_selection, "scout_candidates", lambda *a, **kw: picks)
    monkeypatch.setattr(prefilter, "prefilter_candidates", lambda candidates, **kw: candidates)
    monkeypatch.setattr(staged_selection, "director_generate", lambda *a, **kw: (json.dumps({"picks": picks}), "fixture"))
    monkeypatch.setattr(segmentation, "refine_clip_candidate", lambda p, u: (p, None))
    monkeypatch.setattr(segmentation, "run_clip_check_pass", lambda p, u: (True, p))
    monkeypatch.setattr(social_copy, "ensure_clips_social_copy", lambda clips, **kw: clips)
    monkeypatch.setattr(jarvis_render, "eligible", lambda clip: False)
    monkeypatch.setattr(youtube_router.task_store, "update_task", lambda *a, **kw: None)
    monkeypatch.setattr(youtube_router.task_store, "set_partial_clips", lambda *a: None)
    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    monkeypatch.setattr(cache, "save_segment_cache", lambda *a: None)
    monkeypatch.setattr("backend.captioning.proofread.proofread_clip_captions", lambda clip: 0)
    monkeypatch.setattr(critic, "run_critic_loop", lambda clip, clip_index, **kw: {"file_path": f"render-{clip_index}.mp4"})

    attempts = {}

    def download(url, candidates, task_id, cancel_event=None, **kwargs):
        start = int(candidates[0]["start"])
        attempts[start] = attempts.get(start, 0) + 1
        if start == 10:
            return [{
                "video_path": None,
                "source_start": start,
                "source_end": start + 35,
                "error_code": "RATE_LIMITED",
                "error": "http 429 from LOQ",
                "retryable": True,
            }]
        path = tmp_path / f"vid-{start}.mp4"
        path.write_bytes(b"mp4")
        return [{"video_path": str(path), "source_start": start, "source_end": start + 35}]

    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)
    transcript = {"segments": [{"start": u["start"], "end": u["end"], "text": u["text"]} for u in units]}
    with caplog.at_level(logging.WARNING):
        result = youtube_router._run_moment_pipeline(
            "https://example.invalid", "a97d-repro", units, [], "", {}, 240,
            lambda *a, **kw: None, {"transcript": transcript, "audio_path": str(audio)},
            target_clip_count=3, explicit_clip_request=3, enable_editing=False,
        )

    assert len(result["clips"]) == 3
    assert result["backfill_count"] == 1
    assert any(slot == 0 and stage == "download" and reason == "RATE_LIMITED" for slot, stage, reason in recorded)
    assert any(c["start"] >= 175 for c in result["clips"])
    assert any("RATE_LIMITED" in rec.getMessage() for rec in caplog.records)


def test_non_retryable_auth_expired_skips_reserve_backfill(monkeypatch, tmp_path, render_batch):
    from backend.pipeline import cache, surgical
    from backend.services import clip_diagnostics

    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    seen = []
    diag = []
    orig_record = clip_diagnostics.record
    monkeypatch.setattr(
        clip_diagnostics,
        "record",
        lambda *args, **kwargs: diag.append(args[:3]) or orig_record(*args, **kwargs),
    )

    def download(url, candidates, task_id, **kwargs):
        seen.append(int(candidates[0]["start"]))
        return [{
            "video_path": None,
            "source_start": candidates[0]["start"],
            "source_end": candidates[0]["end"],
            "error_code": "YOUTUBE_AUTH_EXPIRED",
            "error": "sign in required",
            "retryable": False,
        }]

    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)
    with pytest.raises(RuntimeError, match=r"^YOUTUBE_AUTH_EXPIRED:"):
        render_batch(lambda clip, **kw: {"file_path": "never.mp4"}, count=2)

    assert sorted(seen) == [10, 60]
    assert (0, "download", "YOUTUBE_AUTH_EXPIRED") in diag
    assert (1, "download", "YOUTUBE_AUTH_EXPIRED") in diag


def test_expired_retryable_backfill_download_cancels_cleanly_without_sleeping(monkeypatch, tmp_path, render_batch):
    import time
    from threading import Event
    from backend.pipeline import cache, surgical

    monkeypatch.setenv("RENDER_BACKFILL_TIMEOUT_SECONDS", "0.08")
    monkeypatch.setattr(cache, "get_cached_segment", lambda *a: None)
    monkeypatch.setattr(cache, "save_segment_cache", lambda *a: None)

    backfill_started = Event()
    backfill_cancelled = Event()
    observed = {}
    rendered_starts = []

    def download(url, candidates, task_id, cancel_event=None, **kwargs):
        start = int(candidates[0]["start"])
        if start == 120:
            observed["cancel_event"] = cancel_event
            backfill_started.set()
            assert cancel_event is not None
            if cancel_event.wait(3.0):
                backfill_cancelled.set()
            return [{
                "video_path": None,
                "source_start": start,
                "source_end": start + 35,
                "error_code": "RATE_LIMITED",
                "error": "busy",
                "retryable": True,
            }]
        path = tmp_path / f"seg-{start}.mp4"
        path.write_bytes(b"mp4")
        return [{"video_path": str(path), "source_start": start, "source_end": start + 35}]

    monkeypatch.setattr(surgical, "surgical_download_video_youtube", download)

    def render(clip, clip_index, **kw):
        start = int(clip["start"])
        if start == 10:
            return None
        rendered_starts.append(start)
        return {"file_path": f"{clip_index}.mp4"}

    started = time.monotonic()
    result = render_batch(render, count=2)
    elapsed = time.monotonic() - started

    assert backfill_started.is_set()
    assert observed["cancel_event"].is_set()
    assert backfill_cancelled.wait(1.0)
    assert elapsed < 2.0
    assert rendered_starts == [60]
    assert [c["start"] for c in result["clips"]] == [60]
