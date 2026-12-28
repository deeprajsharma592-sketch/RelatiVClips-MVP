"""API tests for the Edit correction ledger and taste-rule endpoints.

Uses a real (file-backed) SQLite database through the same async session
dependency the app uses, so insert/upsert/delete behaviour is exercised rather
than mocked. The pure diff/extract logic has its own tests in
``test_edit_taste.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from backend.database.models import EditCorrectionModel, EditTasteRuleModel, UserModel
from backend.database.session import get_session
from backend.routers import auth_router, edit_router


def _user(email: str, user_id: str) -> UserModel:
    return UserModel(
        id=user_id,
        auth_user_id=user_id,
        email=email,
        role="creator",
        name="Tester",
        is_active=True,
        is_admin=False,
    )


def _doc(y_pct: float | None = 78.0) -> dict[str, Any]:
    return {
        "clip_id": "clip_1",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "layout_segments": [{"type": "single_face", "t0": 0.0, "t1": 4.0, "crops": []}],
        "captions": [
            {
                "t0": 1.0,
                "t1": 2.0,
                "y_pct": y_pct,
                "anim": "pop",
                "words": [
                    {"w": "hello", "t0": 1.0, "t1": 1.5},
                    {"w": "world", "t0": 1.5, "t1": 2.0},
                ],
            }
        ],
        "fx": [],
        "sfx": [],
        "meta": {},
    }


def _caption_move_event(y_pct: float = 88.0) -> dict[str, Any]:
    return {
        "kind": "caption_move",
        "scene_ref": {"kind": "caption", "index": 0},
        "before": {"y_pct": 78.0},
        "after": {"y_pct": y_pct},
        "t_on_timeline": 1.0,
    }


@pytest.fixture
def make_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Build clients that share one SQLite file but use different identities."""
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'edit-taste.db'}"

    def _make(email: str, user_id: str = "user_1") -> TestClient:
        async def override_session():
            engine = create_async_engine(database_url, poolclass=NullPool)
            async with engine.begin() as connection:
                await connection.run_sync(
                    EditCorrectionModel.__table__.create, checkfirst=True
                )
                await connection.run_sync(
                    EditTasteRuleModel.__table__.create, checkfirst=True
                )
            session = AsyncSession(engine, expire_on_commit=False)
            try:
                yield session
            finally:
                await session.close()
                await engine.dispose()

        app = FastAPI()
        app.include_router(edit_router.router)
        app.dependency_overrides[auth_router.get_current_user] = lambda: _user(email, user_id)
        app.dependency_overrides[get_session] = override_session
        return TestClient(app)

    return _make


def test_non_tester_cannot_write_or_read_the_ledger(make_client) -> None:
    client = make_client("other@example.com", "user_other")

    response = client.post(
        "/api/v1/edit/clip_1/corrections",
        json={"events": [_caption_move_event()]},
    )
    assert response.status_code == 403

    assert client.get("/api/v1/edit/clip_1/corrections").status_code == 403
    assert client.get("/api/v1/edit/taste/rules").status_code == 403


def test_document_diff_is_stored_and_scoped_to_the_owner(make_client) -> None:
    owner = make_client("deeprajsharma592@gmail.com", "user_owner")
    other = make_client("siddharthc050505@gmail.com", "user_other")

    response = owner.post(
        "/api/v1/edit/clip_1/corrections",
        json={"before": _doc(78.0), "after": _doc(88.0)},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["count"] >= 1
    assert body["kinds"].get("caption_move") == 1
    assert body["kinds"].get("caption_text", 0) == 0

    listed = owner.get("/api/v1/edit/clip_1/corrections").json()
    assert len(listed["events"]) == 1
    event = listed["events"][0]
    assert event["kind"] == "caption_move"
    assert event["actor"] == "user"
    assert event["after"]["y_pct"] == 88.0
    assert event["doc_hash_before"] and event["doc_hash_after"]

    # Another tester never sees these rows.
    assert other.get("/api/v1/edit/clip_1/corrections").json()["events"] == []


def test_events_extract_apply_and_delete_a_rule(make_client) -> None:
    client = make_client("deeprajsharma592@gmail.com", "user_owner")

    for _ in range(3):
        response = client.post(
            "/api/v1/edit/clip_1/corrections",
            json={"events": [_caption_move_event(88.0)]},
        )
        assert response.status_code == 201, response.text

    extracted = client.post(
        "/api/v1/edit/taste/rules/extract", json={"min_support": 3}
    )
    assert extracted.status_code == 200, extracted.text
    rules = extracted.json()["rules"]
    assert len(rules) == 1
    rule = rules[0]
    assert rule["predicate"] == {"type": "caption_y", "band": "bottom", "y_pct": 88.0}
    assert rule["support"] == 3

    listed = client.get("/api/v1/edit/taste/rules").json()
    assert listed["count"] == 1
    assert listed["rules"][0]["id"] == rule["id"]

    applied = client.post(
        "/api/v1/edit/taste/rules/apply", json={"document": _doc(None)}
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["rule_count"] == 1
    assert applied.json()["document"]["captions"][0]["y_pct"] == 88.0

    removed = client.delete(f"/api/v1/edit/taste/rules/{rule['id']}")
    assert removed.status_code == 200
    assert removed.json()["removed"] is True
    assert client.get("/api/v1/edit/taste/rules").json()["count"] == 0


def test_invalid_event_is_rejected_without_writing(make_client) -> None:
    client = make_client("deeprajsharma592@gmail.com", "user_owner")

    response = client.post(
        "/api/v1/edit/clip_1/corrections",
        json={"events": [{"kind": "made_up_kind"}]},
    )
    assert response.status_code == 422
    assert client.get("/api/v1/edit/clip_1/corrections").json()["events"] == []


def test_document_and_event_shapes_cannot_be_mixed(make_client) -> None:
    client = make_client("deeprajsharma592@gmail.com", "user_owner")

    response = client.post(
        "/api/v1/edit/clip_1/corrections",
        json={"before": _doc(78.0), "after": _doc(88.0), "events": [_caption_move_event()]},
    )
    assert response.status_code == 422

    partial = client.post(
        "/api/v1/edit/clip_1/corrections",
        json={"before": _doc(78.0)},
    )
    assert partial.status_code == 422


def test_implicit_signals_without_a_diff_are_accepted(make_client) -> None:
    """Export/accept/reject are signals too; they carry no before/after."""
    client = make_client("deeprajsharma592@gmail.com", "user_owner")

    response = client.post(
        "/api/v1/edit/clip_1/corrections",
        json={"events": [{"kind": "export", "t_on_timeline": 0.0}]},
    )
    assert response.status_code == 201, response.text
    assert response.json()["kinds"] == {"export": 1}
