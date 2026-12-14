"""
Transcription provider abstraction.

Two providers:
  1. LocalWhisperProvider  — runs faster-whisper on the local GPU (RTX 5050)
  2. RunPodWhisperProvider — POSTs to a RunPod serverless Whisper endpoint

Selection rule (set via TRANSCRIPTION_PROVIDER env var):
  - "runpod"  → force RunPod (requires RUNPOD_API_KEY + RUNPOD_WHISPER_ENDPOINT_ID)
  - "local"   → force local faster-whisper
  - "auto"    → GPU host: local first, RunPod fallback
                no-GPU host (production): RunPod primary, local CPU last resort

Usage:
    from backend.services.transcription import transcribe
    segments = transcribe("/path/to/segment.m4a", task_id="t1")
"""
import base64
import logging
import os
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

import httpx

from ..pipeline import transcription as local_transcription
from ..utils import config  # noqa: F401 — ensures load_dotenv() ran

log = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[str], None]]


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

    def available(self) -> bool:
        return True  # always available; falls back to CPU if no GPU

    def transcribe(
        self,
        audio_path: str,
        task_id: str,
        progress: ProgressCallback = None,
    ) -> dict:
        return local_transcription.transcribe_audio(
            audio_path, task_id=task_id, progress_callback=progress,
        )


# --- RunPod serverless Whisper ---

class RunPodWhisperProvider(TranscriptionProvider):
    """POSTs audio to a RunPod serverless endpoint and polls for the result.

    The endpoint is expected to be a Whisper-family worker (insanely-fast-whisper
    or faster-whisper) that accepts JSON input with the audio (base64 or URL)
    and returns the transcript segments.

    Request body shape (matches the example you gave):
        {
            "input": {
                "audio": "<base64 or url>",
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
        timeout_s: int = 300,
        poll_interval_s: float = 1.0,
    ):
        self.api_key = api_key
        self.endpoint_id = endpoint_id
        self.model = model
        self.transcription_format = transcription_format
        self.beam_size = beam_size
        self.best_of = best_of
        self.translate = translate
        self.timeout_s = timeout_s
        self.poll_interval_s = poll_interval_s

    def available(self) -> bool:
        return bool(self.api_key) and bool(self.endpoint_id)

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

    def _encode_audio_b64(self, audio_path: str) -> str:
        p = Path(audio_path)
        if not p.exists():
            raise FileNotFoundError(f"Audio not found: {audio_path}")
        return base64.b64encode(p.read_bytes()).decode("ascii")

    def _build_input(self, audio_b64: str) -> dict:
        return {
            "input": {
                # This worker (faster-whisper) accepts `audio` as a URL/path
                # and `audio_base64` for inline bytes. Sending base64 in
                # `audio` makes it try to open a file named "None".
                "audio_base64": audio_b64,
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

    def _kickoff(self, payload: dict) -> str:
        """POST the job; return RunPod job_id."""
        with httpx.Client(timeout=60) as client:
            r = client.post(self._run_url(), json=payload, headers=self._headers())
        if r.status_code != 200:
            raise RuntimeError(
                f"RunPod /run returned {r.status_code}: {r.text[:300]}"
            )
        body = r.json()
        job_id = body.get("id")
        if not job_id:
            raise RuntimeError(f"RunPod /run returned no job id: {body}")
        return job_id

    def _poll(self, job_id: str) -> dict:
        """Poll until the job is COMPLETED/FAILED. Return the full response body."""
        deadline = time.monotonic() + self.timeout_s
        url = self._status_url(job_id)
        last_status = None
        with httpx.Client(timeout=30) as client:
            while time.monotonic() < deadline:
                r = client.get(url, headers=self._headers())
                if r.status_code != 200:
                    raise RuntimeError(
                        f"RunPod /status returned {r.status_code}: {r.text[:200]}"
                    )
                body = r.json()
                status = body.get("status", "").upper()
                if status != last_status:
                    log.info(f"RunPod job {job_id} status: {status}")
                    last_status = status
                if status in ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"):
                    return body
                time.sleep(self.poll_interval_s)
        raise TimeoutError(
            f"RunPod job {job_id} did not complete in {self.timeout_s}s"
        )

    def _result_to_transcript(self, runpod_result: dict, task_id: str) -> dict:
        """Validate and normalize the worker's timed transcript.

        A plain-text or malformed response must fail explicitly: fabricating
        zero-duration segments silently destroys caption sync downstream.
        """
        import math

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
    ) -> dict:
        if not self.available():
            raise RuntimeError(
                "RunPod provider not configured. Set RUNPOD_API_KEY and "
                "RUNPOD_WHISPER_ENDPOINT_ID in .env"
            )
        if progress:
            progress(f"Encoding audio for RunPod: {audio_path}")
        audio_b64 = self._encode_audio_b64(audio_path)
        payload = self._build_input(audio_b64)

        if progress:
            progress(f"POSTing to RunPod endpoint {self.endpoint_id} (model={self.model})")
        job_id = self._kickoff(payload)
        if progress:
            progress(f"RunPod job {job_id} queued, polling...")

        body = self._poll(job_id)
        status = body.get("status", "").upper()
        if status != "COMPLETED":
            raise RuntimeError(
                f"RunPod job {job_id} ended with status={status}: "
                f"{str(body)[:300]}"
            )

        transcript = self._result_to_transcript(body, task_id)
        if progress:
            progress(
                f"RunPod transcription done: {len(transcript['segments'])} segments, "
                f"{transcript['duration_s']}s"
            )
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
                exc,
                self.fallback.name,
            )
            if progress:
                progress(f"{self.primary.name} unavailable; using local Whisper")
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


def select_transcription_provider() -> TranscriptionProvider:
    """Pick a provider based on TRANSCRIPTION_PROVIDER env var.

    Modes:
      - "auto"   (default): host-aware —
                 GPU host  → local first, RunPod fallback (if configured)
                 CPU host  → RunPod primary (if configured), local CPU last resort
      - "runpod"          : force RunPod (raises if not configured)
      - "local"           : force local
    """
    mode = os.environ.get("TRANSCRIPTION_PROVIDER", "auto").lower().strip()

    if mode == "local":
        log.info("Transcription: local (TRANSCRIPTION_PROVIDER=local)")
        return LocalWhisperProvider()

    if mode == "runpod":
        p = _build_runpod()
        if not p.available():
            raise RuntimeError(
                "TRANSCRIPTION_PROVIDER=runpod but RUNPOD_API_KEY or "
                "RUNPOD_WHISPER_ENDPOINT_ID is missing in .env"
            )
        log.info(f"Transcription: runpod (endpoint={p.endpoint_id}, model={p.model})")
        return p

    if mode not in ("auto", ""):
        raise ValueError(f"TRANSCRIPTION_PROVIDER={mode} is not one of: auto, runpod, local")

    # auto — host-aware routing
    gpu_host = _host_has_gpu()
    runpod = _build_runpod()
    if gpu_host:
        if runpod.available():
            log.info(
                f"Transcription: local GPU primary with RunPod fallback "
                f"(endpoint={runpod.endpoint_id}, model={runpod.model})"
            )
            return FallbackWhisperProvider(LocalWhisperProvider(), runpod)
        log.info("Transcription: local GPU primary (no RunPod configured)")
        return LocalWhisperProvider()

    if runpod.available():
        log.info(f"Transcription: runpod primary on CPU host (model={runpod.model}) with local fallback")
        return FallbackWhisperProvider(runpod, LocalWhisperProvider())
    log.info("Transcription: local CPU (auto-selected, no RunPod creds)")
    return LocalWhisperProvider()


# --- Convenience facade ---

def transcribe(
    audio_path: str,
    task_id: str,
    progress: ProgressCallback = None,
) -> dict:
    """One-shot transcription using the auto-selected provider."""
    return select_transcription_provider().transcribe(
        audio_path, task_id=task_id, progress=progress,
    )
