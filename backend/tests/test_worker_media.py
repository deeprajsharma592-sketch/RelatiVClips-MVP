"""Offline checks of the worker handoff with real SigV4 requests and a fake bucket."""

import hashlib
import json
import tempfile
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from backend.database.models import ClipModel
from backend.services import clip_storage, worker_media
from backend.utils import config


class Bucket:
    def __init__(self):
        self.objects = {}
        self.requests = []
        self.bad_head = None

    def handle(self, request):
        self.requests.append(request)
        assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=test/")
        assert request.url.host == "r2.invalid"
        if request.url.path == "/media":
            assert request.url.params["prefix"] == "clips/"
            return httpx.Response(200, content=b"<ListBucketResult/>")
        assert not request.url.query
        key = request.url.path.removeprefix("/media/")
        if request.method == "PUT":
            body = request.read()
            assert request.headers["x-amz-content-sha256"] == hashlib.sha256(body).hexdigest()
            assert request.headers["content-length"] == str(len(body))
            assert request.headers["cache-control"] == "private, no-store"
            self.objects[key] = body
            return httpx.Response(200)
        if key not in self.objects:
            return httpx.Response(404)
        if request.method == "HEAD":
            size = len(self.objects[key])
            if self.bad_head and key.endswith(self.bad_head):
                size += 1
            return httpx.Response(200, headers={"Content-Length": str(size)})
        if request.method == "GET":
            return httpx.Response(200, content=self.objects[key])
        assert request.method == "DELETE"
        del self.objects[key]
        return httpx.Response(204)


@pytest.fixture(autouse=True)
def bucket(monkeypatch, tmp_path):
    monkeypatch.setenv("R2_ENDPOINT", "https://r2.invalid")
    monkeypatch.setenv("R2_BUCKET", "media")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "fake-secret")
    monkeypatch.setenv("R2_MAX_BYTES", "9000000")
    monkeypatch.delenv("R2_PUBLIC_URL", raising=False)
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    bucket = Bucket()
    transport = httpx.MockTransport(bucket.handle)
    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=transport))
    return bucket


def test_source_round_trip_is_private_and_task_scoped(bucket, tmp_path):
    upload = tmp_path / "personal-name.MOV"
    data = b"source" * 200_000
    upload.write_bytes(data)
    key = worker_media.stage_source("task", str(upload))
    upload.unlink()
    assert key.startswith("sources/task/") and key.endswith(".MOV")
    assert "personal-name" not in key and "?" not in key
    assert [request.method for request in bucket.requests] == ["PUT", "HEAD"]
    for invalid in (key.replace("task", "task2"), key + "?sig=abc", key + "/../other.mp4", "clips/task/a.mp4"):
        with pytest.raises(ValueError):
            worker_media.hydrate_source("task", invalid)
        with pytest.raises(ValueError):
            worker_media.delete_source("task", invalid)
    assert len(bucket.requests) == 2
    first = Path(worker_media.hydrate_source("task", key))
    second = Path(worker_media.hydrate_source("task", key))
    assert first != second and first.suffix == second.suffix == ".MOV"
    assert first.read_bytes() == second.read_bytes() == data
    worker_media.delete_source("task", key)
    worker_media.delete_source("task", key)
    assert not bucket.objects


def test_bad_source_verification_cleans_up_remote_and_local_files(bucket, tmp_path):
    upload = tmp_path / "input.mkv"
    upload.write_bytes(b"video")
    bucket.bad_head = ".mkv"
    with pytest.raises(RuntimeError, match="verification"):
        worker_media.stage_source("task", str(upload))
    assert not bucket.objects
    bucket.bad_head = None
    key = worker_media.stage_source("task", str(upload))
    bucket.objects[key] = b"wrong"
    with pytest.raises(RuntimeError, match="verification"):
        worker_media.hydrate_source("task", key)
    assert list(tmp_path.iterdir()) == [upload]


def test_source_fails_closed_without_private_r2(bucket, monkeypatch, tmp_path):
    upload = tmp_path / "private.mp4"
    upload.write_bytes(b"private")
    monkeypatch.setenv("R2_PUBLIC_URL", "https://cdn.invalid")
    with pytest.raises(RuntimeError, match="private R2"):
        worker_media.stage_source("task", str(upload))
    monkeypatch.delenv("R2_BUCKET")
    with pytest.raises(RuntimeError, match="requires R2"):
        worker_media.stage_source("task", str(upload))
    assert not bucket.requests


def test_cache_hits_get_fresh_rows_and_verified_per_claim_media(bucket, tmp_path):
    video = tmp_path / "render.mp4"
    video.write_bytes(b"video")
    (tmp_path / "render_thumb.jpg").write_bytes(b"jpeg")
    stale_url = "https://expired.invalid/video?X-Amz-Signature=secret"
    cached = {
        "task_id": "previous", "clip_id": "render", "file_path": str(video),
        "video_path": str(video), "storage_url": stale_url, "download_url": stale_url,
        "thumbnail_url": stale_url, "thumb_storage_url": stale_url, "storage_key": "old",
        "start": 5, "end": 15, "duration_s": 10, "hashtags": ["#a", "#b"],
        "story_score": 82.3, "caption_words": [{"w": "Hello"}],
        "caption_style": {"font": {"file": "font.ttf", "file_path": str(video)}, "preview": stale_url},
    }
    rows = [
        worker_media.stage_clips(task, claim, [cached])[0]
        for task, claim in [("new", "lease-secret"), ("new", "retry"), ("other", "another")]
    ]
    assert len({row["clip_id"] for row in rows}) == 3
    assert len({row["storage_key"].rsplit("/", 1)[0] for row in rows}) == 3
    assert cached["clip_id"] == "render" and cached["storage_url"] == stale_url
    for forbidden in ("lease-secret", str(tmp_path), "X-Amz-", "expired.invalid", "file_path"):
        assert forbidden not in json.dumps(rows)
    clip = ClipModel(**rows[0])
    assert clip.task_id == "new" and clip.clip_id != "render" and len(clip.clip_id) <= 36
    assert clip.hashtags == "#a #b" and clip.story_score == 82
    assert clip.caption_words == cached["caption_words"]
    assert clip.caption_style == {"font": {"file": "font.ttf"}, "preview": None}
    assert not clip.file_path and not clip.storage_url
    assert clip.storage_key.startswith("clips/new/")
    playable, thumb = clip_storage.resolve_clip_urls(clip.storage_key, clip.storage_url, clip.thumb_storage_url)
    assert "X-Amz-Signature=" in playable and "X-Amz-Signature=" in thumb
    assert bucket.objects[urlsplit(playable).path.removeprefix("/media/")] == b"video"
    assert bucket.objects[urlsplit(thumb).path.removeprefix("/media/")] == b"jpeg"


def test_cache_lookup_by_id_and_batch_failure_cleanup(bucket, tmp_path):
    (tmp_path / "first.mp4").write_bytes(b"first")
    (tmp_path / "second.webm").write_bytes(b"second")
    clips = [{"clip_id": "first"}, {"clip_id": "second"}]
    row = worker_media.stage_clips("job", "winner", clips[:1])[0]
    assert row["thumb_storage_url"] is None
    bucket.bad_head = ".webm"
    with pytest.raises(RuntimeError, match="verification"):
        worker_media.stage_clips("job", "loser", clips)
    assert bucket.objects == {row["storage_key"]: b"first"}


def test_missing_and_empty_renders_cannot_complete(bucket, tmp_path):
    render = tmp_path / "gone.mp4"
    clip = {"clip_id": "gone", "file_path": str(render), "storage_key": "unverified"}
    with pytest.raises(RuntimeError, match="missing"):
        worker_media.stage_clips("task", "claim", [clip])
    render.touch()
    with pytest.raises(RuntimeError, match="empty"):
        worker_media.stage_clips("task", "claim", [clip])
    assert not bucket.requests


def test_thumbnail_and_clip_overlap_and_failed_verification_cleans_both(bucket, tmp_path, monkeypatch):
    from threading import Barrier
    (tmp_path / "clip.mp4").write_bytes(b"video")
    (tmp_path / "clip_thumb.jpg").write_bytes(b"thumbnail")
    bucket.bad_head = "_thumb.jpg"
    rendezvous = Barrier(2, timeout=3)
    put = worker_media._put

    def synced_put(*args):
        rendezvous.wait()
        put(*args)

    monkeypatch.setattr(worker_media, "_put", synced_put)
    with pytest.raises(RuntimeError, match="verification"):
        worker_media.stage_clips("job", "claim", [{"clip_id": "clip"}])
    assert bucket.objects == {}
