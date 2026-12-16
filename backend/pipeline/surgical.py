"""
Surgical download — Stage 4 of the new pipeline.

Responsibility: given a list of hook candidates and a video URL,
fetch ONLY the segments around each candidate. We do not download the
full video first; that wastes 90%+ of bandwidth and disk for long videos.

Two source paths:
  - YouTube: yt-dlp with `--download-sections` to clip the time range
  - Local: ffmpeg `-ss` + `-t` to extract the segment from the source file

Returns a list of (candidate, segment_path) pairs. Downstream stages
(transcription, face detection) operate on these segments, not the
full video.

Why this matters:
  - 30s segment for a 30min video = 60× less data
  - Parallelizable: each candidate is independent
  - Idempotent: same (url, start, end) always produces the same path
  - Cacheable: TEMP_DIR survives across tasks; cleanup owns eviction
"""
from typing import List, Dict, Optional, Callable
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import subprocess
import logging
from ..utils.config import get_proxy, COOKIES_PATH
import os
import time
import threading

from ..utils import residential_downloader
from ..utils.config import (
    TEMP_DIR,
    YTDLP_PATH,
    FFMPEG_PATH,
    SURGICAL_BUFFER_SECONDS,
    MAX_SURGICAL_SEGMENTS,
    AUDIO_ONLY_BITRATE,
    PARALLEL_SURGICAL_WORKERS,
    BGUTIL_POT_BASE_URL,
    ytdlp_supports_js_runtimes,
)

log = logging.getLogger(__name__)


def _ytdlp_section_url(
    url: str,
    start: float,
    end: float,
    dest_path: Optional[str] = None,
    use_cookies: bool = True,
    extractor_client: str = "web_embedded,android_vr",
) -> List[str]:
    """Build a yt-dlp command that downloads only [start, end] of the video.

    yt-dlp's `--download-sections` accepts a time-range string like
    '*00:01:30-00:02:00'. We pad by SURGICAL_BUFFER_SECONDS so the
    renderer has safe head/tail for accurate seek.
    """
    pad = SURGICAL_BUFFER_SECONDS
    s = max(0.0, start - pad)
    e = end + pad
    s_str = f"{int(s // 3600):02d}:{int((s % 3600) // 60):02d}:{s % 60:06.3f}"
    e_str = f"{int(e // 3600):02d}:{int((e % 3600) // 60):02d}:{e % 60:06.3f}"
    
    # yt-dlp requires .%(ext)s template when merging streams
    out_template = "-"
    if dest_path and dest_path != "-":
        p = Path(dest_path)
        out_template = str(p.parent / f"{p.stem}.%(ext)s")

    cmd = [
        YTDLP_PATH,
        "-f", "ba/140/251/b/best/18",
        "--download-sections", f"*{s_str}-{e_str}",
        *(["--js-runtimes", "node"] if ytdlp_supports_js_runtimes() else []),
        "--extractor-args", f"youtube:player_client={extractor_client}",
        "--retries", "3",
        "--fragment-retries", "3",
        "--socket-timeout", "20",
        "-o", out_template,
        "--no-warnings",
    ]
    if BGUTIL_POT_BASE_URL:
        cmd.extend(["--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}"])
    if FFMPEG_PATH:
        cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])
    if use_cookies:
        from ..utils.config import get_cookie_args
        cookie_args = get_cookie_args()
        if cookie_args:
            cmd.extend(cookie_args)
    _proxy = get_proxy()
    if _proxy:
        cmd.extend(["--proxy", _proxy])
    cmd.extend(["--", url])
    return cmd


def _ytdlp_video_section_url(
    url: str,
    start: float,
    end: float,
    dest_path: Optional[str] = None,
    use_cookies: bool = True,
    extractor_client: str = "web_embedded,android_vr",
) -> List[str]:
    """Build a yt-dlp command that downloads only [start, end] of the video
    AS A VIDEO FILE (with both video and audio streams) for the renderer.

    Uses web_embedded with Node JS runtime and cookies to download true 1080p/720p.
    """
    pad = SURGICAL_BUFFER_SECONDS
    s = max(0.0, start - pad)
    e = end + pad
    s_str = f"{int(s // 3600):02d}:{int((s % 3600) // 60):02d}:{s % 60:06.3f}"
    e_str = f"{int(e // 3600):02d}:{int((e % 3600) // 60):02d}:{e % 60:06.3f}"

    # yt-dlp requires .%(ext)s template when merging video+audio streams
    out_template = "-"
    if dest_path and dest_path != "-":
        p = Path(dest_path)
        out_template = str(p.parent / f"{p.stem}.%(ext)s")

    cmd = [
        YTDLP_PATH,
        # Native 1080p and 720p H.264 (avc1) HD streams first (avoids slow AV1 decode),
        # with safe fallback to best available.
        "-f", (
            "bv*[height>=1080][vcodec^=avc1]+ba/"
            "137+140/"
            "bv*[height>=720][vcodec^=avc1]+ba/"
            "136+140/"
            "bv*[height>=1080]+ba/"
            "bv*[height>=720]+ba/"
            "bv*+ba/"
            "bestvideo+bestaudio/"
            "b[height>=720]/"
            "b/"
            "best/"
            "18"
        ),
        "--merge-output-format", "mp4",
        "--format-sort", "res:1080,vcodec:h264,fps,size,br",
        "--download-sections", f"*{s_str}-{e_str}",
        *(["--js-runtimes", "node"] if ytdlp_supports_js_runtimes() else []),
        "--extractor-args", f"youtube:player_client={extractor_client}",
        "-o", out_template,
        "--no-warnings",
    ]
    if BGUTIL_POT_BASE_URL:
        cmd.extend(["--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}"])
    if FFMPEG_PATH:
        cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])
    if use_cookies:
        from ..utils.config import get_cookie_args
        cookie_args = get_cookie_args()
        if cookie_args:
            cmd.extend(cookie_args)
    _proxy = get_proxy()
    if _proxy:
        cmd.extend(["--proxy", _proxy])
    cmd.extend(["--", url])
    return cmd


def _download_loq_segment(
    url: str, path: Path, start: float, end: float, source_start: float, source_end: float,
    log_fn: Callable, seg_idx: int, total: int, on_segment_done: Optional[Callable],
) -> Dict:
    """Premium never enters either local download ladder, even on failure."""
    audio = path.suffix == ".m4a"
    key = "audio_path" if audio else "video_path"
    success = False
    try:
        if audio:
            residential_downloader.download_audio(url, path, start=source_start, end=source_end)
        else:
            residential_downloader.download_video(url, str(path), start=source_start, end=source_end)
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError("no media returned")
        success = True
        return {key: str(path), "source_start": source_start, "source_end": source_end}
    except Exception as exc:
        log_fn(f"  LOQ segment {seg_idx + 1}/{total} failed: {str(exc)[:160]}")
        return {key: None, "source_start": start, "source_end": end}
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
        )

    result = None
    final_ok = False
    try:
        for seg_attempt in range(1, 4):
            if seg_attempt == 1:
                cmd = _ytdlp_section_url(url, start, end, dest_path=str(audio_path), use_cookies=False, extractor_client="android;formats=missing_pot")
            elif seg_attempt == 2:
                cmd = _ytdlp_section_url(url, start, end, dest_path=str(audio_path), use_cookies=True, extractor_client="web_embedded")
            else:
                cmd = _ytdlp_section_url(url, start, end, dest_path=str(audio_path), use_cookies=False, extractor_client="ios")
            try:
                result = subprocess.run(
                    cmd, capture_output=True, timeout=120
                )
                if not audio_path.exists():
                    for ext in (".m4a", ".mp4", ".opus", ".webm", ".aac", ".mp3", ".ogg", ".wav"):
                        cand = audio_path.with_suffix(ext)
                        if cand.exists() and cand.stat().st_size > 0:
                            if ext != ".m4a":
                                trans_cmd = [FFMPEG_PATH, "-y", "-i", str(cand), "-vn", "-c:a", "aac", "-b:a", "128k", str(audio_path)]
                                subprocess.run(trans_cmd, capture_output=True, timeout=30)
                                cand.unlink(missing_ok=True)
                            else:
                                cand.rename(audio_path)
                            break
                if audio_path.exists() and audio_path.stat().st_size > 0:
                    final_ok = True
                    break
                err_snippet = (result.stderr or b"")[:200].decode("utf-8", errors="replace").replace("\n", " ")
                _log(f"  [segment {seg_idx + 1}/{total}] attempt {seg_attempt}/4 failed (rc={result.returncode}): {err_snippet[:100]}")
            except subprocess.TimeoutExpired:
                _log(f"  [segment {seg_idx + 1}/{total}] attempt {seg_attempt}/4 timed out")
            except Exception as e:
                _log(f"  [segment {seg_idx + 1}/{total}] attempt {seg_attempt}/4 crashed: {e}")
            if seg_attempt < 4:
                time.sleep(3 * seg_attempt)
        if on_segment_done is not None:
            try:
                on_segment_done(seg_idx, total, final_ok)
            except Exception:
                pass
        if result is None or result.returncode != 0 or not audio_path.exists() or audio_path.stat().st_size == 0:
            _log(f"  Segment {seg_idx + 1} download failed (rc={getattr(result, 'returncode', 'n/a')})")
            return {"audio_path": None, "source_start": start, "source_end": end}
        _log(f"  Segment {seg_idx + 1} ready ({audio_path.stat().st_size / 1024:.0f} KB)")
        # yt-dlp downloads the padded interval (see _ytdlp_section_url).
        # Keep the file's real source timeline so local Whisper timestamps can
        # be mapped back to the original video accurately.
        return {
            "audio_path": str(audio_path),
            "source_start": source_start,
            "source_end": source_end,
        }
    except Exception as e:
        _log(f"  Segment {seg_idx + 1} error: {str(e)[:80]}")
        return {"audio_path": None, "source_start": start, "source_end": end}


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
    prefer_section: bool = False,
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
        )

    final_ok = False
    # 1. Ask ytagent for a verified high-quality source. It reuses an existing
    # cache when present and creates that cache on the first request. The old
    # implementation checked `_cached_source` first, which meant ytagent could
    # never populate an empty cache.
    try:
        from ..utils.ytagent_downloader import download_segment as ytagent_segment, get_cached_source
        if prefer_section and not get_cached_source(url):
            # Avoid populating a multi-hour source cache for a short selection.
            raise FileNotFoundError("No cached source for selected range")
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
        _log(f"  ytagent source unavailable: {ytagent_err}")

    # 2. Try residential downloader if configured (laptop's residential IP)
    if not final_ok and role != "free":
        try:
            residential_downloader.download_video(str(url), str(video_path), start=s, end=e)
            final_ok = True
        except Exception:
            pass

    # 3. Direct surgical yt-dlp with PO token (fastest: downloads only the ~30s clip in ~4s)
    if not final_ok:
        _log(f"  Downloading section [{s:.1f}s - {e:.1f}s] via surgical yt-dlp + PO token...")
        fallback_path = video_path.with_suffix(".fallback.mp4")
        fallback_height = 0
        # android_vr first (no PO token needed, but often 403s from datacenter IPs);
        # web_embedded and tv need a working PO-token provider/cookies; ios last.
        client_ladder = (
            ("android_vr", False),
            ("web_embedded", True),
            ("tv", True),
            ("ios", True),
        )
        for seg_attempt, (client_name, use_cookies) in enumerate(client_ladder, start=1):
            cmd = _ytdlp_video_section_url(
                url, start, end,
                dest_path=str(video_path),
                use_cookies=use_cookies,
                extractor_client=client_name,
            )
            if prefer_section:
                # Stream copies can snap to a preceding keyframe, shifting captions.
                cmd.insert(cmd.index("--"), "--force-keyframes-at-cuts")
            try:
                result = subprocess.run(
                    cmd, capture_output=True, timeout=120
                )
                if not video_path.exists():
                    for ext in (".mp4", ".mkv", ".webm", ".m4v", ".mov", ".ts"):
                        cand = video_path.with_suffix(ext)
                        if cand.exists() and cand.stat().st_size > 1024:
                            if ext != ".mp4":
                                remux_cmd = [FFMPEG_PATH, "-y", "-i", str(cand), "-c", "copy", str(video_path)]
                                subprocess.run(remux_cmd, capture_output=True, timeout=30)
                                cand.unlink(missing_ok=True)
                            else:
                                cand.rename(video_path)
                            break
                if video_path.exists() and video_path.stat().st_size > 1024:
                    try:
                        import cv2
                        cap = cv2.VideoCapture(str(video_path))
                        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                        cap.release()
                        if frames > 0 and h >= 720:
                            final_ok = True
                            _log(f"  [video seg {seg_idx + 1}/{total}] Downloaded HD stream resolution: {w}x{h} ({video_path.stat().st_size / (1024*1024):.1f} MB)")
                            break
                        elif frames > 0 and h > 0:
                            _log(f"  [video seg {seg_idx + 1}/{total}] Stream resolution {w}x{h} < 720p, retrying for HD...")
                            # yt-dlp skips an existing output on the next client.
                            # Move the best usable copy aside before retrying.
                            if h > fallback_height:
                                video_path.replace(fallback_path)
                                fallback_height = h
                            else:
                                video_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                stderr_text = (result.stderr or b"").decode("utf-8", errors="replace")
                err_snippet = stderr_text[:200].replace("\n", " ")
                _log(f"  [video seg {seg_idx + 1}/{total}] attempt {seg_attempt}/{len(client_ladder)} ({client_name}) failed (rc={result.returncode}): {err_snippet[:100]}")
                if "Requested format is not available" in stderr_text:
                    _log(
                        f"  [video seg {seg_idx + 1}/{total}] '{client_name}' returned no usable formats "
                        "(PO-token or cookie gating); next client may help"
                    )
                if "HTTP error 403" in stderr_text or "403 Forbidden" in stderr_text:
                    _log(
                        "  [video seg] 403 on stream URL: the egress IP is likely blocked by YouTube; "
                        "set the residential proxy (get_proxy) for stream downloads"
                    )
            except subprocess.TimeoutExpired:
                _log(f"  [video seg {seg_idx + 1}/{total}] attempt {seg_attempt}/{len(client_ladder)} ({client_name}) timed out")
            except Exception as e:
                _log(f"  [video seg {seg_idx + 1}/{total}] attempt {seg_attempt}/{len(client_ladder)} ({client_name}) crashed: {e}")
            if seg_attempt < len(client_ladder):
                time.sleep(2 * seg_attempt)

        if not final_ok and fallback_path.exists() and fallback_path.stat().st_size > 1024:
            fallback_path.replace(video_path)
            final_ok = True
            _log(f"  [video seg {seg_idx + 1}/{total}] Using best-effort stream ({video_path.stat().st_size / 1024:.0f} KB)")
        else:
            fallback_path.unlink(missing_ok=True)

    # 4. Last-resort full-video android_vr download + local FFmpeg trim
    # (handles videos where YouTube rejects HTTP range requests for --download-sections)
    if not final_ok:
        full_path = video_path.with_suffix(".full.mp4")
        try:
            _log(f"  [video seg {seg_idx + 1}/{total}] Section download failed; trying full android_vr fallback + trim...")
            # yt-dlp does not fall through to the next -f alternative when a
            # selected stream 403s mid-download, so walk tiers explicitly:
            # 1080p avc1 -> 720p -> progressive 360p (no DASH, no merge).
            format_tiers = (
                "bv*[height>=1080][vcodec^=avc1]+ba/bv*[height>=720][vcodec^=avc1]+ba/bv*[height>=720]+ba/b[height>=720]/b",
                "136+140/b[height>=480]/b",
                "18/b",
            )
            for tier_idx, tier_format in enumerate(format_tiers, start=1):
                full_cmd = [
                    YTDLP_PATH,
                    "-f", tier_format,
                    "--merge-output-format", "mp4",
                    "--extractor-args", "youtube:player_client=android_vr",
                    "--retries", "3",
                    "--fragment-retries", "3",
                    "--socket-timeout", "20",
                    "-o", str(full_path.with_suffix(".%(ext)s")),
                    "--no-warnings",
                    "--no-check-certificates",
                ]
                if FFMPEG_PATH:
                    full_cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])
                _proxy = get_proxy()
                if _proxy:
                    full_cmd.extend(["--proxy", _proxy])
                full_cmd.extend(["--", url])
                tier_res = subprocess.run(full_cmd, capture_output=True, timeout=240)
                if full_path.exists() and full_path.stat().st_size > 1024:
                    break
                # A 403 on one tier is expected on blocked IPs; say which tier died.
                tier_err = (tier_res.stderr or b"").decode("utf-8", errors="replace").replace("\n", " ")
                _log(f"  [video seg {seg_idx + 1}/{total}] full-fallback tier {tier_idx}/{len(format_tiers)} failed: {tier_err[:120]}")
            if not full_path.exists():
                for ext in (".mp4", ".mkv", ".webm", ".m4v"):
                    cand = full_path.with_suffix(ext)
                    if cand.exists() and cand.stat().st_size > 1024:
                        full_path = cand
                        break
            if full_path.exists() and full_path.stat().st_size > 1024:
                trim_cmd = [
                    FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{s:.3f}", "-i", str(full_path),
                    "-t", f"{max(1.0, e - s):.3f}",
                    "-c", "copy", str(video_path),
                ]
                subprocess.run(trim_cmd, capture_output=True, timeout=60)
                if video_path.exists() and video_path.stat().st_size > 1024:
                    final_ok = True
                    _log(f"  [video seg {seg_idx + 1}/{total}] Trimmed from full android_vr source ({video_path.stat().st_size / (1024*1024):.1f} MB)")
        except Exception as full_err:
            _log(f"  [video seg {seg_idx + 1}/{total}] full fallback failed: {full_err}")
        finally:
            full_path.unlink(missing_ok=True)

    try:
        if on_segment_done is not None:
            on_segment_done(seg_idx, total, final_ok)
    except Exception:
        pass

    if not final_ok:
        _log(f"  Video segment {seg_idx + 1} download failed")
        return {"video_path": None, "source_start": start, "source_end": end}
    _log(f"  Video segment {seg_idx + 1} ready ({video_path.stat().st_size / 1024:.0f} KB)")
    return {"video_path": str(video_path), "source_start": s, "source_end": e}


def surgical_download_video_youtube(
    url: str,
    candidates: List[Dict],
    task_id: str,
    log_fn: Optional[Callable] = None,
    on_segment_done: Optional[Callable[[int, int, bool], None]] = None,
    prefer_section: bool = False,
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
                on_segment_done, prefer_section,
            )
            futures.append((i, fut))

        for i, fut in futures:
            try:
                seg_meta = fut.result(timeout=timeout)
            except Exception as e:
                log_fn(f"  Video segment {i + 1} worker crashed: {str(e)[:120]}")
                start = float(candidates[i]["start"])
                end = float(candidates[i]["end"])
                seg_meta = {"video_path": None, "source_start": start, "source_end": end}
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

def _run_with_retry(cmd, log_fn, label: str = "yt-dlp", max_attempts: int = 4, timeout: int = 120):
    """Run a yt-dlp command with retries on transient failures (rc=1, bot blocks).

    YouTube's anti-bot sometimes returns rc=1 for specific Webshare rotating-proxy
    IPs. A different IP on the next call often works. We retry with exponential backoff.
    """
    import time
    for attempt in range(1, max_attempts + 1):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if result.returncode == 0:
                return result
            err_snippet = (result.stderr or "")[:150].replace("\n", " ")
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} failed (rc={result.returncode}): {err_snippet}")
        except subprocess.TimeoutExpired:
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} timed out after {timeout}s")
        except Exception as e:
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} crashed: {e}")
        if attempt < max_attempts:
            backoff = 3 * attempt
            time.sleep(backoff)
    return None
