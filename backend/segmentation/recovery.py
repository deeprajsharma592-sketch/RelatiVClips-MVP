"""One local recovery pass for assessed stories that failed normal selection."""

from .. import segmentation
from .dedup_rank import calculate_overlap_ratio, dedup_and_rank_candidates
from .length_policy import apply_length_policy
from ..pipeline.source_window import constrain_pick
from ..utils.config import CLIP_DURATION_HARD_MAX


def _eligible(pick):
    if pick.get("chosen") is False:
        # A rejected story must meet the same 65/100 RelatiVSauce cutoff
        # before promotion. Legacy responses may have no calibrated score.
        score = pick.get("score")
        return score is None or 65 <= float(score) <= 100
    return pick.get("verified") or float(pick.get("confidence", 0)) >= 0.35


def select_checked_stories(picks, units, *, target, window, duration, max_duration, report):
    """Keep passing stories, repair missing ones locally, then consider reserves."""
    selected = []

    def add_distinct(candidate):
        bounds = constrain_pick(candidate["start"], candidate["end"], window)
        if not bounds:
            return
        bounded = {**candidate, "start": bounds[0], "end": bounds[1]}
        if any(calculate_overlap_ratio(bounded, prev) > 0.20 for prev in selected):
            return
        selected.append(bounded)

    eligible = [p for p in picks if _eligible(p)]
    if len(eligible) < len(picks):
        report(f"Skipped {len(picks) - len(eligible)} low-confidence or low-rated stories")
    for reserve in (False, True):
        # Rank separately so heat or overlap dedup cannot displace a chosen
        # story with one that the director explicitly rejected.
        group = [p for p in eligible if (p.get("chosen") is False) == reserve]
        refined = []
        failed = []
        reasons = []
        for pick in group:
            candidate, reason = segmentation.refine_clip_candidate(pick, units)
            if candidate:
                candidate, reason = apply_length_policy(candidate)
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
                if len(selected) == target:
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
                if len(selected) == target:
                    break
            report(f"Boundary recovery: {len(selected) - before} additional stories passed recheck")
            if len(selected) == target:
                break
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

        for span in sorted(spans, key=lambda s: s[-1].end - s[0].start):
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
