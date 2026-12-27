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
