"""Wave 2 (D2) tests: story beats, DeepSeek direction, 7-point validation, repair, taste rules, and cancel."""

from __future__ import annotations

import json
import threading
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.database.models import UserModel
from backend.pipeline.edit_director_v2 import (
    direct_edit_v2,
    extract_story_beats,
    repair_or_simplify_decision,
    validate_beat_decision,
)
from backend.pipeline.edit_profiles import DEFAULT_GO_MODEL, resolve_profile
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.routers import auth_router, edit_router
from backend.services.edit_taste import apply_rules, extract_rules

HASH = "a" * 64


def _doc(y_pct: float | None = None, *, with_matte: bool = False) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "clip_id": "clip_d2",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 6.0,
        "source": {"path": "source.mp4", "sha256": HASH},
        "layout_segments": [{"type": "single_face", "t0": 0.0, "t1": 6.0, "crops": []}],
        "captions": [
            {
                "t0": 0.0,
                "t1": 2.0,
                "y_pct": y_pct,
                "anim": "pop",
                "words": [
                    {"w": "Revenue", "t0": 0.0, "t1": 0.5},
                    {"w": "grew", "t0": 0.5, "t1": 1.0},
                    {"w": "40%", "t0": 1.0, "t1": 1.8},
                ],
            }
        ],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "1.0.0"},
    }
    if with_matte:
        doc["matte_ranges"] = [
            {"t0": 0.0, "t1": 6.0, "enabled": True, "cutout_path": "cut.webm", "qc": {"accepted": True}}
        ]
    return doc


def _transcript() -> dict[str, Any]:
    return {
        "segments": [
            {
                "words": [
                    {"id": "w1", "w": "Revenue", "t0": 0.0, "t1": 0.5},
                    {"id": "w2", "w": "grew", "t0": 0.5, "t1": 1.0},
                    {"id": "w3", "w": "40%.", "t0": 1.0, "t1": 1.8},
                    {"id": "w4", "w": "Not", "t0": 2.5, "t1": 2.9},
                    {"id": "w5", "w": "50%", "t0": 2.9, "t1": 3.4},
                    {"id": "w6", "w": "today.", "t0": 3.4, "t1": 4.0},
                ]
            }
        ]
    }


def test_go_profile_defaults_to_deepseek_v41_flash():
    assert DEFAULT_GO_MODEL == "deepseek-v4.1-flash-1214"
    profile = resolve_profile("go")
    assert profile.model == "deepseek-v4.1-flash-1214"


def test_story_beats_and_seven_point_validation():
    beats = extract_story_beats(_transcript(), duration=6.0)
    assert len(beats) == 2
    assert beats[0]["numbers"] == [("40", "%")]
    assert beats[0]["negated"] is False
    assert beats[1]["negated"] is True

    doc = _doc()
    # 1. Plain footage allowed
    ok, errs = validate_beat_decision({"kind": "speaker"}, beat=beats[0], document=doc)
    assert ok and errs == []

    # 2. Missing evidence & unit mismatch fail closed
    ok, errs = validate_beat_decision(
        {"kind": "overlay", "spec_id": "gfx_kinetic_stat", "stat_value": "99", "stat_unit": "%"},
        beat=beats[0],
        document=doc,
    )
    assert not ok and "missing_evidence" in errs

    ok, errs = validate_beat_decision(
        {"kind": "overlay", "spec_id": "gfx_kinetic_stat", "stat_value": "40", "stat_unit": "x"},
        beat=beats[0],
        document=doc,
    )
    assert not ok and "unit_mismatch" in errs

    # 3. Negated claim cannot emit affirmative stat
    ok, errs = validate_beat_decision(
        {"kind": "overlay", "spec_id": "gfx_kinetic_stat", "stat_value": "50", "stat_unit": "%"},
        beat=beats[1],
        document=doc,
    )
    assert not ok and "negated_claim" in errs

    # 4. Foreign asset rejected
    ok, errs = validate_beat_decision(
        {"kind": "overlay", "spec_id": "gfx_lower_third", "asset_id": "foreign_1", "text": "x"},
        beat=beats[0],
        document=doc,
        owned_assets=("owned_1",),
    )
    assert not ok and "foreign_asset" in errs

    # 5. Backdrop without whole-span matte rejected, then repaired locally once to overlay
    resolved, repaired, reasons = repair_or_simplify_decision(
        {
            "beat_id": beats[0]["beat_id"],
            "kind": "backdrop",
            "spec_id": "bd_word_behind",
            "anchor_word_id": "missing_word",
            "text": "40%",
        },
        beat=beats[0],
        document=doc,
    )
    assert repaired is True and reasons == []
    assert resolved["kind"] == "overlay"
    assert resolved["anchor_word_id"] == "w1"

    # 6. Mouth overlap on bottom anchor repairs locally to top anchor
    resolved_mouth, repaired_mouth, _ = repair_or_simplify_decision(
        {
            "beat_id": beats[0]["beat_id"],
            "kind": "overlay",
            "spec_id": "gfx_kinetic_stat",
            "stat_value": "40",
            "stat_unit": "%",
            "anchor": "bottom",
            "text": "40%",
        },
        beat=beats[0],
        document=doc,
        mouth_boxes=[(0.2, 0.75, 0.4, 0.1)],
    )
    assert repaired_mouth is True and resolved_mouth["anchor"] == "top"


def test_direct_edit_v2_and_learned_taste_rule_on_second_upload():
    events = [
        {
            "kind": "caption_move",
            "scene_ref": {"kind": "caption", "index": 0},
            "before": {"y_pct": 78.0},
            "after": {"y_pct": 88.0},
            "t_on_timeline": 1.0,
        }
        for _ in range(3)
    ]
    rules = extract_rules(events, creator_id="creator-1", min_support=3)
    assert len(rules) == 1

    def fake_deepseek(_prompt: str) -> str:
        return json.dumps([
            {
                "beat_id": "beat_0",
                "kind": "overlay",
                "spec_id": "gfx_kinetic_stat",
                "stat_value": "40",
                "stat_unit": "%",
                "anchor": "bottom",
                "anchor_word_id": "w3",
                "text": "40%",
            },
            {
                "beat_id": "beat_1",
                "kind": "overlay",
                "spec_id": "gfx_kinetic_stat",
                "stat_value": "50",
                "stat_unit": "%",
                "text": "50%",
            },
        ])

    second_upload_doc = _doc(y_pct=None)
    updated_doc, beats, decisions, receipt = direct_edit_v2(
        second_upload_doc,
        transcript=_transcript(),
        taste_rules=rules,
        request_fn=fake_deepseek,
    )
    assert receipt["beat_count"] == 2
    assert receipt["taste_rules_applied"] == 1
    assert decisions[0]["spec_id"] == "gfx_kinetic_stat"
    # Negated beat_1 simplified to plain speaker footage
    assert decisions[1]["kind"] == "speaker"
    # Learned taste rule applied to second upload with measured effect
    assert updated_doc["captions"][0]["y_pct"] == 88.0
    assert apply_rules(_doc(y_pct=None), rules)["captions"][0]["y_pct"] == 88.0


def test_cancel_token_and_cancel_endpoint(tmp_path):
    src = tmp_path / "src.mp4"
    src.write_bytes(b"0" * 1024)
    token = threading.Event()
    token.set()
    res = run_edit_stages(
        ClipWindow(clip_id="c_cancel", source_path=str(src), start=0.0, end=2.0),
        providers=Providers(),
        emit=False,
        cancel_token=token,
    )
    assert not res.ok
    assert any("cancelled" in err for err in res.errors)

    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[auth_router.get_current_user] = lambda: UserModel(
        id="u1", auth_user_id="u1", email="deeprajsharma592@gmail.com", role="creator", name="T"
    )
    client = TestClient(app)

    run = edit_router.RunState(
        run_id="edit_cancel_test",
        request=edit_router.AnalyzeRequest(clip_id="c1", source_path=str(src), start=0.0, end=2.0),
        source_path=str(src),
        user_id="u1",
        status="running",
    )
    with edit_router._RUNS_LOCK:
        edit_router._RUNS[run.run_id] = run
    try:
        resp = client.post(f"/api/v1/edit/runs/{run.run_id}/cancel")
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
        assert resp.json()["charges"] == 0
        assert run.cancel_event.is_set()
    finally:
        with edit_router._RUNS_LOCK:
            edit_router._RUNS.pop(run.run_id, None)


# --------------------------------------------------------------------------- #
# D2 wiring into run_edit_stages (real Edit path + cache + taste rules)
# --------------------------------------------------------------------------- #


def _stage_transcript() -> dict[str, Any]:
    # The numeric proof starts after the opening hook window so both the hook
    # title and the model-selected stat callout can coexist.
    return {
        "language": "en",
        "duration_s": 6.0,
        "segments": [
            {
                "start": 3.0,
                "end": 4.7,
                "text": "Revenue grew 40%.",
                "words": [
                    {"word": "Revenue", "start": 3.0, "end": 3.5},
                    {"word": "grew", "start": 3.5, "end": 4.0},
                    {"word": "40%.", "start": 4.0, "end": 4.7},
                ],
            }
        ],
    }


def _stage_layout(clip: ClipWindow, transcript: dict, progress) -> dict[str, Any]:
    return {
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": clip.duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.2, "y": 0.05, "w": 0.6, "h": 0.9}],
                    }
                ],
            }
        ],
        "detections": [],
        "provenance": "test",
    }


def test_run_edit_stages_wires_go_director_caches_and_applies_taste_rules(tmp_path):
    from backend.pipeline.edit_cache import EditCache
    from backend.pipeline.edit_stages import run_edit_stages
    from schemas.edit import validate_edit_document

    src = tmp_path / "source.mp4"
    src.write_bytes(b"fake-video")
    calls: list[str] = []

    def fake_director(prompt: str) -> str:
        calls.append(prompt)
        return json.dumps([
            {
                "beat_id": "beat_0",
                "kind": "overlay",
                "spec_id": "gfx_kinetic_stat",
                "stat_value": "40",
                "stat_unit": "%",
                "anchor": "top",
                "anchor_word_id": "w_0_2",
                "text": "40%",
            }
        ])

    events = [
        {
            "kind": "caption_move",
            "scene_ref": {"kind": "caption", "index": 0},
            "before": {"y_pct": 78.0},
            "after": {"y_pct": 86.0},
            "t_on_timeline": 0.5,
        }
        for _ in range(3)
    ]
    rules = extract_rules(events, creator_id="creator-1", min_support=3)
    clip = ClipWindow(
        clip_id="d2_wired",
        source_path=str(src),
        start=0.0,
        end=6.0,
        proxy_path=str(src),
        clip_context={
            "brief": {"prompt": "Punchy tech edit", "tier": "go", "effort": "medium"},
        },
    )
    providers = Providers(
        transcript=lambda c, p: _stage_transcript(),
        layout=_stage_layout,
        director_request_fn=fake_director,
    )
    cache = EditCache(tmp_path / "cache")
    first = run_edit_stages(
        clip,
        cache=cache,
        providers=providers,
        style="p1",
        emit=False,
        taste_rules=rules,
    )
    assert first.ok is True, first.errors
    assert len(calls) == 1
    assert "Punchy tech edit" in calls[0]
    assert validate_edit_document(first.document) == []

    overrides = first.document["meta"]["style_overrides"]
    overlays = overrides["director_overlays"]
    assert any(o.get("spec_id") == "gfx_kinetic_stat" and o.get("text") == "40%" for o in overlays)
    receipt = overrides["director_receipt"]
    assert receipt["model"] == DEFAULT_GO_MODEL
    assert receipt["tier"] == "go"
    assert receipt["beat_count"] == 1
    # Learned taste rule from the first upload is applied in the real run.
    assert first.document["captions"][0]["y_pct"] == 86.0

    # Warm cache: no second paid DeepSeek call and byte-identical document.
    second = run_edit_stages(
        clip,
        cache=cache,
        providers=providers,
        style="p1",
        emit=False,
        taste_rules=rules,
    )
    assert second.ok is True
    assert len(calls) == 1
    assert second.document == first.document


def test_run_edit_stages_falls_back_when_director_request_fails(tmp_path):
    from backend.pipeline.edit_cache import EditCache
    from backend.pipeline.edit_stages import run_edit_stages
    from schemas.edit import validate_edit_document

    src = tmp_path / "source.mp4"
    src.write_bytes(b"fake-video")

    def failing_director(prompt: str) -> str:
        raise RuntimeError("provider timeout")

    clip = ClipWindow(
        clip_id="d2_failure",
        source_path=str(src),
        start=0.0,
        end=6.0,
        proxy_path=str(src),
        clip_context={"brief": {"prompt": "Keep the point", "tier": "go"}},
    )
    providers = Providers(
        transcript=lambda c, p: _stage_transcript(),
        layout=_stage_layout,
        director_request_fn=failing_director,
    )
    result = run_edit_stages(
        clip,
        cache=EditCache(tmp_path / "cache"),
        providers=providers,
        style="p1",
        emit=False,
    )
    assert result.ok is True, result.errors
    assert validate_edit_document(result.document) == []
    receipt = result.document["meta"]["style_overrides"]["director_receipt"]
    assert receipt["model"].endswith(":fallback_heuristic")


def test_decision_overlays_drops_speaker_callouts_and_keeps_hook():
    from backend.pipeline.edit_director_v2 import decision_overlays

    base = [
        {"kind": "hook_title", "text": "OPENING", "t0": 0.12, "t1": 2.0},
        {"kind": "beat_callout", "text": "HEURISTIC", "t0": 4.0, "t1": 5.5},
    ]
    beats = [{"beat_id": "beat_0", "t0": 4.0, "t1": 5.5, "text": "plain words"}]
    overlays = decision_overlays(
        [{"beat_id": "beat_0", "kind": "speaker"}],
        beats,
        base_overlays=base,
        duration=8.0,
    )
    assert [item["kind"] for item in overlays] == ["hook_title"]


def test_cancel_token_stops_at_stage_boundary(tmp_path):
    from backend.pipeline.edit_cache import EditCache
    from backend.pipeline.edit_stages import run_edit_stages

    src = tmp_path / "source.mp4"
    src.write_bytes(b"fake-video")
    token = threading.Event()
    layout_called = {"value": False}

    def transcript_then_cancel(clip, progress):
        token.set()
        return _stage_transcript()

    def layout_must_not_run(clip, transcript, progress):
        layout_called["value"] = True
        return _stage_layout(clip, transcript, progress)

    clip = ClipWindow(
        clip_id="d2_cancel_mid",
        source_path=str(src),
        start=0.0,
        end=4.0,
        proxy_path=str(src),
    )
    res = run_edit_stages(
        clip,
        cache=EditCache(tmp_path / "cache"),
        providers=Providers(transcript=transcript_then_cancel, layout=layout_must_not_run),
        style="p1",
        emit=False,
        cancel_token=token,
    )
    assert not res.ok
    assert any("cancelled" in err for err in res.errors)
    assert layout_called["value"] is False
