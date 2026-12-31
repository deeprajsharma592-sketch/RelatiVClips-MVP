"""Phase 5 Milestone 1 — Authenticated /api/v1/edit/unified/* API & preview/export parity tests."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.routers import auth_router, unified_edit_router
from backend.services import unified_edit_store


def _make_client(current_user_box: dict) -> TestClient:
    app = FastAPI()
    app.include_router(unified_edit_router.router)

    async def _fake_user():
        return current_user_box["user"]

    app.dependency_overrides[auth_router.get_current_user] = _fake_user
    return TestClient(app)


def _sample_transcript() -> dict:
    words = [
        {"word": w, "start": round(0.1 + i * 0.28, 3), "end": round(0.32 + i * 0.28, 3)}
        for i, w in enumerate(
            "You have a great business idea but distribution builds real momentum every day".split()
        )
    ]
    return {
        "language": "en",
        "duration_s": 4.0,
        "text": " ".join(w["word"] for w in words),
        "segments": [{"start": 0.1, "end": 3.8, "words": words}],
    }


def _fake_deepseek_initial(_prompt: str) -> str:
    return json.dumps({
        "title": "Just Edit It Proof",
        "duration": 4.0,
        "story_plan": {
            "core_message": "Distribution builds momentum",
            "desired_viewer_feeling": "clear conviction",
            "strongest_moment": {"start": 1.6, "end": 3.0, "quote": "distribution builds real momentum", "why": "core claim"},
            "attention_shifts": [{"at_sec": 1.6, "from_phase": "hook", "to_phase": "claim", "meaning": "reframe", "transition_style": "cut"}],
            "visual_metaphor": None,
            "protected_moments": [],
            "opening_ending_relationship": {"opening_hook": "great business idea", "ending_payoff": "every day", "callback_eligible": False, "callback_motif": ""},
            "intensity_curve": [{"start": 0.0, "end": 4.0, "level": "rising", "rationale": "crisp pace"}],
            "target_speaker_presence": 0.65,
            "editorial_principles_selected": ["pace_shift_for_reflection"],
        },
        "art_direction": {"preset": "minimal_editorial"},
        "camera_tracks": [{"start": 0.0, "end": 4.0, "caption_y": 0.70, "fit_mode": "cover"}],
        "captions": [
            {"start": 0.1, "end": 1.6, "lead": "You have a", "hero": "great idea"},
            {"start": 3.0, "end": 3.9, "lead": "real momentum", "hero": "every day"},
        ],
        "scenes": [
            {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 1.6, "params": {"motion": "push_in", "zoom_amount": 0.05, "intensity": "rising", "transition_in": "cut"}},
            {"id": "scene_2", "primitive": "kinetic_typo", "start": 1.6, "end": 3.0, "params": {"surface": "paper", "kicker": "DISTRIBUTION BUILDS", "hero": "Momentum", "hero_size": 148, "intensity": "peak", "transition_in": "cut"}},
            {"id": "scene_3", "primitive": "speaker_camera", "start": 3.0, "end": 4.0, "params": {"motion": "none", "zoom_amount": 0.0, "intensity": "reflective", "transition_in": "dip_dark"}},
        ],
    })


def test_refuses_silent_fixture_fallback_when_live_key_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    for k in ("EDIT_GO_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", None)
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)

    user_a = SimpleNamespace(id="user-alpha-1", email="siddharthc050505@gmail.com", is_admin=True)
    client = _make_client({"user": user_a})

    st = client.get("/api/v1/edit/unified/status")
    assert st.status_code == 200
    assert st.json()["live_planner_configured"] is False
    assert st.json()["silent_fixture_fallback"] is False

    resp = client.post("/api/v1/edit/unified/sessions", json={"prompt": "", "transcript": _sample_transcript()})
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "live_planner_unconfigured"
    assert resp.json()["detail"]["silent_fixture_fallback"] is False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_authenticated_just_edit_it_to_lock_revise_undo_explicit_export_and_user_isolation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", _fake_deepseek_initial)
    monkeypatch.setattr(
        unified_edit_router,
        "_TEST_REVISION_FN",
        lambda _p: json.dumps({
            "revised_scenes": [
                {
                    "id": "scene_2",
                    "primitive": "kinetic_typo",
                    "start": 1.6,
                    "end": 3.0,
                    "params": {
                        "surface": "dark",
                        "kicker": "DISTRIBUTION BUILDS",
                        "hero": "Real Scale",
                        "hero_size": 152,
                        "intensity": "peak",
                        "transition_in": "cut",
                    },
                }
            ]
        }),
    )

    user_a = SimpleNamespace(id="userAlpha123", email="siddharthc050505@gmail.com", is_admin=True)
    user_b = SimpleNamespace(id="userBeta9999", email="deeprajsharma592@gmail.com", is_admin=False)
    box = {"user": user_a}
    client = _make_client(box)

    # Create real uploaded video owned by User A
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    vid_a = uploads / "userAlpha123_take.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=540x960:r=30:d=4.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(vid_a),
        ],
        check=True,
        timeout=30,
    )

    # 1. "Just edit it" (empty prompt!) -> instant preview timeline, ZERO full render
    create_resp = client.post(
        "/api/v1/edit/unified/sessions",
        json={
            "title": "Distribution Test",
            "source_path": str(vid_a),
            "prompt": "",
            "content_type": "educational",
            "transcript": _sample_transcript(),
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    s1 = create_resp.json()
    sid = s1["session_id"]
    assert s1["version_id"] == "v1"
    assert s1["rendered_full_mp4"] is False
    assert s1["qa_report"]["passed"] is True
    assert s1["story_plan"]["core_message"] == "Distribution builds momentum"
    assert len(s1["timeline"]["scenes"]) == 3
    v1_hash = s1["timeline_hash"]
    v1_scene1 = s1["timeline"]["scenes"][0]

    # 2. Strict user isolation: User B cannot view, lock, revise, or hijack User A's upload or session
    box["user"] = user_b
    assert client.get(f"/api/v1/edit/unified/sessions/{sid}").status_code == 404
    assert client.post(f"/api/v1/edit/unified/sessions/{sid}/lock", json={"scene_id": "scene_1", "locked": True}).status_code == 404
    assert client.post(
        "/api/v1/edit/unified/sessions",
        json={"source_path": str(vid_a), "transcript": _sample_transcript()},
    ).status_code == 403
    assert client.get("/api/v1/edit/unified/sessions").json()["sessions"] == []

    # Back to User A
    box["user"] = user_a

    # 3. Lock scene_1 -> revising locked scene_1 returns 409 Conflict!
    lock_resp = client.post(f"/api/v1/edit/unified/sessions/{sid}/lock", json={"scene_id": "scene_1", "locked": True})
    assert lock_resp.status_code == 200
    assert lock_resp.json()["locked_scene_ids"] == ["scene_1"]

    blocked_rev = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/revise",
        json={"scene_id": "scene_1", "params_patch": {"motion": "punch_in"}},
    )
    assert blocked_rev.status_code == 409

    # 4. Localized conversational revision targeting unlocked scene_2 (no full render!)
    rev_resp = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/revise",
        json={
            "instruction": "Make scene 2 dark and say Real Scale",
            "target_scene_ids": ["scene_2"],
            "remember": False,
        },
    )
    assert rev_resp.status_code == 200, rev_resp.text
    s2 = rev_resp.json()
    assert s2["version_id"] == "v2"
    assert s2["rendered_full_mp4"] is False
    assert s2["changed_scene_ids"] == ["scene_2"]
    assert s2["timeline"]["scenes"][0] == v1_scene1  # scene_1 untouched!
    assert s2["timeline"]["scenes"][1]["params"]["hero"] == "Real Scale"
    assert s2["timeline"]["scenes"][1]["params"]["surface"] == "dark"
    v2_hash = s2["timeline_hash"]
    assert v2_hash != v1_hash

    # 5. Undo reverts cleanly to v1, Redo restores v2 (both zero render!)
    u_resp = client.post(f"/api/v1/edit/unified/sessions/{sid}/undo")
    assert u_resp.status_code == 200
    assert u_resp.json()["version_id"] == "v1"
    assert u_resp.json()["timeline"]["scenes"][1]["params"]["hero"] == "Momentum"

    r_resp = client.post(f"/api/v1/edit/unified/sessions/{sid}/redo")
    assert r_resp.status_code == 200
    assert r_resp.json()["version_id"] == "v2"
    assert r_resp.json()["timeline_hash"] == v2_hash

    # 6. Explicit export guards: rejects explicit_export=False AND rejects stale v1 hash!
    assert client.post(
        f"/api/v1/edit/unified/sessions/{sid}/export",
        json={"explicit_export": False, "approved_version_id": "v2", "approved_timeline_hash": v2_hash},
    ).status_code == 400
    assert client.post(
        f"/api/v1/edit/unified/sessions/{sid}/export",
        json={"explicit_export": True, "approved_version_id": "v1", "approved_timeline_hash": v1_hash},
    ).status_code == 409

    # 7. Explicit export on exact approved v2 -> real FFmpeg render + preview/export parity verified!
    exp_resp = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/export",
        json={"explicit_export": True, "approved_version_id": "v2", "approved_timeline_hash": v2_hash, "polish_audio": True},
    )
    assert exp_resp.status_code == 200, exp_resp.text
    exp = exp_resp.json()
    assert exp["ok"] is True
    assert exp["exported_version_id"] == "v2"
    assert exp["timeline_hash"] == v2_hash
    assert exp["parity_check"]["parity_passed"] is True
    assert exp["parity_check"]["approved_version_match"] is True
    assert exp["parity_check"]["approved_hash_match"] is True
    assert exp["parity_check"]["av_sync_ok"] is True
    assert exp["parity_check"]["font_manifest_locked"] is True
    assert exp["cost_ledger"]["successful_exports"] == 1

    # Owner streams source recording for browser preview; User B gets 404!
    assert s1["source_url"] == f"/api/v1/edit/unified/sessions/{sid}/source"
    src_ok = client.get(s1["source_url"])
    assert src_ok.status_code == 200 and len(src_ok.content) > 1000
    box["user"] = user_b
    assert client.get(s1["source_url"]).status_code == 404
    box["user"] = user_a

    # Owner downloads real MP4; User B gets 404!
    dl_ok = client.get(exp["download_url"])
    assert dl_ok.status_code == 200 and len(dl_ok.content) > 4000
    box["user"] = user_b
    assert client.get(exp["download_url"]).status_code == 404

    # 8. Per-user 3-scope memory isolation & reset
    box["user"] = user_a
    m_put = client.put(
        "/api/v1/edit/unified/memory",
        json={"scope": "creator_defaults", "key": "caption_y", "value": 0.74, "consent_private_signals": True},
    )
    assert m_put.status_code == 200 and m_put.json()["creator_defaults"]["caption_y"] == 0.74
    box["user"] = user_b
    assert client.get("/api/v1/edit/unified/memory").json()["creator_defaults"] == {}
    box["user"] = user_a
    assert client.post("/api/v1/edit/unified/memory/reset", json={"scope": "all", "clear_signals": True}).json()["creator_defaults"] == {}
