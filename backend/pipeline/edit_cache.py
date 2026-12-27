"""Content-hash cache for heavy edit artefacts (AGENTIC_EDIT section 0.1 #6).

Layout on disk (one directory per content hash, so preview and final render
resolve the same entry)::

    cache/edit/<sha256>/
        manifest.json      # stage, source hash, range, params, files, sizes
        payload.json       # transcript / detections / layout / captions / fx
        output.mp4         # composed project or final render (when applicable)

The key is ``sha256(source bytes or source id + start/end + pipeline version +
stage + stage params)``. Failures are never written: the manifest is written
last, atomically, so a crash mid-stage leaves a temp directory that is not a
hit. Preview and final render both call :meth:`EditCache.get`, so the second
consumer reuses the first one's work.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

import engine_config
from schemas.edit_hash import normalise_params, sha256_bytes, sha256_file, sha256_json, sha256_text

log = logging.getLogger("relativ.edit_cache")

CACHE_SCHEMA_VERSION = "1.0.0"
MANIFEST_NAME = "manifest.json"


#: Keep in lockstep with ``edit_stages.PIPELINE_VERSION``. Stage callers pass
#: their pipeline version explicitly; this default covers preview/render keys.
DEFAULT_PIPELINE_VERSION = "edit-v2-curated"


def _pipeline_version() -> str:
    return engine_config.env("EDIT_PIPELINE_VERSION", default=DEFAULT_PIPELINE_VERSION)


def default_cache_root() -> Path:
    explicit = engine_config.env("EDIT_CACHE_DIR", default="")
    if explicit:
        return Path(explicit)
    return engine_config.REPO_ROOT / "cache" / "edit"


class _FileHasher:
    """sha256_file memoised on (path, mtime_ns, size); large files are hashed once."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._memo: dict[str, tuple[int, int, str]] = {}

    def hash(self, path: str | Path) -> str:
        target = Path(path).resolve()
        try:
            stat = target.stat()
        except OSError as error:
            raise FileNotFoundError(f"cannot hash missing source {target}: {error}") from error
        key = str(target)
        with self._lock:
            cached = self._memo.get(key)
            if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
                return cached[2]
        digest = sha256_file(target)
        with self._lock:
            self._memo[key] = (stat.st_mtime_ns, stat.st_size, digest)
        return digest


_file_hasher = _FileHasher()


def source_sha256(source: str | Path | bytes | None, *, source_id: str | None = None) -> str:
    """Hash source bytes, a local file, or a stable source id."""
    if isinstance(source, bytes):
        return sha256_bytes(source)
    if source is not None and str(source):
        candidate = Path(str(source))
        if candidate.exists():
            return _file_hasher.hash(candidate)
        return sha256_text(str(source))
    if source_id:
        return sha256_text(str(source_id))
    raise ValueError("cache key needs source bytes, a source path or a source id")


@dataclass
class CacheEntry:
    hit: bool
    key: str
    stage: str
    root: Path
    manifest: dict[str, Any] = field(default_factory=dict)

    def file(self, name: str = "payload.json") -> Path | None:
        if not self.hit:
            return None
        candidate = self.root / name
        for record in self.manifest.get("files", []):
            if record.get("name") == name:
                if candidate.is_file() and candidate.stat().st_size == record.get("bytes"):
                    return candidate
                return None
        return None

    def json(self, name: str = "payload.json") -> Any:
        path = self.file(name)
        if path is None:
            raise KeyError(f"cache entry {self.key} has no readable {name}")
        return json.loads(path.read_text(encoding="utf-8"))

    def bytes(self, name: str = "output.mp4") -> bytes:
        path = self.file(name)
        if path is None:
            raise KeyError(f"cache entry {self.key} has no readable {name}")
        return path.read_bytes()


class EditCache:
    """Thread-safe, atomic content-hash cache."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else default_cache_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._stats: dict[str, dict[str, int]] = {}

    # ------------------------------------------------------------------ keys
    def key(
        self,
        stage: str,
        *,
        source: str | Path | bytes | None = None,
        source_id: str | None = None,
        source_sha: str | None = None,
        start: float = 0.0,
        end: float = 0.0,
        params: Mapping[str, Any] | None = None,
        deps: Mapping[str, str] | None = None,
        pipeline_version: str | None = None,
    ) -> str:
        digest = source_sha or source_sha256(source, source_id=source_id)
        payload = {
            "schema": CACHE_SCHEMA_VERSION,
            "pipeline_version": pipeline_version or _pipeline_version(),
            "stage": stage,
            "source_sha256": digest,
            "range": [round(float(start), 6), round(float(end), 6)],
            "params": normalise_params(params),
            "deps": normalise_params(deps),
        }
        return sha256_json(payload)

    # ------------------------------------------------------------- locations
    def stage_dir(self, key: str) -> Path:
        return self.root / key

    def manifest_path(self, key: str) -> Path:
        return self.stage_dir(key) / MANIFEST_NAME

    # ----------------------------------------------------------------- reads
    def get(self, stage: str, key: str) -> CacheEntry:
        entry = CacheEntry(False, key, stage, self.stage_dir(key))
        manifest_file = self.manifest_path(key)
        if not manifest_file.is_file():
            self._record(stage, False)
            return entry
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception as error:
            log.warning("cache manifest unreadable %s: %s", manifest_file, error)
            self._record(stage, False)
            return entry
        if (
            manifest.get("schema_version") != CACHE_SCHEMA_VERSION
            or manifest.get("key") != key
            or manifest.get("stage") != stage
        ):
            self._record(stage, False)
            return entry
        for record in manifest.get("files", []):
            candidate = entry.root / str(record.get("name"))
            if not candidate.is_file() or candidate.stat().st_size != record.get("bytes"):
                log.warning("cache entry %s missing/short file %s", key, candidate.name)
                self._record(stage, False)
                return entry
        entry.hit = True
        entry.manifest = manifest
        self._record(stage, True)
        return entry

    def get_json(self, stage: str, key: str, name: str = "payload.json") -> tuple[Any, bool]:
        entry = self.get(stage, key)
        if not entry.hit:
            return None, False
        try:
            return entry.json(name), True
        except Exception as error:
            log.warning("cache payload unreadable for %s: %s", key, error)
            return None, False

    def get_file(self, stage: str, key: str, name: str = "output.mp4") -> Path | None:
        entry = self.get(stage, key)
        return entry.file(name) if entry.hit else None

    # ---------------------------------------------------------------- writes
    def put(
        self,
        stage: str,
        key: str,
        *,
        json_data: Any | None = None,
        json_name: str = "payload.json",
        files: Mapping[str, str | Path | bytes] | None = None,
        elapsed_s: float = 0.0,
        meta: Mapping[str, Any] | None = None,
    ) -> CacheEntry:
        """Atomically commit a successful stage result. Never called on failure."""
        final_dir = self.stage_dir(key)
        with self._lock:
            if final_dir.exists():
                existing = self.get(stage, key)
                if existing.hit:
                    return existing
                shutil.rmtree(final_dir, ignore_errors=True)

        tmp_dir = self.root / f".tmp-{uuid.uuid4().hex}"
        tmp_dir.mkdir(parents=True, exist_ok=False)
        file_records: list[dict[str, Any]] = []
        try:
            if json_data is not None:
                target = tmp_dir / json_name
                target.write_text(
                    json.dumps(json_data, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
                    encoding="utf-8",
                )
                data = target.read_bytes()
                file_records.append({"name": json_name, "bytes": len(data), "sha256": sha256_bytes(data)})
            for name, value in (files or {}).items():
                target = tmp_dir / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(value, bytes):
                    target.write_bytes(value)
                else:
                    shutil.copy2(Path(value), target)
                data_len = target.stat().st_size
                file_records.append(
                    {"name": name, "bytes": data_len, "sha256": sha256_file(target)}
                )

            manifest = {
                "schema_version": CACHE_SCHEMA_VERSION,
                "key": key,
                "stage": stage,
                "pipeline_version": _pipeline_version(),
                "created_at": time.time(),
                "elapsed_s": round(float(elapsed_s), 4),
                "params": normalise_params(meta.get("params") if meta else None),
                "deps": normalise_params(meta.get("deps") if meta else None),
                "source_sha256": (meta or {}).get("source_sha256"),
                "range": (meta or {}).get("range"),
                "files": file_records,
                "extra": normalise_params((meta or {}).get("extra")),
            }
            (tmp_dir / MANIFEST_NAME).write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            with self._lock:
                existing = self.get(stage, key) if final_dir.exists() else None
                if existing is not None and existing.hit:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    return existing
                if final_dir.exists():
                    shutil.rmtree(final_dir, ignore_errors=True)
                try:
                    os.rename(tmp_dir, final_dir)
                except OSError:
                    if not (final_dir.exists() and self.get(stage, key).hit):
                        shutil.copytree(tmp_dir, final_dir, dirs_exist_ok=True)
                    shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
        entry = self.get(stage, key)
        return entry

    def put_json(
        self,
        stage: str,
        key: str,
        data: Any,
        *,
        elapsed_s: float = 0.0,
        meta: Mapping[str, Any] | None = None,
        name: str = "payload.json",
    ) -> CacheEntry:
        return self.put(stage, key, json_data=data, json_name=name, elapsed_s=elapsed_s, meta=meta)

    def put_file(
        self,
        stage: str,
        key: str,
        source_path: str | Path,
        *,
        name: str = "output.mp4",
        elapsed_s: float = 0.0,
        meta: Mapping[str, Any] | None = None,
    ) -> CacheEntry:
        return self.put(
            stage, key, files={name: source_path}, elapsed_s=elapsed_s, meta=meta
        )

    # -------------------------------------------------------------- helpers
    def cached_json(
        self,
        stage: str,
        key: str,
        compute: Callable[[], Any],
        *,
        meta: Mapping[str, Any] | None = None,
        name: str = "payload.json",
    ) -> tuple[Any, bool, float]:
        """Return ``(value, hit, compute_seconds)``; only successes are cached."""
        entry = self.get(stage, key)
        if entry.hit:
            return entry.json(name), True, 0.0
        started = time.perf_counter()
        value = compute()
        elapsed = time.perf_counter() - started
        self.put_json(stage, key, value, elapsed_s=elapsed, meta=meta, name=name)
        return value, False, elapsed

    def purge(self, stage: str | None = None, older_than_s: float | None = None) -> int:
        removed = 0
        cutoff = time.time() - older_than_s if older_than_s else None
        for entry_path in self.root.iterdir():
            if not entry_path.is_dir() or entry_path.name.startswith(".tmp-"):
                continue
            manifest_file = entry_path / MANIFEST_NAME
            stage_match = stage is None
            if not stage_match and manifest_file.is_file():
                try:
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                    stage_match = manifest.get("stage") == stage
                except Exception:
                    stage_match = False
            age_ok = cutoff is None or entry_path.stat().st_mtime < cutoff
            if stage_match and age_ok:
                shutil.rmtree(entry_path, ignore_errors=True)
                removed += 1
        return removed

    def stats(self) -> dict[str, Any]:
        with self._lock:
            copy = {stage: dict(counts) for stage, counts in self._stats.items()}
        hits = sum(item.get("hits", 0) for item in copy.values())
        misses = sum(item.get("misses", 0) for item in copy.values())
        total = hits + misses
        entries = 0
        size = 0
        if self.root.exists():
            for entry_path in self.root.iterdir():
                if entry_path.is_dir() and not entry_path.name.startswith(".tmp-"):
                    entries += 1
                    for file in entry_path.rglob("*"):
                        if file.is_file():
                            size += file.stat().st_size
        return {
            "root": str(self.root),
            "entries": entries,
            "bytes": size,
            "hits": hits,
            "misses": misses,
            "hit_rate": round(hits / total, 4) if total else 0.0,
            "by_stage": copy,
        }

    def reset_stats(self) -> None:
        with self._lock:
            self._stats.clear()

    def _record(self, stage: str, hit: bool) -> None:
        with self._lock:
            counts = self._stats.setdefault(stage, {"hits": 0, "misses": 0})
            counts["hits" if hit else "misses"] += 1


_default_cache: EditCache | None = None
_default_lock = threading.Lock()


def edit_cache() -> EditCache:
    """Process-wide cache rooted at ``cache/edit`` (override with EDIT_CACHE_DIR)."""
    global _default_cache
    with _default_lock:
        root = default_cache_root()
        if _default_cache is None or _default_cache.root != root:
            _default_cache = EditCache(root)
        return _default_cache


__all__ = [
    "CACHE_SCHEMA_VERSION",
    "CacheEntry",
    "EditCache",
    "MANIFEST_NAME",
    "default_cache_root",
    "edit_cache",
    "source_sha256",
]
