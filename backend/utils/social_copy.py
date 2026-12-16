"""Publishing copy is independent of the hook and on-screen subtitles."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Optional

SOCIAL_FIELDS = (
    '"description": "<1-2 crisp, viewer-facing sentences (12-32 words) in the clip language written for YouTube Shorts/Reels/TikTok search & feed discovery. '
    'Name the primary recognizable people, guests, creator/channel, matchup (e.g. Pereira vs Pavlovich), or subject from TITLE/CHANNEL/transcript plus what happens. '
    'NEVER include internal review/critic notes (no words like transcript, payoff, candidate, loosely linked, context debt, or story arc). '
    'No hashtags inside description, no repetition of the title. Supply 3-5 entity-first searchable hashtags separately.>", '
    '"hashtags": ["<#PrimaryPersonOrMatchup>", "<#ChannelOrCreator>", "<#KeyGuestOrShow>", "<#SpecificNiche>", "<#SearchKeyword>"]'
)

GENERIC_TAGS = {"viral", "trending", "shorts", "reels", "fyp", "foryou"}

_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:okay|ok|alright|so|well|um+|uh+|yeah|yep|yes|no|look|listen|meanwhile|"
    r"basically|actually|literally|honestly|right|boys|guys|man|bro|"
    r"here\s+we\s+go|you\s+know|i\s+mean|let'?s\s+go)\b[\s,!.\-:;]*)+",
    re.IGNORECASE,
)

_TRAILING_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "has", "have", "he", "her", "hers", "him", "his", "in", "into", "is",
    "it", "its", "my", "of", "on", "or", "our", "out", "she", "so", "that",
    "the", "their", "them", "they", "this", "to", "was", "were", "with", "your",
}

_BANNED_TITLE_SUBSTRINGS = (
    "this moment hits", "this moment", "moment hits", "top moment",
    "watch this", "watch now", "must see", "must watch",
    "best moment", "best clip", "viral clip", "viral story", "you won't believe",
    "wait for it", "wait until", "stay tuned", "don't miss",
    "epic moment", "amazing moment", "incredible moment", "key moment", "key highlight",
)

_INTERNAL_REVIEW_RE = re.compile(
    r"\b(?:"
    r"noisy\s+transcript|poor\s+transcript|incomplete\s+transcript|from\s+the\s+transcript|"
    r"transcript\s+(?:is|shows|has|lacks|cuts|depends)|"
    r"loosely\s+linked|payoff\s+depends|weak\s+payoff|unresolved\s+payoff|missing\s+payoff|"
    r"context\s+debt|cold[\s-]+viewer|quality\s+floor|risk\s+penalty|"
    r"selected\s+candidate|rejected\s+candidate|candidate\s+window|trimmed\s+window|"
    r"weak\s+hook|abrupt\s+ending|missing\s+setup|setup\s+without|self[\s-]+contained\s+story|"
    r"story\s+arc|editorial\s+note"
    r")\b",
    re.IGNORECASE,
)

_CHANNEL_SUFFIX_RE = re.compile(
    r"\s+(?:vines|official|clips|tv|channel|shorts|live|gaming|entertainment|films|media|studios?)$",
    re.IGNORECASE,
)

_ENTITY_BOILERPLATE = {
    "official", "video", "full", "episode", "ep", "part", "new", "latest", "live",
    "reaction", "reacts", "reacting", "watch", "watching", "highlights", "highlight",
    "breakdown", "interview", "podcast", "clips", "clip", "shorts", "short", "show",
    "game", "ft", "feat", "with", "the", "and", "for", "from", "about", "how", "why",
    "what", "when", "who", "best", "top", "big", "crazy", "insane", "viral", "funny",
    "hindi", "english", "india", "indian", "officialvideo", "fullvideo",
}

_ANONYMOUS_SPEAKER_RE = re.compile(r"\b(?:guest|host|speaker|panelist|person|guy|man|woman)\b", re.IGNORECASE)

_ACRONYMS = {"AI", "API", "CEO", "CFO", "CTO", "FPS", "GPT", "IPL", "JRE", "KSI", "LLM", "MMA", "NBA", "NFL", "ROI", "SEO", "UFC", "UI", "UX", "VC", "WWE"}
_SMALL_TITLE_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "vs", "with"}
_STOPWORDS = {
    "about", "after", "again", "against", "almost", "already", "also", "always",
    "among", "another", "around", "because", "before", "being", "between", "both",
    "could", "doing", "during", "every", "first", "found", "from", "going", "gonna",
    "great", "having", "heard", "here", "herself", "himself", "into", "just", "know",
    "later", "like", "little", "look", "looks", "made", "make", "many", "maybe",
    "might", "more", "most", "much", "must", "never", "okay", "only", "other",
    "over", "people", "really", "right", "said", "same", "should", "since", "some",
    "something", "still", "such", "take", "tell", "than", "that", "their", "them",
    "then", "there", "these", "they", "thing", "things", "think", "this", "those",
    "though", "through", "time", "today", "under", "until", "very", "want", "watching",
    "water", "were", "what", "when", "where", "which", "while", "with", "without",
    "would", "yeah", "your", "youtube", "video", "clip",
}


def social_copy(item: dict) -> dict[str, str]:
    """Accept both structured tags and legacy strings, preserving Unicode and casing."""
    text = item.get("description")
    description = " ".join(text.split()) if isinstance(text, str) else ""
    # Keep a model-supplied tag footer out of the description field.
    description = re.sub(r"(?:^|\s)(?:#[^\s#]+\s*)+$", "", description).strip()
    if len(description) > 200:
        description = description[:199].rsplit(" ", 1)[0].rstrip(".,") + "…"
    raw = item.get("hashtags") or item.get("suggested_hashtags")
    if isinstance(raw, str):
        raw = re.split(r"[\s,]+", raw)
    tags = []
    seen = set(GENERIC_TAGS)
    for value in raw if isinstance(raw, (list, tuple)) else []:
        if not isinstance(value, str):
            continue
        token = unicodedata.normalize("NFC", value.strip().lstrip("#"))
        if not token or len(token) > 50 or token.casefold() in seen:
            continue
        if not all(c.isalnum() or c == "_" or unicodedata.category(c).startswith("M") for c in token):
            continue
        seen.add(token.casefold())
        tags.append("#" + token)
        if len(tags) == 5:
            break
    return {"description": description, "hashtags": " ".join(tags)}


def _to_headline_case(text: str, force_title_case: bool = False) -> str:
    """Normalize ALL-CAPS or all-lowercase titles into crisp Title Case while keeping mixed case."""
    words = text.split()
    if not words:
        return ""
    if not force_title_case:
        has_mixed_case = any(any(c.isupper() for c in w) and any(c.islower() for c in w) for w in words)
        if has_mixed_case and not words[0][0].islower():
            return " ".join(words)
    styled = []
    for idx, word in enumerate(words):
        stripped = word.strip(".,!?;:\"'()[]")
        upper = stripped.upper()
        if upper in _ACRONYMS:
            styled.append(word.replace(stripped, upper))
            continue
        low = stripped.lower()
        if idx > 0 and idx < len(words) - 1 and low in _SMALL_TITLE_WORDS:
            styled.append(low)
        elif "-" in word:
            styled.append("-".join(p[0].upper() + p[1:].lower() if p else p for p in word.split("-")))
        else:
            styled.append(word[0].upper() + word[1:].lower() if len(word) > 1 else word.upper())
    return " ".join(styled)


def _trim_at_word_limit(text: str, max_chars: int = 58, max_words: int = 8) -> str:
    """Trim text cleanly at word boundaries and drop dangling stopwords."""
    words = text.split()[:max_words]
    if not words:
        return ""
    kept: list[str] = []
    for w in words:
        candidate = " ".join([*kept, w])
        if len(candidate) > max_chars and kept:
            break
        kept.append(w)
    while len(kept) > 2 and kept[-1].rstrip(".,!?;:").lower() in _TRAILING_STOPWORDS:
        kept.pop()
    result = " ".join(kept).strip().rstrip(",;:-")
    if len(result) > max_chars:
        result = result[:max_chars].rsplit(" ", 1)[0].rstrip(",;:-")
    return result


def looks_like_raw_snippet(title: str) -> bool:
    """Detect raw truncated speech fragments or generic placeholder titles."""
    cleaned = (title or "").strip()
    if not cleaned:
        return True
    low = cleaned.lower()
    if low == "highlight" or any(p in low for p in _BANNED_TITLE_SUBSTRINGS):
        return True
    words = re.findall(r"[\w']+", cleaned)
    if len(words) < 2:
        return True
    if cleaned[0].islower():
        return True
    if _FILLER_PREFIX_RE.match(cleaned):
        return True
    if len(words) >= 3 and words[-1].lower() in _TRAILING_STOPWORDS:
        return True
    sentence_breaks = len(re.findall(r"[.!?]+", cleaned))
    if sentence_breaks >= 2 or (sentence_breaks == 1 and "." in cleaned[:-1]):
        return True
    return False


def _extract_clean_headline(candidate: str) -> str:
    """Derive a clean headline clause from a description, hook, reason, or transcript snippet."""
    text = re.sub(r"[*_`]+", "", candidate or "")
    text = re.sub(r"^\s*(?:#\d+\s*|\d+[.)]\s*)", "", text).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return ""
    clauses = [c.strip() for c in re.split(r"[.!?\n]+", text) if c.strip()]
    for clause in clauses:
        stripped = _FILLER_PREFIX_RE.sub("", clause).strip(" ,;:-")
        tokens = re.findall(r"[\w']+", stripped)
        meaningful = [t for t in tokens if t.lower() not in _TRAILING_STOPWORDS]
        if len(tokens) >= 3 and len(meaningful) >= 2:
            trimmed = _trim_at_word_limit(stripped, max_chars=58, max_words=8)
            if trimmed and len(re.findall(r"[\w']+", trimmed)) >= 2:
                return _to_headline_case(trimmed, force_title_case=True)
    stripped = _FILLER_PREFIX_RE.sub("", text).strip(" ,;:-")
    trimmed = _trim_at_word_limit(stripped, max_chars=58, max_words=8)
    if trimmed and len(re.findall(r"[\w']+", trimmed)) >= 2:
        return _to_headline_case(trimmed, force_title_case=True)
    return ""


def looks_like_internal_review(text: str) -> bool:
    """Return True when internal AI critic/evaluator phrasing leaked into public copy."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return bool(_INTERNAL_REVIEW_RE.search(cleaned))


def _clean_channel_entity(channel: str) -> str:
    raw = " ".join((channel or "").strip().split())
    if not raw or raw.startswith("http"):
        return ""
    stripped = _CHANNEL_SUFFIX_RE.sub("", raw).strip()
    # Keep stripped form when it still has a meaningful creator name (e.g. "ashish chanchlani vines" -> "Ashish Chanchlani")
    chosen = stripped if len(stripped.split()) >= 2 or (len(stripped) >= 4 and len(raw.split()) >= 2) else raw
    if chosen.islower() or chosen.isupper():
        chosen = _to_headline_case(chosen, force_title_case=True)
    return chosen


def _entity_to_hashtag(entity: str) -> str:
    parts = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", entity or ""))
    if not parts:
        return ""
    camel = "".join(
        p.upper() if p.upper() in _ACRONYMS else (p[0].upper() + p[1:].lower() if p.isupper() or p.islower() else p[0].upper() + p[1:])
        for p in parts
    )
    if len(camel) < 2 or len(camel) > 36 or camel.casefold() in GENERIC_TAGS:
        return ""
    return "#" + camel


# Require evidence stronger than capitalization. Many YouTube titles are entirely
# uppercase and many transcripts have sentence-initial words in title case.
_REACTION = re.compile(
    r"\b(?:react(?:s|ing)? to|reaction to|watch(?:es|ing)?|break(?:s|ing)? down|"
    r"talks? about|discuss(?:es)?|reviews?)\b", re.I,
)
_VERSUS = re.compile(r"\s+(?:vs?\.?|versus)\s+", re.I)
_GUEST = re.compile(r"\b(?:ft|feat|featuring|with|guests?)\b[.:\s]*", re.I)
_NAME_VERB = re.compile(
    r"\b(?:play(?:s|ing)?|says?|thinks?|calls?|predicts?|explain(?:s|ing)?|reveals?|"
    r"defends?|criticizes?|discusses|joins?|takes? on|faces?|beats?|asks?|tells?|"
    r"wins?|loses?|tries|meets?|exposes?|challenges?|reacts?|breaks? down)\b", re.I,
)
_NAME_STOP = _ENTITY_BOILERPLATE | _STOPWORDS | _TRAILING_STOPWORDS | {
    "us", "you", "me", "we", "i", "all", "can", "not", "will", "does", "did",
    "playing", "play", "plays", "vs", "fight", "preview", "prediction", "predictions",
    "analysis", "title", "shot", "round", "former", "fighter", "champion", "featuring",
    "guest", "guests", "host", "speaker", "react", "reactions", "highlights", "explained",
    "ufc", "mma", "imposter", "impostor", "final", "lock", "open", "challenge", "official", "trailer",
}
# These are spelling/word-boundary exceptions, not a list of who to tag.
_CANONICAL = {"sidemen": "Sidemen", "moresidemen": "Sidemen", "ksi": "KSI",
              "mrbeast": "MrBeast", "among us": "Among Us"}
_GAME = re.compile(r"\b(?:among us|minecraft|fortnite|roblox|gta [v5]|valorant)\b", re.I)


def _entity_in_text(entity: str, text: str) -> bool:
    """Match a whole phrase or its compact hashtag, never a substring of a name."""
    words = re.findall(r"\w+", entity.casefold())
    return bool(words and re.search(r"(?<!\w)" + r"[\W_]*".join(map(re.escape, words)) + r"(?!\w)", text.casefold()))


def _display_name(value: str) -> str:
    value = value.strip(" @.,!?:-")
    return _CANONICAL.get(value.casefold(), _to_headline_case(value))


def _name_edge(fragment: str, *, last: bool = False) -> str:
    """Read a short name adjacent to a strong cue such as 'vs' or 'featuring'."""
    parts = re.split(r"[|•–—,():!?\[\]]|\s+-\s+", fragment)
    words = parts[-1 if last else 0].strip().split()
    kept = []
    for word in (reversed(words) if last else words):
        word = re.sub(r"['’]s$", "", word.strip(" .@#\""), flags=re.I)
        if (len(word) < 2 or not word[0].isalpha() or word.casefold() in _NAME_STOP
                or _NAME_VERB.fullmatch(word) or not re.fullmatch(r"[\w'’-]+", word)):
            break
        if kept and word.islower() and not kept[-1].islower():
            break
        kept.append(word)
        if len(kept) == 3:
            break
    value = " ".join(reversed(kept) if last else kept)
    return _display_name(value) if 2 <= len(value) <= 42 else ""


def _unique_names(values) -> list[str]:
    seen = set()
    result = []
    for value in values:
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            result.append(value)
    return result


@dataclass
class _Source:
    subjects: list[str]
    creator: str
    guests: list[str]
    reactor: str = ""
    matchup: bool = False


def _source_context(meta: dict | None) -> _Source:
    meta = meta or {}
    title = str(meta.get("title") or "").strip()[:300]
    if title.startswith(("http://", "https://")):
        title = ""
    channel = _clean_channel_entity(str(meta.get("channel") or meta.get("author") or meta.get("uploader") or ""))
    creator = _display_name(channel) if channel and len(channel) <= 48 else ""
    if not creator and "|" in title:
        tail = _name_edge(title.rsplit("|", 1)[-1])
        if tail:
            creator = tail
    reaction = _REACTION.search(title)
    reactor = _name_edge(title[:reaction.start()], last=True) if reaction else ""
    subject = title[reaction.end():].strip() if reaction else title
    guests = []
    for group in _GUEST.split(title)[1:]:
        for part in re.split(r",|&|\s+and\s+", re.split(r"[|•–—]", group)[0], flags=re.I):
            guests.append(_name_edge(part))
    guests = _unique_names(guests)
    sides = _VERSUS.split(subject, maxsplit=1)
    if len(sides) == 2:
        left, right = _name_edge(sides[0], last=True), _name_edge(sides[1])
        if left and right:
            return _Source([left, right], creator, guests, reactor, matchup=True)

    subjects = []
    main = _GUEST.split(subject)[0]
    game = _GAME.search(main)
    verb = _NAME_VERB.search(main)
    if game:
        group = re.split(r"\bplay(?:s|ing)?\b", main[:game.start()], flags=re.I)[0]
        subjects.extend([_name_edge(group, last=True), _display_name(game.group())])
    elif verb:
        subjects.append(_name_edge(main[:verb.start()], last=True))
        if verb.group().lower().startswith("play"):
            subjects.append(_name_edge(main[verb.end():]))
    elif reaction:
        subjects.append(_name_edge(main))
    # Keep the presenter if a breakdown has no named subject ("Alex Pereira
    # breaks down the fight"). For a named subject, the presenter is secondary.
    if not any(subjects) and reactor:
        subjects.append(reactor)
        reactor = ""
    for token in re.findall(r"[\w]+", main):
        if token.casefold() in _CANONICAL:
            subjects.append(_display_name(token))
    if not any(subjects) and creator:
        subjects.append(creator)
    return _Source(_unique_names(subjects), creator, guests, reactor)


def extract_source_entities(video_meta: Optional[dict[str, Any]]) -> list[str]:
    """Source-level candidates for the director, not a guest list for every post."""
    source = _source_context(video_meta)
    matchup = " vs ".join(source.subjects) if source.matchup else ""
    return _unique_names([matchup, *source.subjects, source.reactor, source.creator, *source.guests])[:10]


@dataclass
class _ClipContext:
    subjects: list[str]
    attribution: list[str]
    excluded: list[str]
    matchup: bool

    @property
    def names(self) -> list[str]:
        return _unique_names(self.subjects + self.attribution)

    def covers(self, text: str, *, title: bool = False) -> bool:
        for name in (self.subjects if title else self.names):
            if _entity_in_text(name, text):
                continue
            if self.matchup and name in self.subjects and _entity_in_text(name.split()[-1], text):
                continue
            return False
        return True


def _clip_context(source: _Source, text: str) -> _ClipContext:
    """Prioritize this window's people. Never infer a roster from a channel."""
    # Allow unambiguous first or last names in the dialogue to expand to a
    # source-credited full name. Never expand a shared first name or surname.
    roster = _unique_names([*source.guests, *source.subjects, source.creator, source.reactor])
    def mentioned(name: str) -> bool:
        return _entity_in_text(name, text) or any(
            len(part) >= 4 and _entity_in_text(part, text)
            and sum(part.casefold() in n.casefold().split() for n in roster) == 1
            for part in name.split()
        )

    guests = [name for name in source.guests if mentioned(name)]
    excluded = [n for n in source.guests if n not in guests and n not in source.subjects]
    # Strong independent signals in the spoken window: named speakers, explicit
    # handles, and names next to speech/action verbs. Skip ordinary sentence starts.
    spoken = re.findall(r"(?<!\w)@([\w]{2,32})\b", text)
    for match in re.finditer(r"\b([A-Z][\w'’-]+(?: [A-Z][\w'’-]+)?):", text):
        spoken.append(match.group(1))
    for verb in _NAME_VERB.finditer(text):
        name = _name_edge(text[:verb.start()].split(".")[-1], last=True)
        if name and " " in name and _entity_in_text(name, text):
            original = text[verb.start() - len(name) - 1:verb.start()].strip()
            if all(w[:1].isupper() for w in original.split()) and original:
                spoken.append(name)
    for key in _CANONICAL:
        if _entity_in_text(key, text):
            spoken.append(_CANONICAL[key])
    people = _unique_names(guests + [n for n in spoken if n.casefold() not in _NAME_STOP])
    if source.matchup:
        return _ClipContext(source.subjects, [source.reactor] if source.reactor else [], excluded, True)
    # For a single explicitly billed guest, credit the source collaboration even
    # if the speaker never introduces themself. Multiple guests need local evidence.
    if len(source.guests) == 1 and not people and source.subjects == [source.creator]:
        people = source.guests
        excluded = []
    subjects = _unique_names([*people[:1], *source.subjects])
    attribution = _unique_names([*people[1:2], source.reactor])
    return _ClipContext(subjects, attribution, excluded, False)


def missing_source_context(clip: dict[str, Any], video_meta: Optional[dict[str, Any]]) -> bool:
    context = _clip_context(_source_context(video_meta), extract_clip_transcript_text(clip))
    title = str(clip.get("viral_title") or clip.get("title") or "")
    copy = social_copy(clip)
    return (not context.covers(title, title=True) or not context.covers(copy["description"])
            or not context.covers(copy["hashtags"]))


def clean_clip_title(
    raw_title: str = "",
    *,
    hook: str = "",
    description: str = "",
    reason: str = "",
    fallback: str = "",
) -> str:
    """Return a crisp, searchable clip title without truncated raw speech or generic placeholders."""
    candidate = re.sub(r"[*_`]+", "", (raw_title or "")).strip().strip('"\'')
    candidate = re.sub(r"^\s*(?:#\d+\s*)", "", candidate).strip()
    candidate = re.sub(r"\s+", " ", candidate)

    if candidate and not looks_like_raw_snippet(candidate) and not looks_like_internal_review(candidate):
        trimmed = candidate.rstrip(".,;:")
        if len(trimmed) > 76:
            trimmed = _trim_at_word_limit(trimmed, max_chars=76, max_words=11)
        if trimmed and not looks_like_raw_snippet(trimmed):
            return _to_headline_case(trimmed)

    for source in (description, reason, hook, fallback):
        if looks_like_internal_review(source):
            continue
        synthesized = _extract_clean_headline(source)
        if synthesized and not looks_like_raw_snippet(synthesized):
            return synthesized

    return "Key Takeaway"


def build_post_caption(description: str = "", caption: str = "", title: str = "") -> str:
    """Pick the cleanest non-title description for publishing / auto-upload."""
    desc = (description or "").strip()
    if desc:
        return desc
    cap = (caption or "").strip()
    if cap and cap.lower() != (title or "").strip().lower():
        return cap
    return (title or "").strip()


def merge_caption_and_hashtags(caption: str = "", hashtags: str = "") -> str:
    """Append hashtags to a post description without duplicating tags already in the body."""
    body = (caption or "").strip()
    raw_tags = (hashtags or "").strip()
    if not raw_tags:
        return body
    existing = {t.lower() for t in re.findall(r"#[^\s#]+", body)}
    extra = [t for t in re.findall(r"#[^\s#]+", raw_tags) if t.lower() not in existing]
    if not extra:
        return body
    tag_line = " ".join(extra)
    return f"{body}\n\n{tag_line}".strip() if body else tag_line


def extract_clip_transcript_text(clip: dict[str, Any]) -> str:
    """Use only dialogue within the clip. A generated title is not name evidence."""
    transcript = clip.get("transcript")
    if isinstance(transcript, dict):
        lines = []
        start, end = clip.get("start"), clip.get("end")
        for seg in transcript.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            text = str(seg.get("text") or "").strip()
            if start is not None and end is not None:
                if float(seg.get("end", end)) <= start or float(seg.get("start", start)) >= end:
                    continue
                words = [w for w in seg.get("words") or [] if isinstance(w, dict)]
                if words and all(w.get("start") is not None and w.get("end") is not None for w in words):
                    text = " ".join(str(w.get("word") or w.get("w") or "").strip() for w in words
                                    if float(w["end"]) > start and float(w["start"]) < end)
            if text:
                speaker = str(seg.get("speaker") or "").strip()
                if re.fullmatch(r"[A-Z][\w'’-]+(?: [A-Z][\w'’-]+)?", speaker) and not re.match(
                    r"^(?:speaker|host|guest|spk)[ _-]*\d*$", speaker, re.I
                ):
                    text = f"{speaker}: {text}"
                lines.append(text)
        return " ".join(lines)
    if isinstance(transcript, str) and transcript.strip():
        return transcript.strip()
    if clip.get("snapped_text"):
        return str(clip["snapped_text"]).strip()
    return " ".join(
        str(w.get("w") or w.get("word") or "").strip()
        for w in clip.get("caption_words") or []
        if isinstance(w, dict) and not w.get("deleted")
    ).strip()


def _needs_description(clip: dict[str, Any], duplicate_descriptions: set[str]) -> bool:
    desc = str(clip.get("description") or "").strip()
    title = str(clip.get("viral_title") or clip.get("title") or "").strip()
    if not desc or len(desc) < 12:
        return True
    if looks_like_internal_review(desc):
        return True
    if title and desc.casefold() == title.casefold():
        return True
    if desc.casefold() in duplicate_descriptions:
        return True
    return False


def _needs_hashtags(clip: dict[str, Any]) -> bool:
    cleaned = social_copy({"hashtags": clip.get("hashtags") or clip.get("suggested_hashtags")})
    return not bool(cleaned["hashtags"])


def _mentions_excluded(value: str, context: _ClipContext) -> bool:
    return any(_entity_in_text(n, value) for n in context.excluded)


def _name_prefix(context: _ClipContext, text: str, *, title: bool) -> str:
    """Supply only the missing context, keeping a matchup together as a unit."""
    names = context.subjects if title else context.names
    missing = [name for name in names if not _entity_in_text(name, text)]
    if context.matchup:
        versus = " vs ".join(context.subjects)
        if not context.covers(text, title=True):
            missing = [versus] + [n for n in missing if n not in context.subjects]
        else:
            missing = [n for n in missing if n not in context.subjects]
    return " · ".join(missing)


def _context_title(title: str, context: _ClipContext, spoken: str) -> str:
    if not context.subjects or context.covers(title, title=True):
        return title
    prefix = _name_prefix(context, title, title=True)
    if context.matchup:
        # Prefer the actual point to a vague reaction label. Use a verbatim
        # question or a short opinion rather than guessing which side they took.
        for sentence in re.split(r"(?<=[.!?])\s+", spoken):
            if (re.search(r"\b(?:I think|I don't think|deserves?|doesn't deserve|should|would|will win)\b|\?$", sentence, re.I)
                    and 3 <= len(sentence.split()) <= 12 and not looks_like_internal_review(sentence)):
                hook = sentence.strip().rstrip(".")
                if len(prefix) + len(hook) <= 74:
                    return f"{prefix}: {hook}"
    hook = "" if title == "Key Takeaway" else title
    return _trim_at_word_limit(f"{prefix}: {hook}".strip(), max_chars=76, max_words=16)


def _context_tags(context: _ClipContext, tags: str) -> str:
    if context.covers(tags) and not _mentions_excluded(tags, context):
        return tags
    needed = [_entity_to_hashtag(name) for name in context.names]
    if context.matchup:
        needed.append(_entity_to_hashtag(" vs ".join(context.subjects)))
    rest = [tag for tag in tags.split() if not _mentions_excluded(tag, context)]
    return social_copy({"hashtags": needed + rest})["hashtags"]


def _context_description(description: str, context: _ClipContext) -> str:
    cleaned = " ".join((description or "").split()).strip()
    if not cleaned:
        return ""
    if not context.names or context.covers(cleaned):
        return cleaned
    prefix = _name_prefix(context, cleaned, title=False)
    if not prefix:
        return cleaned
    combined = f"{prefix}: {cleaned}"
    if len(combined) > 200:
        combined = combined[:199].rsplit(" ", 1)[0].rstrip(".,;:-") + "…"
    return combined


def _heuristic_social_copy(
    clip: dict[str, Any],
    video_meta: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """Offline fallback. Do not mine names or keywords from neighboring clips."""
    text = extract_clip_transcript_text(clip)
    title = str(clip.get("viral_title") or clip.get("title") or "").strip()
    caption = str(clip.get("caption") or "").strip()
    niche = str(clip.get("niche") or (video_meta or {}).get("niche") or "").strip()
    context = _clip_context(_source_context(video_meta), text)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if len(s) >= 12 and not looks_like_internal_review(s)]
    description = " ".join(sentences[:2])
    if not description and caption and not caption.isupper() and not looks_like_internal_review(caption):
        description = caption
    if not description:
        description = title if title and not looks_like_internal_review(title) else "Highlight from the video"
    if description[-1] not in ".!?…":
        description += "."
    description = _context_description(description, context)

    tags = [t for t in social_copy(clip)["hashtags"].split() if not _mentions_excluded(t, context)]
    if niche and niche.lower() not in {"general", "story", "other", "none"}:
        tags.append(_entity_to_hashtag(niche))
    # Do not split full names back into duplicate first/last-name hashtags.
    used = {word.casefold() for name in context.names for word in name.split()}
    for word in re.findall(r"\b[A-Za-z][A-Za-z0-9]{3,18}\b", f"{title} {text}"):
        if word.casefold() in used | _NAME_STOP | GENERIC_TAGS:
            continue
        used.add(word.casefold())
        tags.append(_entity_to_hashtag(word))
        if len(tags) >= 5:
            break
    merged_tags = _context_tags(context, " ".join(t for t in tags if t))
    return social_copy({"description": description, "hashtags": merged_tags or "#Highlights"})


def _parse_batched_social_json(raw_text: str) -> dict[int, dict[str, Any]]:
    text = (raw_text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fence:
        text = fence.group(1).strip()
    obj_match = re.search(r"\{[\s\S]*\}", text)
    if obj_match:
        text = obj_match.group(0)
    data = json.loads(text)
    items = data.get("clips") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return {}
    by_index: dict[int, dict[str, Any]] = {}
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        idx_raw = item.get("index", i)
        try:
            idx = int(idx_raw)
        except (TypeError, ValueError):
            idx = i
        by_index[idx] = item
    return by_index


def ensure_clips_social_copy(
    clips: list[dict[str, Any]],
    *,
    video_meta: Optional[dict[str, Any]] = None,
    llm_callable: Optional[Callable[[str], str]] = None,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Ensure every clip has its own crisp description and relevant hashtags."""
    if not clips:
        return clips

    desc_counts: dict[str, int] = {}
    for clip in clips:
        d = str(clip.get("description") or "").strip().casefold()
        if d:
            desc_counts[d] = desc_counts.get(d, 0) + 1
    duplicate_descs = {d for d, count in desc_counts.items() if count > 1}

    source = _source_context(video_meta)
    clip_texts = {idx: extract_clip_transcript_text(clip) for idx, clip in enumerate(clips)}
    contexts = {idx: _clip_context(source, clip_texts[idx]) for idx, clip in enumerate(clips)}

    needs_context: set[int] = set()
    needs_llm_indices: list[int] = []
    for idx, clip in enumerate(clips):
        ctx = contexts[idx]
        cur_title = str(clip.get("viral_title") or clip.get("title") or "")
        copy = social_copy(clip)
        combined = f"{cur_title} {copy['description']} {copy['hashtags']}"
        has_excluded = _mentions_excluded(combined, ctx)
        missing_any_field = (
            not ctx.covers(cur_title, title=True)
            or not ctx.covers(copy["description"])
            or not ctx.covers(copy["hashtags"])
            or has_excluded
        )
        if missing_any_field:
            needs_context.add(idx)

        zero_subject_anywhere = bool(ctx.subjects) and not any(
            _entity_in_text(name, combined)
            or (ctx.matchup and _entity_in_text(name.split()[-1], combined))
            for name in ctx.subjects
        )
        if (
            force
            or has_excluded
            or zero_subject_anywhere
            or _needs_description(clip, duplicate_descs)
            or _needs_hashtags(clip)
            or looks_like_raw_snippet(cur_title)
            or looks_like_internal_review(cur_title)
        ):
            needs_llm_indices.append(idx)

    needs_indices = sorted(set(needs_llm_indices) | needs_context)
    if not needs_indices:
        return clips

    source_entities = extract_source_entities(video_meta)
    llm_items: dict[int, dict[str, Any]] = {}
    if llm_callable is not None and needs_llm_indices:
        clip_specs = []
        for idx in needs_llm_indices:
            clip = clips[idx]
            ctx = contexts[idx]
            spec: dict[str, Any] = {
                "index": idx,
                "title": str(clip.get("viral_title") or clip.get("title") or "")[:100],
                "transcript": clip_texts[idx][:700],
                "niche": str(clip.get("niche") or (video_meta or {}).get("niche") or "general"),
            }
            if ctx.subjects:
                spec["required_names"] = ctx.subjects
            if ctx.attribution:
                spec["attribution_names"] = ctx.attribution
            if ctx.excluded:
                spec["avoid_names"] = ctx.excluded
            if ctx.matchup:
                spec["is_matchup"] = True
            clip_specs.append(spec)
        video_title = str((video_meta or {}).get("title") or "").strip()[:160]
        channel_name = str((video_meta or {}).get("channel") or (video_meta or {}).get("author") or "").strip()[:100]
        video_desc = str((video_meta or {}).get("description") or "").strip()[:260]
        prompt = (
            "Write a scroll-stopping, search-optimized YouTube Shorts/Reels/TikTok title, viewer-facing description, and 3-5 entity-first hashtags for EACH clip below.\n"
            "Rules:\n"
            "- Return one entry per requested index. Every clip must get its OWN distinct title, description, and hashtags grounded in its transcript and source video.\n"
            "- Search & Reach FIRST: Every clip's viral_title MUST include its required_names (or both matchup sides), and its description + hashtags MUST include required_names AND attribution_names (famous figures, group/creator, game, or matchup).\n"
            "  - Reaction / fight / sports commentary clips (e.g., a former UFC fighter reacting to Pereira vs Pavlovich): Lead viral_title with the matchup/subject AND the speaker's strongest catchy opinion, criticism, praise, or prediction actually supported by the transcript (e.g., 'Pereira vs Pavlovich: Does Pereira Deserve a Title Shot?' or 'Pereira vs Pavlovich: Former UFC Fighter Calls Pereira a Monster'). Name the reactor/fighter in the description. Keep the stance faithful to what the clip actually says — never invent an opinion.\n"
            "  - Group / gaming / podcast / show clips (e.g., Sidemen Among Us, Ashish Chanchlani): Include the group/creator/game AND any famous figure speaking or featured in THIS clip in viral_title, description, and hashtags instead of 'Guest', 'Host', or 'Speaker'.\n"
            "  - NEVER credit anyone listed in avoid_names — they appear in another part of the video, not this clip.\n"
            "- viral_title: 5-10 word scroll-stopping, search-indexed Title Case headline (never raw cut-off transcript speech).\n"
            "- description: 1-2 crisp, catchy viewer-facing sentences (12-32 words) naming the people/creator/matchup and the strongest take or twist so it ranks in Shorts search and feed discovery. NEVER write internal editor/critic remarks (forbidden: 'noisy transcript', 'loosely linked', 'payoff depends', 'transcript', 'story arc', 'candidate', 'context debt'). No hashtags inside description.\n"
            "- hashtags: 3-5 high-reach search tags. Put the primary person/matchup/group/game tags FIRST (e.g. #Sidemen, #AmongUs, #KSI, #AlexPereira, #PereiraVsPavlovich), followed by specific niche tags (avoid generic #shorts #reels #viral #fyp).\n"
            "Return STRICT JSON only:\n"
            '{"clips":[{"index":0,"viral_title":"Primary Person or Matchup: Catchy Opinion or Hook","description":"Public viewer-facing summary naming the figures, matchup, or game and the key take.","hashtags":["#PrimaryPersonOrMatchup","#ChannelOrCreator","#GameOrShow","#SearchTerm"]}]}\n'
            f"CHANNEL: {channel_name or '(unknown)'}\n"
            f"VIDEO_TITLE: {video_title}\n"
            + (f"KEY_ENTITIES: {', '.join(source_entities)}\n" if source_entities else "")
            + (f"VIDEO_DESCRIPTION: {video_desc}\n" if video_desc else "")
            + f"CLIPS: {json.dumps(clip_specs, ensure_ascii=False)}"
        )
        try:
            raw = llm_callable(prompt)
            llm_items = _parse_batched_social_json(raw)
        except Exception:
            llm_items = {}

    for idx in needs_indices:
        clip = clips[idx]
        ctx = contexts[idx]
        spoken = clip_texts[idx]
        candidate = llm_items.get(idx)
        replace_for_context = idx in needs_context
        cur_desc = str(clip.get("description") or "").strip()
        cur_tags = social_copy({"hashtags": clip.get("hashtags")}).get("hashtags", "")
        existing_desc = (
            ""
            if force or _needs_description(clip, duplicate_descs) or not ctx.covers(cur_desc) or _mentions_excluded(cur_desc, ctx)
            else cur_desc
        )
        existing_tags = (
            ""
            if force or _needs_hashtags(clip) or not ctx.covers(cur_tags) or _mentions_excluded(cur_tags, ctx)
            else cur_tags
        )

        if candidate:
            parsed = social_copy(candidate)
            cand_desc = parsed["description"]
            if (
                not existing_desc
                and cand_desc
                and not looks_like_internal_review(cand_desc)
                and not _mentions_excluded(cand_desc, ctx)
            ):
                clip["description"] = _context_description(cand_desc, ctx)
            elif existing_desc:
                clip["description"] = existing_desc
            if not existing_tags and parsed["hashtags"]:
                clip["hashtags"] = _context_tags(ctx, parsed["hashtags"])
            elif existing_tags:
                clip["hashtags"] = existing_tags
            new_title = str(candidate.get("viral_title") or "").strip()[:100]
            cur_title = str(clip.get("viral_title") or clip.get("title") or "").strip()
            if (
                new_title
                and not looks_like_raw_snippet(new_title)
                and not looks_like_internal_review(new_title)
                and not _mentions_excluded(new_title, ctx)
                and (
                    force
                    or replace_for_context
                    or looks_like_raw_snippet(cur_title)
                    or looks_like_internal_review(cur_title)
                    or len(cur_title) == 40
                    or not ctx.covers(cur_title, title=True)
                )
            ):
                clip["viral_title"] = clean_clip_title(new_title)
                if "title" in clip:
                    clip["title"] = clip["viral_title"]

        # Deterministic safety net so no clip ever remains blank, critic-leaked, mis-credited, or missing required names
        cur_desc_now = str(clip.get("description") or "").strip()
        cur_tags_now = str(clip.get("hashtags") or "").strip()
        needs_desc_now = (
            _needs_description(clip, set())
            or not ctx.covers(cur_desc_now)
            or _mentions_excluded(cur_desc_now, ctx)
        )
        needs_tags_now = (
            _needs_hashtags(clip)
            or not ctx.covers(cur_tags_now)
            or _mentions_excluded(cur_tags_now, ctx)
        )
        if needs_desc_now or needs_tags_now:
            fallback = _heuristic_social_copy(clip, video_meta=video_meta)
            if needs_desc_now:
                if cur_desc_now and not _needs_description(clip, set()) and not _mentions_excluded(cur_desc_now, ctx):
                    clip["description"] = _context_description(cur_desc_now, ctx)
                else:
                    clip["description"] = fallback["description"]
            if needs_tags_now:
                clip["hashtags"] = _context_tags(ctx, cur_tags_now or fallback["hashtags"])

        cur_title = str(clip.get("viral_title") or clip.get("title") or "").strip()
        if (
            looks_like_raw_snippet(cur_title)
            or looks_like_internal_review(cur_title)
            or len(cur_title) == 40
            or _mentions_excluded(cur_title, ctx)
        ):
            cur_title = clean_clip_title(
                "" if _mentions_excluded(cur_title, ctx) else cur_title,
                hook=str(clip.get("hook_text") or clip.get("caption") or ""),
                description=str(clip.get("description") or ""),
                reason=str(clip.get("reason") or ""),
                fallback=spoken,
            )
            clip["viral_title"] = cur_title
        if ctx.subjects and not ctx.covers(clip.get("viral_title") or "", title=True):
            clip["viral_title"] = _context_title(str(clip.get("viral_title") or ""), ctx, spoken)
        if "title" in clip:
            clip["title"] = clip["viral_title"]

    return clips
