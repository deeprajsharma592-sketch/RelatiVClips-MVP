"""One local recovery pass for assessed stories that failed normal selection."""

from .. import segmentation
from .dedup_rank import calculate_overlap_ratio, dedup_and_rank_candidates
from .length_policy import apply_length_policy
from .refinement import snap_to_narrative_units, trim_dead_air
from ..pipeline.source_window import constrain_pick
from ..utils.config import CLIP_DURATION_HARD_MAX

# Minimum calibrated score (0-100) for a director-rejected reserve pick.
# Prompt scale defines 50-59 as usable and 60-69 as solid; 45 allows usable
# moments to fulfill the requested clip count while still rejecting weak junk.
MIN_RESERVE_SCORE = 45.0
MIN_FALLBACK_SCORE = 40.0


def transcript_reserves(candidates):
    """Preserve prefilter order without inventing director scores or titles."""
    return [dict(moment_index=i, start=c["start"], end=c["end"], chosen=False,
                 best_effort=True, snapped_text=c["snippet"])
            for i, c in enumerate(candidates, 1)
            if str(c.get("snippet") or "").strip() and c.get("end", 0) > c.get("start", 0)]


def unassessed_reserves(candidates, assessed_indices, exclude_ranges=()):
    """Best-effort picks for candidates the director never scored, indexed in place.

    The caller passes the full prefiltered candidate list and the set of
    1-based moment indices already assessed by the director, so top-up picks
    keep their real ``moment_index`` and resolve the right transcript units.
    ``exclude_ranges`` drops candidates that overlap an existing pick so the
    top-up never duplicates footage the director already selected.
    """
    reserves = []
    for index, candidate in enumerate(candidates, 1):
        if index in assessed_indices:
            continue
        text = str(candidate.get("snippet") or "").strip()
        start, end = float(candidate.get("start", 0)), float(candidate.get("end", 0))
        if not text or end <= start:
            continue
        if any(calculate_overlap_ratio({"start": start, "end": end},
                                       {"start": left, "end": right}) > 0.20
               for left, right in exclude_ranges):
            continue
        reserves.append(dict(moment_index=index, start=start, end=end, chosen=False,
                             best_effort=True, snapped_text=text))
    return reserves


def selection_top_up(selected, assessed_picks, candidates, target):
    """Reserve picks that can fill an explicit clip request after validation.

    ``selected`` is what already passed the deterministic checks, so the top-up
    is keyed on the real outcome instead of the director's chosen flags (the
    V2 clip schema carries none). Candidates the director scored and ranges
    already covered are excluded; returned picks keep their real indices.
    """
    if target <= 0 or len(selected) >= target:
        return []
    assessed = {int(p.get("moment_index", 0)) for p in assessed_picks if p.get("moment_index")}
    covered = [
        (float(p.get("start", 0)), float(p.get("end", 0)))
        for p in list(assessed_picks) + list(selected)
        if float(p.get("end", 0)) > float(p.get("start", 0))
    ]
    return unassessed_reserves(candidates, assessed, exclude_ranges=covered)


def _eligible(pick, *, min_reserve_score: float = MIN_RESERVE_SCORE):
    if pick.get("chosen") is False:
        # Legacy responses may have no calibrated score.
        score = pick.get("score")
        return score is None or min_reserve_score <= float(score) <= 100
    return pick.get("verified") or float(pick.get("confidence", 0)) >= 0.35


def _snap_fallback_candidate(pick, units, *, window, duration, max_duration):
    """Snap an assessed candidate to whole sentence units without dangling-pronoun rejection."""
    lower, upper = window or (0.0, duration or float("inf"))
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)
    raw_start = float(pick.get("start", 0.0))
    raw_end = float(pick.get("end", 0.0))
    if raw_end <= raw_start:
        return None
    snapped_s, snapped_e, inc_units = snap_to_narrative_units(raw_start, raw_end, units)
    snapped_s, snapped_e = trim_dead_air(snapped_s, snapped_e, inc_units)
    bounds = constrain_pick(snapped_s, snapped_e, window)
    if not bounds:
        return None
    start, end = bounds
    if not lower <= start < end <= upper:
        return None
    proposal = {
        **pick,
        "start": round(start, 2),
        "end": round(end, 2),
        "snapped_text": " ".join(u.text for u in inc_units).strip() or pick.get("snapped_text", ""),
        "best_effort": True,
    }
    candidate, _ = apply_length_policy(proposal, max_duration_s=limit)
    return candidate


def bounded_story(candidate, window, duration, max_duration):
    """Recheck duration after clipping to the source and requested range."""
    lower, upper = window or (0.0, float("inf"))
    bounds = constrain_pick(candidate["start"], candidate["end"],
                            (max(0, lower), min(upper, duration or float("inf"))))
    if not bounds:
        return None
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)
    checked, _ = apply_length_policy(
        {**candidate, "start": bounds[0], "end": bounds[1]}, max_duration_s=limit,
    )
    return checked


def select_checked_stories(
    picks,
    units,
    *,
    target,
    window,
    duration,
    max_duration,
    report,
    reserve_count: int = 0,
):
    """Keep passing stories, repair missing ones locally, then fill up to target (+ optional render reserves)."""
    selected = []
    goal = int(target) + max(0, int(reserve_count))
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)

    def add_distinct(candidate):
        bounded = bounded_story(candidate, window, duration, max_duration)
        if not bounded:
            return False
        if any(calculate_overlap_ratio(bounded, prev) > 0.20 for prev in selected):
            return False
        selected.append(bounded)
        return True

    eligible = [p for p in picks if _eligible(p)]
    if len(eligible) < len(picks):
        report(f"Skipped {len(picks) - len(eligible)} low-confidence or low-rated stories")

    def _selection_tier(pick):
        if pick.get("chosen") is not False and pick.get("role") != "alternate":
            return 0  # primary stories first
        if pick.get("role") == "alternate" or pick.get("is_alternate") is True:
            return 1  # qualified alternates before director rejects
        return 2      # director-rejected reserves

    for tier in (0, 1, 2):
        # Rank each tier separately so heat or overlap dedup cannot displace a
        # primary story with an alternate or a qualified alternate with a reject.
        group = [p for p in eligible if _selection_tier(p) == tier]
        if not group:
            continue
        refined = []
        failed = []
        reasons = []
        for pick in group:
            candidate, reason = segmentation.refine_clip_candidate(pick, units)
            if candidate:
                candidate, reason = apply_length_policy(candidate, max_duration_s=limit)
            if candidate:
                refined.append(candidate)
            else:
                failed.append(pick)
                reasons.append(reason)
        if reasons:
            report(f"Refinement rejected {len(reasons)} candidate(s): {', '.join(reasons[:3])}")

        for candidate in dedup_and_rank_candidates(refined, merge_adjacent=target == 1):
            passed, checked = segmentation.run_clip_check_pass(candidate, units)
            if passed:
                add_distinct(checked)
                if len(selected) >= goal:
                    return selected
            else:
                failed.append(candidate)
                report(f"Check pass dropped candidate: issues={checked['check_pass']['issues']}")

        if failed:
            repaired = recover_story_boundaries(
                failed, units, window=window, duration=duration, max_duration=max_duration,
            )
            before = len(selected)
            for candidate in repaired:
                add_distinct(candidate)
                if len(selected) >= goal:
                    break
            report(f"Boundary recovery: {len(selected) - before} additional stories passed recheck")
            if len(selected) >= goal:
                return selected

    # Tier 3: if we still haven't met the user's requested clip count (or
    # render-time reserve buffer), fill remaining slots from the highest-scoring
    # distinct assessed candidates snapped cleanly to sentence boundaries, while
    # still blocking < 40 junk.
    if len(selected) < goal:
        fallback_pool = [
            p for p in picks
            if _eligible(p, min_reserve_score=MIN_FALLBACK_SCORE)
        ]
        fallback_pool.sort(
            key=lambda p: (
                _selection_tier(p),
                -float(p.get("score", p.get("final_score", 0.0)) or 0.0),
            )
        )
        added = 0
        for pick in fallback_pool:
            if len(selected) >= goal:
                break
            snapped = _snap_fallback_candidate(
                pick, units, window=window, duration=duration, max_duration=max_duration,
            )
            if snapped and add_distinct(snapped):
                added += 1
        if added:
            report(f"Best-effort boundary fallback filled {added} remaining requested clip(s)")

    return selected


def recover_story_boundaries(picks, units, *, window=None, duration=0, max_duration=None):
    """Keep the original story, adding only nearby complete setup or closing units."""
    lower, upper = window or (0, duration or float("inf"))
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)
    recovered = []
    for pick in picks:
        start, end = float(pick.get("start", 0)), float(pick.get("end", 0))
        if not lower <= start < end <= upper:
            continue
        if not _eligible(pick):
            continue

        # Never hunt through unrelated footage to fill the requested clip count.
        nearby = [u for u in units if max(lower, start - 15) <= u.start
                  and u.end <= min(upper, end + 15)]
        core = [i for i, u in enumerate(nearby) if u.end > start and u.start < end]
        if not core:
            continue
        first, last = core[0], core[-1]
        spans = []
        if (end - start) > limit:
            # Story exceeds max_duration (e.g. 59s copyright cap): keep the opening
            # hook and try trimming trailing sentence units until it fits <= limit.
            for right in range(last, first - 1, -1):
                span = nearby[first:right + 1]
                if (span[-1].end - span[0].start) > limit:
                    continue
                if any(b.start - a.end > 3 or a.boundary_type == "scene_cut"
                       for a, b in zip(span, span[1:])):
                    continue
                spans.append(span)
            ordered_spans = sorted(spans, key=lambda s: -(s[-1].end - s[0].start))
        else:
            for left in range(max(0, first - 3), first + 1):
                for right in range(last, min(len(nearby), last + 4)):
                    span = nearby[left:right + 1]
                    # Do not bridge a long silence, scene transition or missing transcript.
                    if any(b.start - a.end > 3 or a.boundary_type == "scene_cut"
                           for a, b in zip(span, span[1:])):
                        continue
                    if span[0].start > start + 1.5 or span[-1].end < end - 1.5:
                        continue
                    spans.append(span)
            ordered_spans = sorted(spans, key=lambda s: s[-1].end - s[0].start)

        for span in ordered_spans:
            proposal = {**pick, "start": span[0].start, "end": span[-1].end}
            refined, _ = segmentation.refine_clip_candidate(proposal, span)
            if not refined or not lower <= refined["start"] < refined["end"] <= upper:
                continue
            candidate, _ = apply_length_policy(refined, max_duration_s=limit)
            if not candidate:
                continue
            passed, checked = segmentation.run_clip_check_pass(candidate, span)
            if passed:
                recovered.append(checked)
                break
    return dedup_and_rank_candidates(recovered, merge_adjacent=False)


def unused_transcript_stories(units, occupied, *, missing, window, duration, max_duration, skip_phrases=()):
    """Find whole, contiguous thoughts outside selected and rejected ranges without another model call."""
    lower, upper = window or (0, duration or float("inf"))
    upper = min(upper, duration) if duration else upper
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)
    found = []
    seen = {" ".join(str(p.get("snippet") or p.get("snapped_text") or "").lower().split())
            for p in occupied}
    # Earliest complete ending leaves the most unused footage for later slots.
    start_index = 0
    for end_index, unit in enumerate(units):
        if len(found) >= missing:
            break
        if (unit.start < lower or unit.end > upper or unit.end <= unit.start
                or not unit.text.strip()
                or any(unit.start < p["end"] and unit.end > p["start"] for p in occupied)
                or any(phrase in unit.text.lower() for phrase in skip_phrases)):
            start_index = end_index + 1
            continue
        if end_index and unit.start - units[end_index - 1].end > 2:
            start_index = end_index
        while start_index <= end_index and unit.end - units[start_index].start > limit:
            start_index += 1
        if not unit.text.rstrip().rstrip('"”’').endswith(('.', '!', '。', '！', '।')):
            continue
        for first in range(start_index, end_index + 1):
            start = round(units[first].start, 2)
            end = round(unit.end, 2)
            if start < lower or end > upper or (found and start < found[-1]["end"]):
                continue
            candidate, _ = apply_length_policy({"start": start, "end": end}, max_duration_s=limit)
            if not candidate:
                continue
            text = " ".join(u.text.strip() for u in units[first:end_index + 1])
            normalized = " ".join(text.lower().split())
            if normalized in seen:
                continue
            candidate.update(snapped_text=text, best_effort=True, verified=False, chosen=False)
            passed, checked = segmentation.run_clip_check_pass(candidate, units)
            if passed:
                found.append(checked)
                seen.add(normalized)
                start_index = end_index + 1
                break
    return found
