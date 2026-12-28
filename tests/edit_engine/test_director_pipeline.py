"""Phase 12 unit tests: director_pipeline + backward-compatible edit_router endpoints."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.pipeline.asset_intelligence import AssetMetadata
from backend.pipeline.creative_director import (
    DirectorGatewayError,
    DirectorModelConfig,
    DirectorModelGateway,
)
from backend.pipeline.director_pipeline import DirectorPipelineResult, run_director_edit_for_clip
from backend.pipeline.edit_stages import EditRunResult
from backend.routers import edit_router
from composer.render import RenderResult
from composer.renderer_base import HyperFramesRenderer
from schemas.edit import validate_edit_document

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "sample_5s.mp4"


def _sample_words() -> List[Dict[str, Any]]:
    return [
        {"w": "AI", "t0": 0.0, "t1": 0.4},
        {"w": "agents", "t0": 0.4, "t1": 0.9},
        {"w": "ship", "t0": 0.9, "t1": 1.4},
        {"w": "code", "t0": 1.4, "t1": 2.0},
        {"w": "faster", "t0": 2.0, "t1": 2.6},
        {"w": "every", "t0": 2.6, "t1": 3.2},
        {"w": "week", "t0": 3.2, "t1": 4.0},
    ]


def _sample_framing() -> List[Dict[str, Any]]:
    return [
        {
            "track_id": 0,
            "is_primary": True,
            "t0": 0.0,
            "t1": 5.0,
            "x": 0.25,
            "y": 0.35,
            "w": 0.5,
            "h": 0.55,
        }
    ]


def _sample_v2_doc(clip_id: str = "clip_p12", source_path: str | None = None) -> Dict[str, Any]:
    return {
        "clip_id": clip_id,
        "fps": 30,
        "size": [1080, 1920],
        "duration": 5.0,
        "source": {
            "path": source_path or str(FIXTURE),
            "sha256": "a" * 64,
        },
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 5.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [
                            {"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
                            {"t": 5.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
                        ],
                    }
                ],
            }
        ],
        "captions": [],
        "fx": [],
        "sfx": [],
        "scene": [
            {
                "id": "main_speaker",
                "kind": "video",
                "t0": 0.0,
                "t1": 5.0,
                "src": source_path or str(FIXTURE),
                "transform": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0, "z": 0},
                "children": [],
            }
        ],
        "tracks": [
            {
                "id": "track_video_main",
                "kind": "video",
                "clips": [
                    {
                        "id": "clip_main_0",
                        "t0": 0.0,
                        "t1": 5.0,
                        "node_ids": ["main_speaker"],
                    }
                ],
            }
        ],
        "meta": {"schema_version": "2.0.0"},
    }


def _fake_gateway_returning_v2(doc: Dict[str, Any]) -> DirectorModelGateway:
    def request_fn(url, headers, body, timeout):  # noqa: ANN001
        return {
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": json.dumps(doc)}],
            "usage": {"input_tokens": 10, "output_tokens": 20},
        }

    return DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=request_fn,
    )


def _fake_gateway_failing() -> DirectorModelGateway:
    def request_fn(url, headers, body, timeout):  # noqa: ANN001
        raise DirectorGatewayError("gateway offline")

    return DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=request_fn,
    )


def test_director_pipeline_chains_all_five_stages(tmp_path, monkeypatch):
    doc = _sample_v2_doc("clip_p12", str(FIXTURE))
    gateway = _fake_gateway_returning_v2(doc)
    assets = [
        AssetMetadata(
            asset_id="broll_code",
            src=str(FIXTURE),
            tags=["code", "agents", "ship"],
            keywords=["AI", "code", "agents", "faster"],
            duration_s=2.0,
        )
    ]

    render_calls: List[Dict[str, Any]] = []

    def fake_render_and_persist(compose_result, *, out_path=None, quality="looks"):  # noqa: ANN001
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake-mp4-bytes" * 100)
        render_calls.append({"project_dir": compose_result.project_dir, "out_path": target, "quality": quality})
        return RenderResult(ok=True, mp4_path=str(target))

    monkeypatch.setattr("composer.renderer_base._RENDER_MODULE.render_and_persist", fake_render_and_persist)

    out_mp4 = tmp_path / "out.mp4"
    result = run_director_edit_for_clip(
        "clip_p12",
        source_path=FIXTURE,
        words=_sample_words(),
        framing_data=_sample_framing(),
        duration_s=5.0,
        gateway=gateway,
        assets=assets,
        renderer=HyperFramesRenderer(),
        project_dir=tmp_path / "hf_project",
        output_path=out_mp4,
    )

    assert isinstance(result, DirectorPipelineResult)
    assert result.ok, result.errors
    assert result.stages_completed == [
        "media_understanding",
        "creative_director",
        "asset_intelligence",
        "visual_feedback",
        "hyperframes_render",
    ]
    assert result.context_packet is not None
    assert result.context_packet.clip_id == "clip_p12"
    assert len(result.broll_placements) >= 1
    assert result.refinement_result is not None
    assert result.document is not None
    assert validate_edit_document(result.document) == []
    assert any(track.get("id") == "track_broll_ai" for track in result.document.get("tracks") or [])
    assert len(render_calls) == 1
    assert result.output_path == out_mp4
    assert out_mp4.is_file()


def test_director_pipeline_dry_run_skips_render(tmp_path):
    doc = _sample_v2_doc("clip_dry", str(FIXTURE))
    result = run_director_edit_for_clip(
        "clip_dry",
        source_path=FIXTURE,
        words=_sample_words(),
        duration_s=5.0,
        gateway=_fake_gateway_returning_v2(doc),
        render=False,
    )
    assert result.ok
    assert result.stages_completed == [
        "media_understanding",
        "creative_director",
        "asset_intelligence",
        "visual_feedback",
    ]
    assert result.render_result is None
    assert result.document is not None


def test_director_pipeline_handles_director_failure():
    result = run_director_edit_for_clip(
        "clip_fail",
        words=_sample_words(),
        duration_s=5.0,
        gateway=_fake_gateway_failing(),
    )
    assert not result.ok
    assert result.stages_completed == ["media_understanding"]
    assert result.errors


# --------------------------------------------------------------------------- #
# Backward-compatible clip-level endpoints in edit_router.py
# --------------------------------------------------------------------------- #


def _edit_client() -> TestClient:
    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[edit_router.get_current_user] = lambda: SimpleNamespace(
        id=1, email="test@example.com", is_admin=False
    )
    return TestClient(app)


def test_edit_router_clip_get_and_render(tmp_path, monkeypatch):
    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()

    monkeypatch.setenv("EDIT_BETA_EMAILS", "test@example.com")
    client = _edit_client()

    # 404 when no run exists for clip_id
    missing = client.get("/api/v1/edit/clip_missing")
    assert missing.status_code == 404

    # Seed a completed run in _RUNS
    doc = _sample_v2_doc("clip_compat", str(FIXTURE))
    req = edit_router.AnalyzeRequest(
        clip_id="clip_compat",
        source_path=str(FIXTURE),
        start=0.0,
        end=5.0,
    )
    run_state = edit_router.RunState(
        run_id="edit_testrun123",
        request=req,
        source_path=str(FIXTURE),
        status="done",
        result=EditRunResult(
            ok=True,
            run_id="edit_testrun123",
            clip_id="clip_compat",
            document=doc,
        ),
    )
    with edit_router._RUNS_LOCK:
        edit_router._RUNS[run_state.run_id] = run_state

    # GET /api/v1/edit/{clip_id} matches edit-api.ts expectations
    fetched = client.get("/api/v1/edit/clip_compat")
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["clip_id"] == "clip_compat"
    assert body["run_id"] == "edit_testrun123"
    assert body["edit"]["clip_id"] == "clip_compat"
    assert isinstance(body["stages"], list) and body["stages"]

    # POST /api/v1/edit/{clip_id}/render enqueues a render job
    class FakeJob:
        job_id = "job_clip_compat_1"
        status = "queued"

        def as_dict(self):
            return {
                "job_id": self.job_id,
                "clip_id": "clip_compat",
                "status": self.status,
            }

    submitted: List[Dict[str, Any]] = []

    class FakeQueue:
        def submit_edit_render(self, document, factory, **kwargs):  # noqa: ANN001
            submitted.append({"document": document, "kwargs": kwargs})
            return FakeJob()

    monkeypatch.setattr(edit_router, "final_render_queue", lambda: FakeQueue())

    rendered = client.post(
        "/api/v1/edit/clip_compat/render",
        json={
            "edit": doc,
            "idempotency_key": "clip_compat:abc123",
            "schema_version": "2.0.0",
        },
    )
    assert rendered.status_code == 202
    r_body = rendered.json()
    assert r_body["job_id"] == "job_clip_compat_1"
    assert r_body["queued"] is True
    assert r_body["download_url"] == "/api/v1/edit/renders/job_clip_compat_1"
    assert len(submitted) == 1
    assert submitted[0]["kwargs"]["approved"] is True
    assert submitted[0]["kwargs"]["render_params"] == {"idempotency_key": "clip_compat:abc123"}

    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()


def test_director_pipeline_zero_refinement_skips_visual_feedback():
    doc = _sample_v2_doc("clip_no_refine", str(FIXTURE))
    result = run_director_edit_for_clip(
        "clip_no_refine",
        source_path=FIXTURE,
        words=_sample_words(),
        duration_s=5.0,
        gateway=_fake_gateway_returning_v2(doc),
        render=False,
        max_refinement_iterations=0,
    )
    assert result.ok, result.errors
    assert result.refinement_result is None
    assert result.stages_completed == [
        "media_understanding",
        "creative_director",
        "asset_intelligence",
    ]
