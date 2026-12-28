"""End-to-end tests for TH2, TH3, and Faceless (5 modes, multi-language, OpenRouter TTS fallback)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.database.models import UserModel
from backend.pipeline import faceless, th2, th3
from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.pipeline.faceless.scripts.check import check_script_anti_slop
from backend.routers import auth_router, edit_router
from backend.services.faceless_voice import (
    OPENROUTER_HEYGEN_MODEL,
    OPENROUTER_INWORLD_MODEL,
    resolve_faceless_voice,
)


def _words(n: int = 10) -> list[dict[str, Any]]:
    tokens = [
        "There", "are", "four", "habits", "that",
        "raised", "happiness", "by", "40%", "daily.",
    ]
    out = []
    for i in range(min(n, len(tokens))):
        out.append({"word": tokens[i], "start": round(i * 0.4, 2), "end": round((i + 1) * 0.4, 2)})
    return out


def test_th2_stages_and_check(tmp_path):
    src = tmp_path / "src.mp4"
    src.write_bytes(b"video")
    clip = ClipWindow(
        clip_id="th2_demo",
        source_path=str(src),
        proxy_path=str(src),
        start=0.0,
        end=4.0,
        clip_context={"brief": {"prompt": "[TH2] minimal cobalt style"}},
    )
    providers = Providers(
        transcript=lambda *_: {"words": _words()},
        layout=lambda *_: {"layout_segments": [{"type": "blur_fit", "t0": 0.0, "t1": 4.0, "crops": []}], "detections": []},
    )
    res = run_edit_stages(clip, cache=EditCache(tmp_path / "cache"), providers=providers, style="p1", emit=False)
    assert res.ok, res.errors
    plan = res.document["meta"]["style_overrides"]["th2"]
    assert plan["style"] == "TH2"
    assert plan["palette"]["cobalt_core"] == "#003BEE"
    assert plan["runs"][0]["layout"] == "aroll"
    assert any(r["layout"] in {"cobalt_plate", "cobalt_line", "cobalt_card", "dark_grid_graph"} for r in plan["runs"])


def test_th3_stages_and_check(tmp_path):
    src = tmp_path / "src.mp4"
    src.write_bytes(b"video")
    clip = ClipWindow(
        clip_id="th3_demo",
        source_path=str(src),
        proxy_path=str(src),
        start=0.0,
        end=4.0,
        clip_context={"brief": {"prompt": "[TH3] premium reels"}},
    )
    providers = Providers(
        transcript=lambda *_: {"words": _words()},
        layout=lambda *_: {"layout_segments": [{"type": "blur_fit", "t0": 0.0, "t1": 4.0, "crops": []}], "detections": []},
    )
    res = run_edit_stages(clip, cache=EditCache(tmp_path / "cache"), providers=providers, style="p1", emit=False)
    assert res.ok, res.errors
    plan = res.document["meta"]["style_overrides"]["th3"]
    assert plan["style"] == "TH3"
    assert plan["runs"][0]["layout"] == "aroll"
    assert any(r["layout"] in {"blue", "flat_blue"} for r in plan["runs"])


def test_faceless_modes_languages_and_antislop(tmp_path):
    with pytest.raises(ValueError, match="banned AI-slop opener"):
        check_script_anti_slop("Have you ever wondered why the sky is blue?")

    src = tmp_path / "src.mp4"
    src.write_bytes(b"video")
    for mode in ("map_explainer", "parallax_story", "3d_explainer", "editorial_collage", "roblox_story"):
        clip = ClipWindow(
            clip_id=f"fl_{mode}",
            source_path=str(src),
            proxy_path=str(src),
            start=0.0,
            end=4.0,
            clip_context={"brief": {"skill": "faceless", "faceless_mode": mode, "language": "hi-en", "prompt": "Test topic"}},
        )
        providers = Providers(
            transcript=lambda *_: {"words": _words()},
            layout=lambda *_: {"layout_segments": [{"type": "blur_fit", "t0": 0.0, "t1": 4.0, "crops": []}], "detections": []},
        )
        res = run_edit_stages(clip, cache=EditCache(tmp_path / f"c_{mode}"), providers=providers, style="p1", emit=False)
        assert res.ok, res.errors
        plan = res.document["meta"]["style_overrides"]["faceless"]
        assert plan["style"] == "FACELESS"
        assert plan["mode"] == mode
        assert plan["language"] == "hi-en"
        assert "Noto Sans Devanagari" in plan["typography"]["fonts"]


def test_faceless_voice_fallback_chain(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("RELATIV_EDIT_OFFLINE", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test-key")

    # 1. Primary HeyGen succeeds
    res1 = resolve_faceless_voice(
        "One tiny switch melts the pipe.",
        output_dir=tmp_path / "v1",
        language="en",
        openrouter_fn=lambda model, _t, _v: b"\x00\x01" * 500 if model == OPENROUTER_HEYGEN_MODEL else b"",
    )
    assert res1.provider == "openrouter_heygen"
    assert Path(res1.audio_path).is_file()
    assert len(res1.word_timings) == 6

    # 2. HeyGen fails -> falls back to Inworld Realtime TTS-2 Flash
    def _inworld_only(model: str, _t: str, _v: str) -> bytes:
        if model == OPENROUTER_HEYGEN_MODEL:
            raise RuntimeError("429 rate limited")
        assert model == OPENROUTER_INWORLD_MODEL
        return b"\x00\x01" * 400

    res2 = resolve_faceless_voice(
        "Inworld takes over seamlessly.",
        output_dir=tmp_path / "v2",
        language="es",
        openrouter_fn=_inworld_only,
    )
    assert res2.provider == "openrouter_inworld"
    assert len(res2.fallback_reasons) == 1

    # 3. Both OpenRouter fail -> falls back to edge-tts
    def _always_fail(_m: str, _t: str, _v: str) -> bytes:
        raise RuntimeError("quota exhausted")

    res3 = resolve_faceless_voice(
        "Edge fallback works offline.",
        output_dir=tmp_path / "v3",
        language="hi",
        openrouter_fn=_always_fail,
        edge_tts_fn=lambda _t, voice, dest: (
            dest.write_bytes(b"mp3") or 2.0,
            [{"id": "w_0", "w": "Edge", "t0": 0.0, "t1": 0.5}],
        ),
    )
    assert res3.provider == "edge_tts"
    assert len(res3.fallback_reasons) == 2


def test_skills_and_faceless_prepare_endpoints(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("RELATIV_EDIT_OFFLINE", "1")

    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[auth_router.get_current_user] = lambda: UserModel(
        id="u1", auth_user_id="u1", email="deeprajsharma592@gmail.com", role="creator", name="D"
    )
    client = TestClient(app)

    skills_resp = client.get("/api/v1/edit/skills")
    assert skills_resp.status_code == 200
    skill_ids = [s["id"] for s in skills_resp.json()["skills"]]
    assert skill_ids == ["th1", "th2", "th3", "faceless"]
    faceless_entry = skills_resp.json()["skills"][3]
    assert len(faceless_entry["modes"]) == 5
    assert any(l["code"] == "hi-en" for l in faceless_entry["languages"])

    # Uploaded audio route works deterministically without network
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"RIFF" + b"\x00" * 64)
    prep = client.post(
        "/api/v1/edit/faceless/prepare",
        json={
            "topic": "Why one screw grounded an entire fleet",
            "mode": "map_explainer",
            "language": "en",
            "uploaded_audio_path": str(audio),
        },
    )
    assert prep.status_code == 200
    body = prep.json()
    assert body["story"]["mode"] == "map_explainer"
    assert body["voice"]["provider"] == "recording"
    assert body["palette"]["bg"] == "#0B5CC8"
