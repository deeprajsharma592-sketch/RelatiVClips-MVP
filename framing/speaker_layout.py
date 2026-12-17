"""Shot-local speaker evidence and minimum holds for panel prominence."""

from bisect import bisect_left
from collections import Counter
from statistics import fmean, pstdev


def _motion(track, start, end):
    samples = [s for s in track["samples"] if not s.get("bridge") and start <= s["t"] < end]
    if len(samples) < 3 or samples[-1]["t"] - samples[0]["t"] < 0.4:
        return 0.0
    # YuNet supplies motion directly. A raw mouth aspect ratio (MAR) only
    # measures openness, so use its variation for older landmark tracks.
    if "mouth" in samples[0]:
        motion = [s.get("mouth", 0.0) for s in samples]
        # One abrupt head movement is insufficient corroboration.
        return fmean(motion) if sum(m > 0.003 for m in motion) >= 2 else 0.0
    return pstdev(s.get("mar", 0.0) for s in samples)


class SpeakerFocus:
    """Use 0.6 s of agreement in 0.8 s. Reset at cuts and on disappearance."""

    def __init__(self, frames, shot_start, shot_end):
        self.frames = frames
        self.start = shot_start
        self.end = shot_end
        self.active = None
        self.hold_until = self.last_support = float("-inf")

    def _candidate(self, tracks, t):
        # This is an offline edit. Inspect the opening window once in full so
        # the first layout need not flash neutral during a confident opening.
        end = min(self.end, max(t, self.start + 0.8))
        start = max(self.start, end - 0.8)
        first = bisect_left(self.frames, start, key=lambda f: f["t"])
        stop = bisect_left(self.frames, end, lo=first, key=lambda f: f["t"])
        window = self.frames[first:stop]
        # Count time, not frames. Missing or sparse samples must not turn
        # two isolated labels into a sustained turn.
        votes = Counter()
        for i, frame in enumerate(window):
            floor = 0.6 if frame.get("diarized") else 0.7
            if not frame.get("speaker") or float(frame.get("confidence", 0)) < floor:
                continue
            if i + 1 < len(window):
                until = window[i + 1]["t"]
            elif i:
                until = min(end, 2 * frame["t"] - window[i - 1]["t"])
            else:
                continue
            votes[frame["speaker"]] += min(0.125, until - frame["t"])
        if not votes:
            return None
        label, duration = votes.most_common(1)[0]
        if duration < 0.6 - 1e-6:
            return None
        matches = [tr for tr in tracks if (tr.get("panel_label") or f"P{tr['track_id'] + 1}") == label]
        if len(matches) != 1:
            return None
        winner = matches[0]
        other = max((_motion(tr, start, end) for tr in tracks if tr is not winner), default=0)
        if _motion(winner, start, end) > max(0.003, 1.3 * other):
            return int(winner["track_id"])
        return None

    def update(self, tracks, t):
        if self.active not in {int(tr["track_id"]) for tr in tracks}:
            self.active = None
        if len(tracks) < 2 or not self.frames:
            self.active = None
            return None
        candidate = self._candidate(tracks, t)
        if candidate == self.active:
            self.last_support = t
        elif self.active is None or t >= self.hold_until - 1e-6:
            if candidate is not None:
                self.active = candidate
                self.hold_until = t + 2.0
                self.last_support = t
            elif t - self.last_support >= 0.8:
                self.active = None
        return self.active
