"""Synchronous R2 handoff between API hosts and leased render workers."""

from __future__ import annotations

import hashlib
import re
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx

from ..utils.task_store import TaskStore
from . import clip_storage as storage
from .pipeline_metrics import timed


_SOURCE_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".flv", ".wmv"}


def _config(task_id: str, *, source: bool = False) -> dict[str, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", task_id):
        raise ValueError("Invalid media task ID")
    cfg = storage._r2_config()
    if not cfg:
        raise RuntimeError("Worker media requires R2 storage")
    if source and cfg["public_url"]:
        raise RuntimeError("Worker uploads require a private R2 bucket")
    return cfg


@contextmanager
def _client():
    try:
        with httpx.Client(timeout=120.0) as client:
            yield client
    except (httpx.HTTPError, OSError):
        raise RuntimeError("Worker media transfer failed") from None


def _signed(cfg: dict, method: str, key: str, digest: str = storage._EMPTY_SHA256):
    url, host, uri = storage._r2_object_url(cfg, key)
    headers = storage.sign_r2_headers(
        method, uri, host, digest, access_key=cfg["access_key"],
        secret_key=cfg["secret_key"], region=cfg["region"],
    )
    return url, headers


def _put(client: httpx.Client, cfg: dict, key: str, path: Path, digest: str, size: int) -> None:
    if not size:
        raise RuntimeError("Cannot stage empty media")
    url, headers = _signed(cfg, "PUT", key, digest)
    headers["Content-Length"] = str(size)
    headers["Cache-Control"] = "private, no-store"
    headers["Content-Type"] = (
        "image/jpeg" if path.suffix == ".jpg"
        else storage._VIDEO_CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    )
    response = storage.put_worker_file(client, url, headers, path)
    if not response.is_success:
        raise RuntimeError("R2 media upload failed")


def _verify(client: httpx.Client, cfg: dict, key: str, size: int) -> None:
    url, headers = _signed(cfg, "HEAD", key)
    response = client.head(url, headers=headers)
    if response.status_code != 200 or response.headers.get("content-length") != str(size):
        raise RuntimeError("R2 media verification failed")


def stage_source(task_id: str, path: str) -> str:
    """Store a validated upload outside the prunable clips prefix, returning only its key."""
    cfg = _config(task_id, source=True)
    local = Path(path)
    if local.suffix.lower() not in _SOURCE_EXTENSIONS:
        raise ValueError("Unsupported source extension")
    with _client() as client:
        if not local.is_file():
            raise RuntimeError("Source upload is missing")
        digest, size = storage._sha256_and_size(local)
        key = f"sources/{task_id}/{digest}{local.suffix}"
        _put(client, cfg, key, local, digest, size)
        try:
            _verify(client, cfg, key, size)
        except Exception:
            storage._delete_r2_object(cfg, key, client=client)
            raise
    return key


def _validate_source(task_id: str, key: str) -> None:
    if not re.fullmatch(rf"sources/{re.escape(task_id)}/[0-9a-f]{{64}}\.[A-Za-z0-9]+", key):
        raise ValueError("Invalid source key for task")
    if Path(key).suffix.lower() not in _SOURCE_EXTENSIONS:
        raise ValueError("Unsupported source extension")


def hydrate_source(task_id: str, key: str) -> str:
    """Stream to a unique private temp file. The worker owns cleanup after success."""
    _validate_source(task_id, key)
    cfg = _config(task_id, source=True)
    url, headers = _signed(cfg, "GET", key)
    digest = hashlib.sha256()
    with _client() as client:
        with client.stream("GET", url, headers=headers) as response:
            if response.status_code != 200:
                raise RuntimeError("R2 source download failed")
            temp = tempfile.NamedTemporaryFile(prefix="worker-", suffix=Path(key).suffix, delete=False)
            try:
                with temp:
                    for chunk in response.iter_bytes(storage._UPLOAD_CHUNK_BYTES):
                        digest.update(chunk)
                        temp.write(chunk)
                    size = temp.tell()
                if (
                    not size
                    or response.headers.get("content-length") != str(size)
                    or digest.hexdigest() != Path(key).stem
                ):
                    raise RuntimeError("Downloaded source verification failed")
            except BaseException:
                Path(temp.name).unlink(missing_ok=True)
                raise
    return temp.name


def delete_source(task_id: str, key: str) -> None:
    """Idempotently remove only a source belonging to this task."""
    _validate_source(task_id, key)
    cfg = _config(task_id, source=True)
    if not storage._delete_r2_object(cfg, key):
        raise RuntimeError("R2 source deletion failed")


def _portable_metadata(value):
    if isinstance(value, dict):
        return {
            name: _portable_metadata(item)
            for name, item in value.items()
            if name.lower().split("_")[-1] not in {"path", "dir", "url"}
        }
    if isinstance(value, (list, tuple)):
        return [_portable_metadata(item) for item in value]
    if isinstance(value, Path):
        return None
    if isinstance(value, str) and (
        re.match(r"^(?:file://|/|[A-Za-z]:[\\/]|\\\\|\.\.?[\\/])", value)
        or "x-amz-signature=" in value.lower()
    ):
        return None
    return value


def stage_clips(task_id: str, claim_token: str, clips: list[dict]) -> list[dict]:
    """Return ClipModel rows with fresh IDs, since renderer IDs repeat on cache hits.

    Private thumbnails use the local route until resolve_clip_urls signs the
    sibling of storage_key at read time. No signed URLs belong in these rows.
    """
    if not claim_token or not claim_token.strip() or not clips:
        raise ValueError("A worker claim and rendered clips are required")
    cfg = _config(task_id)
    claim = hashlib.sha256(claim_token.encode()).hexdigest()
    prefix = f"clips/{task_id}/{claim}"
    rows = []
    files = {}
    with _client() as client:
        for clip in clips:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", clip.get("clip_id") or ""):
                raise ValueError("Invalid rendered clip ID")
            video, thumb = storage._resolve_local_clip_files(clip)
            if not video or video.suffix.lower() not in storage._VIDEO_CONTENT_TYPES:
                raise RuntimeError("Rendered clip missing or unsupported")

            clip_id = uuid.uuid4().hex
            key = f"{prefix}/{clip_id}{video.suffix.lower()}"
            files[key] = video
            row = TaskStore._build_clip_rows(task_id, [clip])[0]
            row.pop("file_path")
            row["viral_title"] = (row["viral_title"] or "")[:200]
            row["hashtags"] = row["hashtags"][:500]
            for field in ("caption_words", "caption_style", "caption_layout", "subject_track", "edit_document", "take_selection"):
                row[field] = _portable_metadata(row[field])
            row.update(clip_id=clip_id, storage_key=key, storage_url=None, thumb_storage_url=None)
            if thumb and thumb.stat().st_size:
                thumb_key = f"{prefix}/{clip_id}_thumb.jpg"
                files[thumb_key] = thumb
                row["thumb_storage_url"] = (
                    f"{cfg['public_url']}/{thumb_key}" if cfg["public_url"] else f"/thumbnail/{clip_id}"
                )
            rows.append(row)

        sizes = {key: path.stat().st_size for key, path in files.items()}
        if not all(sizes.values()):
            raise RuntimeError("Cannot stage empty media")
        with timed("storage_budget"):
            if not storage.enforce_r2_storage_budget(sum(sizes.values()), cfg=cfg, client=client, prune=False):
                raise RuntimeError("R2 clip storage budget exceeded")
        uploaded = []

        def transfer(key):
            digest, size = storage._sha256_and_size(files[key])
            _put(client, cfg, key, files[key], digest, size)
            uploaded.append(key)
            _verify(client, cfg, key, sizes[key])

        try:
            with timed("storage_transfer"):
                if len(files) == 1:
                    transfer(next(iter(files)))
                else:
                    # Overlap the thumbnail and video round trips. Join all in-flight
                    # requests before rolling back any partially uploaded batch.
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        list(pool.map(transfer, files))
        except Exception:
            for key in uploaded:
                storage._delete_r2_object(cfg, key, client=client)
            raise
    return rows
