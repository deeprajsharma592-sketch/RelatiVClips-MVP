"""Copy contract for the title + thumbnail pair.

The title and the thumbnail must not say the same thing. The title explains
WHAT the clip is about; the thumbnail adds a STAKE, CONSEQUENCE, CONTRADICTION
or QUESTION that the title does not answer. Together they create the open loop
that makes someone click.

This module is deliberately dependency-free so it can be reused by the
selection prompt, the render pipeline, and tests.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_THUMB_WORDS = 4
MAX_THUMB_CHARS = 24
MIN_TITLE_WORDS = 5
MAX_TITLE_WORDS = 16

# Words that add no information in a thumbnail.
GENERIC_THUMB_WORDS = {
    "viral",
    "crazy",
    "shocking",
    "insane",
    "unbelievable",
    "must",
    "watch",
    "this",
    "that",
    "amazing",
    "epic",
}

# A thumbnail needs one of these to create an open loop. This is a floor, not a
# substitute for reading the transcript and checking the payoff.
CURIOSITY_MARKERS = {
    "why",
    "how",
    "what",
    "who",
    "when",
    "where",
    "until",
    "before",
    "after",
    "but",
    "then",
    "blew",
    "secret",
    "truth",
    "reaction",
    "said",
    "never",
    "no",
    "not",
    "worth",
    "cost",
    "changed",
    "found",
    "lost",
    "left",
    "quit",
    "stopped",
    "started",
    "parents",
    "family",
}

# When the title is already a question, a second question is allowed only when
# it is a follow-up on the same story. These markers signal "what happened
# next / what did it cost / was it right", not a new topic.
FOLLOWUP_MARKERS = {
    "worth",
    "regret",
    "payoff",
    "pay",
    "paid",
    "work",
    "worked",
    "happened",
    "next",
    "enough",
    "mistake",
    "cost",
    "lose",
    "lost",
    "gain",
    "won",
    "win",
    "survive",
    "survived",
    "end",
    "ended",
    "true",
    "real",
    "actually",
    "still",
}

STAKE_MARKERS = {
    "parents",
    "parent",
    "family",
    "mom",
    "mother",
    "dad",
    "father",
    "wife",
    "husband",
    "kids",
    "child",
    "children",
    "job",
    "career",
    "money",
    "business",
    "friends",
    "boss",
    "company",
}

ANAPHORS = {"it", "that", "this", "he", "she", "they", "him", "her", "them"}

STOPWORDS = {
    "a", "an", "the", "to", "of", "for", "and", "or", "but", "in", "on",
    "at", "by", "with", "from", "is", "are", "was", "were", "be", "been",
    "being", "he", "she", "it", "they", "his", "her", "their", "this",
    "that", "these", "those", "as", "his", "her", "him", "them", "i",
    "you", "we", "my", "your", "our", "who", "what", "why", "how",
}


@dataclass(frozen=True)
class CopyCheck:
    ok: bool
    issues: tuple[str, ...]

    def raise_if_invalid(self) -> None:
        if not self.ok:
            raise ValueError("; ".join(self.issues))


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text.lower())


def _content_words(text: str) -> set[str]:
    return {w for w in _words(text) if w not in STOPWORDS and len(w) > 1}


def validate_copy(title: str, thumbnail_text: str) -> CopyCheck:
    """Validate the pair. Returns every issue instead of raising."""
    issues: list[str] = []
    title = (title or "").strip()
    thumb = (thumbnail_text or "").strip()

    if not title:
        issues.append("title is empty")
    if not thumb:
        issues.append("thumbnail text is empty")
        return CopyCheck(False, tuple(issues))

    title_words = _words(title)
    thumb_words = _words(thumb)
    if not (MIN_TITLE_WORDS <= len(title_words) <= MAX_TITLE_WORDS):
        issues.append(f"title should be {MIN_TITLE_WORDS}-{MAX_TITLE_WORDS} words")
    if len(thumb_words) > MAX_THUMB_WORDS:
        issues.append(f"thumbnail text should be <= {MAX_THUMB_WORDS} words")
    if len(thumb) > MAX_THUMB_CHARS:
        issues.append(f"thumbnail text should be <= {MAX_THUMB_CHARS} characters")
    if thumb != thumb.upper():
        issues.append("thumbnail text should be uppercase")
    if any(ch in thumb for ch in "#@\n\r"):
        issues.append("thumbnail text should not contain hashtags or newlines")

    lower_thumb = thumb.lower()
    generic = sorted(w for w in GENERIC_THUMB_WORDS if re.search(rf"\b{re.escape(w)}\b", lower_thumb))
    if generic:
        issues.append(f"thumbnail text uses generic words: {', '.join(generic)}")

    shared = _content_words(title) & _content_words(thumb)
    if shared:
        issues.append(f"thumbnail repeats title words: {', '.join(sorted(shared))}")

    has_question = "?" in thumb
    has_marker = any(
        re.search(rf"\b{re.escape(marker)}\b", lower_thumb) for marker in CURIOSITY_MARKERS
    )
    if not (has_question or has_marker):
        issues.append("thumbnail text needs a question, stake, consequence or contradiction")

    # Two questions are allowed when the thumbnail is a follow-up on the same
    # story ("Why did he leave?" -> "Was it worth it?"). Two unrelated
    # questions are confusing and get rejected.
    if "?" in title and has_question:
        thumb_set = set(thumb_words)
        is_followup = bool(
            thumb_set & FOLLOWUP_MARKERS
            or thumb_set & STAKE_MARKERS
            or thumb_set & ANAPHORS
        )
        if not is_followup:
            issues.append(
                "two questions need a follow-up link; the cover question must "
                "evaluate or continue the title question"
            )

    return CopyCheck(not issues, tuple(issues))


def example_pairs() -> list[tuple[str, str]]:
    """Positive examples used in docs/tests. Not a generation source."""
    return [
        ("He Left Medicine to Become a Streamer", "WHY THROW IT AWAY?"),
        ("Why Did He Leave Medicine?", "WAS IT WORTH IT?"),
        ("The Harvard Student Who Quit Medicine for Twitch", "HIS PARENTS FOUND OUT"),
        ("She Built a Business From Her Dorm Room", "THEN IT BLEW UP"),
        ("The Poker Player Who Lost Everything", "ONE HAND CHANGED IT"),
    ]
