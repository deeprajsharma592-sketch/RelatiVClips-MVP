"""Wave 4 (D4) tests: owner-scoped Look reuse, reference style, sound cues, and GLM 5.4 profile."""

from __future__ import annotations

import pytest

from backend.pipeline.edit_profiles import glm_trial_profile, resolve_profile
from backend.services.edit_preferences import (
    apply_look_to_document,
    build_look_snapshot,
    derive_reference_style,
    derive_sound_cues,
)

HASH = "a" * 64


def test_look_reuse_does_not_copy_content_or_figures():
    doc1 = {
        "clip_id": "upload_1",
        "style": "hormozi",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "first.mp4", "sha256": HASH},
        "captions": [{"t0": 0.0, "t1": 2.0, "y_pct": 84.0, "anim": "bounce_scale", "words": [{"w": "40%", "t0": 0.0, "t1": 1.0}]}],
        "meta": {"style_overrides": {"motion_density": "quiet", "sfx_lufs": -20.0}},
    }
    look = build_look_snapshot(doc1, look_version="1.2.0", name="Quiet Brand")
    assert "40%" not in str(look)
    assert "first.mp4" not in str(look)

    doc2 = {
        "clip_id": "upload_2",
        "style": None,
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "second.mp4", "sha256": HASH},
        "captions": [{"t0": 0.0, "t1": 2.0, "y_pct": None, "anim": None, "words": [{"w": "hello", "t0": 0.0, "t1": 1.0}]}],
        "meta": {},
    }
    styled = apply_look_to_document(doc2, look)
    assert styled["style"] == "hormozi"
    assert styled["captions"][0]["y_pct"] == 84.0
    assert styled["captions"][0]["anim"] == "bounce_scale"
    assert styled["captions"][0]["words"][0]["w"] == "hello"
    assert styled["meta"]["look_version"] == "1.2.0"


def test_reference_style_and_sound_cues():
    ref = derive_reference_style({"caption_y_pct": 99.0, "pacing_ms": 100, "motion_density": "quiet"})
    assert ref == {"motion_density": "quiet", "caption_y_pct": 88.0, "pacing_ms": 200}

    events = [
        {"kind": "speaker", "t0": 0.0},
        {"kind": "overlay", "spec_id": "gfx_kinetic_stat", "t0": 1.0},
        {"kind": "overlay", "spec_id": "gfx_lower_third", "t0": 2.5},
    ]
    cues = derive_sound_cues(events, fps=30, lufs=-16.0)
    assert len(cues) == 2
    assert cues[0]["sfx"] == "pop_reveal" and cues[0]["t"] == 1.0
    assert cues[1]["sfx"] == "whoosh_soft" and cues[1]["t"] == 2.5
    assert derive_sound_cues(events, quiet=True) == []


def test_glm_54_profile_stays_openai_and_disabled_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("EDIT_GLM_TRIAL_ENABLED", raising=False)
    monkeypatch.setenv("EDIT_GLM_API_KEY", "glm-key")
    disabled = glm_trial_profile()
    assert disabled.available is False
    assert disabled.provider == "openai"

    # Without opt-in, resolve_profile("glm-5.4") falls back to Go (DeepSeek), never Claude
    monkeypatch.setenv("EDIT_GO_API_KEY", "go-key")
    fallback = resolve_profile("glm-5.4")
    assert fallback.tier == "go"
    assert fallback.provider == "openai"

    monkeypatch.setenv("EDIT_GLM_TRIAL_ENABLED", "1")
    enabled = resolve_profile("glm-5.4")
    assert enabled.tier == "glm_trial"
    assert enabled.provider == "openai"
    assert enabled.model == "glm-5.4"
    assert enabled.extra_body == {"stream": False}


# --------------------------------------------------------------------------- #
# D4 owner-scoped persistence wiring
# --------------------------------------------------------------------------- #


@pytest.fixture
def make_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from backend.database.models import EditPreferenceModel, UserModel
    from backend.database.session import get_session
    from backend.routers import auth_router, edit_router

    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("EDIT_BETA_EMAILS", "deeprajsharma592@gmail.com,siddharthc0505c@gmail.com")
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'edit-d4.db'}"

    def _make(email: str, user_id: str) -> TestClient:
        async def override_session():
            engine = create_async_engine(database_url, poolclass=NullPool)
            async with engine.begin() as conn:
                await conn.run_sync(EditPreferenceModel.__table__.create, checkfirst=True)
            session = AsyncSession(engine, expire_on_commit=False)
            try:
                yield session
            finally:
                await session.close()
                await engine.dispose()

        app = FastAPI()
        app.include_router(edit_router.router)
        app.dependency_overrides[get_session] = override_session
        app.dependency_overrides[auth_router.get_current_user] = lambda: UserModel(
            id=user_id, auth_user_id=user_id, email=email, role="creator", name="T"
        )
        return TestClient(app)

    return _make


def test_preferences_api_is_owner_scoped_and_reapplies_look(make_client):
    owner = make_client("deeprajsharma592@gmail.com", "owner-d4")
    other = make_client("siddharthc0505c@gmail.com", "other-d4")
    outsider = make_client("random@example.com", "outsider-d4")

    assert outsider.get("/api/v1/edit/preferences").status_code == 403
    empty = owner.get("/api/v1/edit/preferences")
    assert empty.status_code == 200
    assert empty.json()["preferences"]["look"] is None

    approved = {
        "clip_id": "first",
        "style": "hormozi",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "first.mp4", "sha256": "a" * 64},
        "captions": [
            {"t0": 0.0, "t1": 2.0, "y_pct": 84.0, "anim": "bounce_scale", "words": [{"w": "40%", "t0": 0.0, "t1": 1.0}]}
        ],
        "meta": {"style_overrides": {"motion_density": "quiet", "sfx_lufs": -20.0, "brand_accent": "#22D3EE"}},
    }
    saved = owner.post(
        "/api/v1/edit/preferences/look",
        json={"document": approved, "name": "Quiet Brand", "look_version": "1.2.0"},
    )
    assert saved.status_code == 200, saved.text
    look = saved.json()["look"]
    assert look["name"] == "Quiet Brand"
    assert "40%" not in str(look) and "first.mp4" not in str(look)

    read = owner.get("/api/v1/edit/preferences").json()["preferences"]
    assert read["look"]["caption_y_pct"] == 84.0
    # Another owner does not see the first owner's Look.
    assert other.get("/api/v1/edit/preferences").json()["preferences"]["look"] is None

    second = {
        "clip_id": "second",
        "style": "p3",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "second.mp4", "sha256": "b" * 64},
        "captions": [
            {"t0": 0.0, "t1": 2.0, "y_pct": 70.0, "anim": "pop", "words": [{"w": "new words", "t0": 0.0, "t1": 1.0}]}
        ],
        "meta": {"style_overrides": {"motion_density": "illustrated"}},
    }
    applied = owner.post("/api/v1/edit/preferences/look/apply", json={"document": second})
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["applied"] is True
    assert body["document"]["style"] == "hormozi"
    assert body["document"]["captions"][0]["anim"] == "bounce_scale"
    assert body["document"]["captions"][0]["y_pct"] == 84.0
    assert body["document"]["captions"][0]["words"][0]["w"] == "new words"
    assert body["document"]["meta"]["look_version"] == "1.2.0"

    # A different owner who has no saved Look gets their document back unchanged.
    unchanged = other.post("/api/v1/edit/preferences/look/apply", json={"document": second})
    assert unchanged.status_code == 200
    assert unchanged.json()["applied"] is False
    assert unchanged.json()["document"]["style"] == "p3"


def test_preferences_reference_and_sound_cue_routes_bound_inputs(make_client):
    owner = make_client("deeprajsharma592@gmail.com", "owner-d4b")
    ref = owner.post(
        "/api/v1/edit/preferences/reference",
        json={"reference": {"caption_y_pct": 99.0, "pacing_ms": 10, "motion_density": "not-a-density"}},
    )
    assert ref.status_code == 200, ref.text
    assert ref.json()["reference_style"] == {
        "motion_density": "balanced",
        "caption_y_pct": 88.0,
        "pacing_ms": 200,
    }
    cues = owner.post(
        "/api/v1/edit/preferences/sound-cues",
        json={
            "events": [
                {"kind": "speaker", "t0": 0.0},
                {"kind": "overlay", "spec_id": "gfx_kinetic_stat", "t0": 1.0},
            ],
            "fps": 30,
            "lufs": -16.0,
        },
    )
    assert cues.status_code == 200, cues.text
    body = cues.json()
    assert len(body["cues"]) == 1
    assert body["cues"][0]["sfx"] == "pop_reveal"
    prefs = owner.get("/api/v1/edit/preferences").json()["preferences"]
    assert prefs["reference_style"]["caption_y_pct"] == 88.0
    assert prefs["sound_cues"]["cues"][0]["sfx"] == "pop_reveal"


def test_start_run_uses_saved_look_and_director_taste_rules(make_client, monkeypatch, tmp_path):
    from backend.pipeline.edit_stages import EditRunResult
    from backend.routers import edit_router

    owner = make_client("deeprajsharma592@gmail.com", "owner-d4c")
    approved = {
        "clip_id": "first",
        "style": "hormozi",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "first.mp4", "sha256": "a" * 64},
        "captions": [
            {"t0": 0.0, "t1": 2.0, "y_pct": 84.0, "anim": "bounce_scale", "words": [{"w": "hello", "t0": 0.0, "t1": 1.0}]}
        ],
        "meta": {"style_overrides": {"motion_density": "quiet"}},
    }
    assert owner.post("/api/v1/edit/preferences/look", json={"document": approved}).status_code == 200

    src = tmp_path / "clip.mp4"
    src.write_bytes(b"fake")
    monkeypatch.setattr(edit_router, "_allowed_roots", lambda: [tmp_path])
    captured: dict[str, object] = {}

    def fake_run_stages(clip, **kwargs):
        captured["clip_context"] = dict(clip.clip_context or {})
        captured["kwargs"] = kwargs
        return EditRunResult(run_id="fake", clip_id=clip.clip_id, ok=True, document={"clip_id": clip.clip_id})

    monkeypatch.setattr(edit_router, "run_edit_stages", fake_run_stages)
    resp = owner.post(
        "/api/v1/edit/runs",
        json={
            "clip_id": "run_look",
            "source_path": str(src),
            "start": 0.0,
            "end": 2.0,
            "brief": {"prompt": "Keep the point", "tier": "go"},
            "use_saved_look": True,
        },
    )
    assert resp.status_code == 202, resp.text
    run = edit_router._get_run(resp.json()["run_id"])
    try:
        assert run.thread is not None
        run.thread.join(timeout=5.0)
        ctx = captured["clip_context"]
        assert ctx["brief"]["prompt"] == "Keep the point"
        assert ctx["saved_look"]["style"] == "hormozi"
        assert ctx["saved_look"]["caption_y_pct"] == 84.0
        assert captured["kwargs"]["taste_rules"] is None or isinstance(captured["kwargs"]["taste_rules"], list)
    finally:
        with edit_router._RUNS_LOCK:
            edit_router._RUNS.pop(run.run_id, None)
