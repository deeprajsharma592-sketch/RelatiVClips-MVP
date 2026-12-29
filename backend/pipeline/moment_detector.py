"""
Moment detector — the single signal source for the pipeline.

Replaces the old "download audio → run energy peaks → run hook detector" path
with a timestamped-transcript-first flow.

Priority (cost-ordered, cheapest first):
  1. YouTube captions (free) → detect moments from word density + pauses
  2. Audio download → Whisper transcription (only if captions fail)

A "moment" is a candidate 10-25s window that might be a good clip. The
LLM is given a ranked list of moments and picks 2-5 to actually cut.

What gets detected:
  - complete ideas and content signals in timestamped text
  - word-density changes and meaningful pauses
  - story windows with enough context for the LLM to judge the payoff

The LLM receives the timestamped transcript so it can judge self-contained
story arcs rather than treating loudness as taste.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
import logging
import subprocess
import tempfile

from ..services.pipeline_metrics import timed

from ..taste.icl import Moment  # canonical type — defined in taste/icl.py
from .transcript_fetcher import (
    _try_ytdlp_transcript,
    _try_monid_transcript,
    normalize_transcript_segments,
    _download_audio,
)

log = logging.getLogger(__name__)


@dataclass
class Moment:
    """One candidate 10-25s window that might be a good clip.

    Carries BOTH text and audio context so the LLM can verify clips:
      - text snippet (8-20 words) for content
      - signal_type for audio characterisation (peak/valley/steep_peak/...)
      - audio_features dict with raw energy + transition values
      - source (caption_peak | audio_steep_peak | merged_text_audio | ...)
    """
    index: int
    start: float
    end: float
    signal_type: str  # "peak" | "valley" | "density" | "silence" | "steep_peak" | "steep_valley"
    score: float
    snippet: str = ""           # 8-20 words of text context
    source: str = ""            # "caption_peak" | "audio_steep_peak" | "merged_text_audio" | ...
    story_position: float = 0.0 # 0.0 (start) - 1.0 (end)
    audio_features: Dict = field(default_factory=dict)
    # e.g. {"relative_rise": 2.4, "peak_s": 142.3, "relative_drop": 0.3,
    #       "trough_s": 87.1, "mean_energy": 0.04, "peak_energy": 0.18}

    def to_prompt_line(self) -> str:
        """Format for the ICL prompt — terse, single line, includes both
        text snippet and audio descriptor so the LLM can verify."""
        dur = self.end - self.start
        snip = (self.snippet[:80] + "…") if len(self.snippet) > 80 else self.snippet
        pos_pct = int(self.story_position * 100)
        af = self.audio_features or {}

        # Build audio descriptor (e.g. "AUDIO: peak +2.4× at 142.3s")
        audio_desc = ""
        if self.signal_type in ("steep_peak", "peak") and "relative_rise" in af:
            audio_desc = f"AUDIO: {self.signal_type} +{af['relative_rise']:.2f}× mean energy"
        elif self.signal_type in ("steep_valley", "valley") and "relative_drop" in af:
            audio_desc = f"AUDIO: {self.signal_type} -{af['relative_drop']:.2f}× mean energy (quiet beat)"
        elif self.signal_type == "density":
            audio_desc = "AUDIO: fast speech density"
        elif self.signal_type == "silence":
            audio_desc = "AUDIO: long silence / beat"

        return (
            f"[{self.index}] t={self.start:.1f}-{self.end:.1f}s ({dur:.0f}s, "
            f"{self.signal_type}, score={self.score:.2f}, pos={pos_pct}%) "
            f"{audio_desc} | TEXT: {snip!r}"
        )


# ---------------------------------------------------------------------------
# Caption-based moment detection (FREE path)
# ---------------------------------------------------------------------------


def _caption_moments_from_transcript(
    transcript: dict,
    video_duration_s: float,
) -> List[Moment]:
    """
    Detect candidate moments from YouTube captions alone — NO audio download.

    Signal 1: WORD DENSITY peaks — moments where many words are crammed into
              a short window. Proxy for "excited speech, fast talker, emphasis."

    Signal 2: PAUSE valleys — gaps between caption blocks. Proxy for "dramatic
              pause, awkward silence, beat before a reveal."

    Returns top 15-20 candidate moments, ranked by score.
    """
    segs = transcript.get("segments", [])
    if not segs or len(segs) < 2:
        return []

    # Compute word density per second for each segment
    densities: List[Tuple[float, float, float, int]] = []
    # tuple: (start, end, words_per_sec, word_count)
    for s in segs:
        dur = max(0.001, float(s.get("end", 0)) - float(s.get("start", 0)))
        words = len((s.get("text") or "").split())
        if words == 0:
            continue
        densities.append((float(s["start"]), float(s["end"]), words / dur, words))

    if not densities:
        return []

    # Compute mean density for thresholds
    density_values = [d[2] for d in densities]
    mean_density = sum(density_values) / len(density_values)
    peak_threshold = mean_density * 1.5  # 1.5x mean = "fast"
    valley_threshold = mean_density * 0.4  # <40% of mean = "slow / drag"

    moments: List[Moment] = []

    # Detect density peaks: cluster of high-density segments
    in_peak = False
    peak_start = 0.0
    peak_end = 0.0
    peak_words: List[str] = []
    for s in segs:
        dur = max(0.001, float(s.get("end", 0)) - float(s.get("start", 0)))
        words = len((s.get("text") or "").split())
        density = words / dur if dur > 0 else 0
        is_dense = density >= peak_threshold
        if is_dense:
            if not in_peak:
                in_peak = True
                peak_start = float(s["start"])
            peak_end = float(s["end"])
            peak_words.extend((s.get("text") or "").split())
        else:
            if in_peak:
                # End of peak region: expand from peak_start forward to capture a complete 30-60s thought
                if peak_end - peak_start >= 2.0 and len(peak_words) >= 4:
                    snippet = " ".join(peak_words[:12])
                    clip_start = max(0.0, peak_start - 2.0)
                    clip_end = clip_start + 35.0
                    for s_seg in segs:
                        s_end = float(s_seg.get("end", 0))
                        s_text = (s_seg.get("text") or "").strip()
                        if s_end - clip_start >= 30.0:
                            clip_end = s_end
                            if any(s_text.endswith(p) for p in (".", "!", "?")):
                                break
                            if s_end - clip_start >= 65.0:
                                break
                    moments.append(Moment(
                        index=0,  # filled in later
                        start=round(clip_start, 2),
                        end=round(min(video_duration_s if video_duration_s > 0 else clip_end, clip_end), 2),
                        signal_type="density",
                        score=min(1.0, (peak_end - peak_start) / 15.0 * 0.7 + 0.3),
                        snippet=snippet,
                        source="caption_density",
                        story_position=peak_start / max(1.0, video_duration_s),
                    ))
                in_peak = False
                peak_words = []
    if in_peak and peak_end - peak_start >= 2.0 and peak_words:
        snippet = " ".join(peak_words[:12])
        clip_start = max(0.0, peak_start - 2.0)
        clip_end = clip_start + 35.0
        for s_seg in segs:
            s_end = float(s_seg.get("end", 0))
            s_text = (s_seg.get("text") or "").strip()
            if s_end - clip_start >= 30.0:
                clip_end = s_end
                if any(s_text.endswith(p) for p in (".", "!", "?")):
                    break
                if s_end - clip_start >= 65.0:
                    break
        moments.append(Moment(
            index=0,
            start=round(clip_start, 2),
            end=round(min(video_duration_s if video_duration_s > 0 else clip_end, clip_end), 2),
            signal_type="density",
            score=min(1.0, (peak_end - peak_start) / 15.0 * 0.7 + 0.3),
            snippet=snippet,
            source="caption_density",
            story_position=peak_start / max(1.0, video_duration_s),
        ))

    # Detect pause valleys: gaps >= 1.5s between caption blocks
    for i in range(1, len(segs)):
        prev_end = float(segs[i - 1].get("end", 0))
        cur_start = float(segs[i].get("start", 0))
        gap = cur_start - prev_end
        if gap >= 1.5:
            # The valley is the hook trigger; the clip window expands forward for a complete 30s-60s thought
            clip_start = max(0, prev_end - 1.0)
            clip_end = clip_start + 35.0
            for future_seg in segs[i:]:
                f_end = float(future_seg.get("end", 0))
                f_text = (future_seg.get("text") or "").strip()
                if f_end - clip_start >= 30.0:
                    clip_end = f_end
                    if any(f_text.endswith(p) for p in (".", "!", "?")):
                        break
                    if f_end - clip_start >= 60.0:
                        break
            # Use surrounding text as the snippet
            before_text = (segs[i - 1].get("text") or "").strip()
            after_text = (segs[i].get("text") or "").strip()
            snippet = f"{before_text[-30:].strip()} …[pause]… {after_text[:30].strip()}".strip()
            if not snippet:
                snippet = "[dramatic pause]"
            moments.append(Moment(
                index=0,
                start=round(clip_start, 2),
                end=round(min(video_duration_s if video_duration_s > 0 else clip_end, clip_end), 2),
                signal_type="silence",
                score=min(1.0, gap / 4.0 * 0.6 + 0.4),
                snippet=snippet,
                source="caption_pause",
                story_position=prev_end / max(1.0, video_duration_s),
            ))

    # Sort by score, take top 20
    moments.sort(key=lambda m: m.score, reverse=True)
    top = moments[:20]
    # Re-index
    for i, m in enumerate(top, 1):
        m.index = i
    return top


# Words/phrases that strongly suggest a "compelling story moment"
STORY_INTENSIFIERS = {
    # Strong emotions / reactions
    "insane", "crazy", "nuts", "unbelievable", "shocking", "incredible",
    "literally", "absolutely", "totally", "completely", "actually",
    "honestly", "seriously", "obviously", "clearly", "evidently",
    # Story beats
    "realized", "realize", "discovered", "discover", "found", "find",
    "happened", "happens", "remember", "forgot", "thought", "knew",
    "secret", "truth", "actually", "honestly", "turns out", "guess what",
    # Punch / takeaway
    "never", "always", "forever", "worst", "best", "only", "must",
    "should", "need to", "have to", "gotta", "want to",
    # Money / numbers
    "thousand", "million", "billion", "dollars", "bucks", "rich",
    "broke", "poor", "free", "cost",
    # Contrast / reveal
    "but", "however", "yet", "except", "instead", "actually",
    "wait", "hold on", "stop", "no way", "are you serious",
}

# Words that mark "I have a story" / first-person
FIRST_PERSON = {"i", "i'm", "i've", "i'll", "i'd", "me", "my", "mine",
                "we", "we're", "we've", "we'll", "us", "our", "ours"}


def _content_signal_score(text: str) -> tuple[float, list[str]]:
    """Score a caption segment for STORY-CONTENT signals.

    Returns (score 0-1, list of reasons). Looks for:
      - numbers (digits, "thousand", "million")
      - intensifiers from STORY_INTENSIFIERS
      - first-person pronouns
      - question marks (curiosity hook)
      - exclamations (emotion)
      - capitalized words (often proper nouns, names, brands)
    """
    if not text:
        return 0.0, []
    text_l = text.lower()
    words = text_l.split()
    reasons: list[str] = []

    score = 0.0

    # Numbers
    has_number = any(ch.isdigit() for ch in text)
    if has_number:
        score += 0.25
        reasons.append("has number")

    # Money keywords
    money_words = {"thousand", "million", "billion", "dollars", "bucks", "$", "€", "£"}
    if any(w in text_l for w in money_words):
        score += 0.2
        reasons.append("money reference")

    # Intensifiers
    int_count = sum(1 for w in words if w in STORY_INTENSIFIERS)
    if int_count:
        score += min(0.3, int_count * 0.1)
        reasons.append(f"{int_count} intensifier(s)")

    # First-person
    fp_count = sum(1 for w in words if w in FIRST_PERSON)
    if fp_count:
        score += min(0.2, fp_count * 0.07)
        reasons.append(f"{fp_count} 1st-person")

    # Questions (curiosity hook)
    if "?" in text:
        score += 0.15
        reasons.append("question")

    # Exclamations
    if "!" in text:
        score += 0.1
        reasons.append("exclamation")

    # Capitalized words (proper nouns, names, brands — 2+ caps mid-sentence)
    cap_words = [w for w in text.split() if len(w) > 2 and w[0].isupper()]
    if len(cap_words) >= 2:
        score += 0.1
        reasons.append(f"{len(cap_words)} proper noun(s)")

    # Quote marks (someone is being quoted — punchline / reveal)
    if '"' in text or '"' in text or '"' in text:
        score += 0.15
        reasons.append("quote")

    return min(1.0, score), reasons


def _content_signal_moments(
    transcript: dict,
    video_duration_s: float,
    min_score: float = 0.25,
) -> List[Moment]:
    """Find candidate moments based on STORY CONTENT signals, not just
    word density. Looks for segments with high content-score (numbers,
    intensifiers, first-person, questions, quotes) and clusters adjacent
    high-scoring segments into 10-20s windows.

    This complements _caption_moments_from_transcript (density/pause) for
    the common case of uniform-speed auto-captions where density peaks
    don't fire.
    """
    segs = transcript.get("segments", [])
    if not segs or len(segs) < 2:
        return []

    # Score each segment
    scored: list[tuple[int, float, list[str]]] = []
    for i, s in enumerate(segs):
        text = (s.get("text") or "").strip()
        if not text:
            continue
        score, reasons = _content_signal_score(text)
        if score >= min_score:
            scored.append((i, score, reasons))

    if not scored:
        return []

    # Cluster adjacent high-scoring segments (within 3s of each other)
    clusters: list[list[tuple[int, float, list[str]]]] = []
    current: list[tuple[int, float, list[str]]] = []
    last_end = 0.0
    for i, sc, rs in scored:
        seg = segs[i]
        start = float(seg.get("start", 0))
        end = float(seg.get("end", 0))
        if not current or start - last_end <= 3.0:
            current.append((i, sc, rs))
        else:
            clusters.append(current)
            current = [(i, sc, rs)]
        last_end = end
    if current:
        clusters.append(current)

    moments: list[Moment] = []
    for cluster in clusters:
        if len(cluster) < 1:
            continue
        first_i = cluster[0][0]
        last_i = cluster[-1][0]
        start = float(segs[first_i].get("start", 0))
        end = float(segs[last_i].get("end", 0))
        # Build snippet from cluster text
        texts = [(segs[i].get("text") or "").strip() for i, _, _ in cluster]
        snippet = " ".join(texts)[:100]
        # Score = mean of cluster scores, boosted by cluster size
        mean_score = sum(sc for _, sc, _ in cluster) / len(cluster)
        cluster_bonus = min(0.2, (len(cluster) - 1) * 0.05)
        all_reasons = sorted({r for _, _, rs in cluster for r in rs})
        final_score = min(1.0, mean_score + cluster_bonus)
        # Ensure short-form narrative duration (30s - 75s)
        win_dur = end - start
        if win_dur < 30.0:
            for j in range(last_i + 1, len(segs)):
                s_end = float(segs[j].get("end", 0))
                s_text = (segs[j].get("text") or "").strip()
                if s_end - start >= 30.0:
                    end = s_end
                    if any(s_text.endswith(p) for p in (".", "!", "?")):
                        break
                    if s_end - start >= 70.0:
                        break
        elif win_dur > 90.0:
            end = start + 90.0
        reasons_str = ",".join(all_reasons[:3])
        moments.append(Moment(
            index=0,
            start=round(start, 2),
            end=round(end, 2),
            signal_type="content",
            score=final_score,
            snippet=snippet or f"[content: {reasons_str}]",
            source="caption_content",
            story_position=start / max(1.0, video_duration_s),
            audio_features={"content_signals": all_reasons[:5]},
        ))

    moments.sort(key=lambda m: m.score, reverse=True)
    return moments[:15]


def _pad_with_temporal_candidates(
    moments: List["Moment"],
    video_duration_s: float,
    target_count: int = 3,
    window: Optional[Tuple[float, float]] = None,
) -> List["Moment"]:
    """Ensure we always have at least `target_count` candidate moments.

    If caption-based detection returned fewer (which happens for videos with
    monotonous pacing — no density peaks, no long pauses), divide the active
    interval into N equal temporal segments and add a "temporal" candidate at
    the center of each segment that doesn't already contain a real moment.

    The padded candidates have low score (0.4) so they never outrank real
    density/silence peaks, but they guarantee the LLM/fallback always has
    enough material to pick from. Result: always NUM_CLIPS_YOUTUBE clips
    instead of 0-1 when captions are monotonous.
    """
    bounds_start = float(window[0]) if window else 0.0
    bounds_end = min(float(window[1]), float(video_duration_s)) if (window and video_duration_s) else float(window[1] if window else video_duration_s)
    span = bounds_end - bounds_start
    if len(moments) >= target_count or span < 30.0:
        return moments

    seg_dur = span / target_count
    used_segs = set()
    for m in moments:
        idx = int((m.start - bounds_start) / seg_dur)
        if 0 <= idx < target_count:
            used_segs.add(idx)

    padded = list(moments)
    for i in range(target_count):
        if i in used_segs:
            continue
        # Target natural 35s - 65s story arcs, centered on the segment
        dur = min(max(32.0, seg_dur * 0.7), 65.0)
        center = bounds_start + (i + 0.5) * seg_dur
        start = max(bounds_start, center - (dur * 0.5))
        end = min(bounds_end, start + dur)
        padded.append(Moment(
            index=0,  # re-indexed later
            start=round(start, 2),
            end=round(end, 2),
            signal_type="temporal",
            score=0.4,  # below real peaks (0.6+) but above noise
            snippet=f"[temporal segment {i+1}/{target_count} — {start:.0f}s to {end:.0f}s]",
            source="temporal_padding",
            story_position=center / max(1.0, video_duration_s),
        ))

    # Re-sort by score, re-index, keep top 20
    padded.sort(key=lambda m: m.score, reverse=True)
    top = padded[:20]
    for i, m in enumerate(top, 1):
        m.index = i
    return top


# ---------------------------------------------------------------------------
# Audio-based moment detection (FALLBACK path — only if captions fail)
# ---------------------------------------------------------------------------


def _audio_moments_from_file(
    audio_path: str,
    video_duration_s: float,
) -> List[Moment]:
    """
    Detect candidate moments from audio alone — peaks, valleys, AND steep
    transitions. Used when YouTube captions are unavailable.

    All four signal types are returned, ranked by score, deduped by
    window overlap (higher score wins). The LLM/fallback picks from
    the unified list.
    """
    # Legacy helper retained for callers outside the transcript-first YouTube
    # pipeline. Keep the heavy optional dependency out of module startup.
    from . import audio_analysis

    result = audio_analysis.analyze_audio_peaks_and_valleys(audio_path)
    moments: List[Moment] = []

    # Top 8 sustained peaks
    for i, p in enumerate(result.get("peaks", [])[:8], 1):
        start = max(0, p["timestamp"] - 4.0)
        dur = 35.0 + (i % 4) * 8.0  # naturally varies between 35s, 43s, 51s, 59s
        end = min(video_duration_s, start + dur)
        moments.append(Moment(
            index=i,
            start=round(start, 2),
            end=round(end, 2),
            signal_type="peak",
            score=min(1.0, p["relative_to_mean"] / 3.0),
            snippet="[audio peak — loud sustained moment]",
            source="audio_peak",
            story_position=start / max(1.0, video_duration_s),
            audio_features={
                "peak_s": float(p["timestamp"]),
                "relative_rise": float(p["relative_to_mean"]),
                "energy_score": float(p.get("energy_score", 0)),
            },
        ))

    # Top 5 sustained valleys
    for j, v in enumerate(result.get("valleys", [])[:5], 100):
        start = max(0, v["start"] - 2.0)
        dur = 36.0 + (j % 3) * 10.0  # naturally varies between 36s, 46s, 56s
        end = min(video_duration_s, start + dur)
        moments.append(Moment(
            index=j,
            start=round(start, 2),
            end=round(end, 2),
            signal_type="valley",
            score=v["score"],
            snippet=f"[audio valley — {v['duration_s']:.1f}s pause, depth={v['depth']:.2f}]",
            source="audio_valley",
            story_position=v["start"] / max(1.0, video_duration_s),
            audio_features={
                "trough_s": float((v["start"] + v["end"]) / 2),
                "relative_drop": float(v.get("depth", 0)),
                "duration_s": float(v.get("duration_s", 0)),
            },
        ))

    # Top 8 STEEP PEAKS — sudden loud transitions
    for k, sp in enumerate(result.get("steep_peaks", [])[:8], 200):
        moments.append(Moment(
            index=k,
            start=sp["start"],
            end=sp["end"],
            signal_type="steep_peak",
            score=sp["score"],
            snippet=f"[STEEP PEAK — sudden loud at {sp['peak_s']:.1f}s, +{sp['relative_rise']:.2f}× mean energy]",
            source="audio_steep_peak",
            story_position=sp["start"] / max(1.0, video_duration_s),
            audio_features={
                "peak_s": float(sp["peak_s"]),
                "relative_rise": float(sp["relative_rise"]),
            },
        ))

    # Top 8 STEEP VALLEYS — sudden quiet transitions (the "wait for it" beats)
    for m, sv in enumerate(result.get("steep_valleys", [])[:8], 300):
        moments.append(Moment(
            index=m,
            start=sv["start"],
            end=sv["end"],
            signal_type="steep_valley",
            score=sv["score"],
            snippet=f"[STEEP VALLEY — sudden quiet at {sv['trough_s']:.1f}s, -{sv['relative_drop']:.2f}× mean energy]",
            source="audio_steep_valley",
            story_position=sv["start"] / max(1.0, video_duration_s),
            audio_features={
                "trough_s": float(sv["trough_s"]),
                "relative_drop": float(sv["relative_drop"]),
            },
        ))

    # Dedupe overlapping moments — keep highest score
    moments = _dedupe_overlapping(moments, overlap_frac=0.5)
    moments.sort(key=lambda m: m.score, reverse=True)

    # Pad with temporal candidates if too few real audio moments
    moments = _pad_with_temporal_candidates(moments, video_duration_s, target_count=3)
    # Re-index
    for i, m in enumerate(moments[:20], 1):
        m.index = i
    return moments[:20]


def _dedupe_overlapping(
    moments: List["Moment"],
    overlap_frac: float = 0.5,
) -> List["Moment"]:
    """Drop moments that overlap >overlap_frac with a higher-scored moment.

    Without this, the LLM gets 4× moments all pointing to the same punchline
    (one from text, one from peak, one from steep_peak, one from valley).

    `overlap_frac` is the fraction of the smaller window that must overlap
    with a higher-scored window for it to be dropped. 0.5 = generous,
    0.3 = strict.
    """
    if not moments:
        return []
    moments = sorted(moments, key=lambda m: m.score, reverse=True)
    kept: List["Moment"] = []
    for m in moments:
        m_dur = max(0.001, m.end - m.start)
        drop = False
        for k in kept:
            k_dur = max(0.001, k.end - k.start)
            # intersection
            inter = max(0.0, min(m.end, k.end) - max(m.start, k.start))
            # smaller of the two
            smaller = min(m_dur, k_dur)
            if inter / smaller >= overlap_frac:
                drop = True
                break
        if not drop:
            kept.append(m)
    return kept


def _merge_text_and_audio_moments(
    text_moments: List["Moment"],
    audio_moments: List["Moment"],
) -> List["Moment"]:
    """Combine text-based and audio-based moment lists, dedupe overlap, boost
    moments detected by BOTH sources (high confidence).

    A moment detected by both text AND audio is far more likely to be a real
    viral moment than one detected by only one source. We boost such moments
    by +0.15 (capped at 1.0) so the LLM/fallback ranks them higher.

    Returns a merged, deduped, sorted list of up to 20 moments.
    """
    if not audio_moments:
        return text_moments
    if not text_moments:
        return audio_moments

    # Tag each moment with which source type it is
    text_set = set(id(m) for m in text_moments)
    audio_set = set(id(m) for m in audio_moments)

    # Detect overlap between text and audio moments (any overlap = "both")
    def _overlaps(m, others):
        for o in others:
            if not (m.end <= o.start or m.start >= o.end):
                return True
        return False

    # Build combined list with dedupe
    all_moments = text_moments + audio_moments
    deduped = _dedupe_overlapping(all_moments, overlap_frac=0.4)

    # Boost moments that have BOTH text and audio support
    boosted: List["Moment"] = []
    for m in deduped:
        m_text = m in text_moments or _overlaps(m, text_moments)
        m_audio = m in audio_moments or _overlaps(m, audio_moments)
        if m_text and m_audio:
            # Both sources confirm this moment — boost
            boosted_m = Moment(
                index=m.index,
                start=m.start,
                end=m.end,
                signal_type=f"text+{m.signal_type}",
                score=min(1.0, m.score + 0.15),
                snippet=m.snippet,
                source="merged_text_audio",
                story_position=m.story_position,
            )
            boosted.append(boosted_m)
        else:
            boosted.append(m)

    boosted.sort(key=lambda m: m.score, reverse=True)
    return boosted[:20]


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def _transcribe_range(audio_path, task_id, log, window, duration):
    """Whisper sees only selected PCM; downstream operations use source time."""
    import tempfile
    import wave
    from .transcript_fetcher import _try_whisper_transcript, _PremiumYouTubeAudio

    if not window:
        return _try_whisper_transcript(audio_path, task_id, log)
    start, end = window
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "selection.wav")
        with wave.open(str(audio_path), "rb") as source, wave.open(path, "wb") as selected:
            rate = source.getframerate()
            selected.setparams(source.getparams())
            source.setpos(round(start * rate))
            remaining = min(source.getnframes(), round(end * rate)) - source.tell()
            while remaining > 0:
                frames = min(remaining, rate * 30)
                data = source.readframes(frames)
                if len(data) != frames * source.getnchannels() * source.getsampwidth():
                    raise ValueError("Truncated selection audio")
                selected.writeframesraw(data)
                remaining -= frames
        if isinstance(audio_path, _PremiumYouTubeAudio):
            path = _PremiumYouTubeAudio(path)
        result = _try_whisper_transcript(path, task_id, log)
    if result:
        result["duration_s"] = duration
        for segment in result.get("segments", []):
            for item in [segment, *(segment.get("words") or [])]:
                item["start"] += start
                item["end"] += start
    return result


def _validate_window_limit(
    duration: float,
    source_window: Optional[Tuple[int, int]],
    source_percent: Optional[Tuple[int, int]],
    max_source_duration_s: Optional[int],
) -> Optional[Tuple[int, int]]:
    """Resolve percentage selections, check source bounds, and enforce plan limit on selection."""
    window = source_window
    if max_source_duration_s or window or source_percent:
        from .source_window import resolve_percent
        if source_percent:
            window = resolve_percent(source_percent, duration)
        if window and not 0 <= window[0] < min(window[1], duration):
            raise ValueError("Selected timestamps exceed the video duration.")
        selected = (window[1] - window[0]) if window else duration
        if max_source_duration_s and selected > max_source_duration_s:
            raise RuntimeError(f"SOURCE_TOO_LONG: Select up to {max_source_duration_s // 60} minutes.")
    return window


def _score_transcript_moments(
    transcript: dict,
    duration_s: float,
    log: Callable,
    *,
    window: Optional[Tuple[int, int]] = None,
    retry_low_threshold: bool = False,
) -> List[Moment]:
    """Build merged density + content + temporal moments scoped to the active window."""
    text_moments = _caption_moments_from_transcript(transcript, duration_s)
    content_moments = _content_signal_moments(transcript, duration_s)
    moments = _merge_text_and_audio_moments(text_moments, content_moments)
    moments = _pad_with_temporal_candidates(moments, duration_s, target_count=3, window=window)
    if retry_low_threshold and len([m for m in moments if m.signal_type != "temporal"]) < 3:
        more_content = _content_signal_moments(transcript, duration_s, min_score=0.15)
        if more_content:
            moments = _merge_text_and_audio_moments(moments, more_content)
            log(f"  Added {len(more_content)} more low-threshold content moments → {len(moments)} total")
    for i, m in enumerate(moments[:20], 1):
        m.index = i
    return moments[:20]


def _enrich_youtube_metadata(source: str, info: dict) -> None:
    """Populate missing title, channel, description, and duration from YouTube metadata."""
    if info.get("duration_s") and info.get("title") and info.get("channel"):
        return
    try:
        from ..services.monid_client import resolve_youtube_video_meta

        meta = resolve_youtube_video_meta(source)
        if not meta:
            return
        if not info.get("duration_s") and meta.get("duration_s"):
            info["duration_s"] = float(meta["duration_s"])
        if not info.get("title") and meta.get("title"):
            info["title"] = str(meta["title"]).strip()
        if not info.get("channel") and meta.get("channel"):
            info["channel"] = str(meta["channel"]).strip()
        if not info.get("video_description") and meta.get("description"):
            info["video_description"] = str(meta["description"]).strip()
        if meta.get("source") and not info.get("metadata_source"):
            info["metadata_source"] = str(meta["source"])
    except Exception:
        pass


def detect_moments(
    source: str,
    task_id: str,
    precomputed_transcript: Optional[dict] = None,
    log: Optional[Callable] = None,
    precomputed_audio_path: Optional[str] = None,
    max_source_duration_s: Optional[int] = None,
    source_window: Optional[Tuple[int, int]] = None,
    source_percent: Optional[Tuple[int, int]] = None,
    duration_lookup: Optional[Callable] = None,
) -> Tuple[List[Moment], dict]:
    """
    Detect candidate moments for the LLM. Returns (moments, info).

    info contains:
      - source: "captions" | "whisper" | "none"
      - transcript: optional, the transcript used
      - audio_path: optional, the local audio file (if downloaded)
      - duration_s: video duration
    """
    if log is None:
        log = lambda m: None

    info: dict = {"source": "none", "duration_s": 0.0}

    # --- PATH 1: Captions first (free) ---
    transcript = precomputed_transcript
    if not transcript or not transcript.get("segments"):
        log("  Trying YouTube captions first (no audio download)...")
        with timed("captions"):
            transcript = _try_ytdlp_transcript(source, task_id, log)
        # Propagate auth errors so the router can surface a clear user message
        if transcript and transcript.get("auth_error"):
            info["auth_error"] = True
        # Free network fallback before downloading audio for Whisper. English
        # only here; non-English captions are preferred from Whisper.
        from ..utils.residential_downloader import pipeline_role
        if pipeline_role() != "premium" and (not transcript or not transcript.get("segments")):
            monid_transcript = _try_monid_transcript(source, log)
            if monid_transcript and str(monid_transcript.get("language", "en")).startswith("en"):
                transcript = monid_transcript
                info["transcript_source"] = "monid"
    else:
        log(f"  Using precomputed transcript ({len(transcript.get('segments', []))} segments)")

    if transcript and transcript.get("segments"):
        transcript = {**transcript, "segments": normalize_transcript_segments(transcript["segments"])}
        info["source"] = "captions"
        info["transcript"] = transcript
        # Enrich true video duration before falling back to last caption end
        # (captions often stop early before silent/music outros).
        segs = transcript["segments"]
        info["duration_s"] = float(transcript.get("duration_s") or 0)
        if transcript.get("title") and not info.get("title"):
            info["title"] = str(transcript["title"]).strip()
        if transcript.get("channel") and not info.get("channel"):
            info["channel"] = str(transcript["channel"]).strip()
        _enrich_youtube_metadata(source, info)
        info["duration_s"] = max(float(info.get("duration_s") or 0), float(segs[-1].get("end", 0)))
        if isinstance(info.get("transcript"), dict):
            if info.get("title") and not info["transcript"].get("title"):
                info["transcript"]["title"] = info["title"]
            if info.get("channel") and not info["transcript"].get("channel"):
                info["transcript"]["channel"] = info["channel"]

        window = _validate_window_limit(
            info["duration_s"], source_window, source_percent, max_source_duration_s
        )
        working_transcript = transcript
        if window:
            from .source_window import slice_transcript
            upper = min(window[1], info["duration_s"]) if info["duration_s"] else window[1]
            working_transcript = slice_transcript(transcript, window[0], upper)
            info["transcript"] = working_transcript
            if not working_transcript.get("segments"):
                raise ValueError("No usable moments in this range. Choose a longer section.")

        moments = _score_transcript_moments(
            working_transcript, info["duration_s"], log,
            window=window, retry_low_threshold=True,
        )
        log(f"  Built {len(moments)} merged candidate moments")
        return moments, info

    # --- PATH 2: Whisper transcript fallback ---
    log("  Captions unavailable — preparing audio for Whisper transcription")
    window = source_window
    source_seconds = 0
    if source_percent and not precomputed_audio_path and duration_lookup:
        source_seconds = duration_lookup()
        if source_seconds:
            window = _validate_window_limit(source_seconds, None, source_percent, max_source_duration_s)
    windowed_download = bool(window and not precomputed_audio_path)
    if windowed_download and max_source_duration_s and (window[1] - window[0]) > max_source_duration_s:
        raise RuntimeError(f"SOURCE_TOO_LONG: Select up to {max_source_duration_s // 60} minutes.")

    if windowed_download:
        from .cache import range_transcript_path, read_range_transcript, write_range_transcript
        from ..utils.residential_downloader import pipeline_role
        cache_path = range_transcript_path(source, window, pipeline_role())
        cached = read_range_transcript(cache_path)
        if cached:
            log("  Reusing selected YouTube transcript")
            duration = source_seconds or cached["duration_s"]
            cached["duration_s"] = duration
            info.update(source="whisper", transcript=cached, duration_s=duration,
                        transcript_source=cached.get("source") or "whisper")
            _enrich_youtube_metadata(source, info)
            info.pop("auth_error", None)
            return _score_transcript_moments(cached, duration, log, window=window), info

    with timed("download"):
        if windowed_download:
            audio_path = _download_audio(source, task_id, log, start=window[0], end=window[1])
        else:
            audio_path = precomputed_audio_path or _download_audio(source, task_id, log)
    if not audio_path:
        info["failure_stage"] = "audio_download"
        log("  Audio download also failed — returning empty moments")
        return [], info

    info["source"] = "audio"
    if not windowed_download:
        info["audio_path"] = audio_path
    info.pop("auth_error", None)
    # The full audio remains available for absolute-time rendering. When a
    # trimmed window was downloaded directly, it already contains only
    # [window[0], window[1]] and its timestamps are restored back to source time.
    duration = 0.0
    extract_duration = 0.0
    try:
        if windowed_download:
            from .ingestion import get_video_duration
            extract_duration = get_video_duration(str(audio_path))
            if extract_duration <= 0:
                raise ValueError("Selected timestamps exceed the video duration.")
            duration = source_seconds or (float(window[0]) + extract_duration)
        elif max_source_duration_s or window or source_percent:
            from .ingestion import get_video_duration
            duration = get_video_duration(str(audio_path))
            window = _validate_window_limit(
                duration, source_window, source_percent, max_source_duration_s
            )
            if window:
                extract_duration = min(window[1], duration) - window[0]
    except Exception:
        if not precomputed_audio_path:
            Path(audio_path).unlink(missing_ok=True)
        raise

    whisper_tr = None
    full_cache = None
    if not window and not precomputed_audio_path and source.startswith(("https://", "http://")):
        from .cache import audio_transcript_path, read_range_transcript, write_range_transcript
        from ..utils.residential_downloader import pipeline_role
        full_cache = audio_transcript_path(source, audio_path, pipeline_role())
    try:
        from .transcript_fetcher import _try_whisper_transcript, _PremiumYouTubeAudio
        if windowed_download:
            from .source_window import restore_source_times
            relative = _try_whisper_transcript(audio_path, task_id, log)
            if relative:
                whisper_tr = restore_source_times(relative, window[0], duration)
        elif window:
            from ..utils.config import FFMPEG_PATH
            from .source_window import restore_source_times
            with tempfile.TemporaryDirectory(dir=Path(audio_path).parent) as tmp:
                excerpt = str(Path(tmp) / "selection.wav")
                subprocess.run([
                    FFMPEG_PATH, "-nostdin", "-v", "error", "-ss", str(window[0]),
                    "-i", str(audio_path), "-t", str(extract_duration), "-vn",
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", excerpt,
                ], check=True, capture_output=True, timeout=180)
                if isinstance(audio_path, _PremiumYouTubeAudio):
                    excerpt = _PremiumYouTubeAudio(excerpt)
                relative = _try_whisper_transcript(excerpt, task_id, log)
                if relative:
                    whisper_tr = restore_source_times(relative, window[0], duration)
        else:
            whisper_tr = read_range_transcript(full_cache) if full_cache else None
            if whisper_tr:
                log("  Reusing verified audio transcript")
            else:
                whisper_tr = _try_whisper_transcript(audio_path, task_id, log)
                if full_cache and whisper_tr and whisper_tr.get("segments"):
                    write_range_transcript(full_cache, whisper_tr)
        if whisper_tr and whisper_tr.get("segments"):
            whisper_tr = {**whisper_tr, "segments": normalize_transcript_segments(whisper_tr["segments"])}
            info["transcript"] = whisper_tr
            info["source"] = "whisper"
            info["transcript_source"] = whisper_tr.get("source") or "whisper"
            info["duration_s"] = float(whisper_tr.get("duration_s") or whisper_tr["segments"][-1].get("end", 0.0))
            log(f"  Whisper transcription succeeded ({len(whisper_tr['segments'])} segments)")
    except Exception as exc:
        log(f"  Whisper transcription skipped: {type(exc).__name__}")
    finally:
        if windowed_download:
            try:
                Path(audio_path).unlink(missing_ok=True)
            except OSError:
                pass

    transcript = info.get("transcript")
    if not transcript or not transcript.get("segments"):
        if not precomputed_audio_path:
            try:
                Path(audio_path).unlink(missing_ok=True)
                info.pop("audio_path", None)
            except OSError:
                log("  Could not remove temporary transcription audio")
        if whisper_tr is None:
            info["failure_stage"] = "transcription"
        log("  Whisper did not produce a transcript — returning empty moments")
        return [], info

    if windowed_download:
        write_range_transcript(cache_path, transcript)
    _enrich_youtube_metadata(source, info)
    if isinstance(info.get("transcript"), dict):
        if info.get("title") and not info["transcript"].get("title"):
            info["transcript"]["title"] = info["title"]
        if info.get("channel") and not info["transcript"].get("channel"):
            info["transcript"]["channel"] = info["channel"]
    moments = _score_transcript_moments(transcript, info["duration_s"], log, window=window)
    log(f"  Built {len(moments)} candidate moments from Whisper transcript")
    return moments, info
