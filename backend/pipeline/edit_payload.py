"""Clip -> edit-engine payload translation (contract: docs/MULTI_AGENT_PLAN.md 2.3).

The Hyperframes bridge cannot author an EDL without word timings, but the
product's cheap transcript path is YouTube captions / ytagent captions, whose
segments only carry ``{start, end, text}`` — no ``words`` list. Whisper is only
used when captions are unavailable. Previously the payload builder returned
``None`` for every caption-sourced clip, so the renderer's bridge gate was
always fed an empty word list and silently fell through to the legacy renderer.

This module therefore builds word timings in two tiers:

1. real word timings from any segment that has ``words`` (Whisper path);
2. otherwise, estimated per-word timings derived from the segment text and its
   cue window (same length-weighted distribution the ASS caption builder uses
   in ``backend/captioning/ass_builder.normalize_words`` for caption-only
   transcripts). Estimation is logged once per clip, and the payload records
   ``word_timing_source`` so a run can be audited without guessing.

The estimate is a caption-cadence approximation, not audio alignment: blocks and
captions land on the cue window and are refined downstream by
``backend/captioning/sync.py`` when that stage can transcribe the clip audio.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

MIN_BRIDGE_DURATION_S = 3.0

WORD_TIMING_TRANSCRIPT = "transcript"
WORD_TIMING_ESTIMATED = "estimated_from_segments"
WORD_TIMING_CAPTION = "estimated_from_caption"


def _segments_of(clip: dict) -> List[dict]:
    transcript = clip.get("transcript")
    if not isinstance(transcript, dict):
        return []
    segments = transcript.get("segments") or []
    return [seg for seg in segments if isinstance(seg, dict)]


def _clip_window(clip: dict) -> Tuple[float, float]:
    """Return (start, duration) for the exact window ``render_clip`` trims."""
    try:
        start = float(clip.get("start") or 0.0)
        end = float(clip.get("end") or 0.0)
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if end > start:
        return start, end - start
    return start, float(clip.get("duration_s") or 0.0)


def _clamp_word(word: dict, clip_start: float, duration: float) -> Optional[dict]:
    """Convert one absolute-timeline word to clip-relative coordinates."""
    text = str(word.get("word") or word.get("w") or "").strip()
    if not text:
        return None
    try:
        start = float(word.get("start")) - clip_start
        end = float(word.get("end", word.get("start", 0) + 0.2)) - clip_start
    except (TypeError, ValueError):
        return None
    if end <= 0 or start >= duration:
        return None
    start = max(0.0, start)
    end = min(duration, max(start + 0.05, end))
    return {"word": text, "start": round(start, 3), "end": round(end, 3)}


def _estimate_segment_words(
    text: str,
    seg_start: float,
    seg_end: float,
    clip_start: float,
    clip_end: float,
) -> List[dict]:
    """Distribute a caption cue's text across its cue window, weighted by length.

    Mirrors ``ass_builder.normalize_words`` so bridge block timing and burned-in
    captions agree when both are built from the same caption cue. Timestamps are
    absolute (source timeline); the caller clamps them to the clip window.
    """
    tokens = text.split()
    if not tokens:
        return []
    window_start = max(clip_start, seg_start)
    window_end = min(clip_end, seg_end)
    if window_end <= window_start:
        return []

    weights = [max(2, len(token)) for token in tokens]
    total_weight = float(sum(weights)) or 1.0
    # Short cues still get a readable per-word cadence (120ms/word floor), but
    # never bleed past the clip end.
    span = min(
        max(0.12 * len(tokens), window_end - window_start),
        max(0.05, clip_end - window_start),
    )
    words: List[dict] = []
    cursor = window_start
    for token, weight in zip(tokens, weights):
        word_end = min(clip_end, cursor + max(0.05, span * (weight / total_weight)))
        words.append({"word": token, "start": round(cursor, 3), "end": round(word_end, 3)})
        cursor = word_end
    return words


def build_edit_engine_payload(
    clip: dict,
    info: dict,
    task_id: str,
    clip_index: int,
) -> Optional[dict]:
    """Translate a product clip into the payload the edit-engine bridge reads.

    Returns ``None`` only when the clip is too short for the bridge or carries no
    usable text at all. Caption-only transcripts get estimated word timings
    (logged) so the Hyperframes bridge can engage on the common captions path.
    """
    clip_start, duration = _clip_window(clip)
    if duration < MIN_BRIDGE_DURATION_S:
        log.info(
            "edit payload clip %s: skipped (duration %.2fs < %.1fs)",
            clip_index, duration, MIN_BRIDGE_DURATION_S,
        )
        return None

    segments = _segments_of(clip)
    clip_end = clip_start + duration

    words: List[dict] = []
    for seg in segments:
        for word in seg.get("words") or []:
            if not isinstance(word, dict):
                continue
            clamped = _clamp_word(word, clip_start, duration)
            if clamped:
                words.append(clamped)
    timing_source = WORD_TIMING_TRANSCRIPT

    if not words:
        estimated = 0
        for seg in segments:
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            try:
                seg_start = float(seg.get("start", clip_start))
                seg_end = float(seg.get("end", seg_start + 0.1))
            except (TypeError, ValueError):
                continue
            if seg_end <= clip_start or seg_start >= clip_end:
                continue
            for word in _estimate_segment_words(text, seg_start, seg_end, clip_start, clip_end):
                clamped = _clamp_word(word, clip_start, duration)
                if clamped:
                    words.append(clamped)
                    estimated += 1
        if words:
            timing_source = WORD_TIMING_ESTIMATED
            log.warning(
                "edit payload clip %s: transcript has no word-level timings "
                "(captions path); estimated %d word timings from %d caption segments "
                "for the Hyperframes bridge",
                clip_index, estimated, len(segments),
            )

    if not words:
        # Last resort: the clip's own caption/title text spread over the window.
        caption_text = str(clip.get("caption") or clip.get("viral_title") or "").strip()
        if caption_text:
            for word in _estimate_segment_words(
                caption_text, clip_start, clip_end, clip_start, clip_end
            ):
                clamped = _clamp_word(word, clip_start, duration)
                if clamped:
                    words.append(clamped)
            if words:
                timing_source = WORD_TIMING_CAPTION
                log.warning(
                    "edit payload clip %s: no transcript segments; estimated %d word "
                    "timings from the clip caption text",
                    clip_index, len(words),
                )

    if not words:
        log.info(
            "edit payload clip %s: skipped (no word timings and no caption text)",
            clip_index,
        )
        return None

    plan_segments: List[Dict] = []
    cursor = 0.0
    for seg in segments:
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        try:
            start = max(cursor, max(0.0, float(seg.get("start", 0)) - clip_start))
            end = min(duration, float(seg.get("end", start + 0.1)) - clip_start)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        plan_segments.append({"start": round(start, 3), "end": round(end, 3), "text": text[:500]})
        cursor = end

    if not plan_segments:
        plan_segments = [
            {"start": 0.0, "end": round(duration, 3), "text": clip.get("caption") or "clip"}
        ]

    last_index = len(plan_segments) - 1
    for index, segment in enumerate(plan_segments):
        if index == 0:
            segment["role"] = "hook"
        elif index == last_index:
            segment["role"] = "cta"
        elif index == last_index - 1 and len(plan_segments) >= 3:
            segment["role"] = "rehook"
        else:
            segment["role"] = "info"

    words.sort(key=lambda w: (w["start"], w["end"]))
    return {
        "transcript": {"words": words},
        "story_plan": {
            "clip_id": f"yt_{task_id[:8]}_{clip_index}_{int(clip_start)}",
            "duration_s": round(duration, 3),
            "segments": plan_segments,
            "callbacks": [],
            "schema_version": "1.0.0",
        },
        "niche": str(info.get("niche") or "livestream_comedy"),
        "style_direction": "punchy",
        "source_duration_s": round(duration, 3),
        "word_timing_source": timing_source,
    }
