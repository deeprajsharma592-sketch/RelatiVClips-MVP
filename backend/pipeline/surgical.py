"""Extract padded ranges from verified yt-agent sources or local files."""
from typing import List, Dict, Optional, Callable
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import subprocess
import logging
import os
import time
import threading

from ..utils import residential_downloader
from ..utils.config import (
    TEMP_DIR,
    FFMPEG_PATH,
    SURGICAL_BUFFER_SECONDS,
    MAX_SURGICAL_SEGMENTS,
    AUDIO_ONLY_BITRATE,
    PARALLEL_SURGICAL_WORKERS,
)

log = logging.getLogger(__name__)


def _classify_download_error(exc: Exception) -> tuple[str, bool]:
    """Map a download exception to an allowlisted diagnostic reason and retryable flag."""
    if isinstance(exc, residential_downloader.YouTubeSignInRequired):
        return "YOUTUBE_AUTH_EXPIRED", False
    if isinstance(exc, residential_downloader.YouTubeMediaUnavailable):
        if exc.code == "youtube_media_forbidden":
            return "YOUTUBE_MEDIA_FORBIDDEN", True
        if exc.code == "youtube_format_unavailable":
            return "YOUTUBE_FORMAT_UNAVAILABLE", False
        return "DOWNLOAD_FAILED", False
    if isinstance(exc, residential_downloader.VideoUnavailable):
        return "VIDEO_UNAVAILABLE", False
    message = str(exc or "")
    lowered = message.lower()
    if getattr(exc, "status_code", None) == 429 or "http 429" in lowered:
        return "RATE_LIMITED", True
    if (
        isinstance(exc, (TimeoutError, subprocess.TimeoutExpired))
        or "timed out" in lowered
        or "http 504" in lowered
        or "http 408" in lowered
    ):
        return "TIMEOUT", True
    if "cancelled" in lowered:
        return "CANCELLED", False
    return "DOWNLOAD_FAILED", True


def _download_loq_segment(
    url: str, path: Path, start: float, end: float, source_start: float, source_end: float,
    log_fn: Callable, seg_idx: int, total: int, on_segment_done: Optional[Callable],
    *, task_id: str = "", cancel_event: Optional[threading.Event] = None,
) -> Dict:
    """Premium never enters either local download ladder, even on failure."""
    audio = path.suffix == ".m4a"
    key = "audio_path" if audio else "video_path"
    success = False
    meta: Dict = {}
    if cancel_event is not None and cancel_event.is_set():
        return {
            key: None,
            "source_start": start,
            "source_end": end,
            "error_code": "CANCELLED",
            "error": "cancelled",
            "retryable": False,
        }
    extra = {"cancel_event": cancel_event} if cancel_event is not None else {}
    try:
        if audio:
            residential_downloader.download_audio(
                url, path, start=source_start, end=source_end, meta=meta, **extra,
            )
        else:
            residential_downloader.download_video(
                url, str(path), start=source_start, end=source_end, meta=meta, **extra,
            )
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError("no media returned")
        success = True
        # A window fetch starts at the requested time; keep the reported start
        # so the renderer's relative seek stays frame-accurate.
        actual_start = meta.get("media_start")
        return {
            key: str(path),
            "source_start": float(actual_start) if actual_start is not None else source_start,
            "source_end": source_end,
        }
    except Exception as exc:
        reason_code, retryable = _classify_download_error(exc)
        detail = str(exc)[:160]
        log.warning(
            "task=%s loq_%s_segment failed seg=%d/%d [%.1f-%.1f] code=%s retryable=%s err=%s: %s",
            task_id or "-", "audio" if audio else "video", seg_idx + 1, total,
            start, end, reason_code, retryable, type(exc).__name__, detail,
        )
        log_fn(f"  LOQ segment {seg_idx + 1}/{total} failed ({reason_code}): {detail}")
        return {
            key: None,
            "source_start": start,
            "source_end": end,
            "error_code": reason_code,
            "error": detail,
            "retryable": retryable,
        }
    finally:
        if on_segment_done is not None:
            try:
                on_segment_done(seg_idx, total, success)
            except Exception:
                pass


def _download_one_segment(
    url: str,
    start: float,
    end: float,
    audio_path: Path,
    log_fn: Callable,
    seg_idx: int,
    total: int,
    log_lock: threading.Lock,
    on_segment_done: Optional[Callable[[int, int, bool], None]] = None,
    *,
    task_id: str = "",
) -> Dict:
    """Download a single audio segment. Thread-safe (uses log_lock for shared log_fn).

    `on_segment_done(idx, total, ok)` is invoked after each attempt outcome
    so callers can update a progress bar without parsing log messages.
    """
    pad = SURGICAL_BUFFER_SECONDS
    source_start = max(0.0, start - pad)
    source_end = end + pad

    if audio_path.exists():
        try:
            audio_path.unlink()
        except Exception:
            pass

    def _log(msg: str) -> None:
        with log_lock:
            log_fn(msg)

    _log(f"  Downloading segment {seg_idx + 1}/{total} [{start:.1f}s - {end:.1f}s]...")

    if residential_downloader.pipeline_role() == "premium":
        return _download_loq_segment(
            url, audio_path, start, end, source_start, source_end, _log, seg_idx, total, on_segment_done,
            task_id=task_id,
        )

    success = False
    try:
        from ..utils.ytagent_downloader import download_audio
        download_audio(url, audio_path, source_start, source_end, _log)
        success = True
        return {"audio_path": str(audio_path), "source_start": source_start, "source_end": source_end}
    except Exception as exc:
        reason_code, retryable = _classify_download_error(exc)
        detail = str(exc)[:160]
        log.warning(
            "task=%s local_audio_segment failed seg=%d/%d [%.1f-%.1f] code=%s retryable=%s err=%s: %s",
            task_id or "-", seg_idx + 1, total, start, end,
            reason_code, retryable, type(exc).__name__, detail,
        )
        _log(f"  yt-agent audio segment failed ({reason_code}): {type(exc).__name__}")
        return {
            "audio_path": None,
            "source_start": start,
            "source_end": end,
            "error_code": reason_code,
            "error": detail,
            "retryable": retryable,
        }
    finally:
        if on_segment_done:
            try:
                on_segment_done(seg_idx, total, success)
            except Exception:
                pass


def surgical_download_youtube(
    url: str,
    candidates: List[Dict],
    task_id: str,
    log_fn: Optional[Callable] = None,
    on_segment_done: Optional[Callable[[int, int, bool], None]] = None,
) -> List[Dict]:
    """Download audio segments around each candidate IN PARALLEL.

    Sequential version took ~60s for 3 segments (1 download at a time).
    Parallel version with N workers takes ~max(individual_download_time) =
    ~20-25s for the same 3 segments. ~2.5-3× speedup on the audio phase.

    Each segment download is independent and writes to its own file, so
    ThreadPoolExecutor is safe here. The proxy server handles concurrent
    connections from the same client.

    Args:
        url: YouTube URL.
        candidates: List of hook candidates (each with 'start', 'end').
        task_id: Used for temp file naming.
        log_fn: Optional callable(str) for status updates (thread-safe).

    Returns:
        List of dicts: {candidate, audio_path, source_start, source_end}.
        Order matches the input `candidates` list.
    """
    log_fn = log_fn or (lambda m: None)
    candidates = candidates[:MAX_SURGICAL_SEGMENTS]
    log_lock = threading.Lock()  # serialize log_fn calls (UI can't interleave)
    workers = max(1, min(PARALLEL_SURGICAL_WORKERS, len(candidates)))
    started_at = time.monotonic()

    log_fn(f"  Downloading {len(candidates)} segment(s) in parallel (workers={workers})...")

    timeout = 180
    if residential_downloader.pipeline_role() == "premium":
        timeout = residential_downloader.download_timeout() + 45

    # Submit all jobs
    futures = []
    indexed_results: List[Optional[Dict]] = [None] * len(candidates)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="surg") as pool:
        for i, cand in enumerate(candidates):
            start = float(cand["start"])
            end = float(cand["end"])
            audio_path = TEMP_DIR / f"{task_id}_seg{i}.m4a"
            fut = pool.submit(
                _download_one_segment,
                url, start, end, audio_path, log_fn, i, len(candidates), log_lock,
                on_segment_done,
                task_id=task_id,
            )
            futures.append((i, fut))

        # Collect in order, but they're running in parallel
        for i, fut in futures:
            try:
                seg_meta = fut.result(timeout=timeout)
            except Exception as e:
                log_fn(f"  Segment {i + 1} worker crashed: {str(e)[:120]}")
                start = float(candidates[i]["start"])
                end = float(candidates[i]["end"])
                seg_meta = {"audio_path": None, "source_start": start, "source_end": end}
            indexed_results[i] = seg_meta

    elapsed = time.monotonic() - started_at
    log_fn(f"  Parallel download complete in {elapsed:.1f}s")

    # Merge with original candidate metadata, preserving input order
    results = []
    for i, cand in enumerate(candidates):
        meta = indexed_results[i] or {
            "audio_path": None,
            "source_start": float(cand["start"]),
            "source_end": float(cand["end"]),
        }
        results.append({**cand, **meta})
    return results


def surgical_extract_local(
    source_video: str,
    candidates: List[Dict],
    task_id: str,
    log_fn: Optional[Callable] = None,
) -> List[Dict]:
    """Extract audio segments from a local file using ffmpeg."""
    log_fn = log_fn or (lambda m: None)
    candidates = candidates[:MAX_SURGICAL_SEGMENTS]
    results = []

    for i, cand in enumerate(candidates):
        start = float(cand["start"])
        end = float(cand["end"])
        audio_path = TEMP_DIR / f"{task_id}_seg{i}.m4a"

        cmd = [
            FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", str(start), "-i", source_video,
            "-t", str(end - start),
            "-vn", "-acodec", "aac", "-b:a", AUDIO_ONLY_BITRATE,
            str(audio_path),
        ]
        log_fn(f"  Extracting segment {i+1}/{len(candidates)} [{start:.1f}s - {end:.1f}s]...")
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode != 0 or not audio_path.exists():
                log_fn(f"  Segment {i+1} extract failed")
                results.append({**cand, "audio_path": None, "source_start": start, "source_end": end})
                continue
            log_fn(f"  Segment {i+1} ready ({audio_path.stat().st_size / 1024:.0f} KB)")
            results.append({
                **cand,
                "audio_path": str(audio_path),
                "video_path": source_video,
                "source_start": start,
                "source_end": end
            })
        except subprocess.TimeoutExpired:
            log_fn(f"  Segment {i+1} timed out")
            results.append({**cand, "audio_path": None, "source_start": start, "source_end": end})
        except Exception as e:
            log_fn(f"  Segment {i+1} error: {str(e)[:80]}")
            results.append({**cand, "audio_path": None, "source_start": start, "source_end": end})

    return results


def _download_one_video_segment(
    url: str,
    start: float,
    end: float,
    video_path: Path,
    log_fn: Callable,
    seg_idx: int,
    total: int,
    log_lock: threading.Lock,
    on_segment_done: Optional[Callable[[int, int, bool], None]] = None,
    *,
    task_id: str = "",
    cancel_event: Optional[threading.Event] = None,
) -> Dict:
    """Download a single VIDEO segment (with audio) — used AFTER the LLM
    picks the winning moments. The renderer needs real video frames to
    compose a watchable clip.

    Premium uses LOQ exclusively; free uses the local downloaders.
    """
    if video_path.exists():
        try:
            video_path.unlink()
        except Exception:
            pass

    # Compute actual download range (padded so renderer has head/tail buffer)
    pad = SURGICAL_BUFFER_SECONDS
    s = max(0.0, start - pad)
    e = end + pad

    def _log(msg: str) -> None:
        with log_lock:
            log_fn(msg)

    _log(f"  Downloading video segment {seg_idx + 1}/{total} [{start:.1f}s - {end:.1f}s]...")

    role = residential_downloader.pipeline_role()
    if role == "premium":
        return _download_loq_segment(
            url, video_path, start, end, s, e, _log, seg_idx, total, on_segment_done,
            task_id=task_id, cancel_event=cancel_event,
        )

    final_ok = False
    last_exc: Optional[Exception] = None
    # 1. Ask ytagent for a verified high-quality source. It reuses an existing
    # cache when present and creates that cache on the first request. The old
    # implementation checked `_cached_source` first, which meant ytagent could
    # never populate an empty cache.
    try:
        from ..utils.ytagent_downloader import download_segment as ytagent_segment
        ytagent_result = ytagent_segment(
            str(url),
            video_path,
            start=s,
            end=e,
            log=_log,
        )
        final_ok = True
        _log(
            f"  [video seg {seg_idx + 1}/{total}] ytagent verified slice "
            f"{ytagent_result['width']}x{ytagent_result['height']}"
        )
    except Exception as ytagent_err:
        last_exc = ytagent_err
        _log(f"  ytagent source unavailable: {ytagent_err}")

    # 2. Try residential downloader if configured (laptop's residential IP)
    if not final_ok and role != "free":
        try:
            extra = {"cancel_event": cancel_event} if cancel_event is not None else {}
            residential_downloader.download_video(str(url), str(video_path), start=s, end=e, **extra)
            final_ok = True
        except Exception as res_err:
            last_exc = res_err
            _log(f"  residential video fallback failed: {str(res_err)[:160]}")

    try:
        if on_segment_done is not None:
            on_segment_done(seg_idx, total, final_ok)
    except Exception:
        pass

    if not final_ok:
        reason_code, retryable = (
            _classify_download_error(last_exc) if last_exc is not None else ("DOWNLOAD_FAILED", True)
        )
        detail = str(last_exc)[:160] if last_exc is not None else "unknown download failure"
        log.warning(
            "task=%s local_video_segment failed seg=%d/%d [%.1f-%.1f] code=%s retryable=%s err=%s: %s",
            task_id or "-", seg_idx + 1, total, start, end,
            reason_code, retryable, type(last_exc).__name__ if last_exc else "None", detail,
        )
        _log(f"  Video segment {seg_idx + 1} download failed ({reason_code}): {detail}")
        return {
            "video_path": None,
            "source_start": start,
            "source_end": end,
            "error_code": reason_code,
            "error": detail,
            "retryable": retryable,
        }
    _log(f"  Video segment {seg_idx + 1} ready ({video_path.stat().st_size / 1024:.0f} KB)")
    return {"video_path": str(video_path), "source_start": s, "source_end": e}


def surgical_download_video_youtube(
    url: str,
    candidates: List[Dict],
    task_id: str,
    log_fn: Optional[Callable] = None,
    on_segment_done: Optional[Callable[[int, int, bool], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> List[Dict]:
    """Download VIDEO segments (mp4 with both streams) for the LLM-picked
    moments. Runs in parallel like the audio version.

    Returns a list of {video_path, source_start, source_end} dicts in
    the same order as the input candidates.
    """
    import uuid
    log_fn = log_fn or (lambda m: None)
    log_lock = threading.Lock()
    workers = max(1, min(PARALLEL_SURGICAL_WORKERS, len(candidates)))
    started_at = time.monotonic()

    log_fn(f"  Re-fetching {len(candidates)} video segment(s) (with video frames) in parallel...")

    timeout = 240
    if residential_downloader.pipeline_role() == "premium":
        timeout = residential_downloader.download_timeout() + 15

    futures = []
    indexed_results: List[Optional[Dict]] = [None] * len(candidates)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="vidseg") as pool:
        for i, cand in enumerate(candidates):
            start = float(cand["start"])
            end = float(cand["end"])
            video_path = TEMP_DIR / f"{task_id}_vidseg_{int(start)}_{int(end)}_{i}_{uuid.uuid4().hex[:6]}.mp4"
            fut = pool.submit(
                _download_one_video_segment,
                url, start, end, video_path, log_fn, i, len(candidates), log_lock,
                on_segment_done,
                task_id=task_id,
                cancel_event=cancel_event,
            )
            futures.append((i, fut))

        for i, fut in futures:
            try:
                seg_meta = fut.result(timeout=timeout)
            except Exception as e:
                reason_code, retryable = _classify_download_error(e)
                detail = str(e)[:120]
                log.warning(
                    "task=%s video_segment worker crashed seg=%d/%d code=%s err=%s: %s",
                    task_id, i + 1, len(candidates), reason_code, type(e).__name__, detail,
                )
                log_fn(f"  Video segment {i + 1} worker crashed ({reason_code}): {detail}")
                start = float(candidates[i]["start"])
                end = float(candidates[i]["end"])
                seg_meta = {
                    "video_path": None,
                    "source_start": start,
                    "source_end": end,
                    "error_code": reason_code,
                    "error": detail,
                    "retryable": retryable,
                }
            indexed_results[i] = seg_meta

    elapsed = time.monotonic() - started_at
    log_fn(f"  Video parallel download complete in {elapsed:.1f}s")

    results = []
    for i, cand in enumerate(candidates):
        meta = indexed_results[i] or {
            "video_path": None,
            "source_start": float(cand["start"]),
            "source_end": float(cand["end"]),
        }
        results.append({**cand, **meta})
    return results


def cleanup_segments(task_id: str):
    """Remove all temp files for a task. Idempotent."""
    for pattern in (f"{task_id}_seg*.m4a", f"{task_id}_vidseg*.mp4"):
        for path in TEMP_DIR.glob(pattern):
            try:
                path.unlink()
            except Exception:
                pass
