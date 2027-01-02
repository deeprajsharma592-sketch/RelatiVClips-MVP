"""Focused local mocked tests for P0.3 Qwen contention telemetry and bounded waiting."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import threading
import time
import urllib.error

from PIL import Image
import pytest

from backend.pipeline.unified_edit import semantic_vision as vision

fcntl = pytest.importorskip("fcntl")


def _valid_qwen_body(
    *,
    expression: str = "smiling",
    load_ns: int = 100_000_000,
    prompt_eval_ns: int = 200_000_000,
    eval_ns: int = 300_000_000,
    total_ns: int = 600_000_000,
    done_reason: str = "stop",
    done: bool = True,
    response_obj: dict | None = None,
) -> bytes:
    payload = response_obj or {
        "expression": expression,
        "confidence": 0.9,
        "protected_moment_candidate": True,
        "visible_product": None,
        "gestures": [],
        "demonstration_active": False,
        "framing_note": "mid",
    }
    return json.dumps({
        "done": done,
        "done_reason": done_reason,
        "load_duration": load_ns,
        "prompt_eval_duration": prompt_eval_ns,
        "eval_duration": eval_ns,
        "total_duration": total_ns,
        "prompt_eval_count": 100,
        "eval_count": 40,
        "response": json.dumps(payload),
    }).encode("utf-8")


def _make_jpeg(rgb: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), rgb).save(buf, format="JPEG")
    return buf.getvalue()


@contextlib.contextmanager
def _hold_file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _file_lock_is_held(lock_path: Path) -> bool:
    if not lock_path.exists():
        return False
    with lock_path.open("a+") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            return False


def test_separates_file_lock_wait_from_ollama_inference_on_contended_success(tmp_path, monkeypatch):
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"video-contention-success")
    lock_file = tmp_path / "gpu.lock"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    def fake_urlopen(req, timeout=0):
        time.sleep(0.045)
        return io.BytesIO(_valid_qwen_body())

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)

    acquired = threading.Event()

    def hold_briefly():
        with _hold_file_lock(lock_file):
            acquired.set()
            time.sleep(0.085)

    holder = threading.Thread(target=hold_briefly)
    holder.start()
    assert acquired.wait(timeout=2.0)
    try:
        summary = vision.extract_semantic_frame_observations(
            vid,
            duration=4.0,
            max_frames=1,
            timeout_sec=2.0,
            lock_wait_timeout_sec=1.0,
            total_deadline_sec=5.0,
        )
    finally:
        holder.join(timeout=2.0)

    assert summary.available is True
    assert summary.status == "live_vlm"
    assert summary.degraded is False
    assert summary.degraded_reason == ""

    perf = summary.perf_telemetry
    assert perf["contention_detected"] is True
    assert perf["contention_events"] == 1
    assert perf["lock_acquisitions"] == 1
    assert perf["lock_timeouts"] == 0
    assert perf["inference_timeouts"] == 0
    assert perf["deadline_timeouts"] == 0
    assert perf["attempts_total"] == 1
    assert perf["retry_count"] == 0
    assert perf["file_lock_wait_ms_total"] >= 50.0
    assert perf["lock_wait_ms_total"] >= 50.0
    assert perf["thread_lock_wait_ms_total"] < 25.0
    assert perf["inference_ms_total"] >= 30.0
    assert perf["lock_hold_ms_total"] >= 30.0
    # Lock wait and inference are measured independently, not conflated
    assert perf["lock_hold_ms_total"] < perf["lock_wait_ms_total"] + perf["inference_ms_total"]

    entry = perf["per_frame"][0]
    assert entry["attempt"] == 1
    assert entry["is_retry"] is False
    assert entry["outcome"] == "ok"
    assert entry["timed_out_stage"] is None
    assert entry["lock_acquired"] is True
    assert entry["contended"] is True
    assert entry["file_lock_wait_ms"] >= 50.0
    assert entry["inference_ms"] >= 30.0


def test_bounded_file_lock_timeout_degrades_explicitly_without_calling_ollama_or_caching(tmp_path, monkeypatch):
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"video-lock-timeout")
    lock_file = tmp_path / "gpu.lock"
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    calls = {"n": 0}

    def unexpected_urlopen(req, timeout=0):
        calls["n"] += 1
        return io.BytesIO(_valid_qwen_body())

    monkeypatch.setattr(vision.urllib.request, "urlopen", unexpected_urlopen)

    with _hold_file_lock(lock_file):
        t0 = time.monotonic()
        summary = vision.extract_semantic_frame_observations(
            vid,
            duration=10.0,
            max_frames=3,
            cache_dir=cache_dir,
            timeout_sec=10.0,
            lock_wait_timeout_sec=0.06,
            total_deadline_sec=15.0,
        )
        elapsed = time.monotonic() - t0

    assert elapsed < 0.6
    assert calls["n"] == 0
    assert summary.available is False
    assert summary.status == "unavailable"
    assert summary.degraded is True
    assert summary.degraded_reason == "gpu_lock_timeout"
    assert summary.timed_out_frames == 1
    assert summary.failed_frames == 1
    assert summary.observations == ()

    perf = summary.perf_telemetry
    assert perf["lock_timeouts"] == 1
    assert perf["inference_timeouts"] == 0
    assert perf["lock_acquisitions"] == 0
    assert perf["contention_detected"] is True
    assert perf["file_lock_wait_ms_total"] >= 40.0
    assert perf["lock_wait_ms_total"] >= 40.0
    assert perf["inference_ms_total"] == 0.0
    assert perf["degraded"] is True
    assert perf["degraded_reason"] == "gpu_lock_timeout"
    assert perf["per_frame"][0]["outcome"] == "lock_timeout"
    assert perf["per_frame"][0]["timed_out_stage"] == "lock"
    assert perf["per_frame"][0]["lock_acquired"] is False
    assert list(cache_dir.glob("semantic_vlm_*.json")) == []
    # In-process lock was cleanly released in finally
    assert not vision._OLLAMA_SEMANTIC_LOCK.locked()


def test_thread_lock_contention_respects_env_bound_and_releases_cleanly(tmp_path, monkeypatch):
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"video-thread-lock")
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(tmp_path / "gpu.lock"))
    monkeypatch.setenv("SEMANTIC_VLM_LOCK_WAIT_TIMEOUT_SEC", "0.06")
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((40, 50, 60)))
    monkeypatch.setattr(vision.urllib.request, "urlopen", lambda req, timeout=0: io.BytesIO(_valid_qwen_body()))

    held = threading.Event()
    release = threading.Event()

    def hold_thread_lock():
        vision._OLLAMA_SEMANTIC_LOCK.acquire()
        held.set()
        try:
            release.wait(timeout=2.0)
        finally:
            vision._OLLAMA_SEMANTIC_LOCK.release()

    t = threading.Thread(target=hold_thread_lock)
    t.start()
    assert held.wait(timeout=2.0)
    try:
        summary = vision.extract_semantic_frame_observations(
            vid,
            duration=4.0,
            max_frames=2,
            timeout_sec=5.0,
            total_deadline_sec=10.0,
        )
    finally:
        release.set()
        t.join(timeout=2.0)

    assert summary.available is False
    assert summary.degraded is True
    assert summary.degraded_reason == "gpu_lock_timeout"
    assert summary.perf_telemetry["lock_timeouts"] == 1
    assert summary.perf_telemetry["thread_lock_wait_ms_total"] >= 40.0
    assert summary.perf_telemetry["file_lock_wait_ms_total"] == 0.0
    assert summary.perf_telemetry["inference_ms_total"] == 0.0
    assert summary.perf_telemetry["lock_wait_timeout_sec"] == 0.06

    # After release, a follow-up run succeeds without lock leakage
    recovered = vision.extract_semantic_frame_observations(vid, duration=4.0, max_frames=1)
    assert recovered.available is True
    assert recovered.degraded is False
    assert recovered.perf_telemetry["lock_acquisitions"] == 1


def test_retry_measures_lock_wait_and_inference_separately_and_releases_lock_between_attempts(tmp_path, monkeypatch):
    vid = tmp_path / "retry.mp4"
    vid.write_bytes(b"video-retry")
    lock_file = tmp_path / "gpu.lock"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((15, 25, 35)))

    attempt_num = {"n": 0}
    interleaved_lock_acquired = {"ok": False}

    def fake_urlopen(req, timeout=0):
        attempt_num["n"] += 1
        time.sleep(0.03)
        if attempt_num["n"] == 1:
            return io.BytesIO(_valid_qwen_body(done_reason="length", done=False))
        return io.BytesIO(_valid_qwen_body(expression="focused"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)

    # Intercept json.loads only to prove GPU lock is NOT held during response parsing/retry prep
    real_json_loads = json.loads
    first_parse_checked = {"done": False}

    def spy_loads(raw, *args, **kwargs):
        if isinstance(raw, (bytes, bytearray)) and not first_parse_checked["done"]:
            first_parse_checked["done"] = True
            assert not vision._OLLAMA_SEMANTIC_LOCK.locked()
            assert not _file_lock_is_held(lock_file)
            # Another caller can acquire and hold the GPU lock between attempt 1 and retry attempt 2
            holder_ready = threading.Event()

            def contend_retry():
                with _hold_file_lock(lock_file):
                    interleaved_lock_acquired["ok"] = True
                    holder_ready.set()
                    time.sleep(0.065)

            th = threading.Thread(target=contend_retry)
            th.start()
            assert holder_ready.wait(timeout=2.0)
        return real_json_loads(raw, *args, **kwargs)

    monkeypatch.setattr(vision.json, "loads", spy_loads)

    summary = vision.extract_semantic_frame_observations(
        vid,
        duration=3.0,
        max_frames=1,
        timeout_sec=5.0,
        lock_wait_timeout_sec=1.0,
    )

    assert summary.available is True
    assert summary.degraded is False
    assert interleaved_lock_acquired["ok"] is True

    perf = summary.perf_telemetry
    assert perf["attempts_total"] == 2
    assert perf["retry_count"] == 1
    assert perf["lock_acquisitions"] == 2
    assert perf["contention_detected"] is True
    assert perf["contention_events"] == 1

    a1, a2 = perf["per_frame"]
    assert a1["attempt"] == 1 and a1["is_retry"] is False and a1["budget"] == 220
    assert a1["outcome"] == "retry_invalid_response"
    assert a1["inference_ms"] >= 20.0
    assert a1["lock_wait_ms"] < 25.0

    assert a2["attempt"] == 2 and a2["is_retry"] is True and a2["budget"] == 1536
    assert a2["outcome"] == "ok"
    assert a2["contended"] is True
    assert a2["file_lock_wait_ms"] >= 35.0
    assert a2["inference_ms"] >= 20.0
    assert perf["inference_ms_total"] >= a1["inference_ms"] + a2["inference_ms"] - 0.5


def test_inference_timeout_recorded_separately_from_lock_wait_and_releases_lock(tmp_path, monkeypatch):
    vid = tmp_path / "slow_ollama.mp4"
    vid.write_bytes(b"video-inference-timeout")
    lock_file = tmp_path / "gpu.lock"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    def slow_timeout_urlopen(req, timeout=0):
        time.sleep(0.04)
        raise urllib.error.URLError(TimeoutError("Read timed out"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", slow_timeout_urlopen)

    started = threading.Event()

    def brief_contention():
        with _hold_file_lock(lock_file):
            started.set()
            time.sleep(0.055)

    holder = threading.Thread(target=brief_contention)
    holder.start()
    assert started.wait(timeout=2.0)
    try:
        summary = vision.extract_semantic_frame_observations(
            vid,
            duration=6.0,
            max_frames=3,
            timeout_sec=2.0,
            lock_wait_timeout_sec=1.0,
        )
    finally:
        holder.join(timeout=2.0)

    assert summary.available is False
    assert summary.status == "unavailable"
    assert summary.degraded is True
    assert summary.degraded_reason == "ollama_inference_timeout"
    assert summary.timed_out_frames == 1

    perf = summary.perf_telemetry
    assert perf["attempts_total"] == 1  # No 1536 retry after inference timeout
    assert perf["retry_count"] == 0
    assert perf["lock_acquisitions"] == 1
    assert perf["lock_timeouts"] == 0
    assert perf["inference_timeouts"] == 1
    assert perf["file_lock_wait_ms_total"] >= 30.0
    assert perf["inference_ms_total"] >= 25.0
    assert perf["per_frame"][0]["outcome"] == "inference_timeout"
    assert perf["per_frame"][0]["timed_out_stage"] == "inference"
    assert perf["per_frame"][0]["lock_acquired"] is True
    assert not vision._OLLAMA_SEMANTIC_LOCK.locked()
    assert not _file_lock_is_held(lock_file)


def test_valid_cache_reuse_bypasses_gpu_lock_even_under_full_contention(tmp_path, monkeypatch):
    vid = tmp_path / "cached.mp4"
    vid.write_bytes(b"video-cache-bypass")
    lock_file = tmp_path / "gpu.lock"
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    calls = {"n": 0}

    def fake_urlopen(req, timeout=0):
        calls["n"] += 1
        return io.BytesIO(_valid_qwen_body(expression="laughing"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)

    first = vision.extract_semantic_frame_observations(
        vid, duration=4.0, max_frames=1, cache_dir=cache_dir
    )
    assert first.available is True
    assert first.cache_hit is False
    assert calls["n"] == 1

    # Hold BOTH cross-process file lock and in-process thread lock; valid cache must still return immediately
    with _hold_file_lock(lock_file):
        vision._OLLAMA_SEMANTIC_LOCK.acquire()
        try:
            t0 = time.monotonic()
            second = vision.extract_semantic_frame_observations(
                vid,
                duration=4.0,
                max_frames=1,
                cache_dir=cache_dir,
                lock_wait_timeout_sec=0.05,
            )
            elapsed = time.monotonic() - t0
        finally:
            vision._OLLAMA_SEMANTIC_LOCK.release()

    assert elapsed < 0.2
    assert calls["n"] == 1
    assert second.available is True
    assert second.status == "cached_vlm"
    assert second.cache_hit is True
    assert second.degraded is False
    assert second.degraded_reason == ""
    assert second.observations[0].expression == "laughing"
    assert second.perf_telemetry["cache_hit"] is True
    assert second.perf_telemetry["lock_acquisitions"] == 0
    assert second.perf_telemetry["lock_wait_ms_total"] == 0.0
    assert second.perf_telemetry["inference_ms_total"] == 0.0
    assert second.perf_telemetry["contention_detected"] is False

    # A stale partial cache file on disk must NOT be served as a valid cache hit
    cache_files = list(cache_dir.glob("semantic_vlm_*.json"))
    assert len(cache_files) == 1
    poisoned = json.loads(cache_files[0].read_text(encoding="utf-8"))
    poisoned["partial"] = True
    cache_files[0].write_text(json.dumps(poisoned), encoding="utf-8")

    refreshed = vision.extract_semantic_frame_observations(
        vid, duration=4.0, max_frames=1, cache_dir=cache_dir
    )
    assert refreshed.cache_hit is False
    assert calls["n"] == 2


def test_gpu_lock_not_held_during_frame_extraction_dedup_or_product_qualification(tmp_path, monkeypatch):
    vid = tmp_path / "product.mp4"
    vid.write_bytes(b"video-product-lock-scope")
    lock_file = tmp_path / "gpu.lock"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))

    frames = [_make_jpeg((20, 40, 80)), _make_jpeg((20, 40, 80)), _make_jpeg((220, 180, 40))]
    idx = {"n": 0}
    lock_states: dict[str, list[bool]] = {"extract": [], "dedup": [], "qualify": [], "urlopen": []}

    def spy_extract(path, t, **kwargs):
        lock_states["extract"].append(vision._OLLAMA_SEMANTIC_LOCK.locked() or _file_lock_is_held(lock_file))
        i = min(idx["n"], len(frames) - 1)
        idx["n"] += 1
        return frames[i]

    real_is_redundant = vision._is_redundant_frame

    def spy_redundant(prev_sig, cur_sig, **kwargs):
        lock_states["dedup"].append(vision._OLLAMA_SEMANTIC_LOCK.locked() or _file_lock_is_held(lock_file))
        return real_is_redundant(prev_sig, cur_sig, **kwargs)

    real_qualify = vision._qualify_product

    def spy_qualify(obj):
        lock_states["qualify"].append(vision._OLLAMA_SEMANTIC_LOCK.locked() or _file_lock_is_held(lock_file))
        return real_qualify(obj)

    def spy_urlopen(req, timeout=0):
        lock_states["urlopen"].append(vision._OLLAMA_SEMANTIC_LOCK.locked() and _file_lock_is_held(lock_file))
        product_payload = {
            "expression": "smiling",
            "interaction": "holding",
            "visible_product": "can",
            "label_text": "ZERO ROAST",
            "gestures": ["holding"],
            "demonstration_active": True,
            "protected_moment_candidate": True,
            "framing_note": "ZERO ROAST on table",
            "confidence": 0.94,
        }
        return io.BytesIO(_valid_qwen_body(response_obj=product_payload))

    monkeypatch.setattr(vision, "_extract_jpeg_frame", spy_extract)
    monkeypatch.setattr(vision, "_is_redundant_frame", spy_redundant)
    monkeypatch.setattr(vision, "_qualify_product", spy_qualify)
    monkeypatch.setattr(vision.urllib.request, "urlopen", spy_urlopen)

    summary = vision.extract_semantic_frame_observations(
        vid,
        duration=9.0,
        max_frames=3,
        product_mode=True,
        words=[{"word": "zero", "start": 0.5}, {"word": "roast", "start": 0.7}],
    )

    assert summary.available is True
    assert summary.degraded is False
    assert summary.perf_telemetry["frames_skipped_redundant"] == 1
    assert lock_states["extract"] and not any(lock_states["extract"])
    assert lock_states["dedup"] and not any(lock_states["dedup"])
    assert lock_states["qualify"] and not any(lock_states["qualify"])
    assert lock_states["urlopen"] == [True, True]
    # Existing product qualification & speech corroboration fixes remain intact
    assert summary.observations[0].visible_product == "can"
    assert "ZERO ROAST" in summary.observations[0].important_action
    assert summary.observations[0].framing_note == ""
    assert "ZERO ROAST" not in summary.observations[1].important_action


def test_total_deadline_stops_multi_frame_run_and_skips_retry_when_exhausted(tmp_path, monkeypatch):
    vid = tmp_path / "deadline.mp4"
    vid.write_bytes(b"video-deadline")
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(tmp_path / "gpu.lock"))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    calls = {"n": 0}

    def slow_urlopen(req, timeout=0):
        calls["n"] += 1
        time.sleep(0.08)
        return io.BytesIO(_valid_qwen_body())

    monkeypatch.setattr(vision.urllib.request, "urlopen", slow_urlopen)

    summary = vision.extract_semantic_frame_observations(
        vid,
        duration=12.0,
        max_frames=4,
        cache_dir=cache_dir,
        deduplicate_frames=False,
        timeout_sec=5.0,
        lock_wait_timeout_sec=5.0,
        total_deadline_sec=0.12,
    )

    assert summary.available is True
    assert summary.partial is True
    assert summary.degraded is True
    assert summary.degraded_reason == "partial_total_deadline_exceeded"
    assert calls["n"] < 4
    assert summary.perf_telemetry["deadline_timeouts"] >= 1
    assert list(cache_dir.glob("semantic_vlm_*.json")) == []

    # Retry attempt is skipped cleanly without acquiring lock when per-frame deadline is already exhausted
    retry_calls = {"n": 0}

    def truncated_slow_urlopen(req, timeout=0):
        retry_calls["n"] += 1
        time.sleep(0.08)
        return io.BytesIO(_valid_qwen_body(done_reason="length", done=False))

    monkeypatch.setattr(vision.urllib.request, "urlopen", truncated_slow_urlopen)

    retry_summary = vision.extract_semantic_frame_observations(
        vid,
        duration=4.0,
        max_frames=1,
        timeout_sec=0.05,
        lock_wait_timeout_sec=1.0,
        total_deadline_sec=5.0,
    )
    assert retry_calls["n"] == 1
    assert retry_summary.available is False
    assert retry_summary.degraded is True
    assert retry_summary.degraded_reason == "frame_deadline_exceeded"
    assert retry_summary.perf_telemetry["deadline_timeouts"] == 1
    assert retry_summary.perf_telemetry["attempts_total"] == 2
    assert retry_summary.perf_telemetry["retry_count"] == 1
    assert retry_summary.perf_telemetry["per_frame"][1]["outcome"] == "deadline_exceeded"
    assert retry_summary.perf_telemetry["per_frame"][1]["timed_out_stage"] == "deadline"
    assert retry_summary.perf_telemetry["per_frame"][1]["lock_acquired"] is False

    # Already-exhausted total deadline fails immediately without lock acquisition or inference
    zero_summary = vision.extract_semantic_frame_observations(
        vid,
        duration=4.0,
        max_frames=2,
        total_deadline_sec=0.0,
    )
    assert zero_summary.available is False
    assert zero_summary.degraded is True
    assert zero_summary.degraded_reason == "total_deadline_exceeded"
    assert zero_summary.perf_telemetry["deadline_timeouts"] == 1
    assert zero_summary.perf_telemetry["lock_acquisitions"] == 0
    assert zero_summary.perf_telemetry["inference_ms_total"] == 0.0


def test_concurrent_threads_serialize_gpu_access_and_report_contention(tmp_path, monkeypatch):
    vid1 = tmp_path / "a.mp4"
    vid2 = tmp_path / "b.mp4"
    vid1.write_bytes(b"video-a")
    vid2.write_bytes(b"video-b")
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(tmp_path / "gpu.lock"))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    state_lock = threading.Lock()
    in_flight = {"cur": 0, "max": 0}
    barrier = threading.Barrier(2, timeout=3.0)

    def fake_urlopen(req, timeout=0):
        with state_lock:
            in_flight["cur"] += 1
            in_flight["max"] = max(in_flight["max"], in_flight["cur"])
        try:
            time.sleep(0.065)
            return io.BytesIO(_valid_qwen_body())
        finally:
            with state_lock:
                in_flight["cur"] -= 1

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)

    def worker(path: Path):
        barrier.wait()
        return vision.extract_semantic_frame_observations(
            path,
            duration=3.0,
            max_frames=1,
            timeout_sec=3.0,
            lock_wait_timeout_sec=2.0,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker, vid1)
        f2 = pool.submit(worker, vid2)
        s1, s2 = f1.result(timeout=5.0), f2.result(timeout=5.0)

    assert in_flight["max"] == 1
    assert s1.available is True and s2.available is True
    assert s1.degraded is False and s2.degraded is False
    assert any(s.perf_telemetry["contention_detected"] for s in (s1, s2))
    assert max(s.perf_telemetry["lock_wait_ms_total"] for s in (s1, s2)) >= 40.0
    assert min(s.perf_telemetry["inference_ms_total"] for s in (s1, s2)) >= 45.0


def test_invalidate_and_refresh_propagates_contention_telemetry_and_degraded_status(tmp_path, monkeypatch):
    take_b = tmp_path / "take_b.mp4"
    take_b.write_bytes(b"take-b")
    lock_file = tmp_path / "gpu.lock"
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(lock_file))
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: _make_jpeg((10, 20, 30)))

    existing = {
        "available": True,
        "status": "live_vlm",
        "model": "qwen3-vl:4b",
        "observations": [
            {"t_cut": 0.5, "source_id": "take_a", "source_t": 0.5, "expression": "neutral", "gestures": []},
            {"t_cut": 3.0, "source_id": "take_a", "source_t": 3.0, "expression": "neutral", "gestures": []},
            {"t_cut": 6.5, "source_id": "take_c", "source_t": 1.5, "expression": "smiling", "gestures": []},
        ],
    }

    with _hold_file_lock(lock_file):
        updated = vision.invalidate_and_refresh_span_observations(
            existing,
            affected_cut_start=2.0,
            affected_cut_end=5.0,
            new_cut_start=2.0,
            new_cut_end=6.0,
            new_source_id="take_b",
            new_source_start=1.0,
            new_source_end=5.0,
            raw_sources={"take_b": str(take_b)},
            timeout_sec=2.0,
            lock_wait_timeout_sec=0.05,
        )

    assert updated["available"] is True
    assert updated["partial"] is True
    assert updated["degraded"] is True
    assert updated["degraded_reason"] == "restored_span:gpu_lock_timeout"
    assert updated["invalidated_count"] == 1
    assert updated["refreshed_count"] == 0
    assert [o["t_cut"] for o in updated["observations"]] == [0.5, 7.5]
    assert updated["perf_telemetry"]["lock_timeouts"] == 1
    assert updated["perf_telemetry"]["inference_ms_total"] == 0.0
    assert updated["perf_telemetry"]["lock_wait_ms_total"] >= 30.0
