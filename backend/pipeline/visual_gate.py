"""Cheap vision gate for candidate segments.

The text selector can pick a story that is visually a static article page, a
slide, a static org chart, or an end card. Those clips are technically
renderable but perform badly as short-form video. This gate samples three
frames from the downloaded segment and audits each frame independently. Two or
more static frames reject the segment, even when one frame happens to show a
person. Per-frame calls are more reliable than asking one model to reason over
a mixed three-image batch.

It is deliberately conservative and fail-open. A missing endpoint, malformed
JSON, timeout or ambiguous answer accepts the clip so a vision outage can never
stop the pipeline.
"""
from __future__ import annotations

import json
import logging
import re
import tempfile
from pathlib import Path
from typing import Any, Mapping, Optional

log = logging.getLogger(__name__)

_SYSTEM = "You are a strict visual screener for short-form vertical video. Return JSON only."

_PROMPT = (
    "Is this single frame static text, an article page, a slide, a chart, a "
    "screenshot, an end card, or a static graphic/portrait with no live speaker "
    "or action? A still headshot or a person's photo inside a graphic is static. "
    'Return exactly {"static": true|false, "kind": "text|end_card|graphic|talking_head|action|conversation|other", "reason": "one short sentence"}.'
)


def _parse(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    # Accept the old multi-image shape as well as the per-frame shape.
    static = value.get("static")
    if static is None and isinstance(value.get("usable"), bool):
        static = not value["usable"]
    if not isinstance(static, bool):
        return None
    kind = str(value.get("kind") or "other").strip().lower()
    return {
        "static": static,
        "usable": not static,
        "kind": kind if kind in {"text", "end_card", "graphic", "talking_head", "action", "conversation", "other"} else "other",
        "reason": str(value.get("reason") or "")[:240],
    }


def assess_segment(
    video_path: str | Path,
    duration_s: float,
    *,
    transcript: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Return ``{usable, kind, reason}`` for a downloaded segment.

    Two or more static frames reject. ``usable`` is True on every failure path.
    Callers should reject only when the result is explicitly ``usable=False``.
    """
    fallback = {"usable": True, "kind": "other", "reason": "gate unavailable"}
    try:
        duration = float(duration_s)
    except (TypeError, ValueError):
        return fallback
    if duration <= 0.5:
        return fallback

    try:
        import engine_config
        from judge.frames import extract_frames_at
        from judge.llm_vision import VisionClient

        config = engine_config.llm_config("judge")
        if not config.configured:
            return fallback

        # 15% / 50% / 85% catches an article intro, a static middle and an
        # end-card tail. The clip is rejected when two of the three are static.
        points = [
            (round(duration * 0.15, 2), "early"),
            (round(duration * 0.50, 2), "middle"),
            (round(duration * 0.85, 2), "late"),
        ]
        results: list[dict[str, Any]] = []
        client = VisionClient(config=config)
        with tempfile.TemporaryDirectory(prefix="relativ-visual-gate-") as folder:
            frames = extract_frames_at(
                video_path,
                points,
                out_dir=folder,
                transcript=transcript,
                width=512,
            )
            for frame in frames.frames:
                try:
                    response = client.chat(
                        [
                            {"role": "system", "content": _SYSTEM},
                            {"role": "user", "content": [
                                {"type": "text", "text": _PROMPT},
                                {"type": "image_url", "image_url": {"url": frame.data_url()}},
                            ]},
                        ],
                        temperature=0,
                        max_tokens=300,
                    )
                except Exception:
                    continue
                parsed = _parse(response.text)
                if parsed is not None:
                    results.append(parsed)
        if len(results) < 2:
            return fallback
        # The first 1-2 seconds are the hook. A static article/slide there has
        # no chance on a vertical feed even if the middle of the segment moves.
        if results[0]["static"]:
            result = {
                "usable": False,
                "kind": results[0]["kind"],
                "reason": f"static hook frame: {results[0]['reason'] or 'no live subject'}",
            }
            log.info(
                "visual_gate usable=%s kind=%s reason=%s",
                result["usable"], result["kind"], result["reason"],
            )
            return result
        static = [row for row in results if row["static"]]
        if len(static) >= 2:
            reason = static[0]["reason"] or "static frames dominate"
            result = {
                "usable": False,
                "kind": static[0]["kind"],
                "reason": f"{len(static)}/{len(results)} frames static: {reason}",
            }
            log.info(
                "visual_gate usable=%s kind=%s reason=%s",
                result["usable"], result["kind"], result["reason"],
            )
            return result
        return {"usable": True, "kind": results[0]["kind"], "reason": "live action present"}
    except Exception as exc:  # fail open: a gate outage must never block a render
        log.warning("visual_gate unavailable: %s", type(exc).__name__)
        return fallback
