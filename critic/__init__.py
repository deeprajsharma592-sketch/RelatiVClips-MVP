"""The critic: a decisive, executable review of one rendered clip.

Typical use:

    from critic import critique, run_critique_loop

    result = critique(mp4, edl, transcript, story_plan)
    if result.verdict != "approve":
        loop = run_critique_loop(mp4, edl, transcript, story_plan, max_rounds=2)

The schema is frozen in ``critic/schema.py``; the loop contract in
``critic/loop.py``; the model prompt in ``critic/prompts/v1/system.md``.
"""

from .critic import CritiqueResult, critique, prompt_version
from .loop import run_critique_loop
from .schema import (
    ACTIONS,
    APPROVE_THRESHOLD,
    DEFECT_KINDS,
    MAX_INSTRUCTIONS,
    SCORE_KEYS,
    SCORE_WEIGHTS,
    SEVERITIES,
    VERDICTS,
    Critique,
    Defect,
    Instruction,
    error_critique,
    normalize_critique,
    validate_critique,
    weighted_score,
)

__all__ = [
    "ACTIONS",
    "APPROVE_THRESHOLD",
    "Critique",
    "CritiqueResult",
    "DEFECT_KINDS",
    "Defect",
    "Instruction",
    "MAX_INSTRUCTIONS",
    "SCORE_KEYS",
    "SCORE_WEIGHTS",
    "SEVERITIES",
    "VERDICTS",
    "critique",
    "error_critique",
    "normalize_critique",
    "prompt_version",
    "run_critique_loop",
    "validate_critique",
    "weighted_score",
]
