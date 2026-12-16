from framing.layout_policy import ContextSignals, batch_context_position, choose_layout


def _signals(**overrides):
    values = {
        "landscape": True,
        "sampled_frames": 9,
        "edge_density": 0.04,
        "scene_change": 0.03,
        "face_count": 1,
        "face_coverage": 0.04,
    }
    values.update(overrides)
    return ContextSignals(**values)


def test_four_clip_batch_is_stably_shuffled_and_balanced():
    first = [batch_context_position(i, "task-123") for i in range(1, 5)]
    second = [batch_context_position(i, "task-123") for i in range(1, 5)]
    assert first == second
    assert first.count("top") == 2
    assert first.count("bottom") == 2


def test_gaming_and_irl_hints_preserve_context():
    for hint in ("gaming", "irl_streamer"):
        decision = choose_layout("auto", "top", hint, _signals())
        assert decision.mode == "context"


def test_visual_graphics_signal_preserves_context():
    decision = choose_layout(
        "auto", "bottom", None, _signals(edge_density=0.14, face_coverage=0.03)
    )
    assert decision.mode == "context"
    assert decision.context_position == "bottom"


def test_motion_led_irl_signal_keeps_batch_position():
    decision = choose_layout(
        "auto", "bottom", None,
        _signals(edge_density=0.04, scene_change=0.16, face_coverage=0.03),
    )
    assert decision.mode == "context"
    assert decision.context_position == "bottom"


def test_normal_talking_head_stays_portrait():
    decision = choose_layout(
        "auto", "top", None, _signals(edge_density=0.03, face_coverage=0.18)
    )
    assert decision.mode == "portrait"


def test_two_person_podcast_uses_conversation_policy():
    decision = choose_layout(
        "auto", "top", "podcast", _signals(face_count=2, distinct_identities_count=2, coexistence_fraction=0.5)
    )
    assert decision.mode == "conversation"


def test_two_faces_without_hint_uses_conversation_stack():
    decision = choose_layout(
        "auto", "top", None, _signals(face_count=2, distinct_identities_count=2, coexistence_fraction=0.5)
    )
    assert decision.mode == "conversation"


def test_zero_faces_landscape_uses_fit_blur():
    decision = choose_layout(
        "auto", "top", None, _signals(face_count=0)
    )
    assert decision.mode == "fit"


def test_explicit_layout_override_wins():
    decision = choose_layout("portrait", "bottom", "gaming", _signals())
    assert decision.mode == "portrait"


def test_motion_graphics_and_gameplay_stack_face_even_with_secondary_face():
    for hint in ("motion_graphics", "gameplay", "gaming", "broll", "explainer"):
        decision = choose_layout("auto", "top", hint, _signals(face_count=2))
        assert decision.mode == "context"

    # Auto visual signal without hint catches tight facecam gameplay / HUDs
    auto_mg = choose_layout(
        "auto", "bottom", None, _signals(edge_density=0.085, face_coverage=0.04)
    )
    assert auto_mg.mode == "context"
    assert auto_mg.context_position == "bottom"

    # Larger talking-head faces stay portrait to avoid duplicating the same speaker
    auto_talking_head = choose_layout(
        "auto", "bottom", None, _signals(edge_density=0.085, face_coverage=0.13)
    )
    assert auto_talking_head.mode == "portrait"


def _track(tid: int, cx_norm: float, cy_norm: float, w_norm: float = 0.10, h_norm: float = 0.18, mouth: float = 0.1):
    w, h = int(1920 * w_norm), int(1080 * h_norm)
    x, y = int(1920 * cx_norm - w / 2), int(1080 * cy_norm - h / 2)
    return {
        "track_id": tid,
        "identity_id": tid,
        "samples": [{"t": t * 0.1, "box": [x, y, w, h], "mouth": mouth} for t in range(30)],
    }


def test_talk_show_two_guests_use_clean_stack_2_not_screen_and_hosts():
    from framing.layout_engine import _classify

    tracks = [_track(1, 0.25, 0.28), _track(2, 0.72, 0.28)]
    hint = {"mode": "auto", "context": False, "analyze_hosts": True, "screen_detail": True, "center_content_box_norm": [0.2, 0.1, 0.6, 0.8]}
    kind, ids, _reason = _classify(tracks, 1.0, 1920, 1080, {}, [], None, (), hint)
    assert kind == "stack_2"
    assert ids == [1, 2]


def test_talk_show_single_guest_uses_single_face_not_empty_curtain_facecam():
    from framing.layout_engine import _classify

    tracks = [_track(1, 0.72, 0.28)]
    hint = {"mode": "auto", "context": False, "analyze_hosts": True, "screen_detail": True, "center_content_box_norm": [0.2, 0.1, 0.6, 0.8]}
    kind, ids, _reason = _classify(tracks, 1.0, 1920, 1080, {}, [], None, (), hint)
    assert kind == "single_face"
    assert ids == [1]


def test_talk_show_three_guests_pick_top_two_stack_2_instead_of_cramped_grid():
    from framing.layout_engine import _classify

    tracks = [_track(1, 0.24, 0.28, mouth=0.8), _track(2, 0.50, 0.28, mouth=0.1), _track(3, 0.76, 0.28, mouth=0.6)]
    hint = {"mode": "auto", "context": False, "analyze_hosts": True, "screen_detail": True}
    kind, ids, reason = _classify(tracks, 1.0, 1920, 1080, {}, [], None, (), hint)
    assert kind == "stack_2"
    assert ids == [1, 3]
    assert reason == "group_top_two"


def test_opening_impact_white_flash_is_off_by_default(monkeypatch):
    from framing.impact import opening_filters

    monkeypatch.delenv("RELATIV_OPENING_IMPACT", raising=False)
    assert opening_filters() == []
    monkeypatch.setenv("RELATIV_OPENING_IMPACT", "1")
    assert any("fade=t=in" in f for f in opening_filters())
