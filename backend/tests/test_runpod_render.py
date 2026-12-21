"""RunPod premium render pilot: routing, transport guards and fallback."""
import hashlib

import pytest

from backend.services import runpod_render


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

    def get(self, path):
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
