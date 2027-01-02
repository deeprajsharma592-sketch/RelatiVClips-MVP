"""Phase 2.5 — Visual- & Audio-Aware Narrative Cut Engine (Best-Take Selection & Mistake Removal).

Turns raw multi-take recordings OR a single rough recording (with stumbles,
abandoned starts, repeated takes, dead air, and camera-stop lean-ins) into a
clean, continuous narrative base cut while preserving:
  - meaningful rhetorical pauses and anticipation beats,
  - expressive speaker gestures and product visibility,
  - exact original wording and smooth click-free audio continuity,
  - lossless bidirectional source-to-cut timestamp mapping for Phase 3 & undo.

Pure Python standard library + optional NumPy + FFmpeg/ffprobe (zero heavy local models).
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

try:
    import numpy as _np
except ImportError:  # pragma: no cover - optional for visual cue scoring
    _np = None  # type: ignore[assignment]

SCHEMA_VERSION = "1.0"

# Pause discipline: preserve natural rhetorical breaths; only compress dead air.
NATURAL_PAUSE_MAX_SEC = 0.58
DEAD_AIR_COMPRESS_THRESHOLD_SEC = 0.80
MIN_DEAD_AIR_SAVINGS_SEC = 0.35
COMPRESSED_BREATH_SEC = 0.28
SPLICE_PRE_PAD_SEC = 0.12
SPLICE_POST_PAD_SEC = 0.18
AUDIO_XFADE_SEC = 0.022

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "because", "been", "but", "by",
    "do", "does", "for", "from", "get", "gets", "got", "has", "have", "he",
    "her", "here", "him", "his", "how", "i", "if", "in", "into", "is", "it",
    "its", "just", "me", "my", "no", "not", "of", "on", "or", "our", "out",
    "so", "that", "thats", "the", "their", "them", "then", "there", "these",
    "they", "this", "to", "too", "up", "us", "was", "we", "were", "what",
    "when", "where", "which", "who", "will", "with", "you", "your",
})

_FILLER_TOKENS = frozenset({"uh", "um", "umm", "uhh", "er", "erm", "hmm", "hm"})

_RETAKE_PHRASES = (
    re.compile(r"\b(?:sorry|oops|wait)\s+(?:let\s+me|i\s+messed|start\s+over|again|redo)\b", re.I),
    re.compile(r"\b(?:take\s+(?:one|two|three|four|1|2|3|4)|one\s+more\s+time|from\s+the\s+top)\b", re.I),
    re.compile(r"\b(?:mic|microphone)\s+(?:test|check)\b", re.I),
)

# Common spoken grammar/stumble artifacts (e.g., "without and distribution", "an hobby")
_STUMBLE_BIGRAMS = frozenset({
    ("without", "and"),
    ("and", "without"),
    ("with", "and"),
    ("an", "hobby"),
    ("a", "entire"),
    ("the", "the"),
    ("a", "a"),
    ("is", "is"),
    ("to", "to"),
    ("of", "of"),
    ("and", "and"),
    ("that", "that"),
})

_SIGNOFF_RE = re.compile(
    r"\b(?:thanks?\s+(?:so\s+much\s+)?for\s+(?:watching|listening)|"
    r"thank\s+you(?:\s+for\s+(?:watching|listening))?|"
    r"see\s+you\s+next\s+time|let'?s\s+go)\b",
    re.IGNORECASE,
)

_OPENING_CUE_RE = re.compile(
    r"^(?:you\s+have|have\s+you|imagine|what\s+if|so\s+this\s+is|i\s+am\s+here|"
    r"today|did\s+you\s+know|most\s+people|everyone\s+thinks|here'?s\s+why)\b",
    re.IGNORECASE,
)

_CLOSING_CUE_RE = re.compile(
    r"\b(?:so\s+don'?t\s+just|thanks?\s+for\s+watching|thank\s+you\s+for\s+watching|"
    r"in\s+conclusion|the\s+bottom\s+line|let'?s\s+go)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WordToken:
    word: str
    norm: str
    start: float
    end: float
    source_id: str = ""


@dataclass(frozen=True)
class VisualCueSummary:
    """Lightweight deterministic visual metrics extracted from sampled video frames."""

    sharpness_mean: float = 0.0
    sharpness_opening: float = 0.0
    sharpness_tail: float = 0.0
    gesture_activity: float = 0.0
    camera_shake: float = 0.0
    opening_blur_end_sec: float = 0.0
    tail_lean_in_start_sec: Optional[float] = None
    width: int = 0
    height: int = 0
    rotation: int = 0
    duration: float = 0.0


@dataclass(frozen=True)
class AudioCueSummary:
    """Adaptive RMS speech envelope metrics (robust to bedroom/fan noise floors)."""

    noise_floor_db: float = -40.0
    speech_peak_db: float = -12.0
    snr_db: float = 20.0
    speech_start_sec: float = 0.0
    speech_end_sec: float = 0.0
    dead_lead_sec: float = 0.0
    dead_tail_sec: float = 0.0
    silent_spans: Tuple[Tuple[float, float], ...] = ()


@dataclass(frozen=True)
class TakeInput:
    """One raw recording take with its word-level transcript."""

    source_id: str
    video_path: str
    words: Tuple[WordToken, ...]
    duration: float
    order_index: int = 0
    visual_cues: Optional[VisualCueSummary] = None
    audio_cues: Optional[AudioCueSummary] = None


@dataclass(frozen=True)
class TakeScoreBreakdown:
    source_id: str
    cluster_id: str
    text: str
    word_count: int
    speech_duration: float
    completeness: float
    fluency: float
    wording: float
    visual: float
    audio: float
    recency: float
    total: float
    selected: bool
    stumbles: Tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class CutSpan:
    """One continuous slice from a raw recording placed onto the assembled narrative cut."""

    span_id: str
    source_id: str
    source_path: str
    source_start: float
    source_end: float
    cut_start: float
    cut_end: float
    reason: str = ""
    kept_pauses: Tuple[Dict[str, float], ...] = ()
    removed_reasons: Tuple[str, ...] = ()

    @property
    def duration(self) -> float:
        return max(0.0, self.source_end - self.source_start)


@dataclass(frozen=True)
class AlignedWord:
    """Word token preserving both cut-relative AND original raw-source timestamps."""

    word: str
    start: float
    end: float
    source_id: str
    source_start: float
    source_end: float
    span_id: str


@dataclass(frozen=True)
class SourceCutMap:
    """Bidirectional mapping between raw source takes and the assembled narrative cut."""

    version: str = SCHEMA_VERSION
    total_raw_duration: float = 0.0
    cut_duration: float = 0.0
    spans: Tuple[CutSpan, ...] = ()
    words: Tuple[AlignedWord, ...] = ()
    decisions: Tuple[Dict[str, Any], ...] = ()
    rejected_takes: Tuple[Dict[str, Any], ...] = ()

    def cut_to_source(self, cut_t: float) -> Optional[Tuple[str, float]]:
        """Map a timestamp on the assembled cut back to (source_id, source_t)."""
        for sp in self.spans:
            if sp.cut_start - 1e-4 <= cut_t <= sp.cut_end + 1e-4:
                offset = max(0.0, min(sp.duration, cut_t - sp.cut_start))
                return (sp.source_id, round(sp.source_start + offset, 4))
        return None

    def source_to_cut(self, source_id: str, source_t: float) -> Optional[float]:
        """Map a timestamp inside a raw source recording onto the assembled cut (or None if dropped)."""
        for sp in self.spans:
            if sp.source_id == source_id and sp.source_start - 1e-4 <= source_t <= sp.source_end + 1e-4:
                offset = max(0.0, min(sp.duration, source_t - sp.source_start))
                return round(sp.cut_start + offset, 4)
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "total_raw_duration": round(self.total_raw_duration, 4),
            "cut_duration": round(self.cut_duration, 4),
            "time_saved_sec": round(max(0.0, self.total_raw_duration - self.cut_duration), 4),
            "spans": [asdict(s) for s in self.spans],
            "words": [asdict(w) for w in self.words],
            "decisions": list(self.decisions),
            "rejected_takes": list(self.rejected_takes),
        }

    def to_transcript_dict(self, language: str = "en") -> Dict[str, Any]:
        """Emit standard RelatiV transcript dict with embedded source_map for Phase 3."""
        segments = []
        for sp in self.spans:
            sp_words = [w for w in self.words if w.span_id == sp.span_id]
            if not sp_words:
                continue
            segments.append({
                "start": sp_words[0].start,
                "end": sp_words[-1].end,
                "text": " ".join(w.word for w in sp_words),
                "source_id": sp.source_id,
                "source_start": round(sp.source_start, 4),
                "source_end": round(sp.source_end, 4),
                "words": [asdict(w) for w in sp_words],
            })
        return {
            "language": language,
            "duration_s": round(self.cut_duration, 4),
            "text": " ".join(s["text"] for s in segments),
            "segments": segments,
            "source_map": self.to_dict(),
        }


# ---------------------------------------------------------------------------
# Binary Resolution & Transcript Loading
# ---------------------------------------------------------------------------


def _bin(name: str, env_var: str) -> str:
    val = os.getenv(env_var, "").strip()
    if val:
        return val
    return shutil.which(name) or name


def _norm_token(text: str) -> str:
    return re.sub(r"[^\w]", "", str(text or "").casefold())


def load_whisper_words(
    transcript_or_path: str | Path | Mapping[str, Any] | Sequence[Mapping[str, Any]],
    *,
    source_id: str = "",
) -> List[WordToken]:
    """Parse Whisper.cpp JSON, faster-whisper segments, or raw word lists into WordTokens."""
    if isinstance(transcript_or_path, (str, Path)):
        raw = json.loads(Path(transcript_or_path).read_text(encoding="utf-8"))
    else:
        raw = transcript_or_path

    tokens: List[WordToken] = []

    def _push(word: Any, start: Any, end: Any) -> None:
        txt = str(word or "").strip()
        if not txt or (txt.startswith("[") and txt.endswith("]")):
            return
        try:
            a, b = float(start), float(end)
        except (TypeError, ValueError):
            return
        if not (math.isfinite(a) and math.isfinite(b)) or a < 0.0:
            return
        if b < a:
            b = a
        # Split multi-word whisper.cpp chunks evenly if needed
        parts = txt.split()
        if len(parts) == 1:
            norm = _norm_token(parts[0])
            if norm:
                tokens.append(WordToken(word=parts[0], norm=norm, start=a, end=max(b, a + 0.02), source_id=source_id))
        else:
            step = max(0.02, (b - a) / len(parts))
            for k, part in enumerate(parts):
                norm = _norm_token(part)
                if norm:
                    t0 = a + k * step
                    t1 = a + (k + 1) * step
                    tokens.append(WordToken(word=part, norm=norm, start=t0, end=t1, source_id=source_id))

    if isinstance(raw, Mapping):
        if "transcription" in raw and isinstance(raw["transcription"], list):
            for entry in raw["transcription"]:
                if not isinstance(entry, Mapping):
                    continue
                offs = entry.get("offsets") or {}
                t0 = float(offs.get("from", 0.0)) / 1000.0
                t1 = float(offs.get("to", 0.0)) / 1000.0
                _push(entry.get("text", ""), t0, t1)
        elif "segments" in raw and isinstance(raw["segments"], list):
            for seg in raw["segments"]:
                if not isinstance(seg, Mapping):
                    continue
                wlist = seg.get("words") or []
                if wlist:
                    for w in wlist:
                        _push(w.get("word") or w.get("text") or w.get("w"), w.get("start"), w.get("end"))
                else:
                    _push(seg.get("text", ""), seg.get("start", 0.0), seg.get("end", 0.0))
        elif "words" in raw and isinstance(raw["words"], list):
            for w in raw["words"]:
                _push(w.get("word") or w.get("text") or w.get("w"), w.get("start"), w.get("end"))
    elif isinstance(raw, Sequence):
        for w in raw:
            if isinstance(w, Mapping):
                _push(w.get("word") or w.get("text") or w.get("w"), w.get("start"), w.get("end"))

    tokens.sort(key=lambda t: (t.start, t.end))
    return tokens


# ---------------------------------------------------------------------------
# Lightweight Audio & Visual Cue Analyzers (Zero Heavy Models)
# ---------------------------------------------------------------------------


def probe_media_geometry(video_path: str | Path) -> Tuple[int, int, int, float]:
    """Return (display_width, display_height, rotation_deg, duration_sec)."""
    ffprobe = _bin("ffprobe", "FFPROBE_PATH")
    raw = subprocess.check_output(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(video_path)],
        text=True,
        timeout=20,
    )
    info = json.loads(raw)
    vs = next((s for s in (info.get("streams") or []) if s.get("codec_type") == "video"), None)
    if vs is None:
        raise RuntimeError(f"No video stream in {video_path}")
    w, h = int(vs["width"]), int(vs["height"])
    rot = 0
    tags = vs.get("tags") or {}
    if tags.get("rotate") is not None:
        try:
            rot = int(round(float(tags["rotate"])))
        except (TypeError, ValueError):
            rot = 0
    if rot == 0:
        for sd in vs.get("side_data_list") or []:
            if isinstance(sd, Mapping) and sd.get("rotation") is not None:
                try:
                    rot = int(round(float(sd["rotation"])))
                    break
                except (TypeError, ValueError):
                    pass
    if abs(rot) % 180 == 90:
        w, h = h, w
    dur = float((info.get("format") or {}).get("duration") or vs.get("duration") or 0.0)
    return (w, h, rot, dur)


def analyze_audio_cues(video_path: str | Path, *, duration: Optional[float] = None) -> AudioCueSummary:
    """Compute adaptive-noise-floor speech envelope & silence regions from 8kHz mono PCM."""
    ffmpeg = _bin("ffmpeg", "FFMPEG_PATH")
    sr = 8000
    win_sec = 0.05  # 50ms windows
    win_samples = int(sr * win_sec)
    try:
        pcm = subprocess.check_output(
            [
                ffmpeg, "-nostdin", "-v", "error",
                "-i", str(video_path),
                "-vn", "-ac", "1", "-ar", str(sr),
                "-f", "s16le", "-",
            ],
            timeout=30,
        )
    except Exception:
        dur = float(duration or 0.0)
        return AudioCueSummary(speech_start_sec=0.0, speech_end_sec=dur)

    total_samples = len(pcm) // 2
    if total_samples < win_samples:
        dur = float(duration or (total_samples / sr))
        return AudioCueSummary(speech_start_sec=0.0, speech_end_sec=dur)

    dur = float(duration or (total_samples / sr))
    n_wins = total_samples // win_samples
    dbs: List[float] = []
    if _np is not None:
        arr = _np.frombuffer(pcm[: n_wins * win_samples * 2], dtype=_np.int16).astype(_np.float32) / 32768.0
        blocks = arr.reshape(n_wins, win_samples)
        rms = _np.sqrt(_np.mean(blocks * blocks, axis=1) + 1e-12)
        dbs = (20.0 * _np.log10(rms)).tolist()
    else:
        for i in range(n_wins):
            chunk = struct.unpack_from(f"<{win_samples}h", pcm, i * win_samples * 2)
            mean_sq = sum((s / 32768.0) ** 2 for s in chunk) / win_samples
            dbs.append(20.0 * math.log10(math.sqrt(mean_sq) + 1e-12))

    sorted_dbs = sorted(dbs)
    noise_floor = sorted_dbs[max(0, int(len(sorted_dbs) * 0.12))]
    speech_peak = sorted_dbs[min(len(sorted_dbs) - 1, int(len(sorted_dbs) * 0.94))]
    snr = max(0.0, speech_peak - noise_floor)
    # Adaptive speech threshold: 7 dB above room floor, bounded below speech peak
    thresh = min(speech_peak - 5.0, max(noise_floor + 6.5, -38.0))

    active = [db >= thresh for db in dbs]
    # Collect silent spans >= 0.30s
    silent_spans: List[Tuple[float, float]] = []
    run_start: Optional[int] = None
    for idx, is_speech in enumerate(active):
        if not is_speech:
            if run_start is None:
                run_start = idx
        else:
            if run_start is not None:
                t0, t1 = run_start * win_sec, idx * win_sec
                if (t1 - t0) >= 0.30:
                    silent_spans.append((round(t0, 3), round(t1, 3)))
                run_start = None
    if run_start is not None:
        t0, t1 = run_start * win_sec, n_wins * win_sec
        if (t1 - t0) >= 0.30:
            silent_spans.append((round(t0, 3), round(t1, 3)))

    active_indices = [i for i, flag in enumerate(active) if flag]
    if active_indices:
        sp_start = round(active_indices[0] * win_sec, 3)
        sp_end = round(min(dur, (active_indices[-1] + 1) * win_sec), 3)
    else:
        sp_start, sp_end = 0.0, dur

    return AudioCueSummary(
        noise_floor_db=round(noise_floor, 2),
        speech_peak_db=round(speech_peak, 2),
        snr_db=round(snr, 2),
        speech_start_sec=sp_start,
        speech_end_sec=sp_end,
        dead_lead_sec=round(max(0.0, sp_start), 3),
        dead_tail_sec=round(max(0.0, dur - sp_end), 3),
        silent_spans=tuple(silent_spans),
    )


def analyze_visual_cues(video_path: str | Path, *, sample_fps: float = 2.0) -> VisualCueSummary:
    """Fast 2-fps visual stability, sharpness, gesture, opening-blur, and tail-lean-in cues."""
    w, h, rot, dur = probe_media_geometry(video_path)
    if _np is None or dur <= 0.1:
        return VisualCueSummary(width=w, height=h, rotation=rot, duration=dur)

    ffmpeg = _bin("ffmpeg", "FFMPEG_PATH")
    sw = 160
    sh = max(90, int(round(sw * h / max(1, w))) // 2 * 2)
    try:
        raw = subprocess.check_output(
            [
                ffmpeg, "-nostdin", "-v", "error",
                "-i", str(video_path),
                "-vf", f"fps={sample_fps},scale={sw}:{sh},format=gray",
                "-f", "rawvideo", "-",
            ],
            timeout=25,
        )
    except Exception:
        return VisualCueSummary(width=w, height=h, rotation=rot, duration=dur)

    frame_size = sw * sh
    n_frames = len(raw) // frame_size
    if n_frames < 2:
        return VisualCueSummary(width=w, height=h, rotation=rot, duration=dur)

    frames = _np.frombuffer(raw[: n_frames * frame_size], dtype=_np.uint8).reshape(n_frames, sh, sw).astype(_np.float32)

    # Sharpness per frame via 2D discrete Laplacian variance
    lap = (
        frames[:, :-2, 1:-1] + frames[:, 2:, 1:-1] +
        frames[:, 1:-1, :-2] + frames[:, 1:-1, 2:] -
        4.0 * frames[:, 1:-1, 1:-1]
    )
    sharp = _np.var(lap, axis=(1, 2))
    sharp_mean = float(_np.mean(sharp))
    sharp_med = float(_np.median(sharp))

    # Frame-to-frame motion: split into border (camera shake) vs lower-center torso (hand gestures!)
    diffs = _np.abs(frames[1:] - frames[:-1])
    border_motion = float(_np.mean(diffs[:, : max(8, sh // 6), :]))
    torso_y0, torso_y1 = int(sh * 0.45), int(sh * 0.95)
    torso_x0, torso_x1 = int(sw * 0.15), int(sw * 0.85)
    torso_diff = _np.mean(diffs[:, torso_y0:torso_y1, torso_x0:torso_x1], axis=(1, 2))
    full_diff = _np.mean(diffs, axis=(1, 2))
    gesture_activity = float(_np.mean(_np.maximum(0.0, torso_diff - border_motion * 0.6)))

    # Detect opening motion blur (first <= 1.0s significantly softer OR huge initial camera jolt)
    opening_blur_end = 0.0
    for idx in range(min(3, n_frames - 1)):
        if sharp[idx] < sharp_med * 0.52 or (idx < len(full_diff) and full_diff[idx] > max(18.0, float(_np.median(full_diff)) * 3.2)):
            opening_blur_end = round((idx + 1) / sample_fps, 2)
        else:
            break

    # Detect camera-stop lean-in in final 1.2s (sharp spike in full-frame motion near end)
    tail_lean_start: Optional[float] = None
    med_motion = float(_np.median(full_diff)) + 1e-3
    for idx in range(len(full_diff) - 1, max(0, len(full_diff) - 4), -1):
        t_sec = (idx + 1) / sample_fps
        if dur - t_sec <= 1.25 and full_diff[idx] > max(16.0, med_motion * 2.8):
            tail_lean_start = round(max(0.0, t_sec - 0.15), 2)
        else:
            break

    return VisualCueSummary(
        sharpness_mean=round(sharp_mean, 2),
        sharpness_opening=round(float(sharp[0]), 2),
        sharpness_tail=round(float(sharp[-1]), 2),
        gesture_activity=round(gesture_activity, 3),
        camera_shake=round(border_motion, 3),
        opening_blur_end_sec=opening_blur_end,
        tail_lean_in_start_sec=tail_lean_start,
        width=w,
        height=h,
        rotation=rot,
        duration=round(dur, 4),
    )


# ---------------------------------------------------------------------------
# Multi-Take Clustering, Mistake Detection & Scoring
# ---------------------------------------------------------------------------


def _content_words(words: Sequence[WordToken]) -> List[str]:
    return [w.norm for w in words if w.norm and w.norm not in _STOPWORDS and w.norm not in _FILLER_TOKENS]


def _take_similarity(a: Sequence[WordToken], b: Sequence[WordToken]) -> float:
    """Fuzzy textual similarity combining content-word overlap and prefix alignment."""
    na_all = [w.norm for w in a if w.norm]
    nb_all = [w.norm for w in b if w.norm]
    if not na_all or not nb_all:
        return 0.0
    shorter, longer = (na_all, nb_all) if len(na_all) <= len(nb_all) else (nb_all, na_all)
    # Unmistakable abandoned prefix start (e.g. "You have a great" -> "You have a great business idea...")
    if len(shorter) >= 3 and longer[: len(shorter)] == shorter:
        return 0.90

    ca = _content_words(a)
    cb = _content_words(b)
    if not ca or not cb:
        return 0.0
    sa, sb = set(ca), set(cb)
    # Overlap coefficient catches abandoned half-takes (e.g. 4.src is a clean prefix of 8.src!)
    overlap = len(sa & sb) / float(max(1, min(len(sa), len(sb))))
    jaccard = len(sa & sb) / float(max(1, len(sa | sb)))
    # Prefix overlap on first 5 normalized tokens (strongest signal of a restarted take)
    na = na_all[:6]
    nb = nb_all[:6]
    prefix_ratio = SequenceMatcher(None, na, nb).ratio()
    seq_ratio = SequenceMatcher(None, ca, cb).ratio()
    # Guard against tiny 1–2 word fragments falsely merging into unrelated long takes
    if min(len(ca), len(cb)) <= 2 and jaccard < 0.45:
        return jaccard
    return max(
        0.55 * overlap + 0.45 * prefix_ratio,
        0.60 * seq_ratio + 0.40 * jaccard,
    )


def _detect_take_stumbles(words: Sequence[WordToken], cluster_takes: Sequence[TakeInput]) -> List[str]:
    """Identify spoken stumbles, fillers, abandoned endings, and dropped words vs. peer takes."""
    stumbles: List[str] = []
    norms = [w.norm for w in words]
    raw_text = " ".join(w.word for w in words)

    for pat in _RETAKE_PHRASES:
        if pat.search(raw_text):
            stumbles.append("explicit_retake_marker")

    # Filler words
    fillers = [w.norm for w in words if w.norm in _FILLER_TOKENS]
    if fillers:
        stumbles.append(f"fillers:{len(fillers)}")

    # Immediate word repeats or awkward stumble bigrams
    for i in range(len(norms) - 1):
        pair = (norms[i], norms[i + 1])
        if pair in _STUMBLE_BIGRAMS:
            stumbles.append(f"stumble:{pair[0]}_{pair[1]}")

    # Long awkward mid-sentence word gaps (>0.65s between words in a short talking-head take)
    for i in range(len(words) - 1):
        gap = words[i + 1].start - words[i].end
        if gap > 0.65:
            # Allow natural breath right before a sign-off
            next_phrase = " ".join(w.word for w in words[i + 1 : i + 4])
            if not _SIGNOFF_RE.search(next_phrase):
                stumbles.append(f"hesitation_gap:{gap:.2f}s")

    # Peer-comparison dropped-word check: if majority of peer takes in this cluster contain a
    # short connector ("in", "a", "the") between two adjacent words present here, flag skipped word.
    # Guard against simple word-order transpositions (e.g. "just isn't" vs "isn't just").
    if len(cluster_takes) >= 3 and len(norms) >= 6:
        for i in range(len(norms) - 1):
            left_w, right_w = norms[i], norms[i + 1]
            local_window = set(norms[max(0, i - 2) : min(len(norms), i + 4)])
            bridge_hits = 0
            for peer in cluster_takes:
                p_norms = [w.norm for w in peer.words]
                for j in range(len(p_norms) - 2):
                    bridge = p_norms[j + 1]
                    if (
                        p_norms[j] == left_w
                        and p_norms[j + 2] == right_w
                        and bridge != left_w
                        and bridge not in local_window
                    ):
                        bridge_hits += 1
                        break
            if bridge_hits >= max(2, len(cluster_takes) // 2):
                stumbles.append(f"dropped_word_between:{left_w}_{right_w}")

    return stumbles


def _cluster_takes(takes: Sequence[TakeInput], threshold: float = 0.62) -> List[List[TakeInput]]:
    """Group multi-take recordings that cover the same story beat."""
    clusters: List[List[TakeInput]] = []
    for take in takes:
        best_idx = -1
        best_sim = 0.0
        for idx, group in enumerate(clusters):
            # Compare against longest (most complete) take in cluster and first take
            reps = [max(group, key=lambda t: len(t.words)), group[0]]
            sim = max(_take_similarity(take.words, rep.words) for rep in reps)
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx >= 0 and best_sim >= threshold:
            clusters[best_idx].append(take)
        else:
            clusters.append([take])
    return clusters


def _cluster_narrative_rank(cluster: Sequence[TakeInput]) -> Tuple[int, int]:
    """Order story beat clusters: opening hook -> middle explanation -> closing/sign-off."""
    rep = max(cluster, key=lambda t: len(t.words))
    txt = " ".join(w.word for w in rep.words).strip()
    min_order = min(t.order_index for t in cluster)
    if _OPENING_CUE_RE.search(txt) and not _CLOSING_CUE_RE.search(txt):
        return (0, min_order)
    if _CLOSING_CUE_RE.search(txt):
        return (2, min_order)
    return (1, min_order)


def _trim_take_bounds(take: TakeInput) -> Tuple[float, float, List[str], List[Dict[str, float]]]:
    """Compute clean (start, end) slice for a selected take, trimming dead air & lean-ins while keeping pauses."""
    removed: List[str] = []
    kept_pauses: List[Dict[str, float]] = []
    dur = float(take.duration)
    if not take.words:
        return (0.0, dur, removed, kept_pauses)

    first_w = take.words[0]
    last_w = take.words[-1]

    # Start bound: trim dead lead-in / opening motion blur without clipping first syllable
    start = max(0.0, first_w.start - SPLICE_PRE_PAD_SEC)
    if take.audio_cues is not None and take.audio_cues.speech_start_sec > first_w.start + 0.18:
        # Whisper sometimes anchors first word at 0.00 during silence
        start = max(start, take.audio_cues.speech_start_sec - 0.10)
        removed.append(f"trimmed_dead_lead_in:{start:.2f}s")
    if take.visual_cues is not None and take.visual_cues.opening_blur_end_sec > start:
        # Only trim opening blur if it doesn't clip deep into spoken words
        if take.visual_cues.opening_blur_end_sec <= first_w.end + 0.15:
            start = max(start, take.visual_cues.opening_blur_end_sec)
            removed.append(f"trimmed_opening_blur:{start:.2f}s")

    # End bound: clamp Whisper's stretched final word against real acoustic tail, post-speech
    # stop-button clicks, and camera-stop lean-ins without clipping active final syllables.
    word_end = last_w.end
    post_speech_silence: Optional[Tuple[float, float]] = None
    if take.audio_cues is not None:
        for s0, s1 in take.audio_cues.silent_spans:
            if s0 >= max(0.0, last_w.start - 0.05) and (s1 - s0) >= 0.45:
                post_speech_silence = (s0, s1)
                break

    if post_speech_silence is not None and (last_w.end - last_w.start > 0.85 or post_speech_silence[0] < word_end):
        # Speech genuinely ended at post_speech_silence[0]; ignore later stop-button clicks
        word_end = min(word_end, max(last_w.start + 0.15, post_speech_silence[0]))
        removed.append(f"trimmed_post_speech_silence_and_click:{post_speech_silence[0]:.2f}s")
    elif last_w.end - last_w.start > 1.05:
        # Whisper absorbed trailing silence into the last word! Use audio envelope when available.
        if take.audio_cues is not None and take.audio_cues.speech_end_sec > last_w.start + 0.15:
            word_end = min(word_end, take.audio_cues.speech_end_sec)
            removed.append("clamped_whisper_stretched_tail_word")
        else:
            word_end = min(word_end, last_w.start + 0.72)
            removed.append("clamped_long_tail_word")

    end = min(dur, word_end + SPLICE_POST_PAD_SEC)
    if take.audio_cues is not None and take.audio_cues.dead_tail_sec > 0.45:
        audio_cap = min(dur, take.audio_cues.speech_end_sec + 0.22)
        if audio_cap > last_w.start + 0.25 and audio_cap < end:
            removed.append(f"trimmed_dead_tail:{dur - audio_cap:.2f}s")
            end = audio_cap
    if take.visual_cues is not None and take.visual_cues.tail_lean_in_start_sec is not None:
        # Protect active final-word vocal decay (e.g. emphatic "Let's go!") before trimming lean-in
        safe_lean_floor = min(dur, max(last_w.start + 0.22, word_end + 0.26))
        lean = max(take.visual_cues.tail_lean_in_start_sec, safe_lean_floor)
        if lean < end - 0.05:
            removed.append(f"trimmed_camera_stop_lean_in:{lean:.2f}s")
            end = lean

    # Record meaningful rhetorical pauses preserved inside this take
    if take.audio_cues is not None:
        for s0, s1 in take.audio_cues.silent_spans:
            if start < s0 and s1 < end and 0.18 <= (s1 - s0) <= NATURAL_PAUSE_MAX_SEC:
                kept_pauses.append({"start": round(s0, 3), "end": round(s1, 3), "duration": round(s1 - s0, 3)})

    if end <= start + 0.25:
        return (0.0, dur, removed, kept_pauses)
    return (round(start, 4), round(end, 4), removed, kept_pauses)


def score_and_select_multi_takes(
    takes: Sequence[TakeInput],
    *,
    drop_orphan_fragments: bool = True,
) -> Tuple[SourceCutMap, List[TakeScoreBreakdown]]:
    """Cluster raw multi-take recordings, score every take, and assemble the best narrative cut."""
    if not takes:
        return (SourceCutMap(), [])

    clusters = _cluster_takes(takes)
    # Sort clusters into narrative story order (opening -> body -> closing)
    clusters.sort(key=_cluster_narrative_rank)

    # Pre-check whether another cluster already carries a full closing sign-off
    has_full_closing = any(
        len(max(c, key=lambda t: len(t.words)).words) >= 8
        and _SIGNOFF_RE.search(" ".join(w.word for w in max(c, key=lambda t: len(t.words)).words))
        for c in clusters
    )

    all_scores: List[TakeScoreBreakdown] = []
    chosen_takes: List[Tuple[str, TakeInput, TakeScoreBreakdown]] = []
    rejected_records: List[Dict[str, Any]] = []

    for c_idx, cluster in enumerate(clusters):
        cid = f"beat_group_{c_idx + 1}"
        max_words = max((len(t.words) for t in cluster), default=1)
        max_content = max((len(_content_words(t.words)) for t in cluster), default=1)
        rep_text = " ".join(w.word for w in max(cluster, key=lambda t: len(t.words)).words)

        # Reject stray 1-3 word orphan fragments (e.g., stray "Thank you." clip when a full closing exists)
        if drop_orphan_fragments and max_words <= 3 and len(clusters) >= 2:
            if has_full_closing or _SIGNOFF_RE.search(rep_text) or max_words <= 2:
                for t in cluster:
                    rec = {
                        "source_id": t.source_id,
                        "cluster_id": cid,
                        "text": " ".join(w.word for w in t.words),
                        "reason": f"orphan_fragment ({len(t.words)} words; superseded by full story beats)",
                    }
                    rejected_records.append(rec)
                    all_scores.append(TakeScoreBreakdown(
                        source_id=t.source_id, cluster_id=cid, text=rec["text"],
                        word_count=len(t.words), speech_duration=0.0,
                        completeness=0.0, fluency=0.0, wording=0.0, visual=0.0, audio=0.0, recency=0.0,
                        total=0.0, selected=False, reason=rec["reason"],
                    ))
                continue

        # Score each candidate in this cluster
        max_sharp = max((t.visual_cues.sharpness_mean for t in cluster if t.visual_cues), default=1.0) or 1.0
        max_gest = max((t.visual_cues.gesture_activity for t in cluster if t.visual_cues), default=1.0) or 1.0
        min_order = min(t.order_index for t in cluster)
        order_span = max(1, max(t.order_index for t in cluster) - min_order)

        scored: List[Tuple[TakeInput, TakeScoreBreakdown]] = []
        for t in cluster:
            txt = " ".join(w.word for w in t.words)
            wc = len(t.words)
            cc = len(_content_words(t.words))
            stumbles = _detect_take_stumbles(t.words, cluster)

            # 1. Completeness (0..40): strongly penalize abandoned half-takes (<72% of cluster content)
            content_ratio = cc / float(max(1, max_content))
            word_ratio = wc / float(max(1, max_words))
            comp_raw = 0.6 * content_ratio + 0.4 * word_ratio
            completeness = round(40.0 * (comp_raw ** 1.8), 2)
            if comp_raw < 0.72:
                completeness = round(completeness * 0.45, 2)

            # 2. Fluency (0..26): penalize stumbles, skipped words, fillers, long pauses
            fluency = 26.0
            for st in stumbles:
                if st.startswith("explicit_retake"):
                    fluency -= 20.0
                elif st.startswith("stumble:"):
                    fluency -= 7.5
                elif st.startswith("dropped_word"):
                    fluency -= 8.0
                elif st.startswith("hesitation_gap"):
                    fluency -= 6.5
                elif st.startswith("fillers"):
                    fluency -= 4.0
            fluency = round(max(0.0, fluency), 2)

            # 3. Wording & pacing (0..12)
            sp_dur = max(0.25, (t.words[-1].end - t.words[0].start) if t.words else t.duration)
            if t.audio_cues and t.audio_cues.speech_end_sec > t.audio_cues.speech_start_sec + 0.3:
                sp_dur = min(sp_dur, t.audio_cues.speech_end_sec - t.audio_cues.speech_start_sec)
            wps = wc / max(0.3, sp_dur)
            # Sweet spot for crisp talking-head delivery: 2.3..3.8 words/sec
            pace_penalty = abs(wps - 3.0) * 2.2
            wording = round(max(0.0, 10.0 - pace_penalty), 2)
            if _SIGNOFF_RE.search(txt) and _CLOSING_CUE_RE.search(rep_text):
                wording = round(wording + 2.0, 2)

            # 4. Visual & gesture cues (0..12)
            if t.visual_cues is not None:
                sharp_norm = min(1.0, t.visual_cues.sharpness_mean / max_sharp)
                gest_norm = min(1.0, t.visual_cues.gesture_activity / max_gest)
                shake_pen = min(4.0, max(0.0, (t.visual_cues.camera_shake - 6.0) * 0.5))
                visual = round(max(0.0, 5.5 * sharp_norm + 6.5 * gest_norm - shake_pen), 2)
            else:
                visual = 6.0

            # 5. Audio continuity & clean tail (0..6)
            if t.audio_cues is not None:
                snr_score = min(4.0, t.audio_cues.snr_db / 5.0)
                tail_pen = min(2.5, max(0.0, (t.audio_cues.dead_tail_sec - 1.5) * 0.5))
                audio = round(max(0.0, snr_score + 2.0 - tail_pen), 2)
            else:
                audio = 4.0

            # 6. Mild recency tie-breaker (0..4) — creators usually refine delivery on later takes
            recency = round(4.0 * ((t.order_index - min_order) / float(order_span)), 2) if len(cluster) > 1 else 0.0

            total = round(completeness + fluency + wording + visual + audio + recency, 2)
            reasons: List[str] = []
            if comp_raw < 0.72:
                reasons.append(f"abandoned/incomplete ({int(comp_raw * 100)}% of beat)")
            if stumbles:
                reasons.append("issues: " + ", ".join(stumbles))
            if not reasons:
                reasons.append("complete fluent take")

            scored.append((t, TakeScoreBreakdown(
                source_id=t.source_id, cluster_id=cid, text=txt, word_count=wc,
                speech_duration=round(sp_dur, 2),
                completeness=completeness, fluency=fluency, wording=wording,
                visual=visual, audio=audio, recency=recency, total=total,
                selected=False, stumbles=tuple(stumbles), reason="; ".join(reasons),
            )))

        scored.sort(key=lambda pair: pair[1].total, reverse=True)
        winner_take, winner_sc = scored[0]
        winner_sc = TakeScoreBreakdown(**{**asdict(winner_sc), "selected": True})
        all_scores.append(winner_sc)
        chosen_takes.append((cid, winner_take, winner_sc))

        for loser_take, loser_sc in scored[1:]:
            all_scores.append(loser_sc)
            rejected_records.append({
                "source_id": loser_take.source_id,
                "cluster_id": cid,
                "text": loser_sc.text,
                "score": loser_sc.total,
                "winner": winner_take.source_id,
                "winner_score": winner_sc.total,
                "reason": loser_sc.reason or f"outscored by {winner_take.source_id}",
            })

    # Build CutSpans + lossless SourceCutMap
    spans: List[CutSpan] = []
    aligned_words: List[AlignedWord] = []
    decisions: List[Dict[str, Any]] = []
    cursor = 0.0

    for idx, (cid, take, sc) in enumerate(chosen_takes):
        s0, s1, trim_notes, kept_pauses = _trim_take_bounds(take)
        span_dur = max(0.1, s1 - s0)
        span_id = f"span_{idx + 1}"
        spans.append(CutSpan(
            span_id=span_id,
            source_id=take.source_id,
            source_path=take.video_path,
            source_start=s0,
            source_end=s1,
            cut_start=round(cursor, 4),
            cut_end=round(cursor + span_dur, 4),
            reason=f"Selected best take in {cid} (score={sc.total:.1f}; {sc.reason})",
            kept_pauses=tuple(kept_pauses),
            removed_reasons=tuple(trim_notes),
        ))
        for w in take.words:
            if w.end < s0 or w.start > s1:
                continue
            ws = max(s0, w.start)
            we = min(s1, max(ws + 0.02, w.end))
            aligned_words.append(AlignedWord(
                word=w.word,
                start=round(ws - s0 + cursor, 4),
                end=round(we - s0 + cursor, 4),
                source_id=take.source_id,
                source_start=round(ws, 4),
                source_end=round(we, 4),
                span_id=span_id,
            ))
        decisions.append({
            "span_id": span_id,
            "cluster_id": cid,
            "selected_source": take.source_id,
            "score": sc.total,
            "breakdown": {
                "completeness": sc.completeness,
                "fluency": sc.fluency,
                "wording": sc.wording,
                "visual": sc.visual,
                "audio": sc.audio,
                "recency": sc.recency,
            },
            "source_window": [s0, s1],
            "cut_window": [round(cursor, 4), round(cursor + span_dur, 4)],
            "trims": trim_notes,
            "kept_pauses": kept_pauses,
            "text": sc.text,
        })
        cursor += span_dur

    total_raw = sum(float(t.duration) for t in takes)
    cut_map = SourceCutMap(
        total_raw_duration=round(total_raw, 4),
        cut_duration=round(cursor, 4),
        spans=tuple(spans),
        words=tuple(aligned_words),
        decisions=tuple(decisions),
        rejected_takes=tuple(rejected_records),
    )
    return (cut_map, all_scores)


# ---------------------------------------------------------------------------
# Single-Recording Mistake, Abandoned-Start & Dead-Air Pruning
# ---------------------------------------------------------------------------


def detect_single_take_drop_indices(words: Sequence[WordToken]) -> Tuple[set[int], List[str]]:
    """Detect mic checks, explicit verbal retakes, exact repeats, AND fuzzy abandoned restarts."""
    n = len(words)
    norms = [w.norm for w in words]
    drop: set[int] = set()
    notes: List[str] = []

    # 1. Mic checks at start
    if norms[:2] in (["mic", "test"], ["mic", "check"], ["microphone", "test"]) or norms[:3] == ["hello", "mic", "test"]:
        k = 3 if norms[0] == "hello" else 2
        while k < n and norms[k] in {"one", "two", "three", "1", "2", "3", "testing"}:
            k += 1
        if n - k >= 4:
            drop.update(range(k))
            notes.append(f"removed_mic_check:0..{k - 1}")

    # Short, complete sentences repeated without a restart pause can be
    # deliberate emphasis. Protect both readings from shifted fuzzy matches.
    emphasis = set()
    for i in range(n):
        for length in range(3, min(6, (n - i) // 2) + 1):
            j, end = i + length, i + 2 * length
            if norms[i:j] != norms[j:end] or len(set(norms[i:j])) < 3:
                continue
            if not all(words[k].word.endswith((".", "!", "?", "।", "。")) for k in (j - 1, end - 1)):
                continue
            if any(w in _FILLER_TOKENS or w in {"sorry", "wait", "oops"} for w in norms[i:j]):
                continue
            if all(words[k].start - words[k - 1].end < 0.35 for k in range(i + 1, end)):
                emphasis.update(range(i, end))

    # 2. Exact contiguous phrase repeats (keep the later take)
    for i in range(n):
        for length in range(min(32, (n - i) // 2), 2, -1):
            if len(set(norms[i : i + length])) >= 3 and norms[i : i + length] == norms[i + length : i + 2 * length]:
                if not emphasis.isdisjoint(range(i, i + length)):
                    continue
                drop.update(range(i, i + length))
                notes.append(f"removed_exact_repeat:{i}..{i + length - 1}")
                break

    # 3. Fuzzy abandoned restarts & full stumbled sentence retakes (3..26 words)
    for i in range(n - 5):
        if i in drop:
            continue
        for span_len in range(3, min(28, n - i - 2)):
            j = i + span_len
            # Restart anchor must start on a real spoken word, sweeping trailing fillers into the dropped start
            if norms[j] in _FILLER_TOKENS or norms[j] in {"sorry", "wait", "oops"}:
                continue
            # Require either a verbal retake token ("wait", "sorry", "uh") OR a >= 0.35s gap OR exact 2-word anchor
            gap = words[j].start - words[j - 1].end
            prefix_a = [w for w in norms[i : min(j, i + 4)] if w not in _FILLER_TOKENS]
            prefix_b = [w for w in norms[j : min(n, j + 4)] if w not in _FILLER_TOKENS]
            if len(prefix_a) >= 2 and len(prefix_b) >= 2 and prefix_a[:2] == prefix_b[:2]:
                # Verify the second attempt continues further or is cleaner (not intentional rhetorical anaphora)
                seg_a = norms[i:j]
                seg_b = norms[j : min(n, j + span_len + 6)]
                sim = SequenceMatcher(None, seg_a, seg_b[: len(seg_a)]).ratio()
                # Also allow content-word overlap for longer full-sentence retakes where a stumbled word shifts alignment
                ca = set(w for w in seg_a if w not in _STOPWORDS and w not in _FILLER_TOKENS)
                cb = set(w for w in seg_b if w not in _STOPWORDS and w not in _FILLER_TOKENS)
                content_overlap = (len(ca & cb) / float(max(1, min(len(ca), len(cb))))) if (ca and cb) else 0.0
                has_retake_signal = (
                    gap >= 0.35
                    or any(w in _FILLER_TOKENS or w in {"sorry", "wait", "oops"} for w in seg_a)
                    or sim >= 0.72
                    or (span_len >= 8 and content_overlap >= 0.75)
                )
                # Preserve short intentional rhetorical repetition like "never give up, never give in"
                if has_retake_signal and (sim >= 0.55 or (span_len >= 8 and content_overlap >= 0.75)) and len(seg_b) >= len(seg_a):
                    if not emphasis.isdisjoint(range(i, j)):
                        continue
                    drop.update(range(i, j))
                    notes.append(f"removed_abandoned_restart:{i}..{j - 1}")
                    break

    # 4. Standalone explicit verbal retake interjections ("sorry let me redo that")
    for i in range(n - 1):
        window_txt = " ".join(w.word for w in words[i : min(n, i + 6)])
        for pat in _RETAKE_PHRASES:
            m = pat.search(window_txt)
            if m and m.start() == 0:
                word_span = len(m.group(0).split())
                drop.update(range(i, min(n, i + word_span)))
                notes.append(f"removed_retake_cue:{i}..{i + word_span - 1}")

    # Safety guard: never drop everything
    if n - len(drop) < 3:
        drop.clear()
        notes.clear()
    return (drop, notes)


def plan_single_take_cut(
    take: TakeInput,
    *,
    compress_dead_air_sec: float = DEAD_AIR_COMPRESS_THRESHOLD_SEC,
) -> SourceCutMap:
    """Clean a single rough recording: drop mistakes/restarts, trim blur/lean-in, compress dead air (>0.8s) while preserving natural pauses."""
    if not take.words:
        sp = CutSpan(
            span_id="span_1", source_id=take.source_id, source_path=take.video_path,
            source_start=0.0, source_end=take.duration, cut_start=0.0, cut_end=take.duration,
            reason="No speech words detected; kept uncut",
        )
        return SourceCutMap(total_raw_duration=take.duration, cut_duration=take.duration, spans=(sp,))

    drop_ids, drop_notes = detect_single_take_drop_indices(take.words)
    keep_ids = [i for i in range(len(take.words)) if i not in drop_ids]

    # Identify excessive internal silent spans (> compress_dead_air_sec) from adaptive audio envelope
    excessive_silences: List[Tuple[float, float]] = []
    kept_pauses: List[Dict[str, float]] = []
    if take.audio_cues is not None:
        for s0, s1 in take.audio_cues.silent_spans:
            sdur = s1 - s0
            if sdur >= compress_dead_air_sec:
                excessive_silences.append((s0, s1))
            elif 0.18 <= sdur <= NATURAL_PAUSE_MAX_SEC:
                kept_pauses.append({"start": round(s0, 3), "end": round(s1, 3), "duration": round(sdur, 3)})

    # Group kept word indices into contiguous spans, splitting on dropped words OR excessive dead air
    word_groups: List[List[int]] = []
    for idx in keep_ids:
        w = take.words[idx]
        if not word_groups:
            word_groups.append([idx])
            continue
        prev_idx = word_groups[-1][-1]
        prev_w = take.words[prev_idx]
        is_adjacent = (idx == prev_idx + 1)
        word_gap = w.start - prev_w.end
        # Check if an excessive audio silence sits between prev_w and w (even if Whisper stretched timestamps!)
        # Avoid splitting solely for silence right before the very last word (often trailing reaction/laughter).
        is_last_word = (idx == keep_ids[-1])
        has_big_silence = (not is_last_word) and any(
            (s0 >= prev_w.start + 0.15 and s1 <= w.end + 0.15 and (s1 - s0) >= compress_dead_air_sec)
            for s0, s1 in excessive_silences
        )
        if is_adjacent and word_gap < compress_dead_air_sec and not has_big_silence:
            word_groups[-1].append(idx)
        else:
            word_groups.append([idx])

    # Merge adjacent kept groups if splitting them only for dead air would save < MIN_DEAD_AIR_SAVINGS_SEC
    merged_groups: List[List[int]] = []
    for grp in word_groups:
        if not merged_groups:
            merged_groups.append(grp)
            continue
        prev_grp = merged_groups[-1]
        is_adj_words = (grp[0] == prev_grp[-1] + 1)
        if is_adj_words:
            prev_end_est = take.words[prev_grp[-1]].end + SPLICE_POST_PAD_SEC
            next_start_est = take.words[grp[0]].start - SPLICE_PRE_PAD_SEC
            if (next_start_est - prev_end_est) < MIN_DEAD_AIR_SAVINGS_SEC:
                prev_grp.extend(grp)
                continue
        merged_groups.append(grp)
    word_groups = merged_groups

    # Convert word groups into tight source spans respecting blur, dead lead-in, and camera-stop lean-in
    base_start, base_end, trim_notes, _ = _trim_take_bounds(take)
    spans: List[CutSpan] = []
    aligned_words: List[AlignedWord] = []
    decisions: List[Dict[str, Any]] = []
    cursor = 0.0

    for g_idx, grp in enumerate(word_groups):
        first_i, last_i = grp[0], grp[-1]
        raw_a = take.words[first_i].start
        raw_b = take.words[last_i].end
        # If Whisper stretched raw_b across silence (either excessive silence or a post-speech gap),
        # clamp raw_b cleanly before the silence so dropped takes/dead tails don't leak in.
        if take.audio_cues is not None and (raw_b - take.words[last_i].start) > 0.85:
            for s0, s1 in take.audio_cues.silent_spans:
                if s0 >= max(0.0, take.words[last_i].start - 0.05) and s0 < raw_b and (s1 - s0) >= 0.45:
                    raw_b = min(raw_b, max(take.words[last_i].start + 0.15, s0))
                    break
        for s0, s1 in excessive_silences:
            if take.words[last_i].start < s0 < raw_b:
                raw_b = min(raw_b, s0 + COMPRESSED_BREATH_SEC * 0.5)

        # Only inherit whole-clip base_start / base_end when the first / last original word is still kept;
        # otherwise tighten directly to the first / last KEPT word so dropped openings/endings are cut!
        left = base_start if (g_idx == 0 and first_i == 0) else max(base_start, raw_a - SPLICE_PRE_PAD_SEC)
        right = base_end if (g_idx == len(word_groups) - 1 and last_i == len(take.words) - 1) else min(base_end, raw_b + SPLICE_POST_PAD_SEC)
        if spans and left < spans[-1].source_end:
            left = spans[-1].source_end
        if right <= left + 0.08:
            continue

        span_id = f"span_{len(spans) + 1}"
        span_dur = right - left
        span_pauses = tuple(p for p in kept_pauses if left <= p["start"] and p["end"] <= right)
        notes = list(drop_notes) + (trim_notes if g_idx in (0, len(word_groups) - 1) else [])
        spans.append(CutSpan(
            span_id=span_id,
            source_id=take.source_id,
            source_path=take.video_path,
            source_start=round(left, 4),
            source_end=round(right, 4),
            cut_start=round(cursor, 4),
            cut_end=round(cursor + span_dur, 4),
            reason="Kept clean narrative speech segment",
            kept_pauses=span_pauses,
            removed_reasons=tuple(dict.fromkeys(notes)),
        ))
        for wi in grp:
            w = take.words[wi]
            ws = max(left, w.start)
            we = min(right, max(ws + 0.02, w.end))
            aligned_words.append(AlignedWord(
                word=w.word,
                start=round(ws - left + cursor, 4),
                end=round(we - left + cursor, 4),
                source_id=take.source_id,
                source_start=round(ws, 4),
                source_end=round(we, 4),
                span_id=span_id,
            ))
        decisions.append({
            "span_id": span_id,
            "source_id": take.source_id,
            "source_window": [round(left, 4), round(right, 4)],
            "cut_window": [round(cursor, 4), round(cursor + span_dur, 4)],
            "kept_pauses": list(span_pauses),
            "removed_notes": list(dict.fromkeys(notes)),
            "text": " ".join(take.words[wi].word for wi in grp),
        })
        cursor += span_dur

    return SourceCutMap(
        total_raw_duration=round(take.duration, 4),
        cut_duration=round(cursor, 4),
        spans=tuple(spans),
        words=tuple(aligned_words),
        decisions=tuple(decisions),
        rejected_takes=tuple({"reason": n} for n in drop_notes),
    )


# ---------------------------------------------------------------------------
# Smooth Audio-Continuous FFmpeg Assembly
# ---------------------------------------------------------------------------


def assemble_narrative_cut(
    cut_map: SourceCutMap,
    output_path: str | Path,
    *,
    fps: int = 30,
    xfade_sec: float = AUDIO_XFADE_SEC,
    normalize_audio: bool = True,
) -> Dict[str, Any]:
    """Assemble all kept CutSpans into one smooth, audio-continuous MP4 with exact sync verification."""
    t0 = time.monotonic()
    if not cut_map.spans:
        raise ValueError("Cannot assemble an empty SourceCutMap")

    ffmpeg = _bin("ffmpeg", "FFMPEG_PATH")
    ffprobe = _bin("ffprobe", "FFPROBE_PATH")
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    # Probe target canvas from the first span's display geometry (preserving full uncropped framing!)
    target_w, target_h, _, _ = probe_media_geometry(cut_map.spans[0].source_path)
    # Ensure even dimensions for yuv420p
    target_w = (target_w // 2) * 2
    target_h = (target_h // 2) * 2

    cmd: List[str] = [ffmpeg, "-nostdin", "-v", "error", "-y"]
    for sp in cut_map.spans:
        # Decode using container PTS (no input-side -ss/-t VFR drift on iPhone .mov clips)
        cmd.extend(["-i", sp.source_path])

    v_chains: List[str] = []
    a_chains: List[str] = []
    for idx, sp in enumerate(cut_map.spans):
        # Quantize span duration to exact integer frame count at `fps` so V & A stay locked at 0ms delta!
        exact_frames = max(1, int(round(sp.duration * fps)))
        exact_dur = exact_frames / float(fps)
        s0 = sp.source_start
        s1 = sp.source_start + exact_dur
        v_chains.append(
            f"[{idx}:v]fps={fps},trim=start={s0:.6f}:end={s1:.6f},setpts=PTS-STARTPTS,"
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,"
            f"tpad=stop_mode=clone:stop_duration=0.10,trim=duration={exact_dur:.6f},setpts=PTS-STARTPTS[v{idx}]"
        )
        # Phone recordings can start audio after the first video frame.
        # Pad on the container clock before trimming, or STARTPTS moves speech early.
        af = (
            f"[{idx}:a]aresample=48000:first_pts=0,aformat=channel_layouts=stereo,"
            f"atrim=start={s0:.6f}:end={s1:.6f},asetpts=PTS-STARTPTS,"
            f"apad=whole_dur={exact_dur:.6f},atrim=duration={exact_dur:.6f},asetpts=PTS-STARTPTS"
        )
        if normalize_audio:
            af += ",highpass=f=75,dynaudnorm=f=150:g=15:p=0.90"
        # Tiny 12ms edge fades on every splice guarantee zero DC clicks/pops across cuts
        fade_d = min(0.015, exact_dur * 0.15)
        if idx > 0:
            af += f",afade=t=in:d={fade_d:.4f}"
        if idx < len(cut_map.spans) - 1:
            af += f",afade=t=out:st={max(0.0, exact_dur - fade_d):.4f}:d={fade_d:.4f}"
        af += f"[a{idx}]"
        a_chains.append(af)

    n = len(cut_map.spans)
    v_inputs = "".join(f"[v{i}]" for i in range(n))
    a_inputs = "".join(f"[a{i}]" for i in range(n))
    if n == 1:
        filter_graph = ";".join(v_chains + a_chains)
        v_map, a_map = "[v0]", "[a0]"
    else:
        filter_graph = ";".join(
            v_chains + a_chains + [
                f"{v_inputs}concat=n={n}:v=1:a=0[vout]",
                f"{a_inputs}concat=n={n}:v=0:a=1,alimiter=limit=0.96:level=false:latency=true[aout]",
            ]
        )
        v_map, a_map = "[vout]", "[aout]"

    cmd.extend([
        "-filter_complex", filter_graph,
        "-map", v_map, "-map", a_map,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(out),
    ])
    subprocess.run(cmd, check=True, timeout=max(180, int(cut_map.cut_duration * 6)))

    # Deterministic technical verification
    raw_probe = subprocess.check_output(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(out)],
        text=True,
        timeout=20,
    )
    info = json.loads(raw_probe)
    streams = info.get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    as_ = next((s for s in streams if s.get("codec_type") == "audio"), None)
    v_dur = float(vs.get("duration") or (info.get("format") or {}).get("duration") or 0.0) if vs else 0.0
    a_dur = float(as_.get("duration") or 0.0) if as_ else 0.0
    av_delta_ms = abs(v_dur - a_dur) * 1000.0 if (vs and as_) else 0.0

    issues: List[str] = []
    if vs is None:
        issues.append("missing_video_stream")
    if as_ is None:
        issues.append("missing_audio_stream")
    if abs(v_dur - cut_map.cut_duration) > 0.25:
        issues.append(f"duration_drift:{v_dur:.3f}s_vs_{cut_map.cut_duration:.3f}s")
    if av_delta_ms > 65.0:
        issues.append(f"av_sync_delta:{av_delta_ms:.1f}ms")

    return {
        "ok": len(issues) == 0,
        "output": str(out),
        "width": int(vs["width"]) if vs else 0,
        "height": int(vs["height"]) if vs else 0,
        "duration": round(v_dur, 3),
        "expected_duration": round(cut_map.cut_duration, 3),
        "av_sync_delta_ms": round(av_delta_ms, 2),
        "spans_count": len(cut_map.spans),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# High-Level Orchestrator & CLI
# ---------------------------------------------------------------------------


def build_narrative_cut(
    raw_entries: Sequence[Mapping[str, Any]],
    output_video: str | Path,
    *,
    output_map_json: Optional[str | Path] = None,
    analyze_media: bool = True,
    normalize_audio: bool = True,
) -> Dict[str, Any]:
    """End-to-end Phase 2.5 runner: analyze raw take(s) -> plan cut -> assemble MP4 + source map."""
    takes: List[TakeInput] = []
    for idx, entry in enumerate(raw_entries):
        sid = str(entry.get("source_id") or Path(str(entry["video"])).stem)
        vpath = str(Path(str(entry["video"])).resolve())
        words = load_whisper_words(entry["transcript"], source_id=sid)
        vc = analyze_visual_cues(vpath) if analyze_media else None
        dur = float(entry.get("duration") or (vc.duration if vc else 0.0) or (words[-1].end if words else 0.0))
        ac = analyze_audio_cues(vpath, duration=dur) if analyze_media else None
        takes.append(TakeInput(
            source_id=sid,
            video_path=vpath,
            words=tuple(words),
            duration=dur,
            order_index=int(entry.get("order_index", idx)),
            visual_cues=vc,
            audio_cues=ac,
        ))

    if len(takes) == 1:
        cut_map = plan_single_take_cut(takes[0])
        scores: List[TakeScoreBreakdown] = []
    else:
        cut_map, scores = score_and_select_multi_takes(takes)

    render_info = assemble_narrative_cut(cut_map, output_video, normalize_audio=normalize_audio)
    report: Dict[str, Any] = {
        "ok": render_info["ok"],
        "render": render_info,
        "source_map": cut_map.to_dict(),
        "transcript": cut_map.to_transcript_dict(),
        "take_scores": [asdict(s) for s in scores],
    }
    if output_map_json:
        mp = Path(output_map_json).resolve()
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.pipeline.narrative_cut",
        description="Automatic multi-take best-take selection, mistake removal, and source-mapped assembly.",
    )
    parser.add_argument("--manifest", required=True, help="JSON list (or {takes: [...]}) of {source_id, video, transcript}")
    parser.add_argument("--out", required=True, help="Output assembled MP4 path")
    parser.add_argument("--map-out", default="", help="Optional path to save source_map + edit decisions JSON")
    parser.add_argument("--no-audio-norm", action="store_true", help="Disable loudness normalization during assembly")
    args = parser.parse_args(argv)

    raw = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    entries = raw.get("takes", []) if isinstance(raw, Mapping) else raw
    report = build_narrative_cut(
        entries,
        args.out,
        output_map_json=args.map_out or None,
        normalize_audio=not args.no_audio_norm,
    )
    summary = {
        "ok": report["ok"],
        "output": report["render"]["output"],
        "total_raw_duration": report["source_map"]["total_raw_duration"],
        "cut_duration": report["source_map"]["cut_duration"],
        "time_saved_sec": report["source_map"]["time_saved_sec"],
        "spans": len(report["source_map"]["spans"]),
        "rejected_count": len(report["source_map"]["rejected_takes"]),
        "av_sync_delta_ms": report["render"]["av_sync_delta_ms"],
        "issues": report["render"]["issues"],
    }
    print(json.dumps(summary, indent=2))
    return 0 if report["ok"] else 1


__all__ = [
    "AlignedWord",
    "AudioCueSummary",
    "CutSpan",
    "SourceCutMap",
    "TakeInput",
    "TakeScoreBreakdown",
    "VisualCueSummary",
    "analyze_audio_cues",
    "analyze_visual_cues",
    "assemble_narrative_cut",
    "build_narrative_cut",
    "detect_single_take_drop_indices",
    "load_whisper_words",
    "plan_single_take_cut",
    "score_and_select_multi_takes",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
