from backend.pipeline.critic import deterministic_qa, run_critic_loop
from backend.pipeline.render_integrity import RenderIntegrity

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
