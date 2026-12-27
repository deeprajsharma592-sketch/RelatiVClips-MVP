"""SSE event bus: real stage names, replay, dedupe, error events."""

from __future__ import annotations

import pytest

from backend.pipeline.events import (
    EDIT_STAGE_SEQUENCE,
    ERROR_EVENT,
    EVENT_NAMES,
    HERO_EVENT_NAMES,
    STAGE_NAMES,
    EventBus,
)


def test_stage_contract_is_closed():
    assert STAGE_NAMES == (
        "clip_selected",
        "transcribed",
        "layout_ready",
        "captions_ready",
        "fx_ready",
        "preview_ready",
        "clip_ready",
        "render_done",
    )
    assert HERO_EVENT_NAMES == ("hero_text_ready", "matte_started", "matte_ready")
    assert EVENT_NAMES == STAGE_NAMES + HERO_EVENT_NAMES + (ERROR_EVENT,)
    assert EDIT_STAGE_SEQUENCE == (
        "clip_selected",
        "transcribed",
        "layout_ready",
        "hero_text_ready",
        "matte_started",
        "captions_ready",
        "fx_ready",
        "matte_ready",
        "preview_ready",
    )
    assert set(EDIT_STAGE_SEQUENCE) <= set(EVENT_NAMES)


def test_emit_history_and_replay():
    bus = EventBus()
    first = bus.emit("run-1", "clip_selected", {"clip_id": "c"})
    second = bus.emit("run-1", "transcribed", {"segments": 2})
    assert first is not None and second is not None
    assert first.seq == 1 and second.seq == 2

    subscriber = bus.subscribe("run-1", replay=True)
    replay = [subscriber.get_nowait(), subscriber.get_nowait()]
    assert [event.stage for event in replay] == ["clip_selected", "transcribed"]
    assert replay[0].payload == {"clip_id": "c"}

    live = bus.emit("run-1", "layout_ready", {"segments": 1})
    assert subscriber.get_nowait().stage == "layout_ready"

    since = bus.history("run-1", since_seq=live.seq)
    assert since == []
    assert bus.last_seq("run-1") == 3


def test_duplicate_stage_is_ignored_unless_forced():
    bus = EventBus()
    assert bus.emit("run", "transcribed", {}) is not None
    assert bus.emit("run", "transcribed", {}) is None
    assert bus.emit("run", "transcribed", {}, force=True) is not None
    assert len(bus.history("run")) == 2


def test_unknown_stage_is_rejected():
    bus = EventBus()
    with pytest.raises(ValueError):
        bus.emit("run", "downloading", {})


def test_error_event_is_not_a_stage_but_is_emitted():
    bus = EventBus()
    event = bus.emit("run", ERROR_EVENT, {"stage": "transcribed", "message": "boom"}, force=True)
    assert event is not None
    assert event.stage == "error"
    assert event.payload["stage"] == "transcribed"


def test_unsubscribe_stops_delivery_and_clears_history():
    bus = EventBus()
    subscriber = bus.subscribe("run")
    bus.emit("run", "captions_ready", {})
    bus.unsubscribe("run", subscriber)
    bus.emit("run", "fx_ready", {})
    assert bus.subscriber_count("run") == 0
    assert [event.stage for event in bus.history("run")] == ["captions_ready", "fx_ready"]
    bus.clear("run")
    assert bus.history("run") == []


def test_sse_encoding_has_id_event_and_json_data():
    bus = EventBus()
    event = bus.emit("run", "preview_ready", {"edit_path": "cache/edit/x/edit.json"})
    encoded = event.sse()
    assert "id: 1\n" in encoded
    assert "event: preview_ready\n" in encoded
    assert '"edit_path":"cache/edit/x/edit.json"' in encoded
    assert encoded.endswith("\n\n")


def test_hero_and_matte_events_emit_without_altering_core_stage_names():
    bus = EventBus()
    for name in ("hero_text_ready", "matte_started", "matte_ready"):
        assert bus.emit("run-hero", name, {"ok": True}) is not None
    assert [e.stage for e in bus.history("run-hero")] == [
        "hero_text_ready",
        "matte_started",
        "matte_ready",
    ]
