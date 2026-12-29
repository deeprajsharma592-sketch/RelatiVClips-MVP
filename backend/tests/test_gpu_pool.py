import subprocess
from types import SimpleNamespace

import pytest

from backend import loq_gpu, overflow
from backend.services import jarvis_render as gpu


@pytest.fixture
def pool(monkeypatch, tmp_path):
    monkeypatch.setenv("JL_POOL_LOQ", "1")
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "loq")
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    monkeypatch.setattr(gpu, "_remote", lambda lease, **kw: "l4")
    monkeypatch.setattr(gpu, "_transfer", lambda ssh_host, **kw: ssh_host)
    return gpu.renderer_for(object(), lambda **kw: "local")


def test_split_and_kill_switch(pool, monkeypatch):
    assert [pool(clip={}, clip_index=i) for i in range(1, 5)] == ["l4", "loq", "l4", "loq"]
    assert pool(clip={"creative_options": {"library_media": ["private"]}}, clip_index=2) == "local"
    monkeypatch.delenv("JL_POOL_LOQ")
    assert pool(clip={}, clip_index=2) == "l4"


def test_contention_skips_loq(pool):
    with gpu._fallback_slot():
        assert pool(clip={}, clip_index=2) == "l4"


def test_fallback_slot_times_out_instead_of_blocking_forever(tmp_path, monkeypatch):
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    with gpu._fallback_slot():
        with pytest.raises(TimeoutError, match="Fallback GPU slot busy"):
            with gpu._fallback_slot(opportunistic=False, timeout=0.05):
                pass


def test_loq_refusal_and_both_down(pool, monkeypatch):
    calls = []

    def refuse(**kw):
        calls.append("loq")
        raise subprocess.CalledProcessError(75, "ssh")

    monkeypatch.setattr(gpu, "_transfer", refuse)
    assert pool(clip={}, clip_index=2) == "l4"
    monkeypatch.setattr(gpu, "_remote", lambda *a, **kw: pytest.fail("unexpected L4"))
    assert gpu.renderer_for(None, lambda **kw: "local")(clip={}, clip_index=1) == "local"
    assert calls == ["loq", "loq"]


def test_both_fail_once(pool, monkeypatch):
    calls = []

    def fail(*args, **kw):
        calls.append(kw.get("ssh_host", "l4"))
        raise TimeoutError()

    monkeypatch.setattr(gpu, "_remote", fail)
    monkeypatch.setattr(gpu, "_transfer", fail)
    assert pool(clip={}, clip_index=2) == "local"
    assert calls == ["loq", "l4"]


@pytest.mark.parametrize("reading,allowed", [("5120, 59", True), ("5119, 0", False),
                                             ("6000, 60", False), ("N/A, 0", False)])
def test_spare_capacity(monkeypatch, reading, allowed):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=reading))
    assert loq_gpu.gpu_available() is allowed


def test_spare_slot_exclusive_and_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(loq_gpu, "resources_ok", lambda: True)
    monkeypatch.setattr(loq_gpu, "gpu_available", lambda: True)
    with loq_gpu.spare_slot() as first, loq_gpu.spare_slot() as second:
        assert first and second is None
    monkeypatch.setattr(loq_gpu, "resources_ok", lambda: False)
    with loq_gpu.spare_slot() as denied:
        assert denied is None


def test_overflow_opt_in_preserves_roles(monkeypatch):
    monkeypatch.setenv("RUNPOD_API_KEY", "fixture")
    assert overflow.child_env("premium")["CUDA_VISIBLE_DEVICES"] == ""
    for role in ("free", "premium"):
        env = overflow.child_env(role, gpu=True)
        assert env["CUDA_VISIBLE_DEVICES"] == "0"
        assert env["FFMPEG_ENCODER"] == "nvenc"
        assert env["PIPELINE_CLIP_PARALLELISM"] == "1"
        assert bool(env["RUNPOD_API_KEY"]) == (role == "premium")


def test_four_overlapping_jobs_share_loq_and_jarvis(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    monkeypatch.setenv("JL_POOL_LOQ", "1")
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "loq")
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    (tmp_path / "ready").touch()
    barrier = Barrier(4, timeout=5)

    def transfer(task_id, ssh_host="l4", **kwargs):
        barrier.wait()
        return task_id, ssh_host

    monkeypatch.setattr(gpu, "_transfer", transfer)
    render = gpu.renderer_for(SimpleNamespace(name=str(tmp_path / "lease")), lambda **kw: None)
    with ThreadPoolExecutor(max_workers=4) as executor:
        jobs = [executor.submit(render, clip={}, clip_index=2, task_id=i) for i in range(4)]
        results = [job.result(timeout=10) for job in jobs]
    assert [task for task, host in results] == list(range(4))
    assert sorted(host for task, host in results) == ["l4", "l4", "l4", "loq"]
    with gpu._fallback_slot(opportunistic=True), gpu._slot(tmp_path, timeout=0):
        pass
