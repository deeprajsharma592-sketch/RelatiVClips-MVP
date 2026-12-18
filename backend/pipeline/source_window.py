"""Absolute source times. Never rebase timestamps used by surgical downloads."""
from dataclasses import replace
import re


def youtube_id(source: str) -> str | None:
    match = re.search(r"(?:[?&]v=|youtu\.be/|/(?:shorts|embed|live|v)/)([\w-]{11})(?![\w-])", source or "", re.ASCII)
    return match[1] if match else None


def parse_percent(request: dict) -> tuple[int, int] | None:
    if "start_percent" not in request and "end_percent" not in request:
        return None
    start, end = request.get("start_percent"), request.get("end_percent")
    if ("start_sec" in request or "end_sec" in request or type(start) is not int
            or type(end) is not int or not 0 <= start < end <= 100):
        raise ValueError("Choose a valid percentage range.")
    return start, end


def resolve_percent(bounds, duration):
    from math import ceil, floor
    if not duration or duration <= 0:
        raise ValueError("Video duration unavailable. Enter exact timestamps.")
    return floor(duration * bounds[0] / 100), ceil(duration * bounds[1] / 100)


def parse_window(request: dict) -> tuple[int, int] | None:
    if "start_sec" not in request and "end_sec" not in request:
        return None
    start, end = request.get("start_sec"), request.get("end_sec")
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise ValueError("Choose a valid start and end time.")
    return start, end


def restore_source_times(transcript, offset, duration):
    """Convert excerpt timestamps back to absolute seconds without mutating cached data."""
    def shift(item):
        result = {**item, "start": item["start"] + offset, "end": item["end"] + offset}
        if isinstance(item.get("words"), list):
            result["words"] = [shift(word) for word in item["words"]]
        return result

    restored = {**transcript, "duration_s": duration}
    for key in ("segments", "words", "sentences"):
        if isinstance(transcript.get(key), list):
            restored[key] = [shift(item) for item in transcript[key]]
    return restored


def slice_transcript(transcript: dict, start: float, end: float) -> dict:
    """Restrict transcript segments, words, sentences, and text to [start, end] in source time."""
    segments = []
    for seg in transcript.get("segments") or []:
        left, right = max(start, float(seg["start"])), min(end, float(seg["end"]))
        if right <= left:
            continue
        segment = {**seg, "start": left, "end": right}
        if seg.get("words"):
            words = [w for w in seg["words"] if start <= w.get("start", -1) and w.get("end", end + 1) <= end]
            if not words:
                continue
            segment["words"] = words
            segment["text"] = " ".join(str(w.get("word") or w.get("text") or "").strip() for w in words)
        segments.append(segment)
    selected = {**transcript, "segments": segments, "text": " ".join(s.get("text", "") for s in segments)}
    for key in ("words", "sentences"):
        if isinstance(transcript.get(key), list):
            selected[key] = [w for w in transcript[key] if start <= w["start"] and w["end"] <= end]
    return selected


def focus_source(moments, info, window):
    """Restrict both the shortlist and the full-transcript selection path."""
    start, end = window
    duration = float(info.get("duration_s") or 0)
    # The last caption often precedes the actual end of the video.
    if duration and start >= duration:
        raise ValueError("Selected timestamps exceed the video duration.")
    if duration:
        end = min(end, duration)
    selected = slice_transcript(info.get("transcript") or {}, start, end)
    segments = selected["segments"]
    focused = []
    for moment in moments:
        left, right = max(start, moment.start), min(end, moment.end)
        if right <= left:
            continue
        text = " ".join(s.get("text", "") for s in segments if s["end"] > left and s["start"] < right)
        focused.append(replace(moment, start=left, end=right, snippet=text or (moment.snippet if start <= moment.start and moment.end <= end else "")))
    # Global top moments may all fall outside a short selected chapter.
    if not focused and segments:
        from .moment_detector import Moment
        for seg in segments:
            left = seg["start"]
            if focused and left < focused[-1].end:
                continue
            focused.append(Moment(len(focused) + 1, left, min(left + 25, end), "density", 0.5,
                                  snippet=seg.get("text", ""), source="selected_range"))
    if not focused:
        raise ValueError("No usable moments in this range. Choose a longer section.")
    focused = [replace(m, index=idx) for idx, m in enumerate(focused[:20], 1)]
    return focused, {**info, "transcript": selected, "story_plan": {}}


def constrain_pick(start, end, window):
    if window:
        start, end = max(start, window[0]), min(end, window[1])
    return (start, end) if end > start else None


def local_candidates(candidates, window, *, relative=False):
    """Energy hooks use excerpt time. Taste picks already use original file time."""
    offset = window[0] if relative else 0
    result = []
    for item in candidates:
        bounds = constrain_pick(item["start"] + offset, item["end"] + offset, window)
        if bounds:
            start, end = bounds
            result.append({**item, "start": start, "end": end, "duration_s": end - start})
    if not result:
        raise ValueError("No usable moments in this range. Choose a longer section.")
    return result


def shift_transcript(transcript: dict, offset_s: float) -> dict:
    """Move a window-relative transcript into absolute source time.

    Call this exactly once, right after ASR on a window-only audio file. The
    offset must be the actual first media timestamp of that file, not the
    requested window start. Never apply it to captions, which are already
    absolute.
    """
    if not transcript or not offset_s:
        return transcript
    offset = float(offset_s)
    shifted = dict(transcript)
    segments = []
    for seg in transcript.get("segments") or []:
        item = dict(seg)
        if "start" in item:
            item["start"] = float(item["start"]) + offset
        if "end" in item:
            item["end"] = float(item["end"]) + offset
        words = item.get("words")
        if isinstance(words, list):
            item["words"] = [
                {**word,
                 **({"start": float(word["start"]) + offset} if "start" in word else {}),
                 **({"end": float(word["end"]) + offset} if "end" in word else {})}
                for word in words
            ]
        segments.append(item)
    shifted["segments"] = segments
    for key in ("words", "sentences"):
        items = transcript.get(key)
        if isinstance(items, list):
            shifted[key] = [
                {**item,
                 **({"start": float(item["start"]) + offset} if "start" in item else {}),
                 **({"end": float(item["end"]) + offset} if "end" in item else {})}
                for item in items
            ]
    return shifted
