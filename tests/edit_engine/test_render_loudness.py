"""Motion-template engine preference and final audio loudness normalization."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.pipeline import edit_render


@pytest.fixture(autouse=True)
def _clean_render_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "EDIT_RENDER_ENGINE",
        "REMOTION_ENABLED",
        "APP_ENV",
        "HYPERFRAMES_ENABLED",
        "REMOTION_RENDERER_DIR",
        "REMOTION_NODE_PATH",
        "REMOTION_BUNDLE_DIR",
        "REMOTION_CONCURRENCY",
        "EDIT_REMOTION_CONCURRENCY",
        "EDIT_RENDER_CACHE",
        "EDIT_RENDER_CACHE_DIR",
        "EDIT_AUDIO_LOUDNESS",
        "EDIT_AUDIO_TARGET_LUFS",
        "EDIT_AUDIO_TRUE_PEAK",
    ):
        monkeypatch.delenv(name, raising=False)


def _motion_doc() -> dict:
    return {
        "clip_id": "motion_1",
        "duration": 4.0,
        "source": {"path": "/tmp/source.mp4", "sha256": "0" * 64},
        "meta": {
            "style_overrides": {
                "motion_design": {"version": "relativ-motion-v2", "template": "editorial_paper"},
                "motion_cues": [
                    {
                        "id": "mc_0",
                        "template": "hook_flash",
                        "t0": 0.0,
                        "t1": 1.2,
                        "slots": {"headline": "STOP SCROLLING"},
                    }
                ],
            }
        },
    }


# --------------------------------------------------------------------------- #
# Motion-template detection and engine preference
# --------------------------------------------------------------------------- #


def test_has_motion_templates_detects_cues_or_design() -> None:
    assert edit_render.has_motion_templates({}) is False
    assert edit_render.has_motion_templates({"meta": {"style_overrides": {}}}) is False
    assert (
        edit_render.has_motion_templates(
            {"meta": {"style_overrides": {"motion_cues": []}}}
        )
        is False
    )
    assert (
        edit_render.has_motion_templates(
            {"meta": {"style_overrides": {"motion_design": {}}}}
        )
        is False
    )
    assert (
        edit_render.has_motion_templates(
            {"meta": {"style_overrides": {"motion_cues": [{"id": "mc_0"}]}}}
        )
        is True
    )
    assert (
        edit_render.has_motion_templates(
            {"meta": {"style_overrides": {"motion_design": {"version": "relativ-motion-v2"}}}}
        )
        is True
    )


def test_engine_prefers_remotion_for_motion_templates_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(edit_render, "_remotion_paths", lambda: (Path("/tmp/r"), "node"))
    doc = _motion_doc()
    assert edit_render._effective_engine(doc, False) == "remotion"

    # Explicit env still wins over motion-template preference.
    for engine in ("hyperframes", "ffmpeg"):
        monkeypatch.setenv("EDIT_RENDER_ENGINE", engine)
        assert edit_render._effective_engine(doc, False) == engine

    monkeypatch.delenv("EDIT_RENDER_ENGINE")
    # Without an installed Remotion renderer the document falls back to policy.
    monkeypatch.setattr(edit_render, "_remotion_paths", lambda: (None, "remotion_node_missing"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    assert edit_render._effective_engine(doc, False) == "hyperframes"
    monkeypatch.setattr(edit_render, "_remotion_paths", lambda: (Path("/tmp/r"), "node"))
    plain = {"clip_id": "plain", "duration": 4.0}
    assert edit_render._effective_engine(plain, False) == "hyperframes"
    assert edit_render._effective_engine(plain, True) == "remotion"


def test_render_final_routes_motion_doc_to_remotion_and_normalizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EDIT_RENDER_CACHE", "0")
    monkeypatch.setattr(edit_render, "_remotion_paths", lambda: (Path("/tmp/r"), "node"))
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "final.mp4"
    calls: dict = {}

    def fake_remotion(document, **kwargs):
        calls["document"] = document
        calls["workers"] = kwargs.get("workers")
        kwargs["output"].write_bytes(b"y" * 4096)
        return kwargs["output"]

    normalized: list[Path] = []

    def fake_normalize(path, **kwargs):
        normalized.append(Path(path))
        return True

    def fail_hyperframes(*args, **kwargs):
        raise AssertionError("HyperFrames must not run for a motion-template document")

    monkeypatch.setattr(edit_render, "_render_with_remotion", fake_remotion)
    monkeypatch.setattr(edit_render, "_render_with_edit_document", fail_hyperframes)
    monkeypatch.setattr(edit_render, "normalize_audio_loudness", fake_normalize)

    telemetry = edit_render.render_final_mp4_with_result(
        _motion_doc(),
        source_path=str(source),
        start=0.0,
        end=4.0,
        output_path=output,
        run_id="motion",
        workers=3,
    )
    assert telemetry.render_path == "remotion"
    assert telemetry.audio_normalized is True
    assert calls["workers"] == 3
    assert normalized == [output]
    # motion_design/motion_cues reach the renderer untouched.
    overrides = calls["document"]["meta"]["style_overrides"]
    assert overrides["motion_design"] == _motion_doc()["meta"]["style_overrides"]["motion_design"]
    assert overrides["motion_cues"] == _motion_doc()["meta"]["style_overrides"]["motion_cues"]


def test_remotion_props_preserves_motion_fields(tmp_path: Path) -> None:
    doc = _motion_doc()
    props = edit_render._remotion_props(
        doc,
        window=tmp_path / "window.mp4",
        duration=4.0,
        asset_paths=None,
    )
    overrides = props["doc"]["meta"]["style_overrides"]
    assert overrides["motion_design"] == doc["meta"]["style_overrides"]["motion_design"]
    assert overrides["motion_cues"] == doc["meta"]["style_overrides"]["motion_cues"]


def test_remotion_concurrency_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    renderer_dir = tmp_path / "remotion-renderer"
    (renderer_dir / "scripts").mkdir(parents=True)
    (renderer_dir / "scripts" / "render.mjs").write_text("// fake\n")
    node = tmp_path / "node"
    node.write_text("#!/bin/sh\n")
    node.chmod(0o755)
    monkeypatch.setattr(edit_render, "_remotion_paths", lambda: (renderer_dir, str(node)))
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    monkeypatch.setattr(edit_render, "_trim_window", lambda src, start, duration, workdir: src)

    seen: list[str] = []

    def fake_run(command, **kwargs):
        seen.append(kwargs["env"]["REMOTION_CONCURRENCY"])
        out_path = Path(command[command.index("--out") + 1])
        out_path.write_bytes(b"x" * 4096)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(edit_render.subprocess, "run", fake_run)

    def render(workers=None):
        edit_render._render_with_remotion(
            {"clip_id": "c", "duration": 1.0, "source": {"path": str(source)}},
            source_path=source,
            start=0.0,
            end=1.0,
            output=tmp_path / "out.mp4",
            run_id="c",
            workers=workers,
        )

    render(workers=4)
    assert seen[-1] == "4"
    render(workers=None)
    assert seen[-1] == "2"
    monkeypatch.setenv("EDIT_REMOTION_CONCURRENCY", "3")
    render(workers=4)
    assert seen[-1] == "3"


# --------------------------------------------------------------------------- #
# Loudness normalization
# --------------------------------------------------------------------------- #


def _measure_loudness(path: Path) -> tuple[float, float]:
    result = subprocess.run(
        [
            shutil.which("ffmpeg") or "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-400:]
    start = result.stderr.rfind("{")
    end = result.stderr.find("}", start)
    stats = json.loads(result.stderr[start : end + 1])
    return float(stats["input_i"]), float(stats["input_tp"])


@pytest.fixture
def quiet_video(tmp_path: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    path = tmp_path / "quiet.mp4"
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x222222:s=320x568:r=30:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-filter:a",
            "volume=-30dB",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not path.is_file():
        pytest.skip("ffmpeg cannot generate the loudness fixture")
    return path


def test_normalize_audio_loudness_raises_quiet_audio_to_target(quiet_video: Path) -> None:
    before_lufs, _ = _measure_loudness(quiet_video)
    assert edit_render.normalize_audio_loudness(
        quiet_video, target_lufs=-14.0, true_peak_db=-1.5
    )
    assert quiet_video.is_file() and quiet_video.stat().st_size > 1024
    lufs, peak = _measure_loudness(quiet_video)
    assert lufs > before_lufs + 5
    assert abs(lufs - (-14.0)) <= 3.0 or lufs > -14.0
    assert peak <= -1.0


def test_normalize_audio_loudness_can_be_disabled(
    quiet_video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = quiet_video.read_bytes()
    monkeypatch.setenv("EDIT_AUDIO_LOUDNESS", "0")
    assert edit_render.normalize_audio_loudness(quiet_video) is False
    assert quiet_video.read_bytes() == original


def test_normalize_audio_loudness_keeps_original_on_failure(tmp_path: Path) -> None:
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video" * 500)
    original = bad.read_bytes()
    assert edit_render.normalize_audio_loudness(bad, enabled=True) is False
    assert bad.read_bytes() == original
