"""Publishing copy is independent of the hook and on-screen subtitles."""
import re
import unicodedata

SOCIAL_FIELDS = (
    '"description": "<One crisp sentence in the clip language, at most 25 words. '
    'State the specific point or takeaway supported by this clip. No hype, hashtags, '
    'editorial notes, or repetition of the title. Supply 3-5 distinct, relevant tags separately.>", '
    '"hashtags": ["<specific #Topic>", "<#Subtopic>", "<#KeyTerm>"]'
)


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
    seen = {"viral", "trending", "shorts", "reels", "fyp", "foryou"}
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
