"""Safe ytagent adapter for verified, high-quality YouTube source downloads.

ytagent contains public relay and free-proxy fallbacks. RelatiV deliberately
registers only its direct yt-dlp + BGutil methods. Premium traffic uses the residential bridge in ``pipeline.surgical``.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .config import CACHE_DIR, FFMPEG_PATH, FFPROBE_PATH, YT_PROXY


YTAGENT_BGUTIL_HOME = Path(
    os.getenv("YTAGENT_BGUTIL_HOME", str(CACHE_DIR / "bgutil-ytdlp-pot-provider"))
).expanduser()
os.environ.setdefault("YTAGENT_BGUTIL_HOME", str(YTAGENT_BGUTIL_HOME))
YTAGENT_ENABLED = os.getenv("YTAGENT_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
YTAGENT_SINGLE_ATTEMPT = os.getenv("YTAGENT_SINGLE_ATTEMPT", "0").strip().lower() in {"1", "true", "yes", "on"}
YTAGENT_TIMEOUT_SECONDS = int(os.getenv("YTAGENT_TIMEOUT_SECONDS", "240"))
YTAGENT_CAPTION_TIMEOUT = int(os.getenv("YTAGENT_CAPTION_TIMEOUT", "20"))
YTAGENT_MAX_HEIGHT = int(os.getenv("YTAGENT_MAX_HEIGHT", "2160"))
YTAGENT_MIN_HEIGHT = int(os.getenv("YTAGENT_MIN_HEIGHT", "720"))


def _video_format(max_height: int, min_height: int, *, window: bool = False) -> str:
    """Prefer native UHD, then QHD, before the established HD fallbacks.

    Use height ranges because YouTube also serves 3840x2158 and 2560x1438.
    Try every compatible container within a tier before dropping resolution.
    The renderer targets SDR and has no HDR tone mapper.
    """
    choices = []
    for lower, upper in ((1441, 2160), (1081, 1440), (721, 1080), (1, 720)):
        lo, hi = max(lower, min_height), min(upper, max_height)
        if lo > hi:
            continue
        bounds = f"[height>={lo}][height<={hi}][dynamic_range=?SDR]"
        video = f"bestvideo{bounds}"
        if not window:
            # Some multi-track videos only permit HLS audio.
            choices.append(f"{video}[ext=mp4]+bestaudio[protocol^=m3u8]")
        choices.extend((
            f"{video}[ext=mp4]+bestaudio[ext=m4a]",
            f"{video}+bestaudio",
            f"best{bounds}",
        ))
    if not choices:
        raise ValueError("No source resolution fits the configured height limits")
    return "/".join(choices)


_DEFAULT_FORMAT = _video_format(YTAGENT_MAX_HEIGHT, YTAGENT_MIN_HEIGHT)
YTAGENT_FORMAT = os.getenv("YTAGENT_FORMAT", "").strip() or _DEFAULT_FORMAT
_WINDOW_VIDEO_FORMAT = _video_format(YTAGENT_MAX_HEIGHT, YTAGENT_MIN_HEIGHT)


def _format_key(spec: str) -> str:
    return hashlib.sha256(spec.encode()).hexdigest()[:12]


# Changing quality policy must not silently reuse an older HD download.
SOURCE_PROFILE = _format_key(YTAGENT_FORMAT + "|" + _WINDOW_VIDEO_FORMAT)

# No community Cobalt, Piped, Invidious, free SOCKS5, GitHub Actions, audio-only,
# or low-resolution single-file salvage in the production video path.
SAFE_METHOD_NAMES = ("transcript_probe", "ytdlp_default", "ytdlp_jsless", "ytdlp_ios")

_SOURCE_DIR = CACHE_DIR / "ytagent_sources" / SOURCE_PROFILE
_STATE_DIR = CACHE_DIR / "ytagent_state"
_locks_guard = threading.Lock()
_source_locks: dict[str, threading.Lock] = {}


class YtAgentError(RuntimeError):
    pass


@contextmanager
def _source_lock(video_id: str):
    """Serialize a cold fetch across worker processes and both LOQ listeners."""
    with _locks_guard:
        lock = _source_locks.setdefault(video_id, threading.Lock())
    with lock:
        if os.name != "posix":
            yield
            return
        import fcntl
        locks = _SOURCE_DIR / ".locks"
        locks.mkdir(parents=True, exist_ok=True)
        with (locks / f"{video_id}.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield


# A CDN refusal or format miss does not prove the user needs to sign in.
_BLOCKED_MARKERS = ("sign in to confirm", "not a bot", "youtube said: sign in")


def _raise_source_failure(reasons: str) -> None:
    from .residential_downloader import VideoUnavailable, YouTubeMediaUnavailable, YouTubeSignInRequired

    text = reasons.lower()
    if _is_youtube_blocked(text):
        raise YouTubeSignInRequired()
    # The transcript probe can say "Video unavailable" for a playable video.
    # Prefer the actual media error over that generic probe result.
    if "http error 403" in text:
        raise YouTubeMediaUnavailable("youtube_media_forbidden")
    if "requested format is not available" in text:
        raise YouTubeMediaUnavailable("youtube_format_unavailable")
    if _is_video_unavailable(text):
        raise VideoUnavailable()


# Permanent removals must not surface as a sign-in challenge.
_UNAVAILABLE_MARKERS = (
    "video unavailable",
    "this video is not available",
    "private video",
    "removed by the uploader",
    "account associated with this video has been terminated",
)


def _is_video_unavailable(reasons: str) -> bool:
    text = (reasons or "").lower()
    return any(marker in text for marker in _UNAVAILABLE_MARKERS)


def _is_youtube_blocked(reasons: str) -> bool:
    text = (reasons or "").lower()
    return any(marker in text for marker in _BLOCKED_MARKERS)


def _probe_video(path: Path) -> dict:
    result = subprocess.run(
        [
            FFPROBE_PATH,
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=codec_type,width,height,codec_name",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise YtAgentError(f"ffprobe rejected ytagent output: {result.stderr[:180]}")
    try:
        streams = json.loads(result.stdout).get("streams", [])
    except (ValueError, TypeError) as exc:
        raise YtAgentError("ffprobe returned invalid JSON") from exc
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    # The selected-stream probe above is intentionally video-only. Probe audio
    # separately so a failed merge cannot pass verification as a silent clip.
    audio_result = subprocess.run(
        [FFPROBE_PATH, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        audio_streams = json.loads(audio_result.stdout).get("streams", []) if audio_result.returncode == 0 else []
    except (ValueError, TypeError):
        audio_streams = []
    width = int((video or {}).get("width", 0) or 0)
    height = int((video or {}).get("height", 0) or 0)
    if width <= 0 or height <= 0:
        raise YtAgentError("ytagent output has no playable video stream")
    if not audio_streams:
        raise YtAgentError("ytagent output has no audio stream; the video/audio merge did not complete")
    if height < YTAGENT_MIN_HEIGHT:
        raise YtAgentError(f"ytagent output is only {height}p; minimum accepted quality is {YTAGENT_MIN_HEIGHT}p")
    return {
        "width": width,
        "height": height,
        "codec": (video or {}).get("codec_name", "unknown"),
        "audio_codec": audio_streams[0].get("codec_name", "unknown"),
    }


def _cached_source(video_id: str, *, discard_invalid: bool = True) -> Optional[Path]:
    for candidate in sorted(_SOURCE_DIR.glob(f"{video_id}.*")):
        if candidate.suffix not in {".part", ".tmp"} and candidate.is_file() and candidate.stat().st_size >= 1_000_000:
            try:
                _probe_video(candidate)
                return candidate
            except Exception:
                if discard_invalid:
                    candidate.unlink(missing_ok=True)
    return None


def get_cached_source(url: str) -> Optional[Path]:
    """Return verified local media without initiating a download or changing the cache."""
    if not YTAGENT_ENABLED:
        return None
    from ytagent.utils.ids import to_video_id

    video_id = to_video_id(url)
    with _source_lock(video_id):
        return _cached_source(video_id, discard_invalid=False)


def download_high_quality_source(url: str, log: Optional[Callable[[str], None]] = None) -> dict:
    """Download one verified source file, cached by canonical YouTube ID."""
    if not YTAGENT_ENABLED:
        raise YtAgentError("ytagent is disabled")

    try:
        from ytagent.agents.truth import TruthAgent
        from ytagent.agents.verifier import Verifier
        from ytagent.bootstrap import ensure_bgutil_ready
        from ytagent.methods import METHOD_REGISTRY
        from ytagent.methods._ytdlp_base import BASE_OPTS
        from ytagent.methods.base import default_opts
        from ytagent.orchestrator import Orchestrator
        from ytagent.utils.ids import to_video_id
    except ImportError as exc:
        raise YtAgentError("ytagent-cli is not installed; run pip install -r backend/requirements.txt") from exc

    video_id = to_video_id(url)
    _SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    _STATE_DIR.mkdir(parents=True, exist_ok=True)

    with _source_lock(video_id):
        cached = _cached_source(video_id)
        if cached:
            meta = _probe_video(cached)
            return {"path": str(cached), "video_id": video_id, "method": "cache", **meta}

        safe_methods = {
            name: METHOD_REGISTRY[name]
            for name in SAFE_METHOD_NAMES
            if name in METHOD_REGISTRY
        }
        if not safe_methods:
            raise YtAgentError("ytagent has no approved direct download methods")

        if YTAGENT_SINGLE_ATTEMPT:
            primary = (
                "ytdlp_jsless"
                if "ytdlp_jsless" in safe_methods
                else ("ytdlp_default" if "ytdlp_default" in safe_methods else next(iter(safe_methods)))
            )
            safe_methods = {primary: safe_methods[primary]}

        bgutil_ready = ensure_bgutil_ready(auto_install=False, auto_start=True)
        if log and not bgutil_ready:
            log("ytagent: BGutil is not ready; direct methods may fall back to RelatiV's residential downloader")
        if log:
            log(f"ytagent: downloading verified source up to {YTAGENT_MAX_HEIGHT}p")
        # yt-agent 0.3 copies these defaults into each method. With ignoreerrors
        # enabled, a sign-in challenge becomes just "no output file produced".
        BASE_OPTS["ignoreerrors"] = False
        orchestrator = Orchestrator(
            truth=TruthAgent(state_dir=_STATE_DIR),
            verifier=Verifier(),
            methods=safe_methods,
        )
        result = orchestrator.download(
            url,
            _SOURCE_DIR,
            opts=default_opts(
                timeout=YTAGENT_TIMEOUT_SECONDS,
                format=YTAGENT_FORMAT,
                proxy=YT_PROXY or None,
            ),
        )
        if not result.ok or not result.final_path:
            reasons = "; ".join(
                f"{attempt.method}: {attempt.reason or attempt.verify_reason or 'failed'}"
                for attempt in result.attempts
                if not attempt.ok
            )
            _raise_source_failure(reasons)
            raise YtAgentError(f"ytagent could not produce a verified video: {reasons[-500:]}")

        source = Path(result.final_path)
        if source.suffix in {".part", ".tmp"}:
            raise YtAgentError("yt-agent returned an incomplete source")
        meta = _probe_video(source)
        if log:
            log(
                f"ytagent: verified {meta['width']}x{meta['height']} source "
                f"via {result.method_used}"
            )
        return {
            "path": str(source),
            "video_id": video_id,
            "method": result.method_used,
            **meta,
        }


_WINDOW_DIR = CACHE_DIR / "ytagent_windows"
_WINDOW_CACHE_SECONDS = int(os.getenv("YTAGENT_WINDOW_CACHE_SECONDS", "86400"))


def _media_duration(path: Path) -> float:
    result = subprocess.run(
        [FFPROBE_PATH, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, timeout=30,
    )
    try:
        return max(0.0, float(result.stdout.strip()))
    except (TypeError, ValueError):
        return 0.0


def _prune_window_cache() -> None:
    cutoff = time.time() - _WINDOW_CACHE_SECONDS
    try:
        for entry in _WINDOW_DIR.iterdir():
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
    except OSError:
        pass


def download_window_source(
    url: str,
    start: float,
    end: float,
    format_spec: Optional[str] = None,
    log: Optional[Callable[[str], None]] = None,
) -> dict:
    """Fetch only [start, end] from YouTube, never the full source.

    Uses yt-dlp's download_ranges with forced keyframes so t=0 of the returned
    file is the requested start. The full-source cache is intentionally not
    touched; a slice in ytagent_sources would poison every later job.
    """
    if not YTAGENT_ENABLED:
        raise YtAgentError("ytagent is disabled")
    start, end = float(start), float(end)
    if end <= start:
        raise YtAgentError("window end must be after start")

    try:
        from ytagent.methods._ytdlp_base import build_opts
        from ytagent.utils.ids import to_video_id
        import yt_dlp
    except ImportError as exc:
        raise YtAgentError("ytagent-cli is not installed") from exc

    video_id = to_video_id(url)
    audio_only = bool(format_spec and format_spec.startswith("bestaudio"))
    fmt = format_spec or _WINDOW_VIDEO_FORMAT
    key = f"{video_id}_{start:.3f}-{end:.3f}_{_format_key(fmt)}"
    out_dir = _WINDOW_DIR / key
    expected = max(1.0, end - start)

    _WINDOW_DIR.mkdir(parents=True, exist_ok=True)
    _prune_window_cache()

    def usable(path: Path) -> bool:
        if not path.is_file() or path.stat().st_size <= 1024:
            return False
        duration = _media_duration(path)
        return expected * 0.5 <= duration <= expected * 1.5 + 5

    if out_dir.is_dir():
        cached = next(
            (p for p in sorted(out_dir.glob(f"{video_id}.*"))
             if p.suffix not in {".part", ".tmp", ".ytdl", ".json", ".jpg", ".webp"}),
            None,
        )
        if cached and usable(cached):
            if audio_only:
                meta = {}
            else:
                try:
                    meta = _probe_video(cached)
                except Exception:
                    cached = None
                    meta = {}
            if cached:
                if log:
                    log(f"ytagent: reusing window {int(start)}-{int(end)}")
                return {"path": str(cached), "video_id": video_id, "method": "window-cache",
                        "media_start": start, "duration_s": _media_duration(cached), **meta}
            shutil.rmtree(out_dir, ignore_errors=True)

    opts = build_opts(
        format=fmt,
        player_client=["visionos", "android_vr"],
        proxy=YT_PROXY or None,
        outtmpl=str(out_dir / f"{video_id}.%(ext)s"),
        use_bgutil=True,
        extra={
            "download_ranges": lambda info, ydl: [{"start_time": start, "end_time": end}],
            "force_keyframes_at_cuts": True,
            "ignoreerrors": False,
            "noplaylist": True,
        },
    )
    _apply_cookie_opts(opts)

    if log:
        log(f"ytagent: fetching window {int(start)}-{int(end)} ({'audio' if audio_only else 'video'})")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
    except Exception as exc:
        shutil.rmtree(out_dir, ignore_errors=True)
        _raise_source_failure(str(exc))
        raise YtAgentError(f"window download failed: {str(exc)[-240:]}") from exc

    produced = next(
        (p for p in sorted(out_dir.glob(f"{video_id}.*"))
         if p.suffix not in {".part", ".tmp", ".ytdl", ".json", ".jpg", ".webp"}),
        None,
    )
    if not produced or not usable(produced):
        shutil.rmtree(out_dir, ignore_errors=True)
        raise YtAgentError("yt-dlp did not honor the requested window")
    meta = {} if audio_only else _probe_video(produced)
    return {"path": str(produced), "video_id": video_id, "method": "window",
            "media_start": start, "duration_s": _media_duration(produced), **meta}


def run_video_slice(command: list[str], *, timeout: int, text: bool = False):
    """Retry only a local AV1 decoder failure, within the original time budget."""
    started = time.monotonic()
    result = subprocess.run(command, capture_output=True, text=text, timeout=timeout)
    if result.returncode == 0:
        return result
    error = str(result.stderr or "").lower()
    remaining = timeout - (time.monotonic() - started)
    if "[av1 @" not in error or remaining < 1:
        return result
    # Some FFmpeg builds default to a hardware-only AV1 decoder on machines
    # without AV1 hardware. libaom is a software alternative on those builds.
    index = command.index("-i")
    retry = [*command[:index], "-c:v", "libaom-av1", *command[index:]]
    return subprocess.run(retry, capture_output=True, text=text, timeout=remaining)


def download_segment(
    url: str,
    destination: Path,
    start: float,
    end: float,
    log: Optional[Callable[[str], None]] = None,
) -> dict:
    """Slice an accurate padded segment from the cached verified source."""
    if end <= start:
        raise YtAgentError("segment end must be after start")
    source = download_high_quality_source(url, log=log)
    destination.parent.mkdir(parents=True, exist_ok=True)
    duration = end - start
    # Input-side `-ss` with `-c copy` snaps to a preceding keyframe (often 2-8s
    # earlier), shifting the clip timeline relative to Whisper word timestamps
    # and causing video to play ahead of caption highlights. Use hybrid seek
    # (coarse input seek + fine output seek) with fast re-encode so t=0.000
    # matches `start` to the frame.
    coarse = max(0.0, start - 5.0)
    fine = max(0.0, start - coarse)
    command = [
        FFMPEG_PATH,
        "-y",
        "-ss", f"{coarse:.3f}",
        "-i", source["path"],
        "-ss", f"{fine:.3f}",
        "-t", f"{duration:.3f}",
        "-map", "0:v:0",
        "-map", "0:a:0?",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-avoid_negative_ts", "make_zero",
        "-movflags", "+faststart",
        str(destination),
    ]
    result = run_video_slice(command, timeout=max(60, int(duration * 3)))
    if result.returncode != 0 or not destination.exists() or destination.stat().st_size <= 1024:
        destination.unlink(missing_ok=True)
        raise YtAgentError(
            "FFmpeg could not slice ytagent source: "
            + result.stderr.decode("utf-8", errors="replace")[-240:]
        )
    segment_meta = _probe_video(destination)
    return {**source, **segment_meta, "path": str(destination)}


def download_audio(url: str, destination: Path, start: float = 0,
                   end: Optional[float] = None, log: Optional[Callable] = None) -> None:
    """Encode an audio track from the same verified source used for video."""
    if start < 0 or (end is not None and end <= start):
        raise ValueError("Invalid audio range")
    source = download_high_quality_source(url, log=log)
    command = [FFMPEG_PATH, "-nostdin", "-y", "-loglevel", "error",
               "-ss", str(start), "-i", str(source["path"])]
    if end is not None:
        command.extend(["-t", str(end - start)])
    command.extend(["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "128k", str(destination)])
    try:
        subprocess.run(command, capture_output=True, timeout=900, check=True)
        if destination.stat().st_size <= 1024:
            raise YtAgentError("Empty audio segment")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def extract_captions(url: str, dest_dir: Path, task_id: str, log=None) -> dict:
    """Fetch caption text through yt-agent's HTTP client without invoking a CLI."""
    if not YTAGENT_ENABLED:
        raise YtAgentError("ytagent is disabled")
    from ytagent.utils.ids import to_video_id
    from ytagent.utils.net import make_session
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api.formatters import WebVTTFormatter

    video_id = to_video_id(url)
    with make_session(retries=1, backoff=1.0) as session:
        transcript = YouTubeTranscriptApi(http_client=session).fetch(video_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{task_id}_ytagent_subs.en.vtt"
    path.write_text(WebVTTFormatter().format_transcript(transcript), encoding="utf-8")
    return {"files": [path], "method": "transcript_api", "video_id": video_id}


def status() -> dict:
    try:
        import ytagent
        from ytagent.bootstrap import bgutil_status

        version = getattr(ytagent, "__version__", "unknown")
        installed = True
        bgutil = bgutil_status()
    except ImportError:
        version = None
        installed = False
        bgutil = {"ready": False}
    result = {
        "enabled": YTAGENT_ENABLED,
        "installed": installed,
        "version": version,
        "max_height": YTAGENT_MAX_HEIGHT,
        "min_height": YTAGENT_MIN_HEIGHT,
        "safe_methods": list(SAFE_METHOD_NAMES),
        "source_dir": str(_SOURCE_DIR),
        "bgutil_home": str(YTAGENT_BGUTIL_HOME),
        "bgutil": bgutil,
    }
    try:
        result["cookie_jar"] = cookie_jar_status()
    except Exception:
        pass
    return result


def _apply_cookie_opts(opts: dict) -> dict:
    """Give yt-dlp the residential cookie jar when one is configured."""
    import io
    cookies = os.getenv("COOKIES_PATH", "").strip()
    if cookies:
        try:
            contents = Path(cookies).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return opts
        if contents.strip():
            # yt-dlp saves cookies on close. Never rewrite the shared jar.
            opts["cookiefile"] = io.StringIO(contents)
            opts["no_cookies"] = False
            opts["nocheckcertificate"] = False
            # Authenticated web clients need EJS for YouTube's n challenge.
            # The Python API takes a runtime-to-config mapping, unlike the CLI.
            opts["js_runtimes"] = {"node": {}}
            # Android VR, iOS and visionOS reject authenticated sessions.
            # Let yt-dlp select its compatible clients for this method.
            opts.get("extractor_args", {}).get("youtube", {}).pop("player_client", None)
    return opts


def cookie_jar_status() -> dict:
    """Freshness of the residential cookie jar.

    An expired jar turns every YouTube download into a sign-in wall, so the
    age has to be visible instead of failing silently. ``stale`` is true when
    the jar is missing or older than COOKIE_STALE_DAYS (default 7).
    """
    cookies = os.getenv("COOKIES_PATH", "").strip()
    if not cookies or not os.path.exists(cookies):
        return {"configured": False, "age_days": None, "stale": True}
    try:
        age_days = max(0.0, (time.time() - os.path.getmtime(cookies)) / 86400.0)
    except OSError:
        return {"configured": True, "age_days": None, "stale": True}
    try:
        stale_days = float(os.getenv("COOKIE_STALE_DAYS", "7"))
    except ValueError:
        stale_days = 7.0
    return {
        "configured": True,
        "age_days": round(age_days, 2),
        "stale": age_days > stale_days,
    }


def _normalize_retry_delays(opts: dict) -> None:
    """yt-agent 0.3 passes CLI expressions to yt-dlp's numeric Python API."""
    delays = opts.get("retry_sleep_functions")
    if isinstance(delays, dict):
        opts["retry_sleep_functions"] = {
            kind: 1.0 if isinstance(delay, str) else delay for kind, delay in delays.items()
        }


def _install_ytagent_cookie_support() -> None:
    """Patch the bound default method, leaving the public JS-less and iOS methods intact."""
    try:
        from ytagent.methods import _ytdlp_base, ytdlp_default
    except ImportError:
        return
    # All approved methods copy these defaults, including modules imported earlier.
    _normalize_retry_delays(_ytdlp_base.BASE_OPTS)
    current = ytdlp_default.build_opts
    if getattr(current, "_relativ_cookies", False):
        return

    def build_opts(*args, **kwargs):
        return _apply_cookie_opts(current(*args, **kwargs))

    build_opts._relativ_cookies = True
    ytdlp_default.build_opts = build_opts


_install_ytagent_cookie_support()
