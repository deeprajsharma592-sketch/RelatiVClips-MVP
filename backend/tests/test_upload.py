"""
Tests for the /upload endpoint and its interaction with /process/local.

The endpoint is authenticated and generates its own owner-prefixed filename;
client-supplied task_id values must never control the path.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def app_client():
    from backend.main import app

    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(app_client):
    from backend.main import app
    from backend.routers.auth_router import get_current_user

    user = SimpleNamespace(
        id="testuser1234",
        email="qa@example.com",
        role="creator",
        is_admin=False,
    )
    app.dependency_overrides[get_current_user] = lambda: user
    yield app_client
    app.dependency_overrides.pop(get_current_user, None)


def _upload(client, name="myvideo.mp4", content=b"\x00\x00\x00\x20ftypisom" + b"\x00" * 1000, query=""):
    return client.post(
        f"/upload{query}",
        files={"file": (name, content, "video/mp4")},
    )


class TestUpload:
    def test_upload_requires_auth(self, app_client):
        from backend.main import app

        app.dependency_overrides.clear()
        r = _upload(app_client)
        assert r.status_code == 401

    def test_upload_mp4_succeeds(self, client):
        r = _upload(client)
        assert r.status_code == 200
        body = r.json()
        assert "file_path" in body
        assert body["task_id"].startswith("testuser1234_")
        assert body["file_path"].endswith(".mp4")
        assert body["size_mb"] >= 0
        from backend.utils.config import TEMP_DIR

        path = Path(body["file_path"]).resolve()
        assert path.exists()
        assert path.is_relative_to((TEMP_DIR / "uploads").resolve())

    def test_upload_rejects_non_video(self, client):
        r = _upload(client, name="malware.exe", content=b"fake")
        assert r.status_code == 400
        assert "Unsupported video format" in r.json()["detail"]

    def test_upload_accepts_all_formats(self, client):
        for ext in ["mp4", "mov", "avi", "mkv", "webm", "m4v", "flv", "wmv"]:
            r = _upload(client, name=f"v.{ext}", content=b"fake")
            assert r.status_code == 200, f"{ext} rejected: {r.text}"

    def test_client_task_id_cannot_escape_uploads_dir(self, client):
        r = _upload(client, query="?task_id=../../outputs/evil")
        assert r.status_code == 200
        body = r.json()
        from backend.utils.config import TEMP_DIR

        path = Path(body["file_path"]).resolve()
        assert path.is_relative_to((TEMP_DIR / "uploads").resolve())
        assert ".." not in body["file_path"]
