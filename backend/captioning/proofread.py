"""Context-aware caption word proofreading with strict 1-to-1 timestamp preservation.

Fixes obvious ASR / auto-caption mishearings (misspelled fighter/creator names,
brands, niche terms, or garbled middle words) using the video's title, channel,
and surrounding words — right before subtitles are generated.

Safety guarantees:
- Never adds, removes, or reorders words (exact 1-to-1 timestamp lock).
- Never changes any word's ``start`` / ``end`` timestamps.
- Rejects noisy/hallucinated LLM responses (excessive rewrite ratio, invalid
  indices, multi-sentence injections) and fails open to the original words.
- Prefers free Groq (``GROQ_API_KEY``), then falls back to existing JarvisLabs
  or OpenRouter endpoints, with short timeouts so jobs never stall.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Callable, Optional

import httpx

log = logging.getLogger(__name__)

_FALSE_VALUES = {"0", "false", "no", "off"}
_MAX_WORDS_PER_CALL = 260
_MAX_REPLACEMENT_CHARS = 36
_MAX_REPLACEMENT_TOKENS = 2
_TRAILING_PUNCT_RE = re.compile(r"([.,!?;:]+)$")
_LEADING_PUNCT_RE = re.compile(r"^([\"'“‘(\[]+)")
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

# DeepSeek V3 (`deepseek-chat` / `deepseek-reasoner`) was retired on 2026-07-24.
# OpenRouter still serves the old slugs, so a stale env var can silently route
# proofreading to V3. V4.1 Flash is the only approved DeepSeek family here.
OPENROUTER_PROOFREAD_DEFAULT = "deepseek/deepseek-v4.1-flash-1017"
NATIVE_DEEPSEEK_PROOFREAD_DEFAULT = "deepseek-flash"
_RETIRED_DEEPSEEK_RE = re.compile(
    r"(?:^|/)(?:deepseek-chat|deepseek-reasoner|deepseek-r1|deepseek-v3)(?:$|[.\-:/])",
    re.IGNORECASE,
)


def is_retired_deepseek_model(model: str) -> bool:
    """True for V3-era DeepSeek IDs that must never be called again."""
    return bool(_RETIRED_DEEPSEEK_RE.search((model or "").strip()))


def resolve_proofread_model(raw: str, *, default: str, provider: str) -> str:
    """Return a current model ID, replacing empty/retired values with ``default``."""
    model = (raw or "").strip() or default
    if is_retired_deepseek_model(model):
        log.warning(
            "Ignoring retired DeepSeek model %r for %s proofreading; using %s",
            model,
            provider,
            default,
        )
        return default
    return model


def is_proofread_enabled() -> bool:
    raw = os.getenv("CAPTION_PROOFREAD_ENABLED", "1").strip().lower()
    return raw not in _FALSE_VALUES


def _word_key(item: dict[str, Any]) -> str:
    return "w" if "w" in item else "word"


def _extract_json_object(raw: str) -> Optional[dict[str, Any]]:
    text = (raw or "").strip()
    if not text:
        return None
    fenced = _JSON_FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _build_prompt(
    words: list[dict[str, Any]],
    *,
    title: str = "",
    channel: str = "",
    description: str = "",
    language: str = "",
) -> str:
    indexed = " ".join(
        f"{idx}:{str(item.get(_word_key(item)) or '').strip()}"
        for idx, item in enumerate(words)
    )
    context_lines = []
    if title:
        context_lines.append(f"VIDEO_TITLE: {title.strip()[:200]}")
    if channel:
        context_lines.append(f"CHANNEL: {channel.strip()[:120]}")
    if description:
        context_lines.append(f"CLIP_CONTEXT: {description.strip()[:240]}")
    if language:
        context_lines.append(f"LANGUAGE: {language.strip()[:24]}")
    context_block = "\n".join(context_lines) or "VIDEO_TITLE: (unknown)"

    return (
        "You are proofreading short-form video captions produced by speech-to-text.\n"
        "Use the context below to fix ONLY clear speech-to-text errors.\n\n"
        f"{context_block}\n\n"
        f"WORDS (index:word):\n{indexed}\n\n"
        "RULES:\n"
        "1. Return ONLY a valid JSON object mapping changed word indices (as strings) "
        "to their corrected word, e.g. {\"4\": \"Pereira\", \"9\": \"Pavlovich\"}.\n"
        "2. If all words are already accurate, return {}.\n"
        "3. Fix ONLY obvious transcription mistakes: misspelled proper nouns, names, "
        "brands, places, niche terms matching the video context, or clearly garbled words "
        "that make no sense given the surrounding words.\n"
        "4. NEVER rewrite phrasing, grammar, or casual speech/slang. NEVER change words "
        "that are already correct.\n"
        "5. Keep 1-to-1 alignment: each replacement must be 1 word (or at most a short "
        "2-word proper name token) with no explanations or markdown.\n"
        "JSON only:"
    )


def _call_openai_compatible(
    *,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    timeout_s: float,
    reasoning_effort: Optional[str] = None,
    extra_headers: Optional[dict[str, str]] = None,
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "Return strict JSON only. No prose or markdown.",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": 512,
    }
    if reasoning_effort and "deepseek" in model.lower():
        # V4.1 reasons by default; reasoning tokens count against max_tokens and
        # can leave the visible JSON empty. Proofreading is mechanical, so disable it.
        payload["reasoning_effort"] = reasoning_effort
    with httpx.Client(timeout=timeout_s) as client:
        resp = client.post(url, headers=headers, json=payload)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Empty choices")
    return str((choices[0].get("message") or {}).get("content") or "")


def _call_proofread_llm(prompt: str) -> Optional[str]:
    """Try free Groq first, then JarvisLabs, then OpenRouter. Fail open on errors."""
    providers: list[tuple[str, dict[str, Any]]] = []

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        providers.append((
            "groq",
            {
                "base_url": os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip(),
                "api_key": groq_key,
                "model": os.getenv("GROQ_PROOFREAD_MODEL", "llama-3.3-70b-versatile").strip(),
                "timeout_s": 10.0,
            },
        ))

    jarvis_key = os.getenv("JARVISLABS_API_KEY", "").strip()
    if jarvis_key:
        providers.append((
            "jarvislabs",
            {
                "base_url": os.getenv("JARVISLABS_BASE_URL", "https://models.jarvislabs.net/v1").strip(),
                "api_key": jarvis_key,
                "model": resolve_proofread_model(
                    os.getenv("JARVISLABS_MODEL", ""),
                    default="deepseek-v4.1-flash-1017",
                    provider="jarvislabs",
                ),
                "timeout_s": 20.0,
                "reasoning_effort": "none",
            },
        ))

    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if deepseek_key:
        providers.append((
            "deepseek",
            {
                "base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").strip(),
                "api_key": deepseek_key,
                "model": resolve_proofread_model(
                    os.getenv("DEEPSEEK_MODEL", ""),
                    default=NATIVE_DEEPSEEK_PROOFREAD_DEFAULT,
                    provider="deepseek",
                ),
                "timeout_s": 20.0,
                "reasoning_effort": "none",
            },
        ))

    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if openrouter_key:
        providers.append((
            "openrouter",
            {
                "base_url": os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip(),
                "api_key": openrouter_key,
                "model": resolve_proofread_model(
                    os.getenv("OPENROUTER_PROOFREAD_MODEL", "")
                    or os.getenv("OPENROUTER_MODEL", ""),
                    default=OPENROUTER_PROOFREAD_DEFAULT,
                    provider="openrouter",
                ),
                "timeout_s": 20.0,
                "reasoning_effort": "none",
                "extra_headers": {
                    "HTTP-Referer": "https://relativclips.com",
                    "X-Title": "RelatiV Caption Proofread",
                },
            },
        ))

    for name, cfg in providers:
        try:
            text = _call_openai_compatible(prompt=prompt, **cfg)
            if text.strip():
                return text
        except Exception as exc:
            log.info("Caption proofread provider %s failed: %s", name, exc)
    return None


def _apply_safe_patch(
    words: list[dict[str, Any]],
    patch: dict[str, Any],
) -> tuple[list[dict[str, Any]], int]:
    """Validate and apply an index -> word patch without altering timestamps or length."""
    valid_updates: dict[int, str] = {}
    n = len(words)
    for raw_idx, raw_val in patch.items():
        if not isinstance(raw_val, str):
            continue
        try:
            idx = int(str(raw_idx).strip())
        except (TypeError, ValueError):
            continue
        if not (0 <= idx < n):
            continue
        if "\n" in raw_val or "\r" in raw_val or "\t" in raw_val:
            continue
        cleaned = " ".join(raw_val.strip().split())
        if not cleaned or len(cleaned) > _MAX_REPLACEMENT_CHARS:
            continue
        if len(cleaned.split()) > _MAX_REPLACEMENT_TOKENS:
            continue

        orig = str(words[idx].get(_word_key(words[idx])) or "").strip()
        # Preserve original outer punctuation if the replacement omitted it.
        lead = _LEADING_PUNCT_RE.match(orig)
        if lead and not _LEADING_PUNCT_RE.match(cleaned):
            cleaned = lead.group(1) + cleaned
        trail = _TRAILING_PUNCT_RE.search(orig)
        if trail and not _TRAILING_PUNCT_RE.search(cleaned):
            cleaned = cleaned + trail.group(1)

        if cleaned != orig:
            valid_updates[idx] = cleaned

    # Guardrail: reject bulk rewrites (hallucinated rephrasing of >25% of clip).
    max_edits = max(12, int(n * 0.25))
    if not valid_updates or len(valid_updates) > max_edits:
        return [dict(item) for item in words], 0

    updated: list[dict[str, Any]] = []
    for idx, item in enumerate(words):
        copy = dict(item)
        if idx in valid_updates:
            copy[_word_key(copy)] = valid_updates[idx]
        updated.append(copy)
    return updated, len(valid_updates)


def proofread_clip_words(
    words: list[dict[str, Any]],
    *,
    title: str = "",
    channel: str = "",
    description: str = "",
    language: str = "",
    llm_callable: Optional[Callable[[str], str]] = None,
) -> tuple[list[dict[str, Any]], int]:
    """Proofread a clip's word list in-place, returning ``(words, num_fixes)``."""
    if not words or not is_proofread_enabled():
        return words, 0

    result: list[dict[str, Any]] = []
    total_fixes = 0
    caller = llm_callable or _call_proofread_llm

    for offset in range(0, len(words), _MAX_WORDS_PER_CALL):
        chunk = words[offset : offset + _MAX_WORDS_PER_CALL]
        prompt = _build_prompt(
            chunk,
            title=title,
            channel=channel,
            description=description,
            language=language,
        )
        try:
            raw = caller(prompt)
        except Exception as exc:
            log.debug("Caption proofread call failed: %s", exc)
            raw = None
        patch = _extract_json_object(raw or "") if raw else None
        if patch:
            fixed_chunk, fixes = _apply_safe_patch(chunk, patch)
            result.extend(fixed_chunk)
            total_fixes += fixes
        else:
            result.extend(dict(item) for item in chunk)

    return result, total_fixes


def proofread_clip_captions(
    clip: dict[str, Any],
    *,
    llm_callable: Optional[Callable[[str], str]] = None,
    force: bool = False,
) -> int:
    """Proofread ``clip['words']`` in-place and mirror fixes into HyperFrames payload if aligned."""
    if not isinstance(clip, dict) or not is_proofread_enabled():
        return 0
    if not force and clip.get("_captions_proofread"):
        return int(clip.get("caption_proofread_fixes") or 0)
    raw_words = clip.get("words")
    if not isinstance(raw_words, list) or not raw_words:
        return 0

    title = str(clip.get("source_title") or clip.get("viral_title") or clip.get("title") or "").strip()
    channel = str(clip.get("source_channel") or clip.get("channel") or "").strip()
    description = str(clip.get("description") or clip.get("caption") or "").strip()
    language = str(clip.get("language") or "").strip()

    responded = False

    def _tracked_caller(prompt: str) -> Optional[str]:
        nonlocal responded
        fn = llm_callable or _call_proofread_llm
        raw = fn(prompt)
        if raw is not None:
            responded = True
        return raw

    fixed, count = proofread_clip_words(
        raw_words,
        title=title,
        channel=channel,
        description=description,
        language=language,
        llm_callable=_tracked_caller,
    )
    if responded:
        clip["_captions_proofread"] = True
    if count > 0:
        clip["words"] = fixed
        clip["caption_proofread_fixes"] = count
        # Mirror fixed word text into edit_engine transcript words when 1-to-1 aligned
        edit_engine = clip.get("edit_engine")
        if isinstance(edit_engine, dict):
            tr = edit_engine.get("transcript")
            ee_words = tr.get("words") if isinstance(tr, dict) else None
            if isinstance(ee_words, list) and len(ee_words) == len(fixed):
                for ee_w, src_w in zip(ee_words, fixed):
                    if isinstance(ee_w, dict):
                        text = str(src_w.get(_word_key(src_w)) or "").strip()
                        if "word" in ee_w:
                            ee_w["word"] = text
                        elif "w" in ee_w:
                            ee_w["w"] = text
    return count
