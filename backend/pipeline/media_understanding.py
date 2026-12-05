"""Deterministic Phase 4 media understanding builders.

Builds a :class:`schemas.media_context.CreativeContextPacket` from:
1. Transcript words (Whisper ``{word, start, end}``, ``CaptionWord`` ``{w, t0, t1}``,
   or ``{"words": [...]}`` / ``{"segments": [...]}`` dicts),
2. Framing data (``layout_segments``, tracked ``detections`` / ``tracks``,
   ``shots``, and optional per-frame ``frame_stats``),
3. Audio analysis & FFmpeg/ffprobe metadata (peaks, valleys, steep events,
   beats/BPM, silences, stream dimensions/fps/codec).

All builders are pure and deterministic: identical inputs produce identical
``CreativeContextPacket`` outputs with no network, LLM, or random calls.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from schemas.media_context import (
    AudioContext,
    AudioCueKind,
    AudioCuePoint,
    BeatRole,
    CreativeContextPacket,
    EnergyLevel,
    FramingBox,
    HookPayoffSpan,
    HookPayoffSummary,
    MediaMetadata,
    SafeTextZone,
    SemanticBeat,
    SilenceRegion,
    SubjectTrack,
    VisualSceneDescriptor,
)

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "she",
        "so",
        "that",
        "the",
        "their",
        "them",
        "there",
        "they",
        "this",
        "to",
        "was",
        "we",
        "were",
        "with",
        "you",
        "your",
    }
)

_REVEAL_MARKERS = frozenset(
    {
        "actually",
        "because",
        "but",
        "finally",
        "here",
        "however",
        "instead",
        "never",
        "nobody",
        "really",
        "secret",
        "suddenly",
        "then",
        "truth",
        "until",
        "why",
    }
)

_CTA_MARKERS = (
    "subscribe",
    "follow",
    "comment",
    "link in bio",
    "check out",
    "part 2",
    "share this",
    "like and",
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _round3(value: float) -> float:
    return round(float(value), 3)


def _parse_fps(raw_fps: Any, default: float = 30.0) -> float:
    """Parse numeric or rational FFmpeg frame rates (e.g. ``'30000/1001'``)."""
    if raw_fps is None:
        return default
    if isinstance(raw_fps, (int, float)):
        val = float(raw_fps)
        return val if val > 0.0 else default
    text = str(raw_fps).strip()
    if not text:
        return default
    if "/" in text:
        num_s, den_s = text.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            if den > 0.0 and num > 0.0:
                return round(num / den, 4)
        except ValueError:
            return default
        return default
    try:
        val = float(text)
        return val if val > 0.0 else default
    except ValueError:
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_ffmpeg_metadata(
    raw_meta: Optional[Mapping[str, Any]],
    fallback_duration_s: float = 0.0,
) -> MediaMetadata:
    """Build :class:`MediaMetadata` from normalized metadata or raw ``ffprobe`` JSON."""
    if not raw_meta:
        return MediaMetadata(duration_s=max(0.0, _round3(fallback_duration_s)))

    streams = raw_meta.get("streams")
    fmt = raw_meta.get("format") if isinstance(raw_meta.get("format"), Mapping) else {}

    video_stream: Mapping[str, Any] = {}
    audio_stream: Mapping[str, Any] = {}
    if isinstance(streams, Sequence) and not isinstance(streams, (str, bytes)):
        for stream in streams:
            if not isinstance(stream, Mapping):
                continue
            ctype = str(stream.get("codec_type") or "").lower()
            if ctype == "video" and not video_stream:
                video_stream = stream
            elif ctype == "audio" and not audio_stream:
                audio_stream = stream

    duration = (
        raw_meta.get("duration_s")
        or raw_meta.get("duration")
        or fmt.get("duration")
        or video_stream.get("duration")
        or audio_stream.get("duration")
        or fallback_duration_s
    )
    duration_s = max(0.0, _round3(_safe_float(duration, fallback_duration_s)))

    fps_raw = (
        raw_meta.get("fps")
        or video_stream.get("avg_frame_rate")
        or video_stream.get("r_frame_rate")
    )
    fps = _parse_fps(fps_raw, default=30.0)

    width = _safe_int(raw_meta.get("width") or video_stream.get("width"), 1920)
    height = _safe_int(raw_meta.get("height") or video_stream.get("height"), 1080)

    if "has_audio" in raw_meta:
        has_audio = bool(raw_meta["has_audio"])
    elif streams is not None:
        has_audio = bool(audio_stream)
    else:
        has_audio = True

    sr_raw = raw_meta.get("sample_rate") or audio_stream.get("sample_rate")
    sample_rate = _safe_int(sr_raw, 0) if sr_raw is not None else None
    if sample_rate == 0:
        sample_rate = None

    codec_raw = raw_meta.get("codec") or video_stream.get("codec_name")
    codec = str(codec_raw).strip() if codec_raw else None
    source_path_raw = raw_meta.get("source_path") or fmt.get("filename")
    source_path = str(source_path_raw).strip() if source_path_raw else None

    return MediaMetadata(
        source_path=source_path,
        duration_s=duration_s,
        fps=fps,
        width=max(0, width),
        height=max(0, height),
        has_audio=has_audio,
        sample_rate=sample_rate,
        codec=codec,
    )


def normalize_transcript_words(
    raw_words: Union[Sequence[Mapping[str, Any]], Mapping[str, Any], None],
    duration_s: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Normalize word timings from Whisper, CaptionWord, or transcript dicts.

    Returns a sorted list of ``{"text": str, "t0": float, "t1": float}`` dicts.
    """
    items: List[Mapping[str, Any]] = []
    if raw_words is None:
        return []
    if isinstance(raw_words, Mapping):
        if isinstance(raw_words.get("words"), Sequence):
            items = [w for w in raw_words["words"] if isinstance(w, Mapping)]
        elif isinstance(raw_words.get("segments"), Sequence):
            for seg in raw_words["segments"]:
                if not isinstance(seg, Mapping):
                    continue
                seg_words = seg.get("words")
                if isinstance(seg_words, Sequence) and seg_words:
                    items.extend(w for w in seg_words if isinstance(w, Mapping))
                else:
                    text = str(seg.get("text") or "").strip()
                    if text:
                        s0 = _safe_float(seg.get("start", seg.get("t0")), 0.0)
                        s1 = _safe_float(seg.get("end", seg.get("t1")), s0 + 0.3)
                        tokens = text.split()
                        span = max(0.05 * len(tokens), s1 - s0)
                        step = span / max(1, len(tokens))
                        for idx, tok in enumerate(tokens):
                            items.append(
                                {
                                    "word": tok,
                                    "start": s0 + idx * step,
                                    "end": s0 + (idx + 1) * step,
                                }
                            )
    elif isinstance(raw_words, Sequence) and not isinstance(raw_words, (str, bytes)):
        items = [w for w in raw_words if isinstance(w, Mapping)]

    normalized: List[Dict[str, Any]] = []
    for item in items:
        text = str(item.get("word") or item.get("w") or item.get("text") or "").strip()
        if not text:
            continue
        t0 = _safe_float(item.get("start", item.get("t0")), -1.0)
        if t0 < 0.0:
            t0 = 0.0
        t1_raw = item.get("end", item.get("t1"))
        t1 = _safe_float(t1_raw, t0 + 0.15)
        if duration_s is not None and duration_s > 0.0:
            if t0 >= duration_s:
                continue
            t1 = min(duration_s, t1)
        t1 = max(t0 + 0.02, t1)
        normalized.append({"text": text, "t0": _round3(t0), "t1": _round3(t1)})

    normalized.sort(key=lambda w: (w["t0"], w["t1"], w["text"]))
    return normalized


def build_audio_context(
    audio_data: Optional[Mapping[str, Any]] = None,
    ffmpeg_audio: Optional[Mapping[str, Any]] = None,
    duration_s: float = 0.0,
    words: Sequence[Mapping[str, Any]] = (),
    silence_gap_s: float = 0.7,
) -> AudioContext:
    """Build :class:`AudioContext` from audio analysis, FFmpeg metadata, and word gaps."""
    data = audio_data or {}
    ff = ffmpeg_audio or {}

    mean_energy = max(0.0, _safe_float(data.get("mean_energy", ff.get("mean_energy")), 0.0))
    peak_energy = max(0.0, _safe_float(data.get("peak_energy", ff.get("peak_energy")), 0.0))
    bpm_raw = data.get("bpm", ff.get("bpm"))
    bpm = _safe_float(bpm_raw, 0.0) if bpm_raw is not None else None
    if bpm is not None and bpm <= 0.0:
        bpm = None

    cues: List[AudioCuePoint] = []
    seen_cues: set[Tuple[float, str]] = set()

    def _add_cue(t_val: float, kind: AudioCueKind, energy: float, rel: float, score: float) -> None:
        t_r = max(0.0, _round3(t_val))
        if duration_s > 0.0 and t_r > duration_s:
            return
        key = (t_r, kind)
        if key in seen_cues:
            return
        seen_cues.add(key)
        cues.append(
            AudioCuePoint(
                t=t_r,
                kind=kind,
                energy=max(0.0, round(energy, 4)),
                relative_to_mean=max(0.0, round(rel, 3)),
                score=max(0.0, round(score, 3)),
            )
        )

    for peak in data.get("peaks") or ():
        if isinstance(peak, Mapping):
            e = _safe_float(peak.get("energy_score", peak.get("energy")), 0.0)
            peak_energy = max(peak_energy, e)
            _add_cue(
                _safe_float(peak.get("timestamp", peak.get("t")), 0.0),
                "peak",
                e,
                _safe_float(peak.get("relative_to_mean"), 1.0),
                _safe_float(peak.get("score"), e),
            )

    for sp in data.get("steep_peaks") or ():
        if isinstance(sp, Mapping):
            e = _safe_float(sp.get("energy_score", sp.get("energy")), 0.0)
            peak_energy = max(peak_energy, e)
            _add_cue(
                _safe_float(sp.get("timestamp", sp.get("t")), 0.0),
                "steep_peak",
                e,
                _safe_float(sp.get("relative_to_mean"), 1.5),
                _safe_float(sp.get("score"), 1.0),
            )

    for sv in data.get("steep_valleys") or ():
        if isinstance(sv, Mapping):
            _add_cue(
                _safe_float(sv.get("timestamp", sv.get("t")), 0.0),
                "steep_valley",
                _safe_float(sv.get("energy_score", sv.get("energy")), 0.0),
                _safe_float(sv.get("relative_to_mean"), 0.5),
                _safe_float(sv.get("score"), 1.0),
            )

    for beat_t in data.get("beats") or ff.get("beats") or ():
        if isinstance(beat_t, Mapping):
            t_b = _safe_float(beat_t.get("t", beat_t.get("timestamp")), 0.0)
            score_b = _safe_float(beat_t.get("score", beat_t.get("strength")), 1.0)
        else:
            t_b = _safe_float(beat_t, -1.0)
            score_b = 1.0
        if t_b >= 0.0:
            _add_cue(t_b, "beat", mean_energy, 1.0, score_b)

    for onset_t in data.get("onsets") or ():
        t_o = _safe_float(onset_t.get("t", onset_t) if isinstance(onset_t, Mapping) else onset_t, -1.0)
        if t_o >= 0.0:
            _add_cue(t_o, "onset", mean_energy, 1.0, 1.0)

    silences: List[SilenceRegion] = []
    for valley in data.get("valleys") or ():
        if not isinstance(valley, Mapping):
            continue
        t0 = max(0.0, _safe_float(valley.get("valley_start", valley.get("start", valley.get("t0"))), 0.0))
        t1 = _safe_float(valley.get("valley_end", valley.get("end", valley.get("t1"))), t0)
        if duration_s > 0.0:
            t1 = min(duration_s, t1)
        if t1 <= t0:
            continue
        dur = max(0.001, _round3(t1 - t0))
        depth = _clamp01(_safe_float(valley.get("depth"), 0.5))
        silences.append(
            SilenceRegion(
                t0=_round3(t0),
                t1=_round3(t1),
                duration_s=dur,
                depth=round(depth, 3),
                kind="dramatic_pause" if dur >= 0.5 else "valley",
            )
        )
        _add_cue(t0, "valley", mean_energy * (1.0 - depth), max(0.0, 1.0 - depth), _safe_float(valley.get("score"), depth))

    for sil in ff.get("silences") or data.get("silences") or ():
        if not isinstance(sil, Mapping):
            continue
        t0 = max(0.0, _safe_float(sil.get("t0", sil.get("start")), 0.0))
        t1 = _safe_float(sil.get("t1", sil.get("end")), t0 + _safe_float(sil.get("duration"), 0.0))
        if duration_s > 0.0:
            t1 = min(duration_s, t1)
        if t1 <= t0:
            continue
        dur = max(0.001, _round3(t1 - t0))
        silences.append(
            SilenceRegion(
                t0=_round3(t0),
                t1=_round3(t1),
                duration_s=dur,
                depth=_clamp01(_safe_float(sil.get("depth"), 0.8)),
                kind="silence",
            )
        )

    # Fallback: infer pause/silence regions from transcript word gaps if no explicit silences.
    if not silences and len(words) >= 2:
        for prev_w, next_w in zip(words, words[1:]):
            gap = _safe_float(next_w.get("t0"), 0.0) - _safe_float(prev_w.get("t1"), 0.0)
            if gap >= silence_gap_s:
                t0 = _round3(_safe_float(prev_w.get("t1"), 0.0))
                t1 = _round3(_safe_float(next_w.get("t0"), 0.0))
                if t1 > t0:
                    silences.append(
                        SilenceRegion(
                            t0=t0,
                            t1=t1,
                            duration_s=_round3(t1 - t0),
                            depth=0.7,
                            kind="dramatic_pause" if gap >= 1.0 else "silence",
                        )
                    )

    cues.sort(key=lambda c: (c.t, c.kind))
    silences.sort(key=lambda s: (s.t0, s.t1))

    speech_time = sum(max(0.0, _safe_float(w.get("t1"), 0.0) - _safe_float(w.get("t0"), 0.0)) for w in words)
    denom = duration_s if duration_s > 0.0 else (max((_safe_float(w.get("t1"), 0.0) for w in words), default=0.0))
    speech_ratio = _clamp01(speech_time / denom) if denom > 0.0 else 0.0

    return AudioContext(
        mean_energy=round(mean_energy, 4),
        peak_energy=round(max(peak_energy, mean_energy), 4),
        bpm=round(bpm, 2) if bpm is not None else None,
        cues=cues,
        silences=silences,
        speech_ratio=round(speech_ratio, 3),
    )


def _normalize_box(
    raw: Mapping[str, Any],
    width: int,
    height: int,
    default_t: float = 0.0,
) -> Optional[FramingBox]:
    """Convert normalized ``{x, y, w, h}`` or pixel ``bbox`` into a :class:`FramingBox`."""
    t_val = max(0.0, _round3(_safe_float(raw.get("t", raw.get("timestamp")), default_t)))
    conf = _clamp01(_safe_float(raw.get("confidence", raw.get("conf")), 1.0))
    label = str(raw.get("label") or "face")

    if "bbox" in raw and isinstance(raw["bbox"], Sequence) and len(raw["bbox"]) == 4:
        x1, y1, x2, y2 = [_safe_float(v, 0.0) for v in raw["bbox"]]
        is_pixel = max(abs(x1), abs(y1), abs(x2), abs(y2)) > 1.5
        if is_pixel and width > 0 and height > 0:
            x = x1 / width
            y = y1 / height
            w = (x2 - x1) / width
            h = (y2 - y1) / height
        else:
            x, y, w, h = x1, y1, x2 - x1, y2 - y1
    else:
        x = _safe_float(raw.get("x"), 0.0)
        y = _safe_float(raw.get("y"), 0.0)
        w = _safe_float(raw.get("w"), 0.0)
        h = _safe_float(raw.get("h"), 0.0)
        if max(abs(x), abs(y), abs(w), abs(h)) > 1.5 and width > 0 and height > 0:
            x /= width
            y /= height
            w /= width
            h /= height

    if w <= 0.0 or h <= 0.0:
        return None
    x = _clamp01(x)
    y = _clamp01(y)
    w = max(1e-4, min(1.0 - x if x < 1.0 else 1.0, w))
    h = max(1e-4, min(1.0 - y if y < 1.0 else 1.0, h))
    return FramingBox(
        t=t_val,
        x=round(x, 4),
        y=round(y, 4),
        w=round(w, 4),
        h=round(h, 4),
        confidence=round(conf, 3),
        label=label,
    )


def _safe_zone_for_box(box: Optional[FramingBox]) -> SafeTextZone:
    if box is None:
        return "bottom"
    center_y = box.y + box.h * 0.5
    if center_y >= 0.62:
        return "top"
    return "bottom"


def build_subject_tracks(
    framing_data: Union[Mapping[str, Any], Sequence[Mapping[str, Any]], None] = None,
    width: int = 1920,
    height: int = 1080,
) -> List[SubjectTrack]:
    """Build deterministic :class:`SubjectTrack` entries from framing/detection data."""
    if framing_data is None:
        return []

    by_track: Dict[int, List[FramingBox]] = {}
    labels: Dict[int, str] = {}

    if isinstance(framing_data, Mapping):
        layout_segments = framing_data.get("layout_segments") or ()
        detections = framing_data.get("detections") or framing_data.get("tracks") or ()
        raw_boxes = framing_data.get("boxes") or framing_data.get("face_boxes") or ()
    else:
        layout_segments = framing_data
        detections = ()
        raw_boxes = ()

    for seg in layout_segments:
        if not isinstance(seg, Mapping):
            continue
        seg_t0 = _safe_float(seg.get("t0"), 0.0)
        for crop in seg.get("crops") or ():
            if not isinstance(crop, Mapping):
                continue
            tid = max(0, _safe_int(crop.get("track_id"), 0))
            labels.setdefault(tid, "speaker")
            for kf in crop.get("keyframes") or ():
                if not isinstance(kf, Mapping):
                    continue
                box = _normalize_box(kf, width, height, default_t=seg_t0)
                if box is not None:
                    by_track.setdefault(tid, []).append(box)

    for det in detections:
        if not isinstance(det, Mapping):
            continue
        tid = max(0, _safe_int(det.get("track_id", det.get("id")), 0))
        labels[tid] = str(det.get("label") or labels.get(tid, "speaker"))
        seq = det.get("keyframes") or det.get("boxes") or det.get("frames") or ()
        if isinstance(seq, Sequence) and not isinstance(seq, (str, bytes)) and seq:
            for item in seq:
                if isinstance(item, Mapping):
                    box = _normalize_box(item, width, height)
                    if box is not None:
                        by_track.setdefault(tid, []).append(box)
        else:
            box = _normalize_box(det, width, height)
            if box is not None:
                by_track.setdefault(tid, []).append(box)

    for item in raw_boxes:
        if not isinstance(item, Mapping):
            continue
        tid = max(0, _safe_int(item.get("track_id"), 0))
        box = _normalize_box(item, width, height)
        if box is not None:
            labels.setdefault(tid, box.label)
            by_track.setdefault(tid, []).append(box)

    if not by_track:
        return []

    tracks: List[SubjectTrack] = []
    for tid in sorted(by_track):
        boxes = sorted(by_track[tid], key=lambda b: (b.t, b.x, b.y))
        t0 = boxes[0].t
        t1 = max(boxes[-1].t, t0)
        n = float(len(boxes))
        mean_box = FramingBox(
            t=_round3((t0 + t1) * 0.5),
            x=round(sum(b.x for b in boxes) / n, 4),
            y=round(sum(b.y for b in boxes) / n, 4),
            w=max(1e-4, round(sum(b.w for b in boxes) / n, 4)),
            h=max(1e-4, round(sum(b.h for b in boxes) / n, 4)),
            confidence=round(sum(b.confidence for b in boxes) / n, 3),
            label=boxes[0].label,
        )
        tracks.append(
            SubjectTrack(
                track_id=tid,
                label=labels.get(tid, "speaker"),
                is_primary=False,
                t0=t0,
                t1=t1,
                boxes=boxes,
                mean_box=mean_box,
                safe_text_zone=_safe_zone_for_box(mean_box),
            )
        )

    # Primary subject: highest (coverage duration + mean box area), tie-broken by lowest track_id.
    best_idx = max(
        range(len(tracks)),
        key=lambda i: (
            (tracks[i].t1 - tracks[i].t0) + (tracks[i].mean_box.w * tracks[i].mean_box.h if tracks[i].mean_box else 0.0),
            len(tracks[i].boxes),
            -tracks[i].track_id,
        ),
    )
    tracks[best_idx].is_primary = True
    return tracks


def _motion_from_crops(crops: Sequence[Mapping[str, Any]]) -> float:
    deltas: List[float] = []
    for crop in crops:
        if not isinstance(crop, Mapping):
            continue
        kfs = [kf for kf in (crop.get("keyframes") or ()) if isinstance(kf, Mapping)]
        for a, b in zip(kfs, kfs[1:]):
            dx = abs(_safe_float(b.get("x"), 0.0) - _safe_float(a.get("x"), 0.0))
            dy = abs(_safe_float(b.get("y"), 0.0) - _safe_float(a.get("y"), 0.0))
            dw = abs(_safe_float(b.get("w"), 0.0) - _safe_float(a.get("w"), 0.0))
            deltas.append(dx + dy + dw)
    if not deltas:
        return 0.0
    # 0.15 cumulative delta per step saturates at 1.0
    return round(_clamp01((sum(deltas) / len(deltas)) / 0.15), 3)


def build_visual_scenes(
    framing_data: Union[Mapping[str, Any], Sequence[Mapping[str, Any]], None] = None,
    subjects: Sequence[SubjectTrack] = (),
    duration_s: float = 0.0,
) -> List[VisualSceneDescriptor]:
    """Build deterministic :class:`VisualSceneDescriptor` entries for the clip."""
    layout_segments: List[Mapping[str, Any]] = []
    shots: List[Mapping[str, Any]] = []
    frame_stats: List[Mapping[str, Any]] = []

    if isinstance(framing_data, Mapping):
        layout_segments = [s for s in (framing_data.get("layout_segments") or ()) if isinstance(s, Mapping)]
        shots = [s for s in (framing_data.get("shots") or ()) if isinstance(s, Mapping)]
        frame_stats = [f for f in (framing_data.get("frame_stats") or ()) if isinstance(f, Mapping)]
    elif isinstance(framing_data, Sequence) and not isinstance(framing_data, (str, bytes)):
        layout_segments = [s for s in framing_data if isinstance(s, Mapping)]

    def _stats_in_window(t0: float, t1: float) -> Tuple[Optional[float], Optional[float], Optional[float], List[str]]:
        matching = [
            f for f in frame_stats
            if t0 - 1e-6 <= _safe_float(f.get("t", f.get("timestamp")), -1.0) <= t1 + 1e-6
        ]
        if not matching:
            return None, None, None, []
        b_vals = [_clamp01(_safe_float(f["brightness"])) for f in matching if "brightness" in f]
        c_vals = [_clamp01(_safe_float(f["contrast"])) for f in matching if "contrast" in f]
        m_vals = [_clamp01(_safe_float(f["motion"])) for f in matching if "motion" in f]
        colors: List[str] = []
        for f in matching:
            for col in f.get("dominant_colors") or ():
                col_s = str(col).strip()
                if col_s and col_s not in colors:
                    colors.append(col_s)
        return (
            round(sum(b_vals) / len(b_vals), 3) if b_vals else None,
            round(sum(c_vals) / len(c_vals), 3) if c_vals else None,
            round(sum(m_vals) / len(m_vals), 3) if m_vals else None,
            colors[:5],
        )

    def _subject_count_in_window(t0: float, t1: float) -> int:
        return sum(1 for s in subjects if s.t1 >= t0 and s.t0 <= t1)

    scenes: List[VisualSceneDescriptor] = []
    if layout_segments:
        ordered = sorted(layout_segments, key=lambda s: (_safe_float(s.get("t0"), 0.0), _safe_float(s.get("t1"), 0.0)))
        for idx, seg in enumerate(ordered):
            t0 = max(0.0, _round3(_safe_float(seg.get("t0"), 0.0)))
            t1 = _round3(_safe_float(seg.get("t1"), t0 + 0.1))
            if t1 <= t0:
                continue
            layout_type = str(seg.get("type") or "blur_fit")
            crops = seg.get("crops") or ()
            motion = _motion_from_crops(crops)
            brightness, contrast, stat_motion, colors = _stats_in_window(t0, t1)
            if stat_motion is not None:
                motion = max(motion, stat_motion)
            subj_count = max(len(crops), _subject_count_in_window(t0, t1))
            tags: List[str] = [layout_type]
            if subj_count == 1:
                tags.append("single_subject")
            elif subj_count >= 2:
                tags.append("multi_subject")
            if motion >= 0.4:
                tags.append("high_motion")
            elif motion <= 0.05:
                tags.append("static_frame")
            scenes.append(
                VisualSceneDescriptor(
                    scene_id=f"scene_{idx:03d}",
                    t0=t0,
                    t1=t1,
                    layout_type=layout_type,
                    shot_index=idx,
                    subject_count=subj_count,
                    motion_intensity=motion,
                    brightness=brightness,
                    contrast=contrast,
                    dominant_colors=colors,
                    tags=tags,
                )
            )
    elif shots:
        ordered = sorted(shots, key=lambda s: _safe_float(s.get("t0", s.get("start")), 0.0))
        for idx, shot in enumerate(ordered):
            t0 = max(0.0, _round3(_safe_float(shot.get("t0", shot.get("start")), 0.0)))
            t1 = _round3(_safe_float(shot.get("t1", shot.get("end")), t0 + 0.1))
            if t1 <= t0:
                continue
            brightness, contrast, stat_motion, colors = _stats_in_window(t0, t1)
            subj_count = _subject_count_in_window(t0, t1)
            layout_type = "single_face" if subj_count == 1 else ("stack_2" if subj_count >= 2 else "blur_fit")
            scenes.append(
                VisualSceneDescriptor(
                    scene_id=f"scene_{idx:03d}",
                    t0=t0,
                    t1=t1,
                    layout_type=layout_type,
                    shot_index=idx,
                    subject_count=subj_count,
                    motion_intensity=stat_motion or 0.0,
                    brightness=brightness,
                    contrast=contrast,
                    dominant_colors=colors,
                    tags=[layout_type],
                )
            )
    elif duration_s > 0.0:
        brightness, contrast, stat_motion, colors = _stats_in_window(0.0, duration_s)
        subj_count = len(subjects)
        layout_type = "single_face" if subj_count == 1 else ("stack_2" if subj_count >= 2 else "blur_fit")
        scenes.append(
            VisualSceneDescriptor(
                scene_id="scene_000",
                t0=0.0,
                t1=_round3(duration_s),
                layout_type=layout_type,
                shot_index=0,
                subject_count=subj_count,
                motion_intensity=stat_motion or 0.0,
                brightness=brightness,
                contrast=contrast,
                dominant_colors=colors,
                tags=[layout_type],
            )
        )

    return scenes


def _extract_keywords(text: str, limit: int = 5) -> List[str]:
    seen: set[str] = set()
    keywords: List[str] = []
    for raw in _TOKEN_RE.findall(text.lower()):
        tok = raw.strip("'")
        if len(tok) < 3 or tok in _STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        keywords.append(tok)
        if len(keywords) >= limit:
            break
    return keywords


def _beat_energy(
    t0: float,
    t1: float,
    text: str,
    audio: Optional[AudioContext],
) -> Tuple[EnergyLevel, float]:
    score = 0.35
    lower = text.lower()
    if "?" in text or "!" in text:
        score += 0.2
    if any(ch.isdigit() for ch in text):
        score += 0.12
    tokens = _TOKEN_RE.findall(lower)
    if any(tok in _REVEAL_MARKERS for tok in tokens):
        score += 0.15

    if audio and audio.cues:
        in_window = [c for c in audio.cues if t0 - 0.1 <= c.t <= t1 + 0.1]
        if any(c.kind in ("steep_peak", "peak") for c in in_window):
            score += 0.25
        elif any(c.kind in ("valley", "steep_valley") for c in in_window):
            score -= 0.1

    score = round(_clamp01(score), 3)
    if score >= 0.7:
        return "high", score
    if score <= 0.32:
        return "low", score
    return "medium", score


def build_semantic_beats(
    words: Sequence[Mapping[str, Any]],
    audio: Optional[AudioContext] = None,
    duration_s: float = 0.0,
    pause_threshold_s: float = 0.45,
    max_beat_s: float = 6.0,
    max_words_per_beat: int = 18,
) -> List[SemanticBeat]:
    """Group normalized transcript words into deterministic :class:`SemanticBeat` items."""
    if not words:
        return []

    groups: List[List[Mapping[str, Any]]] = []
    current: List[Mapping[str, Any]] = [words[0]]

    for word in words[1:]:
        prev = current[-1]
        gap = _safe_float(word["t0"], 0.0) - _safe_float(prev["t1"], 0.0)
        beat_span = _safe_float(word["t1"], 0.0) - _safe_float(current[0]["t0"], 0.0)
        prev_text = str(prev["text"])
        ends_sentence = prev_text.endswith((".", "!", "?", ";"))

        should_split = (
            gap >= pause_threshold_s
            or (ends_sentence and (len(current) >= 3 or beat_span >= 1.5))
            or beat_span >= max_beat_s
            or len(current) >= max_words_per_beat
        )
        if should_split:
            groups.append(current)
            current = [word]
        else:
            current.append(word)

    if current:
        groups.append(current)

    beats: List[SemanticBeat] = []
    total = len(groups)
    for idx, grp in enumerate(groups):
        t0 = max(0.0, _round3(_safe_float(grp[0]["t0"], 0.0)))
        t1 = _round3(_safe_float(grp[-1]["t1"], t0 + 0.1))
        if duration_s > 0.0:
            t1 = min(_round3(duration_s), t1)
        t1 = max(_round3(t0 + 0.05), t1)
        text = " ".join(str(w["text"]) for w in grp).strip()
        energy_level, score = _beat_energy(t0, t1, text, audio)
        lower = text.lower()
        tokens = set(_TOKEN_RE.findall(lower))

        role: BeatRole = "info"
        if idx == 0:
            role = "hook"
        elif idx == total - 1:
            if any(phrase in lower for phrase in _CTA_MARKERS):
                role = "cta"
            elif total >= 2:
                role = "payoff"
        elif any(tok in _REVEAL_MARKERS for tok in tokens):
            role = "reveal" if idx >= total // 2 else "escalation"
        elif idx == 1 and total >= 3:
            role = "setup"
        elif energy_level == "high":
            role = "escalation"

        beats.append(
            SemanticBeat(
                beat_id=f"beat_{idx:03d}",
                t0=t0,
                t1=t1,
                role=role,
                text=text,
                word_count=len(grp),
                keywords=_extract_keywords(text),
                energy_level=energy_level,
                score=score,
            )
        )

    return beats


def build_hook_payoff(
    beats: Sequence[SemanticBeat],
    audio: Optional[AudioContext] = None,
    duration_s: float = 0.0,
) -> HookPayoffSummary:
    """Derive deterministic opening hook, payoff anchor, and arc score."""
    if not beats:
        return HookPayoffSummary()

    first = beats[0]
    hook_reason = "opening_question_or_emphasis" if ("?" in first.text or "!" in first.text) else "opening_beat"
    hook = HookPayoffSpan(
        t0=first.t0,
        t1=first.t1,
        text=first.text,
        strength=first.score,
        reason=hook_reason,
    )

    payoff: Optional[HookPayoffSpan] = None
    if len(beats) >= 2:
        cutoff = (duration_s or beats[-1].t1) * 0.5
        late_beats = [b for b in beats[1:] if b.t0 >= cutoff] or list(beats[1:])
        best_payoff = max(late_beats, key=lambda b: (b.score, b.role == "payoff", b.t1))
        payoff = HookPayoffSpan(
            t0=best_payoff.t0,
            t1=best_payoff.t1,
            text=best_payoff.text,
            strength=best_payoff.score,
            reason=f"role:{best_payoff.role}",
        )

    has_valley_to_peak = False
    if audio and audio.silences and audio.cues:
        peaks = [c for c in audio.cues if c.kind in ("peak", "steep_peak")]
        for sil in audio.silences:
            if any(sil.t1 <= p.t <= sil.t1 + 2.5 for p in peaks):
                has_valley_to_peak = True
                break

    arc_parts = [hook.strength]
    if payoff is not None:
        arc_parts.append(payoff.strength)
    if has_valley_to_peak:
        arc_parts.append(0.9)
    arc_score = round(_clamp01(sum(arc_parts) / len(arc_parts)), 3)

    return HookPayoffSummary(
        hook=hook,
        payoff=payoff,
        has_valley_to_peak=has_valley_to_peak,
        arc_score=arc_score,
    )


def build_creative_context_packet(
    clip_id: str,
    words: Union[Sequence[Mapping[str, Any]], Mapping[str, Any], None] = None,
    framing_data: Union[Mapping[str, Any], Sequence[Mapping[str, Any]], None] = None,
    audio_data: Optional[Mapping[str, Any]] = None,
    ffmpeg_meta: Optional[Mapping[str, Any]] = None,
    duration_s: Optional[float] = None,
) -> CreativeContextPacket:
    """Build a complete deterministic :class:`CreativeContextPacket`."""
    inferred_dur = _safe_float(duration_s, 0.0)
    pre_meta = parse_ffmpeg_metadata(ffmpeg_meta, fallback_duration_s=inferred_dur)

    norm_words = normalize_transcript_words(words, duration_s=pre_meta.duration_s or None)
    max_word_t = max((w["t1"] for w in norm_words), default=0.0)
    effective_dur = pre_meta.duration_s if pre_meta.duration_s > 0.0 else max(inferred_dur, max_word_t)
    if effective_dur != pre_meta.duration_s:
        pre_meta = pre_meta.model_copy(update={"duration_s": _round3(effective_dur)})

    audio_ctx = build_audio_context(
        audio_data=audio_data,
        ffmpeg_audio=ffmpeg_meta,
        duration_s=effective_dur,
        words=norm_words,
    )
    subjects = build_subject_tracks(
        framing_data=framing_data,
        width=pre_meta.width,
        height=pre_meta.height,
    )
    primary_subject_id = next((s.track_id for s in subjects if s.is_primary), None)
    visual_scenes = build_visual_scenes(
        framing_data=framing_data,
        subjects=subjects,
        duration_s=effective_dur,
    )
    beats = build_semantic_beats(
        words=norm_words,
        audio=audio_ctx,
        duration_s=effective_dur,
    )
    hook_payoff = build_hook_payoff(beats=beats, audio=audio_ctx, duration_s=effective_dur)

    transcript_text = " ".join(w["text"] for w in norm_words).strip()
    tags: List[str] = []
    if subjects:
        tags.append("single_speaker" if len(subjects) == 1 else "multi_speaker")
    if hook_payoff.has_valley_to_peak:
        tags.append("valley_to_peak_arc")
    if audio_ctx.bpm:
        tags.append("beat_synced")
    if audio_ctx.silences:
        tags.append("has_pauses")

    provenance = {
        "transcript": "present" if norm_words else "empty",
        "framing": "present" if (subjects or visual_scenes) else "empty",
        "audio": "present" if (audio_data or audio_ctx.cues or audio_ctx.silences) else "inferred",
        "ffmpeg": "present" if ffmpeg_meta else "defaults",
    }

    return CreativeContextPacket(
        clip_id=clip_id,
        media=pre_meta,
        semantic_beats=beats,
        hook_payoff=hook_payoff,
        visual_scenes=visual_scenes,
        audio=audio_ctx,
        subjects=subjects,
        primary_subject_id=primary_subject_id,
        transcript_text=transcript_text,
        word_count=len(norm_words),
        summary_tags=tags,
        provenance=provenance,
    )


def build_creative_context_from_payload(
    payload: Mapping[str, Any],
    framing_data: Union[Mapping[str, Any], Sequence[Mapping[str, Any]], None] = None,
    audio_data: Optional[Mapping[str, Any]] = None,
    ffmpeg_meta: Optional[Mapping[str, Any]] = None,
) -> CreativeContextPacket:
    """Convenience adapter for ``edit_payload.build_edit_engine_payload`` dicts."""
    story_plan = payload.get("story_plan") if isinstance(payload.get("story_plan"), Mapping) else {}
    clip_id = str(story_plan.get("clip_id") or payload.get("clip_id") or "clip_0")
    duration_s = _safe_float(
        payload.get("source_duration_s", story_plan.get("duration_s")),
        0.0,
    )
    transcript = payload.get("transcript")
    return build_creative_context_packet(
        clip_id=clip_id,
        words=transcript,
        framing_data=framing_data,
        audio_data=audio_data,
        ffmpeg_meta=ffmpeg_meta,
        duration_s=duration_s or None,
    )


__all__ = [
    "build_audio_context",
    "build_creative_context_from_payload",
    "build_creative_context_packet",
    "build_hook_payoff",
    "build_semantic_beats",
    "build_subject_tracks",
    "build_visual_scenes",
    "normalize_transcript_words",
    "parse_ffmpeg_metadata",
]
