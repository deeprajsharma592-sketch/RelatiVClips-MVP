"""Owner-isolated JSON persistence for Unified Edit sessions & 3-scope CreatorMemory.

Guarantees:
  - Strict per-user directory isolation keyed by SHA-256 hash of user_id.
  - Atomic write-and-rename so interrupted requests never corrupt session history.
  - Full preservation of EditSessionState (versions, locked_scene_ids, source_map,
    raw_sources, alternate_takes, approved_version_id), ExportCostLedger, and CreatorMemory.
"""
from __future__ import annotations

from copy import deepcopy
import fcntl
import tempfile
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional

from ..pipeline.unified_edit.cost_ledger import CostEntry, ExportCostLedger
from ..pipeline.unified_edit.memory import CreatorMemory
from ..pipeline.unified_edit.revisions import EditSessionState, TimelineVersion
from ..utils.config import TEMP_DIR

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,80}$")


def _store_root() -> Path:
    override = os.getenv("UNIFIED_EDIT_STORE_DIR", "").strip()
    root = Path(override).resolve() if override else (TEMP_DIR / "unified_edit_store").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _owner_dir(user_id: str) -> Path:
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required for isolated unified edit storage")
    digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:24]
    d = (_store_root() / digest).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_session_path(user_id: str, session_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(session_id or "")):
        raise ValueError(f"Invalid session_id: {session_id!r}")
    base = _owner_dir(user_id) / "sessions"
    base.mkdir(parents=True, exist_ok=True)
    target = (base / f"{session_id}.json").resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError("Invalid session path")
    return target


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        json.dump(payload, tmp, ensure_ascii=False, default=str)
    os.replace(tmp.name, path)


# ---------------------------------------------------------------------------
# CreatorMemory Persistence (Per-User Isolated)
# ---------------------------------------------------------------------------


def load_creator_memory(user_id: str) -> CreatorMemory:
    p = _owner_dir(user_id) / "memory.json"
    if not p.is_file():
        return CreatorMemory(creator_id=str(user_id))
    data = json.loads(p.read_text(encoding="utf-8"))
    return CreatorMemory.from_dict(data)


def save_creator_memory(user_id: str, memory: CreatorMemory) -> CreatorMemory:
    p = _owner_dir(user_id) / "memory.json"
    _atomic_write_json(p, memory.to_dict())
    return memory


# ---------------------------------------------------------------------------
# EditSessionState + CostLedger Serialization (Per-User Isolated)
# ---------------------------------------------------------------------------


def serialize_session_record(
    *,
    user_id: str,
    session: EditSessionState,
    cost_ledger: ExportCostLedger,
    source_video_path: str,
    model_mode: str,
    model_used: str,
    extra: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "owner_id": str(user_id),
        "session_id": session.session_id,
        "source_video_path": source_video_path,
        "model_mode": model_mode,
        "model_used": model_used,
        "raw_sources": dict(session.raw_sources),
        "alternate_takes": deepcopy(session.alternate_takes),
        "locked_scene_ids": sorted(session.locked_scene_ids),
        "approved_version_id": session.approved_version_id,
        "current_index": session.current_index,
        "versions": [
            {
                "version_id": v.version_id,
                "parent_version_id": v.parent_version_id,
                "reason": v.reason,
                "changed_scene_ids": list(v.changed_scene_ids),
                "timeline_dict": v.timeline_dict,
                "source_map": v.source_map,
                "timeline_hash": v.timeline_hash,
                "created_at": v.created_at,
            }
            for v in session.versions
        ],
        "cost_ledger": cost_ledger.to_dict(),
        "extra": dict(extra or {}),
    }


def deserialize_session_record(data: Mapping[str, Any]) -> Dict[str, Any]:
    versions_raw = list(data.get("versions") or [])
    if not versions_raw:
        raise ValueError("Corrupt unified session record: zero versions")

    first = versions_raw[0]
    sess = EditSessionState(
        session_id=str(data["session_id"]),
        initial_timeline=first["timeline_dict"],
        source_map=first["source_map"],
        raw_sources=data.get("raw_sources") or {},
        alternate_takes=data.get("alternate_takes") or [],
        reason=str(first.get("reason") or "initial_plan"),
    )
    sess.versions = [
        TimelineVersion(
            version_id=str(v["version_id"]),
            parent_version_id=v.get("parent_version_id"),
            reason=str(v.get("reason") or ""),
            changed_scene_ids=tuple(str(x) for x in (v.get("changed_scene_ids") or [])),
            timeline_dict=deepcopy(dict(v["timeline_dict"])),
            source_map=deepcopy(dict(v["source_map"])),
            timeline_hash=str(v["timeline_hash"]),
            created_at=str(v.get("created_at") or ""),
        )
        for v in versions_raw
    ]
    sess.current_index = max(0, min(len(sess.versions) - 1, int(data.get("current_index", len(sess.versions) - 1))))
    sess.locked_scene_ids = set(str(x) for x in (data.get("locked_scene_ids") or []))
    sess.approved_version_id = data.get("approved_version_id")

    cl_raw = data.get("cost_ledger") or {}
    ledger = ExportCostLedger(
        job_id=str(cl_raw.get("job_id") or sess.session_id),
        successful_exports=int(cl_raw.get("successful_exports", 0)),
        entries=[
            CostEntry(
                stage=str(e["stage"]),
                provider=str(e["provider"]),
                model_or_op=str(e["model_or_op"]),
                actual_spend_usd=e.get("actual_spend_usd"),
                commercial_cost_usd=e.get("commercial_cost_usd"),
                unknown_cost=bool(e.get("unknown_cost", False)),
                unknown_reason=str(e.get("unknown_reason") or ""),
                success=bool(e.get("success", True)),
                is_retry=bool(e.get("is_retry", False)),
                elapsed_sec=float(e.get("elapsed_sec", 0.0)),
                units=dict(e.get("units") or {}),
                timestamp=str(e.get("timestamp") or ""),
            )
            for e in (cl_raw.get("entries") or [])
            if isinstance(e, Mapping)
        ],
    )
    return {
        "owner_id": str(data.get("owner_id") or ""),
        "session": sess,
        "cost_ledger": ledger,
        "source_video_path": str(data.get("source_video_path") or ""),
        "model_mode": str(data.get("model_mode") or "unknown"),
        "model_used": str(data.get("model_used") or "unknown"),
        "extra": dict(data.get("extra") or {}),
    }


def save_session_record(
    *,
    user_id: str,
    session: EditSessionState,
    cost_ledger: ExportCostLedger,
    source_video_path: str,
    model_mode: str,
    model_used: str,
    extra: Optional[Mapping[str, Any]] = None,
) -> Path:
    path = _safe_session_path(user_id, session.session_id)
    payload = serialize_session_record(
        user_id=user_id,
        session=session,
        cost_ledger=cost_ledger,
        source_video_path=source_video_path,
        model_mode=model_mode,
        model_used=model_used,
        extra=extra,
    )
    _atomic_write_json(path, payload)
    return path


def load_session_record(user_id: str, session_id: str) -> Optional[Dict[str, Any]]:
    path = _safe_session_path(user_id, session_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if str(data.get("owner_id") or "") != str(user_id):
        return None
    return deserialize_session_record(data)


def list_user_sessions(user_id: str) -> List[Dict[str, Any]]:
    base = _owner_dir(user_id) / "sessions"
    if not base.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for fp in sorted(base.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if str(data.get("owner_id") or "") != str(user_id):
                continue
            versions = data.get("versions") or []
            idx = int(data.get("current_index", max(0, len(versions) - 1)))
            cur = versions[idx] if 0 <= idx < len(versions) else (versions[-1] if versions else {})
            out.append({
                "session_id": data.get("session_id"),
                "title": (cur.get("timeline_dict") or {}).get("title", "Untitled Edit"),
                "version_id": cur.get("version_id"),
                "model_mode": data.get("model_mode"),
                "approved_version_id": data.get("approved_version_id"),
                "updated_at": cur.get("created_at"),
            })
        except Exception:
            continue
    return out


def export_output_path(user_id: str, session_id: str, export_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(session_id or "")) or not _SAFE_ID_RE.fullmatch(str(export_id or "")):
        raise ValueError("Invalid export identifier")
    base = (_owner_dir(user_id) / "exports" / session_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    target = (base / f"{export_id}.mp4").resolve()
    if not target.is_relative_to(base):
        raise ValueError("Invalid export path")
    return target


def cut_cache_path(user_id: str, session_id: str, cut_hash: str) -> Path:
    """Owner-isolated assembled cut-master cache keyed by versioned source_map hash."""
    if not _SAFE_ID_RE.fullmatch(str(session_id or "")) or not _SAFE_ID_RE.fullmatch(str(cut_hash or "")):
        raise ValueError("Invalid cut cache identifier")
    base = (_owner_dir(user_id) / "cuts" / session_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    # v2 preserves leading audio offsets. Leave previous downloads untouched.
    target = (base / f"cut_v2_{cut_hash}.mp4").resolve()
    if not target.is_relative_to(base):
        raise ValueError("Invalid cut cache path")
    return target


# ---------------------------------------------------------------------------
# Owner-Isolated Media Registry (Opaque Server-Validated media_id)
# ---------------------------------------------------------------------------

_ALLOWED_MEDIA_EXTS = frozenset({".mp4", ".mov", ".m4v", ".webm", ".mkv"})


def _media_dir(user_id: str) -> Path:
    d = (_owner_dir(user_id) / "media").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def register_user_media_file(
    user_id: str,
    *,
    filename: str,
    content_bytes: bytes,
    duration: float = 0.0,
    width: int = 0,
    height: int = 0,
    fps: float = 30.0,
    media_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Store raw uploaded media inside owner-isolated storage and return opaque metadata (no fs path)."""
    ext = Path(filename or "recording.mp4").suffix.lower()
    if ext not in _ALLOWED_MEDIA_EXTS:
        raise ValueError(f"Unsupported video format: {ext!r}")
    sha256 = hashlib.sha256(content_bytes).hexdigest()
    mid = media_id or f"med_{sha256[:12]}_{os.urandom(3).hex()}"
    if not _SAFE_ID_RE.fullmatch(mid):
        raise ValueError(f"Invalid media_id: {mid!r}")
    mdir = _media_dir(user_id)
    bin_path = (mdir / f"{mid}{ext}").resolve()
    if not bin_path.is_relative_to(mdir):
        raise ValueError("Invalid media path")
    bin_path.write_bytes(content_bytes)
    meta = {
        "media_id": mid,
        "owner_id": str(user_id),
        "filename": Path(filename or f"{mid}{ext}").name,
        "ext": ext,
        "sha256": sha256,
        "size_bytes": len(content_bytes),
        "duration": round(float(duration), 3),
        "width": int(width),
        "height": int(height),
        "fps": round(float(fps), 3),
    }
    _atomic_write_json(mdir / f"{mid}.json", meta)
    return {k: v for k, v in meta.items() if k != "owner_id"}


def get_user_media_record(user_id: str, media_id: str) -> Optional[Dict[str, Any]]:
    if not _SAFE_ID_RE.fullmatch(str(media_id or "")):
        return None
    mdir = _media_dir(user_id)
    meta_path = (mdir / f"{media_id}.json").resolve()
    if not meta_path.is_relative_to(mdir) or not meta_path.is_file():
        return None
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    if str(data.get("owner_id") or "") != str(user_id):
        return None
    bin_path = (mdir / f"{media_id}{data.get('ext', '.mp4')}").resolve()
    if not bin_path.is_relative_to(mdir) or not bin_path.is_file():
        return None
    return {**data, "_internal_path": str(bin_path)}


def list_user_media(user_id: str) -> List[Dict[str, Any]]:
    mdir = _media_dir(user_id)
    out: List[Dict[str, Any]] = []
    for mp in sorted(mdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            if str(data.get("owner_id") or "") != str(user_id):
                continue
            out.append({k: v for k, v in data.items() if k != "owner_id"})
        except Exception:
            continue
    return out


# ---------------------------------------------------------------------------
# Durable Background Editing Jobs (Per-User Isolated, Atomic JSON)
# ---------------------------------------------------------------------------


def _jobs_dir(user_id: str) -> Path:
    d = (_owner_dir(user_id) / "jobs").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_job_path(user_id: str, job_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(job_id or "")):
        raise ValueError(f"Invalid job_id: {job_id!r}")
    jdir = _jobs_dir(user_id)
    target = (jdir / f"{job_id}.json").resolve()
    if not target.is_relative_to(jdir):
        raise ValueError("Invalid job path")
    return target


def unfinished_jobs():
    for path in _store_root().glob("*/jobs/*.json"):
        try:
            data = json.loads(path.read_text())
            uid, jid = data["owner_id"], data["job_id"]
            if data["status"] in ("queued", "running") and path == _safe_job_path(uid, jid):
                yield uid, data
        except (ValueError, KeyError, OSError):
            continue


@contextmanager
def job_lease(uid, key, *, wait=False):
    """A POSIX lease expires at process exit, including SIGKILL."""
    path = _jobs_dir(uid) / (hashlib.sha256(key.encode()).hexdigest() + ".lock")
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def job_input(uid, jid, payload=None):
    path = _safe_job_path(uid, jid).with_suffix(".input")
    if payload is not None:
        _atomic_write_json(path, payload)
    return json.loads(path.read_text()) if path.exists() else None


def save_edit_job(user_id: str, job: Mapping[str, Any]) -> Dict[str, Any]:
    job_id = str(job.get("job_id") or "")
    path = _safe_job_path(user_id, job_id)
    stored = {**dict(job), "owner_id": str(user_id)}
    _atomic_write_json(path, stored)
    return {k: v for k, v in stored.items() if k != "owner_id"}


def load_edit_job(user_id: str, job_id: str) -> Optional[Dict[str, Any]]:
    path = _safe_job_path(user_id, job_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if str(data.get("owner_id") or "") != str(user_id):
        return None
    return {k: v for k, v in data.items() if k != "owner_id"}


def list_user_edit_jobs(user_id: str, *, limit: int = 20) -> List[Dict[str, Any]]:
    jdir = _jobs_dir(user_id)
    out: List[Dict[str, Any]] = []
    for jp in sorted(jdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
            if str(data.get("owner_id") or "") != str(user_id):
                continue
            out.append({k: v for k, v in data.items() if k != "owner_id"})
            if len(out) >= limit:
                break
        except Exception:
            continue
    return out


def find_edit_job_by_idempotency_key(
    user_id: str,
    *,
    kind: str,
    idempotency_key: str,
) -> Optional[Dict[str, Any]]:
    key = str(idempotency_key or "").strip()
    if not key:
        return None
    for job in list_user_edit_jobs(user_id, limit=50):
        if (
            job.get("kind") == kind
            and job.get("idempotency_key") == key
            and job.get("status") in {"queued", "running", "completed"}
        ):
            return job
    return None


__all__ = [
    "cut_cache_path",
    "deserialize_session_record",
    "export_output_path",
    "find_edit_job_by_idempotency_key",
    "get_user_media_record",
    "list_user_edit_jobs",
    "list_user_media",
    "list_user_sessions",
    "load_creator_memory",
    "load_edit_job",
    "load_session_record",
    "register_user_media_file",
    "save_creator_memory",
    "save_edit_job",
    "save_session_record",
    "serialize_session_record",
]
