"""Bounded render/critique routing against the renderer's public dict contract."""
from dataclasses import dataclass, field, asdict
import json
import math
import tempfile
from pathlib import Path
import engine_config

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


def critique_clip(clip, rendered=None, *, client=None):
    context = {**clip, **(rendered or {})}
    qa = context.get("framing_qa") or {}
    metrics = {**(qa.get("metrics") or {}), **qa}
    issues = []
    if metrics.get("twin_panel_detected"):
        issues.append("Duplicate person in stacked panels")
    try:
        if float(metrics.get("panel_similarity_ssim") or 0) >= .92:
            issues.append("Panels show near-identical imagery")
        if float(metrics.get("face_clipped_pct") or 0) > 5:
            issues.append("Face/forehead clipping exceeds 5 percent")
    except (TypeError, ValueError):
        pass
    if issues:
        return CriticDecision("reframe", 25, reasons=issues, visual_issues=issues,
                              reframe_params={"force_reframe": True, "drop_secondary_track": True, "layout_mode": "portrait"})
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


def run_critic_loop(video_path, clip, clip_index, video_id, task_id, progress_callback=None,
                    *, render_fn=None, critique_fn=None, max_loops=None, enabled=None):
    if render_fn is None:
        from .renderer import render_clip
        render_fn = render_clip
    critique_fn = critique_fn or critique_clip
    enabled = engine_config.env_bool("CRITIC_ENABLED", True) if enabled is None else enabled
    loops = max(0, min(5, engine_config.env_int("CRITIC_MAX_LOOPS", 2) if max_loops is None else max_loops))
    history = []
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
        out = render_fn(video_path=video_path, clip=clip, clip_index=clip_index,
                        video_id=video_id, task_id=task_id, progress_callback=progress_callback)
        if not out:
            return None
        clip.update(out)
        if not enabled:
            return out
        decision = critique_fn(clip, out)
        if isinstance(decision, dict):
            decision = CriticDecision(**decision)
        history.append(decision.to_dict())
        report = {**decision.to_dict(), "history": history, "rerenders": attempt}
        if decision.action == "reject":
            return None
        if decision.action == "approve":
            return {**clip, **out, "critic_report": report, "start": clip["start"], "end": clip["end"]}
        if attempt >= loops:
            # Never publish an unresolved safety defect or a known broken story.
            return None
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
