"""Phase 12 production integration: end-to-end Creative Director pipeline.

Chains the five RelatiV_Piv stages for a single clip:
1. ``media_understanding`` -> :class:`CreativeContextPacket`
2. ``creative_director`` -> initial :class:`EditDocumentV2`
3. ``asset_intelligence`` -> subject-safe B-roll placements
4. ``visual_feedback`` -> bounded deterministic/critique refinement
5. ``HyperFramesRenderer`` -> composed HyperFrames project & MP4 render
"""

from __future__ import annotations

import copy
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from composer.edit_document import build_edit_project
from composer.renderer_base import HyperFramesRenderer, RenderResult, Renderer
from director_skills import EditingSkill, list_skills, select_skills_for_context
from schemas.media_context import (
    CreativeContextPacket,
    HookPayoffSpan,
    HookPayoffSummary,
    VisualSceneDescriptor,
)
from schemas.edit import validate_edit_document

from .asset_intelligence import AssetMetadata, BrollPacingConfig, BrollPlacement, plan_broll_placements
from .creative_director import (
    CreativeDirectorAgent,
    DirectorModelGateway,
    DirectorResult,
    StoryboardPlan,
    ToolDispatcher,
)
from .media_understanding import build_creative_context_packet
from .visual_feedback import CritiqueCallback, RefinementResult, run_bounded_refinement


@dataclass
class DirectorPipelineResult:
    """Structured outcome of ``run_director_edit_for_clip``."""

    ok: bool
    clip_id: str
    context_packet: Optional[CreativeContextPacket] = None
    director_result: Optional[DirectorResult] = None
    broll_placements: list[BrollPlacement] = field(default_factory=list)
    refinement_result: Optional[RefinementResult] = None
    document: Optional[dict[str, Any]] = None
    project_dir: Optional[Path] = None
    render_result: Optional[RenderResult] = None
    output_path: Optional[Path] = None
    stages_completed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "clip_id": self.clip_id,
            "stages_completed": list(self.stages_completed),
            "broll_count": len(self.broll_placements),
            "refinement_approved": (
                self.refinement_result.approved if self.refinement_result is not None else None
            ),
            "document": self.document,
            "project_dir": str(self.project_dir) if self.project_dir else None,
            "output_path": str(self.output_path) if self.output_path else None,
            "errors": list(self.errors),
        }


_DOMAIN_SKILL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "podcast": ("podcast", "podcast_educational", "educational", "talking_head"),
    "interview": ("podcast", "interview", "podcast_educational", "educational"),
    "educational": ("educational", "podcast_educational", "explainer", "tutorial"),
    "education": ("education", "podcast_educational", "editorial_explainer", "explainer"),
    "gaming": ("gaming", "gameplay", "esports", "high_energy"),
    "esports": ("gaming", "esports", "gameplay", "high_energy"),
    "gameplay": ("gaming", "gameplay", "esports", "high_energy"),
    "twitch": ("gaming", "twitch", "irl_streaming", "reaction"),
    "irl": ("irl", "irl_streaming", "livestream", "reaction"),
    "livestream": ("irl", "irl_streaming", "livestream", "reaction"),
    "stream": ("irl", "irl_streaming", "livestream"),
    "reaction": ("irl", "irl_streaming", "reaction", "high_energy"),
    "aeos": ("aeos", "aevy", "editorial", "explainer", "evidence"),
    "aevy": ("aeos", "aevy", "editorial", "explainer", "evidence"),
    "documentary": ("aeos", "editorial", "storytelling", "evidence"),
    "policy": ("aeos", "policy", "editorial", "explainer"),
    "geopolitics": ("aeos", "policy", "editorial", "news"),
    "storytelling": ("storytelling", "story", "narrative"),
    "story": ("storytelling", "story", "narrative"),
    "narrative": ("storytelling", "story", "narrative"),
    "confession": ("storytelling", "story", "narrative"),
    "finance": ("editorial", "explainer", "editorial_explainer", "finance"),
    "tech": ("editorial", "explainer", "editorial_explainer", "tech"),
    "software": ("editorial", "explainer", "editorial_explainer", "tech"),
    "ai": ("editorial", "explainer", "editorial_explainer", "tech"),
    "business": ("editorial", "explainer", "editorial_explainer", "aeos"),
    "marketing": ("editorial", "explainer", "editorial_explainer", "podcast_educational"),
    "creator": ("premium_typography", "podcast_educational", "typography"),
    "analysis": ("editorial", "explainer", "editorial_explainer", "analysis"),
    "tutorial": ("editorial", "explainer", "editorial_explainer", "tutorial"),
    "news": ("editorial", "aeos", "news", "explainer"),
    "explainer": ("editorial", "explainer", "editorial_explainer", "aeos"),
    "depth": ("depth", "depth_typography", "text_behind", "hero_text"),
    "text_behind": ("depth", "depth_typography", "text_behind", "hero_text"),
    "hormozi": ("typography", "kinetic", "captions", "premium_typography"),
    "kinetic": ("typography", "kinetic", "captions", "premium_typography"),
    "captions": ("typography", "kinetic", "captions", "premium_typography"),
}

_OVERLAY_STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "but", "so", "if", "when", "then", "that", "this",
        "these", "those", "with", "for", "from", "into", "about", "just", "very", "really",
        "like", "you", "your", "they", "their", "them", "we", "our", "i", "my",
        "me", "he", "she", "it", "its", "is", "are", "was", "were", "be", "been", "being",
        "have", "has", "had", "do", "does", "did", "will", "would", "can", "could", "to",
        "of", "in", "on", "at", "by", "as", "what", "know", "want", "make", "get", "got",
        "going", "think", "see", "look", "use", "thing", "things", "way", "here", "there",
        "said", "says", "saying", "tell", "told", "mean", "talk", "talking", "actually",
        "basically", "literally", "probably", "maybe", "something", "someone", "anything",
        "everything", "nothing", "people", "because", "kind", "sort", "much", "more",
        "many", "some", "even", "also", "still", "always", "never", "been", "being",
    }
)


def _extract_tokens(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [tok for tok in re.split(r"[^A-Za-z0-9_]+", value.lower()) if len(tok) >= 2]
    if isinstance(value, Mapping):
        tokens: list[str] = []
        for item in value.values():
            tokens.extend(_extract_tokens(item))
        return tokens
    if isinstance(value, Sequence):
        tokens = []
        for item in value:
            tokens.extend(_extract_tokens(item))
        return tokens
    return []


def build_context_packet_from_clip(
    clip_id: str,
    *,
    words: Any = None,
    transcript_text: str = "",
    layout_segments: Sequence[Mapping[str, Any]] | None = None,
    duration_s: float | None = None,
    clip_context: Mapping[str, Any] | None = None,
    framing_data: Any = None,
) -> CreativeContextPacket:
    """Build a ``CreativeContextPacket`` enriched with clip-selection metadata."""
    base = build_creative_context_packet(
        clip_id=clip_id or "clip",
        words=words,
        framing_data=framing_data,
        duration_s=duration_s,
    )
    ctx = dict(clip_context or {})
    tags: list[str] = list(base.summary_tags)
    seen_tags = {t.lower() for t in tags}

    def _add_tag(tag: str) -> None:
        clean = str(tag).strip().lower().replace("-", "_")
        if clean and clean not in seen_tags:
            seen_tags.add(clean)
            tags.append(clean)

    # Expand explicit clip selection metadata (`niche`, `content_type`,
    # `arc_type`, `story_plan`, `edit_context`, `style_hint`, `director_skills`).
    known_skills = set(list_skills())
    explicit_skills: list[str] = []
    for key in ("director_skills", "skills"):
        raw_list = ctx.get(key)
        if isinstance(raw_list, (list, tuple)):
            for item in raw_list:
                name = str(item).strip().lower()
                if name in known_skills:
                    explicit_skills.append(name)
                    _add_tag(name)
    nested_ec = ctx.get("edit_context")
    if isinstance(nested_ec, Mapping):
        raw_nested_skills = nested_ec.get("skills")
        if isinstance(raw_nested_skills, (list, tuple)):
            for item in raw_nested_skills:
                name = str(item).strip().lower()
                if name in known_skills:
                    explicit_skills.append(name)
                    _add_tag(name)

    meta_tokens: list[str] = []
    for field_name in ("niche", "content_type", "arc_type", "style_hint", "story_plan", "edit_context"):
        meta_tokens.extend(_extract_tokens(ctx.get(field_name)))
    for tok in meta_tokens:
        _add_tag(tok)
        for mapped in _DOMAIN_SKILL_SYNONYMS.get(tok, ()):
            _add_tag(mapped)
        if tok in known_skills:
            _add_tag(tok)

    # Reflect layout framing signals into visual_scenes & tags when available.
    visual_scenes = list(base.visual_scenes)
    segs = [s for s in (layout_segments or []) if isinstance(s, Mapping)]
    total_layout = sum(max(0.0, float(s.get("t1", 0.0)) - float(s.get("t0", 0.0))) for s in segs)
    single_dur = sum(
        max(0.0, float(s.get("t1", 0.0)) - float(s.get("t0", 0.0)))
        for s in segs
        if s.get("type") == "single_face"
    )
    multi_dur = sum(
        max(0.0, float(s.get("t1", 0.0)) - float(s.get("t0", 0.0)))
        for s in segs
        if s.get("type") in {"stack_2", "stack_n", "facecam_stack"}
    )
    if total_layout > 0:
        if single_dur / total_layout >= 0.75:
            _add_tag("speaker")
            _add_tag("portrait")
            _add_tag("talking_head")
        if multi_dur / total_layout >= 0.25:
            _add_tag("multi_speaker")
            _add_tag("podcast")
    if not visual_scenes and segs:
        for idx, seg in enumerate(segs):
            t0 = max(0.0, float(seg.get("t0", 0.0)))
            t1 = max(t0 + 0.05, float(seg.get("t1", t0 + 0.5)))
            ltype = str(seg.get("type") or "single_face")
            subj_count = 2 if ltype in {"stack_2", "stack_n", "facecam_stack"} else (1 if ltype == "single_face" else 0)
            if ltype == "stack_n":
                subj_count = len(seg.get("crops") or [])
            visual_scenes.append(
                VisualSceneDescriptor(
                    scene_id=f"seg_{idx}",
                    t0=t0,
                    t1=t1,
                    layout_type=ltype if ltype in {"single_face", "stack_2", "stack_n", "blur_fit", "facecam_stack"} else "unknown",
                    shot_index=idx,
                    subject_count=subj_count,
                    motion_intensity=0.25 if ltype == "single_face" else 0.45,
                    tags=[ltype, "speaker"] if subj_count >= 1 else [ltype],
                )
            )

    story_plan = ctx.get("story_plan") if isinstance(ctx.get("story_plan"), Mapping) else {}
    hook_text = str(
        ctx.get("hook_text")
        or (nested_ec.get("hook_phrase") if isinstance(nested_ec, Mapping) else "")
        or story_plan.get("opening_hook")
        or (base.hook_payoff.hook.text if base.hook_payoff.hook else "")
        or ""
    ).strip()
    payoff_text = str(
        ctx.get("payoff_text")
        or (nested_ec.get("payoff_phrase") if isinstance(nested_ec, Mapping) else "")
        or story_plan.get("payoff")
        or (base.hook_payoff.payoff.text if base.hook_payoff.payoff else "")
        or ""
    ).strip()
    dur = float(base.media.duration_s or duration_s or 1.0)
    hook_span = base.hook_payoff.hook
    if hook_span is None and hook_text:
        hook_span = HookPayoffSpan(t0=0.0, t1=min(dur, 3.0), text=hook_text, strength=0.75, reason="clip_metadata")
    elif hook_span is not None and hook_text and not hook_span.text:
        hook_span = hook_span.model_copy(update={"text": hook_text})

    payoff_span = base.hook_payoff.payoff
    if payoff_span is None and payoff_text and dur > 3.0:
        payoff_span = HookPayoffSpan(
            t0=max(0.0, dur - 3.0), t1=dur, text=payoff_text, strength=0.75, reason="clip_metadata"
        )
    elif payoff_span is not None and payoff_text and not payoff_span.text:
        payoff_span = payoff_span.model_copy(update={"text": payoff_text})

    arc_score = float(base.hook_payoff.arc_score or (0.75 if hook_span and payoff_span else 0.0))
    hook_payoff = HookPayoffSummary(
        hook=hook_span,
        payoff=payoff_span,
        has_valley_to_peak=bool(base.hook_payoff.has_valley_to_peak or story_plan.get("reveal")),
        arc_score=max(0.0, min(1.0, arc_score)),
    )

    provenance = dict(base.provenance)
    if ctx.get("niche"):
        provenance["niche"] = str(ctx["niche"])
    if ctx.get("content_type"):
        provenance["content_type"] = str(ctx["content_type"])
    if explicit_skills:
        provenance["explicit_skills"] = ",".join(dict.fromkeys(explicit_skills))
    # The creator's direction travels as one short, quoted field. It is the
    # only user-authored text the director treats as an instruction; everything
    # else in the packet stays data.
    brief = ctx.get("brief")
    if isinstance(brief, Mapping):
        direction = " ".join(str(brief.get("prompt") or "").split())
        if direction:
            provenance["creative_brief"] = direction[:800]
        tier = str(brief.get("tier") or "").strip().lower()
        if tier in {"go", "pro"}:
            provenance["edit_tier"] = tier

    resolved_text = str(base.transcript_text or transcript_text or "").strip()
    resolved_wc = base.word_count or (len(resolved_text.split()) if resolved_text else 0)
    return base.model_copy(
        update={
            "transcript_text": resolved_text,
            "word_count": resolved_wc,
            "summary_tags": tags,
            "visual_scenes": visual_scenes,
            "hook_payoff": hook_payoff,
            "provenance": provenance,
        }
    )


def select_director_skills_for_clip(
    packet: CreativeContextPacket,
    *,
    clip_context: Mapping[str, Any] | None = None,
    max_skills: int = 3,
    skills_dir: Any = None,
) -> list[EditingSkill]:
    """Select ordered director skills honoring both explicit hints and context scoring."""
    selected = select_skills_for_context(
        packet,
        max_skills=max_skills,
        min_score=0.0,
        skills_dir=skills_dir,
    )
    ctx = clip_context or {}
    explicit_raw: list[str] = []
    for key in ("director_skills", "skills"):
        if isinstance(ctx.get(key), (list, tuple)):
            explicit_raw.extend(str(item).strip().lower() for item in ctx[key])
    nested_ec = ctx.get("edit_context")
    if isinstance(nested_ec, Mapping) and isinstance(nested_ec.get("skills"), (list, tuple)):
        explicit_raw.extend(str(item).strip().lower() for item in nested_ec["skills"])

    if not explicit_raw:
        return selected

    by_name = {s.name: s for s in selected}
    available = set(list_skills(skills_dir=skills_dir))
    ordered: list[EditingSkill] = []
    from director_skills import load_skill

    for name in explicit_raw:
        if name in available and all(s.name != name for s in ordered):
            ordered.append(by_name.get(name) or load_skill(name, skills_dir=skills_dir))
    for skill in selected:
        if all(s.name != skill.name for s in ordered):
            ordered.append(skill)
    return ordered[:max(1, max_skills)]


def _compact_phrase(text: str, *, max_words: int = 5, max_chars: int = 34) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip(" .,:;!?\"'()[]{}")
    if not clean:
        return ""
    words = clean.split()
    if len(words) > max_words:
        words = words[:max_words]
    joined = " ".join(words)
    if len(joined) > max_chars:
        trimmed = joined[:max_chars].rsplit(" ", 1)[0].strip()
        joined = trimmed if len(trimmed) >= 6 else joined[:max_chars].strip()
    return joined


def _hook_phrase_from_captions(captions: Sequence[Mapping[str, Any]]) -> str:
    tokens: list[str] = []
    for cap in captions[:4]:
        for w in cap.get("words") or []:
            tok = str(w.get("w") or "").strip()
            if tok:
                tokens.append(tok)
        if len(tokens) >= 6:
            break
    if not tokens:
        return ""
    non_stop = [re.sub(r"[^A-Za-z0-9%$+-]", "", t) for t in tokens]
    meaningful = [t for t in non_stop if t and t.lower() not in _OVERLAY_STOPWORDS]
    if len(meaningful) >= 2:
        return _compact_phrase(" ".join(meaningful[:4]), max_words=4, max_chars=30).upper()
    return _compact_phrase(" ".join(tokens[:4]), max_words=4, max_chars=30).upper()


def _extract_beat_callout_label(
    captions: Sequence[Mapping[str, Any]],
    t0: float,
    t1: float,
    fallback_keywords: Sequence[str] = (),
) -> tuple[str, str, float, bool]:
    """Pick a spoken metric or 1-3 word focal phrase inside ``[t0, t1]``."""
    window_caps = [
        c for c in captions
        if float(c.get("t1", 0.0)) >= t0 and float(c.get("t0", 0.0)) <= t1
    ]
    for cap in window_caps:
        words = list(cap.get("words") or [])
        for wi, w in enumerate(words):
            tok = re.sub(r"^[^A-Za-z0-9$%+-]+|[^A-Za-z0-9$%+-]+$", "", str(w.get("w") or ""))
            if re.search(r"\d", tok) and len(tok) <= 10:
                neighbor = ""
                if wi + 1 < len(words):
                    nxt = re.sub(r"[^A-Za-z0-9$%+-]", "", str(words[wi + 1].get("w") or ""))
                    if nxt and nxt.lower() not in _OVERLAY_STOPWORDS and len(nxt) <= 12:
                        neighbor = nxt.upper()
                return tok.upper(), neighbor, float(w.get("t0", cap.get("t0", t0))), True

    for cap in window_caps:
        words = [
            (str(w.get("w") or ""), float(w.get("t0", cap.get("t0", t0))))
            for w in (cap.get("words") or [])
        ]
        meaningful = [
            (re.sub(r"[^A-Za-z0-9$%+-]", "", tok), wt)
            for tok, wt in words
            if len(re.sub(r"[^A-Za-z0-9$%+-]", "", tok)) >= 4
            and re.sub(r"[^A-Za-z0-9$%+-]", "", tok).lower() not in _OVERLAY_STOPWORDS
        ]
        if meaningful:
            phrase = " ".join(tok for tok, _ in meaningful[:2]).upper()
            return _compact_phrase(phrase, max_words=2, max_chars=24), "", meaningful[0][1], False

    kw_clean = [k.upper() for k in fallback_keywords if k and k.lower() not in _OVERLAY_STOPWORDS]
    if kw_clean:
        return _compact_phrase(" ".join(kw_clean[:2]), max_words=2, max_chars=24), "", t0, False
    return "", "", t0, False


def plan_director_overlays(
    packet: CreativeContextPacket,
    skills: Sequence[EditingSkill],
    captions: Sequence[Mapping[str, Any]],
    style: Mapping[str, Any],
    *,
    clip_context: Mapping[str, Any] | None = None,
    duration_s: float = 0.0,
    hero_windows: Sequence[tuple[float, float]] = (),
    layout_segments: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Build tasteful opening hook & mid-clip beat callouts grounded in clip content."""
    ctx = clip_context or {}
    if ctx.get("enable_editing") is False or ctx.get("enable_director_overlays") is False:
        return []
    duration = float(duration_s or packet.media.duration_s or 0.0)
    if duration < 2.2:
        return []
    # Stacked footage already has a narrow seam that belongs to captions. Big
    # callout cards over a facecam/panel look cheap, so keep those layouts clean
    # and let the refined caption band carry the typography.
    if any(str(segment.get("type")) in {"stack_2", "stack_n", "facecam_stack"} for segment in layout_segments):
        return []

    skill_names = [s.name for s in skills]
    primary_skill = skill_names[0] if skill_names else "premium_typography"
    emph_colors = list((style.get("emphasis") or {}).get("colors") or ["#FFE600", "#38BDF8"])
    primary_accent = emph_colors[0] if emph_colors else "#FFE600"
    secondary_accent = emph_colors[1] if len(emph_colors) > 1 else "#38BDF8"

    if primary_skill in {"aeos", "editorial_explainer"} or style.get("name") == "p3":
        base_theme = "light_clean"
        hook_anim = "swipe_up"
        beat_anim = "blur_scale"
    elif primary_skill in {"gaming", "irl_streaming"} or style.get("name") == "p1":
        base_theme = "dark_glass"
        hook_anim = "bounce_scale"
        beat_anim = "pop"
    else:
        base_theme = "dark_glass"
        hook_anim = "swipe_down"
        beat_anim = "swipe_up"

    overlays: list[dict[str, Any]] = []
    used_labels: set[str] = set()

    def _conflicts(t0: float, t1: float) -> bool:
        if any(t0 < h1 + 0.15 and h0 - 0.15 < t1 for h0, h1 in hero_windows):
            return True
        return any(t0 < float(o["t1"]) + 0.25 and float(o["t0"]) - 0.25 < t1 for o in overlays)

    # 1. Opening hook / title card inside the first ~0.15s..2.5s window.
    story_plan = ctx.get("story_plan") if isinstance(ctx.get("story_plan"), Mapping) else {}
    nested_ec = ctx.get("edit_context") if isinstance(ctx.get("edit_context"), Mapping) else {}
    raw_hook = (
        ctx.get("viral_title")
        or ctx.get("hook_text")
        or nested_ec.get("hook_phrase")
        or story_plan.get("opening_hook")
        or (packet.hook_payoff.hook.text if packet.hook_payoff.hook else "")
    )
    hook_label = _compact_phrase(str(raw_hook or ""), max_words=5, max_chars=32).upper()
    if len(hook_label) < 4:
        hook_label = _hook_phrase_from_captions(captions)

    hook_t0 = 0.12
    hook_t1 = min(duration - 0.4, 2.55)
    if hook_label and hook_t1 - hook_t0 >= 0.9 and not _conflicts(hook_t0, hook_t1):
        overlays.append(
            {
                "kind": "hook_title",
                "text": hook_label,
                "t0": round(hook_t0, 3),
                "t1": round(hook_t1, 3),
                "y_pct": 14.5,
                "anim": hook_anim,
                "accent_color": primary_accent,
                "theme": base_theme,
                "font_size": 64,
            }
        )
        used_labels.add(hook_label.lower())

    # 2. Timed mid-clip beat/proof/stat callouts distributed cleanly across clip duration.
    max_total = 1 if duration < 8.0 else (2 if duration < 22.0 else (3 if duration < 45.0 else 4))
    min_spacing = max(6.5, duration / max(2, max_total + 1))

    candidate_windows: list[tuple[float, float, Sequence[str]]] = []
    for beat in packet.semantic_beats:
        if beat.t0 < 3.2 or beat.t0 > duration - 1.5:
            continue
        if beat.role in {"escalation", "reveal", "payoff", "rehook", "setup"} or beat.energy_level == "high":
            candidate_windows.append((beat.t0, min(duration - 0.4, beat.t0 + 2.4), beat.keywords))

    # Fallback anchors evenly spaced through longer clips when beats are coarse.
    if len(candidate_windows) < max_total - len(overlays) and duration >= 10.0:
        slots = max_total - 1
        for slot_i in range(slots):
            center = duration * ((slot_i + 1.15) / (slots + 1.35))
            if center >= 4.0 and center <= duration - 1.8:
                candidate_windows.append((center - 0.8, min(duration - 0.4, center + 1.8), ()))

    # Order candidates by time, prioritizing numeric facts or spoken focal phrases.
    candidate_windows.sort(key=lambda item: item[0])
    last_end = overlays[-1]["t1"] if overlays else 0.0
    for win_t0, win_t1, kws in candidate_windows:
        if len(overlays) >= max_total:
            break
        if win_t0 < last_end + min_spacing * 0.65:
            continue
        label, sub, anchor_t, is_stat = _extract_beat_callout_label(captions, win_t0, win_t1, kws)
        if not label or label.lower() in used_labels or len(label) < 2:
            continue
        ov_t0 = max(3.0, anchor_t)
        ov_t1 = min(duration - 0.35, ov_t0 + (2.0 if is_stat else 1.8))
        if ov_t1 - ov_t0 < 0.75 or _conflicts(ov_t0, ov_t1):
            continue
        overlays.append(
            {
                "kind": "stat_callout" if is_stat else "beat_callout",
                "text": label,
                "subtext": sub,
                "t0": round(ov_t0, 3),
                "t1": round(ov_t1, 3),
                "y_pct": 18.0 if is_stat else 16.0,
                "anim": "pop" if is_stat else beat_anim,
                "accent_color": secondary_accent if len(overlays) % 2 else primary_accent,
                "theme": "solid_accent" if is_stat else base_theme,
                "font_size": 74 if is_stat else 58,
            }
        )
        used_labels.add(label.lower())
        last_end = ov_t1

    return overlays


def _snap_frame(value: float, fps: int) -> float:
    return round(round(float(value) * fps) / fps, 6)


def _safe_id(raw: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_")
    return (cleaned or fallback)[:64]


def _attach_broll_placements(
    document: Mapping[str, Any],
    placements: Sequence[BrollPlacement],
) -> dict[str, Any]:
    """Merge ``BrollPlacement`` entries into a V2 document's scene and tracks."""
    if not placements:
        return copy.deepcopy(dict(document))

    updated = copy.deepcopy(dict(document))
    fps = int(updated.get("fps") or 30)
    duration = float(updated.get("duration") or 0.0)
    scene = list(updated.get("scene") or [])
    tracks = list(updated.get("tracks") or [])
    existing_node_ids = {str(node.get("id")) for node in scene if isinstance(node, Mapping)}

    broll_clips: list[dict[str, Any]] = []
    for index, placement in enumerate(placements):
        t0 = max(0.0, _snap_frame(placement.t0, fps))
        t1 = _snap_frame(placement.t1, fps)
        if duration > 0.0:
            t1 = min(t1, _snap_frame(duration, fps))
        if t1 <= t0:
            continue

        node_id = _safe_id(f"broll_{placement.placement_id}_{index}", f"broll_node_{index}")
        if node_id in existing_node_ids:
            node_id = _safe_id(f"{node_id}_{index}", f"broll_node_{index}")
        existing_node_ids.add(node_id)

        box = placement.box
        scene.append(
            {
                "id": node_id,
                "kind": "video" if placement.src else "rect",
                "t0": t0,
                "t1": t1,
                "src": placement.src,
                "transform": {
                    "x": round(float(box.x), 4),
                    "y": round(float(box.y), 4),
                    "w": round(float(box.w), 4),
                    "h": round(float(box.h), 4),
                    "rotation": 0.0,
                    "opacity": 1.0,
                    "z": 5,
                },
                "children": [],
            }
        )
        broll_clips.append(
            {
                "id": _safe_id(f"broll_clip_{placement.placement_id}_{index}", f"broll_clip_{index}"),
                "t0": t0,
                "t1": t1,
                "node_ids": [node_id],
            }
        )

    if not broll_clips:
        return updated

    updated["scene"] = scene
    tracks.append(
        {
            "id": _safe_id("track_broll_ai", "track_broll_ai"),
            "kind": "overlay",
            "name": "AI B-Roll",
            "hidden": False,
            "muted": False,
            "clips": broll_clips,
        }
    )
    updated["tracks"] = tracks
    if validate_edit_document(updated):
        return copy.deepcopy(dict(document))
    return updated


def run_director_edit_for_clip(
    clip_id: str,
    *,
    source_path: str | Path | None = None,
    words: Any = None,
    framing_data: Any = None,
    audio_data: Optional[Mapping[str, Any]] = None,
    ffmpeg_meta: Optional[Mapping[str, Any]] = None,
    duration_s: Optional[float] = None,
    context_packet: Optional[CreativeContextPacket] = None,
    gateway: Optional[DirectorModelGateway] = None,
    agent: Optional[CreativeDirectorAgent] = None,
    tool_dispatch: Optional[ToolDispatcher] = None,
    skills_dir: Any = None,
    base_document: Optional[Mapping[str, Any]] = None,
    storyboard: Optional[StoryboardPlan] = None,
    max_director_steps: int = 8,
    assets: Optional[Sequence[AssetMetadata]] = None,
    broll_config: Optional[BrollPacingConfig] = None,
    critique_fn: Optional[CritiqueCallback] = None,
    platform: Optional[str] = None,
    max_refinement_iterations: int = 3,
    min_refinement_score: float = 0.85,
    renderer: Optional[Renderer] = None,
    render: bool = True,
    project_dir: str | Path | None = None,
    output_path: str | Path | None = None,
    style: Mapping[str, Any] | str | None = None,
    quality: str = "looks",
    clip_context: Optional[Mapping[str, Any]] = None,
) -> DirectorPipelineResult:
    """Run the full Phase 12 Creative Director pipeline for a single clip."""
    stages: list[str] = []

    # 1. Media understanding -> CreativeContextPacket
    packet = context_packet or (
        build_context_packet_from_clip(
            clip_id=clip_id,
            words=words,
            framing_data=framing_data,
            duration_s=duration_s,
            clip_context=clip_context,
        )
        if clip_context
        else build_creative_context_packet(
            clip_id=clip_id,
            words=words,
            framing_data=framing_data,
            audio_data=audio_data,
            ffmpeg_meta=ffmpeg_meta,
            duration_s=duration_s,
        )
    )
    stages.append("media_understanding")

    # 2. Creative director -> EditDocumentV2
    director = agent or CreativeDirectorAgent(
        gateway=gateway or DirectorModelGateway(),
        max_steps=max_director_steps,
        skills_dir=skills_dir,
        tool_dispatch=tool_dispatch,
    )
    director_result = director.run(
        packet,
        base_document=base_document,
        storyboard=storyboard,
        max_steps=max_director_steps,
    )
    if not director_result.ok or director_result.document is None:
        return DirectorPipelineResult(
            ok=False,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            stages_completed=stages,
            errors=list(director_result.errors) or ["creative_director produced no document"],
        )
    stages.append("creative_director")

    # 3. Asset intelligence -> subject-safe B-roll placements
    asset_list = list(assets or [])
    placements = plan_broll_placements(packet, asset_list, config=broll_config) if asset_list else []
    document_with_broll = _attach_broll_placements(director_result.document, placements)
    stages.append("asset_intelligence")

    # 4. Visual feedback -> bounded refinement loop (0 = skip entirely)
    if max_refinement_iterations > 0:
        refinement_result = run_bounded_refinement(
            document_with_broll,
            critique_fn=critique_fn,
            context_packet=packet,
            platform=platform,
            max_iterations=max_refinement_iterations,
            min_score=min_refinement_score,
        )
        refined_doc = copy.deepcopy(refinement_result.document)
        stages.append("visual_feedback")
    else:
        refinement_result = None
        refined_doc = copy.deepcopy(document_with_broll)
    if source_path is not None:
        source_block = dict(refined_doc.get("source") or {})
        source_block["path"] = str(source_path)
        refined_doc["source"] = source_block

    if not render:
        return DirectorPipelineResult(
            ok=True,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            broll_placements=placements,
            refinement_result=refinement_result,
            document=refined_doc,
            stages_completed=stages,
        )

    # 5. HyperFramesRenderer -> compose project & render MP4
    resolved_project_dir = (
        Path(project_dir)
        if project_dir is not None
        else Path(tempfile.mkdtemp(prefix=f"director_{_safe_id(clip_id, 'clip')}_"))
    )
    built = build_edit_project(
        refined_doc,
        style=style,
        video_path=source_path,
        out_dir=resolved_project_dir,
        fps=int(refined_doc.get("fps") or 30),
        duration_s=float(refined_doc.get("duration") or packet.media.duration_s or 0.0) or None,
    )
    if not built.ok:
        return DirectorPipelineResult(
            ok=False,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            broll_placements=placements,
            refinement_result=refinement_result,
            document=refined_doc,
            project_dir=resolved_project_dir,
            stages_completed=stages,
            errors=["HyperFrames compose failed: " + "; ".join(built.errors)],
        )

    active_renderer = renderer or HyperFramesRenderer()
    render_result = active_renderer.render_composed(
        built,
        out_path=output_path,
        quality=quality,
    )
    stages.append("hyperframes_render")

    rendered_out = getattr(render_result, "mp4_path", None) or (
        Path(output_path) if output_path is not None and render_result.ok else None
    )
    errors = [] if render_result.ok else [str(getattr(render_result, "error", None) or "render failed")]
    return DirectorPipelineResult(
        ok=bool(render_result.ok),
        clip_id=clip_id,
        context_packet=packet,
        director_result=director_result,
        broll_placements=placements,
        refinement_result=refinement_result,
        document=refined_doc,
        project_dir=Path(built.project_dir) if built.project_dir else resolved_project_dir,
        render_result=render_result,
        output_path=Path(rendered_out) if rendered_out is not None else None,
        stages_completed=stages,
        errors=errors,
    )


__all__ = [
    "DirectorPipelineResult",
    "build_context_packet_from_clip",
    "plan_director_overlays",
    "run_director_edit_for_clip",
    "select_director_skills_for_clip",
]
