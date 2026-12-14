"""Authenticated media transport between the pipeline and the residential LOQ host."""

import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from .config import (
    FFMPEG_PATH,
    RESIDENTIAL_DOWNLOAD_TIMEOUT,
    RESIDENTIAL_DOWNLOAD_TOKEN,
    RESIDENTIAL_DOWNLOAD_URL,
)

BASE_URL = RESIDENTIAL_DOWNLOAD_URL.strip().rstrip("/")
AUDIO_FORMAT = "bestaudio[ext=m4a]/bestaudio/best"


def pipeline_role() -> str:
    return os.getenv("PIPELINE_ROLE", "").strip().lower()


def download_timeout() -> int:
    return max(1, min(900, RESIDENTIAL_DOWNLOAD_TIMEOUT))


def _headers() -> dict:
    headers = {"User-Agent": "RelatiV/2.0"}
    if RESIDENTIAL_DOWNLOAD_TOKEN:
        headers["X-RelatiV-Proxy-Token"] = RESIDENTIAL_DOWNLOAD_TOKEN
    return headers


def is_configured() -> bool:
    role = pipeline_role()
    if role == "free" or (role == "premium" and not RESIDENTIAL_DOWNLOAD_TOKEN):
        return False
    try:
        parsed = urlsplit(BASE_URL)
        return bool(
            parsed.scheme in {"http", "https"} and parsed.hostname
            and parsed.username is None and not parsed.query and not parsed.fragment
        )
    except ValueError:
        return False


def is_reachable() -> bool:
    if not is_configured():
        return False
    try:
        import requests
        with requests.get(
            f"{BASE_URL}/health", timeout=5, headers=_headers(), allow_redirects=False,
        ) as response:
            return response.status_code == 200
    except Exception:
        return False


def download_video(
    url: str,
    output_path: str,
    start: Optional[float] = None,
    end: Optional[float] = None,
    format_spec: Optional[str] = None,
) -> str:
    """Fetch once from LOQ, publishing only a complete, nonempty media file."""
    if not is_configured():
        raise RuntimeError("LOQ requires RESIDENTIAL_DOWNLOAD_URL and RESIDENTIAL_DOWNLOAD_TOKEN")

    import requests

    params = {"url": url}
    for name, value in (("start", start), ("end", end), ("format_spec", format_spec)):
        if value is not None:
            params[name] = str(value)
    timeout = download_timeout()
    deadline = time.monotonic() + timeout
    target = Path(output_path)
    try:
        with requests.get(
            f"{BASE_URL}/download", params=params, headers=_headers(), stream=True,
            timeout=(min(5, timeout), timeout), allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise RuntimeError(f"LOQ download failed: HTTP {response.status_code}")
            content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if content_type not in {"", "application/octet-stream"} and not content_type.startswith(("video/", "audio/")):
                raise RuntimeError("LOQ returned a non-media response")
            with tempfile.TemporaryDirectory(dir=target.parent) as directory:
                partial = Path(directory) / "download.part"
                with partial.open("wb") as output:
                    for chunk in response.iter_content(chunk_size=256 * 1024):
                        if time.monotonic() >= deadline:
                            raise RuntimeError(f"LOQ download timed out ({timeout}s)")
                        output.write(chunk)
                    size = output.tell()
                expected = response.headers.get("Content-Length")
                if not size or (expected and not response.headers.get("Content-Encoding") and str(size) != expected):
                    raise RuntimeError("LOQ returned empty or incomplete media")
                partial.replace(target)
        return output_path
    except requests.exceptions.Timeout as exc:
        raise RuntimeError(f"LOQ download timed out ({timeout}s)") from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("LOQ download unavailable or interrupted") from exc


def download_audio(
    url: str, output_path: Path, start: Optional[float] = None, end: Optional[float] = None,
) -> str:
    """Normalize LOQ media to a transcription WAV or a surgical M4A locally."""
    transcription = output_path.suffix == ".wav"
    encoding = ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"] if transcription else [
        "-c:a", "aac", "-b:a", "128k",
    ]
    with tempfile.TemporaryDirectory(dir=output_path.parent) as directory:
        source = Path(directory) / "source.mp4"
        converted = Path(directory) / output_path.name
        if pipeline_role() == "premium":
            download_video(url, str(source), start=start, end=end, format_spec=AUDIO_FORMAT)
        else:
            download_video(url, str(source))
        result = subprocess.run(
            [FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
             "-i", str(source), "-map", "0:a:0", "-vn", *encoding, str(converted)],
            capture_output=True, timeout=300 if transcription else 30,
        )
        if result.returncode or not converted.is_file() or converted.stat().st_size <= 1024:
            raise RuntimeError("Could not extract audio from LOQ media")
        converted.replace(output_path)
    return str(output_path)
