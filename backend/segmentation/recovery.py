"""One local recovery pass for assessed stories that failed normal selection."""

from .check_pass import run_clip_check_pass
from .dedup_rank import dedup_and_rank_candidates
from .length_policy import apply_length_policy
from .refinement import refine_clip_candidate
from ..utils.config import CLIP_DURATION_HARD_MAX


def recover_story_boundaries(picks, units, *, window=None, duration=0, max_duration=None):
    """Keep the original story, adding only nearby complete setup or closing units."""
    lower, upper = window or (0, duration or float("inf"))
    limit = min(CLIP_DURATION_HARD_MAX, max_duration or CLIP_DURATION_HARD_MAX)
    recovered = []
    for pick in picks:
        start, end = float(pick.get("start", 0)), float(pick.get("end", 0))
        if not lower <= start < end <= upper:
            continue
        if (pick.get("chosen") is not False and not pick.get("verified")
                and float(pick.get("confidence", 0)) < 0.35):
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
            refined, _ = refine_clip_candidate(proposal, span)
            if not refined or not lower <= refined["start"] < refined["end"] <= upper:
                continue
            candidate, _ = apply_length_policy(refined, max_duration_s=limit)
            if not candidate:
                continue
            passed, checked = run_clip_check_pass(candidate, span)
            if passed:
                recovered.append(checked)
                break
    return dedup_and_rank_candidates(recovered, merge_adjacent=False)
