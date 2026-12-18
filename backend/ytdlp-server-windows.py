#!/usr/bin/env python3
"""
RelatiV Residential Download Server — runs on the homelab/residential host.

Receives YouTube download requests from the RelatiV backend (through the
loopback-only API bridge) and streams video back over the home IP.

SECURITY: every health and media request requires
X-RelatiV-Proxy-Token (RESIDENTIAL_DOWNLOAD_TOKEN). Bind to 127.0.0.1 only.

Fetch verified yt-agent sources and slice requested ranges locally.
"""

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
FFMPEG_CMD = os.environ.get("FFMPEG_CMD", "ffmpeg")
DOWNLOAD_TIMEOUT = max(1, min(900, int(os.getenv("RESIDENTIAL_DOWNLOAD_TIMEOUT", "240"))))
DOWNLOAD_SLOTS = threading.BoundedSemaphore(max(1, min(8, int(os.getenv("RESIDENTIAL_MAX_DOWNLOADS", "3")))))

try:
    import ytagent

    from backend.utils.ytagent_downloader import (
        download_high_quality_source,
        get_cached_source,
    )

    from backend.utils.ytagent_downloader import YTAGENT_ENABLED
    _YTAGENT_AVAILABLE = YTAGENT_ENABLED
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


def _ytagent_source(url: str) -> Path:
    if not _YTAGENT_AVAILABLE:
        raise RuntimeError("yt-agent unavailable")
    cached = get_cached_source(url)
    if cached:
        return cached
    return Path(download_high_quality_source(url)["path"])


def _slice_video(source: Path, output_path: Path, start: Optional[float], end: Optional[float]) -> Path:
    cmd = [FFMPEG_CMD, "-y", "-hide_banner", "-loglevel", "error"]
    from backend.services.loq_segments import fractional_seek_options
    before_input, after_input = fractional_seek_options(source, start)
    cmd.extend([*before_input, "-i", str(source), *after_input])
    if end is not None:
        cmd.extend(["-t", f"{end - (start or 0):.3f}"])
    cmd.extend([
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-threads:v", "3",
        "-crf", "18", "-c:a", "aac",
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
    timings: dict,
) -> tuple[Path, Optional[BackgroundTask]]:
    """Return a servable file and the cleanup to run after the response."""
    section = start is not None or end is not None
    audio_only = format_spec == "bestaudio[ext=m4a]/bestaudio/best"
    began = time.monotonic()
    source = _ytagent_source(url)
    timings["source"] = round((time.monotonic() - began) * 1000)
    if not section and not audio_only:
        return source, None

    directory = Path(tempfile.mkdtemp(prefix="residential_", dir=TEMP_DIR))
    try:
        began = time.monotonic()
        out_path = directory / "media.mp4"
        if audio_only:
            path = directory / "audio.m4a"
            command = [FFMPEG_CMD, "-nostdin", "-loglevel", "error", "-ss", str(start or 0), "-i", str(source)]
            if end is not None:
                command.extend(["-t", str(end - (start or 0))])
            command.extend(["-map", "0:a:0", "-vn", "-ac", "1", "-c:a", "aac", "-b:a", "96k", str(path)])
            subprocess.run(command, capture_output=True, check=True, timeout=DOWNLOAD_TIMEOUT)
        else:
            path = _slice_video(source, out_path, start, end)
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError("Empty yt-agent media slice")
        timings["slice"] = round((time.monotonic() - began) * 1000)
        return path, BackgroundTask(_cleanup_dir, directory)
    except Exception:
        _cleanup_dir(directory)
        raise


@app.get("/health", dependencies=[Depends(require_proxy_token)])
async def health():
    return {
        "status": "ok",
        "cookies_configured": bool(COOKIES_PATH and os.path.exists(COOKIES_PATH)),
        "downloader": "ytagent",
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
        started = time.monotonic()
        timings = {}
        path, cleanup = _stored_file(url, start, end, format_spec, timings)
        if PORT == 8766 and cleanup and path.name == "media.mp4":
            from backend.services.loq_segments import remember
            remember(path)
        prepared_ms = round((time.monotonic() - started) * 1000)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Residential download timed out") from exc
    except Exception as exc:
        print(f"[ytagent] video={url.split('v=')[-1]} range={start}-{end} error={type(exc).__name__}", flush=True)
        if str(exc).startswith("YOUTUBE_AUTH_EXPIRED:"):
            raise HTTPException(422, "YouTube requested sign-in",
                                headers={"X-RelatiV-Error": "youtube_sign_in"}) from exc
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
                 "X-Relativ-Slice-Ms": str(timings.get("slice", 0))},
    )


def main():
    print("=" * 50)
    print("RelatiV Residential Download Server")
    print("=" * 50)
    print(f"  Temp dir   : {TEMP_DIR}")
    print(f"  Cookies    : {COOKIES_PATH}")
    print(f"  ytagent    : {_YTAGENT_AVAILABLE}" + (f" ({_YTAGENT_IMPORT_ERROR})" if _YTAGENT_IMPORT_ERROR else ""))
    print(f"Starting server on http://{HOST}:{PORT}")
    print("=" * 50)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
