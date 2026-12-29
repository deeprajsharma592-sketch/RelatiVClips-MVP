from __future__ import annotations

import hashlib
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from httpx import ASGITransport, AsyncClient


def _clear_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "R2_ENDPOINT",
        "R2_ACCOUNT_ID",
        "R2_BUCKET",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_PUBLIC_URL",
        "R2_REGION",
        "R2_MAX_BYTES",
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_STORAGE_BUCKET",
        "SUPABASE_STORAGE_PUBLIC",
    ):
        monkeypatch.delenv(key, raising=False)


class TestClipStorageService:
    def test_unconfigured_is_graceful_noop(self, monkeypatch, tmp_path: Path):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        mp4 = tmp_path / "c1.mp4"
        mp4.write_bytes(b"mp4-bytes")

        assert clip_storage.get_storage_backend() is None
        assert clip_storage.is_clip_storage_configured() is False
        assert clip_storage.upload_file(mp4, "clips/t1/c1.mp4") is None

        bundle = clip_storage.upload_clip_bundle(
            {"clip_id": "c1", "file_path": str(mp4)},
            task_id="t1",
            outputs_dir=tmp_path,
        )
        assert bundle == {
            "storage_url": None,
            "thumb_storage_url": None,
            "storage_key": None,
        }

    def test_r2_upload_public_url_and_sigv4_headers(self, monkeypatch, tmp_path: Path):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
        monkeypatch.setenv("R2_BUCKET", "relativ-clips")
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "AKIA_TEST_KEY")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET_TEST_KEY")
        monkeypatch.setenv("R2_PUBLIC_URL", "https://media.relativclips.com/")

        mp4 = tmp_path / "clip_1.mp4"
        thumb = tmp_path / "clip_1_thumb.jpg"
        mp4.write_bytes(b"video-payload-123")
        thumb.write_bytes(b"jpeg-payload-456")

        requests_seen: list[tuple[str, str, dict[str, str], bytes]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests_seen.append(
                (request.method, str(request.url), dict(request.headers), request.read())
            )
            return httpx.Response(200)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            bundle = clip_storage.upload_clip_bundle(
                {"clip_id": "clip_1", "file_path": str(mp4)},
                task_id="task_99",
                outputs_dir=tmp_path,
                client=client,
            )

        assert clip_storage.get_storage_backend() == "r2"
        assert bundle["storage_key"] == "clips/task_99/clip_1.mp4"
        assert bundle["storage_url"] == "https://media.relativclips.com/clips/task_99/clip_1.mp4"
        assert bundle["thumb_storage_url"] == "https://media.relativclips.com/clips/task_99/clip_1_thumb.jpg"

        assert len(requests_seen) == 2
        method_v, url_v, headers_v, body_v = requests_seen[0]
        assert method_v == "PUT"
        assert url_v == "https://acct123.r2.cloudflarestorage.com/relativ-clips/clips/task_99/clip_1.mp4"
        assert body_v == b"video-payload-123"
        assert headers_v["content-type"] == "video/mp4"
        assert headers_v["content-length"] == str(len(b"video-payload-123"))
        assert headers_v["x-amz-content-sha256"] == hashlib.sha256(b"video-payload-123").hexdigest()
        assert headers_v["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIA_TEST_KEY/")
        assert "SignedHeaders=host;x-amz-content-sha256;x-amz-date" in headers_v["authorization"]

        method_t, url_t, headers_t, body_t = requests_seen[1]
        assert method_t == "PUT"
        assert url_t == "https://acct123.r2.cloudflarestorage.com/relativ-clips/clips/task_99/clip_1_thumb.jpg"
        assert body_t == b"jpeg-payload-456"
        assert headers_t["content-type"] == "image/jpeg"

    def test_public_r2_download_forces_attachment_url(self, monkeypatch):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
        monkeypatch.setenv("R2_BUCKET", "relativ-clips")
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "AKIA_TEST_KEY")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET_TEST_KEY")
        monkeypatch.setenv("R2_PUBLIC_URL", "https://media.relativclips.com/")

        inline, _ = clip_storage.resolve_clip_urls(
            "clips/task_1/clip_1.mp4",
            "https://media.relativclips.com/clips/task_1/clip_1.mp4",
            None,
        )
        assert inline == "https://media.relativclips.com/clips/task_1/clip_1.mp4"

        download, _ = clip_storage.resolve_clip_urls(
            "clips/task_1/clip_1.mp4",
            "https://media.relativclips.com/clips/task_1/clip_1.mp4",
            None,
            download_filename="clip_1.mp4",
        )
        assert download is not None
        assert "X-Amz-Signature=" in download
        assert "response-content-disposition=attachment" in download

    def test_r2_private_presigned_url_signature_valid(self, monkeypatch, tmp_path: Path):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("R2_ENDPOINT", "https://acct999.r2.cloudflarestorage.com")
        monkeypatch.setenv("R2_BUCKET", "private-bucket")
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "ACCESS123")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET456")

        fixed_now = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
        presigned = clip_storage.presign_r2_get_url(
            "clips/t1/c1.mp4",
            expires_in=3600,
            download_filename="c1.mp4",
            now=fixed_now,
        )
        assert presigned is not None
        parsed = urlsplit(presigned)
        assert parsed.netloc == "acct999.r2.cloudflarestorage.com"
        assert parsed.path == "/private-bucket/clips/t1/c1.mp4"

        qs = parse_qs(parsed.query)
        assert qs["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
        assert qs["X-Amz-Credential"] == ["ACCESS123/20261204/auto/s3/aws4_request"]
        assert qs["X-Amz-Date"] == ["20261204T120000Z"]
        assert qs["X-Amz-Expires"] == ["3600"]
        assert qs["X-Amz-SignedHeaders"] == ["host"]
        assert qs["response-content-disposition"] == ['attachment; filename="c1.mp4"']
        sig = qs["X-Amz-Signature"][0]
        assert len(sig) == 64

        # Independently verify exact byte-for-byte SigV4 presigned GET signature
        from urllib.parse import quote
        canon_qs = "&".join([
            f"X-Amz-Algorithm={quote('AWS4-HMAC-SHA256', safe='-_.~')}",
            f"X-Amz-Credential={quote('ACCESS123/20261204/auto/s3/aws4_request', safe='-_.~')}",
            f"X-Amz-Date=20261204T120000Z",
            f"X-Amz-Expires=3600",
            f"X-Amz-SignedHeaders=host",
            f"response-content-disposition={quote('attachment; filename=\"c1.mp4\"', safe='-_.~')}",
        ])
        canon_req = "\n".join([
            "GET",
            "/private-bucket/clips/t1/c1.mp4",
            canon_qs,
            "host:acct999.r2.cloudflarestorage.com\n",
            "host",
            "UNSIGNED-PAYLOAD",
        ])
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            "20261204T120000Z",
            "20261204/auto/s3/aws4_request",
            hashlib.sha256(canon_req.encode("utf-8")).hexdigest(),
        ])
        k_date = hmac.new(b"AWS4SECRET456", b"20261204", hashlib.sha256).digest()
        k_region = hmac.new(k_date, b"auto", hashlib.sha256).digest()
        k_service = hmac.new(k_region, b"s3", hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()
        expected_sig = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        assert sig == expected_sig

        # resolve_clip_urls refreshes private presigned URLs for both video & thumb
        mp4 = tmp_path / "c1.mp4"
        thumb = tmp_path / "c1_thumb.jpg"
        mp4.write_bytes(b"v")
        thumb.write_bytes(b"j")
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200))) as client:
            bundle = clip_storage.upload_clip_bundle(
                {"clip_id": "c1", "file_path": str(mp4)},
                task_id="t1",
                outputs_dir=tmp_path,
                client=client,
            )
        assert "X-Amz-Signature=" in (bundle["storage_url"] or "")
        assert "X-Amz-Signature=" in (bundle["thumb_storage_url"] or "")

        refreshed_v, refreshed_t = clip_storage.resolve_clip_urls(
            bundle["storage_key"],
            bundle["storage_url"],
            bundle["thumb_storage_url"],
            download_filename="c1.mp4",
        )
        assert "response-content-disposition=attachment" in (refreshed_v or "")
        assert "X-Amz-Signature=" in (refreshed_t or "")

    def test_r2_budget_guardrail_prunes_oldest_objects(self, monkeypatch):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
        monkeypatch.setenv("R2_BUCKET", "relativ-clips")
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "AKIA_TEST_KEY")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET_TEST_KEY")
        monkeypatch.setenv("R2_MAX_BYTES", "1000")

        deleted_keys: list[str] = []
        list_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
  <Contents>
    <Key>clips/old/first.mp4</Key>
    <LastModified>2026-12-01T00:00:00.000Z</LastModified>
    <Size>500</Size>
  </Contents>
  <Contents>
    <Key>clips/mid/second.mp4</Key>
    <LastModified>2026-12-02T00:00:00.000Z</LastModified>
    <Size>400</Size>
  </Contents>
</ListBucketResult>"""

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(200, text=list_xml)
            if request.method == "DELETE":
                deleted_keys.append(urlsplit(str(request.url)).path)
                return httpx.Response(204)
            return httpx.Response(405)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            ok = clip_storage.enforce_r2_storage_budget(300, client=client)
            assert ok is True
            assert deleted_keys == ["/relativ-clips/clips/old/first.mp4"]
            too_big = clip_storage.enforce_r2_storage_budget(1500, client=client)
            assert too_big is False

    def test_supabase_storage_fallback_public_and_signed(self, monkeypatch, tmp_path: Path):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "srv_secret_key")
        monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "clips")

        mp4 = tmp_path / "clip_sb.mp4"
        thumb = tmp_path / "clip_sb_thumb.jpg"
        mp4.write_bytes(b"sb-video")
        thumb.write_bytes(b"sb-thumb")

        seen: list[tuple[str, str, dict[str, str]]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append((request.method, str(request.url), dict(request.headers)))
            if "/object/sign/" in str(request.url):
                return httpx.Response(200, json={"signedURL": "/object/sign/clips/tok123?token=abc"})
            return httpx.Response(200, json={"Key": "clips/test"})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            bundle = clip_storage.upload_clip_bundle(
                {"clip_id": "clip_sb", "file_path": str(mp4)},
                task_id="t_sb",
                outputs_dir=tmp_path,
                client=client,
            )

        assert clip_storage.get_storage_backend() == "supabase"
        assert bundle["storage_key"] == "clips/t_sb/clip_sb.mp4"
        assert bundle["storage_url"] == "https://proj.supabase.co/storage/v1/object/public/clips/clips/t_sb/clip_sb.mp4"
        assert bundle["thumb_storage_url"] == "https://proj.supabase.co/storage/v1/object/public/clips/clips/t_sb/clip_sb_thumb.jpg"
        assert seen[0][0] == "POST"
        assert seen[0][1] == "https://proj.supabase.co/storage/v1/object/clips/clips/t_sb/clip_sb.mp4"
        assert seen[0][2]["authorization"] == "Bearer srv_secret_key"
        assert seen[0][2]["x-upsert"] == "true"

        # Now verify private Supabase Storage signed mode
        monkeypatch.setenv("SUPABASE_STORAGE_PUBLIC", "false")
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            private_url = clip_storage.upload_file(mp4, "clips/t_sb/clip_sb.mp4", content_type="video/mp4", client=client)
        assert private_url == "https://proj.supabase.co/storage/v1/object/sign/clips/tok123?token=abc"

    def test_upload_failure_does_not_raise(self, monkeypatch, tmp_path: Path):
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
        monkeypatch.setenv("R2_BUCKET", "relativ-clips")
        monkeypatch.setenv("R2_ACCESS_KEY_ID", "AKIA")
        monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET")

        mp4 = tmp_path / "fail.mp4"
        mp4.write_bytes(b"1234")

        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(500, text="boom"))) as client:
            bundle = clip_storage.upload_clip_bundle(
                {"clip_id": "fail", "file_path": str(mp4)},
                task_id="t1",
                outputs_dir=tmp_path,
                client=client,
            )
        assert bundle == {
            "storage_url": None,
            "thumb_storage_url": None,
            "storage_key": None,
        }


class TestModelsAndPersistence:
    def test_clip_model_and_session_migrations_have_storage_columns(self):
        from backend.database.models import ClipModel
        from backend.database import session as db_session
        import inspect

        col_names = {c.name for c in ClipModel.__table__.columns}
        assert {"storage_url", "thumb_storage_url", "storage_key"}.issubset(col_names)

        src = inspect.getsource(db_session.init_db)
        assert "ALTER TABLE clips ADD COLUMN IF NOT EXISTS storage_url" in src
        assert "ALTER TABLE clips ADD COLUMN IF NOT EXISTS thumb_storage_url" in src
        assert "ALTER TABLE clips ADD COLUMN IF NOT EXISTS storage_key" in src

    @pytest.mark.asyncio
    async def test_task_store_persist_completion_uploads_and_saves_urls(self, monkeypatch, tmp_path: Path):
        from backend.utils.task_store import TaskStore
        from backend.database import session as db_session
        from backend.database.repository import ClipRepository, TaskRepository
        from backend.services import clip_storage

        store = TaskStore()
        task = store.create_task("https://youtu.be/dQw4w9WgXcQ", user_id="u-1", persist=False)
        task_id = task["task_id"]

        mp4 = tmp_path / "clip_a.mp4"
        thumb = tmp_path / "clip_a_thumb.jpg"
        mp4.write_bytes(b"mp4-content")
        thumb.write_bytes(b"jpg-content")

        clip_payload = [{
            "clip_id": "clip_a",
            "start": 5.0,
            "end": 25.0,
            "duration_s": 20.0,
            "caption": "hello world",
            "viral_title": "Hook",
            "hashtags": ["#ai", "#shorts"],
            "file_path": str(mp4),
            "file_size_mb": 1.2,
            "story_score": 89,
        }]
        store.update_task(task_id, status="complete", progress=100, clips=clip_payload)

        monkeypatch.setattr(clip_storage, "is_clip_storage_configured", lambda: True)
        monkeypatch.setattr(
            clip_storage,
            "upload_clip_bundle",
            lambda clip, task_id=None, **kw: {
                "storage_url": f"https://cdn.example.com/clips/{task_id}/{clip['clip_id']}.mp4",
                "thumb_storage_url": f"https://cdn.example.com/clips/{task_id}/{clip['clip_id']}_thumb.jpg",
                "storage_key": f"clips/{task_id}/{clip['clip_id']}.mp4",
            },
        )

        saved_rows = []
        @asynccontextmanager
        async def fake_session():
            yield object()

        monkeypatch.setattr(db_session, "async_session", fake_session)
        monkeypatch.setattr(TaskRepository, "update", AsyncMock(return_value=None))

        async def fake_bulk_create(_sess, rows):
            saved_rows.extend(rows)
            return []

        monkeypatch.setattr(ClipRepository, "bulk_create", fake_bulk_create)

        enriched = await store._persist_task_completion(
            task_id,
            clip_payload,
            task_kwargs={"status": "complete", "progress": 100},
        )

        assert len(saved_rows) == 1
        row = saved_rows[0]
        assert row["clip_id"] == "clip_a"
        assert row["hashtags"] == "#ai #shorts"
        assert row["storage_key"] == f"clips/{task_id}/clip_a.mp4"
        assert row["storage_url"] == f"https://cdn.example.com/clips/{task_id}/clip_a.mp4"
        assert row["thumb_storage_url"] == f"https://cdn.example.com/clips/{task_id}/clip_a_thumb.jpg"

        assert enriched[0]["download_url"] == row["storage_url"]
        mem_status = store.get_task_status(task_id)
        assert mem_status is not None
        assert mem_status["clips"][0]["storage_url"] == row["storage_url"]
        assert mem_status["clips"][0]["thumb_storage_url"] == row["thumb_storage_url"]
        assert mem_status["clips"][0]["download_url"] == row["storage_url"]

    @pytest.mark.asyncio
    async def test_clip_repository_bulk_create_upserts_existing_clip(self, monkeypatch):
        from backend.database.models import ClipModel
        from backend.database.repository import ClipRepository

        existing = ClipModel(
            clip_id="dup_clip",
            task_id="t1",
            start=0.0,
            end=15.0,
            duration_s=15.0,
            caption="old",
            viral_title="Old",
            hashtags="",
            file_path="/tmp/dup.mp4",
            file_size_mb=1.0,
        )
        added = []

        class FakeSession:
            def add(self, obj):
                added.append(obj)

            async def commit(self):
                return None

            async def refresh(self, _obj):
                return None

        monkeypatch.setattr(
            ClipRepository,
            "get_by_clip_id",
            AsyncMock(side_effect=lambda _s, cid: existing if cid == "dup_clip" else None),
        )

        rows = await ClipRepository.bulk_create(
            FakeSession(),
            [{
                "clip_id": "dup_clip",
                "task_id": "t1",
                "start": 0.0,
                "end": 15.0,
                "duration_s": 15.0,
                "storage_url": "https://pub.r2.dev/clips/t1/dup_clip.mp4",
                "thumb_storage_url": "https://pub.r2.dev/clips/t1/dup_clip_thumb.jpg",
                "storage_key": "clips/t1/dup_clip.mp4",
            }],
        )
        assert added == []
        assert rows[0] is existing
        assert existing.storage_url == "https://pub.r2.dev/clips/t1/dup_clip.mp4"
        assert existing.thumb_storage_url == "https://pub.r2.dev/clips/t1/dup_clip_thumb.jpg"
        assert existing.storage_key == "clips/t1/dup_clip.mp4"

    @pytest.mark.asyncio
    async def test_status_endpoint_prefers_cloud_urls_when_present(self, monkeypatch):
        from backend.main import app, task_store
        from httpx import ASGITransport, AsyncClient

        monkeypatch.setattr("backend.routers.auth_router.get_current_user", AsyncMock(return_value=SimpleNamespace(id="owner")))
        monkeypatch.setattr(task_store, "get_task", lambda _: {"user_id": "owner"})
        monkeypatch.setattr(
            task_store,
            "get_task_status",
            lambda _tid: {
                "task_id": "cloud-task",
                "status": "complete",
                "progress": 100,
                "clips": [{
                    "clip_id": "c_cloud",
                    "file_path": "/private/c_cloud.mp4",
                    "storage_url": "https://pub.r2.dev/clips/cloud-task/c_cloud.mp4",
                    "thumb_storage_url": "https://pub.r2.dev/clips/cloud-task/c_cloud_thumb.jpg",
                }],
            },
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/status/cloud-task")
        assert resp.status_code == 200
        clip = resp.json()["clips"][0]
        assert "file_path" not in clip
        assert clip["download_url"] == "https://pub.r2.dev/clips/cloud-task/c_cloud.mp4"
        assert clip["thumbnail_url"] == "https://pub.r2.dev/clips/cloud-task/c_cloud_thumb.jpg"


class TestVaultAndCloudFallbackRoutes:
    @pytest.mark.asyncio
    async def test_vault_requires_auth(self):
        from backend.main import app

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/vault")
        assert resp.status_code in (401, 503)

    @pytest.mark.asyncio
    async def test_vault_returns_user_projects_and_sanitizes_paths(self, monkeypatch):
        from backend.main import app
        from backend.routers import auth_router
        from backend.database import session as db_session
        from backend.database.repository import TaskRepository
        from backend.services import clip_storage

        _clear_storage_env(monkeypatch)
        fake_user = SimpleNamespace(id="user-42", email="creator@example.com")
        fake_clip = SimpleNamespace(
            id=1,
            clip_id="abc_1_10s",
            task_id="task-111",
            start=10.0,
            end=35.0,
            duration_s=25.0,
            caption="Clip caption",
            viral_title="Big Hook",
            hashtags="#tech",
            file_path="/secret/local/abc_1_10s.mp4",
            file_size_mb=4.5,
            story_score=91,
            storage_url="https://pub.r2.dev/clips/task-111/abc_1_10s.mp4",
            thumb_storage_url="https://pub.r2.dev/clips/task-111/abc_1_10s_thumb.jpg",
            storage_key="clips/task-111/abc_1_10s.mp4",
            caption_words=None,
            caption_style=None,
            caption_layout=None,
            subject_track=None,
            created_at=datetime(2026, 12, 4, 10, 0, 0),
        )
        fake_task = SimpleNamespace(
            task_id="task-111",
            user_id="user-42",
            url="https://www.youtube.com/watch?v=3CzfMXQs0rA",
            status="complete",
            progress=100,
            created_at=datetime(2026, 12, 4, 9, 55, 0),
            clips=[fake_clip],
        )

        async def override_user():
            return fake_user

        async def override_session():
            yield object()

        monkeypatch.setattr(TaskRepository, "get_vault_for_user", AsyncMock(return_value=[fake_task]))
        monkeypatch.setattr(clip_storage, "resolve_clip_urls", lambda _k, su, tu, **kw: (su, tu))
        app.dependency_overrides[auth_router.get_current_user] = override_user
        app.dependency_overrides[db_session.get_session] = override_session
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.get("/api/v1/vault")
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        proj = body["projects"][0]
        assert proj["task_id"] == "task-111"
        assert proj["status"] == "ready"
        assert proj["title"] == 'Youtube Video : "3CzfMXQs0rA"'
        assert proj["source_thumbnail_url"] == "https://img.youtube.com/vi/3CzfMXQs0rA/hqdefault.jpg"
        clip = proj["clips"][0]
        assert "file_path" not in clip
        assert clip["storage_url"] == "https://pub.r2.dev/clips/task-111/abc_1_10s.mp4"
        assert clip["thumb_storage_url"] == "https://pub.r2.dev/clips/task-111/abc_1_10s_thumb.jpg"
        assert clip["download_url"] == "https://pub.r2.dev/clips/task-111/abc_1_10s.mp4"
        assert clip["thumbnail_url"] == "https://pub.r2.dev/clips/task-111/abc_1_10s_thumb.jpg"

    @pytest.mark.asyncio
    async def test_download_thumbnail_and_ticket_fallback_to_cloud_when_local_missing(self, monkeypatch, tmp_path: Path):
        from backend import main as backend_main
        from backend.database import session as db_session
        from backend.database.repository import ClipRepository
        from backend.routers import auth_router

        _clear_storage_env(monkeypatch)
        monkeypatch.setattr(backend_main, "OUTPUTS_DIR", tmp_path)
        monkeypatch.setattr(db_session, "_DB_AVAILABLE", True)

        @asynccontextmanager
        async def fake_session():
            session = AsyncMock()
            session.execute.return_value = Mock(one_or_none=lambda: ("user-42",))
            yield session

        monkeypatch.setattr(db_session, "async_session", fake_session)

        cloud_clip = SimpleNamespace(
            clip_id="cloud_clip_1",
            storage_key="clips/t1/cloud_clip_1.mp4",
            storage_url="https://pub.r2.dev/clips/t1/cloud_clip_1.mp4",
            thumb_storage_url="https://pub.r2.dev/clips/t1/cloud_clip_1_thumb.jpg",
        )
        monkeypatch.setattr(
            ClipRepository,
            "get_by_clip_id",
            AsyncMock(side_effect=lambda _s, cid: cloud_clip if cid == "cloud_clip_1" else None),
        )

        async def override_user():
            return SimpleNamespace(id="user-42")

        backend_main.app.dependency_overrides[auth_router.get_current_user] = override_user
        monkeypatch.setattr(auth_router, "get_current_user", AsyncMock(return_value=await override_user()))
        try:
            async with AsyncClient(
                transport=ASGITransport(app=backend_main.app),
                base_url="http://test",
                follow_redirects=False,
            ) as client:
                dl_resp = await client.get("/download/cloud_clip_1")
                dl_head = await client.head("/api/v1/download/cloud_clip_1")
                th_resp = await client.get("/thumbnail/cloud_clip_1")
                tk_resp = await client.get("/api/v1/download-ticket/cloud_clip_1?download=1")
                missing_resp = await client.get("/download/does_not_exist")
        finally:
            backend_main.app.dependency_overrides.clear()

        assert dl_resp.status_code == 307
        assert dl_resp.headers["location"] == "https://pub.r2.dev/clips/t1/cloud_clip_1.mp4"
        assert dl_head.status_code == 307
        assert dl_head.headers["location"] == "https://pub.r2.dev/clips/t1/cloud_clip_1.mp4"

        assert th_resp.status_code == 307
        assert th_resp.headers["location"] == "https://pub.r2.dev/clips/t1/cloud_clip_1_thumb.jpg"

        assert tk_resp.status_code == 200
        assert tk_resp.json()["url"] == "https://pub.r2.dev/clips/t1/cloud_clip_1.mp4"
        assert tk_resp.json()["direct"] is True
        assert tk_resp.json()["storage"] == "cloud"

        assert missing_resp.status_code == 404

    @pytest.mark.asyncio
    async def test_local_outputs_dir_served_before_cloud_fallback(self, monkeypatch, tmp_path: Path):
        from backend import main as backend_main
        from backend.routers import auth_router

        from backend.database import session as db_session

        session = AsyncMock()
        session.execute.return_value = Mock(one_or_none=lambda: ("user-42",))
        @asynccontextmanager
        async def fake_session():
            yield session

        monkeypatch.setattr(db_session, "async_session", fake_session)
        monkeypatch.setitem(backend_main.app.dependency_overrides, auth_router.get_session, lambda: session)
        monkeypatch.setattr(auth_router, "get_current_user", AsyncMock(return_value=SimpleNamespace(id="user-42")))

        (tmp_path / "local_clip.mp4").write_bytes(b"local-mp4-data")
        (tmp_path / "local_clip_thumb.jpg").write_bytes(b"local-jpg-data")
        monkeypatch.setattr(backend_main, "OUTPUTS_DIR", tmp_path)

        async with AsyncClient(
            transport=ASGITransport(app=backend_main.app),
            base_url="http://test",
            follow_redirects=False,
        ) as client:
            dl_resp = await client.get("/download/local_clip")
            th_resp = await client.get("/thumbnail/local_clip")

        assert dl_resp.status_code == 200
        assert dl_resp.content == b"local-mp4-data"
        assert th_resp.status_code == 200
        assert th_resp.content == b"local-jpg-data"
