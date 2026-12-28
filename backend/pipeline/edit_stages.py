"""Cheap-first edit stage runner: cache, events, typed document.

Order (each stage emits one event only after it has succeeded)::

    clip_selected -> transcribed -> layout_ready -> hero_text_ready
                  -> matte_started (parallel with captions/fx) -> matte_ready
                  -> preview_ready

``transcribed`` and ``layout_ready`` are the heavy stages and are fully cached
by content hash; captions/fx are deterministic derivations of them. ``preview``
writes the same ``edit.json`` the final render later reads, plus a low-res proxy
so the browser never downloads the full source. Final rendering is deliberately
*not* here: it is gated in :mod:`backend.pipeline.render_queue`.

The layout provider is the integration point with the vision agent. If no
provider is supplied, the safe fallback is ``blur_fit`` (never a fabricated
face crop). The model is never asked for coordinates.
"""

from __future__ import annotations

import copy
import concurrent.futures
import logging
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from schemas.edit import (
    CAPTION_ANIMS,
    EDIT_SCHEMA_VERSION,
    EditValidationError,
    parse_edit_document,
)
from schemas.edit_hash import sha256_json, sha256_text

from .edit_cache import (
    DEFAULT_PIPELINE_VERSION,
    EditCache,
    edit_cache,
    source_sha256,
)
from .events import EventBus, emit_error, event_bus
from .text_behind import (
    active_matte_model_name,
    apply_occlusion_gate,
    build_matte_ranges,
    requested_matte_ranges,
    select_hero_text,
)

log = logging.getLogger("relativ.edit_stages")

Progress = Callable[[str], None]
TranscriptProvider = Callable[["ClipWindow", Progress], dict[str, Any]]
LayoutProvider = Callable[["ClipWindow", Mapping[str, Any], Progress], Any]
CaptionsProvider = Callable[["ClipWindow", Mapping[str, Any], str], list[dict[str, Any]]]
HeroTextProvider = Callable[["ClipWindow", Mapping[str, Any], Sequence[Mapping[str, Any]], str], list[dict[str, Any]]]
FxProvider = Callable[["ClipWindow", Mapping[str, Any], Sequence[Mapping[str, Any]], str], dict[str, Any]]


def brief_cutaways(brief: Mapping[str, Any] | None, duration: float) -> list[dict[str, Any]]:
    """Turn the brief's b-roll entries into renderer cutaways.

    The renderer contract is ``{id, src, label, mode, t0, t1, muted}`` where
    ``src`` (and ``id``) is the Asset Library asset id, never a client path.
    Untimed entries occupy separate slots, leaving the opening and closing visible.
    """
    if not isinstance(brief, Mapping):
        return []
    entries = brief.get("broll")
    if not isinstance(entries, list):
        return []
    limit = max(0.1, float(duration or 0.0))
    cutaways: list[dict[str, Any]] = []
    slot = limit / max(1, len(entries))
    span = min(3.0, slot * 0.6)
    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            continue
        asset_id = str(entry.get("asset_id") or "").strip().lower()
        if not asset_id:
            continue
        try:
            center = (index + 0.5) * slot
            start = float(entry["t0"]) if "t0" in entry else None
            end = float(entry["t1"]) if "t1" in entry else None
            if start is None:
                start = end - span if end is not None else center - span / 2
            t0 = max(0.0, start)
            t1 = min(limit, end if end is not None else t0 + span)
        except (TypeError, ValueError):
            continue
        if t1 <= t0 or t1 - t0 < 0.2:
            continue
        mode = str(entry.get("mode") or "fullscreen").strip().lower()
        cutaway: dict[str, Any] = {
            "id": asset_id,
            "src": asset_id,
            "mode": mode if mode in {"fullscreen", "pip"} else "fullscreen",
            "t0": round(t0, 3),
            "t1": round(t1, 3),
            "muted": True,
        }
        label = " ".join(str(entry.get("label") or "").split())[:60]
        if label:
            cutaway["label"] = label
        cutaways.append(cutaway)
    return cutaways


def apply_brief_cutaways(
    document: Mapping[str, Any],
    clip_context: Mapping[str, Any] | None,
    duration: float,
) -> dict[str, Any]:
    """Copy b-roll cutaways into ``meta.style_overrides.broll_cutaways``.

    Called both when the document is first built and after an LLM director
    rewrites it, so authored output cannot silently drop the creator's b-roll.
    """
    brief = (clip_context or {}).get("brief") if isinstance(clip_context, Mapping) else None
    cutaways = brief_cutaways(brief, duration)
    if not cutaways:
        return dict(document)
    updated = dict(document)
    meta = dict(updated.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    overrides["broll_cutaways"] = cutaways
    meta["style_overrides"] = overrides
    updated["meta"] = meta
    return updated

PIPELINE_VERSION = DEFAULT_PIPELINE_VERSION
MIN_CAPTION_DISPLAY_S = 0.25
MAX_CAPTION_WORDS = 3
CAPTION_GAP_S = 0.15


class EditStageError(RuntimeError):
    def __init__(self, stage: str, message: str):
        self.stage = stage
        self.message = message
        super().__init__(f"{stage}: {message}")


@dataclass
class ClipWindow:
    clip_id: str
    source_path: str
    start: float = 0.0
    end: float = 0.0
    source_sha256: str | None = None
    proxy_path: str | None = None
    transcript: dict[str, Any] | None = None
    clip_context: dict[str, Any] | None = None

    @property
    def duration(self) -> float:
        if self.end > self.start:
            return round(self.end - self.start, 6)
        return 0.0


@dataclass
class StageTiming:
    stage: str
    seconds: float
    compute_seconds: float = 0.0
    cached: bool = False
    key: str = ""
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "seconds": round(self.seconds, 4),
            "compute_seconds": round(self.compute_seconds, 4),
            "cached": self.cached,
            "key": self.key,
            "note": self.note,
        }


@dataclass
class EditRunResult:
    run_id: str
    clip_id: str
    ok: bool
    document: dict[str, Any] | None = None
    preview_path: str | None = None
    proxy_path: str | None = None
    timings: list[StageTiming] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    director_skills: list[str] = field(default_factory=list)

    def timing(self, stage: str) -> StageTiming | None:
        return next((item for item in self.timings if item.stage == stage), None)

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "clip_id": self.clip_id,
            "ok": self.ok,
            "document": self.document,
            "preview_path": self.preview_path,
            "proxy_path": self.proxy_path,
            "timings": [item.as_dict() for item in self.timings],
            "hashes": self.hashes,
            "errors": self.errors,
            "director_skills": self.director_skills,
        }


@dataclass
class Providers:
    transcript: TranscriptProvider | None = None
    layout: LayoutProvider | None = None
    captions: CaptionsProvider | None = None
    hero_text: HeroTextProvider | None = None
    fx: FxProvider | None = None
    style_selection: Callable[[Mapping[str, Any], Sequence[Mapping[str, Any]]], dict[str, str]] | None = None
    # Injected prompt->text function for the D2 story-beat director. Tests use
    # this; production leaves it None so the live Go profile below is used.
    director_request_fn: Callable[[str], str] | None = None
    # Server-side output of th1_media.prepare. Never load from the browser brief.
    th1_media_job: dict[str, Any] | None = None
    # Optional catalog graphic direction override. Receives the Pass 1 context
    # (numbered words, beats, duration, layout, brief, density) and returns a
    # plan dict shaped like ``graphic_direction.plan_graphics_for_clip``.
    graphics: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None


def _edit_offline() -> bool:
    if os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes"}:
        return True
    return bool(os.getenv("PYTEST_CURRENT_TEST"))


def _brief_tier_effort(clip_ctx: Mapping[str, Any]) -> tuple[str, str]:
    brief = clip_ctx.get("brief") if isinstance(clip_ctx.get("brief"), Mapping) else {}
    tier = str(brief.get("tier") or "").strip().lower() or "go"
    try:
        from ..services.edit_access import resolve_tier

        tier = resolve_tier(tier)
    except Exception:
        if tier not in {"go", "pro"}:
            tier = "go"
    effort = str(brief.get("effort") or "medium").strip().lower()
    if effort not in {"low", "medium", "high"}:
        effort = "medium"
    return tier, effort


def _live_request_context(tier: str, effort: str) -> tuple[Callable[[str], str] | None, Any | None]:
    """Return ``(prompt -> text, profile)`` when the Go/Pro profile is live.

    Offline mode and pytest never create a paid request on their own; tests
    inject ``Providers.director_request_fn`` / ``style_selection`` explicitly.
    """
    if _edit_offline():
        return None, None
    try:
        from .edit_profiles import resolve_profile

        profile = resolve_profile(tier, effort)
        if not profile.available:
            return None, None
        return profile.request_fn(effort), profile
    except Exception:
        return None, None


def _coerce_boxes(raw: Any) -> list[tuple[float, float, float, float]]:
    """Extract normalised ``(x, y, w, h)`` boxes from context/detections."""
    if isinstance(raw, Mapping):
        raw = [raw]
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return []
    boxes: list[tuple[float, float, float, float]] = []
    for item in raw:
        if isinstance(item, Mapping):
            box = item.get("face_box") or item.get("mouth_box") or item.get("box")
            if box is None:
                continue
        else:
            box = item
        if isinstance(box, Mapping):
            try:
                x, y, w, h = (float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"]))
            except (KeyError, TypeError, ValueError):
                continue
        elif isinstance(box, (list, tuple)) and len(box) == 4:
            try:
                x, y, w, h = (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
            except (TypeError, ValueError):
                continue
        else:
            continue
        boxes.append((x, y, w, h))
    return boxes


# --------------------------------------------------------------------------- #
# Default providers (deterministic; replaceable)
# --------------------------------------------------------------------------- #


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "ffmpeg"


def _extract_audio(clip: ClipWindow, workdir: Path) -> Path:
    target = workdir / f"{clip.clip_id}.wav"
    command = [
        _ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{clip.start:.4f}",
        "-t",
        f"{clip.duration:.4f}",
        "-i",
        clip.source_path,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(target),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise EditStageError("transcribed", "audio extraction timed out") from None
    if result.returncode != 0 or not target.is_file():
        raise EditStageError(
            "transcribed",
            "audio extraction failed",
        )
    return target


def default_transcript_provider(clip: ClipWindow, progress: Progress) -> dict[str, Any]:
    if clip.transcript and (clip.transcript.get("segments") or clip.transcript.get("words")):
        return copy.deepcopy(clip.transcript)
    workdir = Path(tempfile.mkdtemp(prefix=f"edit3_{clip.clip_id[:12]}_"))
    try:
        progress("extracting audio")
        audio = _extract_audio(clip, workdir)
        progress("transcribing")
        from ..services.transcription import transcribe

        return transcribe(str(audio), task_id=f"edit3_{clip.clip_id[:12]}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def default_layout_provider(
    clip: ClipWindow, transcript: Mapping[str, Any], progress: Progress
) -> dict[str, Any]:
    """Safe fallback only. Agent 1's framing output should be injected here."""
    progress("no layout provider; using blur_fit")
    return {
        "layout_segments": [
            {"t0": 0.0, "t1": clip.duration, "type": "blur_fit", "crops": []}
        ],
        "detections": [],
        "provenance": "fallback_blur_fit",
    }


def _transcript_words(transcript: Mapping[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    segments = transcript.get("segments") or []
    if isinstance(segments, list):
        for segment in segments:
            if not isinstance(segment, Mapping):
                continue
            raw_words = segment.get("words") or []
            seg_start = float(segment.get("start", 0.0) or 0.0)
            seg_end = float(segment.get("end", seg_start) or seg_start)
            if raw_words:
                parsed: list[dict[str, Any]] = []
                for word in raw_words:
                    text = str(word.get("word") or word.get("w") or "").replace("\ufffd", "").strip()
                    if not text:
                        continue
                    s_val = word.get("start", word.get("t0"))
                    e_val = word.get("end", word.get("t1"))
                    valid = (
                        isinstance(s_val, (int, float))
                        and isinstance(e_val, (int, float))
                        and not isinstance(s_val, bool)
                        and not isinstance(e_val, bool)
                        and float(e_val) >= float(s_val) >= 0.0
                    )
                    parsed.append({
                        "w": text,
                        "t0": float(s_val) if valid else None,
                        "t1": float(e_val) if valid else None,
                    })
                i = 0
                while i < len(parsed):
                    if parsed[i]["t0"] is not None:
                        i += 1
                        continue
                    j = i
                    while j < len(parsed) and parsed[j]["t0"] is None:
                        j += 1
                    left_t = float(parsed[i - 1]["t1"]) if i > 0 and parsed[i - 1]["t1"] is not None else seg_start
                    right_t = float(parsed[j]["t0"]) if j < len(parsed) and parsed[j]["t0"] is not None else max(left_t + 0.1 * (j - i), seg_end)
                    if right_t <= left_t:
                        right_t = left_t + 0.12 * (j - i)
                    span = right_t - left_t
                    weights = [max(2, len(parsed[k]["w"])) for k in range(i, j)]
                    total_w = float(sum(weights)) or 1.0
                    cursor = left_t
                    for k, weight in zip(range(i, j), weights):
                        step = span * (weight / total_w)
                        parsed[k]["t0"] = cursor
                        parsed[k]["t1"] = min(right_t, max(cursor + 0.04, cursor + step))
                        cursor = float(parsed[k]["t1"])
                    i = j
                for item in parsed:
                    words.append({"w": item["w"], "t0": float(item["t0"]), "t1": float(item["t1"])})
            elif segment.get("text"):
                # Caption-only transcript: distribute the cue text across its cue.
                tokens = str(segment["text"]).replace("\ufffd", "").split()
                if not tokens:
                    continue
                span = max(0.1, seg_end - seg_start)
                weight = sum(max(2, len(token)) for token in tokens) or 1
                cursor = seg_start
                for token in tokens:
                    step = span * max(2, len(token)) / weight
                    words.append({"w": token, "t0": cursor, "t1": min(seg_end, cursor + step)})
                    cursor += step
    raw = transcript.get("words")
    if isinstance(raw, list) and raw and not words:
        for word in raw:
            text = str(word.get("word") or word.get("w") or "").strip()
            if text:
                words.append(
                    {
                        "w": text,
                        "t0": float(word.get("start", word.get("t0", 0.0)) or 0.0),
                        "t1": float(word.get("end", word.get("t1", 0.0)) or 0.0),
                    }
                )
    words.sort(key=lambda word: (word["t0"], word["t1"]))
    cleaned: list[dict[str, Any]] = []
    min_word_dur = 0.02
    for word in words:
        t0 = float(word["t0"])
        t1 = float(word["t1"])
        if t1 <= t0:
            continue
        if cleaned:
            prev = cleaned[-1]
            if t0 < prev["t1"]:
                trimmed_prev = round(max(prev["t0"] + min_word_dur, t0), 3)
                if trimmed_prev < prev["t1"] and trimmed_prev >= prev["t0"] + min_word_dur:
                    prev["t1"] = trimmed_prev
                if t0 < prev["t1"]:
                    t0 = prev["t1"]
                    t1 = max(t0 + min_word_dur, t1)
        rt0 = round(t0, 3)
        rt1 = round(max(t0 + 0.01, t1), 3)
        if cleaned and rt0 < cleaned[-1]["t0"]:
            rt0 = cleaned[-1]["t0"]
            rt1 = max(rt0 + 0.01, rt1)
        cleaned.append({"w": word["w"], "t0": rt0, "t1": rt1})
    return cleaned


def _finalize_caption_group(
    clip_id: str,
    word_list: Sequence[Mapping[str, Any]],
    t0: float,
    t1: float,
    cfg: Mapping[str, Any],
    style: str,
) -> dict[str, Any]:
    t0_r = round(max(0.0, t0), 3)
    t1_r = round(max(t0_r + MIN_CAPTION_DISPLAY_S, t1), 3)
    # Integer millisecond guard avoids 0.249s rounding failures in schema checks.
    if int(round((t1_r - t0_r) * 1000)) < int(round(MIN_CAPTION_DISPLAY_S * 1000)):
        t1_r = round(t0_r + MIN_CAPTION_DISPLAY_S, 3)

    sanitized_words: list[dict[str, Any]] = []
    cursor = t0_r
    for w in word_list:
        wt0 = round(max(cursor, min(float(w.get("t0", t0_r)), t1_r - 0.01)), 3)
        wt1 = round(max(wt0 + 0.01, min(float(w.get("t1", t1_r)), t1_r)), 3)
        sanitized_words.append({"w": str(w["w"]), "t0": wt0, "t1": wt1})
        cursor = wt1

    emphasis: list[int] = []
    if len(sanitized_words) >= 2:
        longest = max(range(len(sanitized_words)), key=lambda i: len(sanitized_words[i]["w"]))
        emphasis = [longest]
    seed = int(sha256_text(f"{clip_id}:{t0_r:.2f}")[:8], 16)
    return {
        "t0": t0_r,
        "t1": t1_r,
        "words": sanitized_words,
        "emphasis": emphasis,
        "anim": cfg["anim"]["in"] if style in {"p1", "p2", "p3"} else ("pop" if emphasis else CAPTION_ANIMS[seed % len(CAPTION_ANIMS)]),
        "style": style,
    }


def default_captions_provider(
    clip: ClipWindow, transcript: Mapping[str, Any], style: str
) -> list[dict[str, Any]]:
    words = _transcript_words(transcript)
    from composer.style import load_style
    cfg = load_style(style)
    duration = clip.duration
    max_chars = int(cfg.get("words_per_group", {}).get("max_chars", 18))
    group_gap = 0.005
    raw_groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        raw_groups.append(list(current))
        current = []

    for word in words:
        if word["t0"] >= duration:
            continue
        if word["t1"] <= 0:
            continue
        word = dict(word)
        word["t0"] = max(0.0, word["t0"])
        word["t1"] = min(duration, word["t1"])
        if word["t1"] <= word["t0"]:
            continue
        if current:
            gap = word["t0"] - current[-1]["t1"]
            span = word["t1"] - current[0]["t0"]
            chars = len(" ".join(w["w"] for w in current + [word]))
            sentence_end = current[-1]["w"].rstrip().endswith((".", "!", "?", ";"))
            if gap >= CAPTION_GAP_S or sentence_end or chars > max_chars or len(current) >= MAX_CAPTION_WORDS or span > 2.0:
                flush()
        current.append(word)
    flush()

    # Coalesce short rapid-fire phrases (< MIN_CAPTION_DISPLAY_S) with neighbors
    # before clamping so cues never shrink below 0.25s or ghost onto the next cue.
    merged_groups: list[list[dict[str, Any]]] = []
    for grp in raw_groups:
        if merged_groups:
            prev = merged_groups[-1]
            prev_t0 = prev[0]["t0"]
            curr_t0 = grp[0]["t0"]
            combined_chars = len(" ".join(w["w"] for w in prev + grp))
            if (
                curr_t0 - prev_t0 < MIN_CAPTION_DISPLAY_S + group_gap
                and len(prev) + len(grp) <= 5
                and combined_chars <= max(32, max_chars + 12)
            ):
                prev.extend(grp)
                continue
        merged_groups.append(list(grp))

    groups: list[dict[str, Any]] = []
    for grp in merged_groups:
        t0 = grp[0]["t0"]
        t1 = max(w["t1"] for w in grp)
        if t1 - t0 < MIN_CAPTION_DISPLAY_S:
            t1 = min(duration, t0 + MIN_CAPTION_DISPLAY_S)
        if duration - t0 < MIN_CAPTION_DISPLAY_S - 1e-6:
            # Near clip end: absorb tail words into the previous group if short,
            # or pull t0 back slightly if space permits.
            if groups and len(groups[-1]["words"]) + len(grp) <= 6:
                prev_grp = groups[-1]
                combined = list(prev_grp["words"]) + list(grp)
                groups[-1] = _finalize_caption_group(
                    clip.clip_id,
                    combined,
                    prev_grp["t0"],
                    min(duration, max(t1, prev_grp["t0"] + MIN_CAPTION_DISPLAY_S)),
                    cfg,
                    style,
                )
            continue
        groups.append(_finalize_caption_group(clip.clip_id, grp, t0, t1, cfg, style))

    # Enforce strict non-overlap with 5ms gap and >= 0.25s display duration.
    for i in range(1, len(groups)):
        left = groups[i - 1]
        right = groups[i]
        max_left_t1 = round(right["t0"] - group_gap, 3)
        if max_left_t1 - left["t0"] >= MIN_CAPTION_DISPLAY_S - 1e-6 and int(round((max_left_t1 - left["t0"]) * 1000)) >= 250:
            if left["t1"] > max_left_t1:
                groups[i - 1] = _finalize_caption_group(
                    clip.clip_id, left["words"], left["t0"], max_left_t1, cfg, style
                )
        else:
            needed_left_t1 = round(max(left["t1"], left["t0"] + MIN_CAPTION_DISPLAY_S), 3)
            if needed_left_t1 > right["t0"] - group_gap:
                new_right_t0 = round(needed_left_t1 + group_gap, 3)
                new_right_t1 = round(max(right["t1"], new_right_t0 + MIN_CAPTION_DISPLAY_S), 3)
                groups[i - 1] = _finalize_caption_group(
                    clip.clip_id, left["words"], left["t0"], needed_left_t1, cfg, style
                )
                groups[i] = _finalize_caption_group(
                    clip.clip_id, right["words"], new_right_t0, min(duration, max(new_right_t1, new_right_t0 + MIN_CAPTION_DISPLAY_S)), cfg, style
                )

    # Drop any clipped trailing cue pushed beyond duration.
    while groups and (groups[-1]["t1"] > duration + 1e-6 or int(round((groups[-1]["t1"] - groups[-1]["t0"]) * 1000)) < 250):
        groups.pop()

    return [group for group in groups if group["t1"] > group["t0"]]


def default_fx_provider(
    clip: ClipWindow,
    document: Mapping[str, Any],
    captions: Sequence[Mapping[str, Any]],
    style: str,
) -> dict[str, Any]:
    duration = float(document.get("duration") or clip.duration)
    if duration < 0.5:
        return {"fx": [], "sfx": []}
    if style in {"p1", "p2", "p3"}:
        from composer.style import load_style
        from composer.presets import punch_times
        overrides = (document.get("meta") or {}).get("style_overrides") or {}
        cfg = load_style(style, overrides)
        seed = int(sha256_text(clip.clip_id)[:8], 16) % 2_000_000_000 + 1
        fx, sfx = [], []
        shake_cfg = cfg.get("shake") or {}
        if shake_cfg.get("enabled", True):
            s_dur = min(float(shake_cfg.get("dur", 0.42)), max(0.08, duration - 0.05))
            fx.append({
                "t": 0.04,
                "type": "shake",
                "intensity": float(shake_cfg.get("intensity", 0.62)),
                "dur": s_dur,
                "seed": seed,
            })
            sfx.append({"t": 0.04, "id": "hit", "lufs": -16})
        punches = list(punch_times(duration, cfg, clip.clip_id))
        zoom_explicitly_off = isinstance(overrides.get("zoom"), Mapping) and overrides["zoom"].get("enabled") is False
        if not punches and not zoom_explicitly_off and duration >= 8.0:
            # Provide restrained editorial beat punch-ins for long clips (e.g. p3)
            # aligned near spoken caption starts so clips never go static for 60s.
            anchors = [duration * frac for frac in (0.22, 0.48, 0.74)]
            cap_starts = [float(c.get("t0", 0.0)) for c in captions if 2.0 <= float(c.get("t0", 0.0)) <= duration - 1.5]
            for target in anchors:
                snapped = min(cap_starts, key=lambda ct: abs(ct - target), default=target)
                if snapped >= 2.0 and all(abs(snapped - p) >= 5.5 for p in punches):
                    punches.append(round(snapped, 3))
        for t in punches:
            if t < 1.0:
                continue
            fx.append({"t": t, "type": "punch_zoom", "intensity": .26 if style == "p3" else .35, "dur": .28, "seed": 0})
            sfx.append({"t": t, "id": "whoosh", "lufs": -22})
        return {"fx": fx, "sfx": sfx}
    seed_bytes = sha256_text(f"{clip.clip_id}:{duration:.3f}:{style}")
    seed = int(seed_bytes[:8], 16) % 2_000_000_000 + 1
    shake_dur = round(min(0.35, max(0.08, duration - 0.2)), 3)
    fx = [
        {"t": 0.15, "type": "shake", "intensity": 0.5, "dur": shake_dur, "seed": seed}
    ]
    sfx = [{"t": 0.15, "id": "hit", "lufs": -16}]
    punch_at = round(max(shake_dur + 0.3, min(duration * 0.35, duration - 0.35)), 3)
    if punch_at + 0.3 <= duration:
        fx.append(
            {"t": punch_at, "type": "punch_zoom", "intensity": 0.35, "dur": 0.3, "seed": 0}
        )
        sfx.append({"t": punch_at, "id": "whoosh", "lufs": -18})
    return {"fx": fx, "sfx": sfx}


def ensure_proxy(clip: ClipWindow, cache: EditCache, *, target_height: int = 540) -> str | None:
    """Low-res H.264 proxy, cached by source hash. Preview uses this, not the source."""
    if clip.proxy_path and Path(clip.proxy_path).is_file():
        return str(clip.proxy_path)
    if not clip.source_path or not Path(clip.source_path).is_file():
        return None
    source_sha = clip.source_sha256 or source_sha256(clip.source_path)
    key = cache.key(
        "proxy",
        source_sha=source_sha,
        start=clip.start,
        end=clip.end,
        params={"height": target_height, "codec": "h264", "crf": 28, "preset": "veryfast"},
    )
    cached = cache.get_file("proxy", key, "proxy.mp4")
    if cached is not None:
        return str(cached)
    target = Path(tempfile.mkdtemp(prefix="edit3_proxy_")) / "proxy.mp4"
    command = [
        _ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        clip.source_path,
        "-ss", str(clip.start), "-t", str(clip.duration),
        "-vf",
        f"scale=-2:'min({target_height},ih)'",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(target),
    ]
    started = time.perf_counter()
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 or not target.is_file():
        shutil.rmtree(target.parent, ignore_errors=True)
        log.warning("proxy generation failed: %s", (result.stderr or "")[-300:])
        return None
    entry = cache.put_file(
        "proxy",
        key,
        target,
        name="proxy.mp4",
        elapsed_s=time.perf_counter() - started,
        meta={"extra": {"clip_id": clip.clip_id, "height": target_height}},
    )
    shutil.rmtree(target.parent, ignore_errors=True)
    return str(entry.root / "proxy.mp4") if entry.hit else None


# --------------------------------------------------------------------------- #
# Stage runner
# --------------------------------------------------------------------------- #


def _layout_payload(raw: Any) -> tuple[list[dict[str, Any]], Any]:
    if isinstance(raw, Mapping):
        segments = raw.get("layout_segments") or raw.get("segments") or []
        return list(segments), raw.get("detections")
    return list(raw or []), None


def _reconcile_layout(
    segments: Sequence[Mapping[str, Any]], duration: float, tolerance: float = 0.15
) -> list[dict[str, Any]]:
    """Snap frame-rounding at the clip edges without hiding real gaps/overlaps.

    The framing pipeline normalizes to a constant cadence (e.g. 17.0417s) while
    ffprobe reports 17.0587s for the same file. A small frame/mux difference at
    boundaries is rounding, not a layout bug; anything larger is left for the
    validator so the producer can fix it.
    """
    cleaned = [copy.deepcopy(dict(segment)) for segment in segments]
    if not cleaned:
        return [{"t0": 0.0, "t1": duration, "type": "blur_fit", "crops": []}]
    cleaned.sort(key=lambda segment: float(segment.get("t0", 0.0)))
    first_t0 = float(cleaned[0].get("t0", 0.0))
    if 0 < first_t0 <= tolerance:
        cleaned[0]["t0"] = 0.0
    last = cleaned[-1]
    last_t1 = float(last.get("t1", 0.0))
    if abs(last_t1 - duration) <= tolerance:
        rounded_dur = round(duration, 6)
        last["t1"] = rounded_dur
        for crop in last.get("crops") or []:
            keyframes = list(crop.get("keyframes") or [])
            deduped: list[dict[str, Any]] = []
            for frame in keyframes:
                ft = float(frame.get("t", 0.0))
                if ft == last_t1 or ft > rounded_dur:
                    frame["t"] = rounded_dur
                if deduped and float(frame["t"]) <= float(deduped[-1]["t"]):
                    deduped[-1] = frame
                else:
                    deduped.append(frame)
            if keyframes:
                crop["keyframes"] = deduped
    return cleaned


def _timed(stage: str, started: float, *, compute: float = 0.0, cached: bool = False, key: str = "", note: str = "") -> StageTiming:
    return StageTiming(
        stage=stage,
        seconds=time.perf_counter() - started,
        compute_seconds=compute,
        cached=cached,
        key=key,
        note=note,
    )


def run_edit_stages(
    clip: ClipWindow,
    *,
    run_id: str | None = None,
    cache: EditCache | None = None,
    bus: EventBus | None = None,
    providers: Providers | None = None,
    style: str = "auto",
    style_overrides: Mapping[str, Any] | None = None,
    pipeline_version: str = PIPELINE_VERSION,
    emit: bool = True,
    raise_on_error: bool = False,
    cancel_token: threading.Event | None = None,
    taste_rules: Sequence[Mapping[str, Any]] | None = None,
) -> EditRunResult:
    cache = cache or edit_cache()
    bus = bus or event_bus()
    if providers is None:
        # Production default: the same vision/layout engine the framing renderer
        # uses. Tests and callers that pass Providers() explicitly keep the
        # deterministic blur_fit fallback.
        try:
            from .framing_layout import framing_layout_provider

            providers = Providers(layout=framing_layout_provider)
        except Exception as exc:  # missing OpenCV model / optional dep
            log.warning("framing layout provider unavailable (%s); using blur_fit", exc)
            providers = Providers()
    run_id = run_id or f"edit_{sha256_text(clip.clip_id + str(time.time()))[:12]}"
    result = EditRunResult(run_id=run_id, clip_id=clip.clip_id, ok=False)
    matte_executor: concurrent.futures.ThreadPoolExecutor | None = None

    def publish(stage: str, payload: Mapping[str, Any]) -> None:
        if emit:
            try:
                bus.emit(run_id, stage, dict(payload))
            except Exception:
                pass

    def fail(stage: str, message: str) -> EditRunResult:
        if matte_executor is not None:
            matte_executor.shutdown(wait=False, cancel_futures=True)
        result.errors.append(f"{stage}: {message}")
        if emit:
            emit_error(run_id, stage, message)
        if raise_on_error:
            raise EditStageError(stage, message)
        return result

    def cancelled() -> EditRunResult | None:
        if cancel_token is not None and cancel_token.is_set():
            return fail("cancelled", "preview cancelled")
        return None

    # ---------------------------------------------------------- clip_selected
    if cancel_token is not None and cancel_token.is_set():
        return fail("cancelled", "preview cancelled")
    started = time.perf_counter()
    try:
        if not Path(clip.source_path).is_file():
            return fail("clip_selected", f"source file missing: {clip.source_path}")
        sha = clip.source_sha256 or source_sha256(clip.source_path)
        clip.source_sha256 = sha
    except Exception as error:
        return fail("clip_selected", f"{type(error).__name__}: {error}")
    if clip.duration <= 0:
        # The caller owns the selected window; never probe a 40-minute source here.
        return fail("clip_selected", "end must be greater than start")
    timing = _timed("clip_selected", started)
    result.timings.append(timing)
    publish(
        "clip_selected",
        {
            "clip_id": clip.clip_id,
            "start": clip.start,
            "end": clip.end,
            "duration": clip.duration,
            "source_sha256": sha,
            "seconds": round(timing.seconds, 4),
        },
    )

    # ------------------------------------------------------------- transcribed
    started = time.perf_counter()
    from ..services.transcription import transcription_mode

    if providers.transcript:
        mode = "custom"
    elif clip.transcript and (clip.transcript.get("segments") or clip.transcript.get("words")):
        mode = "provided"
    else:
        try:
            mode = transcription_mode()
        except (RuntimeError, ValueError) as error:
            return fail("transcribed", str(error))
    transcript_key = cache.key(
        "transcript",
        source_sha=sha,
        start=clip.start,
        end=clip.end,
        params={
            "provider": mode,
            "runpod_model": os.environ.get("RUNPOD_WHISPER_MODEL", "turbo") if mode in {"runpod", "auto"} else None,
            "model": os.environ.get("WHISPER_MODEL", "turbo"),
            "compute": os.environ.get("WHISPER_COMPUTE_TYPE", "float16"),
            "vad": os.environ.get("WHISPER_VAD", "0"),
            "language": os.environ.get("WHISPER_LANGUAGE", "en"),
            "local_files_only": os.environ.get("WHISPER_LOCAL_ONLY", "0"),
            "word_timestamps": True,
            # A caller-supplied transcript (e.g. Hinglish lock from the clip
            # audio) must never reuse a cached English auto-translation.
            "provided_transcript": sha256_json(clip.transcript) if clip.transcript else None,
        },
        pipeline_version=pipeline_version,
    )
    try:
        transcript, hit = cache.get_json("transcript", transcript_key)
        if not hit:
            compute_started = time.perf_counter()
            transcript = (providers.transcript or default_transcript_provider)(
                clip, lambda message: log.debug("%s: %s", run_id, message)
            )
            if transcript is None:
                raise RuntimeError("transcript provider returned None")
            compute_seconds = time.perf_counter() - compute_started
            cache.put_json(
                "transcript",
                transcript_key,
                transcript,
                elapsed_s=compute_seconds,
                meta={
                    "source_sha256": sha,
                    "range": [clip.start, clip.end],
                    "extra": {"clip_id": clip.clip_id},
                },
            )
        else:
            compute_seconds = 0.0
    except Exception as error:
        return fail("transcribed", f"{type(error).__name__}: {error}")
    result.hashes["transcript"] = transcript_key
    timing = _timed(
        "transcribed", started, compute=compute_seconds, cached=hit, key=transcript_key
    )
    result.timings.append(timing)
    publish(
        "transcribed",
        {
            "clip_id": clip.clip_id,
            "hash": transcript_key,
            "cached": hit,
            "segments": len(transcript.get("segments") or []),
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
            "source": transcript.get("word_timing_source") or transcript.get("source") or "whisper",
        },
    )

    stop = cancelled()
    if stop is not None:
        return stop

    # ------------------------------------------------------------- layout_ready
    started = time.perf_counter()
    layout_key = cache.key(
        "layout",
        source_sha=sha,
        start=clip.start,
        end=clip.end,
        params={"policy": "grid-v1", "style": style, "preframed": bool((clip.clip_context or {}).get("preframed")),
                "niche": (clip.clip_context or {}).get("niche")},
        deps={"transcript": transcript_key},
        pipeline_version=pipeline_version,
    )
    try:
        layout_payload, hit = cache.get_json("layout", layout_key)
        if not hit:
            compute_started = time.perf_counter()
            raw = (providers.layout or default_layout_provider)(
                clip, transcript, lambda message: log.debug("%s: %s", run_id, message)
            )
            segments, detections = _layout_payload(raw)
            layout_payload = {"layout_segments": segments, "detections": detections}
            compute_seconds = time.perf_counter() - compute_started
            cache.put_json(
                "layout",
                layout_key,
                layout_payload,
                elapsed_s=compute_seconds,
                meta={
                    "source_sha256": sha,
                    "range": [clip.start, clip.end],
                    "extra": {
                        "clip_id": clip.clip_id,
                        "provenance": (raw or {}).get("provenance")
                        if isinstance(raw, Mapping)
                        else "provider",
                    },
                },
            )
        else:
            compute_seconds = 0.0
        segments = _reconcile_layout(
            layout_payload.get("layout_segments") or [], clip.duration
        )
        detections = layout_payload.get("detections")
    except Exception as error:
        return fail("layout_ready", f"{type(error).__name__}: {error}")
    result.hashes["layout"] = layout_key
    if detections is not None:
        result.hashes["detections"] = sha256_json(detections)
    timing = _timed("layout_ready", started, compute=compute_seconds, cached=hit, key=layout_key)
    result.timings.append(timing)
    publish(
        "layout_ready",
        {
            "clip_id": clip.clip_id,
            "hash": layout_key,
            "cached": hit,
            "segments": len(segments),
            "types": sorted({str(segment.get("type")) for segment in segments}),
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
        },
    )

    stop = cancelled()
    if stop is not None:
        return stop

    # Resolve style & director skills before segmentation, caption or FX work.
    # Cache the successful choice so warm runs do not spend another LLM request.
    from .director_pipeline import (
        build_context_packet_from_clip,
        plan_director_overlays,
        select_director_skills_for_clip,
    )
    from .edit_llm import select_clip_style, heuristic_style_selection

    clip_ctx = dict(getattr(clip, "clip_context", None) or {})
    effective_taste_rules: list[dict[str, Any]] = [
        dict(rule)
        for rule in (taste_rules if taste_rules is not None else clip_ctx.get("taste_rules") or [])
        if isinstance(rule, Mapping)
    ]
    brief_tier, brief_effort = _brief_tier_effort(clip_ctx)
    context_packet = build_context_packet_from_clip(
        clip.clip_id,
        words=transcript,
        layout_segments=segments,
        duration_s=clip.duration,
        clip_context=clip_ctx,
    )
    director_skills = select_director_skills_for_clip(
        context_packet,
        clip_context=clip_ctx,
        max_skills=3,
    )
    skill_names = [skill.name for skill in director_skills]

    def _call_style_selector(fn: Any) -> dict[str, str]:
        import inspect
        try:
            sig = inspect.signature(fn)
            accepts_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD or p.name in {"clip_context", "context_packet", "skills"}
                for p in sig.parameters.values()
            )
            if accepts_kw:
                return fn(
                    transcript,
                    segments,
                    clip_context=clip_ctx,
                    context_packet=context_packet,
                    skills=director_skills,
                )
        except (TypeError, ValueError):
            pass
        return fn(transcript, segments)

    style_params: dict[str, Any] = {
        "selector": "curated-director-v3",
        "skills": skill_names,
        "niche": str(clip_ctx.get("niche") or ""),
        "content_type": str(clip_ctx.get("content_type") or ""),
    }
    if clip_ctx.get("brief"):
        style_params["brief"] = sha256_json(clip_ctx["brief"])
    selection_key = cache.key(
        "style", source_sha=sha, start=clip.start, end=clip.end,
        params=style_params,
        deps={"transcript": transcript_key, "layout": layout_key},
        pipeline_version=pipeline_version,
    )
    if style == "auto":
        selection, selection_hit = cache.get_json("style", selection_key)
        if not selection_hit:
            if providers.style_selection is not None:
                selection = _call_style_selector(providers.style_selection)
            else:
                style_request_fn, _style_profile = _live_request_context(brief_tier, brief_effort)
                if style_request_fn is not None:
                    def _live_style(t, segs, **kwargs):
                        return select_clip_style(
                            t, segs, request_fn=style_request_fn, **kwargs
                        )

                    selection = _call_style_selector(_live_style)
                else:
                    selection = heuristic_style_selection(
                        transcript,
                        segments,
                        clip_context=clip_ctx,
                        context_packet=context_packet,
                        skills=director_skills,
                    )
            cache.put_json("style", selection_key, selection)
        style = selection["style"]
    else:
        selection = heuristic_style_selection(
            transcript,
            segments,
            clip_context=clip_ctx,
            context_packet=context_packet,
            skills=director_skills,
        )
        selection.update(style=style, style_reason="Explicit style requested by caller.")
    uses_depth = style in {"p2", "text-behind"}

    stop = cancelled()
    if stop is not None:
        return stop

    # -------------------------------------------------------- hero_text_ready
    # Selection is cheap and deterministic. Start the optional GPU matte work
    # immediately so it overlaps caption and FX derivation below.
    started = time.perf_counter()
    hero_key = cache.key(
        "hero_text",
        source_sha=sha,
        start=clip.start,
        end=clip.end,
        params={"selector": "provider" if providers.hero_text else "transcript-strong-word-v2", "fps": 30, "style": style},
        deps={"transcript": transcript_key, "layout": layout_key},
        pipeline_version=pipeline_version,
    )
    hero_text, hero_hit = cache.get_json("hero_text", hero_key)
    if not hero_hit:
        hero_compute_started = time.perf_counter()
        if not uses_depth:
            hero_text = []
        elif providers.hero_text is not None:
            hero_text = list(providers.hero_text(clip, transcript, segments, style))
        else:
            hero_text = select_hero_text(transcript, segments, duration=clip.duration, fps=30)
        hero_compute_seconds = time.perf_counter() - hero_compute_started
        cache.put_json(
            "hero_text", hero_key, hero_text, elapsed_s=hero_compute_seconds,
            meta={"source_sha256": sha, "range": [clip.start, clip.end], "extra": {"clip_id": clip.clip_id}},
        )
    else:
        hero_compute_seconds = 0.0
    result.hashes["hero_text"] = hero_key
    timing = _timed("hero_text_ready", started, compute=hero_compute_seconds, cached=hero_hit, key=hero_key)
    result.timings.append(timing)
    publish(
        "hero_text_ready",
        {
            "clip_id": clip.clip_id,
            "hash": hero_key,
            "cached": hero_hit,
            "items": len(hero_text),
            "edit": {"hero_text": hero_text},
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
        },
    )

    matte_started_at = time.perf_counter()
    matte_future = None
    publish(
        "matte_started",
        {"clip_id": clip.clip_id, "ranges": len(hero_text),
         "model": active_matte_model_name() if uses_depth else None,
         "skipped": not uses_depth},
    )
    if uses_depth:
        matte_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="edit-matte")
        matte_future = matte_executor.submit(
            build_matte_ranges, clip.source_path, requested_matte_ranges(hero_text), segments,
            clip_start=clip.start, source_sha=sha, cache=cache, fps=30,
        )

    stop = cancelled()
    if stop is not None:
        return stop

    # ---------------------------------------------------------- captions_ready
    started = time.perf_counter()
    captions_key = cache.key(
        "captions",
        source_sha=sha,
        start=clip.start,
        end=clip.end,
        params={
            "grouping_version": "phrase-safe-v4",
            "max_words": MAX_CAPTION_WORDS,
            "min_display_s": MIN_CAPTION_DISPLAY_S,
            "style": style,
        },
        deps={"transcript": transcript_key, "layout": layout_key},
        pipeline_version=pipeline_version,
    )
    try:
        captions, hit = cache.get_json("captions", captions_key)
        if not hit:
            compute_started = time.perf_counter()
            captions = (providers.captions or default_captions_provider)(
                clip, transcript, style
            )
            if providers.captions is None and clip.source_path and Path(clip.source_path).is_file():
                try:
                    from backend.captioning.baked_text import (
                        analyze_baked_text_zones,
                        resolve_edit_captions_for_baked_text,
                    )

                    collision = analyze_baked_text_zones(
                        clip.source_path,
                        t_start=float(clip.start),
                        t_end=float(clip.end),
                        layout_segments=segments,
                        detections=detections,
                    )
                    captions = resolve_edit_captions_for_baked_text(
                        captions, collision, allow_suppress=False
                    )
                except Exception as exc:  # pragma: no cover - defensive CV fallback
                    log.debug("Baked text collision check skipped for %s: %s", clip.clip_id, exc)
            compute_seconds = time.perf_counter() - compute_started
            cache.put_json(
                "captions",
                captions_key,
                captions,
                elapsed_s=compute_seconds,
                meta={
                    "source_sha256": sha,
                    "range": [clip.start, clip.end],
                    "extra": {"clip_id": clip.clip_id, "groups": len(captions)},
                },
            )
        else:
            compute_seconds = 0.0
    except Exception as error:
        return fail("captions_ready", f"{type(error).__name__}: {error}")
    result.hashes["captions"] = captions_key
    timing = _timed("captions_ready", started, compute=compute_seconds, cached=hit, key=captions_key)
    result.timings.append(timing)
    publish(
        "captions_ready",
        {
            "clip_id": clip.clip_id,
            "hash": captions_key,
            "cached": hit,
            "groups": len(captions),
            "words": sum(len(group.get("words") or []) for group in captions),
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
        },
    )

    stop = cancelled()
    if stop is not None:
        return stop

    # ---------------------------------------------------------------- fx_ready
    started = time.perf_counter()
    fx_params: dict[str, Any] = {
        "style": style,
        "seed": "clip",
        "fx_version": "director-v3",
        "style_overrides": style_overrides,
    }
    if clip_ctx.get("brief"):
        fx_params["brief"] = sha256_json(clip_ctx["brief"])
    fx_key = cache.key(
        "fx",
        source_sha=sha,
        start=clip.start,
        end=clip.end,
        params=fx_params,
        deps={"layout": layout_key, "captions": captions_key},
        pipeline_version=pipeline_version,
    )
    try:
        fx_payload, hit = cache.get_json("fx", fx_key)
        if not hit:
            compute_started = time.perf_counter()
            base_document = {
                "clip_id": clip.clip_id,
                "duration": clip.duration,
                "layout_segments": segments,
                "meta": {"style_overrides": style_overrides},
            }
            fx_payload = (providers.fx or default_fx_provider)(
                clip, base_document, captions, style
            )
            compute_seconds = time.perf_counter() - compute_started
            fx_payload = {
                "fx": list(fx_payload.get("fx") or []),
                "sfx": list(fx_payload.get("sfx") or []),
            }
            cache.put_json(
                "fx",
                fx_key,
                fx_payload,
                elapsed_s=compute_seconds,
                meta={
                    "source_sha256": sha,
                    "range": [clip.start, clip.end],
                    "extra": {"clip_id": clip.clip_id, "style": style},
                },
            )
        else:
            compute_seconds = 0.0
    except Exception as error:
        return fail("fx_ready", f"{type(error).__name__}: {error}")
    result.hashes["fx"] = fx_key
    timing = _timed("fx_ready", started, compute=compute_seconds, cached=hit, key=fx_key)
    result.timings.append(timing)
    publish(
        "fx_ready",
        {
            "clip_id": clip.clip_id,
            "hash": fx_key,
            "cached": hit,
            "fx": len(fx_payload.get("fx") or []),
            "sfx": len(fx_payload.get("sfx") or []),
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
        },
    )

    # Overlap proxy transcode with asynchronous matting before joining matte_future.
    proxy_path = ensure_proxy(clip, cache) if clip.source_path else None

    # ------------------------------------------------------------- matte_ready
    try:
        if matte_future is None:
            matte_ranges, matte_key, matte_hit = [], sha256_text(f"matte-skipped:{style}"), False
        else:
            matte_ranges, matte_key, matte_hit = matte_future.result()
    except Exception as error:
        matte_executor.shutdown(wait=False, cancel_futures=True)
        matte_key = sha256_text(f"matte-failed:{sha}:{hero_key}")
        matte_hit = False
        matte_ranges = [
            {
                "t0": float(item["t0"]),
                "t1": float(item["t1"]),
                "enabled": False,
                "qc": {
                    "accepted": False,
                    "reason": f"worker_error:{type(error).__name__}",
                    "sampled_frames": 0,
                    "processing_seconds": 0.0,
                },
            }
            for item in requested_matte_ranges(hero_text)
        ]
        log.warning("%s: matte worker failed closed: %s", run_id, error)
    if matte_executor is not None:
        matte_executor.shutdown(wait=True)
    matte_executor = None
    for item in matte_ranges:
        if item.get("enabled") and item.get("proxy_path") and item.get("content_hash"):
            item["proxy_path"] = (
                f"/api/v1/edit/matte/{item['content_hash']}/{Path(str(item['proxy_path'])).name}"
            )
    try:
        from composer.style import load_style
        tb_cfg = load_style(style, style_overrides).get("text_behind") or {}
        max_occ = min(0.40, float(tb_cfg.get("max_occlusion", 0.40) or 0.40))
        cfg_size = int((tb_cfg.get("font") or {}).get("size", 360) or 360)
    except Exception:
        max_occ, cfg_size = 0.40, 360
    hero_text = apply_occlusion_gate(
        hero_text, matte_ranges, max_occlusion=max_occ, configured_size=cfg_size, cache=cache
    )
    if style == "p2":
        # Persist the foreground fallback so browser preview and final agree.
        for hero in hero_text:
            if hero.get("enabled", True):
                continue
            t = float(hero["t0"])
            dur = min(.3, float(hero["t1"]) - t)
            if dur < .08 or any(t < float(f["t"]) + float(f["dur"]) and float(f["t"]) < t + dur for f in fx_payload["fx"]):
                continue
            fx_payload["fx"].append({"t": t, "dur": dur, "type": "punch_zoom", "intensity": .35, "seed": 0})
            fx_payload["sfx"].append({"t": t, "id": "whoosh", "lufs": -22})
        fx_payload["fx"].sort(key=lambda f: f["t"])
        fx_payload["sfx"].sort(key=lambda f: f["t"])
    result.hashes["matte"] = matte_key
    matte_compute = sum(float((item.get("qc") or {}).get("processing_seconds", 0.0)) for item in matte_ranges)
    timing = _timed("matte_ready", matte_started_at, compute=matte_compute, cached=matte_hit, key=matte_key)
    result.timings.append(timing)
    publish(
        "matte_ready",
        {
            "clip_id": clip.clip_id,
            "hash": matte_key,
            "cached": matte_hit,
            "accepted": sum(1 for item in matte_ranges if item.get("enabled")),
            "skipped": sum(1 for item in matte_ranges if not item.get("enabled")),
            "edit": {"matte_ranges": matte_ranges, "hero_text": hero_text},
            "seconds": round(timing.seconds, 4),
            "compute_seconds": round(timing.compute_seconds, 4),
        },
    )

    stop = cancelled()
    if stop is not None:
        return stop

    # ----------------------------------------------------------- preview_ready
    started = time.perf_counter()
    resolved_overrides = dict(style_overrides) if style_overrides else {}
    from . import faceless, th1, th2, th3
    brief = clip_ctx.get("brief")
    edit_enabled = clip_ctx.get("enable_editing") is not False
    use_th1 = th1.requested(brief) and edit_enabled
    use_th2 = (not use_th1) and th2.requested(brief, style) and edit_enabled
    use_th3 = (not use_th1 and not use_th2) and th3.requested(brief, style) and edit_enabled
    use_faceless = (not use_th1 and not use_th2 and not use_th3) and faceless.requested(brief, style) and edit_enabled
    use_skill = use_th1 or use_th2 or use_th3 or use_faceless
    cutaways = brief_cutaways(brief, clip.duration)
    if cutaways:
        # The single place a document carries b-roll: the renderer reads this
        # key (Remotion) and other engines simply ignore it.
        resolved_overrides["broll_cutaways"] = cutaways
    if skill_names and "director_skills" not in resolved_overrides:
        resolved_overrides["director_skills"] = list(skill_names)
    # Preserve selection context for the motion design template resolver
    # (e.g. content_type explainer / niche product pitch -> nightfall).
    if clip_ctx.get("content_type") and "content_type" not in resolved_overrides:
        resolved_overrides["content_type"] = str(clip_ctx.get("content_type"))
    if clip_ctx.get("niche") and "niche" not in resolved_overrides:
        resolved_overrides["niche"] = str(clip_ctx.get("niche"))
    if brief is not None and "brief" not in resolved_overrides:
        resolved_overrides["brief"] = brief
    hero_win = [
        (float(item.get("t0", 0.0)), float(item.get("t1", 0.0)))
        for item in hero_text
        if item.get("enabled", True)
    ]
    planned_overlays: list[dict[str, Any]] = []

    # Two-pass story -> word-anchored catalog graphic direction. The heuristic
    # and the DeepSeek 1214 pass share one deterministic validator, so the
    # cached payload and warm runs are identical.
    graphics_payload: dict[str, Any] = {
        "source": "skipped",
        "beats": [],
        "graphics": [],
        "skipped": [],
        "errors": [],
    }
    graphics_key: str | None = None
    if not use_skill and clip_ctx.get("enable_editing") is not False:
        from .graphic_direction import (
            GRAPHIC_DIRECTION_VERSION,
            build_direction_context,
            plan_graphics_for_clip,
            resolve_direction_request_fn,
        )
        from .story_beats import build_story_beats, numbered_words

        brief_raw = clip_ctx.get("brief") if isinstance(clip_ctx.get("brief"), Mapping) else None
        density = resolved_overrides.get("graphics_density")
        graphics_params: dict[str, Any] = {
            "version": GRAPHIC_DIRECTION_VERSION,
            "selector": "provider" if providers.graphics is not None else "story-direction",
            "style": style,
            "density": density,
        }
        if brief_raw:
            graphics_params["brief"] = sha256_json(brief_raw)
        graphics_key = cache.key(
            "graphics",
            source_sha=sha,
            start=clip.start,
            end=clip.end,
            params=graphics_params,
            deps={
                "transcript": transcript_key,
                "layout": layout_key,
                "captions": captions_key,
            },
            pipeline_version=pipeline_version,
        )
        try:
            cached_graphics, graphics_hit = cache.get_json("graphics", graphics_key)
        except Exception:
            cached_graphics, graphics_hit = None, False
        if not graphics_hit or not isinstance(cached_graphics, Mapping):
            graphics_started = time.perf_counter()
            try:
                hero_windows_for_graphics = [
                    (float(item.get("t0", 0.0)), float(item.get("t1", 0.0)))
                    for item in hero_text
                    if item.get("enabled", True)
                ]
                if providers.graphics is not None:
                    words = numbered_words(transcript, captions, duration=clip.duration)
                    beats = build_story_beats(words, clip.duration)
                    graphics_context = build_direction_context(
                        words=words,
                        beats=beats,
                        duration=clip.duration,
                        layout_segments=segments,
                        brief=brief_raw,
                        hero_windows=hero_windows_for_graphics,
                        density=density,
                    )
                    raw_plan = providers.graphics(graphics_context)
                    if not isinstance(raw_plan, Mapping):
                        raise TypeError("graphics provider must return a mapping")
                    cached_graphics = {
                        "version": str(raw_plan.get("version") or GRAPHIC_DIRECTION_VERSION),
                        "source": str(raw_plan.get("source") or "provider"),
                        "beats": list(raw_plan.get("beats") or []),
                        "graphics": list(raw_plan.get("graphics") or []),
                        "skipped": list(raw_plan.get("skipped") or []),
                        "errors": list(raw_plan.get("errors") or []),
                    }
                else:
                    cached_graphics = plan_graphics_for_clip(
                        transcript,
                        captions=captions,
                        layout_segments=segments,
                        duration=clip.duration,
                        brief=brief_raw,
                        request_fn=resolve_direction_request_fn(clip_ctx),
                        hero_windows=hero_windows_for_graphics,
                        density=density,
                    )
                cache.put_json(
                    "graphics",
                    graphics_key,
                    dict(cached_graphics),
                    elapsed_s=time.perf_counter() - graphics_started,
                    meta={
                        "source_sha256": sha,
                        "range": [clip.start, clip.end],
                        "extra": {
                            "clip_id": clip.clip_id,
                            "source": cached_graphics.get("source"),
                            "cues": len(cached_graphics.get("graphics") or []),
                        },
                    },
                )
            except Exception as graphics_error:  # direction must never fail the edit
                log.warning("%s: graphic direction skipped (%s)", run_id, graphics_error)
                cached_graphics = {
                    "source": "error",
                    "beats": [],
                    "graphics": [],
                    "skipped": [],
                    "errors": [f"{type(graphics_error).__name__}: {graphics_error}"],
                }
        graphics_payload = dict(cached_graphics or {})
        result.hashes["graphics"] = graphics_key
        if graphics_payload.get("beats"):
            resolved_overrides["story_beats"] = list(graphics_payload["beats"])
        if graphics_payload.get("graphics"):
            resolved_overrides["graphics"] = list(graphics_payload["graphics"])
            resolved_overrides["graphics_source"] = str(graphics_payload.get("source") or "heuristic")

    if not use_skill and "director_overlays" not in resolved_overrides and clip_ctx.get("enable_editing") is not False:
        try:
            from composer.style import load_style as _load_style_cfg

            active_style_cfg = _load_style_cfg(style, resolved_overrides)
            planned_overlays = plan_director_overlays(
                context_packet,
                director_skills,
                captions,
                active_style_cfg,
                clip_context=clip_ctx,
                duration_s=clip.duration,
                hero_windows=hero_win,
                layout_segments=segments,
            )
            if planned_overlays:
                resolved_overrides["director_overlays"] = planned_overlays
        except Exception as exc:
            log.debug("%s: director overlay planning skipped (%s)", run_id, exc)

    # ---- D2 story-beat direction (Go/DeepSeek, cached per content/brief) ----
    # This is the real Edit path: extract beats first, propose feasible
    # graphics, validate evidence/units/negation/anchors/mouth/matte, repair
    # once or simplify to plain speaker footage, and apply learned taste rules.
    director_decisions: list[dict[str, Any]] = []
    director_beats: list[dict[str, Any]] = []
    director_receipt: dict[str, Any] = {}
    director_doc: dict[str, Any] | None = None
    director_hit = False
    if not use_skill and clip_ctx.get("enable_editing") is not False:
        director_base = {
            "style": style,
            "clip_id": clip.clip_id,
            "fps": 30,
            "size": [1080, 1920],
            "duration": clip.duration,
            "source": {
                "path": clip.source_path,
                "sha256": sha,
                **({"proxy_path": proxy_path} if proxy_path else {}),
            },
            "layout_segments": segments,
            "captions": captions,
            "matte_ranges": matte_ranges,
            "hero_text": hero_text,
            "fx": fx_payload.get("fx") or [],
            "sfx": fx_payload.get("sfx") or [],
            "meta": {
                "schema_version": EDIT_SCHEMA_VERSION,
                "niche": selection["niche"],
                "style_reason": selection["style_reason"],
                **({"style_overrides": resolved_overrides} if resolved_overrides else {}),
            },
        }
        injected_request_fn = providers.director_request_fn
        live_request_fn, live_profile = (None, None)
        if injected_request_fn is None:
            live_request_fn, live_profile = _live_request_context(brief_tier, brief_effort)
        director_model_hint = (
            live_profile.model
            if live_profile is not None
            else ("injected" if injected_request_fn is not None else "heuristic")
        )
        director_params: dict[str, Any] = {
            "selector": "story-beats-v1",
            "model": director_model_hint,
            "tier": brief_tier,
            "effort": brief_effort,
            "fps": 30,
            "brief": sha256_json(brief) if brief else None,
            "taste_rules": sha256_json(effective_taste_rules) if effective_taste_rules else None,
            "owned_assets": sorted(
                str(item.get("asset_id") or "")
                for item in (brief or {}).get("broll") or []
                if isinstance(item, Mapping) and item.get("asset_id")
            ) if isinstance(brief, Mapping) else [],
            "has_face_boxes": bool(_coerce_boxes(clip_ctx.get("face_boxes"))),
            "has_mouth_boxes": bool(_coerce_boxes(clip_ctx.get("mouth_boxes"))),
        }
        director_key = cache.key(
            "director",
            source_sha=sha,
            start=clip.start,
            end=clip.end,
            params=director_params,
            deps={
                "transcript": transcript_key,
                "layout": layout_key,
                "captions": captions_key,
                "fx": fx_key,
                "hero_text": hero_key,
                "matte": matte_key,
            },
            pipeline_version=pipeline_version,
        )
        cached_director, director_hit = cache.get_json("director", director_key)
        if director_hit and isinstance(cached_director, Mapping):
            director_doc = copy.deepcopy(cached_director.get("document"))
            director_beats = list(cached_director.get("beats") or [])
            director_decisions = list(cached_director.get("decisions") or [])
            director_receipt = dict(cached_director.get("receipt") or {})
        else:
            try:
                from .edit_director_v2 import direct_edit_v2

                director_started = time.perf_counter()
                face_boxes = _coerce_boxes(clip_ctx.get("face_boxes"))
                mouth_boxes = _coerce_boxes(clip_ctx.get("mouth_boxes"))
                if detections is not None:
                    face_boxes = face_boxes or _coerce_boxes(
                        [{"face_box": d.get("face_box")} for d in detections if isinstance(d, Mapping) and d.get("face_box")]
                        if isinstance(detections, list)
                        else detections.get("face_box") if isinstance(detections, Mapping) else []
                    )
                    mouth_boxes = mouth_boxes or _coerce_boxes(
                        [{"mouth_box": d.get("mouth_box")} for d in detections if isinstance(d, Mapping) and d.get("mouth_box")]
                        if isinstance(detections, list)
                        else detections.get("mouth_box") if isinstance(detections, Mapping) else []
                    )
                owned_assets = tuple(director_params["owned_assets"])
                updated_doc, director_beats, director_decisions, director_receipt = direct_edit_v2(
                    director_base,
                    transcript=transcript,
                    owned_assets=owned_assets,
                    face_boxes=face_boxes,
                    mouth_boxes=mouth_boxes,
                    taste_rules=effective_taste_rules,
                    tier=brief_tier,
                    effort=brief_effort,
                    request_fn=injected_request_fn or live_request_fn,
                    brief=brief if isinstance(brief, Mapping) else None,
                )
                director_doc = updated_doc
                cache.put_json(
                    "director",
                    director_key,
                    {
                        "document": director_doc,
                        "beats": director_beats,
                        "decisions": director_decisions,
                        "receipt": director_receipt,
                    },
                    elapsed_s=time.perf_counter() - director_started,
                    meta={
                        "source_sha256": sha,
                        "range": [clip.start, clip.end],
                        "extra": {"clip_id": clip.clip_id, "model": director_receipt.get("model")},
                    },
                )
            except Exception as exc:
                log.warning("%s: D2 director failed closed to heuristic overlays (%s)", run_id, exc)
                director_receipt = {"model": "heuristic", "error": f"{type(exc).__name__}: {exc}"}

        if director_doc is not None:
            # Taste rules may have edited captions/fx; carry them forward.
            captions = list(director_doc.get("captions") or captions)
            fx_payload["fx"] = list(director_doc.get("fx") or fx_payload.get("fx") or [])
            fx_payload["sfx"] = list(director_doc.get("sfx") or fx_payload.get("sfx") or [])
            doc_overrides = (director_doc.get("meta") or {}).get("style_overrides")
            if isinstance(doc_overrides, Mapping):
                resolved_overrides = {**resolved_overrides, **dict(doc_overrides)}
        if "director_overlays" not in (style_overrides or {}) and director_decisions:
            try:
                from .edit_director_v2 import decision_overlays

                merged = decision_overlays(
                    director_decisions,
                    director_beats,
                    base_overlays=planned_overlays,
                    hero_windows=hero_win,
                    duration=clip.duration,
                )
                if merged:
                    resolved_overrides["director_overlays"] = merged
                else:
                    resolved_overrides.pop("director_overlays", None)
            except Exception as exc:
                log.debug("%s: decision overlay mapping skipped (%s)", run_id, exc)
        if director_decisions or director_receipt:
            resolved_overrides["director_decisions"] = director_decisions
            # Document content must be byte-identical on warm cache runs, so
            # cache-hit telemetry stays out of the document receipt.
            resolved_overrides["director_receipt"] = {
                **director_receipt,
                "tier": brief_tier,
                "effort": brief_effort,
            }
            backdrops = [
                dict(d) for d in director_decisions if str(d.get("kind") or "") == "backdrop"
            ]
            if backdrops:
                resolved_overrides["director_backdrops"] = backdrops

    document = {
        "style": style,
        "clip_id": clip.clip_id,
        "fps": 30,
        "size": [1080, 1920],
        "duration": clip.duration,
        "source": {
            "path": clip.source_path,
            "sha256": sha,
            **({"proxy_path": proxy_path} if proxy_path else {}),
        },
        "layout_segments": segments,
        "captions": captions,
        "matte_ranges": matte_ranges,
        "hero_text": hero_text,
        "fx": fx_payload.get("fx") or [],
        "sfx": fx_payload.get("sfx") or [],
        "meta": {
            "schema_version": EDIT_SCHEMA_VERSION,
            "niche": selection["niche"],
            "style_reason": selection["style_reason"],
            **({"style_overrides": resolved_overrides} if resolved_overrides else {}),
            "hashes": {
                "transcript": transcript_key,
                "detections": result.hashes.get("detections"),
                "layout": layout_key,
                "render": None,
            },
        },
    }
    saved_look = clip_ctx.get("saved_look")
    if isinstance(saved_look, Mapping):
        try:
            from ..services.edit_preferences import apply_look_to_document

            document = apply_look_to_document(document, saved_look, overwrite=True)
        except Exception as exc:
            log.debug("%s: saved look apply skipped (%s)", run_id, exc)
    if use_th1:
        try:
            caller = providers.director_request_fn or _live_request_context(brief_tier, brief_effort)[0]
            document = th1.direct(document, _transcript_words(transcript), brief, caller, providers.th1_media_job)
        except Exception as exc:
            log.warning("%s: TH1 plan failed: %s", run_id, type(exc).__name__)
            return fail("preview_ready", "TH1 requires a valid timed plan and approved assets")
    elif use_th2:
        try:
            caller = providers.director_request_fn or _live_request_context(brief_tier, brief_effort)[0]
            document = th2.direct(document, _transcript_words(transcript), brief, caller)
        except Exception as exc:
            log.warning("%s: TH2 plan failed: %s", run_id, type(exc).__name__)
            return fail("preview_ready", f"TH2 requires valid timed speech: {exc}")
    elif use_th3:
        try:
            caller = providers.director_request_fn or _live_request_context(brief_tier, brief_effort)[0]
            document = th3.direct(document, _transcript_words(transcript), brief, caller)
        except Exception as exc:
            log.warning("%s: TH3 plan failed: %s", run_id, type(exc).__name__)
            return fail("preview_ready", f"TH3 requires valid timed speech: {exc}")
    elif use_faceless:
        try:
            caller = providers.director_request_fn or _live_request_context(brief_tier, brief_effort)[0]
            document = faceless.direct(document, _transcript_words(transcript), brief, caller)
        except Exception as exc:
            log.warning("%s: Faceless plan failed: %s", run_id, type(exc).__name__)
            return fail("preview_ready", f"Faceless requires valid timed speech: {exc}")
    else:
        try:
            from .design_system import apply_motion_design

            motion_beats = (
                resolved_overrides.get("story_beats")
                or graphics_payload.get("beats")
                or []
            )
            document = apply_motion_design(
                document,
                transcript=transcript,
                captions=captions,
                beats=motion_beats,
                style=style,
                hook_text=clip_ctx.get("hook_text"),
            )
            # Regrouping must preserve a director-selected uniform caption lane.
            if effective_taste_rules and director_doc:
                lanes = {c.get("y_pct") for c in director_doc.get("captions", [])}
                if len(lanes) == 1 and None not in lanes:
                    lane = lanes.pop()
                    for caption in document.get("captions", []):
                        caption["y_pct"] = lane
            captions = list(document.get("captions") or captions)
        except Exception as exc:
            log.warning("%s: motion design skipped (%s)", run_id, exc)
    # Pydantic rejects null hashes for optional fields? They are Optional[str],
    # so drop None values to keep the document canonical.
    document["meta"]["hashes"] = {
        key: value for key, value in document["meta"]["hashes"].items() if value
    }
    try:
        parsed = parse_edit_document(document, source=f"run:{run_id}")
        document = parsed.model_dump(mode="json")
    except EditValidationError as error:
        return fail("preview_ready", "; ".join(error.errors))

    try:
        preview_key = cache.key(
            "preview",
            source_sha=sha,
            start=clip.start,
            end=clip.end,
            params={"schema_version": EDIT_SCHEMA_VERSION, "proxy_height": 540},
            deps={"edit": sha256_json(document)},
            pipeline_version=pipeline_version,
        )
        entry = cache.get("preview", preview_key)
        if entry.hit:
            preview_path = str(entry.file("edit.json"))
            hit = True
        else:
            entry = cache.put(
                "preview",
                preview_key,
                json_data=document,
                json_name="edit.json",
                elapsed_s=time.perf_counter() - started,
                meta={
                    "source_sha256": sha,
                    "range": [clip.start, clip.end],
                    "extra": {"clip_id": clip.clip_id, "proxy_path": proxy_path},
                },
            )
            preview_path = str(entry.file("edit.json") or entry.root / "edit.json")
            hit = False
    except Exception as error:
        return fail("preview_ready", f"{type(error).__name__}: {error}")
    result.hashes["preview"] = preview_key
    timing = _timed("preview_ready", started, cached=hit, key=preview_key, note="proxy+edit.json")
    result.timings.append(timing)
    from .render_policy import edit_render_engine, remotion_enabled

    engine = "remotion" if remotion_enabled(bool(brief)) else edit_render_engine()
    motion_cues = (
        ((document.get("meta") or {}).get("style_overrides") or {}).get("motion_cues") or []
    )
    publish(
        "preview_ready",
        {
            "clip_id": clip.clip_id,
            "hash": preview_key,
            "cached": hit,
            "edit_path": preview_path,
            "proxy_path": proxy_path,
            "duration": clip.duration,
            "captions": len(captions),
            "hero_text": sum(1 for item in hero_text if item.get("enabled")),
            "fx": len(document["fx"]),
            "graphics": len(graphics_payload.get("graphics") or []),
            "story_beats": len(graphics_payload.get("beats") or []),
            "graphics_source": graphics_payload.get("source"),
            "motion_templates": len(motion_cues),
            "render_engine": engine,
            "broll_cutaways": len(cutaways),
            "seconds": round(timing.seconds, 4),
        },
    )

    result.ok = True
    result.document = document
    result.preview_path = preview_path
    result.proxy_path = proxy_path
    result.director_skills = list(skill_names)
    return result


__all__ = [
    "ClipWindow",
    "EditRunResult",
    "EditStageError",
    "Providers",
    "StageTiming",
    "apply_brief_cutaways",
    "brief_cutaways",
    "default_captions_provider",
    "default_fx_provider",
    "default_layout_provider",
    "default_transcript_provider",
    "ensure_proxy",
    "run_edit_stages",
]
