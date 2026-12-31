"""Whole-story planning layer before individual scene authoring (Upgrade #1 & #2).

Plans the complete narrative arc BEFORE any scene is created:
  - core_message
  - desired_viewer_feeling
  - strongest_moment
  - attention_shifts (with meaning-driven transition recommendations)
  - visual_metaphor (optional — omitted when personal claim or restraint fits better)
  - protected_moments (human expressions, gestures, product demonstrations, punchlines)
  - opening_ending_relationship (including optional callback eligibility & motif)
  - intensity_curve (`quiet` | `steady` | `rising` | `peak` | `reflective`)
  - adaptive target_speaker_presence (replaces hard 55% floor!)
  - editorial_principles_selected

Also provides long-recording transcript windowing so the director ALWAYS sees the ending
and opening-to-ending payoff even on 5–10 minute recordings.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .editorial_principles import EditorialPrinciple, select_relevant_principles
from .semantic_vision import SemanticVisionSummary

STORY_PLAN_VERSION = "1.0"

VALID_INTENSITIES = frozenset({"quiet", "steady", "rising", "peak", "reflective"})
VALID_TRANSITIONS = frozenset({"cut", "crossfade", "dip_dark", "dip_paper"})

# Conceptual metaphor seeds for abstract educational claims (NOT personal named claims)
_METAPHOR_CLUSTERS: Tuple[Tuple[Tuple[str, ...], str, Tuple[str, ...]], ...] = (
    (
        ("distribution", "nobody", "sees", "audience", "reach", "selling", "ads"),
        "invisible dark storefront versus lit busy street",
        ("dark closed storefront at night", "glowing city street traffic light trails"),
    ),
    (
        ("caffeine", "coffee", "roast", "charge", "energy", "awake"),
        "dark roasted coffee beans and morning sunrise energy",
        ("dark roasted espresso coffee beans macro", "warm golden sunrise horizon"),
    ),
    (
        ("time", "focus", "habit", "compound", "daily", "consistency"),
        "quiet mechanical clockwork and steady compass",
        ("minimalist brass pocket watch macro", "quiet desk notebook morning light"),
    ),
    (
        ("system", "scale", "build", "machine", "process"),
        "architectural bridge and engineered blueprint",
        ("minimal concrete architectural lines", "geometric steel bridge geometry"),
    ),
)

_PERSONAL_CLAIM_RE = re.compile(
    r"\b(?:i\s+am\s+here\s+with|my\s+(?:friend|brother|team|company|office|home|journey)|"
    r"winner\s+of\s+\d{4}|olympiad|award\s+for\s+this\s+year)\b",
    re.IGNORECASE,
)

_PRODUCT_DEMO_CUE_RE = re.compile(
    r"\b(?:so\s+this\s+is|check\s+out\s+this|paper\s+boat|dark\s+roast|mg\s+of\s+caffeine|"
    r"this\s+(?:can|bottle|pack|serum|watch|phone|device|product)|unboxing|let\s+me\s+show\s+you)\b",
    re.IGNORECASE,
)

_TENSION_QUESTION_RE = re.compile(r"\?|(?:\bbut\s+if\b|\bwhy\s+most\b|\bwhat\s+if\b)", re.IGNORECASE)
_CLOSING_PAYOFF_RE = re.compile(r"\b(?:so\s+don'?t|because|the\s+bottom\s+line|that'?s\s+why|let'?s\s+go)\b", re.IGNORECASE)
_SHIFT_CUE_RE = re.compile(r"\b(?:but|that'?s\s+where|however|so\s+don'?t|because|and\s+i\s+think|instead)\b", re.IGNORECASE)


@dataclass(frozen=True)
class StoryPlan:
    """Whole-story creative blueprint persisted inside UnifiedTimeline.metadata['story_plan']."""

    version: str = STORY_PLAN_VERSION
    core_message: str = ""
    desired_viewer_feeling: str = "clear engagement"
    strongest_moment: Dict[str, Any] = field(default_factory=dict)
    attention_shifts: Tuple[Dict[str, Any], ...] = ()
    visual_metaphor: Optional[Dict[str, Any]] = None
    protected_moments: Tuple[Dict[str, Any], ...] = ()
    opening_ending_relationship: Dict[str, Any] = field(default_factory=dict)
    intensity_curve: Tuple[Dict[str, Any], ...] = ()
    target_speaker_presence: float = 0.65
    editorial_principles_selected: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "core_message": self.core_message,
            "desired_viewer_feeling": self.desired_viewer_feeling,
            "strongest_moment": dict(self.strongest_moment),
            "attention_shifts": list(self.attention_shifts),
            "visual_metaphor": dict(self.visual_metaphor) if self.visual_metaphor else None,
            "protected_moments": list(self.protected_moments),
            "opening_ending_relationship": dict(self.opening_ending_relationship),
            "intensity_curve": list(self.intensity_curve),
            "target_speaker_presence": round(float(self.target_speaker_presence), 3),
            "editorial_principles_selected": list(self.editorial_principles_selected),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "StoryPlan":
        return cls(
            version=str(raw.get("version") or STORY_PLAN_VERSION),
            core_message=str(raw.get("core_message") or "").strip(),
            desired_viewer_feeling=str(raw.get("desired_viewer_feeling") or "clear engagement").strip(),
            strongest_moment=dict(raw.get("strongest_moment") or {}),
            attention_shifts=tuple(dict(x) for x in (raw.get("attention_shifts") or []) if isinstance(x, Mapping)),
            visual_metaphor=dict(raw["visual_metaphor"]) if isinstance(raw.get("visual_metaphor"), Mapping) else None,
            protected_moments=tuple(dict(x) for x in (raw.get("protected_moments") or []) if isinstance(x, Mapping)),
            opening_ending_relationship=dict(raw.get("opening_ending_relationship") or {}),
            intensity_curve=tuple(dict(x) for x in (raw.get("intensity_curve") or []) if isinstance(x, Mapping)),
            target_speaker_presence=max(0.15, min(1.0, float(raw.get("target_speaker_presence", 0.65)))),
            editorial_principles_selected=tuple(str(x) for x in (raw.get("editorial_principles_selected") or [])),
        )


def build_story_transcript_context(
    words: Sequence[Mapping[str, Any]],
    *,
    max_detailed_words: int = 420,
    tail_guarantee_words: int = 140,
) -> Dict[str, Any]:
    """Build transcript context that ALWAYS includes the full ending even on long recordings (>420 words)."""
    n = len(words)
    full_text = " ".join(str(w.get("word") or "") for w in words).strip()
    if n <= max_detailed_words:
        return {
            "total_words": n,
            "truncated_middle": False,
            "opening_text": " ".join(str(w.get("word") or "") for w in words[: min(40, n)]),
            "ending_text": " ".join(str(w.get("word") or "") for w in words[max(0, n - 45) :]),
            "words": [
                {"w": str(w["word"]), "t0": round(float(w["start"]), 2), "t1": round(float(w["end"]), 2)}
                for w in words
            ],
        }

    # Long recording: keep full opening + evenly sampled middle anchors + GUARANTEED full ending!
    head_count = max(120, max_detailed_words - tail_guarantee_words - 60)
    tail_start = max(head_count, n - tail_guarantee_words)
    head_words = words[:head_count]
    tail_words = words[tail_start:]

    mid_slice = words[head_count:tail_start]
    # Sample short anchor snippets from the middle with timestamps so story arc stays completely visible
    mid_anchors: List[Dict[str, Any]] = []
    if mid_slice:
        n_anchors = min(6, max(2, len(mid_slice) // 45))
        step = max(1, len(mid_slice) // n_anchors)
        for k in range(0, len(mid_slice), step):
            chunk = mid_slice[k : k + 18]
            if chunk:
                mid_anchors.append({
                    "t0": round(float(chunk[0]["start"]), 2),
                    "t1": round(float(chunk[-1]["end"]), 2),
                    "excerpt": " ".join(str(x["word"]) for x in chunk),
                })

    return {
        "total_words": n,
        "truncated_middle": True,
        "full_story_summary_char_len": len(full_text),
        "opening_text": " ".join(str(w.get("word") or "") for w in words[:45]),
        "middle_anchors": mid_anchors,
        "ending_text": " ".join(str(w.get("word") or "") for w in words[max(0, n - 60) :]),
        "head_words": [
            {"w": str(w["word"]), "t0": round(float(w["start"]), 2), "t1": round(float(w["end"]), 2)}
            for w in head_words
        ],
        "tail_words": [
            {"w": str(w["word"]), "t0": round(float(w["start"]), 2), "t1": round(float(w["end"]), 2)}
            for w in tail_words
        ],
    }


def compute_adaptive_speaker_target(
    *,
    content_type: str,
    visual_density: str,
    protected_moments: Sequence[Mapping[str, Any]],
    duration: float,
    approved_asset_count: int = 0,
    is_personal_claim_only: bool = False,
) -> float:
    """Adjustable talking-head speaker presence target (NO hard 55% floor!).

    - Rich creator archive / demonstration stretches -> permits 0.25..0.50 speaker presence.
    - High protected human/product coverage or restrained preference -> 0.78..0.95 speaker presence.
    - Standard balanced explainer -> ~0.60..0.72.
    """
    ct = (content_type or "educational").strip().lower()
    dens = (visual_density or "balanced").strip().lower()
    dur = max(1.0, float(duration))

    # Measure fraction of duration covered by protected human/product moments
    prot_dur = sum(
        max(0.0, float(m.get("end", 0.0)) - float(m.get("start", 0.0)))
        for m in protected_moments
    )
    prot_frac = min(1.0, prot_dur / dur)

    if approved_asset_count >= 3 and prot_frac < 0.35:
        base = 0.35  # Permit full-screen creator archive / demonstration stretches!
    elif approved_asset_count >= 2 and prot_frac < 0.45:
        base = 0.45
    elif is_personal_claim_only and approved_asset_count == 0:
        base = 0.88  # Restrained human presence when personal claims lack creator archive
    elif ct == "product_showcase":
        base = max(0.68, min(0.85, 0.62 + prot_frac * 0.30))
    elif ct == "personal_brand":
        base = 0.72
    else:
        base = 0.62

    if dens == "restrained":
        base = min(0.95, base + 0.16)
    elif dens == "energetic":
        base = max(0.28, base - 0.14)

    # Protected moments raise the floor organically (never below protected coverage)
    base = max(base, min(0.92, prot_frac * 0.85))
    return round(max(0.22, min(0.96, base)), 2)


def build_offline_story_plan(
    *,
    duration: float,
    words: Sequence[Mapping[str, Any]],
    source_map: Mapping[str, Any],
    semantic_vision: Optional[SemanticVisionSummary],
    content_type: str,
    visual_density: str = "balanced",
    approved_asset_count: int = 0,
) -> Tuple[StoryPlan, List[EditorialPrinciple]]:
    """Construct a whole-story StoryPlan from transcript, source_map, and semantic VLM observations."""
    full_text = " ".join(str(w.get("word") or "") for w in words).strip()
    low_text = full_text.casefold()
    n = len(words)

    # 1. Protected moments from real time-aligned semantic VLM observations
    # PLUS conservative product-visibility protection when VLM is unavailable OR partially timed out!
    protected: List[Dict[str, Any]] = []
    has_product_cue = (content_type == "product_showcase") or bool(_PRODUCT_DEMO_CUE_RE.search(full_text))
    if semantic_vision is not None and semantic_vision.available:
        saw_product = False
        first_product_t: Optional[float] = None
        for obs in semantic_vision.observations:
            if obs.visible_product or obs.demonstration_active:
                saw_product = True
                if first_product_t is None:
                    first_product_t = obs.t_cut
            if not obs.protected_moment_candidate:
                continue
            kind = (
                "product_demo"
                if (obs.visible_product or obs.demonstration_active)
                else ("human_expression" if obs.expression in ("smiling", "laughing", "excited") else "gesture")
            )
            reason_parts = []
            if obs.visible_product:
                reason_parts.append(f"visible product: {obs.visible_product}")
            if obs.expression in ("smiling", "laughing", "excited"):
                reason_parts.append(f"expression: {obs.expression}")
            if obs.gestures:
                reason_parts.append("gestures: " + ", ".join(obs.gestures[:2]))
            if obs.important_action:
                reason_parts.append(obs.important_action)
            p_start = round(max(0.0, obs.t_cut - 0.85), 2)
            p_end = round(min(duration, obs.t_cut + 0.85), 2)
            # Merge adjacent overlapping protected moments of the same kind
            if protected and p_start <= protected[-1]["end"] + 0.35 and protected[-1]["kind"] == kind:
                protected[-1]["end"] = max(protected[-1]["end"], p_end)
            else:
                protected.append({
                    "start": p_start,
                    "end": p_end,
                    "source_id": obs.source_id,
                    "source_t": obs.source_t,
                    "kind": kind,
                    "reason": "; ".join(reason_parts) or "protected human/product moment",
                })
        # If middle VLM frames timed out / failed on a short product clip where a product WAS seen,
        # conservatively protect product visibility across the unobserved middle span!
        if saw_product and semantic_vision.partial and duration <= 18.0 and first_product_t is not None:
            guard_end = round(min(duration * 0.82, max(first_product_t + 3.0, duration - 1.5)), 2)
            protected.append({
                "start": round(max(0.0, first_product_t), 2),
                "end": guard_end,
                "source_id": "vlm_partial_timeout_guard",
                "source_t": round(first_product_t, 2),
                "kind": "product_demo",
                "reason": (
                    f"partial VLM coverage ({len(semantic_vision.observations)}/{semantic_vision.frames_requested} frames; "
                    f"timed_out={semantic_vision.timed_out_frames}) — conservatively protecting visible product window"
                ),
            })
    elif has_product_cue:
        # Honest VLM-unavailable conservative protection for product showcases so the physical product
        # is never buried under full-screen cards/B-roll when semantic vision is unavailable!
        guard_end = round(min(duration, max(3.5, duration * 0.78)), 2)
        protected.append({
            "start": 0.0,
            "end": guard_end,
            "source_id": "vlm_unavailable_guard",
            "source_t": 0.0,
            "kind": "product_demo",
            "reason": "semantic VLM unavailable — conservatively protecting product visibility (use non-occluding overlays)",
        })

    # 2. Identify personal claim vs abstract metaphor
    is_personal = bool(_PERSONAL_CLAIM_RE.search(full_text))
    visual_metaphor: Optional[Dict[str, Any]] = None
    if not is_personal:
        for keywords, concept, motifs in _METAPHOR_CLUSTERS:
            hits = sum(1 for k in keywords if k in low_text)
            if hits >= 2:
                visual_metaphor = {
                    "concept": concept,
                    "motifs": list(motifs),
                    "where_used": "mid_explanation",
                }
                break

    # 3. Opening/ending relationship & callback eligibility
    opening_words = words[: min(16, max(1, n // 3))]
    closing_words = words[max(0, n - min(18, max(1, n // 3))) :]
    opening_hook = " ".join(str(w["word"]) for w in opening_words).strip()
    ending_payoff = " ".join(str(w["word"]) for w in closing_words).strip()

    has_loop = (
        duration >= 12.0
        and not is_personal
        and (bool(_TENSION_QUESTION_RE.search(opening_hook)) or content_type == "educational")
        and bool(_CLOSING_PAYOFF_RE.search(ending_payoff))
    )
    opening_ending = {
        "opening_hook": opening_hook[:140],
        "ending_payoff": ending_payoff[:140],
        "callback_eligible": has_loop,
        "callback_motif": (visual_metaphor["concept"] if (has_loop and visual_metaphor) else ("opening_question_payoff" if has_loop else "")),
    }

    # 4. Attention shifts & meaning-driven transitions
    shifts: List[Dict[str, Any]] = []
    spans = source_map.get("spans") or []
    if len(spans) >= 2:
        for sp_idx, sp in enumerate(spans[1:], start=1):
            at_t = round(float(sp.get("cut_start", 0.0)), 2)
            is_last_span = (sp_idx == len(spans) - 1)
            shifts.append({
                "at_sec": at_t,
                "from_phase": "hook" if sp_idx == 1 else "explanation",
                "to_phase": "closing_reflection" if is_last_span else "core_explanation",
                "meaning": "Shift into closing takeaway" if is_last_span else "Answer opening tension with core mechanism",
                "transition_style": "dip_dark" if (is_last_span and duration >= 12.0) else "cut",
            })
    else:
        # Single-span recording: detect internal clause/pause shifts
        for idx in range(3, max(3, n - 3)):
            tok = str(words[idx].get("word") or "")
            gap = float(words[idx].get("start", 0.0)) - float(words[idx - 1].get("end", 0.0))
            if (gap >= 0.34 or _SHIFT_CUE_RE.match(tok)) and (not shifts or float(words[idx]["start"]) - shifts[-1]["at_sec"] >= 3.2):
                at_t = round(float(words[idx]["start"]), 2)
                is_late = at_t >= duration * 0.65
                shifts.append({
                    "at_sec": at_t,
                    "from_phase": "setup" if not shifts else "development",
                    "to_phase": "payoff" if is_late else "turn",
                    "meaning": f"Narrative pivot at '{tok}'",
                    "transition_style": "crossfade" if is_personal else ("cut" if is_late else "crossfade"),
                })
                if len(shifts) >= 2:
                    break

    # 5. Strongest moment (numeric highlight, protected climax, or closing takeaway)
    strongest: Dict[str, Any] = {
        "start": round(float(closing_words[0]["start"]), 2) if closing_words else 0.0,
        "end": round(duration, 2),
        "quote": ending_payoff[:120],
        "why": "Closing payoff crystallizing the core takeaway",
    }
    if re.search(r"\b\d+\s*(?:mg|%|x)\b", full_text, re.I):
        for w in words:
            if re.match(r"^\d+", str(w.get("word") or "")):
                t_num = float(w["start"])
                strongest = {
                    "start": round(max(0.0, t_num - 0.6), 2),
                    "end": round(min(duration, t_num + 1.8), 2),
                    "quote": "Concrete quantified claim",
                    "why": "Specific numeric proof anchors viewer recall",
                }
                break
    elif is_personal and protected:
        last_prot = protected[-1]
        strongest = {
            "start": last_prot["start"],
            "end": last_prot["end"],
            "quote": ending_payoff[:120],
            "why": f"Authentic human payoff ({last_prot['reason']})",
        }

    # 6. Dynamic intensity curve across the story
    if is_personal and approved_asset_count == 0:
        curve = (
            {"start": 0.0, "end": round(duration * 0.35, 2), "level": "steady", "rationale": "Warm conversational intro"},
            {"start": round(duration * 0.35, 2), "end": round(duration * 0.75, 2), "level": "rising", "rationale": "Build toward punchline/prediction"},
            {"start": round(duration * 0.75, 2), "end": round(duration, 2), "level": "quiet", "rationale": "Let authentic smile/reaction land naturally"},
        )
        feeling = "warm amusement and genuine admiration"
    elif content_type == "product_showcase":
        curve = (
            {"start": 0.0, "end": round(duration * 0.35, 2), "level": "steady", "rationale": "Introduce physical product clearly"},
            {"start": round(duration * 0.35, 2), "end": round(duration * 0.78, 2), "level": "peak", "rationale": "Deliver crisp spec & energy proof"},
            {"start": round(duration * 0.78, 2), "end": round(duration, 2), "level": "rising", "rationale": "Punchy enthusiastic send-off"},
        )
        feeling = "crisp curiosity and energized confidence"
    else:
        curve = (
            {"start": 0.0, "end": round(duration * 0.25, 2), "level": "rising", "rationale": "Establish hook tension"},
            {"start": round(duration * 0.25, 2), "end": round(duration * 0.72, 2), "level": "peak", "rationale": "Clarify core mechanism with visual emphasis"},
            {"start": round(duration * 0.72, 2), "end": round(duration, 2), "level": "reflective", "rationale": "Pace shift into memorable closing truth"},
        )
        feeling = "sharp clarity and practical conviction"

    # 7. Adaptive speaker presence target + relevance-selected editorial principles
    target_sp = compute_adaptive_speaker_target(
        content_type=content_type,
        visual_density=visual_density,
        protected_moments=protected,
        duration=duration,
        approved_asset_count=approved_asset_count,
        is_personal_claim_only=is_personal,
    )
    principles = select_relevant_principles(
        content_type=content_type,
        duration=duration,
        approved_asset_count=approved_asset_count,
        has_protected_human_or_product=bool(protected),
        has_opening_ending_loop=has_loop,
        has_abstract_metaphor=visual_metaphor is not None,
        visual_density=visual_density,
        max_principles=3,
    )

    core_msg = ending_payoff if (len(ending_payoff) >= 24 and not is_personal) else full_text[:150]
    plan = StoryPlan(
        core_message=core_msg,
        desired_viewer_feeling=feeling,
        strongest_moment=strongest,
        attention_shifts=tuple(shifts),
        visual_metaphor=visual_metaphor,
        protected_moments=tuple(protected),
        opening_ending_relationship=opening_ending,
        intensity_curve=curve,
        target_speaker_presence=target_sp,
        editorial_principles_selected=tuple(p.id for p in principles),
    )
    return (plan, principles)


__all__ = [
    "STORY_PLAN_VERSION",
    "StoryPlan",
    "VALID_INTENSITIES",
    "VALID_TRANSITIONS",
    "build_offline_story_plan",
    "build_story_transcript_context",
    "compute_adaptive_speaker_target",
]
