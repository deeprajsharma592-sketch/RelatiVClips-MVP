#!/usr/bin/env python3
"""
RelatiV Residential Download Server — runs on the homelab/residential host.

Receives YouTube download requests from the RelatiV backend (through the
loopback-only API bridge) and streams video back over the home IP.

SECURITY: every /download and /segment request requires
X-RelatiV-Proxy-Token (RESIDENTIAL_DOWNLOAD_TOKEN). Bind to 127.0.0.1 only.

Download strategy, in order:
  1. ytagent's approved `ytdlp_jsless` path (visionos/android_vr + BGutil PO
     tokens), which is what the main pipeline uses.
  2. The cached/verified ytagent source when available.
  3. A direct yt-dlp CLI fallback.
"""

import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

app = FastAPI(title="RelatiV Residential Downloader")

# === CONFIGURATION ===
COOKIES_PATH: Optional[str] = os.environ.get("COOKIES_PATH") or None
PROXY_TOKEN = os.environ.get("RESIDENTIAL_DOWNLOAD_TOKEN", "").strip()
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
TEMP_DIR = Path(os.environ.get("TEMP", tempfile.gettempdir()))
TEMP_DIR.mkdir(parents=True, exist_ok=True)
YT_DLP_CMD = os.environ.get("YT_DLP_CMD", "yt-dlp")
FFMPEG_CMD = os.environ.get("FFMPEG_CMD", "ffmpeg")
BGUTIL_POT_BASE_URL = os.environ.get(
    "BGUTIL_POT_BASE_URL", "http://127.0.0.1:4416"
).strip()
# ====================

# visionos + android_vr are JS-less clients; BGutil supplies PO tokens.
YT_DLP_COMMON_ARGS = [
    "--extractor-args",
    "youtube:player_client=visionos,android_vr",
    "--js-runtimes",
    "node",
]
if BGUTIL_POT_BASE_URL:
    YT_DLP_COMMON_ARGS += [
        "--extractor-args",
        f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}",
    ]

_HIGH_RES_FORMAT = (
    "bestvideo[height<=1080][vcodec^=avc1][ext=mp4]+bestaudio[acodec^=mp4a]/"
    "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
    "bestvideo[height<=1080]+bestaudio/"
    "best[height<=1080]/best"
)

try:
    from ytagent.methods import METHOD_REGISTRY
    from ytagent.methods.base import default_opts
    from ytagent.utils.ids import to_video_id

    from backend.utils.ytagent_downloader import (
        YTAGENT_FORMAT,
        download_high_quality_source,
    )

    _YTAGENT_AVAILABLE = True
    _YTAGENT_IMPORT_ERROR = ""
except Exception as exc:  # optional on non-homelab installs
    _YTAGENT_AVAILABLE = False
    _YTAGENT_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
    YTAGENT_FORMAT = _HIGH_RES_FORMAT


def require_proxy_token(
    x_relativ_proxy_token: Optional[str] = Header(default=None),
) -> None:
    """Shared-secret auth. Empty token means local-only use."""
    if PROXY_TOKEN and not secrets.compare_digest(
        x_relativ_proxy_token or "", PROXY_TOKEN
    ):
        raise HTTPException(status_code=401, detail="Unauthorized residential downloader")


def _media_type(path: Path) -> str:
    return {
        ".webm": "video/webm",
        ".mkv": "video/x-matroska",
        ".mov": "video/quicktime",
        ".m4v": "video/x-m4v",
    }.get(path.suffix.lower(), "video/mp4")


def _cleanup_file(path: Path) -> None:
    path.unlink(missing_ok=True)


def _cleanup_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _cleanup_slice(output_path: Path, owned_dir: Optional[Path]) -> None:
    output_path.unlink(missing_ok=True)
    if owned_dir:
        shutil.rmtree(owned_dir, ignore_errors=True)


def _ytagent_source(url: str) -> tuple[Optional[Path], Optional[Path]]:
    """Return (source_path, owned_temp_dir_or_None).

    A verified cache hit is shared and must not be deleted. A raw jsless
    download goes into a per-request temp dir that the caller deletes.
    """
    if not _YTAGENT_AVAILABLE:
        return None, None

    # Preferred: the pipeline's verified/cached source (normal-length videos).
    try:
        result = download_high_quality_source(url, log=lambda *_: None)
        path = Path(result["path"])
        if path.is_file():
            return path, None
    except Exception as exc:
        print(f"[ytagent] verified source unavailable: {exc}")

    # Short videos can fail the verifier's minimum-size floor; use the same
    # approved jsless method directly so the residential path still works.
    try:
        method = METHOD_REGISTRY.get("ytdlp_jsless")
        if method is None:
            return None, None
        out_dir = TEMP_DIR / f"residential_{uuid.uuid4().hex}"
        result = method(
            to_video_id(url),
            out_dir,
            opts=default_opts(timeout=900, format=YTAGENT_FORMAT),
        )
        if result.ok and result.path and Path(result.path).is_file():
            return Path(result.path), out_dir
        print(f"[ytagent] jsless failed: {getattr(result, 'reason', 'unknown')}")
    except Exception as exc:
        print(f"[ytagent] jsless error: {exc}")
    return None, None


def run_yt_dlp(url: str, format_spec: str) -> tuple[list[str], str]:
    cmd = [YT_DLP_CMD, *YT_DLP_COMMON_ARGS, "-f", format_spec, "-g", url]
    if COOKIES_PATH and os.path.exists(COOKIES_PATH):
        cmd.extend(["--cookies", COOKIES_PATH])
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    urls = [u.strip() for u in result.stdout.strip().split("\n") if u.strip()]
    return urls, result.stderr.strip()


def download_video(
    url: str,
    output_path: Path,
    start: Optional[float] = None,
    end: Optional[float] = None,
    format_spec: Optional[str] = None,
) -> Path:
    """Direct yt-dlp fallback (also usable on Windows)."""
    fmt = format_spec or _HIGH_RES_FORMAT
    out_tmpl = str(output_path.parent / f"{output_path.stem}.%(ext)s")
    cmd = [
        YT_DLP_CMD,
        *YT_DLP_COMMON_ARGS,
        "-f", fmt,
        "--merge-output-format", "mp4",
        "--no-playlist",
        "-o", out_tmpl,
    ]
    if COOKIES_PATH and os.path.exists(COOKIES_PATH):
        cmd.extend(["--cookies", COOKIES_PATH])
    if start is not None or end is not None:
        cmd.extend(["--download-sections", f"*{start or 0}_{end or ''}"])
    cmd.append(url)
    print(f"[yt-dlp] Downloading: {url} (format={fmt})")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if not output_path.exists():
        for ext in (".mp4", ".mkv", ".webm", ".m4a", ".opus", ".aac", ".ogg", ".wav"):
            cand = output_path.with_suffix(ext)
            if cand.exists():
                cand.rename(output_path)
                break
    if result.returncode != 0 and not output_path.exists():
        raise RuntimeError(f"yt-dlp failed:\n{result.stderr}")
    if not output_path.exists():
        raise RuntimeError("No file produced")
    print(f"[yt-dlp] Done: {output_path.stat().st_size // 1024} KB")
    return output_path


def _slice_video(source: Path, output_path: Path, start: Optional[float], end: Optional[float]) -> Path:
    cmd = [FFMPEG_CMD, "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd.extend(["-ss", f"{max(0.0, float(start)):.3f}"])
    if end is not None:
        cmd.extend(["-to", f"{max(0.0, float(end)):.3f}"])
    cmd.extend([
        "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c", "copy", "-avoid_negative_ts", "make_zero",
        "-movflags", "+faststart",
        str(output_path),
    ])
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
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
    source, owned_dir = _ytagent_source(url)
    if source is not None:
        if start is not None or end is not None:
            out_path = TEMP_DIR / f"residential_seg_{uuid.uuid4().hex}.mp4"
            _slice_video(source, out_path, start, end)
            cleanup = BackgroundTask(_cleanup_slice, out_path, owned_dir)
            return out_path, cleanup
        cleanup = BackgroundTask(_cleanup_dir, owned_dir) if owned_dir else None
        return source, cleanup

    out_path = TEMP_DIR / f"residential_{uuid.uuid4().hex}.mp4"
    download_video(url, out_path, start, end, format_spec=format_spec)
    return out_path, BackgroundTask(_cleanup_file, out_path)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "cookies_configured": bool(COOKIES_PATH and os.path.exists(COOKIES_PATH)),
        "yt_dlp": shutil.which(YT_DLP_CMD) or YT_DLP_CMD,
        "ytagent_available": _YTAGENT_AVAILABLE,
        "ytagent_error": _YTAGENT_IMPORT_ERROR or None,
    }


@app.get("/download", dependencies=[Depends(require_proxy_token)])
async def download_video_endpoint(
    url: str = Query(...),
    start: Optional[float] = Query(default=None),
    end: Optional[float] = Query(default=None),
    format_spec: Optional[str] = Query(default=None),
):
    if not url.startswith("http"):
        raise HTTPException(400, "Invalid URL")
    try:
        path, cleanup = _stored_file(url, start, end, format_spec)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"Residential download failed: {str(exc)[:400]}") from exc
    return FileResponse(
        path=path,
        filename="video.mp4",
        media_type=_media_type(path),
        background=cleanup,
    )


@app.post("/segment", dependencies=[Depends(require_proxy_token)])
async def download_segment_endpoint(
    url: str,
    start: float,
    end: float,
    format_spec: Optional[str] = None,
):
    if not url.startswith("http"):
        raise HTTPException(400, "Invalid URL")
    if end <= start:
        raise HTTPException(400, "end must be after start")
    try:
        path, cleanup = _stored_file(url, start, end, format_spec)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"Residential segment failed: {str(exc)[:400]}") from exc
    return FileResponse(
        path=path,
        filename="segment.mp4",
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
