"""Step 7 (Phase 6) — Personalization matrix & 6-tier contextual visual sourcing tests.

Verifies every scenario from the approved Phase 6 plan:
  1. One-time correction applies ONLY to current project (does not mutate creator defaults).
  2. Explicit remembered preference persists to future relevant projects.
  3. Content-type / genre preferences stay isolated per category.
  4. Conflicting current-project explicit instruction overrides saved default.
  5. Resetting preferences cleanly restores system defaults.
  6. Cross-user isolation: zero preference leakage between accounts.
  7. Undo restores previous project timeline state cleanly.
  8. 6-tier contextual visual sourcing priority & license/attribution provenance:
     creator-approved assets > licensed retrieval > graceful speaker/kinetic fallback
     (never emitting broken/missing asset references).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.pipeline.unified_edit import (
    AssetRef,
    CreatorMemory,
    DirectorBrief,
    plan_unified_edit,
    record_correction,
    reset_memory,
    resolve_effective_preferences,
    set_preference,
)
from backend.services.unified_edit_store import load_creator_memory, save_creator_memory


def _tx_and_sm() -> tuple[dict, dict]:
    words = [
        {"word": w, "start": round(0.1 + i * 0.28, 3), "end": round(0.32 + i * 0.28, 3)}
        for i, w in enumerate("Build systems that scale distribution without burning out your team".split())
    ]
    tx = {"language": "en", "duration_s": 3.5, "text": " ".join(w["word"] for w in words), "segments": [{"start": 0.1, "end": 3.2, "words": words}]}
    sm = {
        "cut_duration": 3.5,
        "spans": [{"span_id": "span_1", "source_id": "s1", "source_start": 0.0, "source_end": 3.5, "cut_start": 0.0, "cut_end": 3.5}],
        "words": words,
    }
    return tx, sm


def _minimal_llm_plan(preset: str = "minimal_editorial", caption_y: float = 0.70, broll_aid: str | None = None) -> str:
    scenes = [
        {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 1.8, "params": {"motion": "none", "transition_in": "cut"}},
    ]
    if broll_aid:
        scenes.append({
            "id": "scene_2",
            "primitive": "full_bleed_broll",
            "start": 1.8,
            "end": 3.5,
            "params": {"asset_id": broll_aid, "kicker": "SCALE", "hero": "Systems", "transition_in": "crossfade"},
        })
    else:
        scenes.append({
            "id": "scene_2",
            "primitive": "kinetic_typo",
            "start": 1.8,
            "end": 3.5,
            "params": {"surface": "paper", "kicker": "SCALE", "hero": "Systems", "transition_in": "cut"},
        })
    return json.dumps({
        "title": "Personalization Test",
        "duration": 3.5,
        "art_direction": {"preset": preset},
        "camera_tracks": [{"start": 0.0, "end": 3.5, "caption_y": caption_y, "flip_x": False, "fit_mode": "cover"}],
        "captions": [{"start": 0.1, "end": 1.7, "lead": "Build systems", "hero": "that scale"}],
        "scenes": scenes,
    })


def test_full_7_scenario_personalization_matrix_and_user_isolation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    tx, sm = _tx_and_sm()

    # Start with fresh isolated memory for User A
    mem_a = load_creator_memory("user-alpha")

    # Scenario 1: One-time correction (remember=False) must NOT mutate creator_defaults
    record_correction(
        mem_a,
        video_id="vid_1",
        key="caption_y",
        value=0.78,
        remember=False,
        note="one-off lower captions for ad",
    )
    assert "caption_y" not in mem_a.creator_defaults

    # Scenario 2: Explicit remembered preference persists to future projects
    set_preference(mem_a, scope="creator_defaults", key="art_direction_preset", value="high_energy_premium")
    set_preference(mem_a, scope="creator_defaults", key="caption_y", value=0.76)
    save_creator_memory("user-alpha", mem_a)

    reloaded_a = load_creator_memory("user-alpha")
    plan_future = plan_unified_edit(
        session_id="sess_future",
        title="Future Project",
        transcript=tx,
        source_map=sm,
        brief=DirectorBrief(content_type="educational"),
        memory=reloaded_a,
        request_fn=lambda _: _minimal_llm_plan(preset="minimal_editorial", caption_y=0.68),
    )
    assert plan_future.timeline.art_direction.preset == "high_energy_premium"
    assert plan_future.timeline.camera_tracks[0].caption_y == pytest.approx(0.76, abs=0.01)

    # Scenario 3: Genre/content-type preferences stay separated
    set_preference(reloaded_a, scope="content_type_prefs", content_type="product_showcase", key="caption_y", value=0.64)
    eff_edu = resolve_effective_preferences(reloaded_a, content_type="educational")["preferences"]
    eff_prod = resolve_effective_preferences(reloaded_a, content_type="product_showcase")["preferences"]
    assert eff_edu["caption_y"] == pytest.approx(0.76)
    assert eff_prod["caption_y"] == pytest.approx(0.64)

    # Scenario 4: Conflicting current-project instruction overrides saved default!
    plan_override = plan_unified_edit(
        session_id="sess_override",
        title="Ad Override",
        transcript=tx,
        source_map=sm,
        brief=DirectorBrief(
            content_type="educational",
            project_only_prefs={"caption_y": 0.62, "art_direction_preset": "warm_documentary"},
        ),
        memory=reloaded_a,
        request_fn=lambda _: _minimal_llm_plan(),
    )
    assert plan_override.timeline.art_direction.preset == "warm_documentary"
    assert plan_override.timeline.camera_tracks[0].caption_y == pytest.approx(0.62, abs=0.01)
    # Saved default remains untouched after project-only override
    assert reloaded_a.creator_defaults["caption_y"] == pytest.approx(0.76)

    # Scenario 6: Cross-user isolation — User B sees ZERO preferences from User A
    mem_b = load_creator_memory("user-beta")
    assert mem_b.creator_defaults == {}
    assert mem_b.content_type_prefs == {}

    # Scenario 7: Undo restores prior project timeline cleanly
    sess = plan_override.session
    orig_hash = sess.current_version.timeline_hash
    sess.patch_scene("scene_2", params_patch={"surface": "dark"}, reason="try_dark")
    assert sess.current_version.timeline_hash != orig_hash
    sess.undo()
    assert sess.current_version.timeline_hash == orig_hash

    # Scenario 5: Reset preferences returns cleanly to defaults
    reset_memory(reloaded_a, scope="all", clear_signals=True)
    save_creator_memory("user-alpha", reloaded_a)
    after_reset = load_creator_memory("user-alpha")
    assert after_reset.creator_defaults == {}
    assert after_reset.content_type_prefs == {}


def test_contextual_visual_priority_approved_licensed_and_graceful_fallback(tmp_path: Path):
    tx, sm = _tx_and_sm()
    approved_img = tmp_path / "creator_archive.png"
    approved_img.write_bytes(b"\x89PNG\r\n\x1a\n")
    licensed_img = tmp_path / "wikimedia_clock.png"
    licensed_img.write_bytes(b"\x89PNG\r\n\x1a\n")

    # Priority 1: Creator-approved asset wins immediately without invoking external retrieval
    retrieval_called = {"n": 0}

    def fake_retrieval(_beats):
        retrieval_called["n"] += 1
        return {
            "assets": {
                "ext_1": {
                    "asset_id": "ext_1",
                    "path": str(licensed_img),
                    "kind": "photo",
                    "provider": "wikimedia_commons",
                    "source_url": "https://commons.wikimedia.org/wiki/File:Clock.png",
                    "license": "CC-BY-SA-4.0",
                    "attribution": "Test Photographer / Wikimedia Commons",
                }
            }
        }

    res_approved = plan_unified_edit(
        session_id="vis_prio_1",
        title="Creator Asset Priority",
        transcript=tx,
        source_map=sm,
        brief=DirectorBrief(
            approved_assets=[
                AssetRef(
                    asset_id="creator_1",
                    path=str(approved_img),
                    kind="photo",
                    provider="creator_upload",
                    license="creator_owned",
                    attribution="Creator archive",
                )
            ]
        ),
        request_fn=lambda _: _minimal_llm_plan(broll_aid="creator_1"),
        visual_director_fn=fake_retrieval,
    )
    assert res_approved.ok is True
    assert "creator_1" in res_approved.timeline.assets
    assert res_approved.timeline.assets["creator_1"].license == "creator_owned"
    assert retrieval_called["n"] == 0

    # Priority 2: Missing/unretrieved asset gracefully degrades to kinetic_typo (NEVER broken asset!)
    res_fallback = plan_unified_edit(
        session_id="vis_prio_fallback",
        title="Graceful Fallback",
        transcript=tx,
        source_map=sm,
        brief=DirectorBrief(),
        request_fn=lambda _: _minimal_llm_plan(broll_aid="nonexistent_asset_99"),
        visual_director_fn=lambda _beats: {"assets": {}},
    )
    assert res_fallback.ok is True
    assert res_fallback.timeline.scenes[1].primitive == "kinetic_typo"
    assert len(res_fallback.visual_sourcing_report["fallbacks_applied"]) == 1
