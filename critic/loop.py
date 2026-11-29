"""The critique loop: render -> critique -> refine -> re-render -> approve.

Contract (docs/MULTI_AGENT_PLAN.md 2.2/6):

    run_critique_loop(mp4_path, edl, transcript, story_plan,
                      max_rounds=2, render_fn=None) -> {
        "approved": bool, "critique": dict, "rounds": int,
        "mp4_path": str, "edl": dict,
    }

``rounds`` counts critique passes, so ``max_rounds=2`` means one refinement at
most: critique the first render, refine once, critique the new render, stop.
Every exit is data; nothing here raises into the pipeline.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .critic import critique as default_critique
from .schema import error_critique

RenderFn = Callable[[dict], Any]


def run_critique_loop(
    mp4_path: str,
    edl: Mapping[str, Any],
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    story_plan: Mapping[str, Any],
    *,
    max_rounds: int = 2,
    render_fn: RenderFn | None = None,
    critic_fn: Callable[..., Any] | None = None,
    editor_fn: Callable[..., Any] | None = None,
    niche: str = "livestream_comedy",
    style_direction: str = "punchy",
    critic_kwargs: Mapping[str, Any] | None = None,
    editor_kwargs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the decisive loop and return the frozen result dict.

    ``render_fn(new_edl)`` may return ``(mp4_path, edl)``, a bare path, or a
    compose result with ``ok``/``mp4_path``; anything unreadable becomes an
    ``approved=False`` result. When ``render_fn`` is None the loop composes and
    renders itself, using the source video path from the story plan
    (``source_path`` / ``source_mp4`` / ``video_path``).
    """
    started = time.monotonic()
    rounds = 0
    current_mp4 = str(mp4_path)
    current_edl: dict[str, Any] = dict(edl or {})
    history: list[dict[str, Any]] = []
    critique_fn = critic_fn or default_critique
    critique_extra = dict(critic_kwargs or {})
    editor_extra = dict(editor_kwargs or {})
    plan = dict(story_plan or {})
    duration_s = float(plan.get("duration_s") or 0) or None
    clip_id = str(plan.get("clip_id") or current_edl.get("clip_id") or "clip")

    def _result(
        approved: bool,
        critique: dict[str, Any] | None,
        *,
        error: str = "",
        editor_calls: int = 0,
    ) -> dict[str, Any]:
        return {
            "approved": bool(approved),
            "critique": critique or error_critique(error or "no critique produced"),
            "rounds": rounds,
            "mp4_path": current_mp4,
            "edl": current_edl,
            "critiques": history,
            "error": error,
            "editor_calls": editor_calls,
            "wall_s": round(time.monotonic() - started, 3),
        }

    editor_calls = 0
    try:
        while True:
            result = critique_fn(
                current_mp4,
                current_edl,
                transcript,
                plan,
                clip_id=clip_id,
                duration_s=duration_s,
                **critique_extra,
            )
            rounds += 1
            critique_doc = (
                result.get("critique")
                if isinstance(result, Mapping)
                else getattr(result, "critique", None)
            ) or error_critique("critic returned no critique")
            history.append(critique_doc)
            verdict = str(critique_doc.get("verdict") or "reject").lower()

            if verdict == "approve":
                return _result(True, critique_doc, editor_calls=editor_calls)
            if verdict == "reject":
                reason = str(critique_doc.get("editor_note") or "").strip()
                if not reason:
                    defects = critique_doc.get("defects") or []
                    reason = next(
                        (str(d.get("fix") or "") for d in defects if isinstance(d, Mapping)),
                        "",
                    )
                return _result(
                    False,
                    critique_doc,
                    error="critic rejected: " + (reason[:300] or "no reason given"),
                    editor_calls=editor_calls,
                )
            if rounds >= max_rounds:
                # Out of rounds with an unresolved refine: treat as not approved.
                return _result(
                    False,
                    critique_doc,
                    error=f"critic still asks for refine after {rounds} round(s)",
                    editor_calls=editor_calls,
                )

            note = str(critique_doc.get("editor_note") or "").strip()
            if not note:
                return _result(
                    False,
                    critique_doc,
                    error="refine verdict without an editor_note",
                    editor_calls=editor_calls,
                )

            editor = editor_fn or _default_editor
            edit = editor(
                plan,
                transcript,
                niche=niche,
                style_direction=style_direction,
                refine_context=note,
                refine_edl=current_edl,
                **editor_extra,
            )
            editor_calls += 1
            if not getattr(edit, "ok", False) or not getattr(edit, "edl", None):
                errors = getattr(edit, "errors", None) or ["editor returned no EDL"]
                return _result(
                    False,
                    critique_doc,
                    error="refine edit failed: " + "; ".join(str(e) for e in errors[:3]),
                    editor_calls=editor_calls,
                )

            new_edl = dict(edit.edl)
            if render_fn is not None:
                rendered = render_fn(new_edl)
                new_mp4, resolved_edl, render_error = _read_render_result(rendered)
            else:
                new_mp4, resolved_edl, render_error = _compose_and_render(
                    new_edl, plan, transcript, current_mp4
                )
            if render_error:
                return _result(
                    False,
                    critique_doc,
                    error=f"refine render failed: {render_error}",
                    editor_calls=editor_calls,
                )
            current_mp4 = new_mp4 or current_mp4
            current_edl = dict(resolved_edl or new_edl)
            resolved_duration = current_edl_duration(current_edl, plan)
            if resolved_duration:
                duration_s = resolved_duration
            clip_id = str(current_edl.get("clip_id") or clip_id)
    except Exception as exc:  # never crash the pipeline
        return _result(
            False,
            history[-1] if history else None,
            error=f"{type(exc).__name__}: {exc}",
            editor_calls=editor_calls,
        )


def current_edl_duration(edl: Mapping[str, Any], plan: Mapping[str, Any]) -> float:
    try:
        return float(plan.get("duration_s") or edl.get("duration_s") or 0)
    except (TypeError, ValueError):
        return 0.0


def _default_editor(*args: Any, **kwargs: Any):
    from editor.editor import generate_edl

    return generate_edl(*args, **kwargs)


def _read_render_result(
    rendered: Any,
) -> tuple[str, Mapping[str, Any] | None, str]:
    """Normalize the many shapes a render hook may return."""
    if rendered is None:
        return "", None, "render hook returned None"
    if isinstance(rendered, (tuple, list)):
        if not rendered:
            return "", None, "render hook returned an empty tuple"
        mp4 = rendered[0]
        edl = rendered[1] if len(rendered) > 1 and isinstance(rendered[1], Mapping) else None
        return str(mp4 or ""), edl, "" if mp4 else "render hook returned no mp4 path"
    if isinstance(rendered, (str, Path)):
        return str(rendered), None, ""
    if isinstance(rendered, Mapping):
        mp4 = rendered.get("mp4_path") or rendered.get("path") or ""
        edl = rendered.get("edl") if isinstance(rendered.get("edl"), Mapping) else None
        if not rendered.get("ok", True):
            return "", edl, str(rendered.get("error") or "render hook reported failure")
        return str(mp4), edl, "" if mp4 else "render hook returned no mp4 path"
    mp4 = getattr(rendered, "mp4_path", "")
    ok = getattr(rendered, "ok", True)
    error = getattr(rendered, "error", "")
    return (str(mp4), None, "" if (ok and mp4) else str(error or "render failed"))


def _compose_and_render(
    edl: dict[str, Any],
    story_plan: Mapping[str, Any],
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    previous_mp4: str,
) -> tuple[str, Mapping[str, Any] | None, str]:
    """Default path when no render hook is supplied: compose + render, workers=1."""
    source = (
        story_plan.get("source_path")
        or story_plan.get("source_mp4")
        or story_plan.get("video_path")
    )
    if not source:
        return "", None, (
            "no render_fn and no source path in the story plan "
            "(set source_path/source_mp4/video_path)"
        )
    try:
        from composer import compose
        from composer.render import render as render_project

        base = Path(previous_mp4).parent if previous_mp4 else Path(".")
        out_dir = base / f"critic_{int(time.time())}"
        composed = compose(
            edl,
            source,
            transcript,
            out_dir=out_dir,
            duration_s=float(story_plan.get("duration_s") or 0) or None,
        )
        if not getattr(composed, "ok", False):
            errors = getattr(composed, "errors", []) or ["compose failed"]
            return "", None, "; ".join(str(e) for e in errors)
        rendered = render_project(
            composed.project_dir,
            out_dir / "critic_refine.mp4",
            workers=1,
        )
        if not getattr(rendered, "ok", False):
            return "", None, str(getattr(rendered, "error", "") or "render failed")
        return str(rendered.mp4_path), edl, ""
    except Exception as exc:
        return "", None, f"{type(exc).__name__}: {exc}"
