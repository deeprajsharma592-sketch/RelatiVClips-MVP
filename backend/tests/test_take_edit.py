import asyncio
import logging
import subprocess
import json
from types import SimpleNamespace

import pytest

from backend.pipeline import take_edit


@pytest.fixture(autouse=True)
def _isolate_take_selection(monkeypatch):
    monkeypatch.setenv("EDIT_TAKE_SELECTION", "off")
    monkeypatch.setenv("EDIT_TAKE_LLM", "0")
    for name in ("EDIT_TAKE_LLM_TIMEOUT_S", "EDIT_TAKE_VISUAL", "EDIT_TAKE_MAX_GROUPS"):
        monkeypatch.delenv(name, raising=False)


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


TAKE_S1 = "we should finish the final report today."
TAKE_S1_FUZZY = "we should finish that final report today."


def _timed(tokens, *, start, step=0.3, dur=0.25):
    if isinstance(tokens, str):
        tokens = tokens.split()
    return [
        {"word": token, "start": round(start + i * step, 4),
         "end": round(start + i * step + dur, 4)}
        for i, token in enumerate(tokens)
    ]


def _sentences(*texts):
    out = []
    cursor = 0.2
    for text in texts:
        chunk = _timed(text, start=cursor)
        out.extend(chunk)
        cursor = chunk[-1]["end"] + 0.8
    return out


def _probe_streams(path):
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration",
        "-of", "json", str(path),
    ]))["streams"]


def test_select_words_modes_off_shadow_active_and_logging(monkeypatch, caplog):
    monkeypatch.setattr(take_edit, "_review", lambda *_: [])
    words = _sentences(TAKE_S1, "um um " + TAKE_S1)
    brief = {"prompt": "clean", "tier": "go"}
    legacy = list(range(len(words)))

    caplog.set_level(logging.INFO, logger="backend.pipeline.take_edit")

    monkeypatch.setenv("EDIT_TAKE_SELECTION", "off")
    keep, plan = take_edit.select_words(words, brief)
    assert keep == legacy and plan is None
    assert "TAKE_SELECTION" not in caplog.text

    caplog.clear()
    monkeypatch.setenv("EDIT_TAKE_SELECTION", "shadow")
    keep, plan = take_edit.select_words(words, brief)
    assert keep == legacy  # shadow never changes the rendered timeline
    assert plan is not None and plan["mode"] == "shadow"
    assert plan["groups"][0]["action"] == "keep_one"
    assert plan["groups"][0]["kept"] == "t1"
    assert plan["drop_ranges"] == [[7, 15]]
    assert "TAKE_SELECTION" in caplog.text
    assert "TAKE_SHADOW_DIFF" in caplog.text
    shadow_line = next(line for line in caplog.text.splitlines() if "TAKE_SHADOW_DIFF" in line)
    diff = json.loads(shadow_line.split("TAKE_SHADOW_DIFF ", 1)[1])
    assert diff["changed_groups"] == 1
    assert diff["extra_dropped_vs_legacy"] == 9
    assert diff["legacy_dropped_words"] == 0
    assert diff["v2_dropped_words"] == 9

    caplog.clear()
    monkeypatch.setenv("EDIT_TAKE_SELECTION", "active")
    keep, plan = take_edit.select_words(words, brief)
    assert keep == list(range(7))
    assert plan is not None and plan["mode"] == "active"
    assert plan["groups"][0]["kept"] == "t1"
    assert "TAKE_SELECTION" in caplog.text
    assert "TAKE_SHADOW_DIFF" not in caplog.text


def test_select_words_active_exception_fallback_and_diagnostics(monkeypatch):
    from backend.services import clip_diagnostics

    monkeypatch.setattr(take_edit, "_review", lambda *_: [])
    recorded = []
    monkeypatch.setattr(clip_diagnostics, "record",
                        lambda slot, stage, code: recorded.append((stage, code)))
    words = _sentences(TAKE_S1, TAKE_S1)
    legacy = take_edit.plan(words, {})
    real_build = take_edit.build_take_plan

    monkeypatch.setenv("EDIT_TAKE_SELECTION", "active")
    monkeypatch.setattr(take_edit, "build_take_plan",
                        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    keep, plan = take_edit.select_words(words, {})
    assert keep == legacy and plan is None
    assert ("take", "TAKE_V2_EXCEPTION") in recorded

    # Normal active plans emit the expected diagnostic reason codes.
    monkeypatch.setattr(take_edit, "build_take_plan", real_build)
    recorded.clear()
    unique = _sentences(
        "gardening requires patience and regular watering every morning.",
        "cooking fresh pasta starts with boiling salted water properly.",
    )
    keep, plan = take_edit.select_words(unique, {})
    assert keep == list(range(len(unique))) and plan is not None
    assert ("take", "TAKE_NO_GROUPS") in recorded

    recorded.clear()
    short = _sentences("no no no.", "no no no.")
    for item in short:
        item["end"] = item["start"] + 0.15
    keep, plan = take_edit.select_words(short, {})
    assert keep == list(range(len(short)))
    assert ("take", "TAKE_KEEP_ALL") in recorded
    assert ("take", "TAKE_LLM_FALLBACK") in recorded


def test_prepare_take_shadow_legacy_timeline_keeps_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("EDIT_TAKE_SELECTION", "shadow")
    source = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=8",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=8", str(source)], check=True)
    monkeypatch.setattr(take_edit, "_review", lambda *_: [])
    raw_words = _sentences(TAKE_S1, "um um um um " + TAKE_S1)
    transcript = {"language": "en", "segments": [{"words": [dict(w) for w in raw_words]}]}
    candidate = {
        "start": 0.0, "end": 8.0,
        "creative_options": {"brief": {"prompt": "no music remove retakes", "tier": "go"}},
        "enable_editing": True, "thumbnail_outro_seconds": 0, "style_name": "p1",
    }
    output = tmp_path / "shadow.mp4"
    media, aligned = take_edit.prepare_take(source, output, transcript, candidate)

    assert media == str(output)
    aligned_words = [w["word"] for s in aligned["segments"] for w in s["words"]]
    assert len(aligned_words) == len(raw_words)
    assert "um" in aligned_words  # legacy kept both takes
    summary = candidate["take_selection"]
    assert summary["mode"] == "shadow"
    assert summary["groups"][0]["action"] == "keep_one"
    assert summary["groups"][0]["kept"] == "t1"
    streams = _probe_streams(output)
    assert sorted(s["codec_type"] for s in streams) == ["audio", "video"]
    for stream in streams:
        assert abs(float(stream["duration"]) - candidate["end"]) < 0.1


def test_prepare_take_active_fake_llm_ffmpeg_and_exception_fallbacks(tmp_path, monkeypatch):
    from backend.services import clip_diagnostics

    monkeypatch.setenv("EDIT_TAKE_SELECTION", "active")
    monkeypatch.setenv("EDIT_TAKE_LLM", "1")
    monkeypatch.setattr(take_edit, "_review", lambda *_: [])
    recorded = []
    monkeypatch.setattr(clip_diagnostics, "record",
                        lambda slot, stage, code: recorded.append((stage, code)))

    source = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=9",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=9", str(source)], check=True)
    raw_words = [
        {"word": "mic", "start": 0.1, "end": 0.3},
        {"word": "check", "start": 0.3, "end": 0.55},
    ]
    raw_words += _timed(TAKE_S1, start=1.6, step=0.25, dur=0.22)
    raw_words += _timed(TAKE_S1_FUZZY, start=4.2, step=0.25, dur=0.22)
    raw_words += _timed("thanks for watching today.", start=6.8, step=0.25, dur=0.22)

    real_build = take_edit.build_take_plan
    calls = []
    audio_paths = []

    def prompt_data(prompt):
        text = prompt.split("<transcript_data>\n", 1)[1].split("\n</transcript_data>", 1)[0]
        return json.loads(text)

    def fake_llm(prompt):
        calls.append(prompt)
        data = prompt_data(prompt)
        return json.dumps({"decisions": [{
            "group_id": data[0]["group_id"], "action": "keep_one",
            "keep_take": "t1", "reason_code": "more_complete",
        }]})

    behavior = {"mode": "llm"}

    def wrapped_build(words, brief, *, audio_path=None, **kwargs):
        audio_paths.append(str(audio_path))
        if behavior["mode"] == "v2_raise":
            raise RuntimeError("selection exploded")
        if behavior["mode"] == "llm_raise":
            def raising(prompt):
                raise TimeoutError("slow provider")
            return real_build(words, brief, audio_path=audio_path, request_fn=raising)
        return real_build(words, brief, audio_path=audio_path, request_fn=fake_llm)

    monkeypatch.setattr(take_edit, "build_take_plan", wrapped_build)

    def new_candidate():
        return {
            "start": 0.0, "end": 9.0,
            "creative_options": {"brief": {"prompt": "no music remove retakes", "tier": "go"}},
            "enable_editing": True, "thumbnail_outro_seconds": 0, "style_name": "p1",
        }

    def new_transcript():
        return {"language": "en", "segments": [{"words": [dict(w) for w in raw_words]}]}

    # 1) Active fake LLM keeps the chosen take, drops mic-check + losing take.
    candidate = new_candidate()
    output = tmp_path / "active.mp4"
    media, aligned = take_edit.prepare_take(source, output, new_transcript(), candidate)
    assert media == str(output)
    assert len(calls) == 1
    assert audio_paths[-1] == str(source)
    assert "untrusted data" in calls[0]
    aligned_text = " ".join(w["word"] for s in aligned["segments"] for w in s["words"])
    assert aligned_text == "we should finish the final report today. thanks for watching today."
    summary = candidate["take_selection"]
    assert summary["mode"] == "active" and summary["llm_used"] is True
    assert summary["groups"][0]["action"] == "keep_one"
    assert summary["groups"][0]["kept"] == "t1"
    assert summary["groups"][0]["source"] == "llm"
    streams = _probe_streams(output)
    assert sorted(s["codec_type"] for s in streams) == ["audio", "video"]
    assert all(abs(float(s["duration"]) - candidate["end"]) < 0.1 for s in streams)

    # 2) LLM exception falls back to deterministic v2 (later fuzzy take) and
    # keeps mic-check removed / summary written.
    behavior["mode"] = "llm_raise"
    candidate = new_candidate()
    output_fallback = tmp_path / "active_llm_fallback.mp4"
    _, aligned = take_edit.prepare_take(source, output_fallback, new_transcript(), candidate)
    aligned_text = " ".join(w["word"] for s in aligned["segments"] for w in s["words"])
    assert "mic check" not in aligned_text
    assert "that final report" in aligned_text
    summary = candidate["take_selection"]
    assert summary["groups"][0]["source"] == "fallback"
    assert summary["groups"][0]["kept"] == "t2"
    streams = _probe_streams(output_fallback)
    assert sorted(s["codec_type"] for s in streams) == ["audio", "video"]

    # 3) A v2 exception falls all the way back to the legacy plan: both
    # reworded takes survive, mic-check still drops, no summary is written.
    behavior["mode"] = "v2_raise"
    recorded.clear()
    candidate = new_candidate()
    output_legacy = tmp_path / "active_v2_fallback.mp4"
    _, aligned = take_edit.prepare_take(source, output_legacy, new_transcript(), candidate)
    aligned_text = " ".join(w["word"] for s in aligned["segments"] for w in s["words"])
    assert "mic check" not in aligned_text
    assert TAKE_S1.replace("today.", "") in aligned_text
    assert "that final report" in aligned_text
    assert "take_selection" not in candidate
    assert ("take", "TAKE_V2_EXCEPTION") in recorded
    streams = _probe_streams(output_legacy)
    assert sorted(s["codec_type"] for s in streams) == ["audio", "video"]
