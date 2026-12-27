"""Text, ASR and audio features for Edit take selection v2.

No scheduler/DB/HTTP here.  Audio dependencies (numpy) are imported lazily so
text-only scoring works on hosts without media libraries.  Every extraction
entry point is fail-open: a missing/invalid audio slice returns ``None`` and
the caller continues with text features only.
"""
from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

FILLER_WORDS = frozenset({"um", "uh", "erm", "ah", "hmm", "mmm"})
LONG_PAUSE_S = 0.7
CLIP_THRESHOLD = 0.98


def normalize_token(value: Any) -> str:
    """Unicode casefold, strip possessives and punctuation for comparison."""
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.casefold()
    # English possessive before punctuation removal (also handles curly apostrophe).
    text = re.sub(r"(?:['\u2019])s(?=$|[^A-Za-z0-9_])", "", text)
    text = re.sub(r"[^\w]", "", text, flags=re.UNICODE)
    return text.replace("_", "")


def _raw_word(item: Mapping[str, Any]) -> str:
    return str(item.get("word") or item.get("text") or item.get("w") or "").strip()


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _word_confidence(item: Mapping[str, Any]) -> float | None:
    for key in ("probability", "confidence", "score"):
        value = _safe_float(item.get(key))
        if value is not None:
            if value > 1.0:
                value = value / 100.0 if value <= 100.0 else 1.0
            return max(0.0, min(1.0, value))
    return None


def _ends_sentence(raw: str) -> bool:
    text = raw.strip().rstrip("\"'\u201d\u2019)]}>\u00bb")
    return bool(text) and text[-1] in ".!?\u3002\uff01\uff1f\u061f"


def extract_text_features(
    words: Sequence[Mapping[str, Any]],
    *,
    incomplete: bool = False,
    terminal_punctuation: bool | None = None,
    filler_words: Iterable[str] = FILLER_WORDS,
) -> dict[str, Any]:
    """Compute deterministic text/ASR features for one candidate take.

    ``words`` may be raw transcript words or internal records with a ``word``
    key.  Missing timestamps/confidence are tolerated and confidence is treated
    as neutral when the provider did not return it.
    """
    fillers = set(filler_words)
    raw_tokens: list[str] = []
    norms: list[str] = []
    timed: list[tuple[float, float]] = []
    confidences: list[float] = []
    fallback_t = 0.0

    for item in words:
        if not isinstance(item, Mapping):
            continue
        raw = _raw_word(item)
        if not raw:
            continue
        raw_tokens.append(raw)
        norm = normalize_token(raw)
        if norm:
            norms.append(norm)
        start = _safe_float(item.get("start"))
        end = _safe_float(item.get("end"))
        if start is None:
            start = fallback_t
        if end is None or end < start:
            end = start
        fallback_t = max(fallback_t, end)
        timed.append((start, end))
        conf = _word_confidence(item)
        if conf is not None:
            confidences.append(conf)

    content = [t for t in norms if t not in fillers]
    start_s = timed[0][0] if timed else 0.0
    end_s = max((b for _, b in timed), default=start_s)
    duration = max(0.0, end_s - start_s)
    word_count = len(raw_tokens)
    content_word_count = len(content)
    distinct_content = len(set(content))

    filler_count = sum(1 for t in norms if t in fillers)
    # Stutters include repeated function words ("I I think", "to to go"), so
    # check every non-filler token; repeated fillers are already penalised.
    speech_tokens = [t for t in norms if t not in fillers]
    stutter_count = 0
    for i in range(1, len(speech_tokens)):
        if speech_tokens[i] == speech_tokens[i - 1]:
            stutter_count += 1
    # Restarted two-word prefixes, including ABAB after removing fillers.
    for i in range(0, max(0, len(speech_tokens) - 3)):
        if speech_tokens[i] == speech_tokens[i + 2] and speech_tokens[i + 1] == speech_tokens[i + 3]:
            stutter_count += 1

    long_pauses = 0
    long_pause_s = 0.0
    for (_, prev_end), (next_start, _) in zip(timed, timed[1:]):
        gap = next_start - prev_end
        if gap > LONG_PAUSE_S:
            long_pauses += 1
            long_pause_s += gap

    if terminal_punctuation is None:
        terminal_punctuation = bool(raw_tokens and _ends_sentence(raw_tokens[-1]))
    if confidences:
        conf_mean: float | None = sum(confidences) / len(confidences)
        conf_low_ratio: float | None = sum(1 for c in confidences if c < 0.5) / len(confidences)
    else:
        conf_mean = None
        conf_low_ratio = None

    return {
        "word_count": word_count,
        "content_word_count": content_word_count,
        "distinct_content_word_count": distinct_content,
        "duration_s": round(duration, 4),
        "speech_rate_wps": round(word_count / duration, 4) if duration > 0 else 0.0,
        "incomplete": bool(incomplete),
        "filler_count": filler_count,
        "fillers": filler_count,
        "stutter_count": stutter_count,
        "stutters": stutter_count,
        "internal_long_pauses": long_pauses,
        "long_pauses": long_pauses,
        "internal_long_pause_s": round(long_pause_s, 4),
        "asr_conf_mean": round(conf_mean, 4) if conf_mean is not None else None,
        "asr_conf": round(conf_mean, 4) if conf_mean is not None else None,
        "asr_conf_low_ratio": round(conf_low_ratio, 4) if conf_low_ratio is not None else None,
        "terminal_punctuation": bool(terminal_punctuation),
        "ends_cleanly": bool(terminal_punctuation or not incomplete),
    }


# Backwards-friendly alias for callers that prefer the longer name.
extract_take_text_features = extract_text_features


def _decode_audio_slice(
    audio_path: str | Path,
    start: float,
    end: float | None,
    *,
    sample_rate: int = 16000,
    ffmpeg_path: str | None = None,
) -> "Any":
    """Decode a mono float32 slice with FFmpeg.  Returns a numpy array or None."""
    try:
        import numpy as np
    except Exception:
        return None
    path = Path(audio_path)
    if not path.is_file():
        return None
    start = max(0.0, float(start or 0.0))
    if end is None:
        duration = None
    else:
        duration = float(end) - start
        if duration <= 0.01:
            return None
    if not ffmpeg_path:
        try:
            from ..utils.config import FFMPEG_PATH
            ffmpeg_path = FFMPEG_PATH
        except Exception:
            ffmpeg_path = "ffmpeg"
    cmd = [str(ffmpeg_path or "ffmpeg"), "-nostdin", "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", str(path)]
    if duration is not None:
        cmd += ["-t", f"{duration:.6f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "pipe:1"]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              check=False, timeout=30)
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    samples = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32, copy=True)
    return samples if samples.size else None


def extract_audio_features(
    source: Any,
    start: float = 0.0,
    end: float | None = None,
    *,
    sample_rate: int = 16000,
    ffmpeg_path: str | None = None,
) -> dict[str, Any] | None:
    """Extract audio delivery features for one candidate take.

    ``source`` can be a media path (decoded through FFmpeg) or a mono float
    sample array.  Returns ``None`` if decoding fails; callers degrade to
    text-only features.
    """
    try:
        import numpy as np
    except Exception:
        return None
    if isinstance(source, (str, Path)):
        samples = _decode_audio_slice(source, start, end, sample_rate=sample_rate,
                                      ffmpeg_path=ffmpeg_path)
        if samples is None:
            return None
    else:
        try:
            samples = np.asarray(source, dtype=np.float32).reshape(-1)
        except Exception:
            return None
        if samples.size == 0:
            return None
        if end is not None and sample_rate > 0:
            a = max(0, int(float(start or 0.0) * sample_rate))
            b = int(float(end) * sample_rate)
            if b > a:
                samples = samples[a:b]
        elif start and sample_rate > 0:
            samples = samples[int(float(start) * sample_rate):]

    try:
        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        if x.size == 0 or not np.all(np.isfinite(x)):
            x = np.nan_to_num(x, nan=0.0, posinf=1.0, neginf=-1.0).astype(np.float32)
        if x.size == 0:
            return None
        clip_ratio = float(np.mean(np.abs(x) >= CLIP_THRESHOLD))
        frame_size = max(1, int(sample_rate * 0.025))
        hop = max(1, int(sample_rate * 0.010))
        if x.size < frame_size:
            padded = np.pad(x, (0, frame_size - x.size))
        else:
            padded = x
        frames = np.lib.stride_tricks.sliding_window_view(padded, frame_size)[::hop]
        if frames.size == 0:
            return None
        rms_lin = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) + 1e-12
        db = np.maximum(20.0 * np.log10(rms_lin), -120.0)
        median_db = float(np.median(db))
        noise_floor = float(np.percentile(db, 10))
        speech_active_ratio = float(np.mean(db > noise_floor + 8.0))
        if speech_active_ratio > 0:
            active_rms = float(np.sqrt(np.mean(rms_lin[db > noise_floor + 8.0] ** 2)))
        else:
            # Constant-level audio has no distinct active frames; use the
            # loudest decile as a stable speech-energy proxy.
            cutoff = np.percentile(db, 90)
            top = frames[db >= cutoff]
            active_rms = float(np.sqrt(np.mean(top.astype(np.float64) ** 2))) if top.size else float(np.median(rms_lin))
        speech_db = max(-120.0, 20.0 * math.log10(max(active_rms, 1e-12)))
        snr = max(0.0, speech_db - noise_floor)
        mean_rms = float(np.mean(rms_lin))
        energy_cv = float(np.std(rms_lin) / (mean_rms + 1e-12))
        return {
            "clip_ratio": round(clip_ratio, 6),
            "rms_dbfs_median": round(median_db, 3),
            "energy_cv": round(energy_cv, 6),
            "noise_floor_dbfs": round(noise_floor, 3),
            "snr_est_db": round(snr, 3),
            "speech_active_ratio": round(speech_active_ratio, 6),
        }
    except Exception:
        return None


def audio_features_from_samples(samples: Any, sample_rate: int = 16000) -> dict[str, Any] | None:
    """Analyze an existing float sample array (used by tests and unit callers)."""
    return extract_audio_features(samples, sample_rate=sample_rate)


def relative_rank_penalties(
    values: Sequence[float | None],
    *,
    higher_is_better: bool = True,
    min_spread: float = 1e-12,
) -> list[float]:
    """Return 0..1 penalties within one group: best=0, worst=1.

    Missing values are neutral (0); ties share the same normalized position.
    A group whose spread is within ``min_spread`` has zero relative penalty.
    """
    numeric = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(float(v))]
    if len(numeric) < 2:
        return [0.0 for _ in values]
    lo, hi = min(numeric), max(numeric)
    if hi - lo <= max(1e-12, float(min_spread)):
        return [0.0 for _ in values]
    out: list[float] = []
    for value in values:
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
            out.append(0.0)
            continue
        pos = (float(value) - lo) / (hi - lo)
        out.append(round(1.0 - pos if higher_is_better else pos, 6))
    return out


__all__ = [
    "CLIP_THRESHOLD",
    "FILLER_WORDS",
    "LONG_PAUSE_S",
    "audio_features_from_samples",
    "extract_audio_features",
    "extract_take_text_features",
    "extract_text_features",
    "normalize_token",
    "relative_rank_penalties",
]
