"""Safe product adapter for the edit engine."""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import logging
import tempfile
import time

import engine_config
from composer import compose
from composer import media
from composer.render import render
from editor import generate_edl
from schemas.validate import validate_document

logger = logging.getLogger(__name__)

@dataclass
class EditEngineResult:
    ok: bool
    mp4_path: str = ""
    edl: dict | None = None
    critique: dict | None = None
    error: str = ""
    elapsed_s: float = 0.0


def render_with_edit_engine(source_mp4: str, clip_id: str, transcript: dict | list,
                            story_plan: dict | None = None, *, out_dir: str | None = None,
                            max_critic_rounds: int = 2,
                            critic_hook: Callable[..., dict] | None = None,
                            options: dict | None = None) -> EditEngineResult:
    started = time.monotonic()
    stage = "input"
    try:
        opts = options or {}
        niche = str(opts.get("niche") or "livestream_comedy")
        style_direction = str(opts.get("style_direction") or "punchy")
        words = transcript.get("words", []) if isinstance(transcript, dict) else transcript
        transcript = {"words": list(words or [])}
        duration = media.duration_s(source_mp4)
        if duration <= 0 or not transcript["words"]:
            raise ValueError("source duration and transcript words are required")
        plan = story_plan or {"clip_id": clip_id, "duration_s": duration,
            "segments": [{"start": 0, "end": duration, "role": "hook",
                          "text": " ".join(str(w.get("word", "")) for w in words).strip() or "Clip"}],
            "callbacks": [], "schema_version": "1.0.0"}
        errors = validate_document(plan, "StoryPlan")
        if errors:
            raise ValueError("; ".join(errors))
        stage = "editor"
        engine_config.llm_config("editor")
        if engine_config.mock_mode("editor"):
            raise ValueError("editor not configured")
        root = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="edit_engine_"))
        root.mkdir(parents=True, exist_ok=True)
        previous = None
        critique = None
        note = ""
        for round_index in range(max(0, max_critic_rounds) + 1):
            stage = "editor"
            edit = generate_edl(plan, transcript, niche=niche, style_direction=style_direction,
                                use_mock=False, refine_context=note, refine_edl=previous)
            if not edit.ok or not edit.edl or getattr(edit, "mock", False):
                raise ValueError("; ".join(edit.errors) or "editor failed")
            errors = validate_document(edit.edl, "EDL")
            if errors:
                raise ValueError("; ".join(errors))
            stage = "composer"
            project = compose(edit.edl, source_mp4, transcript, out_dir=root / f"project_{round_index}")
            if not project.ok:
                raise ValueError("; ".join(project.errors) or "composition failed")
            stage = "render"
            result = render(project.project_dir, root / f"render_{round_index}.mp4", workers=1)
            if not result.ok:
                raise ValueError(result.error or "; ".join(result.lint_errors) or "render failed")
            if abs(media.duration_s(result.mp4_path) - duration) > 0.1:
                raise ValueError("render duration differs from source")
            if media.has_audio(source_mp4) and not media.has_audio(result.mp4_path):
                raise ValueError("render missing source audio")
            previous = edit.edl
            if critic_hook is None:
                break
            stage = "critic"
            critique = critic_hook(result.mp4_path, previous, transcript, plan)
            if critique.get("verdict") != "refine" or round_index >= max_critic_rounds:
                break
            note = str(critique.get("editor_note") or "")
        return EditEngineResult(True, result.mp4_path, previous, critique, elapsed_s=time.monotonic()-started)
    except Exception as exc:
        message = " ".join(str(exc).split())[:200] or type(exc).__name__
        logger.warning("edit engine %s: %s", stage, message)
        return EditEngineResult(False, error=message, elapsed_s=time.monotonic()-started)
