#!/usr/bin/env python3
"""Fetch small, tracked YouTube footage assets via Monid's free endpoints.

Monid's free tier (provider ``sft``, ``/free/youtube/*``) exposes **metadata,
transcripts, search and thumbnail URLs only**. It has no video-download or
frame-extraction endpoint. This script therefore does two things:

1. Calls free Monid endpoints (never a paid endpoint — the allow-list and the
   returned ``cost == 0`` check both refuse anything else) to download the
   video metadata, caption transcript and thumbnail image into ``--out``.
2. Optionally extracts frames or a short clip from a **caller-provided
   authorized source** (a file the creator already owns or has rights to) with
   local ``ffmpeg``. There is no way to make it pull arbitrary YouTube video
   bytes through Monid.

Every downloaded file is hashed (sha256), size-checked against ``--max-bytes``
and recorded in ``<out>/manifest.json`` with the endpoint, attribution, fetch
timestamp and the rights note:

    "YouTube content — user must confirm rights/ownership before use"

Assets default to ``rights_confirmed: false``. Nothing fetched here may be
used in a render until a human confirms rights (see
``backend/services/footage_library.py::usable_in_render``).

Stdlib only. Examples::

    python scripts/fetch_monid_footage.py --video jNQXAC9IVRw --out temp/monid_footage
    python scripts/fetch_monid_footage.py --query "ocean waves" --pick 1 --with-transcript
    python scripts/fetch_monid_footage.py --video <URL> --authorized-source owned.mp4 \
        --start 2 --end 5 --out temp/monid_footage
    python scripts/fetch_monid_footage.py --authorized-source owned.mp4 --start 1 --count 4 \
        --video <URL>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

DEFAULT_LICENSE_NOTE = "YouTube content — user must confirm rights/ownership before use"
MANIFEST_SCHEMA_VERSION = 1
DEFAULT_MAX_BYTES = 25 * 1024 * 1024  # 25 MiB
DEFAULT_OUT = "temp/monid_footage"

FREE_PROVIDER = "sft"
FREE_ENDPOINTS = frozenset(
    {
        "/free/youtube/video",
        "/free/youtube/search",
        "/free/youtube/transcript",
    }
)
THUMBNAIL_HOST_ALLOWLIST = frozenset({"i.ytimg.com", "img.youtube.com", "i9.ytimg.com"})
OEMBED_URL = "https://www.youtube.com/oembed"
PUBLIC_THUMBNAIL_TEMPLATE = "https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
REQUEST_TIMEOUT_SECONDS = 30
USER_AGENT = "RelatiVFootageFetcher/1.0 (+https://relativclips.com)"

_ASSET_KEYS = (
    "asset_id",
    "attribution",
    "endpoint",
    "extra",
    "fetched_at",
    "kind",
    "license_note",
    "local_path",
    "provider",
    "rights_confirmed",
    "rights_confirmed_at",
    "rights_confirmed_by",
    "sha256",
    "size_bytes",
    "source_url",
    "source_video",
    "t0",
    "t1",
    "title",
)


class FetchError(RuntimeError):
    """User-facing failure; printed to stderr with a non-zero exit code."""


def _ssl_contexts() -> list[ssl.SSLContext]:
    """Verified TLS contexts; falls back to the OS CA bundle on bare Pythons."""
    contexts = [ssl.create_default_context()]
    candidates = [
        os.environ.get("SSL_CERT_FILE"),
        "/etc/ssl/cert.pem",
        "/etc/ssl/certs/ca-certificates.crt",
        "/usr/local/etc/openssl/cert.pem",
    ]
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        if not Path(candidate).is_file():
            continue
        try:
            contexts.append(ssl.create_default_context(cafile=candidate))
        except (OSError, ssl.SSLError):
            continue
    return contexts


def _urlopen(request: urllib.request.Request, *, timeout: float = REQUEST_TIMEOUT_SECONDS):
    """``urlopen`` that retries with the OS CA bundle on certificate errors."""
    last_error: Exception | None = None
    for context in _ssl_contexts():
        try:
            return urllib.request.urlopen(request, timeout=timeout, context=context)
        except urllib.error.URLError as exc:
            last_error = exc
            if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                continue
            raise
    assert last_error is not None
    raise last_error


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _dump_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump_json(data), encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_video_id(value: str) -> str | None:
    value = (value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value
    match = re.search(
        r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})",
        value,
    )
    return match.group(1) if match else None


def _resolve_video_arg(value: str) -> tuple[str, str]:
    """Return ``(video_id, canonical_watch_url)`` or raise FetchError."""
    video_id = _extract_video_id(value)
    if not video_id:
        raise FetchError(
            f"could not extract an 11-character YouTube video id from --video {value!r}"
        )
    return video_id, f"https://www.youtube.com/watch?v={video_id}"


def _run_monid_free(
    monid_bin: str,
    endpoint: str,
    body: Mapping[str, Any],
    timeout: int,
) -> dict[str, Any]:
    """Run one allow-listed, zero-cost Monid endpoint; refuse anything else."""
    if endpoint not in FREE_ENDPOINTS:
        raise FetchError(f"refusing non-allow-listed Monid endpoint: {endpoint}")
    command = [
        monid_bin,
        "run",
        "-p",
        FREE_PROVIDER,
        "-e",
        endpoint,
        "-i",
        json.dumps(body, separators=(",", ":")),
        "-w",
        str(max(5, int(timeout))),
        "-j",
    ]
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=max(10, int(timeout)) + 20,
            env=env,
            check=False,
        )
    except FileNotFoundError as exc:
        raise FetchError(
            f"Monid CLI not found ({monid_bin!r}). Install it or pass --monid-bin."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise FetchError(f"monid run timed out after {timeout}s ({endpoint})") from exc

    stdout = (completed.stdout or "").strip()
    if not stdout:
        detail = (completed.stderr or "").strip()[:500] or f"exit code {completed.returncode}"
        raise FetchError(f"monid run returned no JSON for {endpoint}: {detail}")
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise FetchError(
            f"monid run returned non-JSON for {endpoint} (exit {completed.returncode}): "
            f"{stdout[:300]}"
        ) from exc
    if not isinstance(payload, dict):
        raise FetchError(f"unexpected monid response for {endpoint}: not an object")

    # Defence in depth: verify the provider echoed back and cost is truly $0.
    provider = str(payload.get("provider") or "")
    if provider and provider != FREE_PROVIDER:
        raise FetchError(f"refusing monid response from non-free provider {provider!r}")
    cost = payload.get("cost")
    price = payload.get("price")
    for label, field in (("cost", cost), ("price", price)):
        if isinstance(field, dict):
            amount = field.get("amount") if "amount" in field else field
            if isinstance(amount, dict):
                raw = amount.get("value")
                if raw not in (None, 0, 0.0):
                    raise FetchError(
                        f"refusing Monid call {endpoint}: {label} was {raw} (not $0)"
                    )
    status = str(payload.get("status") or "").upper()
    if status != "COMPLETED" or not isinstance(payload.get("output"), dict):
        outcome = payload.get("outcome") or payload.get("error") or "unknown"
        raise FetchError(
            f"Monid free endpoint {endpoint} did not complete "
            f"(status={status or 'unknown'}, outcome={outcome}, exit={completed.returncode})"
        )
    return payload


def _download_file(
    url: str,
    destination_dir: Path,
    stem: str,
    *,
    max_bytes: int,
    allowed_hosts: frozenset[str] | None = None,
    expect_content_type_prefix: str | None = None,
) -> dict[str, Any]:
    """Stream a URL to ``destination_dir/<stem>.<ext>`` with host/size/type checks."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise FetchError(f"refusing non-https download URL: {url!r}")
    host = (parsed.hostname or "").lower()
    if not host:
        raise FetchError(f"download URL has no host: {url!r}")
    if allowed_hosts is not None and host not in allowed_hosts:
        raise FetchError(
            f"refusing download from host {host!r}; allowed: {sorted(allowed_hosts)}"
        )
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    destination_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{stem}.", dir=str(destination_dir))
    total = 0
    final_url = url
    content_type = ""
    try:
        with os.fdopen(fd, "wb") as out_handle:
            with _urlopen(request) as response:
                final_url = response.geturl() or url
                final_host = (urllib.parse.urlparse(final_url).hostname or "").lower()
                if allowed_hosts is not None and final_host not in allowed_hosts:
                    raise FetchError(
                        f"redirected to disallowed host {final_host!r} for {url!r}"
                    )
                content_type = str(response.headers.get("Content-Type") or "").lower()
                if expect_content_type_prefix:
                    if not content_type.startswith(expect_content_type_prefix):
                        raise FetchError(
                            f"unexpected Content-Type {content_type!r} from {final_url}; "
                            f"expected {expect_content_type_prefix}*"
                        )
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError(
                            f"download from {url} exceeds --max-bytes ({max_bytes} bytes)"
                        )
                    out_handle.write(chunk)
        if total == 0:
            raise FetchError(f"download from {url} was empty")
        destination = destination_dir / f"{stem}{_extension_for(content_type, final_url)}"
        os.replace(tmp_name, destination)
    except FetchError:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError) as exc:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise FetchError(f"download failed for {url}: {exc}") from exc
    return {
        "path": destination,
        "size_bytes": total,
        "sha256": _sha256(destination),
        "url": final_url,
    }


def _fetch_oembed(video_url: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"url": video_url, "format": "json"})
    request = urllib.request.Request(
        f"{OEMBED_URL}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with _urlopen(request) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError, json.JSONDecodeError) as exc:
        raise FetchError(f"YouTube oEmbed fallback failed: {exc}") from exc
    if not isinstance(payload, dict):
        raise FetchError("YouTube oEmbed fallback returned a non-object payload")
    return payload


def _extension_for(content_type: str, url: str) -> str:
    lowered = (content_type or "").lower()
    if "webp" in lowered or url.lower().split("?")[0].endswith(".webp"):
        return ".webp"
    if "png" in lowered or url.lower().split("?")[0].endswith(".png"):
        return ".png"
    return ".jpg"


class ManifestStore:
    """Small standalone manifest writer matching footage_library's schema."""

    def __init__(self, out_dir: Path, root: Path) -> None:
        self.out_dir = out_dir
        self.root = root
        self.path = out_dir / "manifest.json"
        self.assets: list[dict[str, Any]] = []
        if self.path.is_file():
            try:
                existing = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise FetchError(f"existing manifest is not valid JSON: {self.path}: {exc}") from exc
            raw_assets = existing.get("assets") if isinstance(existing, dict) else None
            if isinstance(raw_assets, list):
                self.assets = [item for item in raw_assets if isinstance(item, dict)]

    def local_path(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(self.root).as_posix()
        except ValueError:
            return str(resolved)

    def register(
        self,
        *,
        local_path: Path,
        source_url: str,
        source_video: str,
        provider: str,
        endpoint: str,
        kind: str,
        attribution: str,
        title: str = "",
        t0: float | None = None,
        t1: float | None = None,
        sha256: str = "",
        size_bytes: int | None = None,
        fetched_at: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = fetched_at or _utc_now()
        asset_id = _asset_id(source_url, kind, t0, t1)
        if not sha256:
            sha256 = _sha256(local_path)
        if size_bytes is None:
            size_bytes = local_path.stat().st_size
        asset = {key: None for key in _ASSET_KEYS}
        asset.update(
            {
                "asset_id": asset_id,
                "attribution": attribution,
                "endpoint": endpoint,
                "extra": dict(extra) if isinstance(extra, Mapping) else extra,
                "fetched_at": now,
                "kind": kind,
                "license_note": DEFAULT_LICENSE_NOTE,
                "local_path": self.local_path(local_path),
                "provider": provider,
                "rights_confirmed": False,
                "rights_confirmed_at": None,
                "rights_confirmed_by": "",
                "sha256": sha256,
                "size_bytes": int(size_bytes),
                "source_url": source_url,
                "source_video": source_video,
                "t0": None if t0 is None else float(t0),
                "t1": None if t1 is None else float(t1),
                "title": title,
            }
        )
        self.assets = [item for item in self.assets if item.get("asset_id") != asset_id]
        self.assets.append(asset)
        self.save(now)
        return asset

    def save(self, updated_at: str | None = None) -> None:
        payload = {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "generated_at": updated_at or _utc_now(),
            "license_note": DEFAULT_LICENSE_NOTE,
            "rights_confirmed": False,
            "assets": sorted(
                self.assets,
                key=lambda item: (str(item.get("asset_id") or ""), str(item.get("local_path") or "")),
            ),
        }
        self.out_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".manifest.", dir=str(self.out_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(_dump_json(payload))
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def _asset_id(source_url: str, kind: str, t0: float | None, t1: float | None) -> str:
    def _fmt(value: float | None) -> str:
        return "" if value is None else f"{float(value):.3f}"

    payload = "|".join([source_url.strip(), kind.strip().lower(), _fmt(t0), _fmt(t1)])
    return "ft_" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _format_ts(seconds: float) -> str:
    return f"{seconds:08.3f}".replace(".", "_")


def _ffprobe_duration(source: Path, ffprobe: str) -> float:
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(source),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        duration = float((completed.stdout or "").strip().splitlines()[0])
    except (ValueError, IndexError) as exc:
        raise FetchError(f"ffprobe could not read duration of {source}") from exc
    if duration <= 0:
        raise FetchError(f"source has non-positive duration: {source}")
    return duration


def _check_size(path: Path, max_bytes: int) -> int:
    size = path.stat().st_size
    if size <= 0:
        raise FetchError(f"ffmpeg produced an empty file: {path}")
    if size > max_bytes:
        path.unlink(missing_ok=True)
        raise FetchError(f"generated {path.name} exceeds --max-bytes ({max_bytes} bytes)")
    return size


def _extract_frames(
    source: Path,
    *,
    out_dir: Path,
    stem: str,
    start: float,
    end: float | None,
    count: int,
    max_bytes: int,
) -> list[tuple[Path, float]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise FetchError("ffmpeg is required for --count frame extraction but was not found")
    if end is None:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            raise FetchError("ffprobe is required to determine source duration for --count")
        end = _ffprobe_duration(source, ffprobe)
    if end <= start:
        raise FetchError(f"--end ({end}) must be greater than --start ({start})")
    if count == 1:
        timestamps = [start]
    else:
        span = end - start
        timestamps = [start + (index + 0.5) * span / count for index in range(count)]
    frames: list[tuple[Path, float]] = []
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for index, timestamp in enumerate(timestamps, start=1):
        destination = frames_dir / f"{stem}_frame_{index:03d}_{_format_ts(timestamp)}s.jpg"
        completed = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{timestamp:.3f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                "-y",
                str(destination),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0 or not destination.is_file():
            detail = (completed.stderr or "").strip()[:500] or "unknown ffmpeg error"
            raise FetchError(f"ffmpeg frame extraction failed at {timestamp:.3f}s: {detail}")
        _check_size(destination, max_bytes)
        frames.append((destination, timestamp))
    return frames


def _extract_clip(
    source: Path,
    *,
    out_dir: Path,
    stem: str,
    start: float,
    end: float,
    max_bytes: int,
) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise FetchError("ffmpeg is required for clip extraction but was not found")
    duration = end - start
    if duration <= 0:
        raise FetchError(f"--end ({end}) must be greater than --start ({start})")
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    destination = clips_dir / f"{stem}_{_format_ts(start)}-{_format_ts(end)}.mp4"
    completed = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(source),
            "-t",
            f"{duration:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            "-y",
            str(destination),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 or not destination.is_file():
        detail = (completed.stderr or "").strip()[:500] or "unknown ffmpeg error"
        raise FetchError(f"ffmpeg clip extraction failed: {detail}")
    _check_size(destination, max_bytes)
    return destination


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fetch_monid_footage.py",
        description=(
            "Fetch YouTube metadata/transcript/thumbnail via Monid free endpoints ($0) "
            "and optionally extract frames/clips from a caller-provided authorized source."
        ),
        epilog=(
            "Note: Monid's free tier has no video-download or frame endpoint. Clip/frame "
            "extraction only works with --authorized-source PATH (footage you own or are "
            "licensed to use). Fetched assets are recorded rights_confirmed=false until a "
            "human confirms rights."
        ),
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--video", help="YouTube watch/shorts/youtu.be URL or 11-char video id")
    source.add_argument("--query", help="Search YouTube via free /free/youtube/search")
    parser.add_argument(
        "--pick",
        type=int,
        default=1,
        help="1-based search hit to use when --query is given without --video (default: 1)",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"Output directory for media and manifest.json (default: {DEFAULT_OUT})",
    )
    parser.add_argument("--start", type=float, default=None, help="Clip/frame start time in seconds")
    parser.add_argument("--end", type=float, default=None, help="Clip end time (or frame window end) in seconds")
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help="Extract N evenly spaced JPEG frames from --authorized-source (requires ffmpeg)",
    )
    parser.add_argument(
        "--authorized-source",
        default=None,
        help="Path to a video file you own or are licensed to use, for clip/frame extraction",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_BYTES,
        help=f"Maximum size per downloaded/generated file (default: {DEFAULT_MAX_BYTES})",
    )
    parser.add_argument(
        "--with-transcript",
        action="store_true",
        help="Also fetch captions via free /free/youtube/transcript and save transcript.json",
    )
    parser.add_argument("--language", default=None, help="Two-letter caption language for transcript")
    parser.add_argument(
        "--public-fallback",
        action="store_true",
        help=(
            "If Monid free metadata fails, fall back to YouTube public oEmbed and "
            "i.ytimg.com thumbnail URLs (still $0; opt-in)"
        ),
    )
    parser.add_argument(
        "--monid-bin",
        default=os.environ.get("MONID_BIN", "monid"),
        help="Path to the monid CLI binary (default: $MONID_BIN or 'monid')",
    )
    parser.add_argument("--timeout", type=int, default=90, help="Monid call timeout in seconds")
    return parser


def _validate_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.start is not None and args.start < 0:
        parser.error("--start must be >= 0")
    if args.end is not None and args.end <= 0:
        parser.error("--end must be > 0")
    if args.start is not None and args.end is not None and args.end <= args.start:
        parser.error("--end must be greater than --start")
    if args.count is not None and args.count < 1:
        parser.error("--count must be >= 1")
    if args.max_bytes < 1024:
        parser.error("--max-bytes must be at least 1024")
    if args.pick < 1:
        parser.error("--pick must be >= 1")
    if args.timeout < 1:
        parser.error("--timeout must be >= 1")
    if not (args.video or args.query or args.authorized_source):
        parser.error("one of --video, --query or --authorized-source is required")
    if args.language and not re.fullmatch(r"[A-Za-z]{2}", args.language):
        parser.error("--language must be a two-letter code such as en")


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    _validate_args(args, parser)

    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = Path.cwd() / out_dir
    out_dir = out_dir.resolve()
    root = repo_root()
    out_dir.mkdir(parents=True, exist_ok=True)
    store = ManifestStore(out_dir, root)

    extraction_requested = bool(
        args.count is not None or args.start is not None or args.end is not None
    )
    try:
        if extraction_requested and not args.authorized_source:
            raise FetchError(
                "Monid's free tier has no YouTube video-download or frame-extraction endpoint. "
                "Frames/clips can only be extracted from a caller-provided authorized file: pass "
                "--authorized-source PATH (footage you own or are licensed to use). Metadata, "
                "transcripts and thumbnails work without it via --video/--query."
            )
        if args.authorized_source and not extraction_requested:
            raise FetchError(
                "--authorized-source requires --start/--end (clip) or --count (frames)"
            )
        if args.count is not None and args.count > 240:
            raise FetchError("--count is capped at 240 frames per invocation")
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    video_id: str | None = None
    source_url = ""
    source_video = ""
    title = ""
    attribution = ""
    endpoint_used = ""
    thumbnail_url = ""
    search_hit: dict[str, Any] | None = None

    try:
        # ---- 1. Search (optional, free) ------------------------------------
        if args.query:
            payload = _run_monid_free(
                args.monid_bin,
                "/free/youtube/search",
                {"query": args.query, "limit": min(10, max(args.pick, 1))},
                args.timeout,
            )
            output = payload["output"]
            fetched_at = _utc_now()
            search_doc = {
                "source": "monid",
                "provider": FREE_PROVIDER,
                "endpoint": "/free/youtube/search",
                "run_id": payload.get("runId"),
                "cost_usd": 0,
                "fetched_at": fetched_at,
                "output": output,
            }
            search_path = out_dir / "search.json"
            _write_json(search_path, search_doc)
            store.register(
                local_path=search_path,
                source_url=f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(args.query)}",
                source_video="",
                provider=FREE_PROVIDER,
                endpoint="/free/youtube/search",
                kind="search_results",
                attribution=f"YouTube search results for {args.query!r} (via Monid sft)",
                title=args.query,
                fetched_at=fetched_at,
                extra={"query": args.query, "run_id": payload.get("runId")},
            )
            videos = output.get("videos") or []
            if not isinstance(videos, list) or not videos:
                raise FetchError(f"Monid search returned no videos for query {args.query!r}")
            if args.pick > len(videos):
                raise FetchError(
                    f"--pick {args.pick} is out of range; search returned {len(videos)} video(s)"
                )
            search_hit = videos[args.pick - 1]
            if not isinstance(search_hit, dict):
                raise FetchError("Monid search hit was not an object")

        # ---- 2. Resolve video identity -------------------------------------
        raw_video = args.video
        if not raw_video and search_hit is not None:
            hit_id = str(search_hit.get("id") or "").strip()
            hit_url = str(search_hit.get("url") or "").strip()
            raw_video = hit_url or hit_id
        if raw_video:
            video_id, source_url = _resolve_video_arg(raw_video)
            source_video = source_url
            if search_hit is not None:
                title = str(search_hit.get("title") or "")
                channel = search_hit.get("channel") or {}
                channel_name = str(channel.get("name") or "") if isinstance(channel, dict) else ""
                attribution = f"YouTube — {channel_name or 'unknown channel'} — {title}".rstrip(" —")
                thumbnail_url = str(search_hit.get("thumbnailUrl") or "")
        elif args.authorized_source:
            resolved_source = Path(args.authorized_source).expanduser().resolve()
            source_url = f"file://{resolved_source}"
            source_video = source_url
            title = resolved_source.name
            attribution = f"Caller-provided authorized source: {resolved_source.name}"

        # ---- 3. Metadata + thumbnail via free Monid (with fallback) --------
        if video_id:
            metadata_fetched = False
            monid_error: Exception | None = None
            try:
                payload = _run_monid_free(
                    args.monid_bin,
                    "/free/youtube/video",
                    {"video": video_id},
                    args.timeout,
                )
                output = payload["output"]
                fetched_at = _utc_now()
                metadata = {
                    "source": "monid",
                    "provider": FREE_PROVIDER,
                    "endpoint": "/free/youtube/video",
                    "run_id": payload.get("runId"),
                    "cost_usd": 0,
                    "fetched_at": fetched_at,
                    "output": output,
                }
                metadata_path = out_dir / "metadata.json"
                _write_json(metadata_path, metadata)
                title = str(output.get("title") or title)
                channel = output.get("channel") or {}
                channel_name = str(channel.get("name") or "") if isinstance(channel, dict) else ""
                attribution = f"YouTube — {channel_name or 'unknown channel'} — {title}".rstrip(" —")
                thumbnail_url = str(output.get("thumbnailUrl") or thumbnail_url)
                store.register(
                    local_path=metadata_path,
                    source_url=source_url,
                    source_video=source_video,
                    provider=FREE_PROVIDER,
                    endpoint="/free/youtube/video",
                    kind="metadata",
                    attribution=attribution,
                    title=title,
                    fetched_at=fetched_at,
                    extra={
                        "video_id": video_id,
                        "channel": channel_name,
                        "duration_s": output.get("durationSeconds"),
                        "run_id": payload.get("runId"),
                    },
                )
                metadata_fetched = True
                endpoint_used = "/free/youtube/video"
            except FetchError as exc:
                monid_error = exc
                if not args.public_fallback:
                    raise FetchError(
                        f"{exc}. If you accept YouTube's public oEmbed/thumbnail endpoints "
                        f"instead, rerun with --public-fallback."
                    ) from exc
            if not metadata_fetched:
                # Opt-in public oEmbed + i.ytimg.com thumbnail fallback ($0, no key).
                try:
                    oembed = _fetch_oembed(source_url)
                except FetchError:
                    raise FetchError(str(monid_error)) from monid_error
                fetched_at = _utc_now()
                title = str(oembed.get("title") or title)
                author = str(oembed.get("author_name") or "")
                attribution = f"YouTube — {author or 'unknown author'} — {title}".rstrip(" —")
                thumbnail_url = str(
                    oembed.get("thumbnail_url") or PUBLIC_THUMBNAIL_TEMPLATE.format(video_id=video_id)
                )
                metadata = {
                    "source": "youtube_oembed",
                    "provider": "youtube_public",
                    "endpoint": "oembed",
                    "cost_usd": 0,
                    "fetched_at": fetched_at,
                    "output": oembed,
                }
                metadata_path = out_dir / "metadata.json"
                _write_json(metadata_path, metadata)
                store.register(
                    local_path=metadata_path,
                    source_url=source_url,
                    source_video=source_video,
                    provider="youtube_public",
                    endpoint="oembed",
                    kind="metadata",
                    attribution=attribution,
                    title=title,
                    fetched_at=fetched_at,
                    extra={"video_id": video_id, "channel": author, "fallback_reason": str(monid_error)},
                )

            # Thumbnail: only the URL returned by the free call (or opt-in fallback).
            if not thumbnail_url and args.public_fallback:
                thumbnail_url = PUBLIC_THUMBNAIL_TEMPLATE.format(video_id=video_id)
            if thumbnail_url:
                parsed_thumb = urllib.parse.urlparse(thumbnail_url)
                if (parsed_thumb.hostname or "").lower() not in THUMBNAIL_HOST_ALLOWLIST:
                    print(
                        f"warning: skipping thumbnail from non-allow-listed host {parsed_thumb.hostname!r}",
                        file=sys.stderr,
                    )
                else:
                    thumbnail_fetched_at = _utc_now()
                    download = _download_file(
                        thumbnail_url,
                        out_dir / "thumbnails",
                        video_id,
                        max_bytes=args.max_bytes,
                        allowed_hosts=THUMBNAIL_HOST_ALLOWLIST,
                        expect_content_type_prefix="image/",
                    )
                    thumbnail_path = download["path"]
                    store.register(
                        local_path=thumbnail_path,
                        source_url=source_url,
                        source_video=source_video,
                        provider=FREE_PROVIDER if endpoint_used else "youtube_public",
                        endpoint=endpoint_used or "oembed",
                        kind="thumbnail",
                        attribution=attribution,
                        title=title,
                        sha256=download["sha256"],
                        size_bytes=download["size_bytes"],
                        fetched_at=thumbnail_fetched_at,
                        extra={"video_id": video_id, "thumbnail_url": thumbnail_url},
                    )
            else:
                print(
                    "warning: no thumbnailUrl returned; no thumbnail downloaded",
                    file=sys.stderr,
                )

            # ---- 4. Transcript (optional, free) ----------------------------
            if args.with_transcript:
                body: dict[str, Any] = {"video": video_id}
                if args.language:
                    body["language"] = args.language
                payload = _run_monid_free(
                    args.monid_bin,
                    "/free/youtube/transcript",
                    body,
                    args.timeout,
                )
                fetched_at = _utc_now()
                transcript_doc = {
                    "source": "monid",
                    "provider": FREE_PROVIDER,
                    "endpoint": "/free/youtube/transcript",
                    "run_id": payload.get("runId"),
                    "cost_usd": 0,
                    "fetched_at": fetched_at,
                    "output": payload["output"],
                }
                transcript_path = out_dir / "transcript.json"
                _write_json(transcript_path, transcript_doc)
                store.register(
                    local_path=transcript_path,
                    source_url=source_url,
                    source_video=source_video,
                    provider=FREE_PROVIDER,
                    endpoint="/free/youtube/transcript",
                    kind="transcript",
                    attribution=attribution,
                    title=title,
                    fetched_at=fetched_at,
                    extra={
                        "video_id": video_id,
                        "language": payload["output"].get("language"),
                        "run_id": payload.get("runId"),
                    },
                )

        # ---- 5. Frames / clip from caller-provided authorized source -------
        if extraction_requested:
            resolved_source = Path(args.authorized_source).expanduser().resolve()
            if not resolved_source.is_file():
                raise FetchError(f"--authorized-source is not a readable file: {resolved_source}")
            if not video_id and not source_url:
                source_url = f"file://{resolved_source}"
            stem = (video_id or resolved_source.stem).replace(" ", "_")
            start = float(args.start) if args.start is not None else 0.0
            if args.count is not None:
                frame_times_end = float(args.end) if args.end is not None else None
                frames = _extract_frames(
                    resolved_source,
                    out_dir=out_dir,
                    stem=stem,
                    start=start,
                    end=frame_times_end,
                    count=args.count,
                    max_bytes=args.max_bytes,
                )
                for frame_path, timestamp in frames:
                    store.register(
                        local_path=frame_path,
                        source_url=source_url,
                        source_video=source_video or source_url,
                        provider="local_authorized",
                        endpoint="local_authorized:ffmpeg_frame",
                        kind="frame",
                        attribution=attribution or f"Authorized source: {resolved_source.name}",
                        title=title or resolved_source.name,
                        t0=round(timestamp, 3),
                        t1=round(timestamp, 3),
                        extra={"authorized_source": str(resolved_source)},
                    )
            else:
                if args.end is None:
                    raise FetchError("--end is required for clip extraction (--start/--end)")
                clip_path = _extract_clip(
                    resolved_source,
                    out_dir=out_dir,
                    stem=stem,
                    start=start,
                    end=float(args.end),
                    max_bytes=args.max_bytes,
                )
                store.register(
                    local_path=clip_path,
                    source_url=source_url,
                    source_video=source_video or source_url,
                    provider="local_authorized",
                    endpoint="local_authorized:ffmpeg_clip",
                    kind="clip",
                    attribution=attribution or f"Authorized source: {resolved_source.name}",
                    title=title or resolved_source.name,
                    t0=round(start, 3),
                    t1=round(float(args.end), 3),
                    extra={"authorized_source": str(resolved_source)},
                )
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = {
        "out_dir": str(out_dir),
        "manifest": str(store.path),
        "assets": [
            {
                "asset_id": item.get("asset_id"),
                "kind": item.get("kind"),
                "local_path": item.get("local_path"),
                "rights_confirmed": False,
                "license_note": item.get("license_note"),
            }
            for item in sorted(store.assets, key=lambda row: (str(row.get("asset_id")), str(row.get("local_path"))))
        ],
        "license_note": DEFAULT_LICENSE_NOTE,
    }
    print(_dump_json(summary), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
