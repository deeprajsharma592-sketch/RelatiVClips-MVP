from unittest.mock import Mock

import pytest

from backend.services import transcription
from backend.pipeline import edit_stages


def test_forced_runpod_never_silently_uses_cpu(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "runpod")
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    monkeypatch.delenv("RUNPOD_WHISPER_ENDPOINT_ID", raising=False)
    with pytest.raises(RuntimeError, match="missing"):
        transcription.select_transcription_provider()


def test_invalid_provider_does_not_silently_use_local(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "runpdo")
    with pytest.raises(ValueError, match="TRANSCRIPTION_PROVIDER"):
        transcription.select_transcription_provider()


def test_forced_local_ignores_cloud_credentials(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "local")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.setenv("RUNPOD_WHISPER_ENDPOINT_ID", "fake")
    assert isinstance(transcription.select_transcription_provider(), transcription.LocalWhisperProvider)


def test_edit_transcription_uses_configured_provider_and_cleans_scratch(monkeypatch, tmp_path):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "runpod")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.setenv("RUNPOD_WHISPER_ENDPOINT_ID", "fake")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(edit_stages.tempfile, "mkdtemp", lambda **kwargs: str(scratch))
    import wave

    def fake_extract(clip, workdir):
        # Real 16 kHz mono WAV so the provider's audio probe can read it.
        path = workdir / "audio.wav"
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 3200)
        return path
    monkeypatch.setattr(edit_stages, "_extract_audio", fake_extract)
    expected = {"segments": [{"start": 0, "end": 1, "text": "hello"}]}
    cloud = Mock(return_value=expected)
    local = Mock(side_effect=AssertionError("local transcription must not run"))
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", cloud)
    monkeypatch.setattr(transcription.LocalWhisperProvider, "transcribe", local)
    clip = edit_stages.ClipWindow("test-clip", "source.mp4", end=1)
    assert edit_stages.default_transcript_provider(clip, lambda message: None) == expected
    cloud.assert_called_once()
    local.assert_not_called()
    assert not scratch.exists()


def test_existing_edit_transcript_skips_paid_provider(monkeypatch):
    provider = Mock(side_effect=AssertionError("must reuse existing transcript"))
    monkeypatch.setattr(transcription, "transcribe", provider)
    clip = edit_stages.ClipWindow("test", "source.mp4", transcript={"segments": [{"text": "hello"}]})
    assert edit_stages.default_transcript_provider(clip, lambda message: None) == clip.transcript
    provider.assert_not_called()


def test_runpod_endpoint_url_is_accepted(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "runpod")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.delenv("RUNPOD_WHISPER_ENDPOINT_ID", raising=False)
    monkeypatch.setenv("RUNPOD_ENDPOINT_URL", "https://api.runpod.ai/v2/abc123/run")
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.RunPodWhisperProvider)
    assert provider.endpoint_id == "abc123"


def test_runpod_endpoint_url_is_accepted(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "runpod")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.delenv("RUNPOD_WHISPER_ENDPOINT_ID", raising=False)
    monkeypatch.setenv("RUNPOD_ENDPOINT_URL", "https://api.runpod.ai/v2/abc123/run")
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.RunPodWhisperProvider)
    assert provider.endpoint_id == "abc123"


def test_auto_gpu_host_uses_local_primary_with_runpod_fallback(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.setenv("RUNPOD_WHISPER_ENDPOINT_ID", "fake")
    monkeypatch.setattr(transcription, "_host_has_gpu", lambda: True)
    expected = {"segments": [{"start": 0, "end": 1, "text": "fallback"}]}
    monkeypatch.setattr(
        transcription.LocalWhisperProvider,
        "transcribe",
        Mock(side_effect=RuntimeError("GPU busy")),
    )
    runpod = Mock(return_value=expected)
    monkeypatch.setattr(transcription.RunPodWhisperProvider, "transcribe", runpod)
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.FallbackWhisperProvider)
    assert provider.transcribe("/tmp/audio.m4a", "t1") == expected
    runpod.assert_called_once()


def test_auto_cpu_host_uses_runpod_primary(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
    monkeypatch.setenv("RUNPOD_API_KEY", "fake")
    monkeypatch.setenv("RUNPOD_WHISPER_ENDPOINT_ID", "fake")
    monkeypatch.setattr(transcription, "_host_has_gpu", lambda: False)
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.FallbackWhisperProvider)
    assert isinstance(provider.primary, transcription.RunPodWhisperProvider)
    assert isinstance(provider.fallback, transcription.LocalWhisperProvider)


def test_auto_gpu_host_without_runpod_is_pure_local(monkeypatch):
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    monkeypatch.delenv("RUNPOD_WHISPER_ENDPOINT_ID", raising=False)
    monkeypatch.setattr(transcription, "_host_has_gpu", lambda: True)
    provider = transcription.select_transcription_provider()
    assert isinstance(provider, transcription.LocalWhisperProvider)
