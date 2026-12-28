"""Wave 3 (D3) tests: scoped patches, locks, scene-hash preservation, undo, and analytics hygiene."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from backend.database.models import (
    EditCorrectionModel,
    EditProjectModel,
    EditRevisionModel,
    EditTasteRuleModel,
    UserModel,
)
from backend.database.session import get_session
from backend.routers import auth_router, edit_router
from backend.services.edit_patches import (
    InvalidPatchTargetError,
    LockedTargetError,
    apply_scoped_patch,
    sanitize_correction_analytics,
    scene_hashes,
    translate_conversational_patch,
)

HASH = "a" * 64


def _v2_doc() -> dict[str, Any]:
    return {
        "clip_id": "clip_d3",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "source.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "type": "single_face",
                "t0": 0.0,
                "t1": 4.0,
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "tracks": [
            {
                "id": "source",
                "kind": "video",
                "band": "background",
                "clips": [
                    {"id": "c1", "t0": 0.0, "t1": 2.0, "node_ids": ["intro"]},
                    {"id": "c2", "t0": 2.0, "t1": 4.0, "node_ids": ["second_example"]},
                ],
            }
        ],
        "scene": [
            {"id": "intro", "kind": "video", "t0": 0.0, "t1": 2.0, "src": "source.mp4"},
            {"id": "second_example", "kind": "video", "t0": 2.0, "t1": 4.0, "src": "source.mp4"},
        ],
        "captions": [
            {
                "t0": 0.0,
                "t1": 2.0,
                "y_pct": 78.0,
                "anim": "pop",
                "words": [{"w": "hello", "t0": 0.0, "t1": 1.0}],
            }
        ],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "2.0.0", "style_overrides": {"locks": ["intro"]}},
    }


def test_scoped_patch_protects_locks_and_unrelated_hashes():
    doc = _v2_doc()
    before_hashes = scene_hashes(doc)

    op = translate_conversational_patch("simplify the second example", doc)
    assert op["target_id"] == "second_example"
    assert op["kind"] == "simplify_to_speaker"

    updated, after_hashes = apply_scoped_patch(doc, op)
    assert updated["scene"][1]["kind"] == "speaker"
    assert after_hashes["intro"] == before_hashes["intro"]
    assert after_hashes["captions[0]"] == before_hashes["captions[0]"]

    with pytest.raises(LockedTargetError):
        apply_scoped_patch(doc, {"kind": "simplify_to_speaker", "target_id": "intro"})

    with pytest.raises(InvalidPatchTargetError):
        apply_scoped_patch(doc, {"kind": "simplify_to_speaker", "target_id": "nonexistent"})


def test_analytics_sanitization_strips_transcript_and_signed_urls():
    raw = [
        {
            "kind": "caption_move",
            "text": "secret spoken words",
            "transcript": "full transcript",
            "before": {"y_pct": 78.0, "url": "https://r2.example.com/clip.mp4?X-Amz-Signature=abc123"},
            "after": {"y_pct": 88.0},
        }
    ]
    cleaned = sanitize_correction_analytics(raw)
    assert "text" not in cleaned[0]
    assert "transcript" not in cleaned[0]
    assert "[redacted-url]" in cleaned[0]["before"]["url"]
    assert "X-Amz-Signature" not in cleaned[0]["before"]["url"]


@pytest.fixture
def make_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'edit-d3.db'}"

    def _make(email: str, user_id: str) -> TestClient:
        async def override_session():
            engine = create_async_engine(database_url, poolclass=NullPool)
            async with engine.begin() as conn:
                for model in (
                    EditProjectModel,
                    EditRevisionModel,
                    EditCorrectionModel,
                    EditTasteRuleModel,
                ):
                    await conn.run_sync(model.__table__.create, checkfirst=True)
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


def test_patch_lock_dedup_and_undo_flow(make_client):
    client = make_client("deeprajsharma592@gmail.com", "owner-1")
    doc = _v2_doc()
    created = client.post(
        "/api/v1/edit/projects",
        json={"clip_id": "clip_d3", "document": doc, "operation_id": "init"},
    )
    assert created.status_code == 201
    proj_id = created.json()["project"]["id"]
    rev1_id = created.json()["revision"]["id"]

    # Locked target returns 423 Locked
    locked_resp = client.post(
        f"/api/v1/edit/projects/{proj_id}/patches",
        json={
            "op": {"kind": "simplify_to_speaker", "target_id": "intro"},
            "base_revision_id": rev1_id,
            "operation_id": "p_locked",
        },
    )
    assert locked_resp.status_code == 423

    # Patch captions[0] -> succeeds, preserves intro hash
    patch_resp = client.post(
        f"/api/v1/edit/projects/{proj_id}/patches",
        json={
            "op": {"kind": "move_caption", "target_id": "captions[0]", "params": {"y_pct": 86.0}},
            "base_revision_id": rev1_id,
            "operation_id": "p_move",
        },
    )
    assert patch_resp.status_code == 201
    rev2 = patch_resp.json()["revision"]
    assert rev2["document"]["captions"][0]["y_pct"] == 86.0

    # Retry same operation_id -> replayed
    retry_resp = client.post(
        f"/api/v1/edit/projects/{proj_id}/patches",
        json={
            "op": {"kind": "move_caption", "target_id": "captions[0]", "params": {"y_pct": 86.0}},
            "base_revision_id": rev1_id,
            "operation_id": "p_move",
        },
    )
    assert retry_resp.status_code == 201 and retry_resp.json()["replayed"] is True

    # Undo -> reverts y_pct back to 78.0 as revision 3
    undo_resp = client.post(
        f"/api/v1/edit/projects/{proj_id}/undo",
        json={"base_revision_id": rev2["id"], "operation_id": "p_undo"},
    )
    assert undo_resp.status_code == 201
    rev3 = undo_resp.json()["revision"]
    assert rev3["revision_number"] == 3
    assert rev3["document"]["captions"][0]["y_pct"] == 78.0
