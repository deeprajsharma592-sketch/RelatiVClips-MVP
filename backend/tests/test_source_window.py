from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from backend.pipeline.moment_detector import Moment
from backend.pipeline.source_window import constrain_pick, focus_source, parse_window, youtube_id
from backend.routers import youtube_router as router


@pytest.mark.parametrize("payload", [{"start_sec": 1}, {"start_sec": -1, "end_sec": 2},
                                    {"start_sec": 2, "end_sec": 2}, {"start_sec": True, "end_sec": 3}])
def test_invalid_window(payload):
    with pytest.raises(ValueError):
        parse_window(payload)


def test_only_selected_chapter_reaches_selector():
    moments = [Moment(1, 0, 20, "density", 1, "before")]
    info = {"duration_s": 120, "transcript": {"text": "before inside after", "segments": [
        {"start": 2, "end": 10, "text": "before"},
        {"start": 58, "end": 85, "text": "inside"},
        {"start": 91, "end": 120, "text": "after"},
    ]}}
    chosen, filtered = focus_source(moments, info, (60, 90))
    assert filtered["transcript"]["text"] == "inside"
    assert filtered["transcript"]["segments"][0]["start"] == 60
    assert chosen and all(60 <= m.start < m.end <= 90 for m in chosen)
    assert constrain_pick(20, 70, (60, 90)) == (60, 70)
    assert constrain_pick(95, 115, (60, 90)) is None
    assert constrain_pick(60, 120, (60, 90)) == (60, 90)
    assert info["transcript"]["segments"][1]["start"] == 58


def test_matching_legacy_folder():
    assert youtube_id("YouTube [universal]: https://youtu.be/abcdefghijk?t=4") == youtube_id(
        "https://www.youtube.com/watch?v=abcdefghijk") == "abcdefghijk"


@pytest.mark.asyncio
async def test_unavailable_folder_rejected_before_reserving():
    session = AsyncMock()
    session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await router.process_youtube_url({"url": "https://youtu.be/abcdefghijk", "folder_task_id": "old"},
                                         user=SimpleNamespace(id="owner"), session=session)
    assert error.value.status_code == 422
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_submission_forwards_folder_and_bounds(monkeypatch):
    from backend.services import dispatch
    monkeypatch.setattr(dispatch, "role", lambda: "api")
    admit = AsyncMock(return_value="ok")
    monkeypatch.setattr(dispatch, "admit", admit)
    session = AsyncMock()
    session.scalar.return_value = SimpleNamespace(url="YouTube [universal]: https://youtu.be/12345678901")
    await router.process_youtube_url({"url": "https://youtube.com/watch?v=abcdefghijk", "folder_task_id": "old",
                                      "start_sec": 75, "end_sec": 200},
                                     user=SimpleNamespace(id="owner"), session=session)
    options = admit.await_args.kwargs["options"]["creative_options"]
    assert options["folder_task_id"] == "old"
    assert options["source_window"] == (75, 200)


@pytest.mark.asyncio
async def test_vault_reloads_complete_folder_across_batch_limit():
    from datetime import datetime, timedelta
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from backend.database.models import Base, TaskModel, ClipModel
    from backend.database.repository import TaskRepository

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all, tables=[TaskModel.__table__, ClipModel.__table__])
    async with async_sessionmaker(engine)() as session:
        for i, (task_id, owner, parent) in enumerate([
            ("first", "owner", None), ("other", "owner", None),
            ("second", "owner", "first"), ("unrelated", "other", None),
        ]):
            session.add(TaskModel(task_id=task_id, url="https://youtu.be/abcdefghijk",
                                  created_at=datetime.now() + timedelta(seconds=i), user_id=owner,
                                  folder_task_id=parent, status="complete"))
        await session.commit()
        rows = await TaskRepository.get_vault_for_user(session, "owner", limit=1)
        assert [t.task_id for t in rows] == ["second", "first"]
    await engine.dispose()


def test_preview_samples_real_storyboard_frames(monkeypatch):
    import json
    data = {"duration": 100, "title": "Test", "formats": [{
        "protocol": "mhtml", "rows": 2, "columns": 5, "fps": 0.1,
        "fragments": [{"url": "https://i.ytimg.com/sb/abcdefghijk/0.jpg"}],
    }]}
    monkeypatch.setattr(router.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=json.dumps(data)))
    preview = router._source_preview("abcdefghijk")
    assert preview["duration"] == 100
    assert [(f["x"], f["y"]) for f in preview["frames"]] == [(i % 5, i // 5) for i in range(10)]


def test_relative_trim():
    from backend.pipeline.source_window import parse_percent, resolve_percent
    bounds = parse_percent({"start_percent": 20, "end_percent": 75})
    assert resolve_percent(bounds, 600) == (120, 450)
    for invalid in ({"end_percent": 110}, {"start_percent": 80}, {"start_sec": 1}):
        with pytest.raises(ValueError):
            parse_percent({"start_percent": 20, "end_percent": 75, **invalid})


@pytest.mark.asyncio
@pytest.mark.parametrize("options,allowed", [
    ({"source_window": [1200, 4200]}, True),  # 50 minutes of an 80.3-minute video
    ({"source_window": [1200, 4800]}, True),
    ({"source_window": [1200, 4801]}, False),
    ({"source_percent": [25, 85]}, True),
    ({"source_percent": [5, 95]}, False),
    ({}, False),
])
async def test_plan_limit_applies_to_selection(monkeypatch, options, allowed):
    moments = [Moment(i, t, t + 20, "density", 1, "speech")
               for i, t in enumerate([10, 1800, 4800])]
    info = {"duration_s": 4818, "source": "captions", "transcript": {"segments": [
        {"start": m.start, "end": m.end, "text": str(m.start)} for m in moments
    ]}}
    monkeypatch.setattr("backend.pipeline.moment_detector.detect_moments", lambda **kw: (moments, info))
    monkeypatch.setattr(router.task_store, "update_task", lambda *args, **kw: None)
    monkeypatch.setattr(router, "_run_moment_pipeline", lambda **kw: kw)
    job = router.run_youtube_orchestrator(
        "test", "https://youtu.be/abcdefghijk", lambda *args, **kw: None,
        max_source_duration_s=3600, creative_options=options,
    )
    if not allowed:
        with pytest.raises(RuntimeError, match="SOURCE_TOO_LONG"):
            await job
        return
    result = await job
    assert [m.start for m in result["moments"]] == [1800]
    assert result["info"]["transcript"]["text"] == "1800"
    assert result["video_duration_s"] == 4818


@pytest.mark.asyncio
async def test_26_minutes_of_79_from_submission_to_selector(monkeypatch):
    import json
    from backend.services import dispatch

    monkeypatch.setattr(dispatch, "role", lambda: "api")
    admit = AsyncMock(return_value="ok")
    monkeypatch.setattr(dispatch, "admit", admit)
    url = "https://youtu.be/abcdefghijk"
    await router.process_youtube_url(
        {"url": url, "start_sec": 3000, "end_sec": 4560},
        user=SimpleNamespace(id="owner"), session=AsyncMock(),
    )
    payload = json.loads(json.dumps(admit.await_args.kwargs))
    assert payload["duration_s"] == 26 * 60
    options = payload["options"]["creative_options"]
    info = {"duration_s": 79 * 60, "source": "captions", "transcript": {"segments": [
        {"start": t, "end": t + 10, "text": str(t)} for t in [60, 3100, 4600]
    ]}}
    monkeypatch.setattr("backend.pipeline.moment_detector.detect_moments", lambda **kw: ([], info))
    monkeypatch.setattr(router.task_store, "update_task", lambda *args, **kw: None)
    monkeypatch.setattr(router, "_run_moment_pipeline", lambda **kw: kw)
    result = await router.run_youtube_orchestrator(
        "test", url, lambda *args, **kw: None, max_source_duration_s=3600, creative_options=options,
    )
    assert result["info"]["transcript"]["text"] == "3100"
    assert all(3000 <= m.start < m.end <= 4560 for m in result["moments"])


@pytest.mark.parametrize("duration,window,allowed", [
    (4816, (2390, 3913), True),   # 80m video, 25m 23s selection
    (4744, (1680, 3360), True),   # 79m video, 28m selection
    (7200, (600, 3600), True),    # 120m video, 50m selection
    (7200, (1200, 4800), True),   # 120m video, exact 60m selection
    (7200, (1200, 4860), False),  # 120m video, 61m selection
    (4816, None, False),          # 80m video without selection
])
def test_captions_path_enforces_range_limit_and_stays_inside_window(duration, window, allowed):
    from backend.pipeline import moment_detector

    segments = [
        {"start": 30.0, "end": 45.0, "text": "Early viral opener 100% unbelievable! Wait what?!"},
        {"start": 100.0, "end": 120.0, "text": "More early chatter right here with exclamation!"},
    ]
    if window:
        mid = (window[0] + window[1]) / 2
        segments.append({"start": mid, "end": mid + 25.0, "text": "Inside selection hook? Nobody expected 500x results!"})
    transcript = {"duration_s": float(duration), "segments": segments}
    call = lambda: moment_detector.detect_moments(
        "https://www.youtube.com/watch?v=9PbHCVmw7nE", "cap-task",
        precomputed_transcript=transcript, max_source_duration_s=3600, source_window=window,
    )
    if not allowed:
        with pytest.raises(RuntimeError, match="SOURCE_TOO_LONG"):
            call()
        return
    moments, info = call()
    assert info["duration_s"] == float(duration)
    assert moments and all(window[0] <= m.start < m.end <= window[1] for m in moments)
    assert all(s["start"] >= window[0] and s["end"] <= window[1] for s in info["transcript"]["segments"])


def test_premium_whisper_fallback_downloads_only_selected_window_and_restores_times(monkeypatch, tmp_path):
    """Trimming a >60 min video to 50m–70m downloads only that 20m slice and keeps absolute timestamps."""
    from backend.pipeline import ingestion, moment_detector, transcript_fetcher
    from backend.utils import residential_downloader

    monkeypatch.setattr("backend.pipeline.cache.CACHE_DIR", tmp_path)
    excerpt_file = tmp_path / "excerpt.wav"
    excerpt_file.write_bytes(b"RIFF" + b"\x00" * 2048)

    download_calls = []

    def fake_download_audio(url, task_id, log, *, start=None, end=None):
        download_calls.append((start, end))
        return transcript_fetcher._PremiumYouTubeAudio(str(excerpt_file))

    monkeypatch.setattr(residential_downloader, "pipeline_role", lambda: "premium")
    monkeypatch.setattr(moment_detector, "_try_ytdlp_transcript", lambda *a, **kw: None)
    monkeypatch.setattr(moment_detector, "_download_audio", fake_download_audio)
    monkeypatch.setattr(ingestion, "get_video_duration", lambda path: 1200.0)
    monkeypatch.setattr(
        transcript_fetcher,
        "_try_whisper_transcript",
        lambda path, task_id, log: {
            "source": "runpod",
            "segments": [
                {
                    "start": 10.0,
                    "end": 45.0,
                    "text": "This moment happens right after the fifty minute mark.",
                    "words": [{"word": "This", "start": 10.0, "end": 10.5}],
                }
            ],
        },
    )

    moments, info = moment_detector.detect_moments(
        "https://www.youtube.com/watch?v=9PbHCVmw7nE",
        "task-long-trim",
        max_source_duration_s=3600,
        source_window=(3000, 4200),
    )
    assert download_calls == [(3000, 4200)]
    assert info["source"] == "whisper"
    assert "audio_path" not in info
    seg = info["transcript"]["segments"][0]
    assert seg["start"] == 3010.0 and seg["end"] == 3045.0
    assert seg["words"][0]["start"] == 3010.0
    assert moments and all(3000.0 <= m.start < m.end <= 4200.0 for m in moments)

    # A selection longer than the plan limit must be rejected BEFORE downloading.
    download_calls.clear()
    import pytest
    with pytest.raises(RuntimeError, match="SOURCE_TOO_LONG"):
        moment_detector.detect_moments(
            "https://www.youtube.com/watch?v=9PbHCVmw7nE",
            "task-too-long",
            max_source_duration_s=3600,
            source_window=(0, 4200),
        )
    assert download_calls == []


@pytest.mark.parametrize("role", ["free", "premium"])
def test_range_cache_and_percent_resolution(monkeypatch, tmp_path, role):
    from backend.pipeline import moment_detector as detector, transcript_fetcher
    from backend.utils import residential_downloader
    monkeypatch.setattr("backend.pipeline.cache.CACHE_DIR", tmp_path)
    monkeypatch.setattr(residential_downloader, "pipeline_role", lambda: role)
    monkeypatch.setattr(detector, "_try_ytdlp_transcript", lambda *a: None)
    monkeypatch.setattr(detector, "_try_monid_transcript", lambda *a: None)
    monkeypatch.setattr("backend.pipeline.ingestion.get_video_duration", lambda path: 600)
    downloads = []

    def download(url, task_id, log, *, start, end):
        downloads.append((start, end))
        return str(tmp_path / "audio.wav")

    monkeypatch.setattr(detector, "_download_audio", download)
    monkeypatch.setattr(transcript_fetcher, "_try_whisper_transcript", lambda *a: {
        "segments": [{"start": 10, "end": 40, "text": "This is the selected moment."}]})
    for pct in [(50, 60), (50, 60), (60, 70)]:
        _, info = detector.detect_moments("url", "task", source_percent=pct, duration_lookup=lambda: 6000)
        assert info["duration_s"] == 6000
        assert info["transcript"]["segments"][0]["start"] == 60 * pct[0] + 10
    assert downloads == [(3000, 3600), (3600, 4200)]


@pytest.mark.asyncio
async def test_local_range_admission(monkeypatch, tmp_path):
    from backend.routers import local_router as local
    from backend.services import dispatch, worker_media
    monkeypatch.setattr(local, "TEMP_DIR", tmp_path)
    path = tmp_path / "uploads" / "owner_video.mp4"
    path.parent.mkdir()
    path.touch()
    monkeypatch.setattr("backend.pipeline.ingestion.get_video_duration", lambda _: 7200)
    monkeypatch.setattr(local, "source_limit_seconds", lambda *a, **kw: 1800)
    monkeypatch.setattr(local, "effective_plan_tier", lambda _: "free")
    monkeypatch.setattr(local, "_create_source_thumbnail", lambda *a: None)
    monkeypatch.setattr(dispatch, "role", lambda: "api")
    monkeypatch.setattr(worker_media, "stage_source", lambda *a: "key")
    admit = AsyncMock(side_effect=lambda *a, **kw: SimpleNamespace(task_id=kw["task_id"]))
    monkeypatch.setattr(dispatch, "admit", admit)
    user = SimpleNamespace(id="owner", is_admin=False, email="owner@example.invalid")
    for end in (2999, 7201, 5000, 4200):
        request = local.LocalProcessRequest(file_path=str(path), start_sec=3000, end_sec=end)
        if end != 4200:
            with pytest.raises(HTTPException):
                await local.process_local_video(request, user, AsyncMock())
            admit.assert_not_awaited()
        else:
            await local.process_local_video(request, user, AsyncMock())
    assert admit.await_args.kwargs["duration_s"] == 1200
    assert admit.await_args.kwargs["options"]["source_window"] == (3000, 4200)


def test_local_energy_and_render_use_selected_audio_and_absolute_bounds(monkeypatch, tmp_path):
    import wave
    import shutil
    from backend.pipeline import orchestrator as orch
    from backend.utils.config import FFMPEG_PATH
    if not shutil.which(FFMPEG_PATH):
        pytest.skip("Requires FFmpeg")
    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes(b"\x00\x00" * 32000 + b"\x01\x02" * 48000 + b"\x00\x00" * 16000)

    def analyze(path, progress):
        with wave.open(path) as audio:
            assert audio.getnframes() == 48000
            assert audio.readframes(1) == b"\x01\x02"
        return {"peaks": [{"timestamp": 1}]}

    monkeypatch.setattr(orch.rag_store, "init_rag_store", lambda: None)
    monkeypatch.setattr(orch, "_run_stage_2_energy", analyze)
    monkeypatch.setattr(orch, "_run_stage_3_hooks", lambda *a, **kw: {"candidates": [{"start": 0, "end": 2}]})
    monkeypatch.setattr(orch, "_run_stage_6_taste_select", lambda *a, **kw: [{"start": 0, "end": 8}])
    monkeypatch.setattr(orch, "_run_stage_8_render", lambda clips, *a, **kw: clips)
    result = orch.run_new_pipeline(str(source), audio_path=str(source), stages=[2, 3, 6, 8], source_window=(2, 5))
    assert result["hooks"][0]["start"] == 2 and result["hooks"][0]["end"] == 4
    assert result["clips"][0]["start"] == 2 and result["clips"][0]["end"] == 5
    assert result["clips"][0]["creative_options"]["source_window"] == (2, 5)


def test_shift_transcript_moves_every_timestamp_once():
    from backend.pipeline.source_window import shift_transcript

    original = {
        "segments": [
            {"start": 0.0, "end": 2.5, "text": "hi",
             "words": [{"start": 0.1, "end": 0.4, "word": "hi"}]},
            {"start": 2.5, "end": 5.0, "text": "there"},
        ],
        "words": [{"start": 0.1, "end": 0.4, "word": "hi"}],
        "text": "hi there",
    }
    shifted = shift_transcript(original, 600)
    assert shifted["segments"][0]["start"] == 600.0
    assert shifted["segments"][0]["end"] == 602.5
    assert shifted["segments"][0]["words"][0]["start"] == 600.1
    assert shifted["segments"][1]["end"] == 605.0
    assert shifted["words"][0]["start"] == 600.1
    assert shifted["text"] == "hi there"
    # The source transcript is not mutated and can be shifted only once.
    assert original["segments"][0]["start"] == 0.0
    assert shift_transcript(shifted, 0) is shifted


def test_shift_transcript_keeps_missing_bounds():
    from backend.pipeline.source_window import shift_transcript

    shifted = shift_transcript({"segments": [{"text": "no timing"}]}, 42)
    assert shifted["segments"][0] == {"text": "no timing"}


def test_slice_transcript_tolerates_boundary_rounding_and_restore_guards_missing_keys():
    from backend.pipeline.source_window import restore_source_times, slice_transcript

    transcript = {
        "segments": [
            {
                "start": 59.95,
                "end": 90.05,
                "text": "first middle last",
                "words": [
                    {"word": "outside", "start": 58.0, "end": 58.5},
                    {"word": "first", "start": 59.95, "end": 60.4},
                    {"word": "middle", "start": 70.0, "end": 70.5},
                    {"word": "last", "start": 89.6, "end": 90.05},
                    {"word": "after", "start": 91.0, "end": 91.5},
                ],
            }
        ]
    }
    sliced = slice_transcript(transcript, 60.0, 90.0)
    assert len(sliced["segments"]) == 1
    words = sliced["segments"][0]["words"]
    assert [w["word"] for w in words] == ["first", "middle", "last"]
    assert words[0]["start"] == 60.0
    assert words[-1]["end"] == 90.0

    restored = restore_source_times({"segments": [{"text": "no timing"}]}, 100.0, 200.0)
    assert restored["segments"][0] == {"text": "no timing"}


def test_windowed_download_does_not_fabricate_phantom_duration(monkeypatch, tmp_path):
    """When end_sec exceeds actual video length and source_seconds==0, use window[0]+extract_duration."""
    from backend.pipeline import ingestion, moment_detector, transcript_fetcher
    from backend.utils import residential_downloader

    monkeypatch.setattr("backend.pipeline.cache.CACHE_DIR", tmp_path)
    excerpt_file = tmp_path / "short_excerpt.wav"
    excerpt_file.write_bytes(b"RIFF" + b"\x00" * 2048)

    monkeypatch.setattr(residential_downloader, "pipeline_role", lambda: "premium")
    monkeypatch.setattr(moment_detector, "_try_ytdlp_transcript", lambda *a, **kw: None)
    monkeypatch.setattr(
        moment_detector,
        "_download_audio",
        lambda *a, **kw: transcript_fetcher._PremiumYouTubeAudio(str(excerpt_file)),
    )
    # Requested 100..3000 on a 600s video -> extracted audio is 500s
    monkeypatch.setattr(ingestion, "get_video_duration", lambda path: 500.0)
    monkeypatch.setattr(
        transcript_fetcher,
        "_try_whisper_transcript",
        lambda path, task_id, log: {
            "source": "runpod",
            "segments": [{"start": 5.0, "end": 40.0, "text": "Great moment inside the 10 minute video!"}],
        },
    )
    moments, info = moment_detector.detect_moments(
        "https://www.youtube.com/watch?v=9PbHCVmw7nE",
        "task-phantom",
        max_source_duration_s=3600,
        source_window=(100, 3000),
    )
    assert info["duration_s"] == 600.0
    assert moments and all(100.0 <= m.start < m.end <= 600.0 for m in moments)


def test_captions_path_enriches_true_duration_before_last_segment_fallback(monkeypatch):
    from backend.pipeline import moment_detector

    def fake_enrich(source, info):
        if not info.get("duration_s"):
            info["duration_s"] = 600.0

    monkeypatch.setattr(moment_detector, "_enrich_youtube_metadata", fake_enrich)
    transcript = {
        "segments": [
            {"start": 10.0, "end": 40.0, "text": "Opening segment with speech."},
            {"start": 400.0, "end": 430.0, "text": "Final speech before silent music outro!"},
        ]
    }
    moments, info = moment_detector.detect_moments(
        "https://www.youtube.com/watch?v=9PbHCVmw7nE",
        "cap-enrich",
        precomputed_transcript=transcript,
        max_source_duration_s=3600,
        source_window=(350, 580),
    )
    assert info["duration_s"] == 600.0
    assert moments


def test_duration_lookup_sync_prefers_residential_preview(monkeypatch):
    from backend.services import youtube_preview

    monkeypatch.setattr(
        youtube_preview,
        "residential_preview_sync",
        lambda vid: {"video_id": vid, "duration": 740, "title": "T", "frames": []},
    )
    monkeypatch.setattr(router, "_source_preview", lambda *_: pytest.fail("should use residential first"))
    assert router._lookup_duration_sync("abcdefghijk") == 740


def test_ytdlp_server_stored_file_updates_media_start_after_slice(monkeypatch, tmp_path):
    import importlib.util
    import sys
    from pathlib import Path

    if "uvicorn" not in sys.modules:
        try:
            import uvicorn  # noqa: F401
        except ModuleNotFoundError:
            monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=lambda *a, **kw: None))

    server_path = Path(__file__).resolve().parents[1] / "ytdlp-server.py"
    spec = importlib.util.spec_from_file_location("ytdlp_server_mod", server_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    src_file = tmp_path / "window_source.mp4"
    src_file.write_bytes(b"\x00" * 4096)

    monkeypatch.setattr(mod, "TEMP_DIR", str(tmp_path))
    monkeypatch.setattr(mod, "_ytagent_source", lambda *a, **kw: (src_file, 580.0))

    def fake_slice(source, out_path, rel_start, rel_end, **kw):
        assert rel_start == 20.0
        assert rel_end == 80.0
        out_path.write_bytes(b"\x00" * 2048)
        return out_path

    monkeypatch.setattr(mod, "_slice_video", fake_slice)
    timings = {}
    path, cleanup = mod._stored_file(
        "https://www.youtube.com/watch?v=abcdefghijk",
        600.0,
        660.0,
        None,
        timings,
        allow_window=True,
    )
    try:
        assert path.exists()
        assert timings["source_kind"] == "window"
        assert timings["media_start"] == 600.0
    finally:
        if cleanup:
            mod._cleanup_dir(path.parent)
