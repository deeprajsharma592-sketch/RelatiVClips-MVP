"""Bounded render/critique routing against the renderer's public dict contract."""
from dataclasses import dataclass, field, asdict
import inspect
import json
import logging
import math
import os
import tempfile
from pathlib import Path
from typing import Optional
import engine_config

from ..services.pipeline_metrics import timed

log = logging.getLogger(__name__)

ACTIONS = {"approve", "reframe", "re_edit", "re_cut", "reject"}

@dataclass
class CriticDecision:
    action: str = "approve"
    score: float = 50
    reasons: list = field(default_factory=list)
    visual_issues: list = field(default_factory=list)
    narrative_issues: list = field(default_factory=list)
    reframe_params: dict = field(default_factory=dict)
    re_edit_params: dict = field(default_factory=dict)
    re_cut_params: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def __post_init__(self):
        if self.action not in ACTIONS:
            raise ValueError("Unknown critic action")
        self.score = float(self.score)
        if not math.isfinite(self.score) or not 0 <= self.score <= 100:
            raise ValueError("Critic score must be between 0 and 100")

    def to_dict(self):
        return asdict(self)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def _stack_blocked(layout_decision):
    """Legacy reports without the planner signals retain the original retry policy."""
    signals = layout_decision.get("signals") if isinstance(layout_decision, dict) else None
    if not isinstance(signals, dict):
        return False
    try:
        faces = int(signals["face_count"])
        identities = int(signals["distinct_identities_count"])
        overlap = float(signals["coexistence_fraction"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    if min(faces, identities) < 0 or not 0 <= overlap <= 1:
        return False
    from framing.layout_policy import conversation_possible
    return not conversation_possible(faces, identities, overlap)


def deterministic_qa(clip, rendered=None, *, tried_modes=None) -> Optional[CriticDecision]:
    """Free framing checks that must run even when paid review is switched off.

    These are the defects that are provable from the framing stage's own
    measurements: duplicate panels, the shrunk-video/blurred-filler look, a
    two-person conversation collapsed into one panel, tracked faces left
    outside the crop, and face/forehead clipping above 5%. Returns a distinct,
    scene-aware reframe decision, or None when the render is sound.
    """
    context = {**clip, **(rendered or {})}
    qa = context.get("framing_qa") or {}
    metrics = {**(qa.get("metrics") or {}), **qa}
    issues = []
    twin_panel = bool(metrics.get("twin_panel_detected"))
    if twin_panel:
        issues.append("Duplicate person in stacked panels")

    try:
        fallback_pct = float(metrics.get("fallback_pct") or metrics.get("M10_unnecessary_fallback_pct") or 0)
    except (TypeError, ValueError):
        fallback_pct = 0.0
    try:
        faces = int(metrics.get("faces_detected") or 0)
    except (TypeError, ValueError):
        faces = 0
    try:
        max_sim_faces = int(metrics.get("max_simultaneous_faces") or 0)
    except (TypeError, ValueError):
        max_sim_faces = 0
    try:
        group_frame_pct = float(metrics.get("group_frame_pct") or 0.0)
    except (TypeError, ValueError):
        group_frame_pct = 0.0
    has_faces = bool(metrics.get("has_detected_faces", faces > 0 or max_sim_faces > 0))
    try:
        raw_inside = metrics.get("face_inside_crop_pct", metrics.get("M1b_face_inside_crop_pct"))
        inside = None if raw_inside is None else float(raw_inside)
    except (TypeError, ValueError):
        inside = None
    try:
        panel_ssim = float(metrics.get("panel_similarity_ssim") or 0.0)
    except (TypeError, ValueError):
        panel_ssim = 0.0
    try:
        face_clipped_pct = float(metrics.get("face_clipped_pct") or 0.0)
    except (TypeError, ValueError):
        face_clipped_pct = 0.0
    try:
        forehead_clipped_pct = float(metrics.get("forehead_clipped_pct") or 0.0)
    except (TypeError, ValueError):
        forehead_clipped_pct = 0.0
    effective_clip_pct = max(face_clipped_pct, forehead_clipped_pct)

    blur_max_pct = _env_float("RENDER_BLUR_FALLBACK_MAX_PCT", 40.0)
    faces_min_inside_pct = _env_float("RENDER_FACES_MIN_INSIDE_PCT", 60.0)
    status = str(metrics.get("status") or "").lower()
    layout_decision = qa.get("layout_decision") if isinstance(qa.get("layout_decision"), dict) else {}
    layout_mode = str(layout_decision.get("mode") or "").lower()
    requested_mode = str(layout_decision.get("requested_mode") or context.get("layout_mode") or "").lower()
    layout_reason = str(layout_decision.get("reason") or "").lower()
    try:
        raw_m10 = metrics.get("M10_unnecessary_fallback_pct")
        m10_pct = None if raw_m10 is None else float(raw_m10)
    except (TypeError, ValueError):
        m10_pct = None

    fit_tokens = (
        "no_face", "overlapping_pair", "crowd", "corner_reaction_center",
        "group", "group_fit", "preserve_scene", "explicit_fit", "unsafe_grid",
    )
    # Legitimate full-frame fit/blur layouts (face-free footage, crowd/group
    # scenes, explicit fit retries, conversation fallbacks for overlapping pairs,
    # or clips whose blur frames are only un-faced B-roll per M10 & status=pass)
    # must not be falsely flagged as collapsed framing or discarded on retry.
    explicit_fit = (
        layout_mode == "fit"
        and status != "fail"
        and (
            requested_mode == "fit"
            or (not has_faces and faces == 0)
            or any(tok in layout_reason for tok in fit_tokens)
            or max_sim_faces >= 3
        )
    )
    necessary_blur = (
        layout_mode in {"conversation", "fit", "context", "portrait"}
        and status != "fail"
        and ((m10_pct is None and layout_mode != "portrait") or (m10_pct is not None and m10_pct < 5.0))
        and any(tok in layout_reason for tok in fit_tokens)
    )
    justified_broll = (
        status == "pass"
        and m10_pct is not None
        and m10_pct < blur_max_pct
        and (faces < 2 or m10_pct < 20.0)
    )
    # A full-frame group shot can be mostly necessary fit. Require positive
    # evidence of containment, with clipping and duplicate checks still below.
    safe_group_fit = (
        status == "review" and layout_mode == "fit" and faces >= 3
        and inside == 100 and metrics.get("face_clipped_pct") in (0, "0", "0.0")
        and m10_pct is not None and 0 <= m10_pct < min(25, blur_max_pct)
    )
    fallback_for_check = 0.0 if (explicit_fit or necessary_blur or safe_group_fit) else (m10_pct if justified_broll else fallback_pct)

    # M10 is a percentage of fallback frames. Convert it to a fraction of
    # the whole clip before treating necessary B-roll as a failed portrait.
    # s10_qa can fail a single subject solely on total fallback, even if
    # all the blur occurs while that subject is off screen.
    try:
        clipped = float(metrics.get("face_clipped_pct"))
    except (TypeError, ValueError):
        clipped = None
    sync_ok = metrics.get("M7_sync_pass")
    portrait_broll = (
        layout_mode == "portrait" and has_faces and faces >= 1
        and inside == 100 and clipped is not None and 0 <= clipped <= 5
        and sync_ok is True and 0 < fallback_pct <= 100
        and m10_pct is not None and 0 <= m10_pct <= 10
        and fallback_pct * m10_pct / 100 < min(5, blur_max_pct)
        and (status == "review" or (status == "fail" and faces == 1 and fallback_pct > 40))
    )
    if portrait_broll:
        fallback_for_check = 0.0
    if sync_ok is False or (status == "fail" and not portrait_broll):
        issues.append("Framing QA failed")
    if fallback_for_check >= blur_max_pct:
        issues.append(f"{fallback_for_check:.0f}% of frames shrink the video into blurred filler")
    collapsed = (
        faces >= 2 and fallback_for_check >= 20.0
        and not metrics.get("twin_panel_detected") and not _stack_blocked(layout_decision)
    )
    if collapsed:
        issues.append("Multiple subjects collapsed into one panel instead of stacking")
    if has_faces and inside is not None and inside < faces_min_inside_pct:
        issues.append(f"Tracked faces sit outside the crop ({inside:.0f}% of frames inside)")
    if panel_ssim >= .92:
        issues.append("Panels show near-identical imagery")
    if effective_clip_pct > 5.0:
        issues.append("Face/forehead clipping exceeds 5 percent")

    audit = qa.get("output_audit") or {}
    missed_solo = audit.get("solo_shots") and requested_mode in {"", "auto", "portrait", "conversation"}
    if missed_solo:
        issues.append("A solo speaker is still surrounded by blurred filler")
    if not issues:
        return None

    # Scoped overrides are internal to deterministic QA. Keep the original
    # mode, since the rendered mode may only describe one of several layouts.
    repairs = qa.get("shot_repairs") or {}
    if repairs and requested_mode != "fit":
        updates = dict(clip.get("repair_shots") or {})
        for sid, mode in repairs.items():
            if mode == "fit" or (missed_solo and updates.get(sid) != "fit"):
                updates[sid] = mode
        # Repeating a scoped decision lets the loop stop on an unchanged
        # warning instead of escalating to a different layout for every cut.
        if updates and (updates != clip.get("repair_shots") or missed_solo and len(issues) == 1):
            return CriticDecision("reframe", 25, reasons=issues, visual_issues=issues,
                                  reframe_params={"force_reframe": True, "repair_shots": updates,
                                                  "layout_mode": requested_mode or "auto"})
    if missed_solo and len(issues) == 1:
        # A legacy export has no shot ids. Re-run detection on the trimmed
        # input without forcing every group shot into a portrait.
        return CriticDecision("reframe", 25, reasons=issues, visual_issues=issues,
                              reframe_params={"force_reframe": True, "recover_solo": True,
                                              "layout_mode": requested_mode or "auto"})

    is_duplicate = twin_panel or panel_ssim >= .92
    is_clipping_defect = (effective_clip_pct > 5.0) or (has_faces and inside is not None and inside < faces_min_inside_pct)
    # Total tracks can include several cuts of the same person.
    effective_faces = max_sim_faces or faces
    is_group_scene = (
        max_sim_faces >= 3
        or group_frame_pct >= 20.0
        or (effective_faces >= 3 and not is_duplicate and (is_clipping_defect or "group" in layout_reason or "crowd" in layout_reason))
    )

    tried = {str(m).lower() for m in (tried_modes or ()) if m}
    if requested_mode in {"portrait", "conversation", "fit", "context"}:
        tried.add(requested_mode)
    if layout_mode in {"portrait", "conversation", "fit", "context"}:
        tried.add(layout_mode)

    params = {"force_reframe": True}
    if is_duplicate:
        if "portrait" not in tried:
            params["layout_mode"] = "portrait"
            params["drop_secondary_track"] = True
        elif "fit" not in tried:
            params["layout_mode"] = "fit"
            params["drop_secondary_track"] = False
        else:
            params["layout_mode"] = "portrait"
            params["drop_secondary_track"] = True
    elif is_group_scene:
        # Group shots (3+ simultaneous faces, e.g. 9-face panel) must use
        # group-safe full-frame fit — never portrait + drop_secondary_track.
        params["layout_mode"] = "fit"
        params["drop_secondary_track"] = False
    elif is_clipping_defect:
        # Distinct escalation sequence so retries never repeat a failed crop:
        # 2-person -> conversation -> fit; 1-person/unknown -> portrait -> fit.
        if _stack_blocked(layout_decision):
            sequence = ("portrait", "fit")
        elif effective_faces == 2:
            sequence = ("conversation", "fit")
        elif tried:
            sequence = ("portrait", "conversation", "fit") if effective_faces >= 2 else ("portrait", "fit")
        else:
            sequence = ("portrait", "fit")
        chosen_mode = next((m for m in sequence if m not in tried), "fit")
        params["layout_mode"] = chosen_mode
        if chosen_mode == "portrait" and not tried and effective_faces < 2:
            params["drop_secondary_track"] = True
        else:
            params["drop_secondary_track"] = False
    elif collapsed:
        params["layout_mode"] = "conversation"
    else:
        params["layout_mode"] = "portrait"
        params["drop_secondary_track"] = True
    return CriticDecision("reframe", 25, reasons=issues, visual_issues=issues, reframe_params=params)


def critique_clip(clip, rendered=None, *, client=None):
    hard = deterministic_qa(clip, rendered)
    if hard is not None:
        return hard
    context = {**clip, **(rendered or {})}
    config = engine_config.llm_config("critic")
    if client is None and (not config.configured or engine_config.env_bool("EDIT_MOCK")):
        return CriticDecision(warnings=["Critic LLM unavailable; deterministic QA only"])
    try:
        from judge.frames import extract_frames_at, critic_timestamps
        from judge.llm_vision import VisionClient
        warnings = []
        content = []
        with tempfile.TemporaryDirectory(prefix="clip_critic_") as folder:
            path = context.get("file_path")
            try:
                if not path or not Path(path).is_file():
                    raise ValueError("Rendered video unavailable")
                duration = float(context.get("duration_s") or (clip["end"] - clip["start"]))
                frames = extract_frames_at(path, critic_timestamps(context.get("edl") or {}, duration), out_dir=folder)
                content.extend({"type": "image_url", "image_url": {"url": frame.data_url()}} for frame in frames.frames)
            except Exception:
                warnings.append("Keyframes unavailable; only supplied narrative and QA context assessed")
            metadata = {key: context.get(key) for key in ("start", "end", "transcript", "story_plan", "story_notes", "content_type", "niche", "edl", "framing_qa")}
            content.insert(0, {"type": "text", "text": json.dumps(metadata, default=str)})
            instruction = ('Review visual framing and story/edit quality: twin panels, clipped faces, black/frozen frames, '
                           'a shrunk video with blurred filler where the speaker(s) should fill the frame or be stacked, '
                           'a two-person conversation collapsed into one panel, people missing from the crop, '
                           'subtitle/UI collisions, dead space, first 0-2s hook, clean cuts, payoff and EDL pacing. '
                           'Never infer motion/audio defects from stills alone. Return JSON with action '
                           '(approve|reframe|re_edit|re_cut|reject), score (0-100), reasons, visual_issues, narrative_issues, '
                           'reframe_params (layout_mode, context_position, drop_secondary_track), '
                           're_edit_params (refine_context, edl_override), re_cut_params (absolute start,end).')
            response = (client or VisionClient(config)).chat([
                {"role": "system", "content": instruction}, {"role": "user", "content": content}])
            parsed = json.loads(response.text)
            decision = CriticDecision(**{k: v for k, v in parsed.items() if k in CriticDecision.__dataclass_fields__})
            decision.warnings.extend(warnings)
            return decision
    except Exception as exc:
        return CriticDecision(warnings=[f"Critic failed open after deterministic QA: {type(exc).__name__}"])


def _is_soft_content_integrity_warning(integrity) -> bool:
    """True when the file decoded cleanly (0 decode errors) and only flagged
    static or dark spans (e.g. a 3s still photo/slide or fade in source footage)."""
    if integrity is None or integrity.ok or getattr(integrity, "decode_errors", 0) > 0:
        return False
    issues = list(getattr(integrity, "issues", None) or [])
    if not issues:
        return False
    return all(("frozen frame" in issue) or ("black gap" in issue) for issue in issues)


def _has_hard_safety_framing_defect(clip, rendered=None) -> bool:
    """Severe visual corruption that should never be published if unresolved.

    Blocks duplicate twin panels and unresolved face/forehead clipping above 5%
    so broken crops are dropped and replaced by render-time backfill instead of
    being silently published to the user's Vault.
    """
    context = {**clip, **(rendered or {})}
    qa = context.get("framing_qa") or {}
    metrics = {**(qa.get("metrics") or {}), **qa}
    if bool(metrics.get("twin_panel_detected")):
        return True
    try:
        face_clipped = float(metrics.get("face_clipped_pct") or 0.0)
    except (TypeError, ValueError):
        face_clipped = 0.0
    try:
        forehead_clipped = float(metrics.get("forehead_clipped_pct") or 0.0)
    except (TypeError, ValueError):
        forehead_clipped = 0.0
    return max(face_clipped, forehead_clipped) > 5.0


def _preflight_aborted(result) -> bool:
    """True when the framing stage rejected the plan before encoding a frame."""
    if not isinstance(result, dict):
        return False
    if result.get("preflight_aborted"):
        return True
    qa = result.get("framing_qa")
    return bool(isinstance(qa, dict) and qa.get("preflight_aborted"))


def _renderer_can_fail_fast(render_fn) -> bool:
    """True when the renderer can report a preflight abort instead of raising.

    ``render_clip`` builds the framed file and raises when it is missing, so an
    aborted preflight would fall through to solo recovery. Fail-fast is only
    requested from a renderer that declares the option (an explicit
    ``preflight_fail_fast`` parameter or ``**kwargs``), which is how the
    renderer contract is extended without touching a pinned signature.
    """
    try:
        parameters = inspect.signature(render_fn).parameters
    except (TypeError, ValueError):
        return False
    if "preflight_fail_fast" in parameters:
        return True
    return any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())


def _render_attempt(render_fn, *, fail_fast: bool, clip, **kwargs):
    """Call the renderer with retry-scoped framing preflight fail-fast.

    The flag travels three ways so a wired renderer can take whichever it
    reads: the ``preflight_fail_fast`` keyword, the clip state (the same channel
    as ``layout_mode`` / ``repair_shots``), and a context variable that
    ``framing.run`` reads. All three are cleared after the attempt, and the last
    attempt always clears them to ``False`` so one full encode is guaranteed.
    """
    if not _renderer_can_fail_fast(render_fn):
        return render_fn(clip=clip, **kwargs)
    try:
        from framing import preflight as framing_preflight
    except Exception:  # never lose a render to a preflight import problem
        return render_fn(clip=clip, **kwargs)
    request = bool(fail_fast)
    previous = clip.get("preflight_fail_fast")
    clip["preflight_fail_fast"] = request
    try:
        with framing_preflight.fail_fast(request):
            return render_fn(preflight_fail_fast=request, clip=clip, **kwargs)
    finally:
        if previous is None:
            clip.pop("preflight_fail_fast", None)
        else:
            clip["preflight_fail_fast"] = previous


def run_critic_loop(video_path, clip, clip_index, video_id, task_id, progress_callback=None,
                    *, render_fn=None, critique_fn=None, max_loops=None, enabled=None,
                    integrity_fn=None):
    from .render_integrity import check_render

    if render_fn is None:
        from .renderer import render_clip
        render_fn = render_clip
    critique_fn = critique_fn or critique_clip
    check_integrity = check_render if integrity_fn is None else integrity_fn
    enabled = engine_config.env_bool("CRITIC_ENABLED", True) if enabled is None else enabled
    loops = max(0, min(5, engine_config.env_int("CRITIC_MAX_LOOPS", 2) if max_loops is None else max_loops))
    history = []
    previous_reframe = None
    tried_modes: list[str] = []
    # A preflight the critic cannot map to a correction is not retried forever:
    # the next attempt renders in full instead of re-planning to the same plan.
    preflight_gate = True
    # Source offsets describe the downloaded media and must not change when recutting.
    source_start = float(clip.get("video_source_start", clip.get("start", 0)))
    source_end = float(clip.get("video_source_end", clip.get("end", 0)))
    original_transcript = clip.get("transcript") or {}
    original_words = (
        list(clip["words"])
        if isinstance(clip.get("words"), list) and not clip.get("caption_words_relative")
        else None
    )
    for attempt in range(loops + 1):
        # Fail-fast is only ever requested while another attempt remains: the
        # final attempt must encode a real MP4 even if the plan is still bad.
        retry_remains = attempt < loops
        with timed("rerender" if attempt else "initial_render"):
            out = _render_attempt(
                render_fn,
                fail_fast=bool(retry_remains and preflight_gate),
                clip=clip,
                video_path=video_path, clip_index=clip_index,
                video_id=video_id, task_id=task_id, progress_callback=progress_callback,
            )
        if not out:
            return None

        # The framing preflight can reject the plan before a single frame is
        # encoded. No video exists yet, so there is nothing to probe and
        # nothing to publish: the verdict itself carries the correction.
        aborted = _preflight_aborted(out)
        if aborted:
            clip["framing_qa"] = out.get("framing_qa") or {}
            reasons = "; ".join((out.get("preflight") or {}).get("reasons") or [])[:300]
            log.warning(
                "task=%s clip=%s attempt=%s/%s framing preflight rejected the plan before rendering: %s",
                task_id, clip_index, attempt + 1, loops + 1, reasons,
            )
            if progress_callback:
                progress_callback("Framing preflight rejected the layout — re-planning before the full render")
        else:
            clip.update(out)

        # Deterministic decode probe: a damaged packet, black gap or freeze is
        # invisible to six sampled stills, so it is checked before any paid
        # review and before a broken clip can reach the Vault.
        integrity = None
        if not aborted:
            try:
                with timed("integrity"):
                    integrity = check_integrity(out.get("file_path"))
            except Exception as exc:  # fail open, never block on the probe itself
                integrity = None
                if progress_callback:
                    progress_callback(f"Render check skipped ({type(exc).__name__})")
        if integrity is not None and not integrity.ok:
            log.warning("Critic task=%s clip=%s attempt=%s integrity failed: %s", task_id, clip_index, attempt, integrity.summary())
            previous_reframe = None
            log.warning(
                "task=%s clip=%s integrity check failed (attempt %s/%s): %s",
                task_id, clip_index, attempt + 1, loops + 1, integrity.summary(),
            )
            soft_integrity = _is_soft_content_integrity_warning(integrity)
            if soft_integrity and (attempt >= 1 or attempt >= loops):
                # Re-rendering did not clear a decode-clean freeze/black span,
                # which normally means the source footage itself has a still
                # graphic/slide or dark transition. Keep the playable clip.
                log.warning(
                    "task=%s clip=%s keeping playable render after persistent soft integrity warning: %s",
                    task_id, clip_index, integrity.summary(),
                )
                out["integrity_report"] = integrity.to_dict()
            elif attempt < loops:
                if progress_callback:
                    progress_callback(f"Mishap: {integrity.summary()} — looking into it and re-rendering now")
                if attempt >= 1 or soft_integrity:
                    # Rebuild the framed source so an encoder/concat freeze or
                    # deterministic defect is not reproduced.
                    clip.pop("framed_video_path", None)
                    clip["force_reframe"] = True
                continue
            else:
                log.warning("task=%s clip=%s dropped after integrity failure", task_id, clip_index)
                if progress_callback:
                    progress_callback("Clip still damaged after a re-render — not publishing this clip.")
                return None
        integrity_report = integrity.to_dict() if integrity is not None else {}

        # Free framing checks run even when the paid visual review is off.
        # Retry framing defects first with distinct layout escalations; hard
        # safety defects (twin panels or >5% face/forehead clipping) are dropped
        # if unresolved so render-time backfill can substitute a clean reserve.
        qa_meta_pre = (out.get("framing_qa") or clip.get("framing_qa") or {})
        for seen_mode in (
            clip.get("layout_mode"),
            (qa_meta_pre.get("layout_decision") or {}).get("mode"),
        ):
            m_norm = str(seen_mode or "").strip().lower()
            if m_norm in {"portrait", "conversation", "fit", "context"} and m_norm not in tried_modes:
                tried_modes.append(m_norm)
        hard = deterministic_qa(clip, out, tried_modes=tried_modes)
        if aborted and hard is None:
            # The probe rejected a plan the critic cannot prove is wrong from
            # the plan itself. Encoding the same plan again cannot help, so the
            # retry runs in full instead of tripping the probe again.
            preflight_gate = False
            log.info(
                "task=%s clip=%s attempt=%s preflight abort has no corrective layout; "
                "disabling fail-fast for the remaining attempt(s)",
                task_id, clip_index, attempt,
            )
            if not retry_remains:
                log.warning("task=%s clip=%s preflight rejected the plan and no attempt remains", task_id, clip_index)
                return None
            continue
        if hard is not None:
            qa_meta = (out.get("framing_qa") or clip.get("framing_qa") or {})
            qa_metrics = {**(qa_meta.get("metrics") or {}), **qa_meta}
            log.warning(
                "task=%s clip=%s deterministic_qa failed (attempt %s/%s status=%s mode=%s fallback=%s m10=%s faces=%s inside=%s clipped=%s): %s",
                task_id, clip_index, attempt + 1, loops + 1,
                qa_metrics.get("status"),
                (qa_meta.get("layout_decision") or {}).get("mode"),
                qa_metrics.get("fallback_pct"),
                qa_metrics.get("M10_unnecessary_fallback_pct"),
                qa_metrics.get("faces_detected"),
                qa_metrics.get("face_inside_crop_pct", qa_metrics.get("M1b_face_inside_crop_pct")),
                qa_metrics.get("face_clipped_pct"),
                "; ".join(hard.reasons),
            )
            correction = (clip.get("start"), clip.get("end"), hard.reframe_params)
            hard_safety = _has_hard_safety_framing_defect(clip, out)
            applied = (qa_meta.get("layout_decision") or {}).get("mode")
            unchanged = (
                not hard_safety and qa_metrics.get("status") != "fail"
                and not hard.reframe_params.get("repair_shots") and not hard.reframe_params.get("recover_solo")
                and applied == hard.reframe_params.get("layout_mode")
                and not hard.reframe_params.get("drop_secondary_track")
                and all("blurred filler" in r or "instead of stacking" in r for r in hard.reasons)
            )
            if unchanged or correction == previous_reframe:
                if not aborted and hard_safety:
                    log.warning("task=%s clip=%s dropped after identical failed reframe: %s", task_id, clip_index, hard.reasons)
                    if progress_callback:
                        progress_callback("Framing is still wrong after the same correction — not publishing this clip.")
                    return None
                if aborted:
                    # Nothing was encoded, so there is no render to keep: the
                    # plan has to be encoded in full before it can be judged.
                    if not retry_remains:
                        log.warning("task=%s clip=%s preflight repeatedly rejected the plan", task_id, clip_index)
                        return None
                    preflight_gate = False
                    log.warning(
                        "task=%s clip=%s preflight rejected the same framing plan twice; rendering it in full",
                        task_id, clip_index,
                    )
                    continue
                log.warning(
                    "task=%s clip=%s keeping playable render after identical QA warning: %s",
                    task_id, clip_index, hard.reasons,
                )
                if progress_callback:
                    progress_callback("Keeping the best playable render because the framing correction is unchanged.")
                return {
                    **clip,
                    **out,
                    "integrity_report": integrity_report,
                    "qa_warnings": list(hard.reasons),
                    "start": clip["start"],
                    "end": clip["end"],
                }
            previous_reframe = correction
            if attempt < loops:
                if progress_callback:
                    progress_callback(
                        f"Framing mishap: {hard.reasons[0]} — re-rendering with the corrected layout"
                    )
                if "drop_secondary_track" not in hard.reframe_params:
                    clip.pop("drop_secondary_track", None)
                for key in ("repair_shots", "recover_solo"):
                    if key not in hard.reframe_params:
                        clip.pop(key, None)
                clip.update({k: v for k, v in hard.reframe_params.items() if k in {
                    "layout_mode", "context_position", "drop_secondary_track", "repair_shots", "recover_solo"}})
                clip.pop("framed_video_path", None)
                clip["force_reframe"] = True
                continue
            if aborted:
                # No attempt produced a video, so there is nothing to keep.
                log.warning("task=%s clip=%s preflight rejected the final framing plan", task_id, clip_index)
                if progress_callback:
                    progress_callback("Framing preflight kept rejecting this layout — not publishing this clip.")
                return None
            if hard_safety:
                log.warning("task=%s clip=%s dropped after max QA retries", task_id, clip_index)
                if progress_callback:
                    progress_callback("Framing is still wrong after a re-render — not publishing this clip.")
                return None
            log.warning(
                "task=%s clip=%s keeping playable render after max QA retries: %s",
                task_id, clip_index, hard.reasons,
            )
            if progress_callback:
                progress_callback("Keeping the best playable render after framing retries.")
            return {
                **clip,
                **out,
                "integrity_report": integrity_report,
                "qa_warnings": list(hard.reasons),
                "start": clip["start"],
                "end": clip["end"],
            }

        previous_reframe = None
        if not enabled:
            return out
        decision = critique_fn(clip, out)
        if isinstance(decision, dict):
            decision = CriticDecision(**decision)
        history.append(decision.to_dict())
        report = {**decision.to_dict(), "history": history, "rerenders": attempt}
        if decision.action == "reject":
            reason = decision.reasons[0] if decision.reasons else "visual review failed"
            log.warning("Critic task=%s clip=%s rejected by vision review: %s", task_id, clip_index, reason)
            if progress_callback:
                progress_callback(f"Visual review rejected this clip ({reason}) — not publishing it.")
            return None
        if decision.action == "approve":
            return {**clip, **out, "critic_report": report, "integrity_report": integrity_report,
                    "start": clip["start"], "end": clip["end"]}
        if decision.action == "reframe":
            reframe_updates = {
                k: v for k, v in decision.reframe_params.items()
                if k in {"layout_mode", "context_position", "drop_secondary_track"}
            }
            current_mode = (out.get("framing_qa") or {}).get("layout_decision", {}).get("mode") or clip.get("layout_mode")
            is_noop_reframe = bool(reframe_updates) and all(
                (current_mode if k == "layout_mode" else clip.get(k)) == v
                for k, v in reframe_updates.items()
            )
            # An advisory stack-only request would resolve back to portrait.
            if (current_mode == "portrait" and reframe_updates == {"layout_mode": "conversation"}
                    and _stack_blocked((out.get("framing_qa") or {}).get("layout_decision"))):
                is_noop_reframe = True
            if is_noop_reframe:
                log.info("Critic task=%s clip=%s attempt=%s vision reframe unchanged (%s); keeping verified render", task_id, clip_index, attempt, reframe_updates)
                return {**clip, **out, "critic_report": report, "integrity_report": integrity_report,
                        "start": clip["start"], "end": clip["end"]}
        if decision.action == "re_edit" and decision.score >= 30:
            edits = {k: v for k, v in decision.re_edit_params.items() if k in {"refine_context", "edl_override"}}
            if edits and all(clip.get(k) == v for k, v in edits.items()):
                return {**clip, **out, "critic_report": report, "integrity_report": integrity_report,
                        "start": clip["start"], "end": clip["end"]}
        reason = (decision.reasons or decision.visual_issues or [decision.action])[0]
        log.warning("Critic task=%s clip=%s attempt=%s vision action=%s: %s", task_id, clip_index, attempt, decision.action, reason)
        if progress_callback:
            progress_callback(f"Visual review: {reason} — fixing this clip and re-rendering")
        if attempt >= loops:
            # Hard defects (integrity / deterministic_qa / reject / invalid re_cut)
            # are already blocked above; publish verified render on advisory polish exhausted.
            if decision.action in {"reframe", "re_edit"} and decision.score >= 30:
                log.warning("Critic task=%s clip=%s exhausted loops (%s) after verified integrity+QA; keeping clip", task_id, clip_index, loops)
                return {**clip, **out, "critic_report": report, "integrity_report": integrity_report,
                        "start": clip["start"], "end": clip["end"]}
            log.warning("Critic task=%s clip=%s exhausted loops (%s) with action=%s; dropping clip", task_id, clip_index, loops, decision.action)
            return None
        if decision.action in {"reframe", "re_cut"}:
            clip.pop("repair_shots", None)
            clip.pop("recover_solo", None)
        if decision.action == "reframe":
            clip.update({k: v for k, v in decision.reframe_params.items() if k in {
                "layout_mode", "context_position", "drop_secondary_track"}})
        elif decision.action == "re_edit":
            clip.update({k: v for k, v in decision.re_edit_params.items() if k in {"refine_context", "edl_override"}})
            clip["force_reframe"] = False
            continue
        else:
            params = decision.re_cut_params
            start, end = float(params.get("start", clip["start"])), float(params.get("end", clip["end"]))
            if not (source_start <= start < end <= source_end):
                return None
            clip.update(start=start, end=end, source_start=start, source_end=end)
            if isinstance(original_transcript, dict):
                clip["transcript"] = {**original_transcript, "segments": [s for s in original_transcript.get("segments", [])
                                      if float(s.get("end", 0)) > start and float(s.get("start", 0)) < end]}
            if original_words is not None:
                clip["words"] = [w for w in original_words
                                 if float(w.get("end", 0)) > start and float(w.get("start", 0)) < end]
            else:
                clip.pop("words", None)
            for stale_key in ("caption_words", "caption_words_relative", "edit_engine", "edl_override", "edl"):
                clip.pop(stale_key, None)
            if isinstance(clip.get("story_plan"), dict) and "segments" in clip["story_plan"]:
                clip.pop("story_plan", None)
        clip.pop("framed_video_path", None)
        clip["force_reframe"] = True
