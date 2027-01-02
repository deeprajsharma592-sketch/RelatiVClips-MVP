"""Comprehensive tests for Phase 3 Unified Creative Director, 3-scope Memory,
Reversible EditSessionState, Cost Ledger, and Deterministic Technical QA Gate.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_offline_director_env(monkeypatch):
    """Ensure offline unit tests never accidentally hit live JarvisLabs API when local .env has keys."""
    for var in ("EDIT_GO_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(var, raising=False)


from backend.pipeline.unified_edit import (
    ApprovalRequiredError,
    AssetRef,
    CreatorMemory,
    DEFAULT_PLANNER_MODEL,
    DirectorAuthRequiredError,
    DirectorBrief,
    EditSessionState,
    ExportCostLedger,
    SampledFramesSummary,
    SceneLockedError,
    UnifiedDirectorConfig,
    plan_scene_revision,
    plan_unified_edit,
    record_correction,
    reset_memory,
    resolve_effective_preferences,
    run_deterministic_qa,
    set_preference,
    set_private_signal_consent,
    timeline_from_dict,
)


def _sample_phase25_packet(duration: float = 10.0) -> tuple[dict, dict]:
    words = [
        {"word": "You", "start": 0.1, "end": 0.4, "source_id": "take_2", "source_start": 0.35, "source_end": 0.65},
        {"word": "have", "start": 0.4, "end": 0.7, "source_id": "take_2", "source_start": 0.65, "source_end": 0.95},
        {"word": "a", "start": 0.7, "end": 0.85, "source_id": "take_2", "source_start": 0.95, "source_end": 1.1},
        {"word": "great", "start": 0.85, "end": 1.2, "source_id": "take_2", "source_start": 1.1, "source_end": 1.45},
        {"word": "idea,", "start": 1.2, "end": 1.65, "source_id": "take_2", "source_start": 1.45, "source_end": 1.9},
        {"word": "but", "start": 2.1, "end": 2.35, "source_id": "take_2", "source_start": 2.35, "source_end": 2.6},
        {"word": "distribution", "start": 2.35, "end": 3.1, "source_id": "take_8", "source_start": 0.4, "source_end": 1.15},
        {"word": "drives", "start": 3.1, "end": 3.6, "source_id": "take_8", "source_start": 1.15, "source_end": 1.65},
        {"word": "75", "start": 3.6, "end": 4.0, "source_id": "take_8", "source_start": 1.65, "source_end": 2.05},
        {"word": "%", "start": 4.0, "end": 4.2, "source_id": "take_8", "source_start": 2.05, "source_end": 2.25},
        {"word": "of", "start": 4.2, "end": 4.4, "source_id": "take_8", "source_start": 2.25, "source_end": 2.45},
        {"word": "growth.", "start": 4.4, "end": 5.1, "source_id": "take_8", "source_start": 2.45, "source_end": 3.15},
        {"word": "So", "start": 5.5, "end": 5.8, "source_id": "take_10", "source_start": 0.1, "source_end": 0.4},
        {"word": "build", "start": 5.8, "end": 6.3, "source_id": "take_10", "source_start": 0.4, "source_end": 0.9},
        {"word": "your", "start": 6.3, "end": 6.6, "source_id": "take_10", "source_start": 0.9, "source_end": 1.2},
        {"word": "audience", "start": 6.6, "end": 7.4, "source_id": "take_10", "source_start": 1.2, "source_end": 2.0},
        {"word": "daily.", "start": 7.4, "end": 9.8, "source_id": "take_10", "source_start": 2.0, "source_end": 4.4},
    ]
    source_map = {
        "version": "1.0",
        "total_raw_duration": 42.0,
        "cut_duration": duration,
        "spans": [
            {
                "span_id": "span_1",
                "source_id": "take_2",
                "source_path": "/tmp/raw_2.mov",
                "source_start": 0.25,
                "source_end": 2.6,
                "cut_start": 0.0,
                "cut_end": 2.35,
                "kept_pauses": [{"start": 1.65, "end": 2.1, "duration": 0.45}],
            },
            {
                "span_id": "span_2",
                "source_id": "take_8",
                "source_path": "/tmp/raw_8.mov",
                "source_start": 0.0,
                "source_end": 3.15,
                "cut_start": 2.35,
                "cut_end": 5.5,
                "kept_pauses": [],
            },
            {
                "span_id": "span_3",
                "source_id": "take_10",
                "source_path": "/tmp/raw_10.mov",
                "source_start": 0.1,
                "source_end": 4.6,
                "cut_start": 5.5,
                "cut_end": duration,
                "kept_pauses": [],
            },
        ],
        "words": words,
        "rejected_takes": [
            {"source_id": "take_1", "cluster_id": "beat_group_2", "score": 87.5, "reason": "outscored by take_8"}
        ],
    }
    transcript = {
        "language": "en",
        "duration_s": duration,
        "text": " ".join(w["word"] for w in words),
        "segments": [{"start": 0.1, "end": 9.8, "words": words}],
        "source_map": source_map,
    }
    return transcript, source_map


def test_model_authorization_policy_blocks_opus_silent_fallbacks_and_unauthorized_escalation():
    tr, sm = _sample_phase25_packet()

    # 1. Missing API key with no injected request_fn and allow_offline_fixture=False must fail explicitly
    with pytest.raises(DirectorAuthRequiredError):
        plan_unified_edit(
            session_id="s_no_key",
            title="Test",
            transcript=tr,
            source_map=sm,
            config=UnifiedDirectorConfig(model=DEFAULT_PLANNER_MODEL, api_key=""),
        )

    # 2. Automatic Opus calls are strictly forbidden
    with pytest.raises(DirectorAuthRequiredError, match="Opus"):
        plan_unified_edit(
            session_id="s_opus",
            title="Test",
            transcript=tr,
            source_map=sm,
            config=UnifiedDirectorConfig(
                model="claude-opus-5-6", api_key="fake", allow_escalation=True, cost_authorized=True
            ),
        )

    # 3. Escalation to Sonnet 5.6 requires BOTH allow_escalation=True AND cost_authorized=True
    with pytest.raises(DirectorAuthRequiredError, match="escalat"):
        plan_unified_edit(
            session_id="s_sonnet_unauth",
            title="Test",
            transcript=tr,
            source_map=sm,
            config=UnifiedDirectorConfig(
                model="claude-sonnet-5-6", api_key="fake", allow_escalation=True, cost_authorized=False
            ),
        )


def test_injected_deepseek_planner_repair_loop_and_asset_priority(tmp_path: Path):
    tr, sm = _sample_phase25_packet(10.0)
    creator_img = tmp_path / "brand_hero.png"
    creator_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    approved = AssetRef(
        asset_id="creator_logo",
        path=str(creator_img),
        kind="photo",
        provider="creator_approved",
        license="creator_owned",
    )

    calls = {"n": 0}

    def fake_deepseek(prompt: str) -> str:
        calls["n"] += 1
        assert "creator_logo" in prompt
        assert "Just edit it" in prompt
        if calls["n"] == 1:
            # Deliberate QA failure: gap between scene_1 (0..4) and scene_2 (5.5..10)
            return json.dumps({
                "title": "Distribution",
                "duration": 10.0,
                "art_direction": {"preset": "minimal_editorial"},
                "camera_tracks": [{"start": 0.0, "end": 10.0, "caption_y": 0.695}],
                "captions": [{"start": 0.1, "end": 4.0, "lead": "You have a", "hero": "great idea"}],
                "scenes": [
                    {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 4.0, "params": {"motion": "push_in"}},
                    {"id": "scene_2", "primitive": "full_bleed_broll", "start": 5.5, "end": 10.0, "params": {"asset_id": "creator_logo", "motion": "ken_burns_in", "grade": "warm"}},
                ],
            })
        # Attempt 2 receives exact error message and fixes the gap cleanly!
        assert "scene_gap" in prompt
        return json.dumps({
            "title": "Distribution",
            "duration": 10.0,
            "art_direction": {"preset": "minimal_editorial"},
            "camera_tracks": [{"start": 0.0, "end": 10.0, "caption_y": 0.695}],
            "captions": [
                {"start": 0.1, "end": 3.5, "lead": "You have a", "hero": "great idea"},
                {"start": 5.5, "end": 9.8, "lead": "Build your", "hero": "audience daily"},
            ],
            "scenes": [
                {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 3.5, "params": {"motion": "push_in"}},
                {"id": "scene_2", "primitive": "full_bleed_broll", "start": 3.5, "end": 6.0, "params": {"asset_id": "creator_logo", "motion": "ken_burns_in", "grade": "warm"}},
                {"id": "scene_3", "primitive": "full_bleed_broll", "start": 6.0, "end": 7.5, "params": {"asset_id": "missing_stock", "motion": "ken_burns_in", "grade": "moody", "overlay_text": "AUDIENCE"}},
                {"id": "scene_4", "primitive": "speaker_camera", "start": 7.5, "end": 10.0, "params": {"motion": "none"}},
            ],
        })

    res = plan_unified_edit(
        session_id="sess_repair",
        title="Distribution",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(approved_assets=[approved]),
        request_fn=fake_deepseek,
    )
    assert res.ok is True
    assert res.attempts == 2
    assert len(res.repair_history) == 1
    assert res.qa_report.passed is True
    # Approved asset preserved in scene_2
    assert res.timeline.scenes[1].params["asset_id"] == "creator_logo"
    assert res.timeline.assets["creator_logo"].provider == "creator_approved"
    # Missing unretrieved asset gracefully degraded to kinetic_typo (zero broken refs!)
    assert res.timeline.scenes[2].primitive == "kinetic_typo"
    # Cost ledger tracked initial call + retry separately, distinguishing actual ($0 free credits) vs commercial (>0)
    cost = res.cost_ledger.summary()
    assert cost["retries"] == 1
    assert cost["actual_spend_usd"] == 0.0
    assert cost["commercial_cost_usd"] > 0.0


def test_3scope_memory_video1_to_video2_and_consent_and_reset():
    mem = CreatorMemory(creator_id="creator_sid")
    assert mem.consent_private_signals is False

    # Video 1: one-off correction (remember=False) MUST NOT persist into creator_defaults
    r1 = record_correction(
        mem, video_id="vid_1", key="art_direction_preset", value="high_energy_premium", remember=False
    )
    assert r1["persisted"] is False
    assert r1["signal_logged"] is False
    assert "art_direction_preset" not in mem.creator_defaults

    # Grant private signal consent & explicitly "remember this" for caption_y + TH2 style
    set_private_signal_consent(mem, True)
    r2 = record_correction(
        mem, video_id="vid_1", key="caption_y", value=0.76, remember=True, target_scope="creator_defaults"
    )
    r3 = record_correction(
        mem, video_id="vid_1", key="style_influence", value="th2", remember=True, target_scope="creator_defaults"
    )
    # Also save a content-type preference ONLY for product_showcase
    set_preference(mem, scope="content_type_prefs", content_type="product_showcase", key="default_flip_x", value=True)
    set_preference(mem, scope="content_type_prefs", content_type="product_showcase", key="art_direction_preset", value="warm_documentary")
    assert r2["persisted"] is True and r2["signal_logged"] is True and r3["persisted"] is True
    assert len(mem.private_signals) == 2

    # Video 2 (educational): inherits remembered caption_y=0.76 & th2, NOT Video 1's one-off preset, NOT product flip_x
    tr, sm = _sample_phase25_packet(10.0)
    res_v2_edu = plan_unified_edit(
        session_id="vid_2_edu",
        title="Video 2 Educational",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(content_type="educational"),
        memory=mem,
        allow_offline_fixture=True,
    )
    assert res_v2_edu.timeline.camera_tracks[0].caption_y == pytest.approx(0.76, abs=1e-3)
    assert res_v2_edu.timeline.art_direction.preset == "minimal_editorial"  # from remembered th2
    assert res_v2_edu.timeline.camera_tracks[0].flip_x is False

    # Video 2 (product_showcase): inherits content_type_prefs override (warm_documentary + flip_x=True)
    res_v2_prod = plan_unified_edit(
        session_id="vid_2_prod",
        title="Video 2 Product",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(content_type="product_showcase"),
        memory=mem,
        allow_offline_fixture=True,
    )
    assert res_v2_prod.timeline.art_direction.preset == "warm_documentary"
    assert res_v2_prod.timeline.camera_tracks[0].flip_x is True

    # Project-only direction overrides both without mutating memory
    eff = resolve_effective_preferences(
        mem, content_type="product_showcase", project_only={"art_direction_preset": "educational_explainer"}
    )
    assert eff["preferences"]["art_direction_preset"] == "educational_explainer"
    assert mem.content_type_prefs["product_showcase"]["art_direction_preset"] == "warm_documentary"

    # Revoking consent purges private signals; reset_memory clears durable preferences cleanly
    set_private_signal_consent(mem, False, purge_on_revoke=True)
    assert mem.private_signals == []
    reset_memory(mem, scope="all")
    assert mem.creator_defaults == {} and mem.content_type_prefs == {}


def test_reversibility_scene_locks_visual_swap_take_restore_undo_and_explicit_export(tmp_path: Path):
    tr, sm = _sample_phase25_packet(10.0)
    img1 = tmp_path / "a1.jpg"
    img2 = tmp_path / "a2.jpg"
    img1.write_bytes(b"\xff\xd8\xff" + b"\x00" * 64)
    img2.write_bytes(b"\xff\xd8\xff" + b"\x00" * 64)

    res = plan_unified_edit(
        session_id="sess_rev",
        title="Reversible Edit",
        transcript=tr,
        source_map=sm,
        brief=DirectorBrief(
            approved_assets=[AssetRef(asset_id="img1", path=str(img1), provider="creator_approved", license="creator_owned")]
        ),
        raw_sources={"take_1": "/tmp/raw_1.mov", "take_2": "/tmp/raw_2.mov", "take_8": "/tmp/raw_8.mov", "take_10": "/tmp/raw_10.mov"},
        allow_offline_fixture=True,
    )
    sess: EditSessionState = res.session
    v1_scenes = list(sess.current_version.timeline_dict["scenes"])
    assert sess.current_version.version_id == "v1"

    # 1. Lock scene_1 -> trying to edit or chat-revise scene_1 raises SceneLockedError
    sess.lock_scene("scene_1")
    with pytest.raises(SceneLockedError):
        sess.patch_scene("scene_1", params_patch={"motion": "punch_in"})

    # 2. Replace ONE visual in scene_2 without touching scene_1 or any other scene
    visual_scene_id = next(sc["id"] for sc in v1_scenes if sc["id"] != "scene_1")
    sess.patch_scene(visual_scene_id, primitive="full_bleed_broll", params_patch={"asset_id": "img1", "motion": "ken_burns_in", "grade": "warm"})
    v_swap = sess.replace_scene_visual(
        visual_scene_id,
        AssetRef(asset_id="img2", path=str(img2), provider="openverse", license="CC0"),
        reason="creator_swapped_photo",
    )
    assert v_swap.changed_scene_ids == (visual_scene_id,)
    assert sess.current_version.timeline_dict["scenes"][0] == v1_scenes[0]  # scene_1 untouched!

    # 3. Conversational revision touches ONLY unlocked target scene & preserves locked scene_1
    rev_out = plan_scene_revision(
        session=sess,
        instruction="Make visual scene moodier",
        target_scene_ids=[visual_scene_id],
        request_fn=lambda _: json.dumps({
            "revised_scenes": [
                {
                    "id": visual_scene_id,
                    "primitive": "full_bleed_broll",
                    "params": {"asset_id": "img2", "motion": "ken_burns_out", "grade": "moody"},
                }
            ]
        }),
    )
    assert rev_out["ok"] is True
    assert rev_out["changed_scene_ids"] == [visual_scene_id]
    assert sess.current_version.timeline_dict["scenes"][0] == v1_scenes[0]

    # 4. Restore alternate take_1 on span_2, then undo back to take_8!
    v_restored = sess.restore_alternate_take("span_2", "take_1", source_start=0.2, source_end=3.35)
    assert sess.current_source_map["spans"][1]["source_id"] == "take_1"
    sess.undo()
    assert sess.current_source_map["spans"][1]["source_id"] == "take_8"
    assert sess.current_version.version_id != v_restored.version_id

    # 5. Export guard: blocked until explicit approval AND explicit_export_requested=True
    with pytest.raises(ApprovalRequiredError):
        sess.export_approved(lambda tl: {"ok": True}, explicit_export_requested=False)
    with pytest.raises(ApprovalRequiredError):
        sess.export_approved(lambda tl: {"ok": True}, explicit_export_requested=True)

    approved_id = sess.approve_current()
    exported = sess.export_approved(lambda tl: {"ok": True, "scenes": len(tl.scenes)}, explicit_export_requested=True)
    assert exported["exported_version_id"] == approved_id
    assert exported["render"]["ok"] is True


def test_cost_ledger_and_deterministic_qa_gate():
    ledger = ExportCostLedger(job_id="job_cost_test")
    ledger.record(stage="transcription", provider="whispercpp_local", model_or_op="base.en", actual_spend_usd=0.0, commercial_cost_usd=0.009)
    ledger.record(stage="planning", provider="jarvislabs_deepseek", model_or_op=DEFAULT_PLANNER_MODEL, actual_spend_usd=0.0, commercial_cost_usd=0.0012)
    ledger.record(stage="storage", provider="cloudflare_r2", model_or_op="clip_vault", actual_spend_usd=None, commercial_cost_usd=None, unknown_reason="egress_not_metered_locally")
    ledger.record(stage="rendering", provider="loq_ffmpeg", model_or_op="unified_compositor", actual_spend_usd=0.0, commercial_cost_usd=0.0024)
    ledger.mark_export_succeeded()

    s = ledger.summary()
    assert s["actual_spend_usd"] == 0.0
    assert s["commercial_cost_usd"] == pytest.approx(0.0126, abs=1e-6)
    assert len(s["unknown_items"]) == 1
    assert s["unknown_items"][0]["stage"] == "storage"
    assert s["actual_cost_per_successful_export_usd"] == 0.0
    assert s["commercial_cost_per_successful_export_usd"] == pytest.approx(0.0126, abs=1e-6)

    # Deterministic QA catches export sync drift & unsafe caption_y
    tl = timeline_from_dict({
        "title": "QA Test",
        "duration": 5.0,
        "camera_tracks": [{"start": 0.0, "end": 5.0, "caption_y": 0.92}],
        "scenes": [{"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 5.0, "params": {}}],
    })
    qa = run_deterministic_qa(tl, render_report={"ok": True, "av_sync_delta_ms": 85.0, "duration": 5.0, "width": 1080, "height": 1920})
    assert qa.passed is False
    codes = {e.code for e in qa.errors}
    assert "caption_y_unsafe" in codes
    assert "av_sync_drift" in codes


def test_camera_tracks_non_dict_coercion_with_remembered_prefs():
    mem = CreatorMemory(creator_id="coerce_test")
    set_preference(mem, scope="creator_defaults", key="art_direction_preset", value="premium_dark")
    set_preference(mem, scope="creator_defaults", key="default_flip_x", value=False)
    set_preference(mem, scope="creator_defaults", key="caption_y", value=0.72)

    # Simulate an LLM emitting a string inside camera_tracks AND malformed captions lacking start/end
    malformed_payload = json.dumps({
        "title": "Coerce Test",
        "duration": 6.0,
        "art_direction": {"preset": "editorial_cobalt"},
        "captions": [{"text": "missing timestamps"}],
        "camera_tracks": ["main_camera"],
        "scenes": [
            {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 6.0, "params": {}},
        ],
    })
    res = plan_unified_edit(
        session_id="sess_coerce_1",
        title="Coerce Test",
        transcript={"text": "Hello world test", "words": [{"word": "Hello", "start": 0.0, "end": 1.0}]},
        source_map={"cut_duration": 6.0, "spans": [{"span_id": "span_1", "source_id": "s1", "source_start": 0.0, "source_end": 6.0, "cut_start": 0.0, "cut_end": 6.0}]},
        memory=mem,
        request_fn=lambda _prompt: malformed_payload,
    )
    assert res.ok is True
    assert len(res.timeline.camera_tracks) == 1
    assert res.timeline.camera_tracks[0].flip_x is False
    assert res.timeline.camera_tracks[0].caption_y == pytest.approx(0.72, abs=0.01)
    assert res.timeline.art_direction.palette.dark.upper() == "#0C101C"


def test_caption_highlight_deduplication_requires_transcript_evidence():
    from backend.pipeline.unified_edit.director import _trim_unspoken_caption_echoes

    captions = [
        {"lead": "Zero Dark Roast", "hero": "roast"},
        {"lead": "contains 75 mg", "hero": "75 mg"},
        {"lead": "go", "hero": "go"},
        {"lead": "move fast", "hero": "fast"},
        {"lead": "new car", "hero": "car"},
        {"lead": "a cart", "hero": "art"},
    ]
    words = [{"word": w} for w in "Zero dark roast contains 75 mg go go move fast fast a cart".split()]
    _trim_unspoken_caption_echoes(captions, words)
    assert [c["lead"] for c in captions] == ["Zero Dark", "contains", "go", "move fast", "new car", "a cart"]
    assert captions[0]["hero"] == "Roast"
    assert captions[1]["hero"] == "75 mg"


def test_adjacent_highlight_echo_requires_an_exact_single_reading():
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    original = [
        {"start": 0, "end": 1, "lead": "this is", "hero": "Green tea"},
        {"start": 1, "end": 2, "lead": "green tea", "hero": "with mint"},
    ]
    for line, expected in [
        ("this is green tea with mint", ""),
        ("this is green tea green tea with mint", "green tea"),
        ("this is green tea and mint", "green tea"),
    ]:
        caps = [dict(c) for c in original]
        words = [{"word": w, "start": i, "end": i + 1} for i, w in enumerate(line.split())]
        _align_verbatim_captions(caps, words, len(words))
        assert caps[1]["lead"] == expected
        if not expected:
            assert caps[0]["end"] == caps[1]["start"] == 4
            assert caps[1]["hero"] == "with mint"


def test_trim_rolling_captions_only_with_complete_timed_transcript_coverage():
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    words = [{"word": w, "start": i, "end": i + 1} for i, w in enumerate(
        "try our cold brew with 40 mg of caffeine".split()
    )]
    caps = [
        {"start": 0, "end": 2, "lead": "Try our", "hero": "cold brew"},
        {"start": 2, "end": 5, "lead": "cold brew with", "hero": "40"},
        {"start": 5, "end": 7, "lead": "40 mg of", "hero": "caffeine"},
        {"start": 7, "end": 9, "lead": "mg of", "hero": "caffeine."},
    ]
    for change in ({"start": 7.5}, {"hero": "sugar"}, {"underline_start": 7.5}):
        invalid = [*caps[:-1], dict(caps[-1], **change)]
        candidate = [dict(c) for c in invalid]
        _align_verbatim_captions(candidate, words, 9)
        assert candidate == invalid
    _align_verbatim_captions(caps, words, 9)
    assert [" ".join((c["lead"], c["hero"])).strip() for c in caps] == [
        "Try our", "cold brew with", "40 mg", "of caffeine.",
    ]


def test_rolling_caption_keeps_word_only_covered_by_previous_cue():
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    words = [{"word": w, "start": i, "end": i + 1} for i, w in enumerate("take the next train home".split())]
    caps = [
        {"start": 0, "end": 2, "lead": "Take the next", "hero": "train"},
        {"start": 2, "end": 5, "lead": "train", "hero": "home."},
    ]
    _align_verbatim_captions(caps, words, 5)
    assert caps[0]["hero"] == "Take the next"
    assert caps[0]["end"] == caps[1]["start"] == 3
    assert caps[1]["lead"] == "train"


def test_verbatim_caption_alignment_is_all_or_nothing():
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    words = [{"word": text, "start": i, "end": i + 1} for i, text in enumerate(("has", "75", "mg"))]
    caps = [
        {"start": 0, "end": .4, "hero": "Has"},
        {"start": .4, "end": 2, "lead": "75", "hero": "mg.", "underline_start": .6},
        {"start": 2, "end": 3, "hero": ""},
    ]
    for invalid in (words[:-1], [*words[:2], dict(words[2], word="grams")], [*words, words[0]]):
        unchanged = [dict(c) for c in caps]
        _align_verbatim_captions(unchanged, invalid, 3)
        assert unchanged == caps
    _align_verbatim_captions(caps, words, 3)
    assert [(c["start"], c["end"]) for c in caps] == [(0, 1), (1, 3)]
    assert caps[1]["underline_start"] == pytest.approx(1.2)


@pytest.mark.parametrize("value,unit", [("75", "mg"), ("1.5", "kg")])
def test_split_measurement_stays_together_at_number_onset(value, unit):
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    words = [{"word": w, "start": i, "end": i + 1} for i, w in enumerate(["contains", value, unit, "of", "salt"])]
    caps = [
        {"start": 0, "end": 2, "lead": "contains", "hero": value},
        {"start": 2, "end": 5, "lead": unit + " of", "hero": "salt"},
    ]
    _align_verbatim_captions(caps, words, 5)
    assert caps[0] == {"start": 0, "end": 1, "lead": "", "hero": "contains"}
    assert caps[1] == {"start": 1, "end": 5, "lead": f"{value} {unit} of", "hero": "salt"}


@pytest.mark.parametrize("lead,hero", [
    ("and it has", "75 mg"),
    ("and it has 75", "mg"),
    ("and it has 75 mg", "of caffeine"),
    ("it weighs", "1.5 kg."),
])
def test_grouped_measurement_waits_for_number_even_when_already_paired(lead, hero):
    from backend.pipeline.unified_edit.director import _align_verbatim_captions

    tokens = (lead + " " + hero).split()
    words = [{"word": w, "start": i / 2, "end": (i + 1) / 2} for i, w in enumerate(tokens)]
    caps = [{"start": 0, "end": 4, "lead": lead, "hero": hero}]
    _align_verbatim_captions(caps, words, 5)
    index = next(i for i, token in enumerate(tokens) if token[0].isdigit())
    assert len(caps) == 2
    assert caps[0]["end"] == caps[1]["start"] == words[index]["start"]
    assert caps[0]["hero"].split() == tokens[:index]
    assert (caps[1]["lead"] + " " + caps[1]["hero"]).split() == tokens[index:]


def test_invisible_planner_text_uses_preset_before_approval():
    from backend.pipeline.unified_edit.director import _normalize_llm_timeline_dict

    def palette(colors):
        plan = {"art_direction": {"palette": colors}, "scenes": []}
        return _normalize_llm_timeline_dict(plan, duration=3, title="contrast")["art_direction"]["palette"]

    assert palette({"background": "#0E0E10", "ink": "#111111"}) == {}
    assert palette({"dark": "#eeeeee", "light_text": "#ffffff"}) == {}
    valid = {"paper": "#FFFFFF", "ink": "#242424", "primary": "#003388"}
    assert palette(valid) == valid


def test_protected_demo_keeps_source_visible_even_when_product_type_is_uncertain():
    from backend.pipeline.unified_edit.director import _protect_product_demonstrations
    from backend.pipeline.unified_edit.semantic_vision import SemanticFrameObservation, SemanticVisionSummary

    vision = SemanticVisionSummary(available=True, status="live_vlm", observations=(
        SemanticFrameObservation(1, "a", 2, demonstration_active=True, protected_moment_candidate=True),
        SemanticFrameObservation(2, "a", 3, expression="smiling", protected_moment_candidate=True),
    ))
    plan = {"scenes": [
        {"id": str(i), "start": i, "end": i+1, "primitive": "kinetic_typo",
         "params": {"hero": "75 mg", "intensity": "peak", "hide_captions": True}}
        for i in range(3)
    ]}
    _protect_product_demonstrations(plan, vision)
    assert [s["primitive"] for s in plan["scenes"]] == ["kinetic_typo", "speaker_camera", "kinetic_typo"]
    assert plan["scenes"][1]["params"] == {
        "transition_in": "cut", "intensity": "peak", "fit_mode": "fit_width", "motion": "none",
    }
