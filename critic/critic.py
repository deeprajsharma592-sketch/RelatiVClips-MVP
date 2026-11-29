"""The critic: six frames + EDL + transcript + story plan -> validated Critique.

This is the decisive stage. It does not score for a beauty contest; it either
approves the render or hands the editor an executable fix. The model is a
vision model on the judge config (DeepSeek V4.1 Flash by default, reasoning
effort ``low``), so the same code works against any OpenAI-compatible endpoint.

Failure policy, in order: parse and validate; on any error retry once with the
validator's exact messages; if it still fails, return ``verdict="reject"`` with
``error``. Nothing here ever raises into the pipeline.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import engine_config
from composer import media
from schemas import db

from .schema import (
    error_critique,
    normalize_critique,
    validate_critique,
    weighted_score,
)

PROMPT_VERSION = "v1"
MAX_ATTEMPTS = 2
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
FRAME_WIDTH = 512


@dataclass
class CritiqueAttempt:
    number: int
    ok: bool
    errors: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "ok": self.ok,
            "errors": self.errors,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "latency_s": round(self.latency_s, 2),
        }


@dataclass
class CritiqueResult:
    ok: bool
    critique: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)
    attempts: list[CritiqueAttempt] = field(default_factory=list)
    model: str = ""
    prompt_version: str = PROMPT_VERSION
    mock: bool = False
    frames: list[dict[str, Any]] = field(default_factory=list)
    wall_s: float = 0.0

    @property
    def verdict(self) -> str:
        return str((self.critique or {}).get("verdict") or "reject")

    @property
    def weighted(self) -> float:
        return weighted_score((self.critique or {}).get("scores"))

    @property
    def prompt_tokens(self) -> int:
        return sum(a.prompt_tokens for a in self.attempts)

    @property
    def completion_tokens(self) -> int:
        return sum(a.completion_tokens for a in self.attempts)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def latency_s(self) -> float:
        return round(sum(a.latency_s for a in self.attempts), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "verdict": self.verdict,
            "critique": self.critique,
            "errors": self.errors,
            "attempts": [a.to_dict() for a in self.attempts],
            "model": self.model,
            "prompt_version": self.prompt_version,
            "mock": self.mock,
            "frames": self.frames,
            "tokens": {
                "prompt": self.prompt_tokens,
                "completion": self.completion_tokens,
                "total": self.total_tokens,
            },
            "latency_s": self.latency_s,
            "wall_s": round(self.wall_s, 3),
            "weighted_score": self.weighted,
        }


def prompt_version() -> str:
    return engine_config.env("EDIT_CRITIC_PROMPT_VERSION", default=PROMPT_VERSION)


def load_system_prompt(version: str | None = None) -> str:
    path = PROMPTS_DIR / (version or prompt_version()) / "system.md"
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Frames and prompt
# --------------------------------------------------------------------------- #


def _compact_story_plan(story_plan: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(story_plan, Mapping):
        return {}
    return {
        "clip_id": story_plan.get("clip_id"),
        "duration_s": story_plan.get("duration_s"),
        "segments": story_plan.get("segments"),
        "callbacks": story_plan.get("callbacks") or [],
    }


def build_messages(
    frame_set: Any,
    edl: Mapping[str, Any],
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
    story_plan: Mapping[str, Any] | None,
    *,
    clip_id: str,
    duration_s: float,
    system_prompt: str,
    repairs: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    header = [
        f"Clip: {clip_id}",
        f"Duration: {duration_s:.2f}s",
        "",
        "The six frames below are in this order; transcript text is what is heard near each.",
        frame_set.as_prompt_lines(),
        "",
        "STORY PLAN (what this clip is supposed to say):",
        json.dumps(_compact_story_plan(story_plan), indent=2, ensure_ascii=False, default=str),
        "",
        "EDL (what the editor claims to have done):",
        json.dumps(edl, indent=2, ensure_ascii=False, default=str),
        "",
    ]
    if repairs:
        header.extend(
            [
                "Your previous critique was rejected by the validator. Fix exactly these problems",
                "and return the JSON object only:",
                *[f"- {problem}" for problem in repairs],
                "",
            ]
        )
    header.append(
        "Decide: approve only if no blocker and weighted >= 8.0. Otherwise refine with at most "
        f"{3} executable instructions, or reject with a re_cut for the next window. "
        "Return the JSON object only."
    )

    content: list[dict[str, Any]] = [{"type": "text", "text": "\n".join(header)}]
    for frame in frame_set.frames:
        content.append({"type": "text", "text": f"frame at {frame.ts:.2f}s ({frame.label})"})
        content.append({"type": "image_url", "image_url": {"url": frame.data_url()}})
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]


def _mock_critique(
    edl: Mapping[str, Any], *, clip_id: str, duration_s: float
) -> dict[str, Any]:
    """Canned but contract-shaped critique so mock runs never hit the wire."""
    effects = [e for e in (edl.get("effects") or []) if isinstance(e, Mapping)]
    captions = [e for e in effects if e.get("type") == "caption_style"]
    hook_effects = [
        e for e in effects if float(e.get("start", 0) or 0) < 1.6 and e.get("type") != "caption_style"
    ]
    scores = {
        "hook": 8 if hook_effects else 5,
        "story": 8 if effects else 4,
        "readability": 9 if captions else 4,
        "technical": 8 if effects else 5,
    }
    defects: list[dict[str, Any]] = []
    instructions: list[dict[str, Any]] = []
    if not captions:
        defects.append(
            {
                "ts": round(max(0.3, duration_s * 0.25), 2),
                "kind": "caption",
                "severity": "blocker",
                "evidence": "mock: the EDL has no caption_style effect, so the frame carries no readable text",
                "fix": "Add a caption_style block covering the spoken line.",
            }
        )
        instructions.append(
            {
                "action": "re_edit",
                "target": "caption",
                "params": {"add": "caption_style"},
                "why": "a silent, uncaptioned frame loses the viewer in the first second",
            }
        )
    critique = normalize_critique(
        {
            "verdict": "approve" if not defects else "refine",
            "scores": scores,
            "defects": defects,
            "instructions": instructions,
            "editor_note": "" if not defects else "Add captions on the spoken line; keep them clear of faces.",
        }
    )
    critique["clip_id"] = clip_id
    return critique


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #


def _record_tokens(
    session: Any,
    *,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    version: str,
    attempt: int,
    ok: bool,
    mock_flag: bool,
) -> None:
    def write(s):
        db.log_token_usage(
            s,
            stage="critic",
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            prompt_version=version,
            attempt=attempt,
            ok=ok,
            mock=mock_flag,
        )

    try:
        if session is not None:
            write(session)
        else:
            with db.session_scope() as own:
                write(own)
    except Exception:  # logging must never lose a critique
        pass


def record_run_memory(
    critique: Mapping[str, Any] | None,
    *,
    clip_id: str,
    model: str,
    prompt_version_value: str,
    mock: bool,
    tokens: int,
    latency_s: float,
) -> None:
    """Append one JSONL line to the run memory (``data/renders/critic_memory.jsonl``).

    This is the durable "what did the critic see and say" log a human reads
    after a bad run; it is not the training set (that is the judgments table).
    """
    if not critique:
        return
    try:
        path = Path(engine_config.settings().renders_dir) / "critic_memory.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "ts": time.time(),
            "clip_id": clip_id,
            "verdict": critique.get("verdict"),
            "weighted_score": critique.get("weighted_score"),
            "scores": critique.get("scores"),
            "model": model,
            "prompt_version": prompt_version_value,
            "mock": mock,
            "tokens": tokens,
            "latency_s": round(latency_s, 3),
            "critique": critique,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# The public entry point
# --------------------------------------------------------------------------- #


def critique(
    mp4_path: str | Path,
    edl: Mapping[str, Any],
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    story_plan: Mapping[str, Any] | None = None,
    *,
    clip_id: str | None = None,
    duration_s: float | None = None,
    frames_dir: str | Path | None = None,
    client: Any | None = None,
    session: Any | None = None,
    use_mock: bool | None = None,
    temperature: float | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    keep_frames: bool = False,
) -> CritiqueResult:
    """Critique one rendered clip. Never raises; failures become ``reject``."""
    started = time.monotonic()
    version = prompt_version()
    mp4 = Path(mp4_path)
    resolved_clip = clip_id or str(edl.get("clip_id") or "clip")
    is_mock = engine_config.mock_mode("judge") if use_mock is None else bool(use_mock)
    temp = (
        float(engine_config.env_float("EDIT_CRITIC_TEMPERATURE", 0.0))
        if temperature is None
        else float(temperature)
    )

    def _reject(error: str, *, attempts=None, model="", frames=None) -> CritiqueResult:
        result = CritiqueResult(
            ok=False,
            critique=error_critique(error),
            errors=[error],
            attempts=list(attempts or []),
            model=model,
            prompt_version=version,
            mock=is_mock,
            frames=list(frames or []),
            wall_s=time.monotonic() - started,
        )
        record_run_memory(
            result.critique,
            clip_id=resolved_clip,
            model=model,
            prompt_version_value=version,
            mock=is_mock,
            tokens=result.total_tokens,
            latency_s=result.wall_s,
        )
        return result

    if not mp4.exists():
        return _reject(f"render not found: {mp4}")

    if duration_s is None:
        try:
            duration_s = media.duration_s(mp4)
        except media.MediaError as exc:
            return _reject(str(exc))

    if is_mock and client is None:
        frame_meta: list[dict[str, Any]] = []
        critique_doc = _mock_critique(edl, clip_id=resolved_clip, duration_s=float(duration_s))
        result = CritiqueResult(
            ok=True,
            critique=critique_doc,
            model="mock-critic",
            prompt_version=version,
            mock=True,
            frames=frame_meta,
            wall_s=time.monotonic() - started,
        )
        record_run_memory(
            result.critique,
            clip_id=resolved_clip,
            model="mock-critic",
            prompt_version_value=version,
            mock=True,
            tokens=0,
            latency_s=result.wall_s,
        )
        return result

    from judge.frames import cleanup_frames, critic_timestamps, extract_frames_at

    target_dir = Path(frames_dir) if frames_dir else mp4.parent / f"{mp4.stem}_critic_frames"
    try:
        points = critic_timestamps(edl, float(duration_s))
        frame_set = extract_frames_at(
            mp4,
            points,
            out_dir=target_dir,
            transcript=transcript,
            width=FRAME_WIDTH,
        )
    except media.MediaError as exc:
        return _reject(str(exc))
    except Exception as exc:  # ffmpeg missing, bad EDL timings, ...
        return _reject(f"frame extraction failed: {type(exc).__name__}: {exc}")

    frames_meta = [{"ts": f.ts, "label": f.label} for f in frame_set.frames]

    if client is None:
        from judge.llm_vision import VisionClient

        client = VisionClient(engine_config.llm_config("judge"))

    system_prompt = load_system_prompt(version)
    messages = build_messages(
        frame_set,
        edl,
        transcript,
        story_plan,
        clip_id=resolved_clip,
        duration_s=float(duration_s),
        system_prompt=system_prompt,
    )

    attempts: list[CritiqueAttempt] = []
    last_errors = ["no attempt was made"]

    for number in range(1, max_attempts + 1):
        try:
            response = client.chat(messages, temperature=temp)
        except Exception as exc:  # LLMError or transport
            attempts.append(CritiqueAttempt(number=number, ok=False, errors=[str(exc)]))
            if not keep_frames:
                cleanup_frames(frame_set)
            return _reject(
                f"critic model failed: {exc}",
                attempts=attempts,
                model=getattr(client, "model", ""),
                frames=frames_meta,
            )

        _record_tokens(
            session,
            model=response.model,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            version=version,
            attempt=number,
            ok=True,
            mock_flag=is_mock,
        )

        try:
            from editor.editor import parse_json_object

            parsed = parse_json_object(response.text)
        except ValueError as exc:
            last_errors = [f"$: {exc}. Return one JSON object with no prose or code fences."]
            attempts.append(
                CritiqueAttempt(
                    number=number,
                    ok=False,
                    errors=last_errors,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    latency_s=response.latency_s,
                )
            )
            messages.append({"role": "assistant", "content": response.text})
            messages.append({"role": "user", "content": _repair_note(last_errors)})
            continue

        errors = validate_critique(parsed)
        attempts.append(
            CritiqueAttempt(
                number=number,
                ok=not errors,
                errors=errors,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                latency_s=response.latency_s,
            )
        )
        if not errors:
            normalized = normalize_critique(parsed)
            normalized["clip_id"] = resolved_clip
            if not keep_frames:
                cleanup_frames(frame_set)
            result = CritiqueResult(
                ok=True,
                critique=normalized,
                attempts=attempts,
                model=response.model,
                prompt_version=version,
                mock=is_mock,
                frames=frames_meta,
                wall_s=time.monotonic() - started,
            )
            record_run_memory(
                result.critique,
                clip_id=resolved_clip,
                model=result.model,
                prompt_version_value=version,
                mock=is_mock,
                tokens=result.total_tokens,
                latency_s=result.latency_s,
            )
            return result

        last_errors = errors
        messages.append({"role": "assistant", "content": response.text})
        messages.append({"role": "user", "content": _repair_note(errors)})

    if not keep_frames:
        cleanup_frames(frame_set)
    return _reject(
        "critic response was not valid after "
        f"{max_attempts} attempts: " + "; ".join(last_errors[:3]),
        attempts=attempts,
        model=getattr(client, "model", ""),
        frames=frames_meta,
    )


def _repair_note(errors: Sequence[str]) -> str:
    return (
        "The critique failed validation. Fix exactly these problems and return the JSON object only:\n"
        + "\n".join(f"- {problem}" for problem in errors)
    )
