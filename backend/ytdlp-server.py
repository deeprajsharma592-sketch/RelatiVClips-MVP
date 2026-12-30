#!/usr/bin/env python3
"""
RelatiV Residential Download Server — runs on the homelab/residential host.

Receives YouTube download requests from the RelatiV backend (through the
loopback-only API bridge) and streams video back over the home IP.

SECURITY: every health and media request requires
X-RelatiV-Proxy-Token (RESIDENTIAL_DOWNLOAD_TOKEN). Bind to 127.0.0.1 only.

Fetch verified yt-agent sources and slice requested ranges locally.
"""

import asyncio
import urllib.error
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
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
FFMPEG_CMD = os.environ.get("FFMPEG_CMD", "ffmpeg")
DOWNLOAD_TIMEOUT = max(1, min(900, int(os.getenv("RESIDENTIAL_DOWNLOAD_TIMEOUT", "240"))))
DOWNLOAD_SLOTS = threading.BoundedSemaphore(max(1, min(8, int(os.getenv("RESIDENTIAL_MAX_DOWNLOADS", "3")))))

from backend.utils.ytagent_downloader import (
    ClientDisconnectedError,
    YTAGENT_TIMEOUT_SECONDS,
    cookie_jar_status,
    run_cancellable_subprocess,
    run_source_worker,
)
from backend.utils.residential_downloader import VideoUnavailable, YouTubeMediaUnavailable

_ORIG_GET_CACHED_SOURCE = None
_ORIG_DOWNLOAD_FULL = None
_ORIG_DOWNLOAD_WINDOW = None
_ORIG_DOWNLOAD_AUDIO = None

try:
    import ytagent

    from backend.utils.ytagent_downloader import (
        download_audio_only_source,
        download_high_quality_source,
        download_window_source,
        get_cached_source,
    )

    from backend.utils.ytagent_downloader import YTAGENT_ENABLED
    _YTAGENT_AVAILABLE = YTAGENT_ENABLED
    _YTAGENT_IMPORT_ERROR = ""
    _ORIG_GET_CACHED_SOURCE = get_cached_source
    _ORIG_DOWNLOAD_FULL = download_high_quality_source
    _ORIG_DOWNLOAD_WINDOW = download_window_source
    _ORIG_DOWNLOAD_AUDIO = download_audio_only_source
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


def _ytagent_source(
    url: str,
    start: Optional[float] = None,
    end: Optional[float] = None,
    format_spec: Optional[str] = None,
    allow_window: bool = False,
    *,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[Path, Optional[float]]:
    """Return (media, media_start). media_start is set only for window fetches."""
    if not _YTAGENT_AVAILABLE:
        raise RuntimeError("yt-agent unavailable")
    if cancel_event is not None and cancel_event.is_set():
        raise ClientDisconnectedError("Client disconnected")
    cached = (
        get_cached_source(url, cancel_event=cancel_event)
        if get_cached_source is _ORIG_GET_CACHED_SOURCE
        else get_cached_source(url)
    )
    if cached:
        return cached, None
    audio_only = bool(format_spec and format_spec.startswith("bestaudio"))
    if allow_window and audio_only:
        audio_timeout = max(1.0, float(os.getenv("RESIDENTIAL_AUDIO_TIMEOUT_SECONDS", str(DOWNLOAD_TIMEOUT))))
        try:
            if cancel_event is not None and download_audio_only_source is _ORIG_DOWNLOAD_AUDIO:
                audio = run_source_worker(
                    "audio",
                    url,
                    format_spec=format_spec,
                    timeout=audio_timeout,
                    cancel_event=cancel_event,
                )
            else:
                audio = download_audio_only_source(url, format_spec=format_spec)
            return Path(audio["path"]), None
        except Exception as exc:
            if isinstance(exc, ClientDisconnectedError) or (cancel_event is not None and cancel_event.is_set()):
                raise
            if type(exc).__name__ == "VideoUnavailable":
                raise
            print(f"[ytagent] audio-only fetch fell back to full source ({type(exc).__name__})", flush=True)
    if allow_window and start is not None and end is not None:
        window_s = end - start
        max_window = float(os.getenv("RESIDENTIAL_WINDOW_MAX_SECONDS", "600"))
        if window_s > max_window:
            # Long HLS windows crawl on the residential link and hold a download
            # slot for many minutes. The verified full source is much faster.
            print(
                f"[ytagent] skipping {window_s / 60:.1f} min window "
                f"(>{max_window / 60:.1f} min); using full source",
                flush=True,
            )
            allow_window = False
    if allow_window and start is not None and end is not None:
        window_timeout = max(0.1, float(os.getenv("RESIDENTIAL_WINDOW_TIMEOUT_SECONDS", "120")))
        try:
            if cancel_event is not None and download_window_source is _ORIG_DOWNLOAD_WINDOW:
                window = run_source_worker(
                    "window",
                    url,
                    start=start,
                    end=end,
                    format_spec=format_spec,
                    timeout=window_timeout,
                    cancel_event=cancel_event,
                )
            else:
                window = download_window_source(url, start, end, format_spec=format_spec)
            return Path(window["path"]), float(window.get("media_start") or start)
        except Exception as exc:
            if isinstance(exc, ClientDisconnectedError) or (cancel_event is not None and cancel_event.is_set()):
                raise
            # A removed or private video will not become downloadable through
            # the full-source path; keep the permanent classification instead
            # of paying for another fetch attempt.
            if type(exc).__name__ == "VideoUnavailable":
                raise
            # The window fetch is an optimization. A challenge on the range
            # client does not mean the full source is gated, so try the normal
            # path; if that also needs sign-in it still surfaces as 422.
            print(f"[ytagent] window fetch fell back to full source ({type(exc).__name__})", flush=True)
    if cancel_event is not None and download_high_quality_source is _ORIG_DOWNLOAD_FULL:
        full_timeout = max(1.0, float(os.getenv("YTAGENT_TIMEOUT_SECONDS", str(max(DOWNLOAD_TIMEOUT, YTAGENT_TIMEOUT_SECONDS)))))
        result = run_source_worker("full", url, timeout=full_timeout, cancel_event=cancel_event)
    else:
        result = download_high_quality_source(url)
    return Path(result["path"]), None


def _slice_video(
    source: Path,
    output_path: Path,
    start: Optional[float],
    end: Optional[float],
    *,
    cpu_segment: bool = False,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    cmd = [FFMPEG_CMD, "-y", "-hide_banner", "-loglevel", "error"]
    from backend.services.loq_segments import fractional_seek_options
    before_input, after_input = fractional_seek_options(source, start)
    cmd.extend([*before_input, "-i", str(source), *after_input])
    if end is not None:
        cmd.extend(["-t", f"{end - (start or 0):.3f}"])
    if cpu_segment:
        # Preserve the original in cache. Never upscale or stretch the CPU working copy.
        cmd.extend(["-vf", "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"])
    cmd.extend([
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-threads:v", "3",
        "-crf", "18", "-c:a", "aac",
        "-movflags", "+faststart",
        str(output_path),
    ])
    from backend.utils.ytagent_downloader import run_video_slice
    result = run_video_slice(cmd, text=True, timeout=DOWNLOAD_TIMEOUT, cancel_event=cancel_event)
    if result.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 1024:
        output_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg could not slice source: {result.stderr[-300:]}")
    return output_path


def _stored_file(
    url: str,
    start: Optional[float],
    end: Optional[float],
    format_spec: Optional[str],
    timings: dict,
    *,
    allow_window: bool = False,
    cpu_segment: bool = False,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[Path, Optional[BackgroundTask]]:
    """Return a servable file and the cleanup to run after the response."""
    section = start is not None or end is not None
    audio_only = format_spec == "bestaudio[ext=m4a]/bestaudio/best"
    began = time.monotonic()
    source, media_start = _ytagent_source(
        url, start, end, format_spec, allow_window=allow_window, cancel_event=cancel_event,
    )
    timings["source"] = round((time.monotonic() - began) * 1000)
    timings["source_kind"] = "window" if media_start is not None else "full"
    timings["media_start"] = media_start
    if not section and not audio_only:
        return source, None

    # A window fetch already starts at the requested time, so the slice below
    # is relative to that file. A full source keeps its absolute timestamps.
    offset = float(media_start or 0.0)
    rel_start = max(0.0, (start or 0.0) - offset)
    rel_end = None if end is None else max(rel_start, end - offset)

    directory = Path(tempfile.mkdtemp(prefix="residential_", dir=TEMP_DIR))
    try:
        began = time.monotonic()
        out_path = directory / "media.mp4"
        if audio_only:
            path = directory / "audio.m4a"
            command = [FFMPEG_CMD, "-nostdin", "-loglevel", "error", "-ss", str(rel_start), "-i", str(source)]
            if rel_end is not None:
                command.extend(["-t", str(rel_end - rel_start)])
            command.extend(["-map", "0:a:0", "-vn", "-ac", "1", "-c:a", "aac", "-b:a", "96k", str(path)])
            proc = run_cancellable_subprocess(
                command, timeout=DOWNLOAD_TIMEOUT, text=True, cancel_event=cancel_event,
            )
            if proc is not None and proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, command, proc.stdout, proc.stderr)
        else:
            path = _slice_video(
                source, out_path, rel_start, rel_end,
                cpu_segment=cpu_segment, cancel_event=cancel_event,
            )
        if cancel_event is not None and cancel_event.is_set():
            raise ClientDisconnectedError("Client disconnected")
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError("Empty yt-agent media slice")
        timings["slice"] = round((time.monotonic() - began) * 1000)
        timings["media_start"] = offset + rel_start
        return path, BackgroundTask(_cleanup_dir, directory)
    except Exception:
        _cleanup_dir(directory)
        raise


@app.get("/health", dependencies=[Depends(require_proxy_token)])
async def health():
    return {
        "status": "ok",
        "cookies_configured": bool(COOKIES_PATH and os.path.exists(COOKIES_PATH)),
        "cookies": cookie_jar_status(),
        "downloader": "ytagent",
        "ytagent_available": _YTAGENT_AVAILABLE,
        "ytagent_error": _YTAGENT_IMPORT_ERROR or None,
    }


@app.get("/preview", dependencies=[Depends(require_proxy_token)])
def preview(video_id: str = Query(..., pattern=r"^[A-Za-z0-9_-]{11}$")):
    from backend.services.youtube_preview import fast_preview

    try:
        data = fast_preview(video_id)
    except urllib.error.HTTPError as exc:
        status = 503 if exc.code >= 500 or exc.code in (408, 429) else 404
        raise HTTPException(status, "Video metadata unavailable") from None
    except OSError:
        raise HTTPException(503, "Metadata lookup interrupted") from None
    except ValueError:
        data = None
    if not data:
        raise HTTPException(404, "Video duration unavailable")
    return data


async def _run_cancellable_media(
    request: Request,
    url: str,
    start: Optional[float],
    end: Optional[float],
    format_spec: Optional[str],
    name: str,
    *,
    allow_window: bool = False,
    cpu_segment: bool = False,
) -> FileResponse:
    cancel_event = threading.Event()
    done = asyncio.Event()

    async def _watch_disconnect() -> None:
        try:
            while not done.is_set():
                if await request.is_disconnected():
                    cancel_event.set()
                    return
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            return

    watcher = asyncio.create_task(_watch_disconnect())
    try:
        return await asyncio.to_thread(
            _serve_media,
            url,
            start,
            end,
            format_spec,
            name,
            allow_window=allow_window,
            cpu_segment=cpu_segment,
            cancel_event=cancel_event,
        )
    except asyncio.CancelledError:
        cancel_event.set()
        raise
    finally:
        done.set()
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass


@app.get("/download", dependencies=[Depends(require_proxy_token)])
async def download_video_endpoint(
    request: Request,
    url: str = Query(...),
    start: Optional[float] = Query(default=None),
    end: Optional[float] = Query(default=None),
    format_spec: Optional[str] = Query(default=None),
    window: int = Query(default=0),
    cpu_segment: int = Query(default=0),
):
    return await _run_cancellable_media(
        request, url, start, end, format_spec, "video",
        allow_window=window == 1, cpu_segment=cpu_segment == 1,
    )


@app.post("/segment", dependencies=[Depends(require_proxy_token)])
async def download_segment_endpoint(
    request: Request,
    url: str,
    start: float,
    end: float,
    format_spec: Optional[str] = None,
    window: int = 0,
):
    return await _run_cancellable_media(
        request, url, start, end, format_spec, "segment", allow_window=window == 1,
    )


def _serve_media(
    url: str, start: Optional[float], end: Optional[float], format_spec: Optional[str], name: str,
    *, allow_window: bool = False, cpu_segment: bool = False,
    cancel_event: Optional[threading.Event] = None,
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
        started = time.monotonic()
        timings = {}
        path, cleanup = _stored_file(
            url, start, end, format_spec, timings,
            allow_window=allow_window, cpu_segment=cpu_segment, cancel_event=cancel_event,
        )
        if PORT == 8766 and cleanup and path.name == "media.mp4":
            from backend.services.loq_segments import remember
            remember(path)
        prepared_ms = round((time.monotonic() - started) * 1000)
    except ClientDisconnectedError as exc:
        print(f"[ytagent] video={url.split('v=')[-1]} range={start}-{end} cancelled=client_disconnected", flush=True)
        raise HTTPException(499, "Client disconnected") from exc
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Residential download timed out") from exc
    except Exception as exc:
        print(
            f"[ytagent] video={url.split('v=')[-1]} range={start}-{end} "
            f"error={type(exc).__name__} detail={str(exc)[:180]!r}",
            flush=True,
        )
        if str(exc).startswith("YOUTUBE_AUTH_EXPIRED:"):
            raise HTTPException(422, "YouTube requested sign-in",
                                headers={"X-RelatiV-Error": "youtube_sign_in"}) from exc
        if isinstance(exc, YouTubeMediaUnavailable):
            raise HTTPException(422, "Source media unavailable",
                                headers={"X-RelatiV-Error": exc.code}) from exc
        if isinstance(exc, VideoUnavailable):
            raise HTTPException(422, "Video unavailable",
                                headers={"X-RelatiV-Error": "video_unavailable"}) from exc
        raise HTTPException(502, "Residential download failed") from exc
    finally:
        DOWNLOAD_SLOTS.release()
    return FileResponse(
        path=path,
        filename=f"{name}{path.suffix}",
        media_type=_media_type(path),
        background=cleanup,
        headers={"X-Relativ-Prepare-Ms": str(prepared_ms),
                 "X-Relativ-Source-Ms": str(timings["source"]),
                 "X-Relativ-Slice-Ms": str(timings.get("slice", 0)),
                 "X-Relativ-Media-Start": f"{(timings.get('media_start') if timings.get('media_start') is not None else (start or 0)):.6f}",
                 "X-Relativ-Source-Kind": timings.get("source_kind", "full")},
    )


def main():
    print("=" * 50)
    print("RelatiV Residential Download Server")
    print("=" * 50)
    print(f"  Temp dir   : {TEMP_DIR}")
    print(f"  Cookies    : {COOKIES_PATH}")
    jar = cookie_jar_status()
    if jar.get("stale"):
        age = jar.get("age_days")
        print(f"  WARNING    : cookie jar {'missing' if not jar.get('configured') else f'{age} days old'} — "
              "YouTube downloads may hit sign-in walls", flush=True)
    print(f"  ytagent    : {_YTAGENT_AVAILABLE}" + (f" ({_YTAGENT_IMPORT_ERROR})" if _YTAGENT_IMPORT_ERROR else ""))
    print(f"Starting server on http://{HOST}:{PORT}")
    print("=" * 50)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
