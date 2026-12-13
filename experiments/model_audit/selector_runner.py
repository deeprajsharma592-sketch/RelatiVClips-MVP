"""Inject competing OpenRouter models into Stage 1 Scout + Stage 2 Story Director (no fallback)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .ingest import SharedIngest
from .models import AuditModelSpec
from .openrouter_client import CallTelemetry, OpenRouterAuditClient


@dataclass
class SelectionAuditResult:
    model: AuditModelSpec
    selected_clips: list[dict[str, Any]] = field(default_factory=list)
    scout_candidates_count: int = 0
    prefiltered_count: int = 0
    director_parsed_count: int = 0
    director_chosen_count: int = 0
    director_reserve_count: int = 0
    refinement_rejections: list[str] = field(default_factory=list)
    check_pass_rejections: list[dict[str, Any]] = field(default_factory=list)
    selection_error: str | None = None
    telemetry: list[CallTelemetry] = field(default_factory=list)


def _attach_candidate_features(
    moment_dicts: list[dict[str, Any]],
    words: list[dict[str, Any]],
    narrative_units: list[Any],
    heat_scores: list[float],
) -> None:
    for cand in moment_dicts:
        start = float(cand.get("start", 0))
        end = float(cand.get("end", 0))
        prev = [w for w in words if float(w["end"]) <= start]
        nxt = [w for w in words if float(w["start"]) >= end]
        cand["pause_before"] = round(start - max(float(w["end"]) for w in prev), 2) if prev else None
        cand["pause_after"] = round(min(float(w["start"]) for w in nxt) - end, 2) if nxt else None

        overlapping = [u for u in narrative_units if u.end > start and u.start < end]
        if overlapping:
            inside = [u for u in overlapping if u.start >= start - 0.05 and u.end <= end + 0.05]
            cand["narrative_unit"] = round(len(inside) / len(overlapping), 3)
        else:
            cand["narrative_unit"] = 0.0

        if heat_scores:
            idx = min(len(heat_scores) - 1, max(0, int(start // 5.0)))
            cand["replay"] = float(heat_scores[idx])


def run_model_selection(
    spec: AuditModelSpec,
    ingest: SharedIngest,
    client: OpenRouterAuditClient,
    log: logging.Logger,
    *,
    requested_clip_count: int = 3,
    thumbnail_outro_seconds: float = 4.0,
) -> SelectionAuditResult:
    """Execute Stage 1 Scout + Prefilter + Stage 2 Story Director on one competing model."""
    from backend.pipeline.platforms import apply_finishing_window, limit_hashtags, style_caption
    from backend.segmentation import (
        apply_length_policy,
        dedup_and_rank_candidates,
        deduplicate_preserving_order,
        refine_clip_candidate,
        run_clip_check_pass,
    )
    from backend.taste.icl import build_selection_prompt_v3, parse_moment_response
    from backend.taste.prefilter import extract_words, prefilter_candidates
    from backend.taste.selector import story_metadata
    from backend.taste.staged_selection import recover_omitted_candidates, scout_candidates

    result = SelectionAuditResult(model=spec)
    all_segs, _, raw_signals, video_meta, heat_scores, narrative_units, info = ingest.clone_inputs()
    dur_s = ingest.duration_s
    words = extract_words(info.get("transcript") or {})

    # ── Stage 1: Model-specific Scout (no fallback to DeepSeek) ─────────────
    log.info("[%s] Stage 1 Scout (%d segments)", spec.label, len(all_segs))
    try:
        scouts = scout_candidates(
            all_segs,
            raw_signals.get("audio_energy") or [],
            visual_cues=ingest.visual_cues or [],
            requested_count=requested_clip_count,
            video_meta=video_meta,
            generate=lambda prompt: client.generate(spec.slug, prompt, stage="scout"),
            report=lambda msg: log.info("  [%s] %s", spec.short_id, msg),
        )
    except Exception as exc:
        result.selection_error = f"Stage 1 Scout failed (no fallback): {type(exc).__name__}: {exc}"
        result.telemetry = client.telemetry_for(spec.slug)
        log.error("[%s] %s", spec.label, result.selection_error)
        return result

    result.scout_candidates_count = len(scouts)
    if not scouts:
        result.selection_error = "Stage 1 Scout returned 0 valid candidates (honest rejection / empty)"
        result.telemetry = client.telemetry_for(spec.slug)
        log.warning("[%s] %s", spec.label, result.selection_error)
        return result

    moment_dicts = [
        {
            **c,
            "index": i + 1,
            "hook_score": c.get("score", 0.4),
            "reason": c.get("snippet", ""),
            "signal_type": "narrative",
        }
        for i, c in enumerate(scouts)
    ]
    _attach_candidate_features(moment_dicts, words, narrative_units, heat_scores)

    filtered_candidates = prefilter_candidates(moment_dicts, words=words, top_k=12)
    if moment_dicts and not filtered_candidates:
        filtered_candidates = prefilter_candidates(
            moment_dicts,
            words=words,
            top_k=12,
            min_words_first_3s=1,
            max_silence_ratio=1.0,
        )
    result.prefiltered_count = len(filtered_candidates)
    if not filtered_candidates:
        result.selection_error = "Prefilter dropped all Stage 1 candidates"
        result.telemetry = client.telemetry_for(spec.slug)
        return result

    # ── Stage 2: Competing Model as Story Director (strict no-fallback) ─────
    prompt = build_selection_prompt_v3(
        filtered_candidates,
        video_meta,
        max_picks=requested_clip_count,
    )
    log.info("[%s] Stage 2 Story Director (%d shortlisted candidates)", spec.label, len(filtered_candidates))
    try:
        raw_director = client.generate(spec.slug, prompt, stage="director")
        picks = parse_moment_response(raw_director, transcript_segments=all_segs)
    except Exception as exc:
        result.selection_error = f"Stage 2 Story Director failed (no fallback): {type(exc).__name__}: {exc}"
        result.telemetry = client.telemetry_for(spec.slug)
        log.error("[%s] %s", spec.label, result.selection_error)
        return result

    if picks:
        picks = recover_omitted_candidates(
            picks,
            filtered_candidates,
            requested_clip_count,
            lambda rec_prompt: (client.generate(spec.slug, rec_prompt, stage="recovery"), spec.slug),
            lambda raw: parse_moment_response(raw, transcript_segments=all_segs),
            prompt,
            report=lambda msg: log.info("  [%s] %s", spec.short_id, msg),
        )

    result.director_parsed_count = len(picks)
    result.director_chosen_count = sum(1 for p in picks if p.get("chosen") is not False)
    result.director_reserve_count = max(0, len(picks) - result.director_chosen_count)
    if not picks:
        result.selection_error = "Stage 2 returned 0 parseable story arcs"
        result.telemetry = client.telemetry_for(spec.slug)
        return result

    # ── Deterministic refinement & RelatiV quality gate ─────────────────────
    ordered_picks = sorted(
        picks,
        key=lambda p: (
            p.get("chosen") is False,
            -float(p.get("score", p.get("final_score", 0.0)) or 0.0),
        ),
    )

    refined_cands: list[dict[str, Any]] = []
    for p in ordered_picks:
        cand_idx = int(p.get("moment_index", 0)) - 1
        if 0 <= cand_idx < len(filtered_candidates):
            candidate = filtered_candidates[cand_idx]
            p.setdefault("start", float(candidate["start"]) + float(p.get("trim_start", 0)))
            p.setdefault("end", float(candidate["end"]) + float(p.get("trim_end", 0)))
            for key, value in story_metadata(candidate).items():
                if not p.get(key) or p[key] in ("general", "story"):
                    p[key] = value
        c_start = float(p.get("start", 0))
        if heat_scores:
            idx = min(len(heat_scores) - 1, max(0, int(c_start // 5.0)))
            p["heat_score"] = float(heat_scores[idx])
        else:
            p["heat_score"] = 0.5

        refined, rej_reason = refine_clip_candidate(p, narrative_units)
        if not refined:
            result.refinement_rejections.append(f"boundary:{rej_reason}")
            continue
        with_len, len_reason = apply_length_policy(refined)
        if not with_len:
            result.refinement_rejections.append(f"length:{len_reason}")
            continue
        refined_cands.append(with_len)

    ranked_cands = dedup_and_rank_candidates(refined_cands)
    verified_cands: list[dict[str, Any]] = []
    for cand in ranked_cands:
        passed, checked = run_clip_check_pass(cand, narrative_units, llm_callable=None)
        if passed:
            verified_cands.append(checked)
        else:
            result.check_pass_rejections.append(
                {
                    "title": cand.get("title") or cand.get("viral_title") or "",
                    "issues": list((checked.get("check_pass") or {}).get("issues") or []),
                }
            )

    picks_sorted = sorted(
        verified_cands,
        key=lambda p: float(p.get("final_score", p.get("score", p.get("confidence", 0.0)))),
        reverse=True,
    )

    final_clips: list[dict[str, Any]] = []
    for p in picks_sorted:
        if len(final_clips) >= requested_clip_count:
            break
        idx = int(p.get("moment_index", 0)) - 1
        if 0 <= idx < len(filtered_candidates):
            p = {**story_metadata(filtered_candidates[idx]), **p}
        if not ("start" in p and "end" in p and float(p["end"]) > float(p["start"])):
            continue
        clip_start = max(0.0, float(p["start"]))
        clip_end = min(dur_s, float(p["end"]))

        if any(
            min(clip_end, prev["end"]) - max(clip_start, prev["start"])
            > 0.20 * min(clip_end - clip_start, prev["end"] - prev["start"])
            for prev in final_clips
            if min(clip_end - clip_start, prev["end"] - prev["start"]) > 0
        ):
            continue

        new_start, new_end = max(0.0, clip_start), min(dur_s, clip_end)
        new_end, applied_tail = apply_finishing_window(
            new_start,
            new_end,
            video_duration=dur_s,
            tail_buffer_s=0.0,
        )
        clip_dur = round(new_end - new_start, 2)
        if clip_dur <= 1.0:
            continue

        clip_segs = [
            s for s in all_segs
            if float(s.get("end", 0)) >= new_start and float(s.get("start", 0)) <= new_end
        ]
        conf = float(p.get("confidence", 0.0))
        raw_score = p.get("score", p.get("final_score", conf))
        computed_score = int(round(raw_score * 100)) if float(raw_score) <= 1.0 else int(round(float(raw_score)))
        computed_score = min(100, max(0, computed_score))

        raw_title = str(p.get("title") or p.get("viral_title") or "VIRAL STORY")
        caption = style_caption(str(p.get("retention_bridge") or p.get("caption") or ""))
        hashtags = limit_hashtags(str(p.get("hashtags") or "#shorts #viral"))

        final_clips.append(
            {
                "start": round(new_start, 2),
                "end": round(new_end, 2),
                "duration_s": clip_dur,
                "source_start": round(new_start, 2),
                "source_end": round(new_end, 2),
                "tail_buffer_seconds": round(applied_tail, 2),
                "thumbnail_outro_seconds": round(max(0.0, min(4.0, thumbnail_outro_seconds)), 2),
                "transcript": {"segments": clip_segs} if clip_segs else None,
                "viral_title": raw_title,
                "caption": caption,
                "hashtags": hashtags,
                "reason": str(p.get("reason") or ""),
                "llm_provider": spec.slug,
                "confidence": round(conf, 3),
                "score": computed_score,
                "story_score": int(p.get("story_score") or computed_score),
                "chosen_by_model": p.get("chosen") is not False,
                "hook_type": str(p.get("hook_type") or "none"),
                "broad_angle": str(p.get("broad_angle") or "none"),
                **story_metadata(p),
                "arc_type": str(p.get("arc_type") or "story"),
                "hook_text": str(p.get("hook_text") or ""),
                "payoff_text": str(p.get("payoff_text") or ""),
                "callbacks": list(p.get("callbacks") or []),
                "rubric_ver": str(p.get("rubric_ver") or "sauce-v2"),
            }
        )

    final_clips = deduplicate_preserving_order(final_clips)[:requested_clip_count]
    result.selected_clips = final_clips
    result.telemetry = client.telemetry_for(spec.slug)
    if not final_clips:
        result.selection_error = "NO_COMPLETE_STORIES: All candidates failed deterministic validation checks"
    log.info(
        "[%s] Selection finished: scout=%d -> prefilter=%d -> parsed=%d -> final=%d",
        spec.label,
        result.scout_candidates_count,
        result.prefiltered_count,
        result.director_parsed_count,
        len(result.selected_clips),
    )
    return result
