"""Lightweight shared editorial principles for the Unified Creative Director (Upgrade #4).

Extracted from high-craft cinematic creator recaps and minimal talking-head edits into
reusable, relevance-selected guidance:
  - purpose
  - when_to_use / when_to_avoid
  - required_assets
  - execution (mapped directly onto our existing 6 shared primitives + meaning-driven transitions)

No new TH4 template, no copying any specific Reel, no bulky database or model training.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence


@dataclass(frozen=True)
class EditorialPrinciple:
    id: str
    name: str
    purpose: str
    when_to_use: str
    when_to_avoid: str
    required_assets: str
    execution: str
    tags: tuple[str, ...] = ()

    def to_compact_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "purpose": self.purpose,
            "when_to_use": self.when_to_use,
            "when_to_avoid": self.when_to_avoid,
            "required_assets": self.required_assets,
            "execution": self.execution,
        }


EDITORIAL_PRINCIPLES: tuple[EditorialPrinciple, ...] = (
    EditorialPrinciple(
        id="archive_scale_montage",
        name="Show scale through creator archive imagery",
        purpose="Prove a personal claim, milestone, or journey visually using authentic creator evidence instead of just talking about it.",
        when_to_use="When the speaker describes a real personal milestone, project scale, or multi-step journey AND approved creator archive assets exist.",
        when_to_avoid="Never fabricate personal milestones, named people, or private work using generic stock photos when no creator archive exists.",
        required_assets="2+ approved creator photos/clips (`provider='creator_approved'`).",
        execution="Permit full-screen archive stretches (`full_bleed_broll` / `split_overlay`, `intensity='rising'`) with tight clean cuts (`transition_in='cut'`), even if speaker_camera drops below 50%.",
        tags=("archive", "personal_brand", "scale", "proof", "journey"),
    ),
    EditorialPrinciple(
        id="pace_shift_for_reflection",
        name="Shift pace for reflection or core truth",
        purpose="Create emotional weight by slowing motion and letting a key insight breathe before or after an energetic stretch.",
        when_to_use="At a major narrative shift (e.g., problem -> real truth, hustle -> insight, closing takeaway) on clips >= 12s.",
        when_to_avoid="Avoid on ultra-short (<10s) single-punch product demos or comedic one-liners where slowing down breaks momentum.",
        required_assets="None (uses speaker framing, typography, and pacing).",
        execution="Use `intensity='reflective'` or `'quiet'`, calm camera (`motion='none'` or subtle `pull_out`), `transition_in='dip_dark'` or `'dip_paper'` at the shift, and suppress loud transition SFX.",
        tags=("reflection", "educational", "personal_brand", "narrative_shift", "pacing"),
    ),
    EditorialPrinciple(
        id="opening_motif_callback",
        name="Repeat an opening motif for the closing payoff",
        purpose="Give the viewer a satisfying full-circle payoff by visually echoing the opening promise, question, or symbol at the end.",
        when_to_use="When the opening establishes an explicit tension, question, or visual symbol that the ending resolves or answers.",
        when_to_avoid="Avoid on casual anecdotes, linear product readouts, or clips with no thematic opening/ending loop.",
        required_assets="Shared palette surface, recurring graphic/asset, or matching typography motif from scene_1.",
        execution="Tag the closing payoff beat with `callback_of='<opening_scene_id>'`, echo the opening accent/surface or asset motif, and align the cut to the final breath before the payoff line.",
        tags=("callback", "payoff", "educational", "story_arc"),
    ),
    EditorialPrinciple(
        id="protect_human_and_product_proof",
        name="Protect human expression and live product demonstration",
        purpose="Preserve viewer trust and emotional connection by keeping real expressions, laughter, gestures, and physical product proof unobstructed.",
        when_to_use="Whenever semantic VLM observations or transcript identify a visible product demo, pointing gesture, genuine smile/laugh, or punchline reaction.",
        when_to_avoid="Do not over-protect static low-energy exposition where a visual explainer genuinely clarifies the idea.",
        required_assets="Original speaker footage with proper crop/fit (`fit_mode='fit_width'` for 3:4 product framing).",
        execution="Keep `speaker_camera` (or non-occluding `split_overlay`) across protected time windows; never cover a protected human or product moment with full-bleed B-roll.",
        tags=("product_showcase", "human", "gesture", "demo", "expression", "restraint"),
    ),
    EditorialPrinciple(
        id="metaphor_over_literal_stock",
        name="One strong visual metaphor over literal stock clutter",
        purpose="Make abstract concepts instantly tangible without turning the reel into noisy literal stock slideshow.",
        when_to_use="When the speaker explains an abstract concept (distribution, invisibility, compounding, burnout, focus) with no personal archive needed.",
        when_to_avoid="Never use stock metaphors for specific named real people or personal claims that require real evidence.",
        required_assets="1–2 commercial-safe licensed editorial photos or cutouts from Phase 2 Visual Director.",
        execution="Anchor 1 cohesive metaphor motif across the explanation (`editorial_cutout` or graded `full_bleed_broll`) while leaving breathing room on `speaker_camera`.",
        tags=("metaphor", "educational", "abstract", "editorial"),
    ),
    EditorialPrinciple(
        id="earned_visual_restraint",
        name="Choose restraint when the human delivery carries the beat",
        purpose="Avoid unnecessary visual gimmicks so natural comedic timing, warmth, or authenticity stays front and center.",
        when_to_use="On casual handheld moments, personal stories with warm laughter/smiles, or short clips where the speaker's delivery already holds attention.",
        when_to_avoid="Avoid when a dense technical/educational explanation genuinely benefits from a diagram or numeric callout.",
        required_assets="None.",
        execution="Keep speaker presence high (75–100%), use `intensity='quiet'`/`'steady'`, clean readable captions, at most 0–1 restrained typography/counter accent, and zero forced callbacks.",
        tags=("restraint", "personal_brand", "casual", "quiet"),
    ),
)

PRINCIPLES_BY_ID: Dict[str, EditorialPrinciple] = {p.id: p for p in EDITORIAL_PRINCIPLES}


def select_relevant_principles(
    *,
    content_type: str = "educational",
    duration: float = 15.0,
    approved_asset_count: int = 0,
    has_protected_human_or_product: bool = False,
    has_opening_ending_loop: bool = False,
    has_abstract_metaphor: bool = False,
    visual_density: str = "balanced",
    max_principles: int = 3,
) -> List[EditorialPrinciple]:
    """Select the 2–3 most relevant lightweight editorial principles for this specific recording."""
    scored: List[tuple[float, EditorialPrinciple]] = []
    ct = (content_type or "educational").strip().lower()

    for p in EDITORIAL_PRINCIPLES:
        score = 0.0
        if p.id == "archive_scale_montage":
            if approved_asset_count >= 2:
                score += 5.0
            else:
                continue  # Never suggest archive montage without real creator archive assets!
        elif p.id == "protect_human_and_product_proof":
            if has_protected_human_or_product or ct == "product_showcase":
                score += 4.5
            else:
                score += 1.0
        elif p.id == "opening_motif_callback":
            if has_opening_ending_loop and duration >= 12.0:
                score += 4.0
            else:
                continue
        elif p.id == "pace_shift_for_reflection":
            if duration >= 12.0 and ct in ("educational", "personal_brand"):
                score += 3.2
            else:
                score += 0.5
        elif p.id == "metaphor_over_literal_stock":
            if has_abstract_metaphor and ct == "educational":
                score += 3.8
            elif has_abstract_metaphor:
                score += 2.2
            else:
                score += 0.4
        elif p.id == "earned_visual_restraint":
            if visual_density == "restrained" or (ct == "personal_brand" and approved_asset_count == 0 and not has_abstract_metaphor):
                score += 4.2
            elif duration <= 12.0:
                score += 2.0
            else:
                score += 1.0

        scored.append((score, p))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [p for _, p in scored[: max(1, max_principles)]]


def format_principles_prompt_block(principles: Sequence[EditorialPrinciple]) -> str:
    if not principles:
        return ""
    lines = ["Relevant editorial principles (use selectively only where justified):"]
    for p in principles:
        lines.append(
            f"- [{p.id}] {p.name}: {p.purpose} Use when: {p.when_to_use} "
            f"Avoid when: {p.when_to_avoid} Execute: {p.execution}"
        )
    return "\n".join(lines)


__all__ = [
    "EDITORIAL_PRINCIPLES",
    "PRINCIPLES_BY_ID",
    "EditorialPrinciple",
    "format_principles_prompt_block",
    "select_relevant_principles",
]
