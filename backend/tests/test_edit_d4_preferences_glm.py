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
