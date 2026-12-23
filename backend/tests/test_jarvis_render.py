import json
import subprocess

import pytest

from backend.services import jarvis_render as gpu
from backend.services.jarvis_compute import Controller


class Instances:
    machine_id = 42
    name = "pilot"
    gpu_type = "L4"
    num_gpus = 1

    def __init__(self):
        self.status = "Paused"
        self.events = []

    def get(self, machine):
        assert machine == 42
        return self

    def resume(self, machine):
        self.events.append("resume")
        self.status = "Running"
        return self

    def pause(self, machine):
        self.events.append("pause")
        self.status = "Paused"
        return True


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("RELATIV_JOB_DIR", raising=False)
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    monkeypatch.setenv("JL_RENDER_ENABLED", "1")
    (tmp_path / "heartbeat").touch()
    api = Instances()
    return Controller(tmp_path, api, 42, 500), api


def test_shared_worker_and_45_second_idle(setup):
    controller, api = setup
    controller.tick(0)
    assert not api.events
    with gpu.acquire():
        controller.tick(1)
        with gpu.acquire():
            controller.tick(2)
        controller.tick(65)
    controller.tick(66)
    controller.tick(110)
    assert api.events == ["resume"]
    with gpu.acquire():
        controller.tick(110.5)
    controller.tick(111)
    controller.tick(156)
    assert api.events == ["resume", "pause"]
    assert controller.state["spent"] == 155


def test_restart_and_budget_drain(setup, tmp_path):
    controller, api = setup
    with gpu.acquire():
        controller.tick(1)
        controller = Controller(tmp_path, api, 42, 10)
        controller.tick(3)
        assert controller.ready.exists()
        controller.tick(15)
        assert gpu.acquire() is None
        assert api.events == ["resume"]
    controller.tick(16)
    controller.tick(61)
    assert api.events == ["resume", "pause"]
    assert gpu.acquire() is None


def test_disabled_or_unmanaged(setup, monkeypatch):
    controller, api = setup
    api.status = "Running"
    with gpu.acquire():
        controller.tick(1)
    controller.tick(70)
    assert api.events == []
    monkeypatch.delenv("JL_RENDER_ENABLED")
    assert gpu.acquire() is None
    assert gpu.renderer_for(None, len) is len
    assert not gpu.eligible({"creative_options": {"library_media": ["a"]}})


def test_transport_and_truncated_response(setup, tmp_path, monkeypatch):
    from backend.utils import config
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    source = tmp_path / "input.mp4"
    source.write_bytes(b"segment")
    controller, _ = setup

    def run(cmd, stdin, stdout, timeout):
        assert json.loads(stdin.readline())["clip"]["video_source_start"] == 30
        assert stdin.read() == b"segment"
        header = dict(result={"clip_id": "safe"}, video=5, thumb=3, captions={"caption_words": ["one"]})
        stdout.write(json.dumps(header).encode() + b"\n" + media)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with gpu.acquire() as lease:
        controller.tick(1)
        render = gpu.renderer_for(lease, lambda **kw: "local")
        clip = {"video_source_start": 30}
        options = dict(clip=clip, video_path=source, video_id="video", task_id="task", clip_index=1)
        media = b"bad"
        assert render(**options) == "local"
        assert not (tmp_path / "safe.mp4").exists()
        media = b"moviejpg"
        assert render(**options)["clip_id"] == "safe"
        assert clip["caption_words"] == ["one"]
        assert (tmp_path / "safe_thumb.jpg").read_bytes() == b"jpg"


def test_cuda_failure_retries_yunet_on_cpu(tmp_path, monkeypatch):
    from framing import vision
    path = tmp_path / "face.onnx"
    path.touch()
    calls = []

    def create(*args, **kwargs):
        calls.append("backend_id" in kwargs)
        if calls[-1]:
            raise vision.cv2.error("CUDA unavailable")
        return object()

    detector = vision.YuNetFaceDetector(path)
    detector._cuda = True
    monkeypatch.setattr(vision.cv2.FaceDetectorYN, "create", create)
    assert detector._ensure(320, 180)
    assert calls == [True, False]


def test_unconfirmed_pause_is_retried(setup, monkeypatch):
    controller, api = setup
    with gpu.acquire():
        controller.tick(0)
    controller.tick(1)
    with monkeypatch.context() as patch:
        patch.setattr(api, "pause", lambda _: False)
        with pytest.raises(RuntimeError):
            controller.tick(46)
    assert controller.state["started"] == 0
    controller.tick(47)
    assert api.events == ["resume", "pause"]


def test_pending_pause_retains_ledger(setup, monkeypatch):
    controller, api = setup
    with gpu.acquire():
        controller.tick(1)
    controller.tick(2)

    def pause(_):
        api.status = "Pausing"
        return True

    monkeypatch.setattr(api, "pause", pause)
    controller.tick(47)
    assert controller.state["started"] == 1
    assert not controller.ready.exists()
    api.status = "Paused"
    controller.tick(50)
    assert controller.state["spent"] == 49


def test_job_child_retains_lease_through_publication(setup, monkeypatch):
    import atexit
    controller, api = setup
    cleanup = []
    monkeypatch.setenv("RELATIV_JOB_DIR", "fixture")
    monkeypatch.setattr(atexit, "register", lambda fn, fd: cleanup.append((fn, fd)))
    with gpu.acquire():
        controller.tick(1)
    try:
        controller.tick(2)
        controller.tick(70)
        assert api.events == ["resume"]
    finally:
        for fn, fd in cleanup:
            fn(fd)
    controller.tick(71)
    controller.tick(116)
    assert api.events == ["resume", "pause"]


def test_wrong_gpu_never_resumed(setup):
    controller, api = setup
    api.gpu_type = "H100"
    with gpu.acquire(), pytest.raises(ValueError):
        controller.tick(1)
    assert not api.events


def test_concurrent_jobs_share_three_slots_and_release_on_failure(setup, tmp_path):
    controller, _ = setup
    with gpu.acquire(), gpu.acquire():
        controller.tick(1)
        with gpu._slot(tmp_path), gpu._slot(tmp_path):
            with pytest.raises(ValueError):
                with gpu._slot(tmp_path):
                    with pytest.raises(TimeoutError):
                        with gpu._slot(tmp_path, timeout=0):
                            pytest.fail("fourth render started")
                    raise ValueError("failed transfer")
            with gpu._slot(tmp_path, timeout=0):
                pass


def test_grant_reserve_only_blocks_resume(setup):
    controller, api = setup
    controller.can_resume = lambda: False
    with gpu.acquire(), pytest.raises(RuntimeError, match="reserve"):
        controller.tick(1)
    assert api.events == []
    assert controller.state["started"] is None
    controller.can_resume = lambda: True
    with gpu.acquire():
        controller.tick(2)
    controller.can_resume = lambda: False
    controller.tick(3)
    controller.tick(48)
    assert api.events == ["resume", "pause"]


def test_pilot_stops_busy_gpu_and_survives_restart(setup, tmp_path):
    from types import SimpleNamespace
    from backend.services.jarvis_compute import LaunchBudget, GRANT_FLOOR, MAX_SECONDS, MAX_RATE

    assert MAX_SECONDS * MAX_RATE <= 1900 * 3600 < (MAX_SECONDS + 1) * MAX_RATE
    assert GRANT_FLOOR == 8144
    _, api = setup
    api.region = "india-noida-01"
    api.public_ip = "8.8.8.8"
    offer = SimpleNamespace(region=api.region, workload_type="vm", gpu_type="L4", price_per_hour=41.31)
    balance = SimpleNamespace(grants=10044)
    account = SimpleNamespace(currency=lambda: "INR", gpu_availability=lambda: [offer], balance=lambda: balance)
    budget = LaunchBudget(account)
    controller = Controller(tmp_path, api, 42, 999999, budget=budget)
    with gpu.acquire():
        controller.tick(1)
        assert api.events == ["resume"]
        assert "HostName 8.8.8.8" in (tmp_path / "gpu.conf").read_text()
        balance.grants = GRANT_FLOOR
        controller.tick(31)
        assert api.events == ["resume", "pause"]
        assert not controller.ready.exists()
    assert gpu.acquire() is None
    controller = Controller(tmp_path, api, 42, 999999, budget=budget)
    assert controller.state["spent"] == 30
    assert controller.limit == MAX_SECONDS


def test_budget_denies_price_increase_expiry_or_unavailable_balance():
    from types import SimpleNamespace
    from backend.services.jarvis_compute import LaunchBudget, EXPIRES

    offer = SimpleNamespace(region="india-noida-01", workload_type="vm", gpu_type="L4", price_per_hour=42)
    account = SimpleNamespace(currency=lambda: "INR", gpu_availability=lambda: [offer],
                              balance=lambda: SimpleNamespace(grants=10044))
    budget = LaunchBudget(account)
    assert not budget.check(1, starting=True)
    offer.price_per_hour = 41.31
    assert budget.check(32, starting=True)
    account.balance = lambda: None
    assert not budget.check(63)
    assert not budget.check(EXPIRES, starting=True)


def test_resume_changes_id_and_restart_pauses_replacement(setup, tmp_path, monkeypatch):
    controller, api = setup
    monkeypatch.setattr(api, "get", lambda mid: api if mid == api.machine_id else pytest.fail("stale ID"))

    def resume(mid):
        assert mid == 42
        api.machine_id = 77
        api.status = "Running"
        return api

    monkeypatch.setattr(api, "resume", resume)
    with gpu.acquire():
        controller.tick(1)
    restored = Controller(tmp_path, api, 42, 500)
    assert restored.machine_id == 77
    restored.tick(2)
    restored.tick(47)
    assert api.status == "Paused"


def test_recover_replaced_id_after_interrupted_resume(setup, monkeypatch, tmp_path):
    controller, api = setup
    api.template = "vm"
    api.region = "india-noida-01"

    def interrupted(_):
        api.machine_id = 99
        api.status = "Running"
        raise TimeoutError

    monkeypatch.setattr(api, "resume", interrupted)
    with gpu.acquire(), pytest.raises(TimeoutError):
        controller.tick(1)
    restored = Controller(tmp_path, api, 42, 500)
    monkeypatch.setattr(api, "list", lambda: [api], raising=False)
    def get_current(mid):
        if mid != 99:
            raise LookupError
        return api
    monkeypatch.setattr(api, "get", get_current)
    restored.tick(3)
    restored.tick(48)
    assert restored.machine_id == 99
    assert api.events == ["pause"]


def test_failed_resume_while_paused_does_not_burn_budget_and_recovers_idle_id(setup, monkeypatch, tmp_path):
    controller, api = setup
    api.template = "vm"
    api.region = "india-noida-01"
    # First tick learns instance name and fails resume while VM remains Paused.
    calls = {"resume": 0}

    def flaky_resume(mid):
        calls["resume"] += 1
        if calls["resume"] == 1:
            raise RuntimeError("APIError")
        api.status = "Running"
        api.events.append("resume")
        return api

    monkeypatch.setattr(api, "list", lambda: [api], raising=False)
    monkeypatch.setattr(api, "resume", flaky_resume)
    with gpu.acquire():
        with pytest.raises(RuntimeError, match="APIError"):
            controller.tick(10)
        assert controller.state["started"] is None
        assert controller.state["spent"] == 0
        # Next tick after APIError must not add 15s of phantom budget, and must retry.
        controller.tick(25)
        assert controller.state["spent"] == 0
        assert api.status == "Running"
        assert controller.ready.exists()
    controller.tick(26)
    controller.tick(72)
    assert controller.state["spent"] == 47
    assert controller.state["started"] is None

    # Now simulate provider replacing machine_id while Paused (started is None).
    api.machine_id = 105
    monkeypatch.setattr(api, "get", lambda mid: api if mid == 105 else (_ for _ in ()).throw(LookupError()))
    monkeypatch.setattr(api, "resume", lambda mid: (setattr(api, "status", "Running"), api)[1])
    with gpu.acquire():
        controller.tick(80)
        assert controller.machine_id == 105
        assert controller.state["current"] == 105


def test_ready_waits_for_open_ssh_port_when_check_ssh_enabled(setup, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from backend.services import jarvis_compute
    from backend.services.jarvis_compute import LaunchBudget

    _, api = setup
    api.region = "india-noida-01"
    api.public_ip = "8.8.8.8"
    offer = SimpleNamespace(region=api.region, workload_type="vm", gpu_type="L4", price_per_hour=41.31)
    balance = SimpleNamespace(grants=10044)
    account = SimpleNamespace(currency=lambda: "INR", gpu_availability=lambda: [offer], balance=lambda: balance)
    controller = Controller(tmp_path, api, 42, 500, budget=LaunchBudget(account), check_ssh=True)

    probe = iter([False, True])
    monkeypatch.setattr(jarvis_compute, "_port_open", lambda host, port=22, timeout=2.0: next(probe))
    with gpu.acquire():
        controller.tick(1)
        assert api.status == "Running"
        assert not controller.ready.exists()
        controller.tick(2)
        assert controller.ready.exists()


def test_acquire_tolerates_longer_resume_heartbeat_window(monkeypatch, tmp_path):
    import os
    import time

    hb = tmp_path / "heartbeat"
    hb.touch()
    now = time.time()
    os.utime(hb, (now - 30, now - 30))
    monkeypatch.setenv("JL_RENDER_ENABLED", "1")
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    monkeypatch.delenv("RELATIV_JOB_DIR", raising=False)

    lease = gpu.acquire()
    assert lease is not None
    lease.close()

    os.utime(hb, (now - 90, now - 90))
    assert gpu.acquire() is None


def test_zero_free_devices_marks_unavailable_without_resume_or_spent(tmp_path):
    from types import SimpleNamespace
    class ZeroCapacityAPI:
        def __init__(self):
            self.events = []
            self.status = "Paused"
            self.machine_id = 42
            self.name = "pilot"
            self.template = "vm"
            self.gpu_type = "L4"
            self.num_gpus = 1
            self.region = "india-noida-01"

        def currency(self):
            return "INR"

        def balance(self):
            return SimpleNamespace(grants=10040)

        def gpu_availability(self):
            return [SimpleNamespace(gpu_type="L4", region="india-noida-01", workload_type="vm", price_per_hour=41.31, num_free_devices=0)]

        def get(self, _):
            return self

        def resume(self, _):
            self.events.append("resume")
            raise AssertionError("resume should not be called with 0 free devices")

    api = ZeroCapacityAPI()
    (tmp_path / "jobs").touch()
    import fcntl
    from backend.services.jarvis_compute import LaunchBudget
    lease = (tmp_path / "jobs").open("a")
    fcntl.flock(lease, fcntl.LOCK_SH)
    try:
        controller = Controller(tmp_path, api, 42, 500, budget=LaunchBudget(api))
        controller.tick(1)
        assert not (tmp_path / "exhausted").exists()
        assert (tmp_path / "unavailable").exists()
        assert controller.state["spent"] == 0
        assert controller.state["started"] is None
    finally:
        lease.close()


def test_failed_resume_while_paused_with_budget_does_not_burn_spent_and_backs_off(tmp_path):
    from types import SimpleNamespace
    class CapacityErrorAPI:
        def __init__(self):
            self.resume_calls = 0
            self.status = "Paused"
            self.machine_id = 42
            self.name = "pilot"
            self.template = "vm"
            self.gpu_type = "L4"
            self.num_gpus = 1
            self.region = "india-noida-01"

        def currency(self):
            return "INR"

        def balance(self):
            return SimpleNamespace(grants=10040)

        def gpu_availability(self):
            return [SimpleNamespace(gpu_type="L4", region="india-noida-01", workload_type="vm", price_per_hour=41.31, num_free_devices=1)]

        def get(self, _):
            return self

        def list(self):
            return [self]

        def resume(self, _):
            self.resume_calls += 1
            raise RuntimeError("APIError: insufficient capacity")

    api = CapacityErrorAPI()
    (tmp_path / "jobs").touch()
    import fcntl
    from backend.services.jarvis_compute import LaunchBudget
    lease = (tmp_path / "jobs").open("a")
    fcntl.flock(lease, fcntl.LOCK_SH)
    try:
        controller = Controller(tmp_path, api, 42, 500, budget=LaunchBudget(api))
        with pytest.raises(RuntimeError, match="APIError"):
            controller.tick(10)
        assert api.resume_calls == 1
        assert controller.state["started"] is None
        assert controller.state["spent"] == 0
        assert (tmp_path / "unavailable").exists()
        controller.tick(25)  # within 45s backoff -> should not retry resume
        assert api.resume_calls == 1
        assert controller.state["spent"] == 0
    finally:
        lease.close()


def test_unavailable_fails_slot_immediately_and_routes_to_loq_fallback(monkeypatch, tmp_path):
    (tmp_path / "heartbeat").touch()
    (tmp_path / "unavailable").touch()
    monkeypatch.setenv("JL_RENDER_ENABLED", "1")
    monkeypatch.setenv("JL_CONTROL_DIR", str(tmp_path))
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "relativ-gpu-fallback")
    assert gpu.acquire() is None

    calls = []
    monkeypatch.setattr(gpu, "_transfer", lambda **kw: calls.append(kw.get("ssh_host")) or {"clip_id": "fb"})
    render = gpu.renderer_for(None, lambda **kw: {"local": True})
    result = render(video_path="in.mp4", clip={"start": 0, "end": 10}, clip_index=1, video_id="v", task_id="t")
    assert result == {"clip_id": "fb"}
    assert calls == ["relativ-gpu-fallback"]

    # Also fail fast inside _slot without sleeping 60s when unavailable marker appears.
    started = gpu.time.monotonic()
    with pytest.raises(TimeoutError):
        with gpu._slot(tmp_path, timeout=60):
            pass
    assert gpu.time.monotonic() - started < 1.0


def test_launch_idle_pause(tmp_path, monkeypatch):
    monkeypatch.setenv("JL_IDLE_PAUSE_SECONDS", "300")
    api = Instances()
    controller = Controller(tmp_path, api, 42, 500)
    api.status = "Running"
    controller.state["started"] = 1
    controller.ready.touch()
    controller.tick(10)
    controller.tick(309)
    assert not api.events
    controller.tick(310)
    assert api.events == ["pause"]


def test_isolated_then_burst_idle_grace(tmp_path, monkeypatch, setup):
    monkeypatch.setenv("JL_IDLE_PAUSE_SECONDS", "300")
    _, api = setup
    controller = Controller(tmp_path, api, 42, 1500)
    with gpu.acquire(through_publication=False):
        controller.tick(1)
    controller.tick(2)
    controller.tick(91)
    assert api.events == ["resume"]
    controller.tick(92)
    assert api.events == ["resume", "pause"]
    for t in (100, 150):
        with gpu.acquire(through_publication=False):
            controller.tick(t)
        controller.tick(t + 1)
    controller.tick(330)
    assert api.events[-1] == "resume"
    controller.tick(331)
    assert api.events[-1] == "pause"


def test_warmup_release_on_selection_failure(setup, monkeypatch):
    controller, api = setup
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setenv("RELATIV_JOB_DIR", "fixture")

    def pipeline(**kwargs):
        assert not kwargs["gpu_lease"].closed
        controller.tick(1)
        raise ValueError("no candidates")

    with pytest.raises(ValueError, match="no candidates"):
        gpu.with_warmup(pipeline, video_duration_s=480)
    controller.tick(2)
    controller.tick(47)
    assert api.events == ["resume", "pause"]
    assert "gpu_lease" not in gpu.with_warmup(dict, video_duration_s=1815)
    assert "gpu_lease" not in gpu.with_warmup(dict, video_duration_s=90, creative_options={"library_media": ["private"]})


def test_cold_first_clip_can_use_loq(setup, monkeypatch):
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "loq")
    monkeypatch.setenv("JL_POOL_LOQ", "1")
    monkeypatch.setattr(gpu, "_transfer", lambda ssh_host="l4", **kw: ssh_host)
    with gpu.acquire() as lease:
        render = gpu.renderer_for(lease, lambda **kw: "local")
        assert render(clip={}, clip_index=1) == "loq"
        setup[0].tick(1)
        assert render(clip={}, clip_index=1) == "l4"


@pytest.mark.parametrize("miss", [False, True])
def test_loq_skips_return_upload_or_retries_inline(tmp_path, monkeypatch, miss):
    from backend.utils import config
    from backend.services import loq_segments
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setenv("JL_POOL_LOQ", "1")
    source = tmp_path / "input.mp4"
    source.write_bytes(b"original segment")
    requests = []

    def run(cmd, stdin, stdout, timeout):
        data = json.loads(stdin.readline())
        requests.append(stdin.read())
        if len(requests) == 1:
            assert data["slice_sha256"] == loq_segments.digest(source)
            if miss:
                return subprocess.CompletedProcess(cmd, 76)
        else:
            assert "slice_sha256" not in data
        header = dict(result={"clip_id": "safe"}, video=5, thumb=0, render_ms=10, captions={})
        stdout.write(json.dumps(header).encode() + b"\nmovie")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    result = gpu._transfer(source, {}, 2, "video", "task", ssh_host="loq")
    assert result["clip_id"] == "safe"
    assert requests == ([b"", b"original segment"] if miss else [b""])


def test_unpack_logs_only_known_render_metrics(tmp_path, monkeypatch, caplog):
    import io
    from backend.utils import config
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    metrics = {"stage_ms": {"composition": 125, "tracking": "private", "unlisted": 123},
               "encoder": "h264_nvenc", "path": "ffmpeg_static_crop"}
    result = {"clip_id": "sample", "framing_qa": {"render_metrics": metrics}}
    header = dict(result=result, video=5, thumb=0, render_ms=160, captions={})
    with caplog.at_level("INFO", logger=gpu.__name__):
        gpu.unpack(io.BytesIO(json.dumps(header).encode() + b"\nmovie"), {}, "task", 1, "RunPod")
    assert "path=ffmpeg_static_crop encoder=h264_nvenc" in caplog.text
    assert "'composition': 125" in caplog.text
    assert "private" not in caplog.text and "unlisted" not in caplog.text


def test_gpu_only_refuses_cpu_but_keeps_library_media(monkeypatch):
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "relativ-gpu-fallback")

    def busy(*args, **kwargs):
        raise TimeoutError("GPU slot busy")

    local = lambda **kwargs: {"local": True}
    monkeypatch.setattr(gpu, "_fallback_remote", busy)
    render = gpu.renderer_for(None, local, gpu_only=True)
    assert render.via_gpu is True
    with pytest.raises(RuntimeError, match="GPU_RENDER_UNAVAILABLE"):
        render(video_path="v.mp4", clip={}, clip_index=1, video_id="v", task_id="t")
    library = {"creative_options": {"library_media": True}}
    assert render(video_path="v.mp4", clip=library, clip_index=1, video_id="v", task_id="t") == {"local": True}


def test_unpack_and_remote_forward_preflight_abort(tmp_path, monkeypatch):
    import io
    from backend.services import runpod_render
    from backend.utils import config

    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    abort_result = {"clip_id": "c1", "preflight_aborted": True, "framing_qa": {"preflight_aborted": True}}
    header = dict(result=abort_result, video=0, thumb=0, render_ms=42, captions={})
    out = gpu.unpack(io.BytesIO(json.dumps(header).encode() + b"\n"), {}, "task", 1, "RunPod")
    assert out["preflight_aborted"] is True
    assert not (tmp_path / "c1.mp4").exists()

    forwarded = []
    monkeypatch.setattr(gpu, "_transfer", lambda *a, **kw: forwarded.append(kw.get("preflight_fail_fast")) or {"file_path": "ok.mp4"})
    render_loq = gpu.renderer_for(object(), lambda **kw: "local")
    monkeypatch.setenv("JL_FALLBACK_RENDER_HOST", "loq")
    monkeypatch.setenv("JL_POOL_LOQ", "1")
    render_loq = gpu.renderer_for(object(), lambda **kw: "local")
    assert render_loq(video_path="v.mp4", clip={}, clip_index=2, video_id="v", task_id="t", preflight_fail_fast=True) == {"file_path": "ok.mp4"}
    assert forwarded == [True]

    rp_seen = []
    monkeypatch.setattr(runpod_render, "remote", lambda *a, **kw: rp_seen.append(kw.get("preflight_fail_fast")) or {"file_path": "rp.mp4"})
    render_rp = runpod_render.renderer_for(lambda **kw: "local", selected=True)
    assert render_rp(video_path="v.mp4", clip={}, clip_index=1, video_id="v", task_id="t", preflight_fail_fast=True) == {"file_path": "rp.mp4"}
    assert rp_seen == [True]
