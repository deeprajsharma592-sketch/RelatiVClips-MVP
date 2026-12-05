"""Tests for renderer <-> curated edit_stages <-> director_skills wiring and enable_editing toggle."""

from __future__ import annotations

import shutil
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from backend.pipeline import renderer
from backend.pipeline.director_pipeline import (
    build_context_packet_from_clip,
    select_director_skills_for_clip,
)
from backend.pipeline.edit_llm import heuristic_style_selection
from backend.pipeline.edit_stages import EditRunResult
from composer.renderer_base import RenderResult
from composer.safety import check_edl


def _sample_words(duration_s: float = 18.0) -> list[dict[str, Any]]:
    phrases = [
        ("How", 0.1, 0.35),
        ("this", 0.35, 0.6),
        ("system", 0.6, 1.0),
        ("works", 1.0, 1.4),
        ("behind", 2.2, 2.6),
        ("the", 2.6, 2.8),
        ("scenes", 2.8, 3.4),
        ("with", 5.0, 5.3),
        ("42%", 5.3, 5.9),
        ("revenue", 5.9, 6.5),
        ("growth", 6.5, 7.2),
        ("across", 9.0, 9.5),
        ("every", 9.5, 10.0),
        ("creator", 10.0, 10.8),
        ("channel", 11.2, 12.0),
        ("scaling", 13.0, 13.7),
        ("now", 14.0, 14.8),
    ]
    return [
        {"w": w, "t0": t0, "t1": t1}
        for w, t0, t1 in phrases
        if t1 <= duration_s
    ]


@pytest.mark.parametrize(
    ("expected_skill", "clip_context", "layout_type"),
    [
        (
            "podcast_educational",
            {"niche": "podcast", "content_type": "educational interview"},
            "stack_2",
        ),
        (
            "gaming",
            {"niche": "gaming highlights", "content_type": "esports gameplay"},
            "facecam_stack",
        ),
        (
            "aeos",
            {"niche": "policy documentary", "content_type": "aeos explainer"},
            "blur_fit",
        ),
        (
            "storytelling",
            {"niche": "personal confession", "content_type": "storytelling narrative"},
            "single_face",
        ),
        (
            "irl_streaming",
            {"niche": "irl vlog", "content_type": "livestream reaction"},
            "blur_fit",
        ),
        (
            "editorial_explainer",
            {"niche": "finance", "content_type": "editorial_explainer"},
            "single_face",
        ),
        (
            "depth_typography",
            {"niche": "keynote portrait", "content_type": "depth_typography", "hook_text": "STOP"},
            "single_face",
        ),
        (
            "premium_typography",
            {"niche": "creator clips", "content_type": "kinetic captions hormozi"},
            "single_face",
        ),
    ],
)
def test_clip_selection_metadata_maps_to_expected_director_skill(
    expected_skill: str, clip_context: dict[str, Any], layout_type: str
) -> None:
    words = _sample_words()
    layout_segments = [{"t0": 0.0, "t1": 18.0, "type": layout_type, "crops": []}]
    packet = build_context_packet_from_clip(
        f"clip_{expected_skill}",
        words=words,
        layout_segments=layout_segments,
        duration_s=18.0,
        clip_context=clip_context,
    )
    selected = select_director_skills_for_clip(packet, clip_context=clip_context, max_skills=3)
    selected_names = [s.name for s in selected]
    assert expected_skill in selected_names, f"expected {expected_skill} in {selected_names}"


def test_heuristic_style_selection_uses_skill_and_clip_context_preserving_backcompat() -> None:
    words = {"words": [{"w": "hello", "t0": 0.1, "t1": 0.5}, {"w": "world", "t0": 0.6, "t1": 1.1}]}
    single_layout = [{"t0": 0.0, "t1": 10.0, "type": "single_face", "crops": []}]

    # Existing 2-arg contract remains intact.
    assert heuristic_style_selection(words, single_layout)["style"] == "p2"

    # Gaming / IRL context opts into punchy p1 kinetic styling.
    gaming_pick = heuristic_style_selection(
        words,
        single_layout,
        clip_context={"niche": "gaming", "content_type": "gaming"},
        skills=["gaming"],
    )
    assert gaming_pick["style"] == "p1"

    # AEOS / editorial_explainer opts into p3 editorial callouts even without digits.
    aeos_pick = heuristic_style_selection(
        words,
        single_layout,
        clip_context={"niche": "aeos policy", "content_type": "aeos"},
        skills=["aeos"],
    )
    assert aeos_pick["style"] == "p3"


def test_maybe_build_curated_edit_document_populates_from_segments_or_clip_words_and_logs_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    src = tmp_path / "src.mp4"
    src.write_bytes(b"fake-video")

    captured: dict[str, Any] = {}

    def _fake_run_edit_stages(clip_win, **kwargs):
        captured["clip_win"] = clip_win
        captured["style"] = kwargs.get("style")
        return EditRunResult(
            run_id="r1",
            clip_id=clip_win.clip_id,
            ok=True,
            document={"style": "p3", "clip_id": clip_win.clip_id, "duration": clip_win.end},
            director_skills=["editorial_explainer", "podcast_educational"],
        )

    import backend.pipeline.edit_stages as edit_stages_mod
    import backend.pipeline.production_director as production_director_mod

    monkeypatch.setattr(edit_stages_mod, "run_edit_stages", _fake_run_edit_stages)
    monkeypatch.setattr(
        production_director_mod,
        "direct_production_edit",
        lambda document, **kwargs: (
            dict(document),
            {
                "model": "stub-deepseek",
                "skills": ["editorial_explainer", "podcast_educational"],
                "steps": 1,
                "stop_reason": "done",
                "storyboard": {},
            },
        ),
    )

    # Segments-only transcript inside edit_engine works even when top-level words is absent.
    clip: dict[str, Any] = {
        "niche": "tech",
        "content_type": "editorial_explainer",
        "edit_engine": {
            "transcript": {
                "segments": [{"start": 0.0, "end": 2.0, "text": "Hello world", "words": [{"word": "Hello", "start": 0.1, "end": 0.5}]}]
            }
        },
    }
    renderer._maybe_build_curated_edit_document(clip, "cid1", 12.0, src)
    assert clip["edit_document"]["style"] == "p3"
    assert clip["style_name"] == "p3"
    assert clip["director_skills"] == ["editorial_explainer", "podcast_educational"]
    assert captured["clip_win"].clip_context["niche"] == "tech"

    # enable_editing=False cleanly skips curated edit generation.
    disabled_clip: dict[str, Any] = {
        "enable_editing": False,
        "edit_engine": {"transcript": {"words": _sample_words(5.0)}},
    }
    renderer._maybe_build_curated_edit_document(disabled_clip, "cid_off", 5.0, src)
    assert "edit_document" not in disabled_clip

    # Failures surface in logs and abort the creative path instead of being swallowed.
    monkeypatch.setattr(
        edit_stages_mod,
        "run_edit_stages",
        lambda cw, **kw: EditRunResult(run_id="r2", clip_id=cw.clip_id, ok=False, errors=["captions_ready: boom"]),
    )
    failing_clip: dict[str, Any] = {"words": _sample_words(5.0), "caption_words_relative": True}
    with pytest.raises(RuntimeError, match="captions_ready: boom"):
        renderer._maybe_build_curated_edit_document(failing_clip, "cid_err", 5.0, src)
    assert "edit_document" not in failing_clip
    assert "captions_ready: boom" in caplog.text


def test_dedupe_ass_overlaps_clamps_overlapping_dialogue_lines(tmp_path: Path) -> None:
    ass_path = tmp_path / "subs.ass"
    ass_path.write_text(
        "[Script Info]\nTitle: Test\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.10,0:00:00.55,Default,,0,0,0,,FROM\n"
        "Dialogue: 0,0:00:00.45,0:00:00.90,Default,,0,0,0,,MY\n"
        "Dialogue: 0,0:00:00.88,0:00:01.30,Default,,0,0,0,,PRODUCT\n",
        encoding="utf-8",
    )
    renderer._dedupe_ass_overlaps(ass_path)
    dialogues = [l for l in ass_path.read_text(encoding="utf-8").splitlines() if l.startswith("Dialogue:")]
    assert len(dialogues) == 3
    times = [(l.split(",", 9)[1], l.split(",", 9)[2]) for l in dialogues]
    assert times[0][1] <= times[1][0]
    assert times[1][1] <= times[2][0]


def test_enrich_legacy_edl_pacing_adds_safe_beat_zooms() -> None:
    sparse_edl = {
        "clip_id": "legacy_1",
        "niche": "tech",
        "schema_version": "1.0.0",
        "effects": [
            {"id": "sh", "type": "shake", "start": 0.1, "end": 0.4, "params": {}, "rationale": "Hook impact shake."},
            {"id": "zm", "type": "zoom", "start": 1.45, "end": 1.85, "params": {"scale": 1.08}, "rationale": "Opening punch-in."},
            {"id": "pop", "type": "popup", "start": 62.79, "end": 64.29, "params": {"asset_id": "arrow", "position": "top-right"}, "rationale": "Outro callout."},
        ],
    }
    clip = {"viral_title": "Why This Strategy Wins", "enable_editing": True}
    enriched = renderer._enrich_legacy_edl_pacing(sparse_edl, clip, 64.65)
    assert check_edl(enriched, duration_s=64.65) == []
    zooms = [ev for ev in enriched["effects"] if ev["type"] == "zoom"]
    assert len(zooms) >= 3

    # Disabled / mock clips stay untouched.
    assert renderer._enrich_legacy_edl_pacing(sparse_edl, {"enable_editing": False}, 64.65) == sparse_edl
    assert renderer._enrich_legacy_edl_pacing(sparse_edl, {"use_mock": True}, 64.65) == sparse_edl


def test_render_clip_respects_enable_editing_toggle_and_wires_curated_director_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not available")

    src = tmp_path / "source.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=30:d=8",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
        ],
        check=True,
    )

    monkeypatch.setattr(renderer, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", tmp_path / "outputs")
    renderer.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    renderer.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    # Deterministic lightweight framing stub that produces a portrait video quickly.
    framing_calls: list[dict[str, Any]] = []
    fake_framing_pkg = types.ModuleType("framing")
    fake_framing_run = types.ModuleType("framing.run")

    def _fake_run_pipeline(**kwargs):
        framing_calls.append(kwargs)
        out_p = Path(kwargs["output_path"])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kwargs["clip_path"], out_p)
        return {"layout_decision": {"mode": "single_face", "context_position": "top"}}

    fake_framing_run.run_pipeline = _fake_run_pipeline  # type: ignore[attr-defined]
    fake_framing_pkg.run = fake_framing_run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "framing", fake_framing_pkg)
    monkeypatch.setitem(sys.modules, "framing.run", fake_framing_run)

    # Stub HyperFrames CLI check + render() while exercising real build_edit_project() & run_edit_stages().
    monkeypatch.setattr(renderer, "_hyperframes_cli_problem", lambda: None)

    import importlib

    composer_render_mod = importlib.import_module("composer.render")

    built_projects: list[Path] = []

    def _fake_hf_render(project_dir, output_path, **kwargs):
        built_projects.append(Path(project_dir))
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, output_path)
        return RenderResult(ok=True, mp4_path=str(output_path))

    monkeypatch.setattr(composer_render_mod, "render", _fake_hf_render)

    import backend.pipeline.edit_stages as edit_stages_mod
    import backend.pipeline.production_director as production_director_mod

    director_calls: list[str] = []

    def _fake_direct_production_edit(document, **kwargs):
        director_calls.append(str(document.get("clip_id")))
        return dict(document), {
            "model": "stub-deepseek",
            "skills": ["editorial_explainer"],
            "steps": 1,
            "stop_reason": "done",
            "storyboard": {},
        }

    monkeypatch.setattr(
        production_director_mod, "direct_production_edit", _fake_direct_production_edit
    )

    def _fast_blur_layout(cw, tx, _log):
        return {
            "layout_segments": [
                {
                    "t0": 0.0,
                    "t1": cw.duration,
                    "type": "single_face",
                    "crops": [
                        {
                            "track_id": 0,
                            "keyframes": [
                                {"t": 0.0, "x": 0.25, "y": 0.0, "w": 0.5, "h": 1.0},
                                {"t": cw.duration, "x": 0.25, "y": 0.0, "w": 0.5, "h": 1.0},
                            ],
                        }
                    ],
                }
            ],
            "detections": {"faces": 1},
            "provenance": "stub",
        }

    orig_run_edit_stages = edit_stages_mod.run_edit_stages

    def _run_edit_stages_with_stub_layout(cw, **kwargs):
        from backend.pipeline.edit_cache import EditCache

        kwargs["providers"] = kwargs.get("providers") or edit_stages_mod.Providers(layout=_fast_blur_layout)
        kwargs["cache"] = EditCache(tmp_path / "edit_cache")
        return orig_run_edit_stages(cw, **kwargs)

    monkeypatch.setattr(edit_stages_mod, "run_edit_stages", _run_edit_stages_with_stub_layout)

    # Stub captioning.sync so it uses clip's overlapping words fast without loading Whisper.
    import backend.captioning.sync as cap_sync

    monkeypatch.setattr(
        cap_sync,
        "sync_clip_captions_to_audio",
        lambda c, *a, **kw: "stub",
    )

    # 1. enable_editing=False -> fast framed + non-overlapping ASS path, NO HyperFrames project built.
    clip_disabled: dict[str, Any] = {
        "clip_id": "clip_fast_off",
        "start": 0.0,
        "end": 8.0,
        "enable_editing": False,
        "words": _sample_words(8.0),
        "caption_words": [
            {"w": "FROM", "t0": 0.1, "t1": 0.6},
            {"w": "MY", "t0": 0.4, "t1": 0.9},
            {"w": "PRODUCT", "t0": 0.8, "t1": 1.4},
        ],
        "caption_words_relative": True,
    }
    res_off = renderer.render_clip(str(src), clip_disabled, 1, "vid1", "task_off")
    assert res_off is not None
    assert res_off["hyperframes_rendered"] is False
    assert res_off["fallback_reason"] == "editing_disabled"
    assert res_off["render_path"] in {"framed_ass", "framed_passthrough"}
    assert "edit_document" not in clip_disabled
    assert len(built_projects) == 0

    # 2. enable_editing=True -> full curated edit_document + director_skills + hook/callout overlays.
    clip_enabled: dict[str, Any] = {
        "clip_id": "clip_curated_on",
        "start": 0.0,
        "end": 8.0,
        "enable_editing": True,
        "niche": "tech / product",
        "content_type": "editorial_explainer",
        "viral_title": "42% Revenue Jump Explained",
        "edit_engine": {"transcript": {"words": _sample_words(8.0)}},
    }
    res_on = renderer.render_clip(str(src), clip_enabled, 2, "vid1", "task_on")
    assert res_on is not None
    assert res_on["hyperframes_rendered"] is True
    assert res_on["render_path"] == "hyperframes_edit_document"
    assert res_on["style_name"] == "p3"
    assert "editorial_explainer" in (res_on.get("director_skills") or [])
    assert len(built_projects) == 1
    html_text = (built_projects[0] / "index.html").read_text(encoding="utf-8")
    assert '<div id="overlay-layer">' in html_text
    assert "42% REVENUE JUMP EXPLAINED" in html_text


def test_curated_transcript_prefers_synced_hinglish_clip_words():
    clip = {
        "words": [{"w": "aaj", "t0": 0.0, "t1": 0.4}, {"w": "hum", "t0": 0.4, "t1": 0.8}],
        "caption_words_relative": True,
        "edit_engine": {"transcript": {"segments": [{"text": "today we"}]}},
    }

    resolved = renderer._resolve_curated_transcript(clip, 5.0)

    assert resolved is not None
    assert [word["w"] for word in resolved["words"]] == ["aaj", "hum"]
