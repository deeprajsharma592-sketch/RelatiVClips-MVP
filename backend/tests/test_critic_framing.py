from backend.pipeline.critic import deterministic_qa, run_critic_loop
from backend.pipeline.render_integrity import RenderIntegrity

import contextlib
import sys
import types
from pathlib import Path

import pytest

OK_RENDER = RenderIntegrity(True)


def test_blurred_filler_framing_triggers_a_reframe():
    decision = deterministic_qa({"framing_qa": {"fallback_pct": 72.0, "status": "fail"}})
    assert decision is not None and decision.action == "reframe"
    assert any("blurred filler" in reason for reason in decision.reasons)
    assert decision.reframe_params["force_reframe"] is True


def test_two_people_collapsed_into_one_panel_asks_for_stacking():
    decision = deterministic_qa({"framing_qa": {"fallback_pct": 35.0, "faces_detected": 2}})
    assert decision is not None
    assert decision.reframe_params["layout_mode"] == "conversation"
    # The secondary track must not be dropped when the fix is to stack it.
    assert "drop_secondary_track" not in decision.reframe_params
    assert any("collapsed into one panel" in reason for reason in decision.reasons)


def test_faces_outside_the_crop_trigger_a_reframe():
    qa = {"has_detected_faces": True, "faces_detected": 1, "face_inside_crop_pct": 18.0}
    decision = deterministic_qa({"framing_qa": qa})
    assert decision is not None
    assert any("outside the crop" in reason for reason in decision.reasons)


def test_clean_framing_passes_the_free_checks():
    qa = {"status": "pass", "fallback_pct": 0.0, "faces_detected": 1,
          "has_detected_faces": True, "face_inside_crop_pct": 97.0}
    assert deterministic_qa({"framing_qa": qa}) is None


def test_blurred_render_is_rerendered_even_with_paid_critic_off():
    renders = []
    messages = []

    def render(**_kwargs):
        renders.append(1)
        qa = {"fallback_pct": 65.0} if len(renders) == 1 else {"fallback_pct": 0.0}
        return {"file_path": f"r{len(renders)}.mp4", "framing_qa": qa}

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        progress_callback=messages.append,
        integrity_fn=lambda _path: OK_RENDER,
        enabled=False,
        max_loops=2,
    )

    assert result is not None and result["file_path"] == "r2.mp4"
    assert len(renders) == 2
    assert any("Framing mishap" in m and "blurred filler" in m for m in messages)


def test_render_that_stays_blurred_keeps_best_playable_render_after_retry():
    messages = []

    def render(**_kwargs):
        return {"file_path": "r.mp4", "framing_qa": {"fallback_pct": 80.0}}

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        progress_callback=messages.append,
        integrity_fn=lambda _path: OK_RENDER,
        enabled=False,
        max_loops=1,
    )

    assert result is not None and result["file_path"] == "r.mp4"
    assert any("blurred filler" in w for w in result.get("qa_warnings", []))
    assert any("best playable render" in m for m in messages)


def test_identical_failed_reframe_stops_without_a_third_encode():
    renders = []

    def render(**kwargs):
        renders.append(kwargs["clip"].get("layout_mode"))
        return {"file_path": f"r{len(renders)}.mp4", "framing_qa": {"fallback_pct": 80, "faces_detected": 2}}

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render, integrity_fn=lambda _: OK_RENDER, enabled=False, max_loops=2,
    )
    assert result is not None and result["file_path"] == "r2.mp4"
    assert renders == [None, "conversation"]
    assert result.get("qa_warnings")


def test_twin_panel_defect_is_still_dropped_when_unresolved():
    messages = []

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **_: {"file_path": "r.mp4", "framing_qa": {"twin_panel_detected": True}},
        progress_callback=messages.append,
        integrity_fn=lambda _path: OK_RENDER,
        enabled=False,
        max_loops=1,
    )
    assert result is None
    assert any("still wrong" in m for m in messages)


def test_different_repair_can_still_use_the_last_attempt():
    reports = iter([{"fallback_pct": 80, "faces_detected": 2},
                    {"twin_panel_detected": True}, {"status": "pass"}])
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **kw: {"framing_qa": next(reports)},
        integrity_fn=lambda _: OK_RENDER, enabled=False, max_loops=2,
    )
    assert result["framing_qa"]["status"] == "pass"


def test_intentional_face_free_fit_layout_passes_deterministic_qa():
    qa = {
        "status": "pass",
        "fallback_pct": 100.0,
        "faces_detected": 0,
        "has_detected_faces": False,
        "M10_unnecessary_fallback_pct": 0.0,
        "layout_decision": {"mode": "fit", "reason": "no_face"},
    }
    assert deterministic_qa({"framing_qa": qa}) is None


def test_justified_broll_fit_frames_with_zero_unnecessary_fallback_pass():
    qa = {
        "status": "pass",
        "fallback_pct": 55.0,
        "faces_detected": 2,
        "has_detected_faces": True,
        "face_inside_crop_pct": 94.0,
        "M10_unnecessary_fallback_pct": 0.0,
        "layout_decision": {"mode": "conversation", "reason": "two_faces"},
    }
    assert deterministic_qa({"framing_qa": qa}) is None


def test_unnecessary_face_fallback_in_review_still_triggers_reframe():
    qa = {
        "status": "review",
        "fallback_pct": 55.0,
        "faces_detected": 2,
        "has_detected_faces": True,
        "M10_unnecessary_fallback_pct": 25.0,
    }
    decision = deterministic_qa({"framing_qa": qa})
    assert decision is not None and decision.reframe_params["layout_mode"] == "conversation"


def test_conversation_mode_necessary_group_or_no_face_blur_passes_deterministic_qa():
    qa = {
        "status": "review",
        "fallback_pct": 51.92,
        "faces_detected": 18,
        "has_detected_faces": True,
        "face_inside_crop_pct": 100.0,
        "twin_panel_detected": False,
        "face_clipped_pct": 0.58,
        "layout_decision": {"mode": "conversation", "reason": "group, no_face, overlapping_pair"},
    }
    assert deterministic_qa({"framing_qa": qa}) is None


def test_fit_mode_necessary_group_or_overlapping_pair_blur_passes_deterministic_qa():
    qa = {
        "status": "review",
        "fallback_pct": 100.0,
        "faces_detected": 2,
        "has_detected_faces": True,
        "face_inside_crop_pct": 100.0,
        "twin_panel_detected": False,
        "layout_decision": {"mode": "fit", "reason": "group, overlapping_pair"},
    }
    assert deterministic_qa({"framing_qa": qa}) is None


def test_review_group_fit_needs_containment_and_no_clipping():
    qa = dict(status="review", layout_decision={"mode": "fit"}, faces_detected=11,
              fallback_pct=100, face_inside_crop_pct=100, face_clipped_pct=0,
              M10_unnecessary_fallback_pct=21.55)
    assert deterministic_qa({"framing_qa": qa}) is None
    for change in (dict(face_clipped_pct=10), dict(face_inside_crop_pct=40),
                   dict(twin_panel_detected=True), dict(M10_unnecessary_fallback_pct=45)):
        assert deterministic_qa({"framing_qa": {**qa, **change}}) is not None


def test_percentage_drift_does_not_repeat_identical_correction():
    reports = iter([80, 75])
    result = run_critic_loop("src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **kw: {"framing_qa": {"faces_detected": 2, "fallback_pct": next(reports)}},
        integrity_fn=lambda _: OK_RENDER, enabled=False, max_loops=2)
    assert result["qa_warnings"]


def _portrait_report(faces, fallback, m10, clipped, status):
    return dict(status=status, layout_decision={"mode": "portrait"},
                faces_detected=faces, fallback_pct=fallback, face_inside_crop_pct=100,
                face_clipped_pct=clipped, metrics={"M7_sync_pass": True,
                    "M10_unnecessary_fallback_pct": m10})


def test_production_portraits_only_encode_once():
    for qa in [
        _portrait_report(5, 34.88, 8.64, 4.82, "review"),
        _portrait_report(1, 50.2, 3.6, 0, "fail"),
    ]:
        calls = []
        result = run_critic_loop("src", {"start": 0, "end": 40}, 2, "v", "t",
            render_fn=lambda **kw: calls.append(1) or {"file_path": "first.mp4", "framing_qa": qa},
            integrity_fn=lambda _: OK_RENDER, enabled=False, max_loops=2)
        assert result["file_path"] == "first.mp4" and len(calls) == 1


def test_portrait_exception_requires_evidence_and_preserves_defects():
    qa = _portrait_report(1, 50.2, 3.6, 0, "fail")
    for change in (dict(face_clipped_pct=6), dict(face_inside_crop_pct=45),
                   dict(twin_panel_detected=True), dict(panel_similarity_ssim=.98),
                   dict(metrics={"M10_unnecessary_fallback_pct": 3.6}),
                   dict(M7_sync_pass=False), dict(M10_unnecessary_fallback_pct=32)):
        assert deterministic_qa({"framing_qa": {**qa, **change}}) is not None


def test_stack_requires_simultaneous_identities_when_signals_available():
    qa = _portrait_report(5, 35, 50, 0, "review")
    signals = dict(face_count=2, distinct_identities_count=2, coexistence_fraction=.30)
    for changes in [dict(face_count=1), dict(distinct_identities_count=1), dict(coexistence_fraction=.29)]:
        qa["layout_decision"]["signals"] = {**signals, **changes}
        assert deterministic_qa({"framing_qa": qa}) is None
    qa["layout_decision"]["signals"] = signals
    assert deterministic_qa({"framing_qa": qa}).reframe_params["layout_mode"] == "conversation"


def test_vision_cannot_force_impossible_stack():
    from backend.pipeline.critic import CriticDecision

    qa = _portrait_report(5, 34.88, 8.64, 4.82, "review")
    qa["layout_decision"]["signals"] = dict(face_count=2, distinct_identities_count=5,
                                             coexistence_fraction=.05)
    calls = []
    result = run_critic_loop("src", {"start": 0, "end": 40}, 2, "v", "t",
        render_fn=lambda **kw: calls.append(1) or {"file_path": "first.mp4", "framing_qa": qa},
        integrity_fn=lambda _: OK_RENDER, enabled=True, max_loops=2,
        critique_fn=lambda *_: CriticDecision("reframe", 60, reframe_params={"layout_mode": "conversation"}))
    assert result["file_path"] == "first.mp4" and len(calls) == 1


def test_clipping_retry_respects_simultaneous_speaker_threshold():
    for overlap, expected in [(0.0, "fit"), (.299, "fit"), (.30, "conversation"), (1, "conversation")]:
        qa = _portrait_report(2, 0, 0, 0, "review")
        qa["layout_decision"]["signals"] = dict(
            face_count=2, distinct_identities_count=2, coexistence_fraction=overlap,
        )
        qa["forehead_clipped_pct"] = 5.0
        assert deterministic_qa({"framing_qa": qa}) is None
        qa["forehead_clipped_pct"] = 5.01
        decision = deterministic_qa({"framing_qa": qa})
        assert decision.reframe_params["layout_mode"] == expected
        assert decision.reframe_params["drop_secondary_track"] is False


# ---------------------------------------------------------------------------
# pre-encode framing preflight
#
# ``deterministic_qa`` rejects a plan on facts the framing stage already knows
# (fit fallback, twin panels, scoped repairs) *after* a full encode. The
# preflight proves them from the plan plus a handful of decoded frames, so a
# retry can re-plan without paying for the encode. The last attempt must always
# encode a real MP4.
# ---------------------------------------------------------------------------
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


def _fake_config():
    return {
        "_meta": {"config_hash": "cfg-test", "versions": {"opencv": "test"}},
        "output": {"width": 1080, "height": 1920},
        "normalize": {}, "shots": {}, "faces": {}, "speaker": {}, "turns": {},
        "layout": {}, "camera": {"safe_margin_frac": 0.05, "min_source_height_frac": 0.90},
        "zoom": {"loudness_peaks": False, "validate_impact_words": False, "mode": "impact"},
        "fallback": {}, "render": {},
    }


def _install_pipeline_fakes(monkeypatch, run, counters):
    """Replace every media stage so the plan is deterministic and offline."""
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
            "clip_path": str(clip_path), "normalized_video_path": str(norm),
            "audio_wav_path": str(wav), "width": 640, "height": 360,
            "fps": 10.0, "fps_str": "10", "duration_s": 1.0, "has_audio": True,
            "is_portrait": False, "config_hash": "cfg-test", "versions": {},
        }

    def fake_shots(_norm_video, _workdir, _config):
        counters["shots"] += 1
        return [{"shot_id": 0, "start_s": 0.0, "end_s": 1.0, "start_frame": 0, "end_frame": 10}]

    def fake_faces(_norm_video, _shots, _workdir, _config, _samples):
        counters["faces"] += 1
        return [{
            "track_id": 0, "shot_id": 0, "identity_id": 0, "panel_label": "P1",
            "start_s": 0.0, "end_s": 1.0,
            "samples": [{"t": round(i / 10, 4), "box": [10.0 + i, 10.0, 40.0, 40.0],
                         "score": 0.9, "mar": 0.1} for i in range(10)],
        }]

    def fake_speech(**_kwargs):
        counters["speech"] += 1
        return {
            "av_offset_ms": 0.0, "diarized_frames": 0,
            "intervals": [{"speaker": "P1", "start_s": 0.0, "end_s": 1.0, "confidence": 0.9}],
            "frames": [{"frame_idx": i, "t": round(i / 10, 4), "speaker": "P1", "confidence": 0.9}
                       for i in range(10)],
        }

    def fake_build_edit_segments(**kwargs):
        counters["plan"] += 1
        segment = types.SimpleNamespace(
            t0=0.0, t1=1.0, type="blur_fit", shot_id=0,
            scene_position=kwargs.get("scene_position"), reason="no_face",
        )
        return {"planned": [{"segment": segment, "panels": []}], "legacy": [], "diagnostics": {}}

    def fake_render(**_kwargs):
        # A real encode here would be the 200 s this preflight exists to avoid.
        counters["render"] += 1
        return {"frames_rendered": 10, "render_time_s": 0.01,
                "fast_path": "test", "encoder": "none"}

    def fake_audit(*_args, **_kwargs):
        counters["audit"] += 1
        return {"status": "pass"}

    monkeypatch.setattr(run, "normalize_media", fake_normalize)
    monkeypatch.setattr(run, "detect_shots", fake_shots)
    monkeypatch.setattr(run, "detect_and_track_faces", fake_faces)
    monkeypatch.setattr(run, "attribute_speech_pipeline", fake_speech)
    monkeypatch.setattr(run, "compute_turns", lambda **_kwargs: [])
    monkeypatch.setattr(run, "analyze_visual_context",
                        lambda *_args, **_kwargs: ContextSignals(False, 9, 0.0, 0.0, 1, 0.1))
    monkeypatch.setattr(run, "shot_context",
                        lambda *_args, **_kwargs: {"by_shot": {0: {"mode": "fit"}}})
    monkeypatch.setattr(run, "choose_layout",
                        lambda requested_mode, context_position, content_hint, signals:
                        LayoutDecision("portrait", context_position, "test", {}))
    monkeypatch.setattr(run, "build_edit_segments", fake_build_edit_segments)
    monkeypatch.setattr(run, "build_edit_document", lambda **_kwargs: {"edit": True})
    monkeypatch.setattr(run, "_caption_geometry", lambda *_args: ([], None))
    monkeypatch.setattr(run, "_subject_safe_subtitle", lambda *_args: (None, {}))
    monkeypatch.setattr(run, "context_scene_panel_height", lambda *_args: 0)
    monkeypatch.setattr(run, "render_video", fake_render)
    monkeypatch.setattr(run, "audit_output", fake_audit)
    monkeypatch.setattr(run, "shot_repairs", lambda *_args: {})
    monkeypatch.setattr(run._vision, "track_box_at", lambda _track, _t: None)
    monkeypatch.setattr(run, "_capture_layout_samples", lambda *_args: None)


def _counters():
    return {"normalize": 0, "shots": 0, "faces": 0, "speech": 0, "plan": 0,
            "render": 0, "audit": 0}


def _write_fake_clip(tmp_path):
    clip = tmp_path / "pretrim_task_clip.mp4"
    clip.write_bytes(b"fake-pretrim" * 64)
    return clip


def test_preflight_aborts_bad_fit_layout_before_any_encode(tmp_path, monkeypatch, framing_run):
    monkeypatch.delenv("FRAMING_PREFLIGHT_FAIL_FAST", raising=False)
    counters = _counters()
    _install_pipeline_fakes(monkeypatch, framing_run, counters)
    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_fake_clip(tmp_path)
    out = tmp_path / "framed.mp4"
    sentinel = b"previous-attempt-bytes"
    out.write_bytes(sentinel)

    result = framing_run.run_pipeline(
        clip_path=clip, output_path=out, workdir=workdir, preflight_fail_fast=True,
    )

    # 100% of the plan is blurred filler: no frame was encoded.
    assert counters["render"] == 0
    assert result["status"] == "fail"
    assert result["preflight_aborted"] is True
    assert result["stage_ms"]["composition"] == 0
    assert result["preflight"]["should_abort_full_render"] is True
    assert "fit_fallback_above_threshold" in result["preflight"]["codes"]
    assert result["framing_qa"]["preflight_aborted"] is True
    assert result["framing_qa"]["layout_decision"]["mode"] == "fit"
    assert "sampled_audit" in result and "status" in result["sampled_audit"]
    # A preflight never creates or corrupts the output path.
    assert out.read_bytes() == sentinel
    assert (workdir / "qa.json").is_file()


def test_run_pipeline_without_fail_fast_renders_and_reports_preflight_telemetry(
    tmp_path, monkeypatch, framing_run
):
    monkeypatch.delenv("FRAMING_PREFLIGHT_FAIL_FAST", raising=False)
    counters = _counters()
    _install_pipeline_fakes(monkeypatch, framing_run, counters)
    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_fake_clip(tmp_path)

    result = framing_run.run_pipeline(
        clip_path=clip, output_path=tmp_path / "framed.mp4", workdir=workdir,
    )

    assert counters["render"] == 1
    assert not result.get("preflight_aborted")
    # Probe telemetry is always recorded so a real run can be explained later.
    assert "preflight" in result["render_metrics"]["stage_ms"]
    assert result["preflight"]["should_abort_full_render"] is False
    assert result["preflight"]["sampled_audit"]["status"] in {"pass", "review", "unavailable"}
    # Without the opt-in the fit plan is still rendered: fail-fast is a retry
    # optimisation, never a policy change.
    assert result["layout_decision"]["mode"] == "fit"


def _preflight_abort(fallback=80.0, faces=1, status="fail"):
    """The dict ``framing.run.run_pipeline`` returns when it skips the encode."""
    return {
        "status": "fail",
        "preflight_aborted": True,
        "preflight": {"reasons": ["100% of frames shrink the video into blurred filler"]},
        "framing_qa": {
            "status": status,
            "fallback_pct": fallback,
            "faces_detected": faces,
            "has_detected_faces": bool(faces),
            "face_inside_crop_pct": 100.0,
            "layout_decision": {"mode": "portrait", "requested_mode": "auto"},
        },
        "sampled_audit": {"status": "pass"},
        "layout_decision": {"mode": "portrait"},
        "stage_ms": {"composition": 0},
    }


def test_preflight_abort_retries_without_probing_a_missing_video():
    renders, probes, fail_fast = [], [], []

    def render(**kwargs):
        from framing import preflight

        fail_fast.append(preflight.fail_fast_override())
        renders.append(kwargs["clip"].get("layout_mode"))
        if len(renders) == 1:
            return _preflight_abort()
        return {"file_path": "r2.mp4",
                "framing_qa": {"status": "pass", "fallback_pct": 0.0, "faces_detected": 1,
                               "has_detected_faces": True, "face_inside_crop_pct": 100.0}}

    messages = []
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        progress_callback=messages.append,
        integrity_fn=lambda path: probes.append(path) or OK_RENDER,
        enabled=False,
        max_loops=1,
    )

    assert result["file_path"] == "r2.mp4"
    # The aborted attempt applied the corrective layout and encoded nothing.
    assert renders == [None, "portrait"]
    # Nothing was written, so the decode probe was never pointed at a missing file.
    assert probes == ["r2.mp4"]
    # Fail-fast is only requested while a retry remains: the last attempt encodes.
    assert fail_fast == [True, False]
    assert any("preflight" in message for message in messages)


def test_preflight_abort_without_a_correction_still_encodes_the_plan():
    renders, fail_fast = [], []

    def render(**kwargs):
        from framing import preflight

        fail_fast.append(preflight.fail_fast_override())
        renders.append(1)
        if len(renders) == 1:
            # A probe the critic cannot map to a correction must not loop.
            return _preflight_abort(fallback=0.0, faces=0, status="pass")
        return {"file_path": "r2.mp4", "framing_qa": {"status": "pass", "fallback_pct": 0.0}}

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        integrity_fn=lambda _path: OK_RENDER,
        enabled=False,
        max_loops=2,
    )

    assert result["file_path"] == "r2.mp4"
    assert len(renders) == 2
    assert fail_fast == [True, False]


def test_preflight_can_be_disabled_with_the_env_switch(tmp_path, monkeypatch, framing_run):
    counters = _counters()
    _install_pipeline_fakes(monkeypatch, framing_run, counters)
    monkeypatch.setenv("FRAMING_PREFLIGHT_QA", "0")
    workdir = tmp_path / "framing_task_clip"
    workdir.mkdir()
    clip = _write_fake_clip(tmp_path)

    result = framing_run.run_pipeline(
        clip_path=clip, output_path=tmp_path / "framed.mp4", workdir=workdir,
        preflight_fail_fast=True,
    )

    # The opt-out must restore the plain "always encode" behaviour.
    assert counters["render"] == 1
    assert not result.get("preflight_aborted")
    assert result["render_metrics"]["stage_ms"]["preflight"] == 0
    assert result["preflight"]["status"] == "disabled"


def test_fixed_signature_renderer_is_never_asked_to_abort():
    """``render_clip`` raises on a missing framed file, so it is not opted in."""
    from backend.pipeline.critic import _renderer_can_fail_fast

    def fixed_renderer(video_path, clip, clip_index, video_id, task_id, progress_callback=None):
        return {"file_path": "r.mp4", "framing_qa": {"status": "pass"}}

    def flexible_renderer(**kwargs):
        return {"file_path": "r.mp4", "framing_qa": {"status": "pass"}}

    assert _renderer_can_fail_fast(fixed_renderer) is False
    assert _renderer_can_fail_fast(flexible_renderer) is True

    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=fixed_renderer, integrity_fn=lambda _path: OK_RENDER,
        enabled=False, max_loops=2,
    )
    # A pinned renderer keeps working untouched, with no extra keyword.
    assert result["file_path"] == "r.mp4"


def test_real_render_clip_forwards_preflight_fail_fast_and_skips_recovery(tmp_path, monkeypatch):
    """Real ``render_clip`` opts into preflight fail-fast and never invokes solo_recovery on abort."""
    import framing.diarization as framing_diar
    import framing.run as framing_run
    import framing.solo_recovery as framing_solo
    from backend.captioning import sync as sync_mod
    from backend.pipeline import renderer
    from backend.pipeline.critic import _renderer_can_fail_fast

    assert _renderer_can_fail_fast(renderer.render_clip) is True

    monkeypatch.setattr(renderer, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", tmp_path / "outputs")
    renderer.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    renderer.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    pretrim = renderer.TEMP_DIR / "pretrim_t_bridge_1.mp4"
    pretrim.write_bytes(b"pretrim")
    monkeypatch.setattr(renderer, "_pretrim_probe", lambda _p: 4.0)
    monkeypatch.setattr(renderer.render_reuse, "pretrim_reusable", lambda *a, **kw: True)
    monkeypatch.setattr(renderer.render_reuse, "load_reusable_captions", lambda *a, **kw: {
        "words": [{"w": "hi", "start": 0.1, "end": 0.3}],
        "caption_words_relative": True,
        "sync_mode": "cached",
        "proofread_fixes": 0,
    })
    monkeypatch.setattr(sync_mod, "sync_clip_captions_to_audio", lambda *a, **kw: "ok")
    monkeypatch.setattr(renderer, "generate_viral_ass_subtitles", lambda *a, **kw: None)

    seen_fail_fast: list[bool] = []
    recovery_called: list[bool] = []

    def _fake_run_pipeline(preflight_fail_fast: bool = False, **kwargs):
        seen_fail_fast.append(bool(preflight_fail_fast))
        if preflight_fail_fast:
            return {
                "status": "fail",
                "preflight_aborted": True,
                "preflight": {"reasons": ["fit fallback 100.0% >= 40.0%"]},
                "layout_decision": {"mode": "fit", "action": "reframe"},
                "fallback_rate_pct": 100.0,
            }
        out = Path(kwargs["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"0" * 32768)
        return {"layout_decision": {"mode": "portrait"}, "fallback_rate_pct": 0.0}

    monkeypatch.setattr(framing_run, "run_pipeline", _fake_run_pipeline)
    monkeypatch.setattr(framing_solo, "recover", lambda **kw: recovery_called.append(True) or {})
    monkeypatch.setattr(framing_diar, "speaker_turns", lambda *a, **kw: [])

    src_file = tmp_path / "src.mp4"
    src_file.write_bytes(b"src_media")
    monkeypatch.setattr(renderer, "_is_audio_only", lambda _p: False)
    clip = {"start": 0.0, "end": 4.0, "enable_editing": False, "hyperframes_enabled": False}
    aborted = renderer.render_clip(str(src_file), clip, 1, "vid", "t_bridge", preflight_fail_fast=True)
    assert aborted["preflight_aborted"] is True
    assert "file_path" not in aborted
    assert seen_fail_fast == [True]
    assert recovery_called == []

    monkeypatch.setattr(renderer, "_append_thumbnail_cta", lambda *a, **kw: False)
    full = renderer.render_clip(str(src_file), clip, 1, "vid", "t_bridge", preflight_fail_fast=False)
    assert full["file_path"].endswith(".mp4")
    assert seen_fail_fast == [True, False]
    assert recovery_called == []
