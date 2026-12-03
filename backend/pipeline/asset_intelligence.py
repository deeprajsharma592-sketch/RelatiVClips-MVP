"""Phase 9: Asset intelligence and B-roll placement planning.

This module provides deterministic B-roll / visual asset scoring and timeline
placement on top of :class:`~schemas.media_context.CreativeContextPacket`:

- :class:`AssetMetadata`: normalized descriptor for a candidate B-roll video,
  image, graphic, or screen recording.
- :class:`BrollPacingConfig`: configurable pacing constraints (minimum/maximum
  duration, inter-placement gap, coverage cap, relevance threshold).
- :class:`BrollPlacement`: concrete timeline placement with normalized spatial
  coordinates that avoid overlapping the primary subject.
- :func:`score_asset_relevance`: deterministic semantic + role + energy
  relevance scorer in ``[0.0, 1.0]``.
- :func:`plan_broll_placements`: selects and places non-overlapping B-roll
  segments across matching semantic beats while respecting subject framing and
  pacing rules.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Literal, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from schemas.media_context import (
    BeatRole,
    CreativeContextPacket,
    EnergyLevel,
    FramingBox,
    SafeTextZone,
    SemanticBeat,
    SubjectTrack,
)

BrollMode = Literal["cutaway", "pip", "split", "overlay"]

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "here",
        "him",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "she",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_ENERGY_ORDER: Dict[EnergyLevel, int] = {
    "low": 0,
    "medium": 1,
    "high": 2,
}

# Deterministic preference order when multiple non-overlapping zones tie.
_ZONE_PRIORITY: Tuple[SafeTextZone, ...] = ("top", "right", "left", "bottom")


class _AssetModel(BaseModel):
    """Strict base model for asset intelligence contracts."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class NormalizedBox(_AssetModel):
    """Normalized ``[0..1]`` frame rectangle ``(x, y, w, h)``."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_bounds(self) -> "NormalizedBox":
        if self.x + self.w > 1.0 + 1e-6:
            raise ValueError(f"NormalizedBox x+w ({self.x + self.w}) exceeds 1.0")
        if self.y + self.h > 1.0 + 1e-6:
            raise ValueError(f"NormalizedBox y+h ({self.y + self.h}) exceeds 1.0")
        return self


class AssetMetadata(_AssetModel):
    """Metadata describing a candidate B-roll asset."""

    asset_id: str = Field(min_length=1)
    kind: str = "video"
    src: Optional[str] = None
    title: str = ""
    description: str = ""
    tags: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    duration_s: Optional[float] = Field(default=None, ge=0.0)
    aspect_ratio: Optional[str] = None
    width: Optional[int] = Field(default=None, ge=1)
    height: Optional[int] = Field(default=None, ge=1)
    energy_level: Optional[EnergyLevel] = None
    preferred_roles: List[BeatRole] = Field(default_factory=list)
    mood: Optional[str] = None
    has_alpha: bool = False
    quality_score: float = Field(default=1.0, ge=0.0, le=1.0)


class BrollPacingConfig(_AssetModel):
    """Pacing and spatial constraints for :func:`plan_broll_placements`."""

    min_relevance: float = Field(default=0.25, ge=0.0, le=1.0)
    min_duration_s: float = Field(default=1.0, gt=0.0)
    max_duration_s: float = Field(default=3.5, gt=0.0)
    min_gap_s: float = Field(default=1.5, ge=0.0)
    max_coverage_ratio: float = Field(default=0.45, gt=0.0, le=1.0)
    max_placements: int = Field(default=8, ge=1)
    allow_asset_reuse: bool = False
    subject_margin: float = Field(default=0.02, ge=0.0, le=0.2)
    min_box_width: float = Field(default=0.18, gt=0.0, le=1.0)
    min_box_height: float = Field(default=0.14, gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_durations(self) -> "BrollPacingConfig":
        if self.max_duration_s < self.min_duration_s:
            raise ValueError(
                f"max_duration_s ({self.max_duration_s}) must be >= min_duration_s ({self.min_duration_s})"
            )
        return self


class BrollPlacement(_AssetModel):
    """A planned B-roll placement bound to a semantic beat and safe spatial box."""

    placement_id: str = Field(min_length=1)
    asset_id: str = Field(min_length=1)
    src: Optional[str] = None
    beat_id: str = Field(min_length=1)
    beat_role: BeatRole = "info"
    t0: float = Field(ge=0.0)
    t1: float = Field(gt=0.0)
    duration_s: float = Field(gt=0.0)
    relevance_score: float = Field(ge=0.0, le=1.0)
    mode: BrollMode = "pip"
    zone: SafeTextZone = "top"
    box: NormalizedBox
    matched_terms: List[str] = Field(default_factory=list)
    reason: str = ""

    @model_validator(mode="after")
    def _check_time_order(self) -> "BrollPlacement":
        if self.t1 <= self.t0:
            raise ValueError(f"BrollPlacement {self.placement_id}: t1 ({self.t1}) must be > t0 ({self.t0})")
        return self


# --------------------------------------------------------------------------- #
# Tokenization & relevance scoring
# --------------------------------------------------------------------------- #


def _tokenize(text: str) -> List[str]:
    if not text:
        return []
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if tok not in _STOPWORDS and len(tok) >= 2]


def _tokenize_many(items: Iterable[str]) -> List[str]:
    tokens: List[str] = []
    for item in items:
        tokens.extend(_tokenize(item))
    return tokens


def _terms_match(a: str, b: str) -> bool:
    """Exact or close prefix/stem match for normalized tokens."""
    if a == b:
        return True
    if min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)):
        return min(len(a), len(b)) / max(len(a), len(b)) >= 0.72
    return False


def _match_tokens(asset: AssetMetadata, beat: SemanticBeat) -> Tuple[float, List[str]]:
    """Compute lexical/semantic overlap score in ``[0, 1]`` and matched terms."""
    beat_keyword_tokens = _tokenize_many(beat.keywords)
    beat_text_tokens = _tokenize(beat.text)
    beat_tokens: List[str] = list(dict.fromkeys(beat_keyword_tokens + beat_text_tokens))

    asset_tag_tokens = _tokenize_many([*asset.tags, *asset.keywords])
    asset_desc_tokens = _tokenize_many([asset.title, asset.description, asset.mood or ""])
    asset_tokens: List[str] = list(dict.fromkeys(asset_tag_tokens + asset_desc_tokens))

    if not beat_tokens or not asset_tokens:
        return 0.0, []

    matched: List[str] = []
    seen_matched: Set[str] = set()
    weighted_hits = 0.0

    beat_kw_set = set(beat_keyword_tokens)
    asset_tag_set = set(asset_tag_tokens)

    for b_tok in beat_tokens:
        best_hit_weight = 0.0
        for a_tok in asset_tokens:
            if _terms_match(a_tok, b_tok):
                # Higher weight when matching explicit tags/keywords vs prose.
                if b_tok in beat_kw_set and a_tok in asset_tag_set:
                    w = 1.0
                elif b_tok in beat_kw_set or a_tok in asset_tag_set:
                    w = 0.85
                else:
                    w = 0.7
                if w > best_hit_weight:
                    best_hit_weight = w
        if best_hit_weight > 0.0:
            weighted_hits += best_hit_weight
            if b_tok not in seen_matched:
                seen_matched.add(b_tok)
                matched.append(b_tok)

    if weighted_hits == 0.0:
        return 0.0, []

    # Normalize by a bounded denominator so short beats with 1-3 strong hits
    # still score high without requiring every word in a long sentence to match.
    denom = max(1.0, min(len(beat_tokens), 3) * 0.8)
    lexical_score = min(1.0, weighted_hits / denom)
    return lexical_score, matched


def _score_energy(asset_energy: Optional[EnergyLevel], beat_energy: EnergyLevel) -> float:
    if asset_energy is None:
        return 0.5
    diff = abs(_ENERGY_ORDER[asset_energy] - _ENERGY_ORDER[beat_energy])
    if diff == 0:
        return 1.0
    if diff == 1:
        return 0.5
    return 0.0


def _score_role(preferred_roles: Sequence[BeatRole], beat_role: BeatRole) -> float:
    if not preferred_roles:
        return 0.5
    return 1.0 if beat_role in preferred_roles else 0.0


def _score_asset_with_details(asset: AssetMetadata, beat: SemanticBeat) -> Tuple[float, List[str]]:
    lexical_score, matched = _match_tokens(asset, beat)
    role_score = _score_role(asset.preferred_roles, beat.role)
    energy_score = _score_energy(asset.energy_level, beat.energy_level)
    quality_score = asset.quality_score

    raw = (
        0.65 * lexical_score
        + 0.15 * role_score
        + 0.10 * energy_score
        + 0.10 * quality_score
    )

    # Gate: an asset with zero semantic/lexical overlap with the beat should not
    # clear typical relevance thresholds on metadata priors alone.
    if lexical_score == 0.0:
        raw = min(raw, 0.15)

    return round(max(0.0, min(1.0, raw)), 4), matched


def score_asset_relevance(asset: AssetMetadata, beat: SemanticBeat) -> float:
    """Deterministically score how well ``asset`` matches ``beat`` in ``[0.0, 1.0]``."""
    score, _ = _score_asset_with_details(asset, beat)
    return score


# --------------------------------------------------------------------------- #
# Subject-safe spatial placement
# --------------------------------------------------------------------------- #


def _find_primary_subject(packet: CreativeContextPacket) -> Optional[SubjectTrack]:
    if not packet.subjects:
        return None
    if packet.primary_subject_id is not None:
        for track in packet.subjects:
            if track.track_id == packet.primary_subject_id:
                return track
    for track in packet.subjects:
        if track.is_primary:
            return track
    return packet.subjects[0]


def _subject_active_in_span(track: SubjectTrack, t0: float, t1: float) -> bool:
    if track.t1 > track.t0:
        return track.t0 < t1 and track.t1 > t0
    return track.mean_box is not None or bool(track.boxes)


def _subject_union_box(track: SubjectTrack, t0: float, t1: float) -> Optional[Tuple[float, float, float, float]]:
    """Return ``(x, y, x2, y2)`` union of subject boxes active during ``[t0, t1)``."""
    in_span: List[FramingBox] = [b for b in track.boxes if t0 - 1e-6 <= b.t <= t1 + 1e-6]
    if not in_span and track.boxes:
        mid = 0.5 * (t0 + t1)
        nearest = min(track.boxes, key=lambda b: abs(b.t - mid))
        in_span = [nearest]

    if in_span:
        x1 = min(b.x for b in in_span)
        y1 = min(b.y for b in in_span)
        x2 = max(min(1.0, b.x + b.w) for b in in_span)
        y2 = max(min(1.0, b.y + b.h) for b in in_span)
        return (x1, y1, x2, y2)

    if track.mean_box is not None:
        mb = track.mean_box
        return (mb.x, mb.y, min(1.0, mb.x + mb.w), min(1.0, mb.y + mb.h))

    return None


def _boxes_overlap(a: NormalizedBox, b_rect: Tuple[float, float, float, float]) -> bool:
    bx1, by1, bx2, by2 = b_rect
    ax1, ay1, ax2, ay2 = a.x, a.y, a.x + a.w, a.y + a.h
    return (ax1 < bx2 - 1e-6) and (ax2 > bx1 + 1e-6) and (ay1 < by2 - 1e-6) and (ay2 > by1 + 1e-6)


def _candidate_boxes_for_subject(
    subject_rect: Tuple[float, float, float, float],
    cfg: BrollPacingConfig,
) -> List[Tuple[SafeTextZone, NormalizedBox]]:
    """Generate non-overlapping candidate boxes around ``subject_rect``."""
    sx1, sy1, sx2, sy2 = subject_rect
    m = cfg.subject_margin
    pad = 0.04

    candidates: List[Tuple[SafeTextZone, NormalizedBox]] = []

    # Top region (strictly above subject_rect - margin)
    top_limit = sy1 - m
    if top_limit - pad >= cfg.min_box_height:
        h = round(min(0.32, top_limit - pad), 4)
        w = round(min(0.84, 1.0 - 2 * pad), 4)
        x = round(0.5 - w * 0.5, 4)
        y = round(pad, 4)
        if w >= cfg.min_box_width and h >= cfg.min_box_height:
            candidates.append(("top", NormalizedBox(x=x, y=y, w=w, h=h)))

    # Bottom region (strictly below subject_rect + margin)
    bot_start = sy2 + m
    if (1.0 - pad) - bot_start >= cfg.min_box_height:
        h = round(min(0.32, (1.0 - pad) - bot_start), 4)
        w = round(min(0.84, 1.0 - 2 * pad), 4)
        x = round(0.5 - w * 0.5, 4)
        y = round((1.0 - pad) - h, 4)
        if w >= cfg.min_box_width and h >= cfg.min_box_height:
            candidates.append(("bottom", NormalizedBox(x=x, y=y, w=w, h=h)))

    # Left region (strictly left of subject_rect - margin)
    left_limit = sx1 - m
    if left_limit - pad >= cfg.min_box_width:
        w = round(min(0.36, left_limit - pad), 4)
        h = round(min(0.42, 1.0 - 2 * 0.12), 4)
        x = round(pad, 4)
        y = 0.12
        if w >= cfg.min_box_width and h >= cfg.min_box_height:
            candidates.append(("left", NormalizedBox(x=x, y=y, w=w, h=h)))

    # Right region (strictly right of subject_rect + margin)
    right_start = sx2 + m
    if (1.0 - pad) - right_start >= cfg.min_box_width:
        w = round(min(0.36, (1.0 - pad) - right_start), 4)
        h = round(min(0.42, 1.0 - 2 * 0.12), 4)
        x = round((1.0 - pad) - w, 4)
        y = 0.12
        if w >= cfg.min_box_width and h >= cfg.min_box_height:
            candidates.append(("right", NormalizedBox(x=x, y=y, w=w, h=h)))

    return [
        (zone, box)
        for zone, box in candidates
        if not _boxes_overlap(box, subject_rect)
    ]


def _default_box_for_zone(zone: SafeTextZone) -> NormalizedBox:
    if zone == "top":
        return NormalizedBox(x=0.08, y=0.04, w=0.84, h=0.28)
    if zone == "bottom":
        return NormalizedBox(x=0.08, y=0.68, w=0.84, h=0.28)
    if zone == "left":
        return NormalizedBox(x=0.04, y=0.14, w=0.34, h=0.40)
    if zone == "right":
        return NormalizedBox(x=0.62, y=0.14, w=0.34, h=0.40)
    return NormalizedBox(x=0.12, y=0.22, w=0.76, h=0.56)


def _choose_spatial_placement(
    primary_track: Optional[SubjectTrack],
    asset: AssetMetadata,
    t0: float,
    t1: float,
    cfg: BrollPacingConfig,
) -> Optional[Tuple[BrollMode, SafeTextZone, NormalizedBox, str]]:
    """Choose a subject-safe ``(mode, zone, box, reason)`` or ``None`` if blocked."""
    default_mode: BrollMode = "overlay" if (asset.has_alpha or asset.kind == "graphic") else "pip"

    if primary_track is None or not _subject_active_in_span(primary_track, t0, t1):
        return (
            "cutaway",
            "center",
            NormalizedBox(x=0.0, y=0.0, w=1.0, h=1.0),
            "No active primary subject in span; full-frame cutaway.",
        )

    subject_rect = _subject_union_box(primary_track, t0, t1)
    if subject_rect is None:
        zone = primary_track.safe_text_zone
        box = _default_box_for_zone(zone)
        return (
            default_mode,
            zone,
            box,
            f"Primary subject has no bounding box; placed in safe_text_zone '{zone}'.",
        )

    candidates = _candidate_boxes_for_subject(subject_rect, cfg)
    if not candidates:
        return None

    def _rank(item: Tuple[SafeTextZone, NormalizedBox]) -> Tuple[int, float, int]:
        zone, box = item
        # Prefer zones distinct from safe_text_zone so captions remain unobstructed.
        avoids_caption_zone = 1 if zone != primary_track.safe_text_zone else 0
        area = box.w * box.h
        tie = -_ZONE_PRIORITY.index(zone) if zone in _ZONE_PRIORITY else -99
        return (avoids_caption_zone, round(area, 4), tie)

    best_zone, best_box = max(candidates, key=_rank)
    return (
        default_mode,
        best_zone,
        best_box,
        f"Placed in '{best_zone}' zone avoiding primary subject track {primary_track.track_id} "
        f"(caption safe_text_zone='{primary_track.safe_text_zone}').",
    )


# --------------------------------------------------------------------------- #
# Pacing & planning
# --------------------------------------------------------------------------- #


def _span_respects_gap(
    t0: float,
    t1: float,
    selected: Sequence[Tuple[float, float]],
    min_gap_s: float,
) -> bool:
    for s0, s1 in selected:
        if not (t1 + min_gap_s <= s0 or s1 + min_gap_s <= t0):
            return False
    return True


def plan_broll_placements(
    packet: CreativeContextPacket,
    assets: List[AssetMetadata],
    config: Optional[BrollPacingConfig] = None,
) -> List[BrollPlacement]:
    """Plan subject-safe, paced B-roll placements for ``packet`` from ``assets``.

    Pacing rules enforced:
    - Relevance gate: ``score_asset_relevance(asset, beat) >= config.min_relevance``.
    - Duration bounds: placements are clamped to ``[min_duration_s, max_duration_s]``
      and bounded by both the beat span and ``asset.duration_s`` (if known).
    - Minimum gap: at least ``config.min_gap_s`` between any two placements.
    - Coverage cap: total B-roll duration <= ``config.max_coverage_ratio * clip_duration``.
    - Placement count cap: at most ``config.max_placements`` placements.
    - Asset uniqueness: each ``asset_id`` is used at most once unless
      ``config.allow_asset_reuse`` is ``True``.
    - Subject avoidance: placements never overlap the primary :class:`SubjectTrack`
      bounding boxes during ``[t0, t1)``.
    """
    cfg = config or BrollPacingConfig()
    clip_duration = packet.media.duration_s
    if clip_duration <= 0.0 or not packet.semantic_beats or not assets:
        return []

    primary_track = _find_primary_subject(packet)
    max_total_broll_s = clip_duration * cfg.max_coverage_ratio

    # Build all valid (beat, asset, relevance, matched, t0, t1, spatial) candidates.
    candidates: List[
        Tuple[
            float,  # relevance_score
            float,  # beat.score
            float,  # -beat.t0
            SemanticBeat,
            AssetMetadata,
            List[str],
            float,  # t0
            float,  # t1
            BrollMode,
            SafeTextZone,
            NormalizedBox,
            str,  # spatial_reason
        ]
    ] = []

    for beat in packet.semantic_beats:
        t0 = max(0.0, beat.t0)
        beat_end = min(clip_duration, beat.t1)
        beat_dur = beat_end - t0
        if beat_dur < cfg.min_duration_s:
            continue

        for asset in assets:
            if asset.duration_s is not None and asset.duration_s < cfg.min_duration_s:
                continue

            relevance, matched = _score_asset_with_details(asset, beat)
            if relevance < cfg.min_relevance:
                continue

            dur = min(beat_dur, cfg.max_duration_s)
            if asset.duration_s is not None:
                dur = min(dur, asset.duration_s)
            if dur < cfg.min_duration_s:
                continue

            t1 = round(t0 + dur, 4)
            t0_r = round(t0, 4)

            spatial = _choose_spatial_placement(primary_track, asset, t0_r, t1, cfg)
            if spatial is None:
                continue
            mode, zone, box, spatial_reason = spatial

            candidates.append(
                (
                    relevance,
                    beat.score,
                    -t0_r,
                    beat,
                    asset,
                    matched,
                    t0_r,
                    t1,
                    mode,
                    zone,
                    box,
                    spatial_reason,
                )
            )

    # Sort highest-relevance first, tie-broken by beat score and earlier timestamp.
    candidates.sort(key=lambda item: (item[0], item[1], item[2], item[4].asset_id), reverse=True)

    chosen_spans: List[Tuple[float, float]] = []
    used_beats: Set[str] = set()
    used_assets: Set[str] = set()
    total_broll_s = 0.0
    selected: List[BrollPlacement] = []

    for item in candidates:
        if len(selected) >= cfg.max_placements:
            break

        relevance, _, _, beat, asset, matched, t0, t1, mode, zone, box, spatial_reason = item
        if beat.beat_id in used_beats:
            continue
        if not cfg.allow_asset_reuse and asset.asset_id in used_assets:
            continue
        if not _span_respects_gap(t0, t1, chosen_spans, cfg.min_gap_s):
            continue

        dur = round(t1 - t0, 4)
        if total_broll_s + dur > max_total_broll_s + 1e-6:
            continue

        used_beats.add(beat.beat_id)
        used_assets.add(asset.asset_id)
        chosen_spans.append((t0, t1))
        total_broll_s += dur

        terms_str = ", ".join(matched) if matched else "metadata"
        selected.append(
            BrollPlacement(
                placement_id="pending",
                asset_id=asset.asset_id,
                src=asset.src,
                beat_id=beat.beat_id,
                beat_role=beat.role,
                t0=t0,
                t1=t1,
                duration_s=dur,
                relevance_score=relevance,
                mode=mode,
                zone=zone,
                box=box,
                matched_terms=matched,
                reason=f"Matched terms [{terms_str}] (score={relevance:.2f}). {spatial_reason}",
            )
        )

    # Sort chronologically and assign deterministic sequential IDs.
    selected.sort(key=lambda p: (p.t0, p.t1, p.asset_id))
    for idx, placement in enumerate(selected, start=1):
        placement.placement_id = f"broll_{idx:03d}"

    return selected


__all__ = [
    "AssetMetadata",
    "BrollMode",
    "BrollPacingConfig",
    "BrollPlacement",
    "NormalizedBox",
    "plan_broll_placements",
    "score_asset_relevance",
]
