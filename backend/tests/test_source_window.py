from types import SimpleNamespace
import wave
from pathlib import Path
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from backend.pipeline.moment_detector import Moment
from backend.pipeline.source_window import constrain_pick, focus_source, parse_window, youtube_id
from backend.routers import youtube_router as router


@pytest.mark.parametrize("selection", [{"source_window": [2, 4]}, {"source_percent": [25, 50]}])
def test_whisper_only_receives_range_and_restores_absolute_words(tmp_path, monkeypatch, selection):
    from backend.pipeline import ingestion, moment_detector, transcript_fetcher
    source = tmp_path / "original.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(8 * 16000 * 2))
    monkeypatch.setattr(moment_detector, "_try_ytdlp_transcript", lambda *args: None)
    monkeypatch.setattr(moment_detector, "_try_monid_transcript", lambda *args: None)
    monkeypatch.setattr(ingestion, "get_video_duration", lambda path: 8)
    paths = []

    def recognize(path, *args):
        paths.append(Path(path))
        assert isinstance(path, transcript_fetcher._PremiumYouTubeAudio)
        with wave.open(path, "rb") as audio:
            assert audio.getnframes() == 32000
        return {"segments": [{"start": 0.1, "end": 1.4, "text": "hello",
                              "words": [{"start": 0.2, "end": 0.7, "word": "hello"}]}]}

    monkeypatch.setattr(transcript_fetcher, "_try_whisper_transcript", recognize)
    original = transcript_fetcher._PremiumYouTubeAudio(str(source))
    _, info = moment_detector.detect_moments("url", "task", precomputed_audio_path=original,
                                            max_source_duration_s=2, **selection)
    assert info["duration_s"] == 8
    segment = info["transcript"]["segments"][0]
    assert segment["start"] == 2.1 and segment["words"][0]["end"] == 2.7
    assert source.exists() and not paths[0].exists()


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
