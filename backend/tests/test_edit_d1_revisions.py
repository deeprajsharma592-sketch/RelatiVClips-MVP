"""Wave 1 (D1) tests: cut mapping, sidecar ingestion, revision persistence, and ownership."""

from __future__ import annotations

import json
from pathlib import Path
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
from backend.pipeline.cut_mapping import (
    map_source_interval_to_frames,
    map_source_ms_to_frame,
    map_words_through_cuts,
    resolve_anchor_frame,
)
from backend.pipeline.edit_render import _ingest_render_sidecar, _render_cache_path
from backend.routers import auth_router, edit_router
from backend.services.edit_sidecar import validate_sidecar_payload
from backend.services.edit_taste_store import document_hash

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests/fixtures/relativ-edit"
HASH = "a" * 64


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


def _v1_doc(y_pct: float = 65.0) -> dict[str, Any]:
    return {
        "clip_id": "clip_d1",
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
                        "track_id": 7,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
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
        "meta": {"schema_version": "1.0.0"},
    }


def _v2_doc() -> dict[str, Any]:
    doc = _v1_doc()
    doc["clip_id"] = "clip_d1_v2"
    doc["meta"]["schema_version"] = "2.0.0"
    doc["tracks"] = [
        {
            "id": "source",
            "kind": "video",
            "band": "background",
            "clips": [
                {"id": "source_clip", "t0": 0.0, "t1": 4.0, "node_ids": ["source_node"]}
            ],
        }
    ]
    doc["scene"] = [
        {
            "id": "source_node",
            "kind": "video",
            "t0": 0.0,
            "t1": 4.0,
            "src": "source.mp4",
        }
    ]
    return doc


def _valid_sidecar(doc: dict[str, Any], *, doc_hash: str | None = None) -> dict[str, Any]:
    return {
        "document_hash": doc_hash or document_hash(doc),
        "canvas": doc["size"],
        "frame_count": round(doc["duration"] * doc["fps"]),
        "overlay_boxes": {"captions[0]": [0.16, 0.60, 0.68, 0.08]},
        "face_boxes": [
            {
                "track_id": 7,
                "t0": 0.0,
                "t1": 4.0,
                "face_box": [0.35, 0.15, 0.30, 0.40],
                "mouth_box": [0.42, 0.42, 0.16, 0.05],
            }
        ],
        "matte_boundaries": [],
        "fallback_reasons": [],
    }


def test_cut_mapping_matches_wave0_vectors():
    cases = json.loads((FIXTURE_DIR / "cases.json").read_text())
    cut = cases["cut"]
    mapped = map_words_through_cuts(cut["words"], cut["keep_ms"], cut["fps"])
    for word, entry in zip(cut["words"], mapped):
        assert entry["frame"] == word["frame"]
        assert entry["source_ms"] == word["source_ms"]
        assert map_source_ms_to_frame(word["source_ms"], cut["keep_ms"], cut["fps"]) == word["frame"]
    assert resolve_anchor_frame(cut["anchor"], mapped) == cut["expected_reveal"]
    assert map_source_interval_to_frames(1000, 2000, cut["keep_ms"], cut["fps"]) is None
    assert map_source_interval_to_frames(2000, 3000, cut["keep_ms"], cut["fps"]) == (30, 60)


def test_sidecar_validation_fails_closed_and_passes_valid():
    doc = _v1_doc()
    passed, errors, _ = validate_sidecar_payload(None, document=doc)
    assert not passed and "sidecar_missing" in errors

    bad_hash = _valid_sidecar(doc, doc_hash="0" * 64)
    passed, errors, _ = validate_sidecar_payload(bad_hash, document=doc)
    assert not passed and "sidecar_hash_mismatch" in errors

    bad_canvas = _valid_sidecar(doc)
    bad_canvas["canvas"] = [1920, 1080]
    passed, errors, _ = validate_sidecar_payload(bad_canvas, document=doc)
    assert not passed and "sidecar_canvas_mismatch" in errors

    bad_frames = _valid_sidecar(doc)
    bad_frames["frame_count"] = 99
    passed, errors, _ = validate_sidecar_payload(bad_frames, document=doc)
    assert not passed and "sidecar_frame_count_mismatch" in errors

    good = _valid_sidecar(doc)
    passed, errors, report = validate_sidecar_payload(good, document=doc)
    assert passed and errors == [] and report["verdict"] == "PASS"


def test_render_cache_and_sidecar_bridge(tmp_path):
    doc = _v1_doc()
    src = tmp_path / "src.mp4"
    src.write_bytes(b"video")
    p1 = _render_cache_path(doc, src, 0.0, 4.0, engine="remotion", owner_id="owner-1")
    p2 = _render_cache_path(doc, src, 0.0, 4.0, engine="remotion", owner_id="owner-2")
    p3 = _render_cache_path(
        doc, src, 0.0, 4.0, engine="remotion", owner_id="owner-1", asset_versions={"proof": "v2"}
    )
    assert p1 != p2 and p1 != p3

    out = tmp_path / "out.mp4"
    out.write_bytes(b"0" * 2048)
    with pytest.raises(RuntimeError, match="Missing render sidecar"):
        _ingest_render_sidecar(doc, out, require_evidence=True)

    sidecar_path = out.with_suffix(".mp4.sidecar.json")
    sidecar_path.write_text(json.dumps(_valid_sidecar(doc)), encoding="utf-8")
    sidecar, report = _ingest_render_sidecar(doc, out, require_evidence=True)
    assert sidecar is not None and report is not None and report["verdict"] == "PASS"


@pytest.fixture
def make_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'edit-d1.db'}"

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
        app.dependency_overrides[auth_router.get_current_user] = lambda: _user(email, user_id)
        return TestClient(app)

    return _make


def test_project_revision_dedup_conflict_ownership_and_sidecar(make_client):
    c1 = make_client("deeprajsharma592@gmail.com", "owner-1")
    c2 = make_client("siddharthc0505c@gmail.com", "owner-2")

    v2 = _v2_doc()
    created = c1.post(
        "/api/v1/edit/projects",
        json={"clip_id": "clip_d1_v2", "title": "Wave 1", "document": v2, "operation_id": "op0"},
    )
    assert created.status_code == 201
    proj = created.json()["project"]
    rev1 = created.json()["revision"]
    assert proj["latest_revision_number"] == 1
    assert rev1["schema_version"] == "2.0.0"

    # Commit revision 2 with base_revision_id -> records correction diff
    v2_updated = _v2_doc()
    v2_updated["captions"][0]["y_pct"] = 72.0
    commit2 = c1.post(
        f"/api/v1/edit/projects/{proj['id']}/revisions",
        json={
            "document": v2_updated,
            "base_revision_id": rev1["id"],
            "operation_id": "op1",
            "actor": "user",
        },
    )
    assert commit2.status_code == 201
    body2 = commit2.json()
    assert body2["replayed"] is False
    assert body2["revision"]["revision_number"] == 2
    assert body2["correction_count"] >= 1

    # Retry with same operation_id -> deduplicated replay
    replay = c1.post(
        f"/api/v1/edit/projects/{proj['id']}/revisions",
        json={
            "document": v2_updated,
            "base_revision_id": rev1["id"],
            "operation_id": "op1",
            "actor": "user",
        },
    )
    assert replay.status_code == 201
    assert replay.json()["replayed"] is True
    assert replay.json()["revision"]["id"] == body2["revision"]["id"]

    # Stale base_revision_id -> 409 Conflict
    stale = c1.post(
        f"/api/v1/edit/projects/{proj['id']}/revisions",
        json={
            "document": v2_updated,
            "base_revision_id": rev1["id"],
            "operation_id": "op2",
        },
    )
    assert stale.status_code == 409

    # Foreign owner -> 403 Forbidden
    foreign_get = c2.get(f"/api/v1/edit/projects/{proj['id']}")
    assert foreign_get.status_code == 403
    foreign_commit = c2.post(
        f"/api/v1/edit/projects/{proj['id']}/revisions",
        json={"document": v2_updated, "base_revision_id": body2["revision"]["id"], "operation_id": "op3"},
    )
    assert foreign_commit.status_code == 403

    # Sidecar ingestion on revision 2 -> PASS persisted
    sidecar = _valid_sidecar(v2_updated, doc_hash=body2["revision"]["doc_hash"])
    sc_resp = c1.post(
        f"/api/v1/edit/projects/{proj['id']}/revisions/{body2['revision']['id']}/sidecar",
        json={"sidecar": sidecar},
    )
    assert sc_resp.status_code == 200
    assert sc_resp.json()["success"] is True
    assert sc_resp.json()["verdict"] == "PASS"
    assert sc_resp.json()["revision"]["qc_verdict"] == "PASS"
