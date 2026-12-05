"""Tests for the fail-closed legacy ops/debug route guard."""

import pytest

from backend.utils import ops_guard


@pytest.mark.parametrize(
    "path",
    [
        "/debug",
        "/debug/test-clip",
        "/admin/git-pull",
        "/admin/install-deps",
        "/admin/cache/clear",
        "/api/v1/debug-db",
        "/api/v1/tasks/recent",
        "/clips",
        "/clips/rendered.mp4",
        "/cookie-status",
        "/smoke-test-llm",
    ],
)
def test_ops_paths_are_detected(path):
    assert ops_guard.is_ops_path(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "/health",
        "/version",
        "/api/v1/admin/overview",
        "/api/v1/clips/pending-review",
        "/api/v1/download-ticket/abc",
        "/download/abc",
    ],
)
def test_public_paths_are_not_ops_paths(path):
    assert ops_guard.is_ops_path(path) is False


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("ENABLE_OPS_ROUTES", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    assert ops_guard.ops_request_allowed({}) is False


def test_development_allows_when_enabled(monkeypatch):
    monkeypatch.setenv("ENABLE_OPS_ROUTES", "1")
    monkeypatch.setenv("APP_ENV", "development")
    assert ops_guard.ops_request_allowed({}) is True


def test_production_requires_token(monkeypatch):
    monkeypatch.setenv("ENABLE_OPS_ROUTES", "1")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("OPS_TOKEN", raising=False)
    assert ops_guard.ops_request_allowed({}) is False


def test_production_rejects_wrong_token(monkeypatch):
    monkeypatch.setenv("ENABLE_OPS_ROUTES", "1")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OPS_TOKEN", "correct-token")
    assert ops_guard.ops_request_allowed({"x-ops-token": "wrong"}) is False


def test_production_accepts_correct_token(monkeypatch):
    monkeypatch.setenv("ENABLE_OPS_ROUTES", "1")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OPS_TOKEN", "correct-token")
    assert ops_guard.ops_request_allowed({"x-ops-token": "correct-token"}) is True
