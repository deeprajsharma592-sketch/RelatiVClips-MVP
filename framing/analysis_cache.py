"""Bounded, content-addressed reuse of input-only framing analysis.

A framing retry (``repair_shots``, ``layout_mode``, ``drop_secondary_track``)
re-runs the pipeline on the *same* trimmed clip, but shot detection, face
tracking and speech/diarization only depend on that input. Those are the
expensive stages (PySceneDetect full decode, YuNet + MediaPipe pass, Silero VAD
plus per-frame attribution), so a retry can reuse them and still re-plan the
layout and re-run every QA gate from scratch.

Safety model
------------
* The cache lives inside the caller's per-clip ``workdir`` (task/clip scoped by
  the renderer), so another job or user can never read it.
* Keys bind the input bytes, the config hash, the recorded library versions,
  the detector version and explicit stage parameters. A different clip, config,
  detector or effective track set invalidates the entry instead of serving a
  stale layout.
* Only JSON is read or written. No pickle, eval, YAML or torch loading; NaN and
  Infinity are rejected at parse time and payload shapes are validated before
  they reach the pipeline.
* One entry per stage, each capped by ``MAX_ENTRY_BYTES``; oversized payloads
  are simply not cached. Stale entries are removed on key mismatch so disk use
  stays bounded.
* Writes are atomic (temp file + ``os.replace``), so a killed attempt cannot
  leave a half-written entry that a retry would trust.

The normalisation artefact is validated with ``ffprobe`` plus a content hash
before reuse, and its paths must stay inside the same workdir.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional

CACHE_SCHEMA = 1
CACHE_DIRNAME = "analysis_cache"

# Per-entry ceiling. Tracks/speech for a clip are far below this; anything
# bigger (a pathological source) is recomputed rather than pinned in memory.
MAX_ENTRY_BYTES = 32 * 1024 * 1024

# Bump a version when the stage's output semantics change so old entries are
# never reused by new code. Face detection additionally binds the detector
# version at the call site.
STAGE_VERSIONS = {
    "normalize": "s1-normalize-1",
    "shots": "s2-shots-2",
    "faces": "s3-faces-1",
    "speech": "s4-speech-1",
}

# Sanity caps for untrusted payloads (more than a 90 minute source needs).
_MAX_SHOTS = 20_000
_MAX_TRACKS = 2_048
_MAX_SAMPLES = 2_000_000
_MAX_FRAMES = 400_000
_MAX_INTERVALS = 400_000

_FINGERPRINT_MEMO: Dict[tuple, str] = {}
_FINGERPRINT_MEMO_MAX = 8


# ---------------------------------------------------------------------------
# identity
# ---------------------------------------------------------------------------
def fingerprint_file(path: str | Path) -> str:
    """SHA-256 of the file bytes, memoised per (path, size, mtime).

    Content, never path or mtime alone: a re-cut produces new bytes and a new
    key, while a retry of the same trim hits the memo and reuses the analysis.
    """
    resolved = Path(path).resolve()
    stat = resolved.stat()
    memo_key = (str(resolved), int(stat.st_size), int(stat.st_mtime_ns))
    cached = _FINGERPRINT_MEMO.get(memo_key)
    if cached:
        return cached
    digest = hashlib.sha256()
    with open(resolved, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    if len(_FINGERPRINT_MEMO) >= _FINGERPRINT_MEMO_MAX:
        _FINGERPRINT_MEMO.pop(next(iter(_FINGERPRINT_MEMO)))
    _FINGERPRINT_MEMO[memo_key] = value
    return value


def structure_digest(value: Any) -> str:
    """Stable hash of a JSON-shaped structure (streamed per top-level item).

    Returns "" when the value is not canonical JSON; callers then skip the
    cache instead of risking a key collision.
    """
    digest = hashlib.sha256()

    def feed(obj: Any) -> None:
        digest.update(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                 allow_nan=False).encode("utf-8"))
        digest.update(b"\x00")

    try:
        if isinstance(value, (list, tuple)):
            for item in value:
                feed(item)
        else:
            feed(value)
    except (TypeError, ValueError):
        return ""
    return digest.hexdigest()[:32]


def stage_key(
    stage: str,
    source_sha: str,
    config: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> str:
    """Deterministic key for one analysis stage, or "" when it cannot be keyed."""
    if stage not in STAGE_VERSIONS or not source_sha:
        return ""
    meta = (config or {}).get("_meta") or {}
    payload = {
        "schema": CACHE_SCHEMA,
        "stage": stage,
        "stage_version": STAGE_VERSIONS[stage],
        "source": source_sha,
        "config_hash": str(meta.get("config_hash") or ""),
        "versions": meta.get("versions") or {},
        "extra": extra or {},
    }
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             allow_nan=False)
    except (TypeError, ValueError):
        return ""
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------
def cache_dir(workdir: str | Path) -> Path:
    return Path(workdir).resolve() / CACHE_DIRNAME


def _stage_path(workdir: str | Path, stage: str, *, create: bool = False) -> Optional[Path]:
    if stage not in STAGE_VERSIONS:
        return None
    root = Path(workdir).resolve()
    raw = root / CACHE_DIRNAME
    if raw.is_symlink():
        return None
    if not raw.exists():
        if not create:
            return None
        try:
            raw.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
    if not raw.is_dir() or raw.is_symlink():
        return None
    path = raw / f"{stage}.json"
    if path.is_symlink():
        return None
    return path


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant rejected: {value}")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_doc(path: Path) -> Optional[Dict[str, Any]]:
    """Read one cache entry without trusting it (size cap, JSON only)."""
    try:
        if not path.is_file() or path.is_symlink():
            return None
        if path.stat().st_size > MAX_ENTRY_BYTES:
            _discard(path)
            return None
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh, parse_constant=_reject_constant)
    except (OSError, ValueError, UnicodeDecodeError):
        _discard(path)
        return None
    if not isinstance(doc, dict):
        _discard(path)
        return None
    return doc


def _discard(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        path.unlink()
    except OSError:
        pass


def _write_doc(path: Path, doc: Dict[str, Any]) -> bool:
    try:
        encoded = json.dumps(doc, ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False)
    except (TypeError, ValueError):
        return False
    data = encoded.encode("utf-8")
    if len(data) > MAX_ENTRY_BYTES:
        return False
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(encoded)
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def load(workdir: str | Path, stage: str, key: str,
         expected_type: Optional[type] = None) -> Optional[Any]:
    """Return a validated payload for ``key``, or None on miss/invalid data."""
    if not key:
        return None
    path = _stage_path(workdir, stage)
    if path is None:
        return None
    doc = _read_doc(path)
    if doc is None:
        return None
    if doc.get("schema") != CACHE_SCHEMA or doc.get("stage") != stage or doc.get("key") != key:
        _discard(path)
        return None
    payload = doc.get("payload")
    if expected_type is not None and not isinstance(payload, expected_type):
        _discard(path)
        return None
    if not _valid_payload(stage, payload):
        _discard(path)
        return None
    return payload


def save(workdir: str | Path, stage: str, key: str, payload: Any) -> bool:
    """Atomically store a payload; returns False when it is not cacheable."""
    if not key or not _valid_payload(stage, payload):
        return False
    path = _stage_path(workdir, stage, create=True)
    if path is None:
        return False
    doc = {"schema": CACHE_SCHEMA, "stage": stage, "key": key, "payload": payload}
    return _write_doc(path, doc)


def clear(workdir: str | Path) -> None:
    """Remove every cached stage for this clip (used by tests/tools)."""
    for stage in STAGE_VERSIONS:
        _discard(_stage_path(workdir, stage))


# ---------------------------------------------------------------------------
# normalisation artefact (validated, not only keyed)
# ---------------------------------------------------------------------------
def load_normalization(
    workdir: str | Path,
    key: str,
    probe: Optional[Callable[[str | Path], Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Return a probed/validated normalisation artefact, or None to recompute."""
    if not key:
        return None
    path = _stage_path(workdir, "normalize")
    if path is None:
        return None
    doc = _read_doc(path)
    if doc is None:
        return None
    if (doc.get("schema") != CACHE_SCHEMA or doc.get("stage") != "normalize"
            or doc.get("key") != key):
        _discard(path)
        return None
    payload = doc.get("payload")
    integrity = doc.get("integrity")
    if not _valid_payload("normalize", payload) or not isinstance(integrity, dict):
        _discard(path)
        return None

    norm_path = _resolve_inside(workdir, payload.get("normalized_video_path"))
    if norm_path is None or norm_path.is_symlink() or not norm_path.is_file():
        _discard(path)
        return None
    if norm_path.stat().st_size <= 1024:
        _discard(path)
        return None

    wav_path = None
    if payload.get("has_audio"):
        wav_path = _resolve_inside(workdir, payload.get("audio_wav_path"))
        if wav_path is None or wav_path.is_symlink() or not wav_path.is_file():
            _discard(path)
            return None

    # Content check: a truncated or replaced file must never be trusted.
    try:
        if int(integrity.get("size") or -1) != norm_path.stat().st_size:
            _discard(path)
            return None
        if _file_sha256(norm_path) != integrity.get("sha256"):
            _discard(path)
            return None
        if wav_path is not None and integrity.get("wav_size") not in (None, wav_path.stat().st_size):
            _discard(path)
            return None
    except OSError:
        _discard(path)
        return None

    if probe is None:
        from .s1_normalize import probe_media as probe
    try:
        probed = probe(norm_path)
    except Exception:
        _discard(path)
        return None
    video = next((s for s in probed.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        _discard(path)
        return None
    try:
        width = int(video.get("width"))
        height = int(video.get("height"))
        duration = float(probed.get("format", {}).get("duration") or 0.0)
        stored_fps = float(payload.get("fps") or 0.0)
        probed_fps = _stream_fps(video)
    except (TypeError, ValueError):
        _discard(path)
        return None
    if (width, height) != (int(payload.get("width") or 0), int(payload.get("height") or 0)):
        _discard(path)
        return None
    if duration <= 0.0 or abs(duration - float(payload.get("duration_s") or 0.0)) > max(0.05, 0.002 * duration):
        _discard(path)
        return None
    if probed_fps is None or abs(probed_fps - stored_fps) > 0.01:
        _discard(path)
        return None

    restored = dict(payload)
    restored.update({
        "clip_path": str(payload.get("clip_path") or ""),
        "normalized_video_path": str(norm_path),
        "audio_wav_path": str(wav_path) if wav_path is not None else None,
        "width": width,
        "height": height,
        "fps": stored_fps,
        "duration_s": duration,
        "has_audio": wav_path is not None,
        "is_portrait": height > width,
    })
    # Keep norm.json beside the artefact: s9_render reads fps_str from it.
    try:
        with open(Path(workdir).resolve() / "norm.json", "w", encoding="utf-8") as fh:
            json.dump(restored, fh, indent=2)
    except OSError:
        pass
    return restored


def save_normalization(workdir: str | Path, key: str, artifact: Dict[str, Any]) -> bool:
    """Store a normalisation artefact plus the hashes needed to validate it."""
    if not key or not _valid_payload("normalize", artifact):
        return False
    norm_path = _resolve_inside(workdir, artifact.get("normalized_video_path"))
    if norm_path is None or norm_path.is_symlink() or not norm_path.is_file():
        return False
    if norm_path.stat().st_size <= 1024:
        return False
    has_audio = bool(artifact.get("has_audio"))
    wav_path = _resolve_inside(workdir, artifact.get("audio_wav_path")) if has_audio else None
    if has_audio and (wav_path is None or wav_path.is_symlink() or not wav_path.is_file()):
        return False
    path = _stage_path(workdir, "normalize", create=True)
    if path is None:
        return False
    try:
        integrity = {
            "size": norm_path.stat().st_size,
            "sha256": _file_sha256(norm_path),
            "wav_size": wav_path.stat().st_size if wav_path is not None else None,
        }
    except OSError:
        return False
    doc = {"schema": CACHE_SCHEMA, "stage": "normalize", "key": key,
           "integrity": integrity, "payload": artifact}
    return _write_doc(path, doc)


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def _resolve_inside(workdir: str | Path, value: Any) -> Optional[Path]:
    if not value:
        return None
    try:
        candidate = Path(str(value))
        if not candidate.is_absolute():
            candidate = Path(workdir) / candidate
        resolved = candidate.resolve()
        root = Path(workdir).resolve()
    except (OSError, ValueError):
        return None
    if root != resolved and root not in resolved.parents:
        return None
    return resolved


def _stream_fps(video: Dict[str, Any]) -> Optional[float]:
    raw = video.get("avg_frame_rate") or video.get("r_frame_rate") or ""
    try:
        num, den = (float(part) for part in str(raw).split("/", 1))
    except (TypeError, ValueError):
        return None
    if den == 0:
        return None
    return num / den


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_payload(stage: str, payload: Any) -> bool:
    try:
        if stage == "normalize":
            return _valid_normalize(payload)
        if stage == "shots":
            return _valid_shots(payload)
        if stage == "faces":
            return _valid_faces(payload)
        if stage == "speech":
            return _valid_speech(payload)
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
    return False


def _valid_normalize(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if not isinstance(payload.get("normalized_video_path"), str):
        return False
    if payload.get("has_audio") and not isinstance(payload.get("audio_wav_path"), str):
        return False
    for field in ("width", "height"):
        if not _is_int(payload.get(field)) or int(payload[field]) <= 0:
            return False
    if not _is_number(payload.get("fps")) or float(payload["fps"]) <= 0:
        return False
    if not _is_number(payload.get("duration_s")) or float(payload["duration_s"]) <= 0:
        return False
    return True


def _valid_shots(payload: Any) -> bool:
    if not isinstance(payload, list) or len(payload) > _MAX_SHOTS:
        return False
    for shot in payload:
        if not isinstance(shot, dict):
            return False
        start, end = shot.get("start_frame"), shot.get("end_frame")
        if not _is_int(start) or not _is_int(end) or start < 0 or end < start:
            return False
        if not (_is_int(shot.get("shot_id")) or isinstance(shot.get("shot_id"), str)):
            return False
        if "start_s" in shot and not _is_number(shot.get("start_s")):
            return False
        if "end_s" in shot and not _is_number(shot.get("end_s")):
            return False
    return True


def _valid_faces(payload: Any) -> bool:
    if not isinstance(payload, list) or len(payload) > _MAX_TRACKS:
        return False
    total_samples = 0
    for track in payload:
        if not isinstance(track, dict) or not _is_int(track.get("track_id")):
            return False
        samples = track.get("samples")
        if not isinstance(samples, list) or not samples:
            return False
        total_samples += len(samples)
        if total_samples > _MAX_SAMPLES:
            return False
        for sample in samples:
            if not isinstance(sample, dict) or not _is_number(sample.get("t")):
                return False
            box = sample.get("box")
            if not isinstance(box, list) or len(box) != 4:
                return False
            if not all(_is_number(value) for value in box):
                return False
        end_s = track.get("end_s")
        if end_s is not None and not _is_number(end_s):
            return False
    return True


def _valid_speech(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    frames = payload.get("frames")
    intervals = payload.get("intervals")
    if not isinstance(frames, list) or not isinstance(intervals, list):
        return False
    if len(frames) > _MAX_FRAMES or len(intervals) > _MAX_INTERVALS:
        return False
    for frame in frames:
        if not isinstance(frame, dict) or not _is_int(frame.get("frame_idx")):
            return False
        if not isinstance(frame.get("speaker"), str):
            return False
        if not _is_number(frame.get("t")):
            return False
    for interval in intervals:
        if not isinstance(interval, dict) or not isinstance(interval.get("speaker"), str):
            return False
        start, end = interval.get("start_s"), interval.get("end_s")
        if not _is_number(start) or not _is_number(end) or end < start:
            return False
    return True
