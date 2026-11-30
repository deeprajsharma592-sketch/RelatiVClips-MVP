"""Supervised outreach generation for RelatiV.

The model writes one short, specific email from supplied public facts. It is
never allowed to invent praise, customers, results, or product capabilities.
Every message is stored as a draft and requires human approval before export.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from .providers import key_ring

PROMPT_VERSION = "outreach-v1"

_SYSTEM = """You are RelatiV's founder-led outreach assistant.
RelatiV turns long-form creator videos into short clips.

Rules:
- Write one concise cold email to the creator. 90-160 words.
- Use only the facts supplied. Never invent a compliment, case study, metric, customer, or product capability.
- Reference at most one specific recent video if it is supplied.
- If a "message_format" is supplied in the facts, follow that exact structure (sections, order, CTA) while keeping every other rule.
- Be direct, warm, and useful. No hype, no "I hope this finds you well", no emoji.
- Offer a concrete next step: permission to send one sample clip.
- Do not mention AI, automation, or that this email was generated.
- Return JSON only with exactly these keys:
  fit_score (integer 0-100), fit_reasons (array of 2-4 short strings),
  subject (string under 90 characters), email_body (string),
  risk_flags (array of short strings, empty when none), confidence (number 0-1).
"""


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def rule_fit(lead: dict[str, Any]) -> tuple[int, list[str]]:
    """Deterministic qualification so a bad model day cannot inflate the list."""
    score = 35
    reasons: list[str] = []
    subs = lead.get("subscriber_count")
    if isinstance(subs, int):
        if 5_000 <= subs <= 100_000:
            score += 25
            reasons.append("Audience size fits the early target range")
        elif 100_000 < subs <= 500_000:
            score += 15
            reasons.append("Larger audience than the first target range")
        elif subs < 1_000:
            score -= 20
            reasons.append("Audience may be too small for the first campaign")
    if lead.get("recent_video_title"):
        score += 15
        reasons.append("Has a recent long-form video to reference")
    if lead.get("recent_video_url"):
        score += 5
    if lead.get("niche"):
        score += 5
        reasons.append(f"Niche supplied: {_clip(str(lead['niche']), 60)}")
    if lead.get("notes"):
        score += 5
    return max(0, min(100, score)), reasons[:4]


def build_messages(campaign: dict[str, Any], lead: dict[str, Any]) -> list[dict[str, str]]:
    facts = {
        "campaign": {
            "name": campaign.get("name", ""),
            "goal": campaign.get("goal", ""),
            "ideal_customer": campaign.get("ideal_customer", ""),
            "offer": campaign.get("offer", ""),
            "tone": campaign.get("tone", ""),
            "message_format": campaign.get("message_format", ""),
        },
        "creator": {
            "name": lead.get("name", ""),
            "platform": lead.get("platform", ""),
            "channel_url": lead.get("channel_url", ""),
            "subscriber_count": lead.get("subscriber_count"),
            "niche": lead.get("niche", ""),
            "recent_video_title": lead.get("recent_video_title", ""),
            "recent_video_url": lead.get("recent_video_url", ""),
            "notes": lead.get("notes", ""),
        },
    }
    return [
        {"role": "system", "content": _SYSTEM},
        {
            "role": "user",
            "content": (
                "Write the outreach email from these facts. If a fact is missing, omit it.\n\n"
                + json.dumps(facts, ensure_ascii=False)
            ),
        },
    ]


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("Model did not return JSON")
        return json.loads(text[start : end + 1])


def normalize_draft(raw: dict[str, Any], rule_score: int, rule_reasons: list[str]) -> dict[str, Any]:
    try:
        model_score = int(raw.get("fit_score", rule_score))
    except (TypeError, ValueError):
        model_score = rule_score
    fit_score = max(0, min(100, round((model_score + rule_score) / 2)))

    reasons = [str(item).strip()[:120] for item in (raw.get("fit_reasons") or []) if str(item).strip()]
    merged_reasons: list[str] = []
    for item in reasons + rule_reasons:
        if item and item not in merged_reasons:
            merged_reasons.append(item)
    merged_reasons = merged_reasons[:4]

    subject = _clip(str(raw.get("subject") or ""), 140)
    body = str(raw.get("email_body") or "").strip()
    if not subject:
        subject = "A clip idea for your latest episode"
    if len(body) < 60:
        raise ValueError("Model returned an email body that is too short to review")
    if len(body) > 2500:
        body = body[:2500].rsplit(" ", 1)[0]

    risks = [str(item).strip()[:120] for item in (raw.get("risk_flags") or []) if str(item).strip()][:5]
    try:
        confidence = float(raw.get("confidence", 0.6))
    except (TypeError, ValueError):
        confidence = 0.6

    return {
        "fit_score": fit_score,
        "fit_reasons": merged_reasons,
        "subject": subject,
        "email_body": body,
        "risk_flags": risks,
        "confidence": max(0.0, min(1.0, confidence)),
    }


async def generate_draft(campaign: dict[str, Any], lead: dict[str, Any]) -> dict[str, Any]:
    rule_score, rule_reasons = rule_fit(lead)
    result = await key_ring.chat(build_messages(campaign, lead), temperature=0.45, max_tokens=1200)
    raw = _extract_json(result["content"])
    draft = normalize_draft(raw, rule_score, rule_reasons)
    draft.update(
        {
            "model": result["model"],
            "provider": result["provider"],
            "key": result["key"],
            "usage": result.get("usage") or {},
            "prompt_version": PROMPT_VERSION,
        }
    )
    return draft
