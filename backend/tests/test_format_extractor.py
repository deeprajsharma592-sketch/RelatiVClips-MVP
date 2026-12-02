"""Pure-CV format analyser + format-router helper tests (T0).

These tests never call a model, never touch the network and never render.
Video fixtures are the local spike clips; when they are absent the video tests
skip so the edit-engine suite stays runnable on a clean checkout.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from backend.pipeline import format_extractor as fx
from schemas.format_blueprint import FormatBlueprint, GradeTokens, PacingMetrics, StyleOverride

ROOT = Path(__file__).resolve().parents[2]
CLIP_5S = ROOT / "temp" / "spike_talk_5s.mp4"
CLIP_60S = ROOT / "temp" / "yt_1GD5Od42DFI" / "clip_60s.mp4"

_HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
video = pytest.mark.skipif(not _HAS_FFMPEG, reason="ffmpeg/ffprobe not on PATH")
needs_5s = pytest.mark.skipif(not CLIP_5S.is_file(), reason="local 5s spike clip missing")
needs_60s = pytest.mark.skipif(not CLIP_60S.is_file(), reason="local 60s spike clip missing")


def _grade(sat: float = 0.30) -> GradeTokens:
    return GradeTokens(
        sat=sat,
        contrast=0.21,
        black=4.0,
        white=92.0,
        mean_l=48.0,
        mean_b=6.0,
        look="natural (close to the original colours)",
        tone="neutral",
    )


def _pacing(**overrides) -> PacingMetrics:
    values = dict(
        cuts_per_min=9.0,
        median_shot_s=2.4,
        shot_count=8,
        transition_mix={"cut": 6, "jump": 1, "fade": 1, "dissolve": 0},
        motion_events_per_s=0.4,
        cont_layer_share=0.05,
    )
    values.update(overrides)
    return PacingMetrics(**values)


def _blueprint(**overrides) -> FormatBlueprint:
    values = dict(
        duration_s=42.0,
        width=1080,
        height=1920,
        fps=30.0,
        pacing=_pacing(),
        grade=_grade(),
        recommended_style="p2",
        match_reason="steady cadence matches a clean captioned edit",
        style_overrides=StyleOverride(
            style="p2",
            zoom_every_sec=None,
            punch_scale=1.04,
            caption_anim="swipe_up",
            grade=_grade(),
        ),
    )
    values.update(overrides)
    return FormatBlueprint(**values)


# --------------------------------------------------------------------------- #
# extraction
# --------------------------------------------------------------------------- #


@video
@needs_5s
def test_short_clip_returns_valid_blueprint():
    blueprint = fx.extract_format_blueprint(CLIP_5S)

    assert isinstance(blueprint, FormatBlueprint)
    assert blueprint.version == "1.0.0"
    assert 4.5 <= blueprint.duration_s <= 5.1
    assert blueprint.width > 0 and blueprint.height > 0
    assert blueprint.fps > 0
    assert blueprint.recommended_style in {"p1", "p2", "p3"}
    assert blueprint.style_overrides.style == blueprint.recommended_style
    assert blueprint.match_reason
    assert blueprint.grade.look
    assert blueprint.pacing.shot_count >= 1
    assert sum(blueprint.pacing.transition_mix.values()) == blueprint.pacing.shot_count - 1


@video
@needs_5s
def test_short_clip_is_a_high_saturation_p1():
    blueprint = fx.extract_format_blueprint(CLIP_5S)
    assert blueprint.grade.sat >= 0.45
    assert blueprint.recommended_style == "p1"
    assert blueprint.style_overrides.caption_anim == "pop"
    assert blueprint.style_overrides.zoom_every_sec


@video
@needs_5s
def test_extraction_is_deterministic():
    first = fx.extract_format_blueprint(CLIP_5S)
    second = fx.extract_format_blueprint(CLIP_5S)
    assert first.model_dump(mode="json") == second.model_dump(mode="json")


@video
@needs_5s
def test_grade_and_pacing_measurements_are_bounded():
    blueprint = fx.extract_format_blueprint(CLIP_5S)
    grade = blueprint.grade
    assert 0.0 <= grade.sat <= 1.0
    assert 0.0 <= grade.contrast <= 1.0
    assert 0.0 <= grade.black <= 100.0
    assert 0.0 <= grade.white <= 100.0
    assert 0.0 <= grade.mean_l <= 100.0
    assert grade.tone in {"warm", "cool", "neutral"}
    assert 0.0 < grade.css_brightness <= 1.45
    assert 0.0 < grade.css_contrast <= 1.6
    assert 0.0 < grade.css_saturate <= 1.9
    assert 0.0 <= blueprint.pacing.cont_layer_share <= 1.0
    assert blueprint.pacing.motion_events_per_s >= 0.0


@video
@needs_60s
def test_60s_clip_stays_under_eight_seconds():
    started = time.perf_counter()
    blueprint = fx.extract_format_blueprint(CLIP_60S)
    elapsed = time.perf_counter() - started
    assert elapsed < 8.0, f"60s analysis took {elapsed:.2f}s"
    assert blueprint.duration_s <= fx.MAX_SCAN_S
    assert blueprint.recommended_style in {"p1", "p2", "p3"}


@video
@needs_60s
def test_scan_window_is_hard_capped():
    blueprint = fx.extract_format_blueprint(CLIP_60S, max_scan_s=5.0)
    assert blueprint.duration_s <= 5.01
    assert blueprint.pacing.cuts_per_min >= 0.0


@video
def test_probe_rejects_a_non_video_file(tmp_path: Path):
    fake = tmp_path / "not_a_video.mp4"
    fake.write_bytes(b"this is not an mp4")
    with pytest.raises(fx.MediaError):
        fx.probe_video(fake)


# --------------------------------------------------------------------------- #
# deterministic style mapping
# --------------------------------------------------------------------------- #


def test_rapid_cuts_map_to_p1():
    style, reason = fx._recommend_style(_pacing(cuts_per_min=24.0), _grade(sat=0.3))
    assert style == "p1"
    assert "rapid cuts" in reason


def test_high_saturation_maps_to_p1():
    style, _ = fx._recommend_style(_pacing(cuts_per_min=5.0), _grade(sat=0.55))
    assert style == "p1"


def test_steady_talking_head_maps_to_p2():
    style, reason = fx._recommend_style(
        _pacing(cuts_per_min=9.0, cont_layer_share=0.0, motion_events_per_s=0.8),
        _grade(sat=0.30),
    )
    assert style == "p2"
    assert "steady cadence" in reason


def test_continuous_motion_maps_to_p3():
    style, reason = fx._recommend_style(
        _pacing(cuts_per_min=8.0, cont_layer_share=0.55), _grade(sat=0.3)
    )
    assert style == "p3"
    assert "continuous motion" in reason


def test_low_desaturated_cutting_maps_to_p3():
    style, _ = fx._recommend_style(_pacing(cuts_per_min=6.0), _grade(sat=0.12))
    assert style == "p3"


def test_structured_gradual_transitions_map_to_p3():
    style, _ = fx._recommend_style(
        _pacing(
            cuts_per_min=14.0,
            transition_mix={"cut": 10, "jump": 1, "fade": 2, "dissolve": 1},
        ),
        _grade(sat=0.30),
    )
    assert style == "p3"


# --------------------------------------------------------------------------- #
# apply-document helper (no run store, no render queue)
# --------------------------------------------------------------------------- #


def test_apply_blueprint_writes_style_captions_and_nested_meta_overrides():
    from backend.routers.format_router import apply_blueprint_to_document

    document = {
        "clip_id": "clip_01",
        "style": "hormozi",
        "captions": [
            {"t0": 0.0, "t1": 1.0, "words": [{"w": "hi", "t0": 0.0, "t1": 0.5}], "anim": "pop", "style": "hormozi"},
            {"t0": 1.0, "t1": 2.0, "words": [{"w": "there", "t0": 1.0, "t1": 1.5}], "anim": "pop"},
        ],
        "meta": {"schema_version": "1.0.0"},
    }
    blueprint = _blueprint(
        recommended_style="p3",
        style_overrides=StyleOverride(
            style="p3",
            zoom_every_sec=[2.0, 5.0, 8.0],
            punch_scale=1.06,
            caption_anim="blur_scale",
            grade=_grade(sat=0.12),
        ),
    )

    returned = apply_blueprint_to_document(document, blueprint)

    assert returned is document
    assert document["style"] == "p3"
    assert [caption["style"] for caption in document["captions"]] == ["p3", "p3"]
    assert document["meta"]["style_reason"] == blueprint.match_reason

    overrides = document["meta"]["style_overrides"]
    assert set(overrides) == {"grade", "zoom", "cadence"}
    assert overrides["grade"] == {
        "brightness": blueprint.grade.css_brightness,
        "contrast": blueprint.grade.css_contrast,
        "saturate": blueprint.grade.css_saturate,
    }
    assert overrides["zoom"]["every_sec"] == [3.0, 3.0]
    assert overrides["zoom"]["punch_scale"] == 1.06
    assert overrides["zoom"]["dur"] == 0.2
    assert overrides["cadence"]["punch_every_sec"] == [3.0, 3.0]


def test_style_overrides_payload_matches_composer_defaults():
    from backend.routers.format_router import style_overrides_payload

    payload = style_overrides_payload(_blueprint())
    assert payload["zoom"]["every_sec"][0] <= payload["zoom"]["every_sec"][1]
    assert payload["cadence"]["punch_every_sec"] == payload["zoom"]["every_sec"]
    assert payload["grade"]["brightness"] > 0
    assert payload["zoom"]["punch_scale"] == 1.04


# --------------------------------------------------------------------------- #
# API smoke: multipart upload -> sync blueprint -> polling endpoint
# --------------------------------------------------------------------------- #


@video
@needs_5s
def test_analyze_json_source_path_returns_blueprint():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers import format_router

    app = FastAPI()
    app.include_router(format_router.router)
    client = TestClient(app)

    response = client.post(
        "/api/v1/format/analyze",
        json={"source_path": str(CLIP_5S), "sync": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "complete"
    assert body["blueprint"]["recommended_style"] in {"p1", "p2", "p3"}


@video
@needs_5s
def test_analyze_upload_endpoint_returns_blueprint_and_polls():
    pytest.importorskip("multipart", reason="python-multipart is a deployment dependency")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers import format_router

    app = FastAPI()
    app.include_router(format_router.router)
    client = TestClient(app)

    with CLIP_5S.open("rb") as handle:
        response = client.post(
            "/api/v1/format/analyze",
            files={"file": ("reference.mp4", handle, "video/mp4")},
            data={"sync": "true"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "complete"
    assert body["blueprint"]["recommended_style"] in {"p1", "p2", "p3"}

    polled = client.get(f"/api/v1/format/tasks/{body['task_id']}")
    assert polled.status_code == 200
    assert polled.json()["status"] == "complete"
    assert polled.json()["blueprint"] == body["blueprint"]


@video
def test_analyze_rejects_bad_upload_type():
    pytest.importorskip("multipart", reason="python-multipart is a deployment dependency")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers import format_router

    app = FastAPI()
    app.include_router(format_router.router)
    client = TestClient(app)

    response = client.post(
        "/api/v1/format/analyze",
        files={"file": ("reference.txt", b"not a video", "text/plain")},
        data={"sync": "true"},
    )
    assert response.status_code == 400


def test_unknown_format_task_is_404():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers import format_router

    app = FastAPI()
    app.include_router(format_router.router)
    client = TestClient(app)
    assert client.get("/api/v1/format/tasks/fmt_missing").status_code == 404


def test_router_paths_are_mounted_with_the_frozen_names():
    from fastapi import FastAPI

    from backend.routers import format_router

    app = FastAPI()
    app.include_router(format_router.router)
    app.include_router(format_router.edit_alias_router)
    paths = set(app.openapi()["paths"])
    assert "/api/v1/format/analyze" in paths
    assert "/api/v1/format/tasks/{task_id}" in paths
    assert "/api/v1/format/runs/{run_id}/apply" in paths
    assert "/api/v1/edit/runs/{run_id}/next-step/copy-format" in paths


def test_save_upload_writes_inside_temp_and_rejects_bad_suffix(tmp_path, monkeypatch):
    import asyncio
    import io

    from fastapi import HTTPException
    from starlette.datastructures import Headers, UploadFile

    from backend.routers import format_router

    monkeypatch.setattr(format_router, "TEMP_DIR", tmp_path)
    upload = UploadFile(
        file=io.BytesIO(b"fake mp4 bytes"),
        filename="reference.mp4",
        headers=Headers({"content-type": "video/mp4"}),
    )
    saved = asyncio.run(format_router._save_upload(upload, "fmt_unit"))
    assert saved.parent == tmp_path / "format_uploads"
    assert saved.read_bytes() == b"fake mp4 bytes"
    saved.unlink()

    bad = UploadFile(
        file=io.BytesIO(b"nope"),
        filename="reference.txt",
        headers=Headers({"content-type": "text/plain"}),
    )
    with pytest.raises(HTTPException) as error:
        asyncio.run(format_router._save_upload(bad, "fmt_bad"))
    assert error.value.status_code == 400


def test_apply_format_accepts_task_id_alias_returns_doc_and_preserves_p3_zoom(monkeypatch):
    import sys
    import threading
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers import format_router
    from composer.style import load_style

    p3_bp = _blueprint(
        recommended_style="p3",
        style_overrides=StyleOverride(
            style="p3",
            zoom_every_sec=[4.0],
            punch_scale=1.0,
            caption_anim="swipe_up",
            grade=_grade(sat=0.12),
        ),
    )
    task = format_router._new_task("unit")
    format_router._update_task(
        task["task_id"],
        status="complete",
        progress=100,
        blueprint=p3_bp.model_dump(mode="json"),
    )

    fake_doc = {
        "clip_id": "c_int",
        "style": "p1",
        "captions": [{"t0": 0.0, "t1": 1.0, "words": [{"w": "HELLO", "t0": 0.0, "t1": 0.5}], "emphasis": [], "anim": "pop", "style": "p1"}],
        "meta": {"schema_version": "1.0.0"},
    }
    fake_run = SimpleNamespace(
        run_id="edit_int",
        lock=threading.Lock(),
        error="",
        result=SimpleNamespace(ok=True, document=fake_doc),
    )
    fake_edit_router = SimpleNamespace(_get_run=lambda rid: fake_run)
    monkeypatch.setitem(sys.modules, "backend.routers.edit_router", fake_edit_router)

    app = FastAPI()
    app.include_router(format_router.router)
    client = TestClient(app)
    res = client.post("/api/v1/format/runs/edit_int/apply", json={"task_id": task["task_id"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["style"] == "p3"
    assert body["blueprint"]["recommended_style"] == "p3"
    assert body["document"]["style"] == "p3"
    assert body["render_queued"] is False
    merged_style = load_style("p3", body["style_overrides"])
    assert merged_style["zoom"]["enabled"] is False


def test_grade_tokens_keep_dark_clips_balanced():
    grade = fx._grade_tokens(
        {
            "sat": 0.22,
            "contrast": 0.25,
            "black": 0.05,
            "white": 0.8,
            "mean_l": 21.913,
            "mean_b": 0.0,
            "shadow_b": 0.0,
            "highlight_b": 0.0,
        }
    )
    assert 0.88 <= grade.css_brightness <= 1.15
    assert 0.88 <= grade.css_contrast <= 1.25
    assert 0.80 <= grade.css_saturate <= 1.32

