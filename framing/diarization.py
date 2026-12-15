"""Join clip-relative WhisperX turns with visible mouth activity, per shot."""

from collections import defaultdict
import math


def speaker_turns(transcript, start, duration):
    """Prefer word labels, preserving changes inside a single segment."""
    turns = []
    if not isinstance(transcript, dict):
        return turns
    for segment in transcript.get("segments") or [transcript]:
        if not isinstance(segment, dict):
            continue
        for word in segment.get("words") or [segment]:
            if not isinstance(word, dict):
                continue
            speaker = word.get("speaker") or segment.get("speaker")
            if not speaker or speaker == "A":  # InnerTube supplies a constant placeholder
                continue
            try:
                a = float(word.get("start", word.get("t0"))) - start
                b = float(word.get("end", word.get("t1"))) - start
            except (ValueError, TypeError):
                continue
            if math.isfinite(a) and math.isfinite(b) and min(duration, b) > max(0, a):
                turns.append((max(0, a), min(duration, b), str(speaker)))
    merged = []
    for a, b, voice in sorted(turns):
        if merged and merged[-1][2] == voice and a <= merged[-1][1] + 0.15:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]), voice)
        else:
            merged.append((a, b, voice))
    return merged


def apply_turns(frames, tracks, turns, activities, fps, lag, floor, margin):
    """Require a clear motion lead. Never infer a face from speaker numbering."""
    if not turns:
        return 0
    n = len(frames)
    voices = [set() for _ in frames]
    for start, end, voice in turns:
        for i in range(max(0, math.ceil(start * fps)), min(n, math.ceil(end * fps))):
            voices[i].add(voice)
    scores = defaultdict(dict)
    visible = defaultdict(list)
    for track in tracks:
        label = track.get("panel_label")
        if label not in activities:
            continue
        for i in range(max(0, -lag, math.ceil(track["start_s"] * fps) - lag),
                       min(n, n - lag, int(track["end_s"] * fps) + 1 - lag)):
            if len(voices[i]) != 1:
                continue
            key = (track["shot_id"], next(iter(voices[i])))
            value = float(activities[label][i + lag])
            scores[key][label] = scores[key].get(label, 0.0) + value
            visible[key].append((i, label))
    matched = 0
    for key, evidence in scores.items():
        ranked = sorted(evidence, key=evidence.get, reverse=True)
        best = ranked[0]
        indices = [i for i, label in visible[key] if label == best]
        if len(indices) < fps * 0.20 or evidence[best] < floor * len(indices):
            continue
        if len(ranked) > 1 and evidence[best] <= margin * evidence[ranked[1]]:
            continue
        for i in indices:
            frames[i].update(speaker=best, diarized=True, confidence=0.8)
            matched += 1
    return matched
