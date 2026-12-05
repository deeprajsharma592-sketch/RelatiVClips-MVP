"""Skill discovery, Markdown parsing, and context-driven skill selection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from director_skills.shared_design import shared_design_prompt_block

SKILLS_DIR = Path(__file__).resolve().parent / "skills"

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_HINT_ITEM_RE = re.compile(r"^`([^`]+)`\s*:\s*(.+)$")
_NUMERIC_TOKEN_RE = re.compile(r"\b\d+(?:\.\d+)?[%$kKmMbBxX]?\b")


class SkillNotFoundError(KeyError, FileNotFoundError):
    """Raised when a requested editing skill cannot be found."""


@dataclass(frozen=True)
class EditingSkill:
    """Structured representation of a loaded editing skill."""

    name: str
    title: str
    description: str
    tags: tuple[str, ...]
    priority: int
    default_weight: float
    prompt: str
    rules: tuple[str, ...]
    component_hints: tuple[str, ...]
    component_notes: dict[str, str] = field(default_factory=dict)
    source_path: Path | None = None

    def render_prompt_block(self, *, include_shared_design: bool = False) -> str:
        """Render this skill as a prompt section for the director LLM."""
        lines = [f"## Skill: {self.title} (`{self.name}`)", self.prompt]
        if self.rules:
            lines.append("\n### Rules")
            lines.extend(f"- {rule}" for rule in self.rules)
        if self.component_hints:
            lines.append("\n### Component Hints")
            for hint in self.component_hints:
                note = self.component_notes.get(hint)
                if note:
                    lines.append(f"- `{hint}`: {note}")
                else:
                    lines.append(f"- `{hint}`")
        if include_shared_design:
            lines.append("")
            lines.append(shared_design_prompt_block())
        return "\n".join(lines).strip()


@dataclass(frozen=True)
class SkillMatch:
    """Ranked skill candidate with relevance score and human-readable reasons."""

    skill: EditingSkill
    score: float
    reasons: tuple[str, ...]


def _resolve_skills_dir(skills_dir: Path | None) -> Path:
    return Path(skills_dir) if skills_dir is not None else SKILLS_DIR


def list_skills(skills_dir: Path | None = None) -> list[str]:
    """Return sorted names of all available editing skills."""
    root = _resolve_skills_dir(skills_dir)
    if not root.exists() or not root.is_dir():
        return []
    names = [
        path.stem
        for path in root.iterdir()
        if path.is_file()
        and path.suffix.lower() == ".md"
        and path.name.lower() != "readme.md"
        and not path.name.startswith("_")
    ]
    return sorted(names)


def _parse_inline_list(raw: str) -> tuple[str, ...]:
    text = raw.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    items = []
    for part in text.split(","):
        cleaned = part.strip().strip("'\"")
        if cleaned:
            items.append(cleaned)
    return tuple(items)


def _parse_frontmatter(raw_meta: str) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    for line in raw_meta.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            meta[key] = _parse_inline_list(val)
        elif key == "priority":
            meta[key] = int(val)
        elif key == "default_weight":
            meta[key] = float(val)
        else:
            meta[key] = val.strip("'\"")
    return meta


def _parse_sections(body: str) -> dict[str, str]:
    matches = list(_SECTION_RE.finditer(body))
    sections: dict[str, str] = {}
    for idx, match in enumerate(matches):
        heading = match.group(1).strip().lower()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        sections[heading] = body[start:end].strip()
    return sections


def _parse_bullets(section_text: str) -> tuple[str, ...]:
    bullets: list[str] = []
    for line in section_text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("- ", "* ")):
            item = stripped[2:].strip()
            if item:
                bullets.append(item)
    return tuple(bullets)


def _dedupe_preserve_order(items: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return tuple(out)


def load_skill(name: str, skills_dir: Path | None = None) -> EditingSkill:
    """Load and parse a named editing skill from ``skills_dir``."""
    raw_name = (name or "").strip()
    if raw_name.endswith(".md"):
        raw_name = raw_name[:-3]
    if not raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name:
        raise SkillNotFoundError(f"Invalid skill name: {name!r}")

    root = _resolve_skills_dir(skills_dir)
    path = root / f"{raw_name}.md"
    if not path.is_file():
        available = list_skills(root)
        raise SkillNotFoundError(
            f"Unknown editing skill {raw_name!r}; available skills: {available}"
        )

    content = path.read_text(encoding="utf-8")
    fm_match = _FRONTMATTER_RE.match(content)
    if fm_match:
        meta = _parse_frontmatter(fm_match.group(1))
        body = fm_match.group(2)
    else:
        meta = {}
        body = content

    sections = _parse_sections(body)
    prompt = sections.get("prompt", "").strip()
    rules = _parse_bullets(sections.get("rules", ""))
    if not prompt:
        raise ValueError(f"Skill {raw_name!r} at {path} is missing a '## Prompt' section.")
    if not rules:
        raise ValueError(f"Skill {raw_name!r} at {path} must define at least one rule.")

    hint_bullets = _parse_bullets(sections.get("component hints", ""))
    component_notes: dict[str, str] = {}
    parsed_hints: list[str] = []
    for bullet in hint_bullets:
        hint_match = _HINT_ITEM_RE.match(bullet)
        if hint_match:
            comp_name = hint_match.group(1).strip()
            component_notes[comp_name] = hint_match.group(2).strip()
            parsed_hints.append(comp_name)
        else:
            parsed_hints.append(bullet)

    fm_hints = meta.get("component_hints") or ()
    component_hints = _dedupe_preserve_order((*fm_hints, *parsed_hints))

    tags = tuple(str(t).strip().lower() for t in (meta.get("tags") or ()) if str(t).strip())
    return EditingSkill(
        name=str(meta.get("name") or raw_name),
        title=str(meta.get("title") or raw_name.replace("_", " ").title()),
        description=str(meta.get("description") or ""),
        tags=tags,
        priority=int(meta.get("priority", 10)),
        default_weight=float(meta.get("default_weight", 0.1)),
        prompt=prompt,
        rules=rules,
        component_hints=component_hints,
        component_notes=component_notes,
        source_path=path,
    )


def _packet_to_dict(packet: Any) -> dict[str, Any]:
    if packet is None:
        return {}
    if isinstance(packet, Mapping):
        return dict(packet)
    if hasattr(packet, "model_dump"):
        return dict(packet.model_dump())
    raise TypeError(
        f"packet must be a CreativeContextPacket, Mapping, or None; got {type(packet).__name__}"
    )


def _score_skill(skill: EditingSkill, ctx: Mapping[str, Any]) -> SkillMatch:
    score = float(skill.default_weight)
    reasons: list[str] = []

    summary_tags = {str(t).strip().lower() for t in (ctx.get("summary_tags") or []) if str(t).strip()}
    scenes = list(ctx.get("visual_scenes") or [])
    scene_tags = {
        str(t).strip().lower()
        for scene in scenes
        if isinstance(scene, Mapping)
        for t in (scene.get("tags") or [])
        if str(t).strip()
    }
    all_tags = summary_tags | scene_tags
    tag_overlap = sorted(set(skill.tags) & all_tags)
    if tag_overlap:
        score += 0.35 * len(tag_overlap)
        reasons.append(f"tag match: {', '.join(tag_overlap)}")
    if skill.name.lower() in all_tags:
        score += 0.50
        reasons.append("explicit skill-name tag")

    subjects = list(ctx.get("subjects") or [])
    primary_subject_id = ctx.get("primary_subject_id")
    has_primary_subject = primary_subject_id is not None or any(
        isinstance(s, Mapping) and s.get("is_primary") for s in subjects
    )
    max_subject_count = max(
        [int(s.get("subject_count", 0)) for s in scenes if isinstance(s, Mapping)] + [len(subjects)],
        default=0,
    )

    beats = [b for b in (ctx.get("semantic_beats") or []) if isinstance(b, Mapping)]
    beat_roles = {str(b.get("role", "")).lower() for b in beats}
    high_energy_beats = sum(1 for b in beats if str(b.get("energy_level", "")).lower() == "high")

    audio = ctx.get("audio") if isinstance(ctx.get("audio"), Mapping) else {}
    speech_ratio = float(audio.get("speech_ratio", 0.0) or 0.0)
    silences = [s for s in (audio.get("silences") or []) if isinstance(s, Mapping)]
    has_dramatic_pause = any(str(s.get("kind", "")).lower() == "dramatic_pause" for s in silences)

    hook_payoff = ctx.get("hook_payoff") if isinstance(ctx.get("hook_payoff"), Mapping) else {}
    has_valley_to_peak = bool(hook_payoff.get("has_valley_to_peak"))
    arc_score = float(hook_payoff.get("arc_score", 0.0) or 0.0)

    transcript_text = str(ctx.get("transcript_text") or "")
    word_count = int(ctx.get("word_count", 0) or 0)
    numeric_hits = len(_NUMERIC_TOKEN_RE.findall(transcript_text))

    if skill.name == "premium_typography":
        if speech_ratio >= 0.45 or word_count >= 15:
            score += 0.35
            reasons.append("speech-heavy clip suited for kinetic captions")
        if "hook" in beat_roles or "payoff" in beat_roles:
            score += 0.20
            reasons.append("has hook/payoff beat emphasis")
        if high_energy_beats > 0:
            score += 0.15
            reasons.append("contains high-energy beats")

    elif skill.name == "depth_typography":
        if has_primary_subject or max_subject_count >= 1:
            score += 0.35
            reasons.append("primary tracked subject available for matte sandwich")
        if has_valley_to_peak or arc_score >= 0.65:
            score += 0.30
            reasons.append("strong hook/valley-to-peak arc for hero reveal")
        if has_dramatic_pause or "reveal" in beat_roles:
            score += 0.25
            reasons.append("dramatic pause or reveal beat supports hero typography")

    elif skill.name == "editorial_explainer":
        editorial_roles = beat_roles & {"info", "setup", "escalation", "reveal"}
        if len(beats) >= 3 or len(editorial_roles) >= 2:
            score += 0.35
            reasons.append("multi-beat narrative structure fits editorial callouts")
        if numeric_hits >= 1:
            score += 0.25
            reasons.append("numeric/metric tokens in transcript")
        mean_motion = (
            sum(float(s.get("motion_intensity", 0.0) or 0.0) for s in scenes if isinstance(s, Mapping))
            / len(scenes)
            if scenes
            else 0.0
        )
        if scenes and mean_motion <= 0.45:
            score += 0.15
            reasons.append("measured visual motion suits clean editorial framing")

    elif skill.name == "podcast_educational":
        podcast_tags = {
            "podcast",
            "podcasts",
            "educational",
            "education",
            "interview",
            "banter",
            "host_guest",
            "insights",
        }
        if max_subject_count >= 2 or "multi_speaker" in all_tags:
            score += 0.35
            reasons.append("multi-speaker conversation suited for podcast framing")
        if speech_ratio >= 0.55 and (
            (all_tags & podcast_tags)
            or (numeric_hits >= 1 and (max_subject_count >= 2 or has_valley_to_peak))
        ):
            score += 0.35
            reasons.append("conversational or insight-driven speech suited for podcast/educational framing")

    if not reasons:
        reasons.append("default baseline weight")

    return SkillMatch(skill=skill, score=round(score, 4), reasons=tuple(reasons))


def rank_skills_for_context(
    packet: Any,
    *,
    skills_dir: Path | None = None,
) -> list[SkillMatch]:
    """Score and rank all skills in ``skills_dir`` for a ``CreativeContextPacket``."""
    ctx = _packet_to_dict(packet)
    matches = [
        _score_skill(load_skill(name, skills_dir=skills_dir), ctx)
        for name in list_skills(skills_dir=skills_dir)
    ]
    matches.sort(key=lambda m: (-m.score, -m.skill.priority, m.skill.name))
    return matches


def select_skills_for_context(
    packet: Any,
    *,
    max_skills: int = 2,
    min_score: float = 0.0,
    skills_dir: Path | None = None,
) -> list[EditingSkill]:
    """Select the top ``max_skills`` editing skills for a ``CreativeContextPacket``."""
    if max_skills <= 0:
        return []
    ranked = rank_skills_for_context(packet, skills_dir=skills_dir)
    if not ranked:
        return []
    filtered = [m for m in ranked if m.score >= min_score]
    if not filtered:
        filtered = [ranked[0]]
    return [m.skill for m in filtered[:max_skills]]


__all__ = [
    "EditingSkill",
    "SKILLS_DIR",
    "SkillMatch",
    "SkillNotFoundError",
    "list_skills",
    "load_skill",
    "rank_skills_for_context",
    "select_skills_for_context",
]
