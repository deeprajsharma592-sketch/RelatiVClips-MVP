"""Authenticated media transport between the pipeline and the residential LOQ host."""

import os
import subprocess
import tempfile
import threading
import time
from email.utils import parsedate_to_datetime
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
WINDOW_FETCH_ENABLED = os.getenv("WINDOW_FETCH_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}


def _window_fetch_enabled() -> bool:
    """Window-only source fetch is opt-in; the LOQ server also enforces it."""
    return WINDOW_FETCH_ENABLED
_MAX_ATTEMPTS = 3
_MAX_BUSY_ATTEMPTS = 24
_TRANSIENT_STATUSES = {408, 429, 502, 503, 504}


class ResidentialDownloadError(RuntimeError):
    """LOQ bridge transport failure carrying an optional HTTP status."""

    def __init__(self, message: str, *, status_code: Optional[int] = None):
        self.status_code = status_code
        super().__init__(message)


class YouTubeSignInRequired(RuntimeError):
    def __init__(self):
        super().__init__("YOUTUBE_AUTH_EXPIRED: YouTube requested sign-in.")


class YouTubeMediaUnavailable(RuntimeError):
    codes = {"youtube_media_forbidden", "youtube_format_unavailable"}

    def __init__(self, code):
        if code not in self.codes:
            raise ValueError("Unknown YouTube media error")
        self.code = code
        super().__init__(code.upper() + ": Source media unavailable.")


class VideoUnavailable(RuntimeError):
    def __init__(self):
        super().__init__("Video unavailable or was removed.")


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


def _retry_delay(value: str, attempt: int) -> float:
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is not None:
            return max(0, date.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return 2 ** attempt


def _missing_server_token(response, deadline: float) -> bool:
    prefix = bytearray()
    for chunk in response.iter_content(chunk_size=1024):
        prefix.extend(chunk)
        if b"Residential downloader token not configured" in prefix:
            return True
        if len(prefix) >= 1024 or time.monotonic() >= deadline:
            break
    return False


def _open_download(
    params: dict,
    timeout: int,
    deadline: float,
    *,
    cancel_event: Optional[threading.Event] = None,
):
    import requests

    remaining = timeout
    attempt = 0
    busy_attempts = 0
    error_attempts = 0
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise ResidentialDownloadError("LOQ download cancelled")
        response = requests.get(
            f"{BASE_URL}/download", params=params, headers=_headers(), stream=True,
            timeout=(min(5, remaining), remaining), allow_redirects=False,
        )
        if response.status_code == 200:
            return response
        with response:
            status = response.status_code
            code = response.headers.get("X-RelatiV-Error")
            if status == 422 and code in YouTubeMediaUnavailable.codes:
                raise YouTubeMediaUnavailable(code)
            if status == 422 and code == "youtube_sign_in":
                raise YouTubeSignInRequired()
            if status == 422 and response.headers.get("X-RelatiV-Error") == "video_unavailable":
                raise VideoUnavailable()
            if status not in _TRANSIENT_STATUSES:
                raise ResidentialDownloadError(f"LOQ download failed: HTTP {status}", status_code=status)
            if status == 503 and _missing_server_token(response, deadline):
                raise ResidentialDownloadError("LOQ download failed: HTTP 503", status_code=503)
            if status == 429:
                busy_attempts += 1
                if busy_attempts >= _MAX_BUSY_ATTEMPTS:
                    raise ResidentialDownloadError("LOQ download failed: HTTP 429", status_code=429)
            else:
                error_attempts += 1
                if error_attempts >= _MAX_ATTEMPTS or (busy_attempts > 0 and error_attempts >= _MAX_ATTEMPTS - 1):
                    raise ResidentialDownloadError(f"LOQ download failed: HTTP {status}", status_code=status)
            retry_after = response.headers.get("Retry-After", "")
            delay = _retry_delay(retry_after, attempt)
            if status == 429 and not retry_after.strip():
                delay = min(10.0, delay)
            elif status != 429 and not retry_after.strip() and attempt >= _MAX_ATTEMPTS:
                delay = min(10.0, delay)
        if delay >= deadline - time.monotonic():
            raise ResidentialDownloadError(f"LOQ download failed: HTTP {status}", status_code=status)
        if cancel_event is not None and getattr(time.sleep, "__module__", "") == "time":
            if cancel_event.wait(delay):
                raise ResidentialDownloadError("LOQ download cancelled")
        else:
            time.sleep(delay)
        if cancel_event is not None and cancel_event.is_set():
            raise ResidentialDownloadError("LOQ download cancelled")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ResidentialDownloadError(f"LOQ download timed out ({timeout}s)")
        attempt += 1


def download_video(
    url: str,
    output_path: str,
    start: Optional[float] = None,
    end: Optional[float] = None,
    format_spec: Optional[str] = None,
    meta: Optional[dict] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    """Retry temporary LOQ statuses within one deadline and publish only complete media."""
    if not is_configured():
        raise RuntimeError("LOQ requires RESIDENTIAL_DOWNLOAD_URL and RESIDENTIAL_DOWNLOAD_TOKEN")

    import requests

    params = {"url": url}
    for name, value in (("start", start), ("end", end), ("format_spec", format_spec)):
        if value is not None:
            params[name] = str(value)
    audio_only = format_spec == AUDIO_FORMAT
    short_video_section = (
        not audio_only
        and start is not None
        and end is not None
        and 0 < (end - start) <= float(os.getenv("RESIDENTIAL_WINDOW_MAX_SECONDS", "600"))
    )
    if audio_only or short_video_section or (start is not None and end is not None and _window_fetch_enabled()):
        params["window"] = "1"
    if (start is not None and end is not None and format_spec != AUDIO_FORMAT
            and pipeline_role() == "premium" and os.getenv("LOQ_CPU_SEGMENTS") == "1"):
        params["cpu_segment"] = "1"
    timeout = download_timeout()
    deadline = time.monotonic() + timeout
    target = Path(output_path)
    try:
        from ..services.pipeline_metrics import timed, record_ms
        kind = "audio" if format_spec == AUDIO_FORMAT else "video"
        with timed(kind + "_bridge_wait"):
            stream = _open_download(params, timeout, deadline, cancel_event=cancel_event)
        with stream as response, timed(kind + "_bridge_transfer"):
            for stage in ("Prepare", "Source", "Slice"):
                value = response.headers.get(f"X-Relativ-{stage}-Ms", "")
                if isinstance(value, str) and value.isdecimal() and len(value) <= 8:
                    record_ms(f"{kind}_loq_{stage.lower()}", int(value))
            content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if content_type not in {"", "application/octet-stream"} and not content_type.startswith(("video/", "audio/")):
                raise RuntimeError("LOQ returned a non-media response")
            if meta is not None:
                raw = (response.headers.get("X-Relativ-Media-Start") or "").strip()
                try:
                    if raw:
                        meta["media_start"] = float(raw)
                except ValueError:
                    pass
                kind = (response.headers.get("X-Relativ-Source-Kind") or "").strip()
                if kind in {"window", "full"}:
                    meta["source_kind"] = kind
            with tempfile.TemporaryDirectory(dir=target.parent) as directory:
                partial = Path(directory) / "download.part"
                with partial.open("wb") as output:
                    for chunk in response.iter_content(chunk_size=256 * 1024):
                        if cancel_event is not None and cancel_event.is_set():
                            raise ResidentialDownloadError("LOQ download cancelled")
                        if time.monotonic() >= deadline:
                            raise RuntimeError(f"LOQ download timed out ({timeout}s)")
                        output.write(chunk)
                    size = output.tell()
                expected = response.headers.get("Content-Length")
                if not size or (expected and not response.headers.get("Content-Encoding") and str(size) != expected):
                    raise RuntimeError("LOQ returned empty or incomplete media")
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"LOQ download timed out ({timeout}s)")
                partial.replace(target)
        return output_path
    except requests.exceptions.Timeout as exc:
        raise RuntimeError(f"LOQ download timed out ({timeout}s)") from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("LOQ download unavailable or interrupted") from exc


def download_audio(
    url: str, output_path: Path, start: Optional[float] = None, end: Optional[float] = None,
    meta: Optional[dict] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    """Normalize LOQ media to a transcription WAV or a surgical M4A locally."""
    transcription = output_path.suffix == ".wav"
    encoding = ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"] if transcription else [
        "-c:a", "aac", "-b:a", "128k",
    ]
    with tempfile.TemporaryDirectory(dir=output_path.parent) as directory:
        source = Path(directory) / "source.mp4"
        converted = Path(directory) / output_path.name
        video_kwargs = {"cancel_event": cancel_event} if cancel_event is not None else {}
        if pipeline_role() == "premium" or (start is not None and end is not None):
            download_video(url, str(source), start=start, end=end, format_spec=AUDIO_FORMAT, meta=meta, **video_kwargs)
        else:
            download_video(url, str(source), **video_kwargs)
        if cancel_event is not None and cancel_event.is_set():
            raise ResidentialDownloadError("LOQ download cancelled")
        from ..services.pipeline_metrics import timed
        with timed("audio_normalize"):
            result = subprocess.run(
                [FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
                 "-i", str(source), "-map", "0:a:0", "-vn", *encoding, str(converted)],
                capture_output=True, timeout=300 if transcription else 30,
            )
        if result.returncode or not converted.is_file() or converted.stat().st_size <= 1024:
            raise RuntimeError("Could not extract audio from LOQ media")
        converted.replace(output_path)
    return str(output_path)
