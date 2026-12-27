import asyncio
import subprocess
import json
from types import SimpleNamespace

import pytest

from backend.pipeline import take_edit


def test_take_keeps_final_read_and_conclusion():
    words = [{"word": t} for t in "hello mic test one here is my story here is my story it ends well".split()]
    keep = take_edit.plan(words, {}, lambda *_: [])
    assert keep == list(range(8, 15))


def test_review_rejects_overcut():
    words = [{"word": t} for t in "we left early and came back late".split()]
    assert take_edit.plan(words, {}, lambda *_: [[0, 6]]) == list(range(7))
    assert take_edit.plan(words, {}, lambda *_: [[1, 2]]) == [0, 3, 4, 5, 6]


@pytest.mark.parametrize("youtube", [False, True])
def test_edit_worker_one_retimed_movie(tmp_path, monkeypatch, youtube):
    from backend import worker
    from backend.pipeline import renderer
    from backend.services import transcription, worker_media
    from backend.utils import residential_downloader

    source = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", str(source)], check=True)
    words = [{"word": w, "start": t, "end": t+.25} for w,t in zip(
        "mic check here is the beginning and the ending".split(), [.1,.4,1,1.3,1.6,1.9,4.6,4.9,5.2])]
    monkeypatch.setattr(transcription, "transcribe", lambda *a, **kw: {"segments": [{"words": words}]})
    monkeypatch.setattr(worker_media, "hydrate_source", lambda *a: str(source))
    monkeypatch.setattr(residential_downloader, "download_video",
                        lambda _, target: __import__("pathlib").Path(target).write_bytes(source.read_bytes()))
    monkeypatch.setattr(take_edit, "_review", lambda *_: [])

    def render(video_path, clip, **kwargs):
        streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                            "stream=duration", "-of", "json", video_path]))["streams"]
        assert len(streams) == 2
        assert all(abs(float(s["duration"])-clip["end"]) < .055 for s in streams)
        assert 2 < clip["end"] < 3
        assert [w["word"] for w in clip["words"]] == "here is the beginning and the ending".split()
        assert clip["words"][-1]["end"] < clip["end"]
        return {"remotion_rendered": True, "file_path": "finished.mp4"}

    monkeypatch.setattr(renderer, "render_clip", render)
    options = {"youtube": youtube, "creative_options": {"brief": {"tier": "go", "prompt": "edit"}}}
    claim = SimpleNamespace(kind="edit", task_id="test", source="url",
                            payload={"source_key": None if youtube else "upload", "options": options})
    result = asyncio.run(worker._orchestrate(claim, lambda *a, **kw: None, None))
    assert result == [{"remotion_rendered": True, "file_path": "finished.mp4", "viral_title": "Finished edit"}]


def test_go_review_uses_configured_1214(monkeypatch):
    from backend.pipeline import edit_profiles
    monkeypatch.setenv("EDIT_GO_API_KEY", "fake")
    monkeypatch.setenv("EDIT_GO_MODEL", "deepseek-v4.1-flash-1214")
    def fake(profile, effort):
        assert profile.model == "deepseek-v4.1-flash-1214"
        assert effort == "high"
        return lambda prompt: '{"remove":[[1,2]]}'
    monkeypatch.setattr(edit_profiles.EditModelProfile, "request_fn", fake)
    assert take_edit._review("I said ten actually twenty".split(), {"tier": "go", "effort": "high"}) == [[1, 2]]


def test_upload_admission_is_edit_only(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock
    from backend.services import edit_jobs
    from backend.pipeline import ingestion
    monkeypatch.setattr(edit_jobs, "TEMP_DIR", tmp_path)
    upload = tmp_path / "uploads" / "owner_take.mp4"
    upload.parent.mkdir()
    upload.touch()
    monkeypatch.setattr(edit_jobs.dispatch, "role", lambda: "api")
    monkeypatch.setattr(ingestion, "get_video_duration", lambda _: 45)
    monkeypatch.setattr(edit_jobs.worker_media, "stage_source", lambda *_: "staged")
    async def admit(*args, **kw):
        assert kw["kind"] == "edit" and kw["clip_count"] == 1
        assert kw["options"]["creative_options"]["brief"]["prompt"] == "clean"
        return SimpleNamespace(task_id=kw["task_id"])
    monkeypatch.setattr(edit_jobs.dispatch, "admit", admit)
    asyncio.run(edit_jobs.submit_edit({"file_path": str(upload), "brief": {"prompt": "clean"}},
                SimpleNamespace(id="owner", email="user@example.com", is_admin=True), AsyncMock()))
