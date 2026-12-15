"""
Transcription provider abstraction.

Two providers:
  1. LocalWhisperProvider  — runs faster-whisper on the local GPU (RTX 5050)
  2. RunPodWhisperProvider — POSTs to a RunPod serverless Whisper endpoint

Worker roles pin free to local and premium to RunPod. Only legacy processes
may use host-aware fallback (TRANSCRIPTION_PROVIDER):
  - "runpod"  → force RunPod (requires RUNPOD_API_KEY + RUNPOD_WHISPER_ENDPOINT_ID)
  - "local"   → force local faster-whisper
  - "auto"    → GPU host: local first, RunPod fallback
                no-GPU host (production): RunPod primary, local CPU last resort

Usage:
    from backend.services.transcription import transcribe
    segments = transcribe("/path/to/segment.m4a", task_id="t1")
"""
import base64
import hashlib
import json
import logging
import math
import os
import re
import stat
import subprocess
import tempfile
import time
import uuid
import wave
from abc import ABC, abstractmethod
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Callable, Iterator, Optional
from urllib.parse import urlsplit

import httpx

from ..pipeline import transcription as local_transcription
from ..utils import config
from . import clip_storage
from .entitlements import MAX_MAX_SOURCE_SECONDS
from .pipeline_metrics import record_ms

log = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[str], None]]
LocalTranscriber = Callable[[str, str, ProgressCallback], dict]

_CACHE_BYTES = 4 * 1024 * 1024
_CACHE_ENTRIES = 64
_CACHE_TTL = 24 * 3600
_checkpoint = None


def _fingerprint(audio: Path, settings: dict) -> str:
    with audio.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256")
    digest.update(json.dumps(settings, sort_keys=True).encode())
    return digest.hexdigest()


def _cache_path(fingerprint: str) -> Path:
    root = config.CACHE_DIR / "premium-youtube-v1"
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError("Unsafe transcript cache directory")
    return root / (fingerprint + ".json")


def _read_cache(path: Path) -> dict | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or info.st_size > _CACHE_BYTES
            or not 0 <= time.time() - info.st_mtime < _CACHE_TTL):
        return None
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW)) as stream:
        data = stream.read(_CACHE_BYTES + 1)
    if len(data) > _CACHE_BYTES:
        return None
    entry = json.loads(data)
    if not isinstance(entry, dict) or entry.get("key") != path.stem:
        return None
    return entry["output"]


def _write_cache(path: Path, transcript: dict) -> None:
    output = {key: transcript[key] for key in ("language", "segments")}
    data = json.dumps({"key": path.stem, "output": output}, allow_nan=False).encode()
    if len(data) > _CACHE_BYTES:
        return
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    now = time.time()
    entries = []
    for candidate in path.parent.glob("*.json"):
        if not re.fullmatch(r"[0-9a-f]{64}\.json", candidate.name):
            continue
        try:
            modified = candidate.lstat().st_mtime
        except FileNotFoundError:
            continue
        if 0 <= now - modified < _CACHE_TTL:
            entries.append((modified, candidate))
        else:
            candidate.unlink(missing_ok=True)
    for _, old in sorted(entries, reverse=True)[_CACHE_ENTRIES:]:
        old.unlink(missing_ok=True)


def _record_runpod_times(body: dict) -> None:
    for field, metric in (("delayTime", "runpod_queue"), ("executionTime", "runpod_execution")):
        value = body.get(field)
        if type(value) in (int, float) and 0 <= value <= 2**53:
            record_ms(metric, value)


# --- ABC ---

class TranscriptionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        task_id: str,
        progress: ProgressCallback = None,
    ) -> dict: ...


# --- Local faster-whisper ---

class LocalWhisperProvider(TranscriptionProvider):
    """Runs the local faster-whisper model. Uses the RTX 5050 when present."""
    name = "local"

    def __init__(self, transcriber: LocalTranscriber | None = None):
        self._transcriber = transcriber

    def available(self) -> bool:
        return True  # always available; falls back to CPU if no GPU

    def transcribe(
        self,
        audio_path: str,
        task_id: str,
        progress: ProgressCallback = None,
    ) -> dict:
        if transcription_mode() == "runpod":
            raise RuntimeError("Local transcription is disabled on this worker")
        if self._transcriber is not None:
            return self._transcriber(audio_path, task_id, progress)
        return local_transcription.transcribe_audio(
            audio_path, task_id=task_id, progress_callback=progress,
        )


# --- RunPod serverless Whisper ---

def _audio_duration(path: Path) -> float:
    """Probe before staging or spending GPU time, without decoding the file."""
    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as audio:
                frames = audio.getnframes()
                duration = frames / audio.getframerate()
                audio.setpos(frames - 1)
                if len(audio.readframes(1)) != audio.getnchannels() * audio.getsampwidth():
                    raise ValueError("Truncated WAV")
        else:
            probe = subprocess.run(
                [config.FFPROBE_PATH, "-v", "error", "-protocol_whitelist", "file",
                 "-select_streams", "a:0", "-show_entries", "stream=duration:format=duration",
                 "-of", "json", str(path.resolve())],
                capture_output=True, timeout=15, check=True,
            )
            metadata = json.loads(probe.stdout)
            duration = float(metadata["streams"][0].get("duration") or metadata["format"]["duration"])
    except (OSError, EOFError, wave.Error, ValueError, TypeError, KeyError, IndexError,
            ZeroDivisionError, subprocess.SubprocessError):
        raise ValueError("Unable to validate RunPod audio duration") from None
    if not math.isfinite(duration) or not 0 < duration <= MAX_MAX_SOURCE_SECONDS:
        raise ValueError("RunPod audio duration outside supported range")
    return duration


@contextmanager
def _private_audio_url(path: Path, size: int, ttl: int) -> Iterator[str]:
    """Stage under a random non-clip key; never publish or cache source audio."""
    cfg = clip_storage._r2_config()
    if not cfg or cfg["public_url"]:
        raise RuntimeError("Long RunPod audio requires a private R2 bucket")
    endpoint = urlsplit(cfg["endpoint"])
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.query:
        raise RuntimeError("Private R2 requires an HTTPS endpoint")
    suffix = path.suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
        suffix = ".bin"
    key = f"transcription/{uuid.uuid4().hex}{suffix}"
    url, host, uri = clip_storage._r2_object_url(cfg, key)
    digest, actual_size = clip_storage._sha256_and_size(path)
    if actual_size != size:
        raise ValueError("Audio size changed before upload")
    headers = clip_storage.sign_r2_headers(
        "PUT", uri, host, digest, access_key=cfg["access_key"],
        secret_key=cfg["secret_key"], region=cfg["region"],
    )
    headers.update({
        "Content-Length": str(size), "Cache-Control": "private, no-store",
        "Content-Type": "audio/wav" if suffix == ".wav" else "application/octet-stream",
    })
    try:
        try:
            with httpx.Client(timeout=120) as client:
                response = client.put(url, content=clip_storage._iter_file_chunks(path), headers=headers)
            if not 200 <= response.status_code < 300:
                raise RuntimeError("R2 upload failed")
            signed_url = clip_storage.presign_r2_get_url(key, expires_in=ttl)
            if not signed_url or not signed_url.startswith(url + "?") or "X-Amz-Signature=" not in signed_url:
                raise RuntimeError("R2 signing failed")
        except Exception:
            raise RuntimeError("Could not stage private RunPod audio") from None
        yield signed_url
    finally:
        try:
            removed = clip_storage._delete_r2_object(cfg, key)
        except Exception:
            removed = False
        if not removed:
            log.warning("Could not remove temporary RunPod audio from R2")


class RunPodWhisperProvider(TranscriptionProvider):
    """POSTs audio to a RunPod serverless endpoint and polls for the result.

    The endpoint is expected to be a Whisper-family worker (insanely-fast-whisper
    or faster-whisper) that accepts JSON input with the audio (base64 or URL)
    and returns the transcript segments.

    Request body shape (use `audio` instead of `audio_base64` for signed URLs):
        {
            "input": {
                "audio_base64": "<base64>",
                "model": "turbo" | "base" | "small" | ...,
                "transcription": "plain text" | "srt" | "vtt",
                "translate": false,
                "temperature": 0,
                "best_of": 5,
                "beam_size": 5,
                "suppress_tokens": "-1",
                "condition_on_previous_text": false,
                "temperature_increment_on_fallback": 0.2,
                "compression_ratio_threshold": 2.4,
                "logprob_threshold": -1,
                "no_speech_threshold": 0.6
            }
        }
    """
    name = "runpod"
    MAX_JSON_BYTES = 10_000_000
    MAX_AUDIO_BYTES = 512 * 1024 * 1024

    # RunPod serverless URLs
    RUN_BASE = "https://api.runpod.ai/v2/{endpoint_id}"
    RUN_PATH = "/run"
    STATUS_PATH = "/status"

    def __init__(
        self,
        api_key: str,
        endpoint_id: str,
        model: str = "turbo",
        transcription_format: str = "plain text",
        beam_size: int = 5,
        best_of: int = 5,
        translate: bool = False,
        timeout_s: int = 900,
        poll_interval_s: float = 1.0,
    ):
        if not 0 < timeout_s <= 3300 or not 0 < poll_interval_s <= 60:
            raise ValueError("Invalid RunPod timeout or polling interval")
        self.api_key = api_key.strip()
        self.endpoint_id = endpoint_id.strip()
        self.model = model
        self.transcription_format = transcription_format
        self.beam_size = beam_size
        self.best_of = best_of
        self.translate = translate
        self.timeout_s = timeout_s
        self.poll_interval_s = poll_interval_s

    def available(self) -> bool:
        return bool(self.api_key and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", self.endpoint_id))

    # --- HTTP helpers ---

    def _run_url(self) -> str:
        base = self.RUN_BASE.format(endpoint_id=self.endpoint_id)
        return base + self.RUN_PATH

    def _status_url(self, job_id: str) -> str:
        base = self.RUN_BASE.format(endpoint_id=self.endpoint_id)
        return f"{base}{self.STATUS_PATH}/{job_id}"

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

    # --- Core: encode + send + poll ---

    def _build_input(self, audio_b64: str = "", *, audio_url: str | None = None) -> dict:
        return {
            "input": {
                # This worker (faster-whisper) accepts `audio` as a URL/path
                # and `audio_base64` for inline bytes. Sending base64 in
                # `audio` makes it try to open a file named "None".
                **({"audio": audio_url} if audio_url else {"audio_base64": audio_b64}),
                "model": self.model,
                "transcription": self.transcription_format,
                "translate": self.translate,
                "temperature": 0,
                "best_of": self.best_of,
                "beam_size": self.beam_size,
                "suppress_tokens": "-1",
                "condition_on_previous_text": False,
                "temperature_increment_on_fallback": 0.2,
                "compression_ratio_threshold": 2.4,
                "logprob_threshold": -1,
                "no_speech_threshold": 0.6,
            }
        }

    @staticmethod
    def _serialize(payload: dict) -> bytes:
        return json.dumps(payload, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _response(response: httpx.Response) -> dict:
        if response.status_code != 200:
            raise RuntimeError(f"RunPod returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise RuntimeError("Invalid RunPod JSON response") from None
        if not isinstance(body, dict):
            raise RuntimeError("Invalid RunPod response")
        return body

    def _kickoff(self, payload: dict) -> str:
        """POST the job; return RunPod job_id."""
        encoded = self._serialize(payload)
        if len(encoded) > self.MAX_JSON_BYTES:
            raise ValueError("RunPod request exceeds the /run byte limit")
        with httpx.Client(timeout=min(60, self.timeout_s)) as client:
            response = client.post(self._run_url(), content=encoded, headers=self._headers())
        job_id = self._response(response).get("id")
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", job_id):
            raise RuntimeError("RunPod /run returned no valid job id")
        return job_id

    def _poll(self, job_id: str) -> dict:
        """Poll until the job is COMPLETED/FAILED. Return the full response body."""
        deadline = time.monotonic() + self.timeout_s
        url = self._status_url(job_id)
        failures = 0
        with httpx.Client(timeout=30) as client:
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    response = client.get(url, headers=self._headers(), timeout=min(30, remaining))
                except httpx.TransportError:
                    if failures >= 3:
                        raise
                    response = None
                if response is None or response.status_code in (408, 429, 500, 502, 503, 504):
                    if failures >= 3:
                        raise RuntimeError("RunPod status retries exhausted")
                    from ..utils.residential_downloader import _retry_delay
                    header = response.headers.get("Retry-After", "") if response is not None else ""
                    time.sleep(min(_retry_delay(header, failures), max(0, deadline - time.monotonic())))
                    failures += 1
                    continue
                body = self._response(response)
                if time.monotonic() >= deadline:
                    break
                status = str(body.get("status", "")).upper()
                if status in ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"):
                    _record_runpod_times(body)
                    return body
                if status not in ("IN_QUEUE", "IN_PROGRESS"):
                    raise RuntimeError("Invalid RunPod job status")
                time.sleep(min(self.poll_interval_s, max(0, deadline - time.monotonic())))
        raise TimeoutError(f"RunPod job did not complete in {self.timeout_s}s")

    def _result_to_transcript(self, runpod_result: dict, task_id: str) -> dict:
        """Validate and normalize the worker's timed transcript.

        A plain-text or malformed response must fail explicitly: fabricating
        zero-duration segments silently destroys caption sync downstream.
        """
        output = runpod_result.get("output")
        if not isinstance(output, dict):
            raise ValueError("RunPod output must be an object with timed segments")

        raw_segments = output.get("segments")
        if not isinstance(raw_segments, list) or not raw_segments:
            raise ValueError("RunPod output has no timed segments")

        segments: list[dict] = []
        previous_start: float | None = None

        for raw in raw_segments:
            if not isinstance(raw, dict):
                raise ValueError("RunPod segment is not an object")

            start = raw.get("start")
            end = raw.get("end")
            for value in (start, end):
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                ):
                    raise ValueError("RunPod segment has a non-finite timestamp")
            start = float(start)
            end = float(end)
            if start < 0 or end <= start:
                raise ValueError("RunPod segment has an invalid interval")
            if previous_start is not None and start < previous_start:
                raise ValueError("RunPod segments are unordered")
            previous_start = start

            text = str(raw.get("text") or "").strip()
            if not text:
                raise ValueError("RunPod segment has no text")

            segment: dict = {"start": start, "end": end, "text": text}

            words = raw.get("words")
            if words is not None:
                if not isinstance(words, list):
                    raise ValueError("RunPod segment words must be a list")
                clean_words: list[dict] = []
                for word in words:
                    if not isinstance(word, dict):
                        raise ValueError("RunPod word is not an object")
                    word_start = word.get("start")
                    word_end = word.get("end")
                    for value in (word_start, word_end):
                        if (
                            isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            or not math.isfinite(value)
                        ):
                            raise ValueError("RunPod word has a non-finite timestamp")
                    if word_start < 0 or word_end < word_start:
                        raise ValueError("RunPod word has an invalid interval")
                    if float(word_start) < start - 0.05 or float(word_end) > end + 0.05:
                        raise ValueError("RunPod word timing is outside its segment")
                    clean_words.append(dict(word))
                segment["words"] = clean_words

            segments.append(segment)

        language = (
            output.get("detected_language")
            or output.get("language")
            or runpod_result.get("language")
            or "en"
        )
        duration = round(max(segment["end"] for segment in segments), 2)
        return {
            "language": str(language),
            "duration_s": duration,
            "segments": segments,
            "task_id": task_id,
            "source": "runpod",
        }

    def transcribe(
        self,
        audio_path: str,
        task_id: str,
        progress: ProgressCallback = None,
        *, youtube_source: bool = False,
    ) -> dict:
        if transcription_mode() == "local":
            raise RuntimeError("RunPod transcription is disabled on this worker")
        if not self.available():
            raise RuntimeError(
                "RunPod provider not configured. Set RUNPOD_API_KEY and "
                "RUNPOD_WHISPER_ENDPOINT_ID in .env"
            )
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError("RunPod audio not found")
        size = path.stat().st_size
        if not 0 < size <= self.MAX_AUDIO_BYTES:
            raise ValueError("RunPod audio size outside supported range")
        duration = _audio_duration(path)
        cache = None
        cache_enabled = (youtube_source and os.getenv("PIPELINE_ROLE", "").strip().lower() == "premium"
                         and os.getenv("PREMIUM_YOUTUBE_TRANSCRIPT_CACHE") == "1")
        fingerprint = None
        if cache_enabled or _checkpoint:
            fingerprint = _fingerprint(path, {"endpoint": self.endpoint_id, **self._build_input()})
        if cache_enabled:
            try:
                cache = _cache_path(fingerprint)
                output = _read_cache(cache)
                if output is not None:
                    cached = self._validated_transcript({"output": output}, task_id, duration)
                    if output != {key: cached[key] for key in ("language", "segments")}:
                        raise ValueError("Noncanonical cached transcript")
                    if progress:
                        progress("Reusing validated YouTube transcript")
                    return cached
            except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
                log.warning("Ignoring unavailable or invalid YouTube transcript cache")
        job_id = _checkpoint(fingerprint) if _checkpoint else None
        if job_id:
            if not isinstance(job_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", job_id):
                raise RuntimeError("Invalid RunPod checkpoint")
            body = self._poll(job_id)
        else:
            body = self._submit_and_poll(path, size, progress, fingerprint)
        if str(body.get("status", "")).upper() != "COMPLETED":
            raise RuntimeError("RunPod transcription did not complete successfully")
        transcript = self._validated_transcript(body, task_id, duration)
        if cache is not None:
            try:
                _write_cache(cache, transcript)
            except (OSError, ValueError, TypeError, OverflowError, RecursionError):
                log.warning("Could not save YouTube transcript cache")
        if progress:
            progress(
                f"RunPod transcription done: {len(transcript['segments'])} segments, "
                f"{transcript['duration_s']}s"
            )
        return transcript

    def _submit_and_poll(self, path, size, progress, fingerprint):
        inline_size = len(self._serialize(self._build_input())) + 4 * ((size + 2) // 3)
        staging = (
            _private_audio_url(path, size, math.ceil(self.timeout_s) + 120)
            if inline_size > self.MAX_JSON_BYTES else nullcontext(None)
        )
        with staging as audio_url:
            if audio_url:
                payload = self._build_input(audio_url=audio_url)
            else:
                with path.open("rb") as handle:
                    audio = handle.read(size + 1)
                if len(audio) != size:
                    raise ValueError("Audio size changed before submission")
                payload = self._build_input(base64.b64encode(audio).decode("ascii"))
            if progress:
                progress("Submitting audio for RunPod transcription")
            try:
                job_id = self._kickoff(payload)
                if _checkpoint:
                    _checkpoint(fingerprint, job_id)
                if progress:
                    progress("RunPod job queued, polling...")
                return self._poll(job_id)
            except httpx.TimeoutException:
                raise TimeoutError("RunPod request timed out") from None
            except httpx.HTTPError:
                raise RuntimeError("RunPod request failed") from None

    def _validated_transcript(self, body: dict, task_id: str, duration: float) -> dict:
        transcript = self._result_to_transcript(body, task_id)
        tolerance = max(5.0, duration * 0.03)
        if transcript["duration_s"] > duration + tolerance:
            raise ValueError("RunPod timestamps exceed the submitted audio duration")
        max_end = round(duration, 2)
        if transcript["duration_s"] > max_end:
            clamped_segments = []
            for seg in transcript["segments"]:
                if seg["start"] >= max_end:
                    continue
                seg_copy = dict(seg)
                if seg_copy["end"] > max_end:
                    seg_copy["end"] = max_end
                if "words" in seg_copy:
                    seg_copy["words"] = [
                        {**w, "end": min(float(w["end"]), max_end)}
                        for w in seg_copy["words"]
                        if float(w["start"]) < max_end
                    ]
                if seg_copy["end"] > seg_copy["start"]:
                    clamped_segments.append(seg_copy)
            if not clamped_segments:
                raise ValueError("RunPod timestamps exceed the submitted audio duration")
            transcript["segments"] = clamped_segments
        transcript["duration_s"] = max_end
        return transcript


# --- Factory ---

_PROVIDERS = {
    "local": LocalWhisperProvider,
    "runpod": RunPodWhisperProvider,
}


class FallbackWhisperProvider(TranscriptionProvider):
    """Primary provider with runtime fallback to a secondary on any failure.

    Used by `auto` in both directions:
      - GPU host: local Whisper primary, RunPod fallback
      - CPU host: RunPod primary, local (CPU) Whisper last resort
    """
    name = "auto"

    def __init__(self, primary: TranscriptionProvider, fallback: TranscriptionProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    def available(self) -> bool:
        return self.primary.available() or self.fallback.available()

    def transcribe(
        self,
        audio_path: str,
        task_id: str,
        progress: ProgressCallback = None,
    ) -> dict:
        try:
            return self.primary.transcribe(audio_path, task_id, progress)
        except Exception as exc:
            log.warning(
                "Transcription: %s failed (%s); falling back to %s",
                self.primary.name,
                type(exc).__name__,
                self.fallback.name,
            )
            if progress:
                progress(f"{self.primary.name} unavailable; using {self.fallback.name}")
            return self.fallback.transcribe(audio_path, task_id, progress)


def _runpod_endpoint_id() -> str:
    """Resolve the endpoint id from either the id or the full /run URL."""
    endpoint_id = os.environ.get("RUNPOD_WHISPER_ENDPOINT_ID", "").strip()
    if endpoint_id:
        return endpoint_id
    url = os.environ.get("RUNPOD_ENDPOINT_URL", "").strip()
    if not url:
        return ""
    parts = url.rstrip("/").split("/")
    if len(parts) >= 2 and parts[-1] == "run":
        return parts[-2]
    return parts[-1] if parts else ""


def _build_runpod() -> RunPodWhisperProvider:
    return RunPodWhisperProvider(
        api_key=os.environ.get("RUNPOD_API_KEY", ""),
        endpoint_id=_runpod_endpoint_id(),
        model=os.environ.get("RUNPOD_WHISPER_MODEL", "turbo"),
    )


def _host_has_gpu() -> bool:
    """Fast host check: an NVIDIA toolchain implies the local Whisper path."""
    import shutil

    return shutil.which("nvidia-smi") is not None


def transcription_mode() -> str:
    """Resolve worker policy without initializing either provider."""
    role = os.getenv("PIPELINE_ROLE", "").strip().lower()
    mode = os.getenv("TRANSCRIPTION_PROVIDER", "").strip().lower() or "auto"
    worker_modes = {"free": "local", "premium": "runpod"}
    mode = worker_modes.get(mode, mode)
    if mode not in {"auto", "local", "runpod"}:
        raise ValueError("Invalid TRANSCRIPTION_PROVIDER; expected auto, local or runpod")
    if role in {"", "legacy"}:
        return mode
    if role not in worker_modes:
        raise RuntimeError("PIPELINE_ROLE does not allow transcription")
    required = worker_modes[role]
    if mode not in {"auto", required}:
        raise RuntimeError(f"PIPELINE_ROLE={role} requires TRANSCRIPTION_PROVIDER={required}")
    return required


def select_transcription_provider(
    *, local_transcriber: LocalTranscriber | None = None,
) -> TranscriptionProvider:
    """Select a provider; full-source audio has its own local VAD/CPU retry."""
    mode = transcription_mode()

    if mode == "local":
        return LocalWhisperProvider(local_transcriber)

    if mode == "runpod":
        runpod = _build_runpod()
        if not runpod.available():
            raise RuntimeError(
                "TRANSCRIPTION_PROVIDER=runpod but RUNPOD_API_KEY or "
                "RUNPOD_WHISPER_ENDPOINT_ID is missing in .env"
            )
        return runpod

    # auto — host-aware routing
    local = LocalWhisperProvider(local_transcriber)
    runpod = _build_runpod()
    if not runpod.available():
        return local
    if _host_has_gpu():
        return FallbackWhisperProvider(local, runpod)
    return FallbackWhisperProvider(runpod, local)


# --- Convenience facade ---

def transcribe(
    audio_path: str,
    task_id: str,
    progress: ProgressCallback = None,
    *, local_transcriber: LocalTranscriber | None = None, youtube_source: bool = False,
) -> dict:
    """One-shot transcription using the auto-selected provider."""
    provider = select_transcription_provider(local_transcriber=local_transcriber)
    if youtube_source and isinstance(provider, RunPodWhisperProvider):
        return provider.transcribe(audio_path, task_id, progress, youtube_source=True)
    return provider.transcribe(audio_path, task_id=task_id, progress=progress)
