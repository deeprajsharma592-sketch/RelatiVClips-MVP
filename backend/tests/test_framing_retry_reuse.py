"""Offline regression tests for input-only analysis reuse across framing retries.

A QA retry re-runs ``framing.run.run_pipeline`` on the same trimmed clip with a
different ``repair_shots``/``layout_mode``. Shot detection, face tracking and
speech/diarization only depend on the input, so the retry must reuse them while
still re-planning the layout and re-running every QA gate.

The suite is fully offline: ffmpeg is only used for the normalisation
validation test (and skipped when unavailable), and the pipeline test replaces
the media stages with deterministic fakes.
"""

from __future__ import annotations

import ast
import contextlib
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

from framing import analysis_cache


@contextlib.contextmanager
def _scipy_stub():
    """Let ``framing.run`` import where scipy is not installed in this env."""
    try:
        import scipy.io  # noqa: F401
        yield
        return
    except Exception:
        pass
    scipy = types.ModuleType("scipy")
    io = types.ModuleType("scipy.io")

    class _Wavfile:
        @staticmethod
        def read(*_args, **_kwargs):
            raise RuntimeError("scipy is stubbed for these framing tests")

        @staticmethod
        def write(*_args, **_kwargs):
            raise RuntimeError("scipy is stubbed for these framing tests")

    io.wavfile = _Wavfile
    scipy.io = io
    saved = {name: sys.modules.get(name) for name in ("scipy", "scipy.io")}
    sys.modules["scipy"] = scipy
    sys.modules["scipy.io"] = io
    try:
        yield
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


@pytest.fixture()
def framing_run():
    with _scipy_stub():
        import framing.run as run
    return run


# ---------------------------------------------------------------------------
# keys, scoping, bounds and untrusted input
# ---------------------------------------------------------------------------
CONFIG = {"_meta": {"config_hash": "cfg-1", "versions": {"opencv": "test"}}}


def test_stage_key_is_stable_and_binds_content_config_and_params():
    base = analysis_cache.stage_key("faces", "sha-a", CONFIG, {"fps": 30})
    assert base == analysis_cache.stage_key("faces", "sha-a", CONFIG, {"fps": 30})
    assert base != analysis_cache.stage_key("faces", "sha-b", CONFIG, {"fps": 30})
    assert base != analysis_cache.stage_key(
        "faces", "sha-a", {"_meta": {"config_hash": "cfg-2"}}, {"fps": 30}
    )
    assert base != analysis_cache.stage_key("faces", "sha-a", CONFIG, {"fps": 25})
    assert base != analysis_cache.stage_key("shots", "sha-a", CONFIG, {"fps": 30})
    assert analysis_cache.stage_key("faces", "", CONFIG, {"fps": 30}) == ""


def test_entries_are_scoped_to_one_workdir_and_one_key(tmp_path):
    workdir_a = tmp_path / "a"
    workdir_b = tmp_path / "b"
    workdir_a.mkdir()
    workdir_b.mkdir()
    payload = [{"shot_id": 0, "start_frame": 0, "end_frame": 10, "start_s": 0.0, "end_s": 1.0}]

    assert analysis_cache.save(workdir_a, "shots", "key-1", payload) is True
    assert analysis_cache.load(workdir_a, "shots", "key-1", list) == payload
    # Another job/clip workdir can never read the entry.
    assert analysis_cache.load(workdir_b, "shots", "key-1", list) is None
    # A different clip/config key invalidates and removes the stale entry.
    assert analysis_cache.load(workdir_a, "shots", "key-2", list) is None
    assert analysis_cache.load(workdir_a, "shots", "key-1", list) is None


def test_oversized_payload_is_not_written(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis_cache, "MAX_ENTRY_BYTES", 64)
    payload = [{"shot_id": 0, "start_frame": 0, "end_frame": 10}]
    assert analysis_cache.save(tmp_path, "shots", "key", payload) is False
    assert not (tmp_path / analysis_cache.CACHE_DIRNAME / "shots.json").exists()


def test_corrupt_or_non_finite_entries_are_rejected(tmp_path):
    cache = tmp_path / analysis_cache.CACHE_DIRNAME
    cache.mkdir()
    (cache / "faces.json").write_text(
        '{"schema":1,"stage":"faces","key":"k","payload":[{"track_id":0,'
        '"samples":[{"t":NaN,"box":[0,0,1,1]}]}]}',
        encoding="utf-8",
    )
    assert analysis_cache.load(tmp_path, "faces", "k", list) is None
    (cache / "shots.json").write_text('{"schema":1,"stage":"shots"', encoding="utf-8")
    assert analysis_cache.load(tmp_path, "shots", "k", list) is None


def test_cache_directory_symlink_is_refused(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / analysis_cache.CACHE_DIRNAME).symlink_to(elsewhere, target_is_directory=True)
    payload = [{"shot_id": 0, "start_frame": 0, "end_frame": 1}]
    assert analysis_cache.save(tmp_path, "shots", "key", payload) is False
    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize(
    "stage,payload",
    [
        ("shots", [{"shot_id": 0, "start_frame": 5, "end_frame": 1}]),
        ("shots", [{"start_frame": 0, "end_frame": 1}]),
        ("shots", [{"shot_id": 0, "start_frame": "0", "end_frame": 1}]),
        ("faces", [{"track_id": 0, "samples": []}]),
        ("faces", [{"track_id": 0, "samples": [{"t": 0.0, "box": [1, 2, 3]}]}]),
        ("speech", {"frames": "nope", "intervals": []}),
        ("speech", {"frames": [], "intervals": [{"speaker": "P1", "start_s": 2.0, "end_s": 1.0}]}),
        ("normalize", {"normalized_video_path": "norm.mp4", "width": 0, "height": 2,
                       "fps": 30, "duration_s": 1.0}),
    ],
)
def test_invalid_payloads_are_not_cached(tmp_path, stage, payload):
    assert analysis_cache.save(tmp_path, stage, "key", payload) is False
    assert analysis_cache.load(tmp_path, stage, "key") is None


# ---------------------------------------------------------------------------
# normalisation artefact: probe validation + tamper detection
# ---------------------------------------------------------------------------
@pytest.fixture()
def tiny_clip(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe required for the normalisation reuse test")
    clip = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg, "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-shortest", "-pix_fmt", "yuv420p", str(clip),
        ],
        check=True,
        timeout=120,
    )
    return clip


def test_normalisation_is_probed_and_tampering_invalidates(tmp_path, tiny_clip):
    from framing.s1_normalize import normalize_media

    workdir = tmp_path / "work"
    workdir.mkdir()
    artifact = normalize_media(tiny_clip, workdir, {"normalize": {}})
    key = analysis_cache.stage_key("normalize", "source", CONFIG, {})

    assert analysis_cache.save_normalization(workdir, key, artifact) is True
    restored = analysis_cache.load_normalization(workdir, key)
    assert restored is not None
    assert (restored["width"], restored["height"]) == (artifact["width"], artifact["height"])
    assert restored["fps"] == pytest.approx(artifact["fps"])
    assert restored["duration_s"] == pytest.approx(artifact["duration_s"], abs=0.05)
    assert Path(restored["normalized_video_path"]).is_file()
    assert (workdir / "norm.json").is_file()

    norm = Path(artifact["normalized_video_path"])
    norm.write_bytes(norm.read_bytes() + b"tamper")
    assert analysis_cache.load_normalization(workdir, key) is None


# ---------------------------------------------------------------------------
# run_pipeline retries
# ---------------------------------------------------------------------------
def _fake_config():
    return {
        "_meta": {"config_hash": "cfg-test", "versions": {"opencv": "test"}},
        "output": {"width": 1080, "height": 1920},
        "normalize": {},
        "shots": {},
        "faces": {},
        "speaker": {},
        "turns": {},
        "layout": {},
        "camera": {"safe_margin_frac": 0.05, "min_source_height_frac": 0.90},
        "zoom": {"loudness_peaks": False, "validate_impact_words": False, "mode": "impact"},
        "fallback": {},
        "render": {},
    }


def _install_fakes(monkeypatch, run, counters, modes):
    from framing.layout_policy import ContextSignals, LayoutDecision

    config = _fake_config()
    monkeypatch.setattr(run, "load_config", lambda *_args, **_kwargs: config)

    def fake_normalize(clip_path, workdir, _config):
        workdir = Path(workdir)
        norm = workdir / "norm.mp4"
        norm.write_bytes(b"not-real-media" * 128)
        wav = workdir / "audio_16k.wav"
        wav.write_bytes(b"wav" * 64)
        counters["normalize"] += 1
        return {
            "clip_path": str(clip_path),
            "normalized_video_path": str(norm),
            "audio_wav_path": str(wav),
            "width": 640,
            "height": 360,
            "fps": 10.0,
            "fps_str": "10",
            "duration_s": 1.0,
            "has_audio": True,
            "is_portrait": False,
            "config_hash": "cfg-test",
            "versions": {},
        }

    def fake_shots(_norm_video, _workdir, _config):
        counters["shots"] += 1
        return [{"shot_id": 0, "start_s": 0.0, "end_s": 1.0,
                 "start_frame": 0, "end_frame": 10}]

    def fake_faces(_norm_video, _shots, _workdir, _config, _samples):
        counters["faces"] += 1

        def _track(track_id, label):
            return {
                "track_id": track_id, "shot_id": 0, "identity_id": track_id,
                "panel_label": label, "start_s": 0.0, "end_s": 1.0,
                "samples": [
                    {"t": round(i / 10, 4), "box": [10.0 + i, 10.0 + track_id * 80, 40.0, 40.0],
                     "score": 0.9, "mar": 0.1}
                    for i in range(10)
                ],
            }

        return [_track(0, "P1"), _track(1, "P2")]

    def fake_speech(**_kwargs):
        counters["speech"] += 1
        return {
            "av_offset_ms": 0.0,
            "diarized_frames": 0,
            "intervals": [{"speaker": "P1", "start_s": 0.0, "end_s": 1.0, "confidence": 0.9}],
            "frames": [
                {"frame_idx": i, "t": round(i / 10, 4), "speaker": "P1", "confidence": 0.9}
                for i in range(10)
            ],
        }

    def fake_context(_video, _tracks, sample_count=9, samples=None):
        return ContextSignals(False, 9, 0.0, 0.0, 1, 0.1)

    def fake_shot_context(_video, _shots, _tracks, mode="auto", hint=None, samples=None):
        return {"by_shot": {0: {"mode": "fit"}}}

    def fake_choose_layout(requested_mode, context_position, content_hint, signals):
        modes.append(str(requested_mode))
        return LayoutDecision("fit" if requested_mode == "fit" else "portrait",
                              context_position, "test", {})

    def fake_build_edit_segments(**kwargs):
        counters["plan"] += 1
        counters["plan_kwargs"].append(kwargs)
        segment = types.SimpleNamespace(
            t0=0.0, t1=1.0, type="blur_fit", shot_id=0,
            scene_position=kwargs.get("scene_position"), reason="no_face",
        )
        return {"planned": [{"segment": segment, "panels": []}],
                "legacy": [], "diagnostics": {}}

    def fake_edit_document(**_kwargs):
        counters["edit_document"] += 1
        return {"edit": True}

    def fake_render(**_kwargs):
        counters["render"] += 1
        return {"frames_rendered": 10, "render_time_s": 0.01,
                "fast_path": "test", "encoder": "none"}

    def fake_qa(**_kwargs):
        counters["qa"] += 1
        return {"status": "pass"}

    def fake_audit(*_args, **_kwargs):
        counters["audit"] += 1
        return {"status": "pass"}

    monkeypatch.setattr(run, "normalize_media", fake_normalize)
    monkeypatch.setattr(run, "detect_shots", fake_shots)
    monkeypatch.setattr(run, "detect_and_track_faces", fake_faces)
    monkeypatch.setattr(run, "attribute_speech_pipeline", fake_speech)
    monkeypatch.setattr(run, "compute_turns", lambda **_kwargs: [])
    monkeypatch.setattr(run, "analyze_visual_context", fake_context)
    monkeypatch.setattr(run, "shot_context", fake_shot_context)
    monkeypatch.setattr(run, "choose_layout", fake_choose_layout)
    monkeypatch.setattr(run, "build_edit_segments", fake_build_edit_segments)
    monkeypatch.setattr(run, "build_edit_document", fake_edit_document)
    monkeypatch.setattr(run, "_caption_geometry", lambda *_args: ([], None))
    monkeypatch.setattr(run, "_subject_safe_subtitle", lambda *_args: (None, {}))
    monkeypatch.setattr(run, "context_scene_panel_height", lambda *_args: 0)
    monkeypatch.setattr(run, "render_video", fake_render)
    monkeypatch.setattr(run, "generate_qa_report", fake_qa)
    monkeypatch.setattr(run, "audit_output", fake_audit)
    monkeypatch.setattr(run, "shot_repairs", lambda *_args: {})
    monkeypatch.setattr(run._vision, "track_box_at", lambda _track, _t: None)

    def fake_capture_samples(_samples, _video):
        counters["samples"] += 1

    monkeypatch.setattr(run, "_capture_layout_samples", fake_capture_samples)

    def fake_repair(_video, _shots, tracks, _hints, _repairs):
        counters["repair"] += 1
        return tracks

    import framing.solo_recovery as solo_recovery
    monkeypatch.setattr(solo_recovery, "repair_tracks", fake_repair)


def _new_counters():
    return {"normalize": 0, "shots": 0, "faces": 0, "speech": 0, "plan": 0,
            "render": 0, "qa": 0, "audit": 0, "repair": 0, "samples": 0,
            "edit_document": 0, "plan_kwargs": []}


def _write_clip(path: Path, marker: bytes) -> Path:
    path.write_bytes(marker * 64)
    return path


def test_retry_reuses_scene_face_speech_but_replans_and_rechecks_qa(
    tmp_path, monkeypatch, framing_run
):
    counters = _new_counters()
    modes = []
    _install_fakes(monkeypatch, framing_run, counters, modes)

    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_clip(tmp_path / "pretrim_task_clip.mp4", b"first-trim")
    out = tmp_path / "framed.mp4"

    first = framing_run.run_pipeline(
        clip_path=clip, output_path=out, workdir=workdir, layout_mode="auto"
    )
    assert counters["normalize"] == 1
    assert (counters["shots"], counters["faces"], counters["speech"]) == (1, 1, 1)
    assert first["analysis_reuse"] == {
        "normalize": False, "shots": False, "faces": False, "speech": False,
    }
    assert counters["samples"] == 0

    # Exactly what the renderer/critic loop changes on a retry.
    second = framing_run.run_pipeline(
        clip_path=clip, output_path=out, workdir=workdir,
        layout_mode="fit", repair_shots={"0": "fit"},
    )

    assert (counters["shots"], counters["faces"], counters["speech"]) == (1, 1, 1)
    assert counters["normalize"] == 2  # un-probeable fake media always re-normalises
    assert second["analysis_reuse"] == {
        "normalize": False, "shots": True, "faces": True, "speech": True,
    }
    # Layout updates are never cached: planning, render and every QA gate rerun.
    assert counters["plan"] == 2
    assert counters["repair"] == 1
    assert modes == ["auto", "fit"]
    assert counters["render"] == 2
    assert counters["qa"] == 2
    assert counters["audit"] == 2
    assert counters["samples"] == 1  # layout thumbnails refilled on reuse
    assert second["layout_decision"]["requested_mode"] == "fit"


def test_new_clip_bytes_in_the_same_workdir_invalidate_the_cache(
    tmp_path, monkeypatch, framing_run
):
    counters = _new_counters()
    _install_fakes(monkeypatch, framing_run, counters, [])

    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_clip(tmp_path / "pretrim_task_clip.mp4", b"clip-a")
    out = tmp_path / "framed.mp4"

    framing_run.run_pipeline(clip_path=clip, output_path=out, workdir=workdir)
    assert (counters["shots"], counters["faces"], counters["speech"]) == (1, 1, 1)

    # A re-cut (or any different clip) must not inherit the previous analysis.
    _write_clip(clip, b"clip-b-with-other-bytes")
    result = framing_run.run_pipeline(clip_path=clip, output_path=out, workdir=workdir)

    assert (counters["shots"], counters["faces"], counters["speech"]) == (2, 2, 2)
    assert result["analysis_reuse"]["faces"] is False


def test_speech_cache_is_keyed_on_the_effective_track_set(
    tmp_path, monkeypatch, framing_run
):
    counters = _new_counters()
    _install_fakes(monkeypatch, framing_run, counters, [])

    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_clip(tmp_path / "pretrim_task_clip.mp4", b"drop-track")
    out = tmp_path / "framed.mp4"

    framing_run.run_pipeline(clip_path=clip, output_path=out, workdir=workdir)
    assert counters["speech"] == 1

    # Dropping the secondary track changes the attribution input; detections
    # are still reused, speech must be recomputed.
    result = framing_run.run_pipeline(
        clip_path=clip, output_path=out, workdir=workdir, drop_secondary_track=True
    )
    assert counters["faces"] == 1
    assert counters["speech"] == 2
    assert result["analysis_reuse"] == {
        "normalize": False, "shots": True, "faces": True, "speech": False,
    }


def test_renderer_retry_keeps_the_framing_identity_stable():
    """Retry flags must not change the clipped input or the framing workdir."""
    source_path = Path(__file__).resolve().parents[2] / "backend/pipeline/renderer.py"
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    render_clip = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "render_clip"
    )
    framing_kwargs = None
    forwards_kwargs = False
    for node in ast.walk(render_clip):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id == "dict":
            values = {kw.arg: ast.get_source_segment(source, kw.value) for kw in node.keywords}
            if "workdir" in values and "clip_path" in values:
                framing_kwargs = values
        if node.func.id == "_frame_trimmed_clip":
            forwards_kwargs = any(
                kw.arg is None and isinstance(kw.value, ast.Name) and kw.value.id == "kwargs"
                for kw in node.keywords
            )
    assert framing_kwargs is not None, "render_clip must build framing kwargs"
    assert forwards_kwargs, "render_clip must forward the framing kwargs"
    workdir = framing_kwargs["workdir"]
    assert "framing_" in workdir and "task_id" in workdir and "clip_index" in workdir
    assert framing_kwargs["clip_path"] == "input_for_framing"
    # Only layout controls may vary between attempts.
    identity_values = " ".join(value or "" for value in framing_kwargs.values())
    assert "repair_shots" not in identity_values
    assert "force_reframe" not in identity_values


