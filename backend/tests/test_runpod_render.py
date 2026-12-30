"""RunPod premium render pilot: routing, transport guards and fallback."""
import hashlib
import logging
import subprocess

import pytest

from backend.services import runpod_handler, runpod_render


@pytest.fixture
def pilot_env(monkeypatch):
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setenv("RUNPOD_RENDER_ENABLED", "1")
    monkeypatch.setenv("RUNPOD_RENDER_PERCENT", "0")
    monkeypatch.setenv("RUNPOD_RENDER_TASK_IDS", "")
    monkeypatch.delenv("RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK", raising=False)
    return monkeypatch


def test_disabled_outside_premium(monkeypatch):
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setenv("RUNPOD_RENDER_ENABLED", "1")
    monkeypatch.setenv("RUNPOD_RENDER_TASK_IDS", "abc")
    assert runpod_render.enabled("abc") is False


def test_disabled_without_flag(pilot_env):
    pilot_env.setenv("RUNPOD_RENDER_ENABLED", "0")
    pilot_env.setenv("RUNPOD_RENDER_TASK_IDS", "abc")
    assert runpod_render.enabled("abc") is False


def test_canary_task_ids_win_at_zero_percent(pilot_env):
    pilot_env.setenv("RUNPOD_RENDER_TASK_IDS", "alpha,beta")
    assert runpod_render.enabled("alpha") is True
    assert runpod_render.enabled("gamma") is False


def test_percent_buckets_are_stable_and_total(pilot_env):
    pilot_env.setenv("RUNPOD_RENDER_TASK_IDS", "")
    task = "11111111-2222-3333-4444-555555555555"
    bucket = int.from_bytes(hashlib.sha256(task.encode()).digest()[:8], "big") % 100
    pilot_env.setenv("RUNPOD_RENDER_PERCENT", str(bucket + 1))
    assert runpod_render.enabled(task) is True
    pilot_env.setenv("RUNPOD_RENDER_PERCENT", "100")
    assert runpod_render.enabled(task) is True
    pilot_env.setenv("RUNPOD_RENDER_PERCENT", "0")
    assert runpod_render.enabled(task) is False


def test_invalid_percent_disables(pilot_env):
    pilot_env.setenv("RUNPOD_RENDER_PERCENT", "not-a-number")
    assert runpod_render.enabled("task") is False


def test_transfer_rejects_untrusted_urls(monkeypatch):
    from backend.services import runpod_handler

    monkeypatch.setenv("RENDER_R2_HOST", "bucket.r2.cloudflarestorage.com")
    import io

    for url in (
        "http://bucket.r2.cloudflarestorage.com/b/render-stage/" + "a" * 32 + "/input?X-Amz-Signature=x",
        "https://evil.example.com/b/render-stage/" + "a" * 32 + "/input?X-Amz-Signature=x",
        "https://bucket.r2.cloudflarestorage.com/b/other/" + "a" * 32 + "/input?X-Amz-Signature=x",
        "https://bucket.r2.cloudflarestorage.com/b/render-stage/" + "a" * 32 + "/input",
    ):
        with pytest.raises(ValueError):
            runpod_handler.transfer(url, io.BytesIO())


class _FakeResponse:
    def __init__(self, body, status=200):
        self._body = body
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError("unexpected failure")

    def json(self):
        return self._body


class _FakeClient:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self._last = {"status": "IN_PROGRESS"}
        self.posts = []
        self.cancelled = 0

    def post(self, path, json=None):
        self.posts.append(path)
        if path.startswith("cancel/"):
            self.cancelled += 1
        return _FakeResponse({"id": "job_abc123"})

    def get(self, path, *, timeout):
        if self.statuses:
            self._last = self.statuses.pop(0)
        return _FakeResponse(self._last)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(runpod_render.time, "sleep", lambda _s: None)


def test_submit_returns_sha_on_completion():
    client = _FakeClient([
        {"status": "IN_QUEUE"},
        {"status": "IN_PROGRESS"},
        {"status": "COMPLETED", "delayTime": 12, "executionTime": 3456,
         "output": {"sha256": "f" * 64}},
    ])
    assert runpod_render.submit(client, {"input": {}}, timeout=30) == "f" * 64
    assert client.cancelled == 0


def test_submit_raises_on_failed_status():
    client = _FakeClient([{"status": "FAILED"}])
    with pytest.raises(RuntimeError):
        runpod_render.submit(client, {"input": {}}, timeout=30)


def test_submit_failed_status_logs_job_status_and_sanitized_error(caplog):
    signed = ("https://bucket.r2.cloudflarestorage.com/b/render-stage/" + "a" * 32
              + "/input?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=deadbeef")
    client = _FakeClient([{
        "status": "FAILED", "delayTime": 321, "executionTime": 4001,
        "error": f"RuntimeError: Renderer exited with code 137; stderr: ffmpeg at {signed}",
    }])
    caplog.set_level(logging.DEBUG, logger="backend.services.runpod_render")

    with pytest.raises(RuntimeError) as excinfo:
        runpod_render.submit(client, {"input": {}}, timeout=30)

    message = str(excinfo.value)
    assert "FAILED" in message
    assert "job_abc123" in message
    assert "Renderer exited with code 137" in message
    assert "X-Amz-Signature" not in message
    assert "deadbeef" not in message
    assert client.cancelled == 0

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "job_abc123" in logged
    assert "FAILED" in logged
    assert "delay_ms=321" in logged
    assert "execution_ms=4001" in logged
    assert "Renderer exited with code 137" in logged
    assert "deadbeef" not in logged


def test_submit_completed_without_media_surfaces_handler_error(caplog):
    signed = ("https://bucket.r2.cloudflarestorage.com/b/render-stage/" + "c" * 32
              + "/output?X-Amz-Signature=sekret456")
    client = _FakeClient([{
        "status": "COMPLETED", "delayTime": 42, "executionTime": 9000,
        "output": {"error": f"RuntimeError: Renderer exited with code 137; stderr: ffmpeg at {signed}"},
    }])
    caplog.set_level(logging.DEBUG, logger="backend.services.runpod_render")

    with pytest.raises(RuntimeError) as excinfo:
        runpod_render.submit(client, {"input": {}}, timeout=30)

    message = str(excinfo.value)
    assert "job_abc123" in message
    assert "Renderer exited with code 137" in message
    assert "X-Amz-Signature" not in message
    assert "sekret456" not in message
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "COMPLETED without media" in logged
    assert "job_abc123" in logged
    assert "execution_ms=9000" in logged
    assert "sekret456" not in logged


def test_submit_timed_out_status_reports_job_and_status(caplog):
    client = _FakeClient([{"status": "TIMED_OUT", "delayTime": 5, "executionTime": 300000}])
    caplog.set_level(logging.DEBUG, logger="backend.services.runpod_render")

    with pytest.raises(RuntimeError, match=r"RunPod TIMED_OUT \(job_abc123\)"):
        runpod_render.submit(client, {"input": {}}, timeout=30)

    assert client.cancelled == 0
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "job_abc123" in logged
    assert "TIMED_OUT" in logged
    assert "execution_ms=300000" in logged


def test_submit_cancels_on_deadline():
    client = _FakeClient([{"status": "IN_PROGRESS"}] * 20)
    with pytest.raises(TimeoutError):
        runpod_render.submit(client, {"input": {}}, timeout=0.0001)
    assert client.cancelled == 1


def test_remote_requires_dedicated_endpoint(monkeypatch):
    monkeypatch.setenv("RUNPOD_RENDER_ENDPOINT_ID", "shared-whisper")
    monkeypatch.setenv("RUNPOD_WHISPERX_ENDPOINT_ID", "shared-whisper")
    with pytest.raises(ValueError):
        runpod_render.remote("video.mp4", {}, 1, "vid", "task")


def test_renderer_for_fails_closed_by_default(monkeypatch, pilot_env):
    called = {"remote": 0, "local": 0}

    def fake_remote(**kwargs):
        called["remote"] += 1
        raise RuntimeError("unavailable")

    def fake_local(**kwargs):
        called["local"] += 1
        return {"clip_id": "cpu"}

    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: True)
    monkeypatch.delenv("RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK", raising=False)
    renderer = runpod_render.renderer_for(fake_local, selected=True)
    with pytest.raises(RuntimeError, match="GPU_RENDER_UNAVAILABLE"):
        renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t")
    assert called == {"remote": 1, "local": 0}


def test_renderer_for_logs_exception_detail_without_signed_urls(monkeypatch, pilot_env, caplog):
    signed = ("https://bucket.r2.cloudflarestorage.com/b/render-stage/" + "b" * 32
              + "/output?X-Amz-Signature=sekret123")

    def fake_remote(**kwargs):
        raise RuntimeError(f"RunPod TIMED_OUT (job_xyz789): stderr at {signed}")

    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: True)
    caplog.set_level(logging.DEBUG, logger="backend.services.runpod_render")

    renderer = runpod_render.renderer_for(lambda **kwargs: pytest.fail("local fallback"), selected=True)
    with pytest.raises(RuntimeError, match="GPU_RENDER_UNAVAILABLE"):
        renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t")

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "TIMED_OUT" in logged
    assert "job_xyz789" in logged
    assert "refusing local CPU fallback" in logged
    assert "X-Amz-Signature" not in logged
    assert "sekret123" not in logged


def test_renderer_for_tries_the_gpu_fallback_before_cpu(monkeypatch, pilot_env):
    called = {"remote": 0, "gpu": 0}

    def fake_remote(**kwargs):
        called["remote"] += 1
        raise RuntimeError("RunPod TIMED_OUT (job_fallback)")

    def fake_gpu(**kwargs):
        called["gpu"] += 1
        return {"clip_id": "loq-gpu"}

    fake_gpu.via_gpu = True
    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: True)
    renderer = runpod_render.renderer_for(fake_gpu, selected=True)
    assert renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t") == {"clip_id": "loq-gpu"}
    assert called == {"remote": 1, "gpu": 1}


def test_renderer_for_fails_closed_when_the_gpu_fallback_fails(monkeypatch, pilot_env):
    def fake_remote(**kwargs):
        raise RuntimeError("RunPod FAILED")

    def fake_gpu(**kwargs):
        raise RuntimeError("LOQ GPU offline")

    fake_gpu.via_gpu = True
    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: True)
    renderer = runpod_render.renderer_for(fake_gpu, selected=True)
    with pytest.raises(RuntimeError, match="RunPod and fallback GPU failed"):
        renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t")


def test_renderer_for_allows_explicit_local_fallback(monkeypatch, pilot_env):
    called = {"remote": 0, "local": 0}

    def fake_remote(**kwargs):
        called["remote"] += 1
        raise RuntimeError("unavailable")

    def fake_local(**kwargs):
        called["local"] += 1
        return {"clip_id": "cpu"}

    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: True)
    monkeypatch.setenv("RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK", "1")
    renderer = runpod_render.renderer_for(fake_local, selected=True)
    assert renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t") == {"clip_id": "cpu"}
    assert called == {"remote": 1, "local": 1}


def test_renderer_for_uses_local_for_ineligible_clip(monkeypatch, pilot_env):
    called = {"remote": 0, "local": 0}

    def fake_remote(**kwargs):
        called["remote"] += 1

    def fake_local(**kwargs):
        called["local"] += 1
        return {"clip_id": "local"}

    monkeypatch.setattr(runpod_render, "remote", fake_remote)
    monkeypatch.setattr(runpod_render.jarvis_render, "eligible", lambda clip: False)
    renderer = runpod_render.renderer_for(fake_local, selected=True)
    assert renderer(clip={}, video_path="v.mp4", clip_index=1, video_id="v", task_id="t") == {"clip_id": "local"}
    assert called == {"remote": 0, "local": 1}


def test_renderer_for_local_when_not_selected():
    def fake_local(**kwargs):
        return "local"

    assert runpod_render.renderer_for(fake_local, selected=False) is fake_local


def test_unpack_writes_media_and_returns_result(tmp_path, monkeypatch):
    import io
    import json

    import backend.utils.config as config
    from backend.services import jarvis_render

    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    media = b"fake-mp4-bytes"
    header = {
        "render_ms": 1234,
        "result": {"clip_id": "abc123", "duration_s": 30},
        "video": len(media),
        "thumb": None,
        "captions": {"caption_words": []},
    }
    response = io.BytesIO(json.dumps(header).encode() + b"\n" + media)
    clip = {}
    out = jarvis_render.unpack(response, clip, "task", 1, "RunPod")
    assert out["file_path"].endswith("abc123.mp4")
    assert (tmp_path / "abc123.mp4").read_bytes() == media
    assert clip["caption_words"] == []


def test_unpack_rejects_bad_clip_id(tmp_path, monkeypatch):
    import io
    import json

    import backend.utils.config as config
    from backend.services import jarvis_render

    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    header = {"result": {"clip_id": "../evil"}, "video": 1, "thumb": None, "captions": {}}
    response = io.BytesIO(json.dumps(header).encode() + b"\nX")
    with pytest.raises(ValueError):
        jarvis_render.unpack(response, {}, "task", 1, "RunPod")


# --- runpod_handler: child timeout and sanitized failure reporting ---------

_DIGEST = "f" * 64
_CHILD_STDERR = (
    b"Traceback (most recent call last):\n"
    b"  File jarvis_render.py, line 42, in serve\n"
    b"RuntimeError: ffmpeg exited 137 while reading "
    b"https://bucket.r2.cloudflarestorage.com/b/render-stage/" + b"c" * 32
    + b"/input?X-Amz-Signature=deadbeef\n"
    b"Authorization: Bearer sk-live-1234567890\n"
)

_HANDLER_JOB = {"input": {"source": "https://source", "result": "https://result", "sha256": _DIGEST}}


def _install_fake_child(monkeypatch, *, exit_code=0, timed_out=False):
    """Replace the renderer child so failures are deterministic and offline."""
    calls = {"timeouts": []}
    state = {"waits": 0}

    class FakeChild:
        def __init__(self, cmd, stdin=None, stdout=None, stderr=None, **kwargs):
            # A pid that cannot exist keeps os.killpg from signalling a real group.
            self.pid = 4194311
            if stderr is not None:
                stderr.write(_CHILD_STDERR)
                stderr.flush()

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def wait(self, timeout=None):
            calls["timeouts"].append(timeout)
            state["waits"] += 1
            if timed_out and state["waits"] == 1:
                raise subprocess.TimeoutExpired(["renderer"], timeout)
            return exit_code

    monkeypatch.setattr(
        runpod_handler.subprocess, "Popen", FakeChild,
    )
    monkeypatch.setattr(
        runpod_handler, "transfer",
        lambda url, file, *, upload=False: None if upload else _DIGEST,
    )
    return calls


@pytest.mark.parametrize("raw,expected", [
    (None, 285), ("", 285), ("45", 45), ("10", 30), ("99999", 3600),
    ("abc", 285), ("60.0", 60), ("-5", 30),
])
def test_handler_timeout_is_configurable_and_bounded(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("RUNPOD_HANDLER_TIMEOUT", raising=False)
    else:
        monkeypatch.setenv("RUNPOD_HANDLER_TIMEOUT", raw)
    assert runpod_handler.handler_timeout() == expected


def test_handler_reports_timeout_with_redacted_stderr(monkeypatch):
    monkeypatch.setenv("RUNPOD_HANDLER_TIMEOUT", "45")
    calls = _install_fake_child(monkeypatch, timed_out=True)

    error = runpod_handler.handler(_HANDLER_JOB)["error"]

    assert "timed out after 45s" in error
    assert "ffmpeg exited 137" in error
    assert calls["timeouts"][0] == 45
    assert "X-Amz-Signature" not in error
    assert "deadbeef" not in error
    assert "sk-live-1234567890" not in error


def test_handler_reports_exit_code_with_redacted_stderr(monkeypatch, caplog):
    monkeypatch.setenv("RUNPOD_HANDLER_TIMEOUT", "120")
    calls = _install_fake_child(monkeypatch, exit_code=137)
    caplog.set_level(logging.DEBUG, logger="backend.services.runpod_handler")

    error = runpod_handler.handler(_HANDLER_JOB)["error"]

    assert "exited with code 137" in error
    assert "ffmpeg exited 137" in error
    assert calls["timeouts"][0] == 120
    assert "X-Amz-Signature" not in error
    assert "deadbeef" not in error
    assert "sk-live-1234567890" not in error

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "exited with code 137" in logged
    assert "deadbeef" not in logged


def test_handler_timeout_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("RUNPOD_HANDLER_TIMEOUT", raising=False)
    calls = _install_fake_child(monkeypatch, exit_code=1)

    runpod_handler.handler(_HANDLER_JOB)

    assert calls["timeouts"][0] == runpod_handler.DEFAULT_HANDLER_TIMEOUT == 285


def test_redact_strips_signed_queries_and_tokens():
    text = ("failed https://bucket.r2.cloudflarestorage.com/b?X-Amz-Signature=deadbeef"
            "&X-Amz-Credential=credentialvalue Authorization: Bearer sk-live-xyz")

    cleaned = runpod_handler.redact(text)

    assert "cloudflarestorage.com/b?<redacted>" in cleaned
    assert "deadbeef" not in cleaned
    assert "credentialvalue" not in cleaned
    assert "sk-live-xyz" not in cleaned
    assert len(runpod_handler.redact("x" * 5000)) <= runpod_handler.ERROR_SNIPPET_CHARS + 3



def test_status_500_recovers_without_second_render(monkeypatch):
    import httpx
    client = _FakeClient([])
    paths = []
    def get(path, *, timeout):
        paths.append(path)
        if len(paths) == 1:
            return httpx.Response(500)
        return _FakeResponse({"status": "COMPLETED", "output": {"sha256": "d" * 64}})
    monkeypatch.setattr(client, "get", get)
    assert runpod_render.submit(client, {}, timeout=30) == "d" * 64
    assert paths == ["status/job_abc123"] * 2
    assert client.posts == ["run"]


def test_azure_compose_forwards_gpu_and_segment_flags_with_safe_defaults():
    from pathlib import Path

    compose = Path(__file__).resolve().parents[2] / "deploy" / "azure" / "docker-compose.yml"
    text = compose.read_text()
    worker_section = text.split("\n  worker-premium:\n", 1)[1].split("\n  bgutil:\n", 1)[0]

    expected = {
        "AZURE_CPU_SEGMENTS": '"${AZURE_CPU_SEGMENTS:-0}"',
        "WINDOW_FETCH_ENABLED": '"${WINDOW_FETCH_ENABLED:-0}"',
        "RUNPOD_RENDER_ENABLED": '"${RUNPOD_RENDER_ENABLED:-0}"',
        "RUNPOD_RENDER_PERCENT": '"${RUNPOD_RENDER_PERCENT:-0}"',
        "RUNPOD_RENDER_TASK_IDS": '"${RUNPOD_RENDER_TASK_IDS:-}"',
        "RUNPOD_RENDER_ENDPOINT_ID": '"${RUNPOD_RENDER_ENDPOINT_ID:-}"',
        "RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK": '"${RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK:-0}"',
        "RUNPOD_RENDER_MAX_WIDTH": '"${RUNPOD_RENDER_MAX_WIDTH:-1920}"',
        "RUNPOD_RENDER_TIMEOUT": '"${RUNPOD_RENDER_TIMEOUT:-450}"',
        "RENDER_R2_HOST": '"${RENDER_R2_HOST:-}"',
    }
    for key, expr in expected.items():
        assert f"{key}: {expr}" in worker_section, f"missing {key}: {expr} in worker-premium"


def test_runpod_dockerfile_installs_framing_deps_and_smokes_pipeline():
    from pathlib import Path

    dockerfile = Path(__file__).resolve().parents[2] / "deploy" / "runpod" / "Dockerfile"
    text = dockerfile.read_text()

    assert "pyyaml" in text.lower()
    assert "scenedetect==0.6.7.1" in text
    assert "from framing.run import run_pipeline" in text
    assert "from framing.solo_recovery import repair_tracks" in text
    assert "load_config()" in text
    assert "s2_shots.SCENEDETECT_AVAILABLE" in text
    assert "YuNetFaceDetector" in text
    assert "ENV NVIDIA_VISIBLE_DEVICES=all" in text
