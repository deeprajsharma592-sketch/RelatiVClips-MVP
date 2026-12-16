#!/usr/bin/env python3
"""
RelatiV Residential Download Server — runs on the homelab/residential host.

Receives YouTube download requests from the RelatiV backend (through the
loopback-only API bridge) and streams video back over the home IP.

SECURITY: every health and media request requires
X-RelatiV-Proxy-Token (RESIDENTIAL_DOWNLOAD_TOKEN). Bind to 127.0.0.1 only.

Use verified ytagent sources when available. Cold sections and audio-only
requests use bounded yt-dlp downloads instead of fetching the full video.
"""

from functools import lru_cache
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

app = FastAPI(title="RelatiV Residential Downloader", openapi_url=None)

# === CONFIGURATION ===
COOKIES_PATH: Optional[str] = os.environ.get("COOKIES_PATH") or None
PROXY_TOKEN = os.environ.get("RESIDENTIAL_DOWNLOAD_TOKEN", "").strip()
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
TEMP_DIR = Path(os.environ.get("TEMP", tempfile.gettempdir()))
TEMP_DIR.mkdir(parents=True, exist_ok=True)
YT_DLP_CMD = os.environ.get("YT_DLP_CMD", "yt-dlp")
FFMPEG_CMD = os.environ.get("FFMPEG_CMD", "ffmpeg")
DOWNLOAD_TIMEOUT = max(1, min(900, int(os.getenv("RESIDENTIAL_DOWNLOAD_TIMEOUT", "240"))))
DOWNLOAD_SLOTS = threading.BoundedSemaphore(max(1, min(8, int(os.getenv("RESIDENTIAL_MAX_DOWNLOADS", "3")))))
BGUTIL_POT_BASE_URL = os.environ.get(
    "BGUTIL_POT_BASE_URL", "http://127.0.0.1:4416"
).strip()
# ====================

# visionos + android_vr are JS-less clients; BGutil supplies PO tokens.
YT_DLP_JS_ARGS = ["--js-runtimes", "node"]
if BGUTIL_POT_BASE_URL:
    YT_DLP_JS_ARGS += [
        "--extractor-args",
        f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}",
    ]
YT_DLP_COMMON_ARGS = [
    "--extractor-args",
    "youtube:player_client=visionos,android_vr",
    *YT_DLP_JS_ARGS,
]

# A codec preference must never let a 360p AVC stream hide an HD alternative.
_HD_FORMAT = (
    "bestvideo[height=1080][vcodec^=avc1][ext=mp4]+bestaudio[acodec^=mp4a]/"
    "bestvideo[height>=720][height<=1080]+bestaudio/"
    "best[height>=720][height<=1080]"
)
_HIGH_RES_FORMAT = (
    _HD_FORMAT + "/"
    "bestvideo[height<=1080]+bestaudio/"
    "best[height<=1080]/best"
)

try:
    import ytagent

    from backend.utils.ytagent_downloader import (
        download_high_quality_source,
        get_cached_source,
    )

    _YTAGENT_AVAILABLE = True
    _YTAGENT_IMPORT_ERROR = ""
except Exception as exc:  # optional on non-homelab installs
    _YTAGENT_AVAILABLE = False
    _YTAGENT_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


async def require_proxy_token(
    x_relativ_proxy_token: Optional[str] = Header(default=None),
) -> None:
    if not PROXY_TOKEN:
        raise HTTPException(status_code=503, detail="Residential downloader token not configured")
    if not secrets.compare_digest(
        (x_relativ_proxy_token or "").encode(), PROXY_TOKEN.encode()
    ):
        raise HTTPException(status_code=401, detail="Unauthorized residential downloader")


def _youtube_url(url: str) -> str:
    """Discard all user-controlled data except a single public YouTube video ID."""
    try:
        parsed = urlsplit(url)
        host = parsed.netloc.lower()
        video_id = ""
        if host in {"youtu.be", "www.youtu.be"}:
            video_id = parsed.path.removeprefix("/").removesuffix("/")
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            if parsed.path == "/watch":
                values = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=64).get("v", [])
                if len(values) == 1:
                    video_id = values[0]
            else:
                match = re.fullmatch(r"/(?:shorts|live|embed|v)/([a-zA-Z0-9_-]{11})/?", parsed.path)
                if match:
                    video_id = match.group(1)
        if parsed.scheme in {"https", "http"} and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
            return f"https://www.youtube.com/watch?v={video_id}"
    except ValueError:
        pass
    raise HTTPException(400, "A public YouTube video URL is required")


def _media_type(path: Path) -> str:
    return {
        ".m4a": "audio/mp4",
        ".opus": "audio/opus",
        ".ogg": "audio/ogg",
        ".aac": "audio/aac",
        ".wav": "audio/wav",
        ".webm": "video/webm",
        ".mkv": "video/x-matroska",
        ".mov": "video/quicktime",
        ".m4v": "video/x-m4v",
    }.get(path.suffix.lower(), "video/mp4")


def _cleanup_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _ytagent_source(url: str, section: bool) -> Optional[Path]:
    if not _YTAGENT_AVAILABLE:
        return None

    try:
        if section:
            return get_cached_source(url)
        result = download_high_quality_source(url, log=lambda *_: None)
        path = Path(result["path"])
        if path.is_file():
            return path
    except Exception as exc:
        print(f"[ytagent] verified source unavailable: {exc}")
    return None


@lru_cache(maxsize=1)
def _supports_bounded_http() -> bool:
    """Older FFmpeg builds reject these options. Probe once per process."""
    try:
        result = subprocess.run(
            [FFMPEG_CMD, "-hide_banner", "-h", "protocol=http"],
            capture_output=True, text=True, timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and all(
        option in result.stdout for option in
        ("-initial_request_size", "-request_size", "-multiple_requests", "-short_seek_size")
    )


def _valid_audio_window(path: Path, expected: float) -> bool:
    """A failed HTTP seek can leave a successful exit and an empty MP4."""
    try:
        result = subprocess.run(
            [os.getenv("FFPROBE_PATH") or "ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=5,
        )
        actual = float(result.stdout.strip())
        return result.returncode == 0 and actual > 0 and abs(actual - expected) <= 0.5
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _run_bounded_download(cmd: list[str], timeout: float) -> int:
    """Stop the FFmpeg child too before falling back to the old download path."""
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          start_new_session=os.name == "posix") as proc:
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                # On Windows the /T option includes descendant processes.
                try:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True, timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                proc.kill()
            raise


def _download_attempt(
    url: str,
    attempt_path: Path,
    fmt: str,
    start: Optional[float],
    end: Optional[float],
    *,
    extra_args: list[str],
    use_cookies: bool,
    audio_only: bool,
    fast_encode: bool = False,
    request_size: int = 0,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> Optional[Path]:
    out_tmpl = str(attempt_path.parent / f"{attempt_path.stem}.%(ext)s")
    cmd = [
        YT_DLP_CMD,
        "--ignore-config", "--no-progress",
        # googlevideo can hand back an IPv6-only route that stalls on the
        # residential line; IPv4 is the reliable path for cold sections.
        "--force-ipv4",
        "--socket-timeout", "15", "--retries", "1",
        "--fragment-retries", "1", "--extractor-retries", "1",
        *extra_args,
        "-f", fmt,
        "--no-playlist",
        "-o", out_tmpl,
    ]
    if audio_only and start is None and end is None:
        cmd.extend(["--http-chunk-size", "8388608"])
    if not audio_only:
        cmd.extend(["--merge-output-format", "mp4"])
    if use_cookies and COOKIES_PATH and os.path.exists(COOKIES_PATH):
        cmd.extend(["--cookies", COOKIES_PATH])
    if start is not None or end is not None:
        stop = f"{end:.3f}" if end is not None else "inf"
        cmd.extend(["--download-sections", f"*{start or 0:.3f}-{stop}"])
        if request_size:
            cmd.extend(["--ffmpeg-location", shutil.which(FFMPEG_CMD) or FFMPEG_CMD,
                        "--downloader-args",
                        f"ffmpeg_i:-request_size {request_size} -initial_request_size 524288 "
                        f"-multiple_requests 0 -short_seek_size {request_size}"])
        if not audio_only:
            # Keep frame-accurate seeking. Limit CPU contention when several
            # clips encode concurrently, and avoid slow default VP9 encoding.
            cmd.append("--force-keyframes-at-cuts")
            if fast_encode:
                cmd.extend(["--downloader-args",
                            "ffmpeg_o:-f mp4 -c:v libx264 -preset veryfast -crf 21 -threads:v 2 -c:a aac"])
    cmd.extend(["--", url])
    if request_size:
        returncode = _run_bounded_download(cmd, timeout)
    else:
        returncode = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).returncode
    if returncode:
        return None
    for ext in (".mp4", ".mkv", ".webm", ".m4a", ".opus", ".aac", ".ogg", ".wav"):
        candidate = attempt_path.with_suffix(ext)
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    return None


def _video_height(path: Path) -> Optional[int]:
    """Return zero for invalid media, None when the probe isn't installed."""
    try:
        probe = subprocess.run(
            [os.getenv("FFPROBE_PATH") or "ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=height", "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=5,
        )
        return int(probe.stdout.strip()) if probe.returncode == 0 else 0
    except (OSError, subprocess.TimeoutExpired):
        return None
    except ValueError:
        return 0


def download_video(
    url: str,
    output_path: Path,
    start: Optional[float] = None,
    end: Optional[float] = None,
    format_spec: Optional[str] = None,
) -> Path:
    """Direct yt-dlp fallback (also usable on Windows)."""
    fmt = format_spec or _HIGH_RES_FORMAT
    audio_only = bool(format_spec and format_spec == "bestaudio[ext=m4a]/bestaudio/best")
    attempts: list[tuple[list[str], bool]] = [
        (YT_DLP_JS_ARGS, False),
        (YT_DLP_COMMON_ARGS, False),
    ]
    if COOKIES_PATH and os.path.exists(COOKIES_PATH):
        attempts.append((YT_DLP_JS_ARGS, True))

    audio_window = audio_only and end is not None
    section_window = end is not None
    duration = end - (start or 0) if section_window else 0
    bounded = section_window and (audio_only or not format_spec) and _supports_bounded_http()
    if bounded:
        # One bounded attempt, then the existing clients with ordinary HTTP.
        attempts.insert(0, (YT_DLP_JS_ARGS, False))

    print(f"[yt-dlp] Downloading: {url} (format={fmt})")
    check_section = not format_spec and (start is not None or end is not None)
    fallback = None
    fallback_height = 0
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT
    for idx, (extra_args, use_cookies) in enumerate(attempts):
        # Audio retries and optional HD upgrades share the original deadline.
        timeout = deadline - time.monotonic() if fallback or audio_window else DOWNLOAD_TIMEOUT
        if timeout <= 0:
            break
        request_size = 0
        if bounded and idx == 0:
            if audio_only:
                request_size = (4 if duration <= 240 else 8) * 1024 * 1024
                # Reserve at least 35% of the deadline for the ordinary fallback.
                timeout = min(timeout * 0.65, max(20, duration / 8))
            else:
                request_size = 8 * 1024 * 1024
                timeout = min(timeout * 0.65, max(45, duration))
        try:
            candidate = _download_attempt(
                url, output_path.with_stem(f"{output_path.stem}_{idx}"),
                _HD_FORMAT if fallback else fmt, start, end,
                extra_args=extra_args, use_cookies=use_cookies, audio_only=audio_only,
                fast_encode=not format_spec and idx <= (1 if bounded else 0),
                timeout=timeout, request_size=request_size,
            )
        except subprocess.TimeoutExpired:
            if request_size:
                continue
            if fallback:
                break
            raise
        if candidate is None:
            continue
        if audio_window and not _valid_audio_window(candidate, duration):
            candidate.unlink(missing_ok=True)
            continue
        if not check_section:
            return candidate
        height = _video_height(candidate)
        if height is None:
            print("[yt-dlp] ffprobe unavailable, section resolution unknown")
            return fallback or candidate
        if height >= 720:
            print(f"[yt-dlp] Verified {height}p section")
            return candidate
        if height > 0 and (fallback is None or height > fallback_height):
            fallback, fallback_height = candidate, height
            print(f"[yt-dlp] {height}p section available, checking remaining clients for HD")
    if fallback:
        print(f"[yt-dlp] No HD stream available, using {fallback_height}p section")
        return fallback
    raise RuntimeError("yt-dlp failed")


def _slice_video(source: Path, output_path: Path, start: Optional[float], end: Optional[float]) -> Path:
    cmd = [FFMPEG_CMD, "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd.extend(["-ss", f"{max(0.0, float(start)):.3f}"])
    if end is not None:
        cmd.extend(["-t", f"{end - (start or 0):.3f}"])
    cmd.extend([
        "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-c:a", "aac",
        "-movflags", "+faststart",
        str(output_path),
    ])
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=DOWNLOAD_TIMEOUT)
    if result.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 1024:
        output_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not slice source: {result.stderr[-300:]}")
    return output_path


def _stored_file(
    url: str,
    start: Optional[float],
    end: Optional[float],
    format_spec: Optional[str],
) -> tuple[Path, Optional[BackgroundTask]]:
    """Return a servable file and the cleanup to run after the response."""
    section = start is not None or end is not None
    audio_only = format_spec == "bestaudio[ext=m4a]/bestaudio/best"
    source = _ytagent_source(url, section or audio_only) if not format_spec or audio_only else None
    if source is not None and not section and not audio_only:
        return source, None

    directory = Path(tempfile.mkdtemp(prefix="residential_", dir=TEMP_DIR))
    try:
        out_path = directory / "media.mp4"
        if source is not None and audio_only:
            path = directory / "audio.m4a"
            command = [FFMPEG_CMD, "-nostdin", "-loglevel", "error", "-ss", str(start or 0), "-i", str(source)]
            if end is not None:
                command.extend(["-t", str(end - (start or 0))])
            command.extend(["-map", "0:a:0", "-vn", "-ac", "1", "-c:a", "aac", "-b:a", "96k", str(path)])
            subprocess.run(command, capture_output=True, check=True, timeout=DOWNLOAD_TIMEOUT)
        elif source is not None:
            path = _slice_video(source, out_path, start, end)
        else:
            path = download_video(url, out_path, start, end, format_spec=format_spec)
        return path, BackgroundTask(_cleanup_dir, directory)
    except Exception:
        _cleanup_dir(directory)
        raise


@app.get("/health", dependencies=[Depends(require_proxy_token)])
async def health():
    return {
        "status": "ok",
        "cookies_configured": bool(COOKIES_PATH and os.path.exists(COOKIES_PATH)),
        "yt_dlp": shutil.which(YT_DLP_CMD) or YT_DLP_CMD,
        "ytagent_available": _YTAGENT_AVAILABLE,
        "ytagent_error": _YTAGENT_IMPORT_ERROR or None,
    }


@app.get("/download", dependencies=[Depends(require_proxy_token)])
def download_video_endpoint(
    url: str = Query(...),
    start: Optional[float] = Query(default=None),
    end: Optional[float] = Query(default=None),
    format_spec: Optional[str] = Query(default=None),
):
    return _serve_media(url, start, end, format_spec, "video")


@app.post("/segment", dependencies=[Depends(require_proxy_token)])
def download_segment_endpoint(
    url: str,
    start: float,
    end: float,
    format_spec: Optional[str] = None,
):
    return _serve_media(url, start, end, format_spec, "segment")


def _serve_media(
    url: str, start: Optional[float], end: Optional[float], format_spec: Optional[str], name: str,
) -> FileResponse:
    url = _youtube_url(url)
    if any(value is not None and (not math.isfinite(value) or value < 0) for value in (start, end)):
        raise HTTPException(400, "Invalid time range")
    if end is not None and end <= (start or 0):
        raise HTTPException(400, "end must be after start")
    if format_spec and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+*/\[\]=^<>?-]{0,255}", format_spec):
        raise HTTPException(400, "Invalid format selector")
    if not DOWNLOAD_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Residential downloader busy", headers={"Retry-After": "5"})
    try:
        path, cleanup = _stored_file(url, start, end, format_spec)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Residential download timed out") from exc
    except Exception as exc:
        raise HTTPException(502, "Residential download failed") from exc
    finally:
        DOWNLOAD_SLOTS.release()
    return FileResponse(
        path=path,
        filename=f"{name}{path.suffix}",
        media_type=_media_type(path),
        background=cleanup,
    )


def main():
    print("=" * 50)
    print("RelatiV Residential Download Server")
    print("=" * 50)
    print(f"  Temp dir   : {TEMP_DIR}")
    print(f"  Cookies    : {COOKIES_PATH}")
    print(f"  ytagent    : {_YTAGENT_AVAILABLE}" + (f" ({_YTAGENT_IMPORT_ERROR})" if _YTAGENT_IMPORT_ERROR else ""))
    print(f"  yt-dlp     : {YT_DLP_CMD}")
    print(f"Starting server on http://{HOST}:{PORT}")
    print("=" * 50)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
