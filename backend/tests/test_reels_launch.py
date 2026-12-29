from unittest.mock import Mock

from backend.pipeline.faceless import images, resolve_mode, MODE_PALETTES, _MODE_SCENE_CYCLES
from backend.services import edit_access


def test_public_launch_and_private_preview_cohort(monkeypatch):
    monkeypatch.setenv("EDIT_BETA_EMAILS", "")
    monkeypatch.setenv("EDIT_ALLOWED_EMAILS", " Tester@Example.org ")
    monkeypatch.setenv("EDIT_PUBLIC_LAUNCH", "0")
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    assert edit_access.is_edit_beta_user("tester@example.org")
    assert not edit_access.is_edit_beta_user("other@example.org")
    monkeypatch.setenv("EDIT_PUBLIC_LAUNCH", "1")
    assert edit_access.access_payload("other@example.org")["remotion_skills"]
    assert "other@example.org" not in edit_access.beta_emails()


def test_diary_has_legacy_scene_fallback():
    mode = resolve_mode({"faceless_mode": "xperiment_diary"})
    assert mode == "xperiment_diary"
    assert MODE_PALETTES[mode] and _MODE_SCENE_CYCLES[mode]


def test_gpu_contention_does_not_trigger_paid_failover(monkeypatch):
    paid = Mock()
    monkeypatch.setattr(images, "_acquire_loq_lock", Mock(side_effect=images._GpuBusy()))
    frame = images.generate_keyframe(
        "k1", "A desk", loq_base_url="http://localhost:8188",
        loq_http_post=Mock(), http_post=paid,
    )
    assert frame.fallback and frame.reason == "loq_gpu_busy"
    paid.assert_not_called()
