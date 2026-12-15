"""No YouTube calls, paid models, real accounts, or live database required."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import json
import shutil
import subprocess

import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.models import Base, ClipModel, TaskModel, SocialAccountModel, ScheduledPostModel
from backend.database.repository import enqueue_youtube_auto_uploads
from backend.pipeline import copyright_check as checks, rights_media as media
from backend.routers import youtube_router as youtube
from backend.routers.feedback_router import ClaimReport, report_claim
from backend.services import dispatch
from backend.services.rights_review import source_context
from backend.utils.task_store import TaskStore

SOURCE = "https://youtu.be/abcdefghijk"
OWN = {"channel_id": "UC1"}
OPTIONS = {"copyright_check": True, "rights_context": {"channels": ["UC1"], "source_id": "abcdefghijk"}}


def story(length=80):
    return {"start": 100., "end": 100. + length, "thumbnail_outro_seconds": 4,
            "transcript": {"segments": [{"start": 145, "end": 155, "text": "We finished."},
                                        {"start": 156, "end": 158, "text": "And then"},
                                        {"start": 160, "end": 175, "text": "More."}]}}


@pytest.mark.parametrize("enabled", [None, False, True])
@pytest.mark.asyncio
async def test_only_opt_in_passes_server_owned_context(monkeypatch, enabled):
    from backend.services import rights_review
    admit = AsyncMock(return_value={})
    context = AsyncMock(return_value=OPTIONS["rights_context"])
    monkeypatch.setattr(rights_review, "source_context", context)
    monkeypatch.setattr(dispatch, "role", lambda: "api")
    monkeypatch.setattr(dispatch, "admit", admit)
    request = {"url": SOURCE, "rights_context": {"channels": ["fake"]}}
    if enabled is not None:
        request["copyright_check"] = enabled
    route = youtube.process_checked_youtube_url if enabled else youtube.process_youtube_url
    await route(request, SimpleNamespace(id="creator"), None)
    options = admit.await_args.kwargs["options"]["creative_options"]
    assert context.await_count == int(bool(enabled))
    assert options.get("rights_context") == (OPTIONS["rights_context"] if enabled else None)
    assert options.get("copyright_check") is (True if enabled else None)


@pytest.mark.parametrize("metadata,signal,hold", [
    (OWN, (None, 0, False), False),
    ({}, (None, 0, False), True),
    ({"channel_id": "UC2"}, (None, 0, False), True),
    ({**OWN, "title": "UFC 307 highlights"}, (None, 0, False), True),
    (OWN, (None, 0, True), True),
    (OWN, ("video", 1, False), True),
    (OWN, ("audio", 2, False), True),
])
def test_per_clip_risk_and_natural_ending(monkeypatch, metadata, signal, hold):
    monkeypatch.setattr(media, "scan", lambda *args: signal)
    clip = story()
    report = checks.prepare(clip, "source", 90, metadata, OPTIONS)
    assert report["hold"] is hold
    assert report["shortened"] is hold
    assert clip["end"] == (155 if hold else 180)
    if hold:
        assert clip["end"] - clip["start"] + clip["thumbnail_outro_seconds"] < 59
        assert clip["transcript"]["segments"][-1]["text"] == "We finished."


def test_missing_model_and_outro_budget(monkeypatch):
    def unavailable(*args):
        raise FileNotFoundError
    monkeypatch.setattr(media, "scan", unavailable)
    clip = story(57)
    report = checks.prepare(clip, "source", 90, OWN, OPTIONS)
    assert report["hold"] and clip["end"] == 157 and clip["thumbnail_outro_seconds"] == 1.75


def test_previous_report_only_affects_overlapping_moment(monkeypatch):
    monkeypatch.setattr(media, "scan", lambda *args: (None, 0, False))
    for end, hold in [(100, False), (105, True)]:
        context = {**OPTIONS["rights_context"], "claims": [[90, end]]}
        assert checks.prepare(story(), "source", 90, OWN, {"rights_context": context})["hold"] is hold


def test_fingerprints_short_excerpt_and_nonmatch():
    rng = np.random.default_rng(42)
    audio = rng.standard_normal(80000)
    frames = rng.integers(0, 256, 720, dtype=np.uint8)
    ref = media.fingerprints(audio, frames)
    query = media.fingerprints(audio[16000:], frames[144:])
    assert media.matches(query, ref) == "video"
    query["video"] = [None] * 8
    assert media.matches(query, ref) == "audio"
    other = media.fingerprints(rng.standard_normal(80000), rng.integers(0, 256, 720, dtype=np.uint8))
    assert not media.matches(other, ref)


@pytest.mark.skipif(not (shutil.which(media.FFMPEG_PATH) and shutil.which(media.FFPROBE_PATH)),
                    reason="requires FFmpeg and ffprobe")
def test_late_music_in_render_is_held_and_remeasured(monkeypatch, tmp_path):
    path = tmp_path / "output.mp4"
    subprocess.run([media.FFMPEG_PATH, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=128x96:rate=12", "-f", "lavfi", "-i", "sine=sample_rate=16000",
                    "-t", "62", "-c:v", "libx264", "-c:a", "aac", str(path)], check=True)
    monkeypatch.delenv("RIGHTS_REFERENCE_FILE", raising=False)
    monkeypatch.setattr(media, "music_detected", lambda audio: True)
    out = {"file_path": str(path)}
    report = {"risk": "lower", "hold": False, "shortened": False, "reasons": []}
    checks.validate_export(out, story(62), report)
    assert report["hold"] and report["shortened"]
    assert 54 < media.duration(path) <= 59 and out["duration_s"] <= 59


@pytest.mark.asyncio
async def test_vault_holds_and_private_report_history(monkeypatch):
    from backend.services import rights_review
    channel_lookup = AsyncMock(return_value={"platform_account_id": "UC1"})
    monkeypatch.setattr(rights_review, "fetch_youtube_channel_info", channel_lookup)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[
            m.__table__ for m in (TaskModel, ClipModel, SocialAccountModel, ScheduledPostModel)])
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        session.add_all([
            TaskModel(task_id="job", user_id="creator", status="complete", url=SOURCE),
            SocialAccountModel(user_id="creator", platform="youtube", platform_account_id="UC1",
                               account_handle="@creator", access_token="test",
                               youtube_auto_upload={"channel_id": "UC1", "grant": "test", "visibility": "private"}),
        ])
        clips = [ClipModel(**row) for row in TaskStore._build_clip_rows("job", [
            {"clip_id": name, "start": 10, "end": 45, "duration_s": 35, "copyright_check": report}
            for name, report in [("normal", None), ("review", {"hold": True}),
                                 ("checked", {"hold": False, "source_id": "abcdefghijk", "risk": "lower",
                                              "measured_seconds": 35, "channel_id": "UC1"})]
        ])]
        session.add_all(clips)
        await enqueue_youtube_auto_uploads(session, {"job": clips})
        await session.commit()
        assert set(await session.scalars(select(ScheduledPostModel.clip_id))) == {"normal", "checked"}
        creator = SimpleNamespace(id="creator")
        with pytest.raises(HTTPException) as exc:
            await report_claim("checked", ClaimReport(reported=True), session, SimpleNamespace(id="other"))
        assert exc.value.status_code == 404
        await report_claim("checked", ClaimReport(reported=True), session, creator)
        context = await source_context(session, "creator", SOURCE)
        assert context["channels"] == ["UC1"] and context["claims"] == [[10, 45]]
        channel_lookup.assert_awaited_once_with(access_token="test")
        channel_lookup.return_value = {"platform_account_id": "UC2"}
        assert not (await source_context(session, "creator", SOURCE))["channels"]
        channel_lookup.side_effect = TimeoutError()
        assert not (await source_context(session, "creator", SOURCE))["channels"]
        assert not (await source_context(session, "other", SOURCE))["claims"]
        assert not (await source_context(session, "creator", "https://youtu.be/zzzzzzzzzzz"))["claims"]
        assert (await session.scalar(select(ScheduledPostModel.status).where(
            ScheduledPostModel.clip_id == "checked"))) == "cancelled"
        await report_claim("checked", ClaimReport(reported=False), session, creator)
        assert not (await source_context(session, "creator", SOURCE))["claims"]
    await engine.dispose()


def test_missing_model_preserves_positive_reference_match(monkeypatch, tmp_path):
    rng = np.random.default_rng(4)
    samples = rng.standard_normal(80000)
    pixels = rng.integers(0, 256, 720, dtype=np.uint8)
    library = tmp_path / "refs.json"
    library.write_text(json.dumps([media.fingerprints(samples, pixels)]))
    monkeypatch.setenv("RIGHTS_REFERENCE_FILE", str(library))
    monkeypatch.setattr(media, "decode", lambda *args, audio: samples if audio else pixels)
    monkeypatch.setattr(media, "_model", Mock(side_effect=FileNotFoundError))
    report = checks.prepare(story(5), "source", 90, OWN, OPTIONS)
    assert report["risk"] == "high" and report["hold"]
    assert report["reference_count"] == 1
    assert any("video match" in reason for reason in report["reasons"])
    assert any("unavailable" in reason for reason in report["reasons"])


@pytest.mark.parametrize("data", [
    {"format": {"duration": "20"}, "streams": [{"codec_type": "audio", "duration": "20"}]},
    {"format": {"duration": "20"}, "streams": [{"codec_type": "video", "duration": "nan"}]},
    {"format": {}, "streams": [{"codec_type": "video", "duration": "N/A"}]},
])
def test_duration_rejects_unusable_outputs(monkeypatch, data):
    monkeypatch.setattr(media.subprocess, "check_output", lambda *a, **kw: json.dumps(data))
    with pytest.raises(ValueError):
        media.duration("export.mp4")


def test_duration_uses_longer_stream(monkeypatch):
    data = {"format": {"duration": "58.9"}, "streams": [
        {"codec_type": "video", "duration": "58.9"}, {"codec_type": "audio", "duration": "59.1"},
    ]}
    monkeypatch.setattr(media.subprocess, "check_output", lambda *a, **kw: json.dumps(data))
    assert media.duration("file") == 59.1


def test_failed_second_probe_does_not_replace_original(monkeypatch, tmp_path):
    path = tmp_path / "export.mp4"
    path.write_bytes(b"original")
    monkeypatch.setattr(media, "duration", Mock(side_effect=[63., 60.]))
    monkeypatch.setattr(media, "scan", lambda *args: (None, 0, True))
    monkeypatch.setattr(checks.subprocess, "run", lambda cmd, **kw: path.with_suffix(".checked.mp4").touch())
    with pytest.raises(ValueError, match="Unable to verify"):
        checks.validate_export({"file_path": str(path)}, story(63), {"risk": "lower", "hold": False, "reasons": []})
    assert path.read_bytes() == b"original"
    assert not path.with_suffix(".checked.mp4").exists()


def test_music_scan_covers_end_and_rejects_invalid_scores(monkeypatch):
    classifier = Mock()
    monkeypatch.setattr(media, "_model", lambda: classifier)
    silence = np.zeros((5, 521))
    music = silence.copy()
    music[-2:, 132] = .9
    classifier.run.side_effect = [[silence], [music]]
    assert media.music_detected(np.zeros(20 * 16000))
    classifier.run.side_effect = [[silence + np.nan]]
    with pytest.raises(ValueError):
        media.music_detected(np.zeros(5 * 16000))


def test_short_export_is_not_accepted_as_complete(monkeypatch):
    monkeypatch.setattr(media, "duration", lambda _: 4)
    with pytest.raises(ValueError, match="Incomplete rendered clip"):
        checks.validate_export({"file_path": "test.mp4"}, story(), {})


def test_model_install_network_failure_and_checksum_are_distinct(monkeypatch, tmp_path, capsys):
    from backend import rights_setup

    path = tmp_path / "yamnet.onnx"
    monkeypatch.setattr(rights_setup, "MODEL", path)
    monkeypatch.setattr("sys.argv", ["setup", "--allow-offline"])
    monkeypatch.setattr(rights_setup.urllib.request, "urlopen", Mock(side_effect=TimeoutError()))
    rights_setup.main()
    assert "require review" in capsys.readouterr().err
    assert not path.exists()
    from io import BytesIO
    monkeypatch.setattr(rights_setup.urllib.request, "urlopen", Mock(return_value=BytesIO(b"invalid")))
    with pytest.raises(ValueError, match="integrity"):
        rights_setup.main()
    assert not path.exists()
