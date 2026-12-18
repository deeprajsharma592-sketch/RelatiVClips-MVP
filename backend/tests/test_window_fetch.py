import pytest

from backend.pipeline import window_fetch


def test_no_window_is_off(monkeypatch):
    monkeypatch.setenv("WINDOW_FETCH_ENABLED", "1")
    assert window_fetch.padded_window(None, 3600) is None
    assert window_fetch.mode_for("task", None, None) == "off"


def test_padded_window_clamps_and_pads(monkeypatch):
    monkeypatch.setenv("WINDOW_FETCH_PAD_SECONDS", "20")
    assert window_fetch.padded_window([600, 1800], 5400) == (580, 1820)
    assert window_fetch.padded_window([0, 60], 5400) == (0, 80)
    assert window_fetch.padded_window([5300, 5390], 5400) == (5280, 5400)


def test_padded_window_rejects_invalid_ranges(monkeypatch):
    monkeypatch.setenv("WINDOW_FETCH_PAD_SECONDS", "20")
    assert window_fetch.padded_window([100, 100], 3600) is None
    assert window_fetch.padded_window([200, 100], 3600) is None
    assert window_fetch.padded_window(["x", 100], 3600) is None


def test_rollout_flag_and_allowlist(monkeypatch):
    monkeypatch.delenv("WINDOW_FETCH_ENABLED", raising=False)
    assert not window_fetch.enabled_for("task", "a@example.com")

    monkeypatch.setenv("WINDOW_FETCH_ENABLED", "1")
    monkeypatch.setenv("WINDOW_FETCH_PERCENT", "0")
    monkeypatch.setenv("WINDOW_FETCH_TEST_EMAILS", "Tester@Example.com")
    assert window_fetch.enabled_for("task", "tester@example.com")
    assert not window_fetch.enabled_for("task", "other@example.com")


def test_percentage_is_deterministic(monkeypatch):
    monkeypatch.setenv("WINDOW_FETCH_ENABLED", "1")
    monkeypatch.setenv("WINDOW_FETCH_PERCENT", "100")
    assert window_fetch.enabled_for("task-1")
    assert window_fetch.enabled_for("task-1")

    monkeypatch.setenv("WINDOW_FETCH_PERCENT", "0")
    assert not window_fetch.enabled_for("task-1")


def test_selection_mode_requires_window(monkeypatch):
    monkeypatch.setenv("WINDOW_FETCH_ENABLED", "1")
    monkeypatch.setenv("WINDOW_FETCH_PERCENT", "100")
    assert window_fetch.mode_for("task", None, [0, 600]) == "window"
    assert window_fetch.mode_for("task", None, None) == "off"
