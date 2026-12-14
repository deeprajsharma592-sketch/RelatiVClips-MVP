"""Publishing copy is independent of the hook and on-screen subtitles."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable, Optional

SOCIAL_FIELDS = (
    '"description": "<1-2 crisp sentences (12-30 words) in the clip language summarizing the exact point, story, or takeaway using concrete searchable keywords, entities, and outcomes. '
    'No hype, no hashtags inside description, no repetition of the title. Supply 3-5 distinct, searchable topic hashtags separately.>", '
    '"hashtags": ["<#PrimaryTopic>", "<#SpecificNiche>", "<#KeyEntityOrConcept>", "<#SearchKeyword>", "<#AudienceOrProblem>"]'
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

_ACRONYMS = {"AI", "API", "CEO", "CFO", "CTO", "FPS", "GPT", "LLM", "NBA", "NFL", "ROI", "SEO", "UFC", "UI", "UX", "VC"}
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
        if len(trimmed) > 60:
            trimmed = _trim_at_word_limit(trimmed, max_chars=60, max_words=9)
        if trimmed and not looks_like_raw_snippet(trimmed):
            return _to_headline_case(trimmed)

    for source in (description, reason, hook, fallback):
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

    description = ""
    if caption and len(caption) >= 16 and caption.casefold() != title.casefold() and not caption.isupper():
        description = caption
    elif text:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 14]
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

    existing_tags = social_copy({"hashtags": clip.get("hashtags")}).get("hashtags", "")
    tag_candidates: list[str] = existing_tags.split() if existing_tags else []

    if niche and niche.lower() not in {"general", "story", "other", "none"}:
        niche_tok = re.sub(r"[^A-Za-z0-9_]", "", niche.title())
        if niche_tok:
            tag_candidates.append("#" + niche_tok)

    source_for_keywords = f"{title} {text} {(video_meta or {}).get('title') or ''}"
    freq: dict[str, int] = {}
    for raw_word in re.findall(r"[A-Za-z][A-Za-z0-9]{3,18}", source_for_keywords):
        low = raw_word.lower()
        if low in _STOPWORDS or low in GENERIC_TAGS:
            continue
        freq[raw_word] = freq.get(raw_word, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    for word, _ in ranked:
        tag_candidates.append("#" + word[0].upper() + word[1:])
        if len(tag_candidates) >= 8:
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

    needs_indices = [
        idx
        for idx, clip in enumerate(clips)
        if (
            force
            or _needs_description(clip, duplicate_descs)
            or _needs_hashtags(clip)
            or looks_like_raw_snippet(str(clip.get("viral_title") or clip.get("title") or ""))
        )
    ]
    if not needs_indices:
        return clips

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
        video_title = str((video_meta or {}).get("title") or "").strip()[:140]
        prompt = (
            "Write a crisp, searchable title, social description, and 3-5 topic-specific hashtags for EACH clip below.\n"
            "Rules:\n"
            "- Return one entry per requested index. Every clip must get its OWN distinct description grounded in its transcript.\n"
            "- viral_title: 4-7 word crisp, catchy, searchable Title Case headline naming the core topic, insight, or person (never raw cut-off transcript speech).\n"
            "- description: 1-2 crisp sentences (12-30 words), plain sentence case with searchable keywords, no hashtags inside description, no hype filler.\n"
            "- hashtags: 3-5 relevant searchable topic tags (avoid generic #shorts #reels #viral #fyp).\n"
            "Return STRICT JSON only:\n"
            '{"clips":[{"index":0,"viral_title":"Crisp Searchable Clip Headline","description":"One crisp takeaway sentence.","hashtags":["#TopicTag","#Subtopic","#KeyTerm"]}]}\n'
            f"VIDEO_TITLE: {video_title}\n"
            f"CLIPS: {json.dumps(clip_specs, ensure_ascii=False)}"
        )
        try:
            raw = llm_callable(prompt)
            llm_items = _parse_batched_social_json(raw)
        except Exception:
            llm_items = {}

    for idx in needs_indices:
        clip = clips[idx]
        candidate = llm_items.get(idx)
        existing_desc = "" if force or _needs_description(clip, duplicate_descs) else str(clip.get("description") or "").strip()
        existing_tags = "" if force or _needs_hashtags(clip) else social_copy({"hashtags": clip.get("hashtags")}).get("hashtags", "")

        if candidate:
            parsed = social_copy(candidate)
            if not existing_desc and parsed["description"]:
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
                looks_like_raw_snippet(cur_title) or len(cur_title) == 40
            ):
                clip["viral_title"] = clean_clip_title(new_title)

        # Deterministic safety net so no clip ever remains blank or stuck with a raw transcript fragment title
        if _needs_description(clip, set()) or _needs_hashtags(clip):
            fallback = _heuristic_social_copy(clip, video_meta=video_meta)
            if _needs_description(clip, set()):
                clip["description"] = fallback["description"]
            if _needs_hashtags(clip):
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
