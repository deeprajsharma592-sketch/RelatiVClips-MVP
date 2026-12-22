"""Reuse verified render inputs across critic retries of the same clip.

A critic retry re-renders one clip window after a framing or edit correction.
The frame-accurate source pretrim and the audio-locked caption words do not
depend on the layout, so rebuilding them is pure waste: the pretrim costs a
high-quality encode and the caption pass can cost a Whisper transcription plus
an LLM proofread. Both are deterministic for identical inputs, so this module
keys them by task, clip and exact media identity and hands the verified result
to the next attempt.

Reuse is deliberately narrow. A re-cut changes the window, a replaced source
changes the media identity, and another job has a different task id, so none of
those can inherit a previous render's work. Caption words are cached rather
than the ASS file so the subtitle layout is always rebuilt from the current
framing state (``subject_track``, font overrides) without changing word
timestamps.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

log = logging.getLogger("relativ.render_reuse")

REUSE_VERSION = 1
PRETRIM_MIN_BYTES = 1024
# A pretrim is only marked reusable when its measured duration matches the
# requested window; reuse re-checks the artefact against that recorded value.
_PRETRIM_MARK_TOLERANCE_S = 0.75
_PRETRIM_REUSE_TOLERANCE_S = 0.25
_ALIGNED_SYNC_MODES = frozenset({"whisper_audio", "energy_aligned", "localized"})
_WORD_KEYS = ("w", "word", "start", "end", "emph")


def _stable(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_stable(value).encode("utf-8")).hexdigest()


def _read_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, payload: Mapping[str, Any]) -> bool:
    """Write a cache sidecar atomically so a killed worker cannot leave half a file."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
        temp.write_text(json.dumps(payload, default=str), encoding="utf-8")
        os.replace(temp, path)
        return True
    except OSError as exc:
        log.debug("Could not write render reuse sidecar %s: %s", path, exc)
        return False


def file_identity(path: str | Path | None) -> Optional[dict[str, Any]]:
    """Stable identity for a local media file; ``None`` when it cannot be stat'ed."""
    if not path:
        return None
    candidate = Path(str(path))
    try:
        stat = candidate.stat()
    except OSError:
        return None
    try:
        resolved = str(candidate.resolve())
    except OSError:
        resolved = str(candidate.absolute())
    return {"path": resolved, "size": int(stat.st_size), "mtime_ns": int(stat.st_mtime_ns)}


# ---------------------------------------------------------------------------
# Frame-accurate pretrim
# ---------------------------------------------------------------------------

def pretrim_fingerprint(
    *,
    task_id: str,
    clip_index: int,
    source_path: str | Path,
    rel_start: float,
    duration: float,
    crf: int,
    preset: str,
) -> str:
    """Key the exact trim command; identical retries share one pretrim encode."""
    return _digest(
        {
            "kind": "pretrim",
            "version": REUSE_VERSION,
            "task": str(task_id),
            "clip": int(clip_index),
            "source": file_identity(source_path) or {"path": str(source_path)},
            "rel_start": round(float(rel_start), 3),
            "duration": round(float(duration), 3),
            "crf": int(crf),
            "preset": str(preset),
        }
    )


def pretrim_sidecar_path(pretrim_path: str | Path) -> Path:
    return Path(pretrim_path).with_suffix(".json")


def probe_media_duration(
    path: str | Path, *, ffprobe: str | None = None
) -> Optional[float]:
    """Measured video-stream duration, or ``None`` when ffprobe cannot read it."""
    try:
        from ..utils.config import FFPROBE_PATH

        binary = ffprobe or FFPROBE_PATH
        result = subprocess.run(
            [
                binary,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=duration:format=duration",
                "-of", "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout or "{}")
        streams = data.get("streams") or []
        stream_duration = (streams[0] if streams else {}).get("duration")
        duration = stream_duration or data.get("format", {}).get("duration")
        measured = float(duration or 0.0)
        return measured if measured > 0 else None
    except Exception:
        return None


def _measure(
    path: Path, probe: Optional[Callable[[Path], Optional[float]]]
) -> Optional[float]:
    try:
        return (probe or probe_media_duration)(path)
    except Exception:
        return None


def pretrim_reusable(
    pretrim_path: str | Path,
    fingerprint: str,
    *,
    probe: Optional[Callable[[Path], Optional[float]]] = None,
) -> bool:
    """True when the on-disk pretrim is the verified artefact for ``fingerprint``."""
    path = Path(pretrim_path)
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size <= PRETRIM_MIN_BYTES:
        return False
    meta = _read_json(pretrim_sidecar_path(path))
    if not meta or meta.get("version") != REUSE_VERSION or meta.get("fingerprint") != fingerprint:
        return False
    try:
        recorded = float(meta.get("duration_s") or 0.0)
        recorded_size = int(meta.get("size") or -1)
    except (TypeError, ValueError):
        return False
    if recorded <= 0 or recorded_size != size:
        return False
    measured = _measure(path, probe)
    if measured is None or abs(measured - recorded) > _PRETRIM_REUSE_TOLERANCE_S:
        return False
    return True


def mark_pretrim_verified(
    pretrim_path: str | Path,
    fingerprint: str,
    expected_duration_s: float,
    *,
    probe: Optional[Callable[[Path], Optional[float]]] = None,
) -> None:
    """Record a pretrim as reusable only after it decodes at the requested length."""
    path = Path(pretrim_path)
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size <= PRETRIM_MIN_BYTES:
        return
    measured = _measure(path, probe)
    if measured is None:
        return
    if expected_duration_s > 0 and abs(measured - float(expected_duration_s)) > _PRETRIM_MARK_TOLERANCE_S:
        return
    _write_json(
        pretrim_sidecar_path(path),
        {
            "version": REUSE_VERSION,
            "fingerprint": fingerprint,
            "size": int(size),
            "duration_s": round(float(measured), 3),
            "created_at": round(time.time(), 3),
        },
    )


# ---------------------------------------------------------------------------
# Audio-synced + proofread captions
# ---------------------------------------------------------------------------

def _caption_language(clip: Mapping[str, Any]) -> str:
    for container_key in ("style", "caption_style"):
        container = clip.get(container_key)
        if isinstance(container, Mapping):
            overrides = container.get("overrides")
            if isinstance(overrides, Mapping) and overrides.get("language"):
                return str(overrides["language"]).strip().lower()
            if container.get("language"):
                return str(container["language"]).strip().lower()
    return str(clip.get("caption_language") or clip.get("language") or "").strip().lower()


def caption_fingerprint(
    *,
    task_id: str,
    clip_index: int,
    media_path: str | Path,
    sync_start_s: float,
    duration: float,
    subtitle_offset_s: float,
    clip: Mapping[str, Any],
) -> str:
    """Key the sync/proofread inputs for one clip retry.

    Deliberately excludes ``clip["words"]``: the first attempt replaces those
    with clip-relative synced words, and a retry must still recognize the same
    source window as the one it verified.
    """
    context = "|".join(
        str(clip.get(key) or "").strip()
        for key in ("source_title", "source_channel", "description", "viral_title", "title", "caption")
    )
    return _digest(
        {
            "kind": "captions",
            "version": REUSE_VERSION,
            "task": str(task_id),
            "clip": int(clip_index),
            "media": file_identity(media_path) or {"path": str(media_path)},
            "start": round(float(clip.get("start", 0.0) or 0.0), 3),
            "end": round(float(clip.get("end", 0.0) or 0.0), 3),
            "duration": round(float(duration), 3),
            "sync_start": round(float(sync_start_s), 3),
            "subtitle_offset": round(float(subtitle_offset_s), 3),
            "language": _caption_language(clip),
            "localized": bool(clip.get("_captions_localized")),
            "context": context,
        }
    )


def caption_cache_path(cache_dir: str | Path, fingerprint: str) -> Path:
    return Path(cache_dir) / f"caption_reuse_{fingerprint[:24]}.json"


def _copy_words(words: Any) -> list[dict[str, Any]]:
    if not isinstance(words, (list, tuple)):
        return []
    copied: list[dict[str, Any]] = []
    for item in words:
        if not isinstance(item, Mapping):
            continue
        entry = {key: item[key] for key in _WORD_KEYS if key in item}
        if entry.get("w") or entry.get("word"):
            copied.append(entry)
    return copied


def _edit_engine_texts(clip: Mapping[str, Any]) -> Optional[list[str]]:
    payload = clip.get("edit_engine")
    transcript = payload.get("transcript") if isinstance(payload, Mapping) else None
    words = transcript.get("words") if isinstance(transcript, Mapping) else None
    if not isinstance(words, list):
        return None
    texts = []
    for item in words:
        if not isinstance(item, Mapping):
            return None
        texts.append(str(item.get("w") or item.get("word") or ""))
    return texts


def caption_snapshot(
    clip: Mapping[str, Any],
    *,
    fingerprint: str,
    sync_mode: str,
    proofread_fixes: int,
    proofread_done: bool,
) -> dict[str, Any]:
    """Snapshot the verified sync/proofread state so a retry can restore it."""
    return {
        "version": REUSE_VERSION,
        "fingerprint": fingerprint,
        "created_at": round(time.time(), 3),
        "sync_mode": str(sync_mode or ""),
        "proofread_done": bool(proofread_done),
        "proofread_fixes": int(proofread_fixes or 0),
        "words": _copy_words(clip.get("words")),
        "caption_words_relative": bool(clip.get("caption_words_relative")),
        "caption_sync_source": str(clip.get("caption_sync_source") or ""),
        "edit_engine_text": _edit_engine_texts(clip),
    }


def store_reusable_captions(cache_dir: str | Path, snapshot: Mapping[str, Any]) -> bool:
    """Persist only verified, aligned and proofread caption state."""
    if snapshot.get("version") != REUSE_VERSION:
        return False
    if str(snapshot.get("sync_mode") or "") not in _ALIGNED_SYNC_MODES:
        return False
    if not snapshot.get("proofread_done") or not snapshot.get("words"):
        return False
    return _write_json(caption_cache_path(cache_dir, str(snapshot["fingerprint"])), snapshot)


def load_reusable_captions(
    cache_dir: str | Path, fingerprint: str
) -> Optional[dict[str, Any]]:
    """Return verified caption state for this exact clip window, else ``None``."""
    data = _read_json(caption_cache_path(cache_dir, fingerprint))
    if not data:
        return None
    if data.get("version") != REUSE_VERSION or data.get("fingerprint") != fingerprint:
        return None
    words = data.get("words")
    if not data.get("proofread_done") or not isinstance(words, list) or not words:
        return None
    if not all(
        isinstance(word, dict)
        and (word.get("w") or word.get("word"))
        and "start" in word
        and "end" in word
        for word in words
    ):
        return None
    return data


def restore_caption_state(clip: dict[str, Any], snapshot: Mapping[str, Any]) -> None:
    """Restore synced/proofread words and mirror text without touching timestamps."""
    words = _copy_words(snapshot.get("words"))
    if not words:
        return
    clip["words"] = words
    clip["caption_words_relative"] = bool(snapshot.get("caption_words_relative", True))
    if snapshot.get("caption_sync_source"):
        clip["caption_sync_source"] = str(snapshot["caption_sync_source"])
    clip["caption_proofread_fixes"] = int(snapshot.get("proofread_fixes") or 0)
    clip["_captions_proofread"] = True

    texts = snapshot.get("edit_engine_text")
    payload = clip.get("edit_engine")
    transcript = payload.get("transcript") if isinstance(payload, dict) else None
    ee_words = transcript.get("words") if isinstance(transcript, dict) else None
    if isinstance(texts, list) and isinstance(ee_words, list) and len(texts) == len(ee_words):
        for item, text in zip(ee_words, texts):
            if not isinstance(item, dict):
                continue
            if "word" in item:
                item["word"] = str(text)
            elif "w" in item:
                item["w"] = str(text)
