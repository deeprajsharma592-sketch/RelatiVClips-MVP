"""
Taste selector — given hook candidates + LLM response, produce final
clip objects ready for the renderer.

This is the glue between the LLM's edit commands and the renderer's
input format. It also applies the quality floor and dedupes.

The deterministic pre-filter (``backend/taste/prefilter.py``) runs before the
LLM: it snaps windows to word boundaries, drops dead candidates, dedupes by
IoU and ranks by hook density/payoff/novelty/energy/pause quality. The model
then chooses taste from a clean shortlist of at most 12.
"""
from typing import List, Dict, Optional, Tuple
import logging
import re

from ..utils.config import CLIP_DURATION_HARD_MIN, CLIP_DURATION_HARD_MAX
from .prefilter import (  # noqa: F401 — re-exported for the pipeline + tests
    DEFAULT_TOP_K,
    dedupe_overlapping,
    iou,
    prefilter_candidates,
    snap_candidates_to_words,
)

log = logging.getLogger(__name__)

# Duration bounds: sweet spot for viral short-form (Shorts / Reels / TikTok: 30s - 90s)
CLIP_DURATION_MIN = float(CLIP_DURATION_HARD_MIN)
CLIP_DURATION_MAX = min(90.0, float(CLIP_DURATION_HARD_MAX))
QUALITY_FLOOR = 0.7  # per PIPELINE-VISION.md: never ship < 0.7

SENTENCE_TERMINATORS = ".!?"


def snap_to_sentence_boundary(
    start: float,
    end: float,
    transcript: Optional[Dict],
    video_duration: float,
    min_dur: float = CLIP_DURATION_MIN,
    max_dur: float = CLIP_DURATION_MAX,
    lead_in_s: float = 0.0,
) -> Tuple[float, float]:
    """Snap start/end timestamps to clean sentence boundaries.

    Ensures the clip starts on the first word of a thought (optionally adding
    ``lead_in_s`` breath lead-in without colliding with the previous sentence)
    and ends after a sentence-closing punctuation mark.
    """
    video_duration = max(0.0, float(video_duration or 0.0))
    start = max(0.0, float(start))
    end = max(start, float(end))
    source_ceiling = video_duration if video_duration > 0 else max(end, start + max_dur)
    if not transcript or not transcript.get("segments"):
        bounded_end = min(source_ceiling, max(end, start + min_dur))
        bounded_start = max(0.0, start - max(0.0, float(lead_in_s)))
        if bounded_end - bounded_start < min_dur:
            bounded_start = max(0.0, bounded_end - min_dur)
        if bounded_end - bounded_start > max_dur:
            bounded_end = bounded_start + max_dur
        return bounded_start, bounded_end

    segments = transcript.get("segments") or []
    sentence_starts = {float(seg.get("start", 0)) for seg in segments}
    sentence_ends = {
        float(seg.get("end", 0))
        for seg in segments
        if any(mark in str(seg.get("text") or "").strip() for mark in SENTENCE_TERMINATORS)
    }
    all_ends = [float(seg.get("end", 0)) for seg in segments if seg.get("end") is not None]
    for seg in segments:
        words = seg.get("words") or []
        for index, word in enumerate(words):
            if word.get("end") is not None:
                all_ends.append(float(word["end"]))
            text = str(word.get("word") or word.get("w") or "")
            if any(mark in text for mark in SENTENCE_TERMINATORS):
                sentence_ends.add(float(word.get("end", word.get("start", 0))))
                if index + 1 < len(words):
                    sentence_starts.add(float(words[index + 1].get("start", 0)))

    nearby_starts = [value for value in sentence_starts if 0 <= value <= source_ceiling and abs(value - start) <= 3.5]
    snapped_start = min(nearby_starts, key=lambda value: abs(value - start)) if nearby_starts else start
    if lead_in_s > 0.0:
        prev_ends = [e for e in all_ends if e <= snapped_start + 1e-4]
        prev_end = max(prev_ends) if prev_ends else 0.0
        max_safe_lead = max(0.0, snapped_start - prev_end - 0.03) if prev_ends else snapped_start
        snapped_start = max(0.0, round(snapped_start - min(float(lead_in_s), max_safe_lead), 3))

    valid_ends = [
        value for value in sentence_ends
        if min_dur <= value - snapped_start <= max_dur and value <= source_ceiling
    ]
    snapped_end = min(valid_ends, key=lambda value: abs(value - end)) if valid_ends else min(source_ceiling, max(end, snapped_start + min_dur))

    if snapped_end - snapped_start < min_dur:
        snapped_start = max(0.0, snapped_end - min_dur)
    if snapped_end - snapped_start > max_dur:
        eligible = [value for value in sentence_ends if min_dur <= value - snapped_start <= max_dur]
        snapped_end = max(eligible) if eligible else snapped_start + max_dur
    snapped_end = min(source_ceiling, snapped_end)

    return snapped_start, snapped_end


def rank_candidates(
    candidates: List[Dict],
    llm_response: Optional[List[Dict]],
    video_duration: float,
    transcript: Optional[Dict] = None,
) -> List[Dict]:
    """Combine hook candidates with the LLM's selection into final clips.

    Args:
        candidates: Hook candidates from stage 3.
        llm_response: Parsed output from `icl.parse_response`, or None
            if the LLM call failed.
        video_duration: Source video duration, for bounds checking.

    Returns:
        List of final clip dicts in the renderer input format:
          {start, end, hook_score, edit_reason, suggested_caption,
           suggested_hashtags}
    """
    if not candidates:
        return []

    if not llm_response:
        log.warning("No LLM response — falling back to top-N hook candidates")
        return _fallback_selection(candidates, video_duration)

    # Map LLM's moment_index (new) OR candidate_index (legacy) to actual
    # candidate. We accept both because parse_moment_response emits
    # `moment_index` while the older parse_response emitted `candidate_index`.
    final = []
    used_starts: list = []
    for sel in llm_response:
        # Normalize field names — accept both the new (moment_index / reason
        # / caption / hashtags) and legacy (candidate_index / edit_reason /
        # suggested_caption / suggested_hashtags) keys.
        idx_raw = sel.get("moment_index", sel.get("candidate_index"))
        if idx_raw is None:
            log.warning(f"LLM pick missing index field, skipping: {sel}")
            continue
        try:
            idx = int(idx_raw) - 1  # 1-indexed in both schemas
        except (TypeError, ValueError):
            log.warning(f"LLM pick has non-integer index {idx_raw!r}, skipping")
            continue
        if idx < 0 or idx >= len(candidates):
            log.warning(f"LLM referenced out-of-range candidate {idx+1}, skipping")
            continue
        cand = candidates[idx]

        # NOTE: The LLM is the final word on what makes a good clip. It can
        # pick a low-energy valley moment for narrative reasons. The quality
        # floor only applies to the energy-peak fallback path (below).
        # We do enforce duration bounds, dedup, and the video-duration cap.

        # If sel contains direct narrative start/end timestamps, honor them
        if "start" in sel and "end" in sel and float(sel["end"]) > float(sel["start"]):
            start = max(0.0, float(sel["start"]))
            end = min(video_duration, float(sel["end"]))
        else:
            # Apply trim offsets (new: trim_start/trim_end, legacy: trim_start_offset)
            start = max(0.0, cand["start"] + sel.get("trim_start", sel.get("trim_start_offset", 0)))
            end = min(video_duration, cand["end"] + sel.get("trim_end", sel.get("trim_end_offset", 0)))

        # Snap to clean sentence boundaries with ~0.3s breath lead-in
        cand_tr = transcript or cand.get("transcript")
        if cand_tr:
            start, end = snap_to_sentence_boundary(start, end, cand_tr, video_duration, lead_in_s=0.30)

        # Enforce duration window
        if end - start < CLIP_DURATION_MIN:
            end = min(video_duration, start + CLIP_DURATION_MIN)
        if end - start > CLIP_DURATION_MAX:
            end = start + CLIP_DURATION_MAX

        # Dedupe (within 1s of an already-selected clip)
        if any(abs(start - s) < 1.0 for s in used_starts):
            continue
        used_starts.append(start)

        # Normalize the text fields — accept either the new (caption / hashtags
        # / reason) or the legacy (suggested_caption / suggested_hashtags /
        # edit_reason) names.
        caption = sel.get("caption", sel.get("suggested_caption", "")) or ""
        hashtags = sel.get("hashtags", sel.get("suggested_hashtags", "")) or ""
        edit_reason = sel.get("reason", sel.get("edit_reason", "")) or ""

        final.append({
            "start": round(start, 3),
            "end": round(end, 3),
            "hook_score": cand.get("hook_score", 0),
            **story_metadata(cand),
            "edit_reason": edit_reason,
            **story_metadata({**cand, **sel}),
            "description": sel.get("description", ""),
            "caption": caption,
            "hashtags": hashtags,
            "viral_title": sel.get("viral_title", "") or _default_viral_title(edit_reason),
        })

    if not final:
        log.warning("LLM response was empty after filtering — falling back")
        return _fallback_selection(candidates, video_duration, transcript=transcript)

    return final


def prefilter_for_llm(
    candidates: List[Dict],
    transcript: Optional[Dict] = None,
    *,
    top_k: int = DEFAULT_TOP_K,
) -> List[Dict]:
    """Deterministic shortlist for the selection prompt (word-snapped, deduped).

    This is the pipeline entry point for the C3 pre-filter: the LLM should
    never see a candidate that starts mid-word, duplicates another window, or
    has no words in its first three seconds.
    """
    return prefilter_candidates(candidates, transcript=transcript, top_k=top_k)


def _fallback_selection(
    candidates: List[Dict],
    video_duration: float,
    transcript: Optional[Dict] = None,
) -> List[Dict]:
    """If LLM is unavailable, pick the top 3 hook candidates that meet
    the quality floor. Better than nothing; not as good as taste-aware."""
    qualified = [c for c in candidates if c.get("hook_score", 0) >= QUALITY_FLOOR]
    if not qualified:
        # If nothing meets the floor, just take top 3 (the whole point is we
        # still ship something rather than nothing).
        qualified = candidates[:3]

    final = []
    for cand in qualified[:3]:
        start = max(0.0, cand["start"])
        end = min(video_duration, start + 35.0)  # default 35s natural clip
        cand_tr = transcript or cand.get("transcript")
        if cand_tr:
            start, end = snap_to_sentence_boundary(start, end, cand_tr, video_duration, lead_in_s=0.30)
        if end - start < CLIP_DURATION_MIN:
            end = min(video_duration, start + CLIP_DURATION_MIN)
        if end - start > CLIP_DURATION_MAX:
            end = start + CLIP_DURATION_MAX
        final.append({
            "start": round(start, 3),
            "end": round(end, 3),
            "hook_score": cand.get("hook_score", 0),
            **story_metadata(cand),
            "edit_reason": f"Fallback: top hook (score {cand.get('hook_score', 0):.2f})",
            "caption": "Highlight from the video",
            "hashtags": "#shorts #viral",
            "viral_title": "TOP MOMENT",
        })
    return final


def _default_viral_title(edit_reason: str) -> str:
    """Generate a fallback viral title when the LLM doesn't provide one.

    Pulls 2-4 strong words from the edit_reason. ALL CAPS, stop-scrolling tone.
    """
    import re
    # Words worth capitalizing (skip stopwords)
    stop = {"this", "that", "with", "from", "have", "will", "your", "they", "them", "what", "when", "make", "like", "into", "over", "just", "than", "then", "best", "good", "most", "very", "back", "work", "well"}
    words = re.findall(r"\b[A-Za-z]{3,}\b", edit_reason or "")
    picks = [w for w in words if w.lower() not in stop][:3]
    return " ".join(p.upper() for p in picks) if picks else "WATCH THIS"


def story_metadata(candidate):
    """Stable renderer metadata, including offline candidates."""
    plan = candidate.get("story_plan")
    plan = plan if isinstance(plan, dict) else {}
    context = candidate.get("edit_context")
    context = context if isinstance(context, dict) else {}
    list_fields = (
        "must_keep", "removable_context", "emotional_curve", "visual_opportunities",
        "caption_anchors", "audio_notes", "risk_flags",
    )
    return {
        "content_type": candidate.get("content_type") or candidate.get("arc_type") or candidate.get("category") or "story",
        "niche": candidate.get("niche") or "general",
        "story_plan": {key: plan.get(key, candidate.get(key + "_text", ""))
                       for key in ("hook", "arc", "payoff", "speaker_focus", "visual_style")},
        "edit_context": {
            "cold_open": context.get("cold_open", candidate.get("hook_quote", candidate.get("hook", ""))),
            **{key: context.get(key, []) if isinstance(context.get(key, []), list) else [] for key in list_fields},
            "pacing": context.get("pacing", ""),
        },
    }


def director_generate(prompt, provider_override=None):
    """Keep taste-provider priority; use the compatible scout endpoint as fallback."""
    import engine_config
    if engine_config.env_bool("EDIT_MOCK"):
        return "", None
    from ..llm.chain import call_with_fallback
    from ..llm.deepseek_client import compatible_generate
    try:
        text, provider = call_with_fallback(prompt, provider_override=provider_override)
        if text:
            return text, provider
    except Exception:
        log.warning("Taste providers unavailable; trying compatible endpoint")
    from .icl import select_system_prompt
    text = compatible_generate(select_system_prompt(prompt) + "\n\n" + prompt)
    return text, "scout-compatible" if text else None


def scout_transcript(segments, llm_callable=None, *, window_size=160, overlap=24):
    """Visit every transcript window; preserve absolute times and speaker labels."""
    import json
    from ..llm.deepseek_client import compatible_generate
    from .icl import transcript_windows
    generate = llm_callable or compatible_generate
    candidates = []
    for window in transcript_windows(segments, window_size=window_size, overlap=overlap):
        prompt = ('Find complete, distinct story windows. Quality outranks quota. Return JSON '
                  '{"clips":[{"start":0,"end":20,"score":50,"snippet":"source words",'
                  '"content_type":"story","niche":"general","story_plan":'
                  '{"hook":"","arc":"","payoff":"","speaker_focus":"","visual_style":""}}]}. '
                  'Use absolute transcript timestamps; include setup and payoff, no invented dialogue.\n'
                  + json.dumps(window, ensure_ascii=False))
        found = None
        try:
            raw = generate(prompt)
            if raw:
                found = json.loads(raw).get("clips", [])
        except Exception:
            log.warning("Scout window failed; using deterministic candidates")
        if found is None:
            found = []
            for offset in range(0, len(window), 8):
                group = window[offset:offset+8]
                if group:
                    found.append(dict(start=group[0]["start"], end=group[-1]["end"],
                                      snippet=" ".join(s.get("text", "") for s in group), score=0.4))
        for candidate in found:
            try:
                start, end = float(candidate["start"]), float(candidate["end"])
                if not (float(window[0]["start"]) <= start < end <= float(window[-1]["end"])):
                    continue
                if any(abs(c["start"]-start) < 1 and abs(c["end"]-end) < 1 for c in candidates):
                    continue
                candidates.append({**candidate, "start": start, "end": end,
                                   "snippet": " ".join(s.get("text", "") for s in window
                                                       if float(s["end"]) > start and float(s["start"]) < end),
                                   **story_metadata(candidate)})
            except (KeyError, TypeError, ValueError):
                continue
    return candidates
