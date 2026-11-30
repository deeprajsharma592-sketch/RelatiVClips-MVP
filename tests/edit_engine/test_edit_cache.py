"""Content-hash cache tests: deterministic keys, atomic hit path, no failure caching."""

from __future__ import annotations

import json
import threading

import pytest

from backend.pipeline.edit_cache import EditCache


def test_key_is_deterministic_and_sensitive_to_every_input(tmp_path):
    cache = EditCache(tmp_path)
    base = dict(
        stage="transcript",
        source_id="youtube:abc",
        start=1.0,
        end=16.0,
        params={"model": "base", "vad": True},
    )
    first = cache.key(**base)
    assert first == cache.key(**base)

    assert first != cache.key(**{**base, "stage": "layout"})
    assert first != cache.key(**{**base, "start": 2.0})
    assert first != cache.key(**{**base, "params": {"model": "base", "vad": False}})
    assert first != cache.key(**{**base, "pipeline_version": "edit-v2"})


def test_same_source_bytes_and_range_reuse_the_entry(tmp_path):
    cache = EditCache(tmp_path)
    source = b"fake-source-bytes"
    a = cache.key("transcript", source=source, start=0, end=10, params={"m": 1})
    b = cache.key("transcript", source=b"fake-source-bytes", start=0, end=10, params={"m": 1})
    assert a == b


def test_json_hit_path_and_manifest(tmp_path):
    cache = EditCache(tmp_path)
    key = cache.key("transcript", source_id="clip-1", start=0, end=5, params={})
    assert cache.get("transcript", key).hit is False

    entry = cache.put_json("transcript", key, {"segments": [{"text": "hi"}]}, elapsed_s=0.2)
    assert entry.hit
    manifest = json.loads(cache.manifest_path(key).read_text())
    assert manifest["stage"] == "transcript"
    assert manifest["key"] == key
    assert manifest["files"][0]["name"] == "payload.json"

    value, hit = cache.get_json("transcript", key)
    assert hit is True
    assert value == {"segments": [{"text": "hi"}]}
    stats = cache.stats()
    assert stats["hits"] >= 1
    assert stats["entries"] == 1


def test_file_artifacts_round_trip(tmp_path):
    cache = EditCache(tmp_path)
    source = tmp_path / "output.mp4"
    source.write_bytes(b"fake-mp4")
    key = cache.key("render", source_id="clip", start=0, end=5, params={})
    cache.put_file("render", key, source)
    cached = cache.get_file("render", key)
    assert cached is not None
    assert cached.read_bytes() == b"fake-mp4"


def test_missing_or_corrupt_manifest_is_a_miss(tmp_path):
    cache = EditCache(tmp_path)
    key = cache.key("layout", source_id="clip", start=0, end=5, params={})
    assert cache.get("layout", key).hit is False

    cache.put_json("layout", key, {"ok": True})
    manifest = cache.manifest_path(key)
    manifest.write_text("{not json", encoding="utf-8")
    assert cache.get("layout", key).hit is False


def test_short_or_deleted_file_is_a_miss(tmp_path):
    cache = EditCache(tmp_path)
    key = cache.key("detections", source_id="clip", start=0, end=5, params={})
    cache.put_json("detections", key, {"boxes": []})
    payload = cache.stage_dir(key) / "payload.json"
    payload.write_text("{}", encoding="utf-8")
    assert cache.get("detections", key).hit is False


def test_cached_json_never_caches_failures(tmp_path):
    cache = EditCache(tmp_path)
    key = cache.key("transcript", source_id="clip", start=0, end=5, params={})
    calls = {"n": 0}

    def fail():
        calls["n"] += 1
        raise RuntimeError("whisper exploded")

    with pytest.raises(RuntimeError):
        cache.cached_json("transcript", key, fail)
    assert cache.get("transcript", key).hit is False
    assert not cache.stage_dir(key).exists()

    value, hit, elapsed = cache.cached_json("transcript", key, lambda: {"segments": []})
    assert hit is False
    assert value == {"segments": []}
    assert calls["n"] == 1


def test_concurrent_put_of_the_same_key_leaves_one_valid_entry(tmp_path):
    cache = EditCache(tmp_path)
    key = cache.key("captions", source_id="clip", start=0, end=5, params={})
    barrier = threading.Barrier(4)

    def worker(index):
        barrier.wait()
        cache.put_json("captions", key, {"worker": index})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert cache.get("captions", key).hit is True
    assert len([p for p in tmp_path.iterdir() if p.is_dir()]) == 1
