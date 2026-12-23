"""Worker isolation and private audio transport, without network or models."""

import base64
import functools
import json
from types import SimpleNamespace
from unittest.mock import Mock
import wave

import httpx
import pytest

from backend.pipeline import edit_stages, moment_detector, transcript_fetcher
from backend.services import transcription


@pytest.fixture(autouse=True)
def worker(monkeypatch):
    for name, value in {
        "PIPELINE_ROLE": "premium",
        "TRANSCRIPTION_PROVIDER": "runpod",
        "RUNPOD_API_KEY": "mock-api-key",
        "RUNPOD_WHISPER_ENDPOINT_ID": "mock-endpoint",
        "R2_ENDPOINT": "https://bucket.example.invalid",
        "R2_BUCKET": "private",
        "R2_PUBLIC_URL": "",
        "R2_ACCESS_KEY_ID": "mock-access",
        "R2_SECRET_ACCESS_KEY": "mock-secret",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("RUNPOD_WHISPERX_ENDPOINT_ID", raising=False)
    monkeypatch.setattr(transcription.local_transcription, "transcribe_audio", Mock(side_effect=AssertionError))
    monkeypatch.setattr(transcript_fetcher, "_transcribe_local_source", Mock(side_effect=AssertionError))
    monkeypatch.setattr(moment_detector, "_try_ytdlp_transcript", lambda *args: None)
    monkeypatch.setattr(moment_detector, "_try_monid_transcript", lambda *args: None)
    monkeypatch.setattr(moment_detector, "_download_audio", Mock(side_effect=AssertionError))


def make_wav(tmp_path, frames=16000):
    path = tmp_path / "private-source.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(bytes(frames * 2))
    return path


@pytest.fixture
def transport(monkeypatch):
    requests = []
    responses = {
        "PUT": httpx.Response(200),
        "POST": httpx.Response(200, json={"id": "job-1"}),
        "GET": httpx.Response(200, json={
            "status": "COMPLETED",
            "output": {"segments": [{"start": 0, "end": 1, "text": "hello"}]},
        }),
        "DELETE": httpx.Response(204),
    }

    def handle(request):
        requests.append(request)
        return responses[request.method]

    client = functools.partial(httpx.Client, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(httpx, "Client", client)
    return requests, responses


@pytest.mark.parametrize("role,mode,provider", [
    ("free", "local", "local"), ("free", "free", "local"), ("free", "auto", "local"),
    ("premium", "runpod", "runpod"), ("premium", "premium", "runpod"), ("premium", "auto", "runpod"),
])
def test_worker_routes_whole_source_and_edits(monkeypatch, role, mode, provider):
    monkeypatch.setenv("PIPELINE_ROLE", role)
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", mode)
    transcript = {"segments": [{"start": 0, "end": 30, "text": "hello"}], "source": provider}
    local = Mock(return_value=transcript)
    cloud = Mock(return_value=transcript)
    monkeypatch.setattr(transcription.LocalWhisperProvider, "transcribe", local)
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", cloud)
    _, info = moment_detector.detect_moments("source", "task", precomputed_audio_path="source.wav")
    assert info["transcript_source"] == provider
    monkeypatch.setattr(edit_stages, "_extract_audio", lambda clip, scratch: scratch / "clip.wav")
    clip = edit_stages.ClipWindow("clip", "upload.mp4", end=30)
    assert edit_stages.default_transcript_provider(clip, lambda message: None) == transcript
    assert (local.call_count, cloud.call_count) == ((2, 0) if role == "free" else (0, 2))


@pytest.mark.parametrize("role,mode", [("free", "runpod"), ("premium", "local"), ("api", "auto")])
def test_worker_rejects_conflicting_policy(monkeypatch, role, mode):
    monkeypatch.setenv("PIPELINE_ROLE", role)
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", mode)
    with pytest.raises(RuntimeError, match="PIPELINE_ROLE"):
        transcription.select_transcription_provider()


def test_edit_cache_separates_workers_and_remote_models(monkeypatch, tmp_path):
    path = make_wav(tmp_path)
    clip = edit_stages.ClipWindow("clip", str(path), end=1, proxy_path=str(path))
    cache = edit_stages.EditCache(tmp_path / "cache")
    provider = Mock(return_value={"segments": [{"start": 0, "end": 1, "text": "hello"}]})
    monkeypatch.setattr(edit_stages, "default_transcript_provider", provider)
    keys = []
    for role, model in [("free", "turbo"), ("premium", "turbo"), ("premium", "small"), ("premium", "small")]:
        monkeypatch.setenv("PIPELINE_ROLE", role)
        monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
        monkeypatch.setenv("RUNPOD_WHISPER_MODEL", model)
        result = edit_stages.run_edit_stages(clip, cache=cache, emit=False, providers=edit_stages.Providers())
        keys.append(result.hashes["transcript"])
    assert len(set(keys)) == 3 and keys[-1] == keys[-2]
    assert provider.call_count == 3


def test_free_source_failure_never_uses_cloud(monkeypatch, tmp_path):
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
    cloud = Mock(side_effect=AssertionError)
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", cloud)
    path = make_wav(tmp_path)
    monkeypatch.setattr(moment_detector, "_download_audio", lambda *args, **kwargs: str(path))
    _, info = moment_detector.detect_moments("source", "task")
    assert info["failure_stage"] == "transcription"
    assert not path.exists()
    transcript_fetcher._transcribe_local_source.assert_called_once()
    cloud.assert_not_called()


def test_premium_source_failure_never_retries_locally(monkeypatch, tmp_path):
    path = make_wav(tmp_path)
    cloud = Mock(side_effect=RuntimeError("mock-api-key"))
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", cloud)
    messages = []
    _, info = moment_detector.detect_moments("source", "task", log=messages.append, precomputed_audio_path=str(path))
    assert info["failure_stage"] == "transcription"
    assert path.exists()
    monkeypatch.setattr(transcript_fetcher, "_try_ytdlp_transcript", lambda *args: None)
    monkeypatch.setattr(transcript_fetcher, "_try_monid_transcript", lambda *args: None)
    monkeypatch.setattr(transcript_fetcher, "_download_audio", lambda *args, **kwargs: str(path))
    assert not transcript_fetcher.fetch_transcript("source", "task", messages.append)["segments"]
    assert not path.exists()
    assert "mock-api-key" not in str(messages)
    transcript_fetcher._transcribe_local_source.assert_not_called()
    transcription.local_transcription.transcribe_audio.assert_not_called()


def test_segment_failure_is_not_silently_dropped(monkeypatch, tmp_path, caplog):
    from backend.pipeline.orchestrator import _run_stage_5_transcribe_segments

    cloud = Mock(side_effect=RuntimeError("mock-api-key"))
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", cloud)
    segments = [{"audio_path": str(make_wav(tmp_path))}]
    with pytest.raises(RuntimeError, match="Transcription failed"):
        _run_stage_5_transcribe_segments(segments, "task", None)
    assert "mock-api-key" not in caplog.text
    transcription.local_transcription.transcribe_audio.assert_not_called()
    existing = {"segments": [{"text": "reuse"}]}
    assert _run_stage_5_transcribe_segments(segments, "task", None, existing)[0]["transcript"] == existing
    cloud.assert_called_once()


def test_short_audio_uses_inline_worker_contract(tmp_path, transport):
    requests, _ = transport
    path = make_wav(tmp_path)
    transcript = transcription.transcribe(str(path), "task")
    assert transcript["source"] == "runpod"
    assert [request.method for request in requests] == ["POST", "GET"]
    payload = json.loads(requests[0].content)["input"]
    assert "audio" not in payload
    assert base64.b64decode(payload["audio_base64"]) == path.read_bytes()


def test_json_overhead_switches_to_presigned_audio(tmp_path, transport, caplog):
    requests, _ = transport
    path = make_wav(tmp_path, frames=3_749_930)
    assert 4 * ((path.stat().st_size + 2) // 3) < 10_000_000
    messages = []
    transcript = transcription.transcribe(str(path), "private-task", messages.append)
    assert transcript["duration_s"] == pytest.approx(234.37)
    assert [request.method for request in requests] == ["PUT", "POST", "GET", "DELETE"]
    upload, submit, _, delete = requests
    assert upload.url == delete.url
    assert upload.url.path.startswith("/private/transcription/")
    assert "private-task" not in upload.url.path
    assert upload.headers["cache-control"] == "private, no-store"
    assert upload.content == path.read_bytes()
    assert len(submit.content) < 10_000_000
    payload = json.loads(submit.content)["input"]
    assert "audio_base64" not in payload
    signed = httpx.URL(payload["audio"])
    assert signed.path == upload.url.path
    assert 0 < int(signed.params["X-Amz-Expires"]) < 3600
    assert signed.params["X-Amz-Signature"]
    assert all(secret not in caplog.text + str(messages) for secret in (
        "X-Amz-", "mock-api-key", "mock-access", "mock-secret", "private-source",
    ))


@pytest.mark.parametrize("method", ["PUT", "POST", "GET"])
def test_staged_audio_cleaned_and_errors_redacted(monkeypatch, tmp_path, transport, method, caplog):
    requests, responses = transport
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "MAX_JSON_BYTES", 2048)
    responses[method] = httpx.Response(403, text="X-Amz-Signature=mock-api-key")
    with pytest.raises(RuntimeError) as error:
        transcription.transcribe(str(make_wav(tmp_path)), "task")
    assert requests[-1].method == "DELETE"
    assert "mock-api-key" not in str(error.value) + caplog.text


def test_timeout_bounds_polling_and_deletes_audio(monkeypatch, tmp_path, transport):
    requests, responses = transport
    responses["GET"] = httpx.Response(200, json={"status": "IN_QUEUE"})
    provider = transcription.RunPodWhisperProvider("key", "endpoint", timeout_s=2, poll_interval_s=10)
    monkeypatch.setattr(provider, "MAX_JSON_BYTES", 2048)
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    clock.sleep = lambda seconds: setattr(clock, "now", clock.now + seconds)
    monkeypatch.setattr(transcription, "time", clock)
    with pytest.raises(TimeoutError):
        provider.transcribe(str(make_wav(tmp_path)), "task")
    assert clock.now == 2
    assert [request.method for request in requests] == ["PUT", "POST", "GET", "DELETE"]


@pytest.mark.parametrize("key,value", [("R2_BUCKET", ""), ("R2_PUBLIC_URL", "https://public.invalid")])
def test_no_public_or_missing_bucket_fallback(monkeypatch, tmp_path, transport, key, value):
    monkeypatch.setenv(key, value)
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "MAX_JSON_BYTES", 2048)
    with pytest.raises(RuntimeError, match="private R2"):
        transcription.transcribe(str(make_wav(tmp_path)), "task")
    assert not transport[0]


def test_audio_length_validated_before_submission(monkeypatch, tmp_path, transport):
    path = make_wav(tmp_path, frames=32000)
    monkeypatch.setattr(transcription, "MAX_MAX_SOURCE_SECONDS", 1)
    with pytest.raises(ValueError, match="duration"):
        transcription.transcribe(str(path), "task")
    path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(ValueError, match="duration"):
        transcription.transcribe(str(path), "task")
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="size"):
        transcription.transcribe(str(path), "task")
    assert not transport[0]


def test_out_of_range_result_cannot_become_a_transcript(tmp_path, transport):
    _, responses = transport
    responses["GET"] = httpx.Response(200, json={
        "status": "COMPLETED",
        "output": {"segments": [{"start": 0, "end": 120, "text": "incorrect"}]},
    })
    with pytest.raises(ValueError, match="timestamps"):
        transcription.transcribe(str(make_wav(tmp_path)), "task")


def test_small_whisper_tail_overrun_is_clamped(tmp_path, transport):
    _, responses = transport
    path = make_wav(tmp_path, frames=16000 * 10)  # 10.0s audio
    responses["GET"] = httpx.Response(200, json={
        "status": "COMPLETED",
        "output": {"segments": [{"start": 0.0, "end": 11.88, "text": "real whisper tail"}]},
    })
    transcript = transcription.transcribe(str(path), "tail-task")
    assert transcript["duration_s"] == 10.0
    assert transcript["segments"][0]["end"] == 10.0


@pytest.mark.asyncio
@pytest.mark.parametrize("duration,start,end", [
    (4816, 2390, 3913),  # 80m video, 25m 23s selection
    (4744, 1680, 3360),  # 79m video, 28m selection
    (7200, 600, 3600),   # 120m video, 50m selection
    (7200, 1200, 4800),  # 120m video, exact 60m selection
])
async def test_youtube_range_reaches_whisper_and_preserves_source_times(monkeypatch, tmp_path, duration, start, end):
    from unittest.mock import AsyncMock
    from backend import worker
    from backend.services import dispatch
    import shutil
    from pathlib import Path
    from backend.routers import youtube_router
    from backend.utils.config import FFMPEG_PATH

    if not shutil.which(FFMPEG_PATH):
        pytest.skip("Requires FFmpeg")
    monkeypatch.setattr("backend.pipeline.cache.CACHE_DIR", tmp_path)
    # Sparse recording with a marker at the selected start.
    path = make_wav(tmp_path, frames=1)
    with path.open("r+b") as audio:
        size = duration * 32000
        audio.truncate(44 + size)
        audio.seek(4)
        audio.write((size + 36).to_bytes(4, "little"))
        audio.seek(40)
        audio.write(size.to_bytes(4, "little"))
        audio.seek(44 + start * 32000)
        audio.write(bytes([1, 2]))

    captured = []
    def transcribe(filename, task_id, log):
        with wave.open(filename, "rb") as excerpt:
            captured.append((Path(filename), excerpt.getnframes(), excerpt.readframes(1)))
        return {"duration_s": end - start, "segments": [
            {"start": 2, "end": 10, "text": "hello", "words": [
                {"start": 2, "end": 3, "word": "hello"}]},
        ]}

    def download(source, task_id, log, *, start=None, end=None):
        if start is None or end is None:
            return str(path)
        selected = tmp_path / "selected.wav"
        with wave.open(str(path), "rb") as src:
            params = src.getparams()
            src.setpos(int(start * 16000))
            frames = src.readframes(int((end - start) * 16000))
        with wave.open(str(selected), "wb") as dst:
            dst.setparams(params)
            dst.writeframes(frames)
        return str(selected)

    monkeypatch.setattr(moment_detector, "_download_audio", download)
    monkeypatch.setattr(transcript_fetcher, "_try_whisper_transcript", transcribe)
    monkeypatch.setattr(
        "backend.pipeline.ingestion.get_video_duration",
        lambda audio: (end - start) if Path(audio).name == "selected.wav" else duration,
    )
    monkeypatch.setattr(youtube_router.task_store, "update_task", Mock())
    # Exercise real admission and JSON transport without external services.
    monkeypatch.setenv("PIPELINE_ROLE", "api")
    user = SimpleNamespace(id="owner", email="owner@example.invalid", is_admin=False,
                           plan_tier="go", polar_subscription_status="active", polar_cancel_at_period_end=False)
    session = Mock()
    session.execute = AsyncMock(side_effect=[Mock(scalar_one=lambda: user),
                                             Mock(scalar_one_or_none=lambda: None), Mock()])
    session.scalar = AsyncMock(return_value=0)
    session.commit = AsyncMock()
    reservation = dispatch.CreditReservation("owner", "test", 400, 2, False, 1000)
    monkeypatch.setattr(dispatch, "reserve_for_job", AsyncMock(return_value=reservation))
    await youtube_router.process_youtube_url(
        {"url": "https://www.youtube.com/watch?v=9PbHCVmw7nE&t=1136s", "clip_count": 2,
         "start_sec": start, "end_sec": end, "aspect_ratio": "9:16"}, user=user, session=session,
    )
    row = session.add.call_args.args[0]
    payload = json.loads(json.dumps(row.job_payload))
    assert payload["options"]["creative_options"]["source_window"] == [start, end]
    assert payload["duration_s"] == end - start
    assert payload["options"]["max_source_duration_s"] == 3600
    assert row.worker_pool == "premium"
    monkeypatch.setenv("PIPELINE_ROLE", row.worker_pool)
    # claim_next enables live updates for durable YouTube jobs. Exercise the
    # event-loop handoff from the actual pipeline executor without a remote DB.
    payload["settings_phase"] = "source"
    phases = []

    async def consume(claim, phase):
        phases.append(phase)
        assert claim.task_id == row.task_id
        return {"creative_options": {"niche": "gaming"}}

    def select_and_render(**kwargs):
        assert kwargs["video_meta"]["niche"] == "gaming"
        for phase in ("segments", "render"):
            assert kwargs["render_settings"](phase)["creative_options"]["niche"] == "gaming"
        return {"clips": [{"clip_id": "one"}, {"clip_id": "two"}]}

    monkeypatch.setattr(dispatch, "consume_settings", consume)
    pipeline = Mock(side_effect=select_and_render)
    monkeypatch.setattr(youtube_router, "_run_moment_pipeline", pipeline)
    monkeypatch.setattr(worker.worker_media, "stage_clips", lambda *args: [{}, {}])
    claim = dispatch.Claim(row.task_id, "token", row.job_kind, row.url, payload, 1)
    await worker.render(claim, Mock())
    assert phases == ["selection", "segments", "render"]
    result = pipeline.call_args.kwargs
    [(filename, frames, marker)] = captured
    assert frames == (end - start) * 16000 and marker == bytes([1, 2])
    assert not filename.exists()
    segment = result["info"]["transcript"]["segments"][0]
    assert segment["start"] == start + 2 and segment["words"][0]["end"] == start + 3
    assert result["video_duration_s"] == end
    assert result["moments"] and all(start <= m.start < m.end <= end for m in result["moments"])


def test_whisper_rejects_long_selection_before_transcribing(monkeypatch, tmp_path):
    path = make_wav(tmp_path)
    monkeypatch.setattr("backend.pipeline.ingestion.get_video_duration", lambda _: 4744)
    with pytest.raises(RuntimeError, match="SOURCE_TOO_LONG"):
        moment_detector.detect_moments("source", "task", precomputed_audio_path=str(path),
                                       max_source_duration_s=3600, source_window=(100, 3701))
    assert path.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("duration,window", [
    (7200, (1200, 4860)),  # 120m video with 61m selection
    (4816, None),          # 80m video without selection
])
async def test_rejects_over_limit_selection_and_full_source(monkeypatch, tmp_path, duration, window):
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from backend import worker
    from backend.services import dispatch
    from backend.routers import youtube_router

    path = make_wav(tmp_path)
    whisper_called = Mock(side_effect=AssertionError("Whisper should not run for over-limit input"))
    monkeypatch.setattr(moment_detector, "_download_audio", lambda *args, **kwargs: str(path))
    monkeypatch.setattr(transcript_fetcher, "_try_whisper_transcript", whisper_called)
    monkeypatch.setattr("backend.pipeline.ingestion.get_video_duration", lambda _: duration)

    if window:
        monkeypatch.setenv("PIPELINE_ROLE", "api")
        user = SimpleNamespace(id="owner", email="owner@example.invalid", is_admin=False,
                               plan_tier="go", polar_subscription_status="active", polar_cancel_at_period_end=False)
        session = Mock()
        session.execute = AsyncMock(side_effect=[Mock(scalar_one=lambda: user),
                                                 Mock(scalar_one_or_none=lambda: None)])
        session.commit = AsyncMock()
        reserve = AsyncMock()
        monkeypatch.setattr(dispatch, "reserve_for_job", reserve)
        with pytest.raises(HTTPException) as exc:
            await youtube_router.process_youtube_url(
                {"url": "https://www.youtube.com/watch?v=9PbHCVmw7nE", "clip_count": 2,
                 "start_sec": window[0], "end_sec": window[1], "aspect_ratio": "9:16"},
                user=user, session=session,
            )
        assert exc.value.status_code == 413
        reserve.assert_not_awaited()

    with pytest.raises(RuntimeError, match="SOURCE_TOO_LONG") as worker_exc:
        moment_detector.detect_moments("source", "task", precomputed_audio_path=str(path),
                                       max_source_duration_s=3600, source_window=window)
    assert worker.failure(worker_exc.value)["error"] == "This video exceeds the duration limit for your plan."


@pytest.mark.asyncio
async def test_failed_range_job_releases_reserved_credits(monkeypatch):
    from contextlib import asynccontextmanager
    from dataclasses import asdict
    from unittest.mock import AsyncMock
    from backend import worker
    from backend.services import dispatch

    reservation = dispatch.CreditReservation("owner", "task-1", 400, 2, False, 600)
    row = SimpleNamespace(
        task_id="task-1", user_id="owner",
        job_payload={"reservation": asdict(reservation)},
        step_times=[], attempts=1, status="processing", current_step="", step_name="",
        progress=0, error=None, clips_selected=0, claim_token="tok", lease_until=None,
        position=None, updated_at=None, created_at=None,
    )
    fake_session = SimpleNamespace(scalar=AsyncMock(return_value=row), add_all=Mock())

    @asynccontextmanager
    async def session_cm():
        yield fake_session

    fake_session.begin = session_cm
    settled = []
    monkeypatch.setattr(dispatch.db, "async_session", session_cm)
    monkeypatch.setattr(dispatch, "settle_job", AsyncMock(side_effect=lambda *a, **kw: settled.append((a[1], kw))))

    outcome = worker.failure(RuntimeError("SOURCE_TOO_LONG: Select up to 60 minutes."))
    status = await dispatch.finish(dispatch.Claim("task-1", "tok", "youtube", "url", row.job_payload, 1), **outcome)
    assert status == "failed"
    assert row.error == "This video exceeds the duration limit for your plan."
    assert len(settled) == 1
    assert settled[0][0] == reservation
    assert settled[0][1]["failed"] is True
    assert settled[0][1]["output_clips"] == 0
    assert worker.failure(RuntimeError("No usable moments in this range. Choose a longer section."))["error"] == \
        "No usable moments in this range. Choose a longer section."
    assert worker.failure(RuntimeError("No complete clips in the selected time range."))["error"] == \
        "No complete clips in the selected time range. Try a wider section."


def test_whisperx_provider_and_youtube_source_compat(monkeypatch, tmp_path, transport):
    requests, responses = transport
    monkeypatch.delenv("RUNPOD_WHISPER_ENDPOINT_ID", raising=False)
    monkeypatch.setenv("RUNPOD_WHISPERX_ENDPOINT_ID", "whisperx-endpoint")
    path = make_wav(tmp_path, frames=16000 * 10)  # 10.0s audio
    responses["GET"] = httpx.Response(200, json={
        "status": "COMPLETED",
        "output": {"segments": [
            {"start": 0.5, "end": 4.0, "text": "hello world",
             "words": [{"word": "hello", "start": 0.5, "end": 1.0}, {"word": "unaligned"}]},
            {"start": 10.05, "end": 16.5, "text": "stray hallucination tail"},
        ]},
    })
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.RunPodWhisperXProvider)
    # _PremiumYouTubeAudio triggers youtube_source=True inside transcript_fetcher._try_whisper_transcript
    wrapped = transcript_fetcher._PremiumYouTubeAudio(str(path))
    transcript = transcript_fetcher._try_whisper_transcript(wrapped, "wx-task", Mock())
    assert transcript is not None
    assert len(transcript["segments"]) == 1
    assert transcript["segments"][0]["words"] == [{"start": 0.5, "end": 1.0, "word": "hello"}]
    sent_payload = json.loads(requests[0].content)
    assert sent_payload["input"]["align_output"] is True
    assert "audio_file" in sent_payload["input"]


@pytest.mark.parametrize("failure", [408, 429, 500, 502, 503, 504, "network"])
def test_whisperx_recovers_same_job_without_reupload(failure, monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path))
    monkeypatch.setenv("RUNPOD_WHISPERX_ENDPOINT_ID", "whisperx")
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "MAX_JSON_BYTES", 2048)
    requests = []
    sleeps = []

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "original"})
        if request.method != "GET":
            return httpx.Response(200)
        assert request.url.path.endswith("/status/original")
        if len(requests) == 3:
            if failure == "network":
                raise httpx.ReadTimeout("mock-api-key")
            return httpx.Response(failure, text="mock-api-key", headers={"Retry-After": "3"})
        if len(requests) == 4:
            return httpx.Response(200, json={"status": "IN_PROGRESS"})
        return httpx.Response(200, json={"status": "COMPLETED", "output": {
            "segments": [{"start": 0, "end": 1, "text": "hello"}]}})

    def sleep(seconds):
        assert bool(list(tmp_path.glob("recover-transcription-*"))) == (not sleeps)
        sleeps.append(seconds)

    monkeypatch.setattr(transcription, "time", SimpleNamespace(sleep=sleep, monotonic=lambda: sum(sleeps)))
    monkeypatch.setattr(httpx, "Client", functools.partial(httpx.Client, transport=httpx.MockTransport(handle)))
    result = transcription.transcribe(str(make_wav(tmp_path)), "task")
    assert result["segments"][0]["text"] == "hello"
    assert sleeps == [1 if failure == "network" else 3, 1]
    assert [r.method for r in requests] == ["PUT", "POST", "GET", "GET", "GET", "DELETE"]
    assert "mock-api-key" not in caplog.text


@pytest.mark.parametrize("timeout,delays,expected", [(90, [1, 2, 4, 8, 16], RuntimeError),
                                                     (4, [1, 2, 1], TimeoutError)])
def test_runpod_retry_budget_and_cleanup(timeout, delays, expected, monkeypatch, tmp_path, transport):
    requests, responses = transport
    responses["GET"] = httpx.Response(500)
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path))
    sleeps = []
    monkeypatch.setattr(transcription, "time", SimpleNamespace(sleep=sleeps.append, monotonic=lambda: sum(sleeps)))
    provider = transcription.RunPodWhisperXProvider("key", "endpoint", timeout_s=timeout)
    monkeypatch.setattr(provider, "MAX_JSON_BYTES", 2048)
    with pytest.raises(expected):
        provider.transcribe(str(make_wav(tmp_path)), "task")
    assert sleeps == delays
    assert [r.method for r in requests] == ["PUT", "POST"] + ["GET"] * (6 if timeout == 90 else 3) + ["DELETE"]
    assert not list(tmp_path.glob("recover-transcription-*"))


@pytest.mark.parametrize("status", ["FAILED", "CANCELLED", "TIMED_OUT"])
def test_terminal_status_never_replayed(status, tmp_path, transport):
    requests, responses = transport
    responses["GET"] = httpx.Response(200, json={"status": status})
    with pytest.raises(RuntimeError, match="did not complete"):
        transcription.transcribe(str(make_wav(tmp_path)), "task")
    assert [r.method for r in requests] == ["POST", "GET"]
