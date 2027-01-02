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
    assert s1["source_url"] == f"/api/v1/edit/unified/sessions/{sid}/media/primary"
    src_ok = client.get(s1["source_url"])
    assert src_ok.status_code == 200 and len(src_ok.content) > 1000
    assert client.get(f"/api/v1/edit/unified/sessions/{sid}/source").status_code == 200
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


def _make_colored_tone_mp4(path: Path, *, color: str, freq_hz: int, duration: float) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"color=c={color}:s=360x640:r=30:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(path),
        ],
        check=True,
        timeout=30,
    )
    return path


def _probe_mid_rgb_and_dominant_hz(mp4_path: Path, *, at_sec: float = 0.7) -> tuple[tuple[float, float, float], float]:
    """Decode one actual RGB frame and one 1.0s mono PCM window from exported MP4 to prove real pixel+audio change."""
    import numpy as np

    # Decode 1 frame as raw RGB24 at 32x32
    rgb_raw = subprocess.check_output(
        [
            "ffmpeg", "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.2f}", "-i", str(mp4_path),
            "-frames:v", "1", "-vf", "scale=32:32", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ],
        timeout=20,
    )
    arr = np.frombuffer(rgb_raw, dtype=np.uint8).reshape((-1, 3))
    mean_rgb = (float(arr[:, 0].mean()), float(arr[:, 1].mean()), float(arr[:, 2].mean()))

    # Decode 1.0s PCM s16le mono @ 16000 Hz and find dominant frequency via FFT
    pcm_raw = subprocess.check_output(
        [
            "ffmpeg", "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.2f}", "-t", "1.0", "-i", str(mp4_path),
            "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
        ],
        timeout=20,
    )
    samples = np.frombuffer(pcm_raw, dtype=np.int16).astype(np.float32)
    spec = np.abs(np.fft.rfft(samples))
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / 16000.0)
    # Ignore DC bin
    spec[0] = 0.0
    dom_hz = float(freqs[int(np.argmax(spec))])
    return mean_rgb, dom_hz


def test_p0_raw_upload_take_restore_real_pixels_audio_and_realign(tmp_path: Path, monkeypatch):
    """P0 Proof: raw multi-take upload -> no manual transcript -> VLM fed into planner ->
    restore longer alternate take -> real exported pixels & audio Hz change -> undo reverts pixels & audio Hz!"""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg unavailable")

    import re
    from backend.main import app
    from backend.routers import auth_router

    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("UNIFIED_TRANSCRIPT_CACHE_DIR", str(tmp_path / "tx_cache"))
    monkeypatch.setenv("SEMANTIC_VLM_CACHE_DIR", str(tmp_path / "vlm_cache"))

    user_a = SimpleNamespace(id="user_p0_a_111111", email="siddharthc050505@gmail.com", is_admin=True)
    user_b = SimpleNamespace(id="user_p0_b_222222", email="deeprajsharma592@gmail.com", is_admin=False)
    box = {"user": user_a}

    # Create two visually & audibly distinct raw recordings (blue 440Hz 3.0s vs red 880Hz 5.0s!)
    blue_mp4 = _make_colored_tone_mp4(tmp_path / "take_blue.mp4", color="blue", freq_hz=440, duration=3.0)
    red_mp4 = _make_colored_tone_mp4(tmp_path / "take_red.mp4", color="red", freq_hz=880, duration=5.0)

    def fake_transcriber(vpath: Path) -> dict:
        if "blue" in vpath.name or vpath.stat().st_size == blue_mp4.stat().st_size:
            words = [
                {"word": "Distribution", "start": 0.2, "end": 0.7},
                {"word": "builds", "start": 0.8, "end": 1.2},
                {"word": "real", "start": 1.3, "end": 1.7},
                {"word": "scale.", "start": 1.8, "end": 2.3},
            ]
            return {"provider": "test_local_whisper", "model": "test", "language": "en", "duration_s": 3.0, "text": "Distribution builds real scale.", "segments": [{"start": 0.0, "end": 3.0, "words": words}]}
        words = [
            {"word": "Distribution", "start": 0.2, "end": 0.9},
            {"word": "builds", "start": 1.0, "end": 1.6},
            {"word": "real", "start": 1.7, "end": 2.3},
            {"word": "lasting", "start": 2.4, "end": 3.1},
            {"word": "scale", "start": 3.2, "end": 3.9},
            {"word": "today.", "start": 4.0, "end": 4.6},
        ]
        return {"provider": "test_local_whisper", "model": "test", "language": "en", "duration_s": 5.0, "text": "Distribution builds real lasting scale today.", "segments": [{"start": 0.0, "end": 5.0, "words": words}]}

    vlm_seen_prompts: list[str] = []

    def fake_vlm(_img: bytes, t_cut: float, _hint: str) -> dict:
        return {
            "visible_product": "cobalt bottle",
            "gestures": ["holding"],
            "expression": "smiling",
            "demonstration_active": True,
            "protected_moment_candidate": True,
            "confidence": 0.92,
        }

    def fake_planner(prompt: str) -> str:
        vlm_seen_prompts.append(prompt)
        # Extract duration from prompt JSON packet
        m = re.search(r'"duration_sec":([0-9.]+)', prompt) or re.search(r'"cut_duration":([0-9.]+)', prompt)
        dur = float(m.group(1)) if m else 3.0
        half = round(dur * 0.65, 2)
        return json.dumps({
            "title": "Multi-Take Media Proof",
            "duration": dur,
            "art_direction": {"preset": "minimal_editorial"},
            "camera_tracks": [{"start": 0.0, "end": dur, "caption_y": 0.70, "motion": "none"}],
            "captions": [{"start": 0.0, "end": dur, "lead": "Blue take", "hero": "is clean."}],
            "scenes": [
                {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": half, "params": {"motion": "none"}},
                {"id": "scene_2", "primitive": "kinetic_typo", "start": half, "end": dur, "params": {"surface": "paper", "kicker": "END", "hero": "Clean Cut", "hero_size": 120}},
            ],
        })

    monkeypatch.setattr(unified_edit_router, "_TEST_TRANSCRIBER_FN", fake_transcriber)
    monkeypatch.setattr(unified_edit_router, "_TEST_VLM_FN", fake_vlm)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", fake_planner)
    app.dependency_overrides[auth_router.get_current_user] = lambda: box["user"]

    try:
        client = TestClient(app)

        # 1. Upload BOTH raw recordings via /media -> opaque media_ids only (NO filesystem paths leaked!)
        up = client.post(
            "/api/v1/edit/unified/media",
            files=[
                ("files", ("take_blue.mp4", blue_mp4.read_bytes(), "video/mp4")),
                ("files", ("take_red.mp4", red_mp4.read_bytes(), "video/mp4")),
            ],
        )
        assert up.status_code == 201, up.text
        media_items = up.json()["media"]
        assert len(media_items) == 2
        blue_id = next(m["media_id"] for m in media_items if m["filename"] == "take_blue.mp4")
        red_id = next(m["media_id"] for m in media_items if m["filename"] == "take_red.mp4")
        assert "_internal_path" not in media_items[0]

        # 2. User B cannot use User A's media_id (403)
        box["user"] = user_b
        assert client.post("/api/v1/edit/unified/sessions", json={"media_ids": [blue_id], "prompt": ""}).status_code == 403
        box["user"] = user_a

        # 3. Raw upload + "Just edit it" (ZERO manual transcript!) -> cached Whisper + narrative cut + VLM!
        c = client.post(
            "/api/v1/edit/unified/sessions",
            json={"title": "Raw Multi-Take", "media_ids": [blue_id, red_id], "prompt": "", "content_type": "product_showcase"},
        )
        assert c.status_code == 201, c.text
        s1 = c.json()
        sid = s1["session_id"]
        assert s1["rendered_full_mp4"] is False
        # Confirm VLM observations actually reached the planner!
        assert vlm_seen_prompts and "cobalt bottle" in vlm_seen_prompts[0]
        assert s1["semantic_vision"]["available"] is True
        # Confirm no raw server paths leaked in source_map
        assert all("source_path" not in sp for sp in s1["source_map"]["spans"])
        # Confirm both takes are streamable by User A, blocked for User B
        assert client.get(f"/api/v1/edit/unified/sessions/{sid}/media/{blue_id}").status_code == 200
        assert client.get(f"/api/v1/edit/unified/sessions/{sid}/media/{red_id}").status_code == 200
        box["user"] = user_b
        assert client.get(f"/api/v1/edit/unified/sessions/{sid}/media/{blue_id}").status_code == 404
        box["user"] = user_a

        # Identify which take is currently active in span_1 vs which one is the alternate take
        active_sid_v1 = s1["source_map"]["spans"][0]["source_id"]
        alt_sid = red_id if active_sid_v1 == blue_id else blue_id
        span_id = s1["source_map"]["spans"][0]["span_id"]
        v1_hash = s1["timeline_hash"]
        v1_dur = s1["timeline"]["duration"]

        # 4. Lock scene_1 -> restoring take over locked scene_1 MUST return 409!
        assert client.post(f"/api/v1/edit/unified/sessions/{sid}/lock", json={"scene_id": "scene_1", "locked": True}).status_code == 200
        assert client.post(
            f"/api/v1/edit/unified/sessions/{sid}/restore-take",
            json={"span_id": span_id, "alternate_source_id": alt_sid},
        ).status_code == 409
        assert client.post(f"/api/v1/edit/unified/sessions/{sid}/lock", json={"scene_id": "scene_1", "locked": False}).status_code == 200

        # 5. Restore the noticeably different alternate take (different color, different audio Hz, different duration!)
        rest = client.post(
            f"/api/v1/edit/unified/sessions/{sid}/restore-take",
            json={"span_id": span_id, "alternate_source_id": alt_sid, "source_start": 0.0, "source_end": 4.5 if alt_sid == red_id else 2.5},
        )
        assert rest.status_code == 200, rest.text
        s2 = rest.json()
        assert s2["version_id"] == "v2"
        assert s2["timeline_hash"] != v1_hash
        assert s2["source_map"]["spans"][0]["source_id"] == alt_sid
        assert abs(s2["timeline"]["duration"] - v1_dur) > 0.5  # duration cleanly realigned!
        # Stale v1 approval MUST be rejected with 409 after take change!
        assert client.post(
            f"/api/v1/edit/unified/sessions/{sid}/export",
            json={"explicit_export": True, "approved_version_id": "v1", "approved_timeline_hash": v1_hash},
        ).status_code == 409

        # 6. Export v2 (restored take) -> decode ACTUAL RGB pixels & audio Hz from exported MP4!
        exp2 = client.post(
            f"/api/v1/edit/unified/sessions/{sid}/export",
            json={"explicit_export": True, "approved_version_id": "v2", "approved_timeline_hash": s2["timeline_hash"], "polish_audio": False},
        )
        assert exp2.status_code == 200, exp2.text
        e2 = exp2.json()
        assert e2["ok"] is True and e2["parity_check"]["parity_passed"] is True
        mp4_v2 = tmp_path / "exported_v2.mp4"
        mp4_v2.write_bytes(client.get(e2["download_url"]).content)
        rgb_v2, hz_v2 = _probe_mid_rgb_and_dominant_hz(mp4_v2, at_sec=0.5)

        # 7. Undo back to v1 -> export v1 -> decode ACTUAL RGB pixels & audio Hz -> PROVE real revert!
        u = client.post(f"/api/v1/edit/unified/sessions/{sid}/undo")
        assert u.status_code == 200 and u.json()["version_id"] == "v1"
        assert u.json()["semantic_vision"] == s1["semantic_vision"]
        assert s2["semantic_vision"]["observations"][0]["source_id"] == alt_sid
        redo = client.post(f"/api/v1/edit/unified/sessions/{sid}/redo")
        assert redo.json()["semantic_vision"] == s2["semantic_vision"]
        assert client.post(f"/api/v1/edit/unified/sessions/{sid}/undo").status_code == 200
        exp1 = client.post(
            f"/api/v1/edit/unified/sessions/{sid}/export",
            json={"explicit_export": True, "approved_version_id": "v1", "approved_timeline_hash": v1_hash, "polish_audio": False},
        )
        assert exp1.status_code == 200, exp1.text
        e1 = exp1.json()
        assert e1["ok"] is True
        mp4_v1 = tmp_path / "exported_v1.mp4"
        mp4_v1.write_bytes(client.get(e1["download_url"]).content)
        rgb_v1, hz_v1 = _probe_mid_rgb_and_dominant_hz(mp4_v1, at_sec=0.5)

        # Assert REAL frame color & audible pitch genuinely flipped between v2 (alt take) and v1 (original take)!
        if alt_sid == red_id:
            assert rgb_v2[0] > 160 and rgb_v2[2] < 80, f"Expected RED on restored take, got RGB={rgb_v2}"
            assert abs(hz_v2 - 880.0) < 30.0, f"Expected ~880Hz on restored take, got {hz_v2}Hz"
            assert rgb_v1[2] > 160 and rgb_v1[0] < 80, f"Expected BLUE after undo, got RGB={rgb_v1}"
            assert abs(hz_v1 - 440.0) < 30.0, f"Expected ~440Hz after undo, got {hz_v1}Hz"
        else:
            assert rgb_v2[2] > 160 and rgb_v2[0] < 80, f"Expected BLUE on restored take, got RGB={rgb_v2}"
            assert abs(hz_v2 - 440.0) < 30.0, f"Expected ~440Hz on restored take, got {hz_v2}Hz"
            assert rgb_v1[0] > 160 and rgb_v1[2] < 80, f"Expected RED after undo, got RGB={rgb_v1}"
            assert abs(hz_v1 - 880.0) < 30.0, f"Expected ~880Hz after undo, got {hz_v1}Hz"

        # Turning vision off between edits must prevent even a cached refresh.
        from backend.pipeline.unified_edit import semantic_vision

        monkeypatch.setenv("UNIFIED_VLM_ENABLED", "off")
        monkeypatch.setenv("ENABLE_LOQ_SEMANTIC_VLM", "1")
        monkeypatch.setattr(unified_edit_router, "_TEST_VLM_FN", None)
        monkeypatch.setattr(
            semantic_vision, "extract_semantic_frame_observations",
            lambda *a, **kw: pytest.fail("disabled restore attempted vision analysis"),
        )
        disabled = client.post(
            f"/api/v1/edit/unified/sessions/{sid}/restore-take",
            json={"span_id": span_id, "alternate_source_id": alt_sid},
        )
        assert disabled.status_code == 200, disabled.text
        vision = disabled.json()["semantic_vision"]
        assert vision["invalidated_count"] > 0
        assert vision["refreshed_count"] == 0
        assert vision["observations"] == []
        assert vision["degraded"] and vision["unavailable_reason"] == "disabled_by_env"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_session_idempotency_and_duplicate_export_reuse(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("UNIFIED_TRANSCRIPT_CACHE_DIR", str(tmp_path / "tx_cache"))
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)

    plan_calls = {"n": 0}

    def counting_planner(prompt: str) -> str:
        plan_calls["n"] += 1
        return _fake_deepseek_initial(prompt)

    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", counting_planner)
    monkeypatch.setattr(unified_edit_router, "_TEST_VLM_FN", None)
    monkeypatch.setenv("UNIFIED_VLM_ENABLED", "0")

    src = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=360x640:d=4.0:r=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(src),
        ],
        check=True,
    )

    user = SimpleNamespace(id="idem-user-1", email="siddharthc050505@gmail.com", is_admin=True)
    client = _make_client({"user": user})

    up = client.post("/api/v1/edit/unified/media", files=[("files", ("clip.mp4", src.read_bytes(), "video/mp4"))])
    assert up.status_code == 201
    mid = up.json()["media"][0]["media_id"]

    # 1. Session creation retry with same idempotency_key -> reuses existing session, 0 duplicate LLM calls!
    req_body = {
        "title": "Idem Proof",
        "media_ids": [mid],
        "transcript": _sample_transcript(),
        "idempotency_key": "req-idem-001",
    }
    r1 = client.post("/api/v1/edit/unified/sessions", json=req_body)
    r2 = client.post("/api/v1/edit/unified/sessions", json=req_body)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["session_id"] == r2.json()["session_id"]
    assert r2.json().get("reused_existing_session") is True
    assert plan_calls["n"] == 1

    # 2. Export retry on identical version/hash -> reuses rendered MP4, 0 duplicate render calls!
    sid = r1.json()["session_id"]
    exp_body = {
        "explicit_export": True,
        "approved_version_id": r1.json()["version_id"],
        "approved_timeline_hash": r1.json()["timeline_hash"],
        "polish_audio": False,
    }
    render_calls = {"n": 0}
    orig_render = unified_edit_router.render_unified_timeline

    def counting_render(*args, **kwargs):
        render_calls["n"] += 1
        return orig_render(*args, **kwargs)

    monkeypatch.setattr(unified_edit_router, "render_unified_timeline", counting_render)
    e1 = client.post(f"/api/v1/edit/unified/sessions/{sid}/export", json=exp_body)
    e2 = client.post(f"/api/v1/edit/unified/sessions/{sid}/export", json=exp_body)
    assert e1.status_code == 200 and e2.status_code == 200
    assert e1.json()["reused_existing_export"] is False
    assert e2.json()["reused_existing_export"] is True
    assert e1.json()["export_id"] == e2.json()["export_id"]
    assert render_calls["n"] == 1


