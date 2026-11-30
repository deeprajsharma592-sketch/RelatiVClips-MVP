import gc
import json
import logging
import os
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from ..utils.config import (
    WHISPER_MODEL,
    WHISPER_COMPUTE_TYPE,
    TEMP_DIR
)
from ..utils.vram_manager import clear_gpu, get_vram_usage

log = logging.getLogger("relativ.transcription")

# A warm CPU model saves 0.5-8s per call. GPU models are still released after
# every call because the renderer needs the VRAM on the home server.
_WARM_CPU_MODELS: dict[tuple[str, str], object] = {}


def _read_wav_float32(path: str | Path) -> Optional[np.ndarray]:
    """Decode a PCM WAV ourselves.

    faster-whisper 1.2.x calls PyAV with ``metadata_errors=`` which PyAV 19 no
    longer accepts ("open() got an unexpected keyword argument"). The product
    always feeds ffmpeg-extracted 16k mono WAV, so decoding it with ``wave``
    sidesteps that incompatibility and keeps transcription working.
    """
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            rate = handle.getframerate()
            frames = handle.getnframes()
            raw = handle.readframes(frames)
    except Exception:
        return None
    if rate != 16000 or width != 2:
        return None
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return audio


def _load_model(device: str, compute_type: str):
    from faster_whisper import WhisperModel

    key = (WHISPER_MODEL, compute_type if device == "cpu" else f"{device}:{compute_type}")
    if device == "cpu" and key in _WARM_CPU_MODELS:
        return _WARM_CPU_MODELS[key], True
    # HF Hub does a network round-trip (~1.3s measured) even when the model is
    # already cached. Deployments with a pre-baked model can set
    # WHISPER_LOCAL_ONLY=1 and skip it.
    local_only = os.environ.get("WHISPER_LOCAL_ONLY", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    model = WhisperModel(
        WHISPER_MODEL,
        device=device,
        compute_type=compute_type,
        local_files_only=local_only,
    )
    if device == "cpu":
        _WARM_CPU_MODELS[key] = model
    return model, False


def _vad_enabled() -> bool:
    return os.environ.get("WHISPER_VAD", "0").strip().lower() in {"1", "true", "yes", "on"}


def _language_hint() -> str:
    """English is the product default; set WHISPER_LANGUAGE='' for auto-detect.

    Measured 2026-12-01 on a 27s English talking clip: auto-detect picked Hindi
    at 0.96 probability (10.3s, wrong words), while ``language='en'`` returned
    the correct 12 segments in 1.1s. The hint is therefore an explicit env knob,
    not a hard-coded language.
    """
    return os.environ.get("WHISPER_LANGUAGE", "en").strip()


def _cache_key(audio_path: str):
    try:
        from .edit_cache import edit_cache
    except Exception:
        return None, None
    try:
        cache = edit_cache()
        key = cache.key(
            "transcript",
            source=audio_path,
            start=0.0,
            end=0.0,
            params={
                "provider": "faster-whisper",
                "model": WHISPER_MODEL,
                "compute": WHISPER_COMPUTE_TYPE,
                "vad": _vad_enabled(),
                "language": _language_hint() or "auto",
                "local_files_only": os.environ.get("WHISPER_LOCAL_ONLY", "0"),
                "word_timestamps": True,
            },
        )
        return cache, key
    except Exception:
        return None, None


def transcribe_audio(
    audio_path: str,
    task_id: str,
    progress_callback=None
) -> dict:
    """
    Transcribe audio to JSON with word-level timestamps.

    WHY faster-whisper:
    - CTranslate2 int8 quantization runs efficiently on CPU
    - Word-level timestamps enable precise clip boundaries
    - VAD filter silences improve segmentation accuracy

    Args:
        audio_path: Path to 16kHz WAV file
        task_id: Task identifier for saving transcript JSON
        progress_callback: Optional callback

    Returns:
        dict: {segments: [{start, end, text, words: [...]}], language, duration}
    """
    started = time.perf_counter()
    cache, cache_key = _cache_key(audio_path)
    if cache is not None and cache_key is not None:
        cached, hit = cache.get_json("transcript", cache_key)
        if hit:
            if progress_callback:
                progress_callback("Transcript cache hit (content hash)")
            cached["task_id"] = task_id
            cached["cache_hit"] = True
            cached["transcribe_seconds"] = 0.0
            _write_transcript(task_id, cached)
            return cached

    if progress_callback:
        progress_callback("Loading faster-whisper model...")

    vram = get_vram_usage()
    model = None
    warm = False
    device = "cpu"
    compute_type = "int8"

    if vram["cuda_available"]:
        device = "cuda"
        compute_type = WHISPER_COMPUTE_TYPE
        try:
            model, warm = _load_model(device, compute_type)
            if progress_callback:
                progress_callback(f"Using GPU for Whisper (VRAM: {vram['allocated_mb']}MB)")
        except Exception as e:
            if progress_callback:
                progress_callback(f"GPU load failed ({e}), falling back to CPU")
            model = None
            device = "cpu"

    if model is None:
        if progress_callback:
            progress_callback("Loading Whisper on CPU (int8)...")
        model, warm = _load_model("cpu", compute_type)

    if progress_callback:
        progress_callback("Model loaded. Starting transcription...")

    audio_array = _read_wav_float32(audio_path)
    audio_input = audio_array if audio_array is not None else audio_path

    language = _language_hint() or None
    vad_enabled = _vad_enabled()
    segments, info = model.transcribe(
        audio_input,
        word_timestamps=True,
        beam_size=5,
        vad_filter=vad_enabled,
        vad_parameters=dict(min_silence_duration_ms=500),
        language=language,
    )
    segment_list = list(segments)

    # faster-whisper's bundled VAD silently drops real speech on some builds
    # (measured 2026-12-01: 0 segments on a 27s talking clip with VAD on, 12
    # segments with it off). VAD is opt-in; if someone enables it and gets
    # nothing, recover the words with one no-VAD pass.
    vad_fallback = False
    if vad_enabled and not segment_list and (audio_array is None or len(audio_array) > 8000):
        vad_fallback = True
        if progress_callback:
            progress_callback("VAD returned no speech; retrying without VAD...")
        segments, info = model.transcribe(
            audio_input,
            word_timestamps=True,
            beam_size=5,
            vad_filter=False,
            language=language or getattr(info, "language", None) or None,
        )
        segment_list = list(segments)

    transcript_segments = []
    for seg in segment_list:
        words = []
        if seg.words:
            for word in seg.words:
                words.append({
                    "word": word.word,
                    "start": round(word.start, 3),
                    "end": round(word.end, 3),
                    "probability": round(word.probability, 3)
                })

        transcript_segments.append({
            "start": round(seg.start, 3),
            "end": round(seg.end, 3),
            "text": seg.text.strip(),
            "words": words
        })

    if progress_callback:
        progress_callback(f"Transcription complete. Language: {info.language}, Duration: {info.duration}s")

    result = {
        "language": info.language,
        "duration_s": round(info.duration, 2),
        "segments": transcript_segments,
        "task_id": task_id,
        "word_timing_source": "whisper",
        "vad_fallback": vad_fallback,
        "transcribe_seconds": round(time.perf_counter() - started, 3),
    }

    _write_transcript(task_id, result)
    if cache is not None and cache_key is not None:
        try:
            cache.put_json(
                "transcript",
                cache_key,
                result,
                elapsed_s=time.perf_counter() - started,
                meta={"extra": {"task_id": task_id, "vad_fallback": vad_fallback}},
            )
        except Exception as error:
            log.warning("transcript cache write failed: %s", error)

    if not warm:
        del model
        gc.collect()

    if vram["cuda_available"]:
        clear_result = clear_gpu()
        if progress_callback:
            progress_callback(f"VRAM cleared. Released: {clear_result.get('released_mb', 0):.1f}MB")

    return result


def _write_transcript(task_id: str, transcript: dict) -> None:
    try:
        transcript_path = TEMP_DIR / f"{task_id}_transcript.json"
        with open(transcript_path, "w", encoding="utf-8") as handle:
            json.dump(transcript, handle, indent=2, ensure_ascii=False)
    except Exception as error:
        log.warning("could not write transcript sidecar %s: %s", task_id, error)


def load_transcript(task_id: str) -> dict:
    """
    Load existing transcript from disk.

    WHY THIS IS NEEDED:
    - If a task was interrupted, we can resume from transcript
    - Allows debugging without re-transcribing
    - Clip selector can reload transcript without re-running Whisper
    """
    transcript_path = TEMP_DIR / f"{task_id}_transcript.json"
    if transcript_path.exists():
        with open(transcript_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def get_text_for_timestamp_range(segments: List[dict], start: float, end: float) -> str:
    """
    Extract text content for a specific time range.

    WHY THIS IS NEEDED:
    - Gemma needs the actual transcript text for each clip
    - This function extracts just the relevant portion
    - Used when building the prompt for clip selection

    Args:
        segments: Transcript segments from faster-whisper
        start: Start time in seconds
        end: End time in seconds

    Returns:
        Text content within the time range
    """
    relevant_text = []

    for seg in segments:
        if seg["start"] >= start and seg["end"] <= end:
            relevant_text.append(seg["text"])
        elif seg["start"] < end and seg["end"] > start:
            relevant_text.append(seg["text"])

    return " ".join(relevant_text).strip()