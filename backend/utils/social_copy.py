"""Publishing copy is independent of the hook and on-screen subtitles."""
from __future__ import annotations

import json
import re
import unicodedata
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

_REACTION_VERB_PREFIX_RE = re.compile(
    r"^(?:.*?\b(?:reacts?\s+to|reacting\s+to|reaction\s+to|watches?|watching|breaks?\s+down|breaking\s+down|talks?\s+about|discusses?|reviews?)\s+)",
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

_ACRONYMS = {"AI", "API", "CEO", "CFO", "CTO", "FPS", "GPT", "IPL", "JRE", "LLM", "MMA", "NBA", "NFL", "ROI", "SEO", "UFC", "UI", "UX", "VC", "WWE"}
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
        description = description[:200].rsplit(" ", 1)[0].rstrip(".,") + "…"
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
    parts = re.findall(r"[A-Za-z0-9]+", unicodedata.normalize("NFC", entity or ""))
    if not parts:
        return ""
    camel = "".join(
        p.upper() if p.upper() in _ACRONYMS else (p[0].upper() + p[1:].lower() if p.isupper() or p.islower() else p[0].upper() + p[1:])
        for p in parts
    )
    if len(camel) < 2 or len(camel) > 36 or camel.casefold() in GENERIC_TAGS:
        return ""
    return "#" + camel


def extract_source_entities(video_meta: Optional[dict[str, Any]]) -> list[str]:
    """Extract recognizable matchups, creator/channel, and named figures from source video metadata."""
    if not isinstance(video_meta, dict):
        return []
    raw_title = str(video_meta.get("title") or "").strip()
    if raw_title.startswith(("http://", "https://")):
        raw_title = ""
    raw_channel = str(video_meta.get("channel") or video_meta.get("author") or video_meta.get("uploader") or "").strip()

    entities: list[str] = []
    seen: set[str] = set()

    def _add(value: str) -> None:
        cleaned = " ".join((value or "").strip(" |:-–—•[]()\"'").split())
        if not cleaned or len(cleaned) < 3 or len(cleaned) > 48:
            return
        tokens = re.findall(r"[A-Za-z0-9']+", cleaned)
        if not tokens or all(t.lower() in _ENTITY_BOILERPLATE or t.lower() in _STOPWORDS for t in tokens):
            return
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            entities.append(cleaned)

    # 1. Matchups ("Alex Pereira vs Sergei Pavlovich", "Pereira vs Pavlovich") get highest search priority
    if raw_title:
        title_for_matchup = _REACTION_VERB_PREFIX_RE.sub("", raw_title).strip()
        for m in re.finditer(
            r"\b([A-Za-z][A-Za-z'.-]*(?:\s+[A-Za-z][A-Za-z'.-]*){0,2})\s+(?:vs\.?|v\.?)\s+([A-Za-z][A-Za-z'.-]*(?:\s+[A-Za-z][A-Za-z'.-]*){0,2})\b",
            title_for_matchup,
            re.IGNORECASE,
        ):
            left = " ".join(
                w for w in m.group(1).split() if w.lower() not in _ENTITY_BOILERPLATE
            ).strip()
            right = " ".join(
                w for w in m.group(2).split() if w.lower() not in _ENTITY_BOILERPLATE
            ).strip()
            if left and right:
                left_c = _to_headline_case(left) if (left.islower() or left.isupper()) else left
                right_c = _to_headline_case(right) if (right.islower() or right.isupper()) else right
                _add(f"{left_c} vs {right_c}")
                _add(left_c)
                _add(right_c)

    # 2. Channel / creator name
    channel_entity = _clean_channel_entity(raw_channel)
    if channel_entity:
        _add(channel_entity)

    # 3. Guest / featured names from title segments (e.g. "ft. Samay Raina | Ashish Chanchlani")
    if raw_title:
        for seg in re.split(r"[|•–—\-\(\)\[\]:]+|\b(?:ft\.?|feat\.?|featuring|with)\b", raw_title, flags=re.IGNORECASE):
            seg = _REACTION_VERB_PREFIX_RE.sub("", seg).strip()
            if not seg:
                continue
            words = [w.strip(".,!?\"'") for w in seg.split()]
            # Collect contiguous capitalized name runs (2-3 words)
            run: list[str] = []
            for w in words:
                clean_w = re.sub(r"[^A-Za-z0-9'.-]", "", w)
                if (
                    clean_w
                    and len(clean_w) >= 2
                    and (clean_w[0].isupper() or clean_w.upper() in _ACRONYMS)
                    and clean_w.lower() not in _ENTITY_BOILERPLATE
                    and clean_w.lower() not in _STOPWORDS
                ):
                    run.append(clean_w)
                else:
                    if 2 <= len(run) <= 3:
                        candidate = " ".join(run)
                        _add(_to_headline_case(candidate) if candidate.isupper() else candidate)
                    run = []
            if 2 <= len(run) <= 3:
                candidate = " ".join(run)
                _add(_to_headline_case(candidate) if candidate.isupper() else candidate)

    return entities[:6]


def _entity_in_text(entity: str, text: str) -> bool:
    ent_low = (entity or "").casefold().strip()
    if not ent_low or not text:
        return False
    text_low = text.casefold()
    if ent_low in text_low:
        return True
    ent_compact = re.sub(r"[^a-z0-9]+", "", ent_low)
    text_compact = re.sub(r"[^a-z0-9]+", "", text_low)
    if len(ent_compact) >= 5 and ent_compact in text_compact:
        return True
    ent_tokens = [t for t in re.findall(r"[a-z0-9]+", ent_low) if len(t) >= 5 and t not in _ENTITY_BOILERPLATE]
    if ent_tokens and any(tok in text_low for tok in ent_tokens):
        return True
    return False


def missing_source_context(clip: dict[str, Any], video_meta: Optional[dict[str, Any]]) -> bool:
    """Return True when source metadata's primary entity/matchup/channel is absent from clip copy."""
    entities = extract_source_entities(video_meta)
    if not entities:
        return False
    primary = entities[0]
    combined = " ".join(
        str(clip.get(k) or "")
        for k in ("viral_title", "title", "description", "hashtags", "suggested_hashtags")
    )
    return not _entity_in_text(primary, combined)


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

    if candidate and not looks_like_raw_snippet(candidate):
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
    """Gather the cleanest available spoken text or summary for a clip."""
    snapped = str(clip.get("snapped_text") or "").strip()
    if snapped:
        return snapped[:1400]

    transcript = clip.get("transcript")
    if isinstance(transcript, dict):
        segs = transcript.get("segments") or []
        if isinstance(segs, list) and segs:
            joined = " ".join(str(s.get("text") or "").strip() for s in segs if isinstance(s, dict)).strip()
            if joined:
                return joined[:1400]

    words = clip.get("caption_words")
    if isinstance(words, list) and words:
        joined = " ".join(
            str(w.get("w") or w.get("word") or "").strip()
            for w in words
            if isinstance(w, dict) and not w.get("deleted")
        ).strip()
        if joined:
            return joined[:1400]

    bits = [
        str(clip.get("hook_text") or clip.get("hook_quote") or "").strip(),
        str(clip.get("payoff_text") or clip.get("payoff_quote") or "").strip(),
        str(clip.get("caption") or "").strip(),
        str(clip.get("reason") or "").strip(),
        str(clip.get("viral_title") or "").strip(),
    ]
    return " ".join(b for b in bits if b)[:1400]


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


def _heuristic_social_copy(
    clip: dict[str, Any],
    video_meta: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """Generate clean fallback description and topic tags from transcript/metadata when LLM is unavailable."""
    text = extract_clip_transcript_text(clip)
    title = str(clip.get("viral_title") or clip.get("title") or "").strip()
    caption = str(clip.get("caption") or "").strip()
    niche = str(clip.get("niche") or (video_meta or {}).get("niche") or "").strip()
    source_entities = extract_source_entities(video_meta)

    description = ""
    if (
        caption
        and len(caption) >= 16
        and caption.casefold() != title.casefold()
        and not caption.isupper()
        and not looks_like_internal_review(caption)
    ):
        description = caption
    elif text and not looks_like_internal_review(text):
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 14 and not looks_like_internal_review(s)]
        chosen = " ".join(sentences[:2]) if sentences else text
        chosen = " ".join(chosen.split())
        if len(chosen) > 190:
            chosen = chosen[:190].rsplit(" ", 1)[0].rstrip(",;:-") + "…"
        if chosen and chosen[-1] not in ".!?…":
            chosen += "."
        description = chosen
    elif title:
        description = f"Key moment covering {title.lower().rstrip('.')}."
    else:
        description = "Highlight moment from the video."

    if source_entities:
        anchor = source_entities[0]
        if anchor.casefold() not in description.casefold():
            prefix = f"{anchor}: "
            if len(prefix) + len(description) <= 200:
                description = prefix + description

    # Entity-first hashtags from source video title & channel so clips stay searchable
    tag_candidates: list[str] = []
    for ent in source_entities:
        tag = _entity_to_hashtag(ent)
        if tag:
            tag_candidates.append(tag)

    existing_tags = social_copy({"hashtags": clip.get("hashtags")}).get("hashtags", "")
    if existing_tags:
        tag_candidates.extend(existing_tags.split())

    if niche and niche.lower() not in {"general", "story", "other", "none"}:
        niche_tok = re.sub(r"[^A-Za-z0-9_]", "", niche.title())
        if niche_tok:
            tag_candidates.append("#" + niche_tok)

    source_for_keywords = f"{title} {text} {(video_meta or {}).get('title') or ''} {(video_meta or {}).get('channel') or ''}"
    freq: dict[str, int] = {}
    for raw_word in re.findall(r"[A-Za-z][A-Za-z0-9]{3,18}", source_for_keywords):
        low = raw_word.lower()
        if low in _STOPWORDS or low in GENERIC_TAGS:
            continue
        freq[raw_word] = freq.get(raw_word, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    for word, _ in ranked:
        tag_candidates.append("#" + word[0].upper() + word[1:])
        if len(tag_candidates) >= 10:
            break

    if not tag_candidates:
        tag_candidates = ["#Highlights", "#PodcastClips", "#StoryTime"]

    normalized = social_copy({"description": description, "hashtags": tag_candidates})
    if not normalized["hashtags"]:
        normalized["hashtags"] = "#Highlights #Clips #KeyMoment"
    return normalized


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

    needs_context = {
        idx for idx, clip in enumerate(clips) if missing_source_context(clip, video_meta)
    }
    needs_indices = [
        idx
        for idx, clip in enumerate(clips)
        if (
            force
            or idx in needs_context
            or _needs_description(clip, duplicate_descs)
            or _needs_hashtags(clip)
            or looks_like_raw_snippet(str(clip.get("viral_title") or clip.get("title") or ""))
        )
    ]
    if not needs_indices:
        return clips

    source_entities = extract_source_entities(video_meta)
    llm_items: dict[int, dict[str, Any]] = {}
    if llm_callable is not None:
        clip_specs = []
        for idx in needs_indices:
            clip = clips[idx]
            clip_specs.append({
                "index": idx,
                "title": str(clip.get("viral_title") or clip.get("title") or "")[:100],
                "transcript": extract_clip_transcript_text(clip)[:700],
                "niche": str(clip.get("niche") or (video_meta or {}).get("niche") or "general"),
            })
        video_title = str((video_meta or {}).get("title") or "").strip()[:160]
        channel_name = str((video_meta or {}).get("channel") or (video_meta or {}).get("author") or "").strip()[:100]
        video_desc = str((video_meta or {}).get("description") or "").strip()[:260]
        prompt = (
            "Write a scroll-stopping, search-optimized YouTube Shorts/Reels/TikTok title, viewer-facing description, and 3-5 entity-first hashtags for EACH clip below.\n"
            "Rules:\n"
            "- Return one entry per requested index. Every clip must get its OWN distinct description grounded in its transcript and source video.\n"
            "- Search & Reach FIRST: Identify the main recognizable people, guests, creator/channel, matchup (e.g. 'Pereira vs Pavlovich'), or show from VIDEO_TITLE, CHANNEL, KEY_ENTITIES, and transcript.\n"
            "  - If the video is a reaction/breakdown about a famous subject or matchup (e.g. Alex Pereira vs Pavlovich), put that main searchable subject/matchup right in viral_title, description, and hashtags — regardless of which channel uploaded the reaction.\n"
            "  - If the video is from or features a known creator/celebrity/guest (e.g. Ashish Chanchlani, Samay Raina, Joe Rogan), name them explicitly instead of saying 'Guest', 'Host', or 'Speaker'.\n"
            "- viral_title: 5-9 word scroll-stopping, search-indexed Title Case headline combining the primary recognizable name/matchup/subject with the hook (never raw cut-off transcript speech).\n"
            "- description: 1-2 crisp, natural viewer-facing sentences (12-32 words) naming the creator/people/subject and what happens so it ranks in Shorts search and feed discovery. NEVER write internal editor/critic remarks (forbidden: 'noisy transcript', 'loosely linked', 'payoff depends', 'transcript', 'story arc', 'candidate', 'context debt'). No hashtags inside description.\n"
            "- hashtags: 3-5 high-reach search tags. Put the primary person/matchup and creator/channel tags FIRST (e.g. #AshishChanchlani, #AlexPereira, #PereiraVsPavlovich), followed by specific niche/show tags (avoid generic #shorts #reels #viral #fyp).\n"
            "Return STRICT JSON only:\n"
            '{"clips":[{"index":0,"viral_title":"Primary Person or Matchup: Scroll-Stopping Hook","description":"Public viewer-facing summary naming the creator, guests, or matchup and what happens.","hashtags":["#PrimaryPersonOrMatchup","#ChannelOrCreator","#ShowOrNiche","#SearchTerm"]}]}\n'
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
        candidate = llm_items.get(idx)
        replace_for_context = idx in needs_context
        existing_desc = (
            ""
            if force or replace_for_context or _needs_description(clip, duplicate_descs)
            else str(clip.get("description") or "").strip()
        )
        existing_tags = (
            ""
            if force or replace_for_context or _needs_hashtags(clip)
            else social_copy({"hashtags": clip.get("hashtags")}).get("hashtags", "")
        )

        if candidate:
            parsed = social_copy(candidate)
            if not existing_desc and parsed["description"] and not looks_like_internal_review(parsed["description"]):
                clip["description"] = parsed["description"]
            elif existing_desc:
                clip["description"] = existing_desc
            if not existing_tags and parsed["hashtags"]:
                clip["hashtags"] = parsed["hashtags"]
            elif existing_tags:
                clip["hashtags"] = existing_tags
            new_title = str(candidate.get("viral_title") or "").strip()[:100]
            cur_title = str(clip.get("viral_title") or clip.get("title") or "").strip()
            if new_title and not looks_like_raw_snippet(new_title) and (
                force or replace_for_context or looks_like_raw_snippet(cur_title) or len(cur_title) == 40
            ):
                clip["viral_title"] = clean_clip_title(new_title)
                if "title" in clip:
                    clip["title"] = clip["viral_title"]

        # Deterministic safety net so no clip ever remains blank, critic-leaked, or missing entity tags
        needs_desc_now = _needs_description(clip, set())
        needs_tags_now = _needs_hashtags(clip) or (
            bool(source_entities)
            and not _entity_in_text(source_entities[0], str(clip.get("hashtags") or ""))
        )
        if needs_desc_now or needs_tags_now:
            fallback = _heuristic_social_copy(clip, video_meta=video_meta)
            if needs_desc_now:
                clip["description"] = fallback["description"]
            if needs_tags_now:
                clip["hashtags"] = fallback["hashtags"]

        cur_title = str(clip.get("viral_title") or clip.get("title") or "").strip()
        if looks_like_raw_snippet(cur_title) or len(cur_title) == 40:
            clip["viral_title"] = clean_clip_title(
                cur_title,
                hook=str(clip.get("hook_text") or clip.get("caption") or ""),
                description=str(clip.get("description") or ""),
                reason=str(clip.get("reason") or ""),
                fallback=extract_clip_transcript_text(clip),
            )
            if "title" in clip:
                clip["title"] = clip["viral_title"]

    return clips
