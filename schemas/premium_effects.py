"""Strict LLM effect contract plus fail-safe normalization at render ingress."""
from __future__ import annotations
import json
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError

class Opening(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["flash_fast", "flash_slow", "zoom_in", "zoom_out", "none"]
    reason: str = Field(max_length=500)

class ColorLayer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    t: float = Field(ge=0)
    color: Literal["green", "red"]
    reason: str = Field(max_length=500)

class EffectPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    opening: Opening
    color_layers: list[ColorLayer] = Field(max_length=3)

def empty_plan():
    return {"opening": {"type": "none", "reason": ""}, "color_layers": []}

def layer_frames(fps: int) -> int:
    return max(1, math.floor(0.75 * fps + 0.5))

def normalize_plan(raw, *, duration: float, fps: int = 30, words=(), enabled=True):
    """Snap to measured word starts, then validate; reject the entire effect plan."""
    if not enabled:
        return empty_plan(), []
    try:
        duration, fps = float(duration), int(fps)
        if not math.isfinite(duration) or duration <= 0 or fps <= 0:
            raise ValueError("invalid duration or fps")
        if isinstance(raw, str):
            raw = json.loads(raw)
        plan = EffectPlan.model_validate(raw).model_dump()
        boundaries = sorted({float(w.get("t0", w.get("start"))) for w in words
                             if isinstance(w, dict) and w.get("t0", w.get("start")) is not None})
        boundaries = [t for t in boundaries if math.isfinite(t) and 0 <= t < duration]
        layers = plan["color_layers"]
        if layers and not boundaries:
            raise ValueError("color layers require measured word boundaries")
        for layer in layers:
            if not 0 <= layer["t"] < duration:
                raise ValueError("color layer outside clip")
            layer["t"] = min(boundaries, key=lambda t: abs(t-layer["t"]))
        layers.sort(key=lambda layer: layer["t"])
        prior = -100.0
        for layer in layers:
            frame = math.floor(layer["t"] * fps + 0.5)
            start = frame / fps
            if start < 1.5 or start + layer_frames(fps)/fps > duration - 1:
                raise ValueError("color layer violates clip-edge limits")
            if start - prior < 4:
                raise ValueError("color layers must be at least four seconds apart")
            prior = start
        return plan, []
    except (ValueError, TypeError, KeyError, OverflowError, ValidationError) as exc:
        return empty_plan(), [f"premium effects discarded: {str(exc)[:300]}"]

def document_words(document):
    captions = document.get("captions")
    if not isinstance(captions, list):
        return []
    return [word for caption in captions if isinstance(caption, dict)
            and isinstance(caption.get("words"), list)
            for word in caption["words"] if isinstance(word, dict)]

def sanitize_document_effects(document):
    if not isinstance(document, dict):
        return document
    if "opening" not in document and "color_layers" not in document:
        return document
    plan, _ = normalize_plan({"opening": document.get("opening"),
                              "color_layers": document.get("color_layers", [])},
                             duration=document.get("duration", 0),
                             fps=document.get("fps", 30), words=document_words(document))
    return {**document, **plan}
