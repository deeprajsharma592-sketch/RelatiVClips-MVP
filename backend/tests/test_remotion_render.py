"""Remotion render engine: policy, b-roll brief contract, props wiring, edit API.

Renders are faked: no Node, no Chromium and no paid work runs in this suite.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.database.models import UserModel
from backend.pipeline import edit_render, library_media, render_policy
from backend.pipeline.edit_stages import apply_brief_cutaways, brief_cutaways
from backend.routers import auth_router, edit_router
from backend.services.edit_access import sanitize_brief

ASSET_TOKEN = "a" * 32 + ".video"
ASSET_ID = ASSET_TOKEN


@pytest.fixture(autouse=True)
def _clean_engine_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "EDIT_RENDER_ENGINE",
        "REMOTION_ENABLED",
        "REMOTION_RENDERER_DIR",
        "REMOTION_NODE_PATH",
        "REMOTION_BUNDLE_DIR",
        "REMOTION_BROWSER_PATH",
        "EDIT_RENDER_CACHE",
    ):
        monkeypatch.delenv(name, raising=False)


def _user(user_id: str = "user_1", email: str = "deeprajsharma592@gmail.com") -> UserModel:
    return UserModel(
        id=user_id,
        auth_user_id=user_id,
        email=email,
        role="creator",
        name="Tester",
        is_active=True,
        is_admin=False,
    )


# --------------------------------------------------------------------------- #
# 1. render_policy
# --------------------------------------------------------------------------- #


def test_edit_render_engine_defaults_and_explicit_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    assert render_policy.edit_render_engine() == "hyperframes"

    monkeypatch.setenv("HYPERFRAMES_ENABLED", "0")
    assert render_policy.edit_render_engine() == "ffmpeg"

    for engine in ("remotion", "hyperframes", "ffmpeg"):
        monkeypatch.setenv("EDIT_RENDER_ENGINE", engine.upper())
        assert render_policy.edit_render_engine() == engine

    # Unknown values never select an engine by accident.
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "magic")
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    assert render_policy.edit_render_engine() == "hyperframes"


def test_remotion_enabled_requires_brief_or_explicit_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    assert render_policy.remotion_enabled() is False
    assert render_policy.remotion_enabled(has_brief=True) is True

    # Production never opts in implicitly.
    monkeypatch.setenv("APP_ENV", "production")
    assert render_policy.remotion_enabled(has_brief=True) is False
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "remotion")
    assert render_policy.remotion_enabled(has_brief=True) is True
    assert render_policy.remotion_enabled() is True

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "hyperframes")
    assert render_policy.remotion_enabled(has_brief=True) is False
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "ffmpeg")
    assert render_policy.remotion_enabled(has_brief=True) is False


def test_hyperframes_launch_policy_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    assert render_policy.hyperframes_enabled() is False

    monkeypatch.setenv("APP_ENV", "development")
    assert render_policy.hyperframes_enabled() is True
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "0")
    assert render_policy.hyperframes_enabled() is False


def test_clip_edited_counts_both_motion_engines() -> None:
    assert render_policy.clip_edited({"hyperframes_rendered": True}) is True
    assert render_policy.clip_edited({"remotion_rendered": True}) is True
    assert render_policy.clip_edited({"hyperframes_rendered": False}) is False
    assert render_policy.clip_edited({"remotion_rendered": False}) is False
    assert render_policy.clip_edited({}) is False
    assert render_policy.clip_edited(None) is False


# --------------------------------------------------------------------------- #
# 2. Brief contract and owner-checked b-roll resolution
# --------------------------------------------------------------------------- #


def test_sanitize_brief_keeps_only_valid_broll_entries() -> None:
    cleaned = sanitize_brief(
        {
            "prompt": "Punchy hook",
            "broll": [
                {
                    "asset_id": ASSET_ID,
                    "label": "  Product   shot ",
                    "mode": "pip",
                    "t0": 1.25,
                    "t1": 3.5,
                },
                {"asset_id": ASSET_ID, "mode": "explode", "t1": -1},
                {"asset_id": "../../etc/passwd", "label": "nope"},
                {"asset_id": ASSET_ID, "t0": 4, "t1": 2},
                "not-a-dict",
            ],
        }
    )
    assert cleaned["prompt"] == "Punchy hook"
    assert cleaned["broll"] == [
        {
            "asset_id": ASSET_ID,
            "mode": "pip",
            "label": "Product shot",
            "t0": 1.25,
            "t1": 3.5,
        },
        {"asset_id": ASSET_ID, "mode": "fullscreen"},
        {"asset_id": ASSET_ID, "mode": "fullscreen", "t0": 4.0},
    ]

    # A b-roll-only brief is still meaningful; client paths/URLs never survive.
    only_broll = sanitize_brief(
        {"broll": [{"asset_id": ASSET_ID, "src": "/tmp/evil.mp4", "url": "http://x"}]}
    )
    assert only_broll == {"broll": [{"asset_id": ASSET_ID, "mode": "fullscreen"}]}
    assert sanitize_brief({"prompt": "  ", "tier": "go"}) == {}


def test_resolve_brief_assets_is_owner_checked(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)
    owner = "owner-1"
    staged = tmp_path / library_media._name(owner, ASSET_TOKEN)
    staged.write_bytes(b"staged")

    brief, paths = library_media.resolve_brief_assets(
        owner, {"prompt": "Use b-roll", "broll": [{"asset_id": ASSET_ID, "mode": "pip"}]}
    )
    assert brief["broll"][0]["asset_id"] == ASSET_ID
    assert paths == {ASSET_ID: str(staged)}

    # A different user cannot resolve the token, so the cutaway is dropped.
    other_brief, other_paths = library_media.resolve_brief_assets(
        "someone-else", {"prompt": "Use b-roll", "broll": [{"asset_id": ASSET_ID}]}
    )
    assert other_paths == {}
    assert "broll" not in other_brief
    assert library_media.asset_path(owner, ASSET_TOKEN) == staged
    assert library_media.asset_path(owner, "../../etc/passwd") is None


def test_brief_cutaways_contract_and_meta_placement() -> None:
    brief = {
        "broll": [
            {"asset_id": ASSET_ID, "label": "Reaction", "mode": "pip", "t0": 1.0, "t1": 2.5},
            {"asset_id": ASSET_TOKEN, "t0": 9.0, "t1": 4.0},
        ]
    }
    cutaways = brief_cutaways(brief, 8.0)
    assert cutaways == [
        {
            "id": ASSET_ID,
            "src": ASSET_ID,
            "label": "Reaction",
            "mode": "pip",
            "t0": 1.0,
            "t1": 2.5,
            "muted": True,
        }
    ]

    document = {"clip_id": "clip_1", "duration": 8.0, "meta": {"style_overrides": {"style": "p1"}}}
    updated = apply_brief_cutaways(document, {"brief": brief}, 8.0)
    overrides = updated["meta"]["style_overrides"]
    assert overrides["style"] == "p1"
    assert overrides["broll_cutaways"] == cutaways
    assert "broll" not in updated and "broll_cutaways" not in updated

    untouched = apply_brief_cutaways(document, None, 8.0)
    assert "broll_cutaways" not in untouched["meta"]["style_overrides"]


# --------------------------------------------------------------------------- #
# 3. _render_with_remotion props/command wiring
# --------------------------------------------------------------------------- #


def _fake_renderer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict]:
    renderer_dir = tmp_path / "remotion-renderer"
    (renderer_dir / "scripts").mkdir(parents=True)
    (renderer_dir / "scripts" / "render.mjs").write_text("// fake\n")
    (renderer_dir / ".bundle").mkdir()
    (renderer_dir / ".bundle" / "index.html").write_text("<html>")
    node = tmp_path / "node"
    node.write_text("#!/bin/sh\n")
    node.chmod(0o755)
    monkeypatch.setenv("REMOTION_RENDERER_DIR", str(renderer_dir))
    monkeypatch.setenv("REMOTION_NODE_PATH", str(node))

    seen: dict = {}

    def fake_run(command, **kwargs):
        if "--props" not in command:
            # ffprobe duration probe
            return SimpleNamespace(returncode=0, stdout="0\n", stderr="")
        seen["command"] = list(command)
        seen["cwd"] = kwargs.get("cwd")
        props_path = Path(command[command.index("--props") + 1])
        out_path = Path(command[command.index("--out") + 1])
        seen["props"] = json.loads(props_path.read_text())
        out_path.write_bytes(b"x" * 4096)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(edit_render.subprocess, "run", fake_run)
    return renderer_dir, seen


def _document(tmp_path: Path, source: Path) -> dict:
    return {
        "clip_id": "clip_remotion",
        "duration": 5.0,
        "source": {"path": str(source), "sha256": "0" * 64},
        "layout_segments": [{"t0": 0.0, "t1": 5.0, "type": "blur_fit", "crops": []}],
        "sfx": [{"t": 0.5, "id": "whoosh_soft", "lufs": -16}],
        "matte_ranges": [
            {
                "t0": 0.0,
                "t1": 2.0,
                "enabled": True,
                "cutout_path": str(tmp_path / "cutout.webm"),
                "content_hash": "b" * 64,
            }
        ],
        "meta": {
            "style_overrides": {
                "broll_cutaways": [
                    {
                        "id": ASSET_ID,
                        "src": ASSET_ID,
                        "label": "Cutaway",
                        "mode": "fullscreen",
                        "t0": 1.0,
                        "t1": 2.5,
                        "muted": True,
                    },
                    {"id": "c" * 32 + ".video", "src": "c" * 32 + ".video", "t0": 3, "t1": 4},
                ]
            }
        },
    }


def test_render_with_remotion_writes_props_and_runs_node(tmp_path, monkeypatch) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    cutout = tmp_path / "cutout.webm"
    cutout.write_bytes(b"matte")
    broll = tmp_path / "broll.mp4"
    broll.write_bytes(b"broll")
    _, seen = _fake_renderer(tmp_path, monkeypatch)

    document = _document(tmp_path, source)
    output = tmp_path / "out.mp4"
    result = edit_render._render_with_remotion(
        document,
        source_path=source,
        start=0.0,
        end=5.0,
        output=output,
        run_id="test",
        asset_paths={ASSET_ID: str(broll)},
    )

    assert result == output and output.is_file()
    assert seen["cwd"].endswith("remotion-renderer")
    command = seen["command"]
    assert command[0].endswith("node")
    assert command[1].endswith("render.mjs")
    assert command[command.index("--out") + 1] == str(output.resolve())

    props = seen["props"]
    assert props["sourceSrc"] == str(source)
    assert props["doc"]["duration"] == 5.0
    assert props["doc"]["source"]["path"] == str(source)
    # Resolved sfx id and matte cutout are local files, not client paths.
    assert props["sfxUrls"]["whoosh_soft"].endswith("whoosh_soft.wav")
    assert props["matteUrls"][str(cutout)] == str(cutout)
    # Only cutaways with an owner-resolved asset survive; the src stays an id.
    assert props["brollUrls"] == {ASSET_ID: str(broll)}
    assert props["doc"]["meta"]["style_overrides"]["broll_cutaways"] == [
        {
            "id": ASSET_ID,
            "src": ASSET_ID,
            "label": "Cutaway",
            "mode": "fullscreen",
            "t0": 1.0,
            "t1": 2.5,
            "muted": True,
        }
    ]


def test_render_with_remotion_fails_closed_without_renderer(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("REMOTION_RENDERER_DIR", str(tmp_path / "missing"))
    with pytest.raises(RuntimeError, match="remotion_renderer_missing"):
        edit_render._render_with_remotion(
            {"clip_id": "c", "duration": 1.0, "source": {"path": str(tmp_path / "s.mp4")}},
            source_path=tmp_path / "s.mp4",
            start=0.0,
            end=1.0,
            output=tmp_path / "out.mp4",
            run_id="test",
        )


def test_render_final_mp4_routes_to_remotion_and_records_engine(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "remotion")
    monkeypatch.setenv("EDIT_RENDER_CACHE", "0")
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "final.mp4"
    calls: list[dict] = []

    def fake_remotion(document, **kwargs):
        calls.append(kwargs)
        kwargs["output"].write_bytes(b"y" * 4096)
        return kwargs["output"]

    def fail_hyperframes(*args, **kwargs):
        raise AssertionError("HyperFrames must not run when the engine is remotion")

    monkeypatch.setattr(edit_render, "_render_with_remotion", fake_remotion)
    monkeypatch.setattr(edit_render, "_render_with_edit_document", fail_hyperframes)

    telemetry = edit_render.render_final_mp4_with_result(
        {"clip_id": "c", "duration": 5.0, "source": {"path": str(source)}},
        source_path=str(source),
        start=0.0,
        end=5.0,
        output_path=output,
        run_id="route",
        has_brief=True,
        asset_paths={ASSET_ID: "/tmp/never-trusted.mp4"},
    )
    assert telemetry.render_path == "remotion"
    assert telemetry.output_path == output
    assert calls and calls[0]["asset_paths"] == {ASSET_ID: "/tmp/never-trusted.mp4"}


def test_renderer_routes_briefed_clip_to_remotion(tmp_path, monkeypatch) -> None:
    from backend.pipeline import renderer

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "remotion")
    frame = tmp_path / "framed.mp4"
    frame.write_bytes(b"x" * 50000)
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(renderer, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(renderer, "CTA_OUTRO_ENABLED", False)
    monkeypatch.setattr(renderer, "_is_audio_only", lambda _: False)
    monkeypatch.setattr(renderer, "_hyperframes_cli_problem", lambda: None)
    monkeypatch.setattr(renderer, "generate_viral_ass_subtitles", lambda *a: None)
    import backend.captioning.sync as sync

    monkeypatch.setattr(sync, "sync_clip_captions_to_audio", lambda *a, **kw: "original")
    seen: list[dict] = []

    def fake_document(clip, clip_id, duration, source):
        clip["edit_document"] = {"clip_id": clip_id, "duration": duration}

    def fake_remotion(clip, clip_id, duration, framed, output, project):
        seen.append({"framed": str(framed), "assets": clip.get("creative_options", {}).get("broll_assets")})
        Path(output).write_bytes(b"y" * 50000)
        clip["remotion_rendered"] = True
        clip["render_path"] = "remotion"

    def fail_hyperframes(*args, **kwargs):
        raise AssertionError("HyperFrames must not run for a Remotion route")

    monkeypatch.setattr(renderer, "_maybe_build_curated_edit_document", fake_document)
    monkeypatch.setattr(renderer, "_render_framed_remotion", fake_remotion)
    monkeypatch.setattr(renderer, "_render_framed_hyperframes", fail_hyperframes)

    clip = {
        "start": 0,
        "end": 5,
        "framed_video_path": str(frame),
        "creative_options": {
            "brief": {"prompt": "Punchy"},
            "broll_assets": {ASSET_ID: str(tmp_path / "broll.mp4")},
        },
    }
    result = renderer.render_clip(str(frame), clip, 1, "local", "test")
    assert result["remotion_rendered"] is True
    assert result["render_path"] == "remotion"
    assert result["render_engine"] == "remotion"
    assert seen and seen[0]["framed"] == str(frame)
    assert seen[0]["assets"] == {ASSET_ID: str(tmp_path / "broll.mp4")}


# --------------------------------------------------------------------------- #
# 4. Edit API contracts: document source, b-roll preview, render download
# --------------------------------------------------------------------------- #


def _edit_app(user: UserModel) -> TestClient:
    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[auth_router.get_current_user] = lambda: user
    return TestClient(app)


@pytest.fixture
def _reset_router_state():
    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()
    with edit_router._JOB_OWNERS_LOCK:
        edit_router._JOB_OWNERS.clear()
    yield
    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()
    with edit_router._JOB_OWNERS_LOCK:
        edit_router._JOB_OWNERS.clear()


def _seed_run(source: Path, user: UserModel, brief: dict | None = None) -> None:
    request = edit_router.AnalyzeRequest(
        clip_id="clip_owned", source_path=str(source), start=0.0, end=4.0
    )
    run = edit_router.RunState(
        run_id="edit_owned_1",
        request=request,
        source_path=str(source),
        user_id=str(user.id),
        status="done",
        brief=brief,
    )
    run.result = SimpleNamespace(
        ok=True,
        document={"clip_id": "clip_owned", "duration": 4.0},
        errors=[],
    )
    with edit_router._RUNS_LOCK:
        edit_router._RUNS[run.run_id] = run


def test_clip_document_exposes_clean_source_and_owner_only(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clean-source")
    owner = _user("owner-1")
    _seed_run(source, owner)

    owner_client = _edit_app(owner)
    doc = owner_client.get("/api/v1/edit/clip_owned")
    assert doc.status_code == 200
    body = doc.json()
    assert body["source_url"] == "/api/v1/edit/clip_owned/source"
    assert body["source_available"] is True

    media = owner_client.get(body["source_url"])
    assert media.status_code == 200
    assert media.content == b"clean-source"

    other = _user("other-2", email="siddharthc050505@gmail.com")
    other_client = _edit_app(other)
    assert other_client.get("/api/v1/edit/clip_owned").status_code == 404
    assert other_client.get("/api/v1/edit/clip_owned/source").status_code == 404


def test_broll_preview_is_owner_checked(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)
    owner = _user("owner-1")
    staged = tmp_path / library_media._name(owner.id, ASSET_TOKEN)
    staged.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"0" * 64)

    owner_client = _edit_app(owner)
    preview = owner_client.get(f"/api/v1/edit/broll/{ASSET_TOKEN}")
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("video/")
    assert preview.content.startswith(b"\x00\x00\x00\x18ftyp")

    stranger = _edit_app(_user("other-2", email="siddharthc050505@gmail.com"))
    assert stranger.get(f"/api/v1/edit/broll/{ASSET_TOKEN}").status_code == 404
    assert owner_client.get("/api/v1/edit/broll/not-a-token").status_code == 404


def test_render_status_is_json_and_download_is_owner_checked_mp4(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    rendered = tmp_path / "render.mp4"
    rendered.write_bytes(b"mp4-bytes")
    job = SimpleNamespace(
        job_id="job_1",
        task_id="edit_owned_1",
        clip_id="clip_owned",
        status="done",
        output_path=str(rendered),
        as_dict=lambda: {
            "job_id": "job_1",
            "status": "done",
            "clip_id": "clip_owned",
            "output_path": str(rendered),
        },
    )

    class Queue:
        def submit_edit_render(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return job

        def get(self, job_id):
            return job if job_id == "job_1" else None

    monkeypatch.setattr(edit_router, "final_render_queue", lambda: Queue())
    owner = _user("owner-1")
    _seed_run(tmp_path / "clip.mp4", owner)
    (tmp_path / "clip.mp4").write_bytes(b"source")
    with edit_router._JOB_OWNERS_LOCK:
        edit_router._JOB_OWNERS["job_1"] = owner.id

    owner_client = _edit_app(owner)
    status = owner_client.get("/api/v1/edit/renders/job_1")
    assert status.status_code == 200
    assert status.json()["status"] == "done"
    assert status.json()["download_mp4_url"] == "/api/v1/edit/renders/job_1/download"

    download = owner_client.get("/api/v1/edit/renders/job_1/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "video/mp4"
    assert download.content == b"mp4-bytes"

    stranger = _edit_app(_user("other-2", email="siddharthc050505@gmail.com"))
    assert stranger.get("/api/v1/edit/renders/job_1").status_code == 403
    assert stranger.get("/api/v1/edit/renders/job_1/download").status_code == 403

    with edit_router._JOB_OWNERS_LOCK:
        edit_router._JOB_OWNERS.clear()
    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()
    # Fail closed when no owner can be established.
    assert owner_client.get("/api/v1/edit/renders/job_1").status_code == 404


def test_generated_clip_from_task_store_supports_preview_source_broll_and_require_remotion(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    from backend.utils.task_store import task_store

    monkeypatch.setattr(edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(edit_router, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)

    owner = _user("owner-1")
    clean_framed = tmp_path / "framed_gen.mp4"
    clean_framed.write_bytes(b"framed-clean-video")
    staged_broll = tmp_path / library_media._name(owner.id, ASSET_TOKEN)
    staged_broll.write_bytes(b"broll-video-bytes")

    captured: dict = {}

    class SyncQueue:
        def submit_edit_render(self, document, factory, **kwargs):  # noqa: ANN001
            out = factory()
            return SimpleNamespace(
                job_id="job_gen_1",
                task_id=kwargs.get("task_id"),
                clip_id=document["clip_id"],
                status="done",
                output_path=str(out),
                as_dict=lambda: {"job_id": "job_gen_1", "status": "done", "clip_id": document["clip_id"]},
            )

        def get(self, job_id):
            return None

    def fake_render_final_mp4(document, **kwargs):
        captured["kwargs"] = kwargs
        out = Path(kwargs["output_path"])
        out.write_bytes(b"remotion-final-mp4")
        return out

    monkeypatch.setattr(edit_router, "final_render_queue", lambda: SyncQueue())
    monkeypatch.setattr(edit_router, "render_final_mp4", fake_render_final_mp4)

    with task_store._lock:
        task_store._tasks["task_gen_1"] = {
            "task_id": "task_gen_1",
            "user_id": owner.id,
            "clips": [
                {
                    "clip_id": "clip_gen_1",
                    "start": 0.0,
                    "end": 5.0,
                    "duration_s": 5.0,
                    "framed_video_path": str(clean_framed),
                    "framed_has_subtitles": False,
                    "edit_document": {
                        "clip_id": "clip_gen_1",
                        "fps": 30,
                        "size": [1080, 1920],
                        "duration": 5.0,
                        "layout_segments": [{"t0": 0.0, "t1": 5.0, "type": "single_face", "crops": []}],
                        "captions": [],
                        "matte_ranges": [],
                        "hero_text": [],
                        "fx": [],
                        "sfx": [{"t": 0.4, "id": "impact", "lufs": -16}],
                        "meta": {
                            "style_overrides": {
                                "broll_cutaways": [
                                    {
                                        "id": ASSET_TOKEN,
                                        "src": ASSET_TOKEN,
                                        "t0": 1.0,
                                        "t1": 2.5,
                                        "mode": "pip",
                                        "muted": True,
                                    }
                                ]
                            }
                        },
                    },
                }
            ],
        }
    try:
        owner_client = _edit_app(owner)
        res = owner_client.get("/api/v1/edit/clip_gen_1")
        assert res.status_code == 200
        body = res.json()
        assert body["source_available"] is True
        assert body["source_url"] == "/api/v1/edit/clip_gen_1/source"
        assert body["sfx_urls"]["impact"] == "/api/v1/edit/sfx/impact"

        sfx_res = owner_client.get("/api/v1/edit/sfx/impact")
        assert sfx_res.status_code == 200
        assert sfx_res.headers["content-type"].startswith("audio/")
        assert owner_client.get("/api/v1/edit/sfx/..%2Fsecret").status_code == 404

        src_res = owner_client.get("/api/v1/edit/clip_gen_1/source")
        assert src_res.status_code == 200
        assert src_res.content == b"framed-clean-video"

        # Foreign user is forbidden
        stranger_client = _edit_app(_user("other-2", email="siddharthc050505@gmail.com"))
        assert stranger_client.get("/api/v1/edit/clip_gen_1").status_code == 403
        assert stranger_client.get("/api/v1/edit/clip_gen_1/source").status_code == 403

        # Render with require_remotion forwards force_remotion=True
        ren_res = owner_client.post(
            "/api/v1/edit/clip_gen_1/render",
            json={"edit": body["edit"], "require_remotion": True, "idempotency_key": "rem1"},
        )
        assert ren_res.status_code == 202
        assert captured["kwargs"]["force_remotion"] is True
        assert captured["kwargs"]["source_path"] == str(clean_framed.resolve())
    finally:
        with task_store._lock:
            task_store._tasks.pop("task_gen_1", None)


def test_generated_clip_db_fallback_synthesizes_edit_and_materializes_remote_source(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    from backend.database.models import ClipModel, TaskModel

    monkeypatch.setattr(edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(edit_router, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)

    owner = _user("owner-1")
    staged_broll = tmp_path / library_media._name(owner.id, ASSET_TOKEN)
    staged_broll.write_bytes(b"broll-bytes")

    db_clip = ClipModel(
        clip_id="db_clip_1",
        task_id="task_db_1",
        start=10.0,
        end=16.0,
        duration_s=6.0,
        storage_url="https://example.invalid/rendered.mp4",
        caption_words=[{"word": "Hello", "start": 10.2, "end": 10.6, "emph": 1}],
        caption_style={"preset": "hormozi"},
    )
    db_task = TaskModel(
        task_id="task_db_1",
        user_id=owner.id,
        url="https://example.invalid/video",
        job_payload={
            "options": {
                "brief": {
                    "prompt": "Bold edit",
                    "broll": [{"asset_id": ASSET_TOKEN, "t0": 1.0, "t1": 3.0}],
                }
            }
        },
    )

    async def fake_load(clip_id: str):
        return (db_clip, db_task) if clip_id == "db_clip_1" else (None, None)

    monkeypatch.setattr(edit_router, "_load_generated_clip_row", fake_load)

    materialized = tmp_path / "downloaded_remote.mp4"
    materialized.write_bytes(b"remote-mp4")
    monkeypatch.setattr(edit_router, "_materialize_remote_clip", lambda cid, url: materialized)

    captured: dict = {}

    class SyncQueue:
        def submit_edit_render(self, document, factory, **kwargs):  # noqa: ANN001
            out = factory()
            return SimpleNamespace(
                job_id="job_db_1",
                task_id=kwargs.get("task_id"),
                clip_id=document["clip_id"],
                status="done",
                output_path=str(out),
                as_dict=lambda: {"job_id": "job_db_1", "status": "done", "clip_id": document["clip_id"]},
            )

        def get(self, job_id):
            return None

    def fake_render_final_mp4(document, **kwargs):
        captured["kwargs"] = kwargs
        out = Path(kwargs["output_path"])
        out.write_bytes(b"rendered-from-remote")
        return out

    monkeypatch.setattr(edit_router, "final_render_queue", lambda: SyncQueue())
    monkeypatch.setattr(edit_router, "render_final_mp4", fake_render_final_mp4)

    owner_client = _edit_app(owner)
    doc_res = owner_client.get("/api/v1/edit/db_clip_1")
    assert doc_res.status_code == 200
    body = doc_res.json()
    assert body["source_available"] is False
    assert body["edit"]["clip_id"] == "db_clip_1"
    assert body["edit"]["captions"][0]["words"][0]["t0"] == pytest.approx(0.2, abs=0.01)
    assert body["edit"]["meta"]["baked_layers"] == ["layout", "captions", "hero", "fx"]
    assert body["edit"]["meta"]["style_overrides"]["broll_cutaways"][0]["src"] == ASSET_TOKEN
    assert owner_client.get("/api/v1/edit/db_clip_1/source").status_code == 404

    ren_res = owner_client.post(
        "/api/v1/edit/db_clip_1/render",
        json={"edit": body["edit"], "require_remotion": True, "idempotency_key": "db1"},
    )
    assert ren_res.status_code == 202
    assert captured["kwargs"]["source_path"] == str(materialized)
    assert captured["kwargs"]["has_brief"] is True
    assert captured["kwargs"]["asset_paths"] == {ASSET_TOKEN: str(staged_broll)}
    assert captured["kwargs"]["force_remotion"] is True
    assert "output_path" not in ren_res.json()


def test_source_and_broll_support_head_range_and_redact_server_paths(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    monkeypatch.setattr(edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(edit_router, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)

    owner = _user("owner-1")
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"0123456789abcdef")
    proxy = tmp_path / "proxy.mp4"
    proxy.write_bytes(b"proxy")
    staged_broll = tmp_path / library_media._name(owner.id, ASSET_TOKEN)
    staged_broll.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"Z" * 32)

    req = edit_router.AnalyzeRequest(
        clip_id="clip_stream_1",
        source_path=str(source),
        start=0.0,
        end=4.0,
    )
    doc = {
        "clip_id": "clip_stream_1",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": str(source), "proxy_path": str(proxy), "sha256": "a" * 64},
        "layout_segments": [],
        "captions": [],
        "matte_ranges": [
            {
                "t0": 0.0,
                "t1": 2.0,
                "proxy_path": "/api/v1/edit/matte/abc/cutout_0_proxy.webm",
                "cutout_path": str(tmp_path / "cutout_0_proxy.webm"),
                "matte_path": str(tmp_path / "matte.mp4"),
            }
        ],
    }
    with edit_router._RUNS_LOCK:
        edit_router._RUNS["run_stream_1"] = edit_router.RunState(
            run_id="run_stream_1",
            request=req,
            source_path=str(source),
            user_id=owner.id,
            status="done",
            result=SimpleNamespace(ok=True, document=doc, errors=[]),
        )

    owner_client = _edit_app(owner)
    doc_res = owner_client.get("/api/v1/edit/clip_stream_1")
    assert doc_res.status_code == 200
    returned_doc = doc_res.json()["edit"]
    assert "path" not in returned_doc["source"]
    assert "proxy_path" not in returned_doc["source"]
    assert "cutout_path" not in returned_doc["matte_ranges"][0]
    assert "matte_path" not in returned_doc["matte_ranges"][0]
    assert returned_doc["matte_ranges"][0]["proxy_path"] == "/api/v1/edit/matte/abc/cutout_0_proxy.webm"
    # In-memory server run document stays intact for backend rendering.
    assert doc["source"]["path"] == str(source)

    head_src = owner_client.head("/api/v1/edit/clip_stream_1/source")
    assert head_src.status_code == 200
    assert head_src.headers["accept-ranges"] == "bytes"
    assert head_src.headers["content-length"] == "16"

    part_src = owner_client.get("/api/v1/edit/clip_stream_1/source", headers={"Range": "bytes=4-9"})
    assert part_src.status_code == 206
    assert part_src.headers["content-range"] == "bytes 4-9/16"
    assert part_src.content == b"456789"

    head_broll = owner_client.head(f"/api/v1/edit/broll/{ASSET_TOKEN}")
    assert head_broll.status_code == 200
    assert head_broll.headers["x-content-type-options"] == "nosniff"
    part_broll = owner_client.get(f"/api/v1/edit/broll/{ASSET_TOKEN}", headers={"Range": "bytes=0-7"})
    assert part_broll.status_code == 206
    assert part_broll.content == b"\x00\x00\x00\x18ftyp"


def test_task_store_brief_and_require_remotion_cache_separation(
    tmp_path, monkeypatch: pytest.MonkeyPatch, _reset_router_state
) -> None:
    from backend.utils.task_store import task_store

    monkeypatch.setattr(edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(edit_router, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "ffmpeg")

    async def _no_db(clip_id: str):
        return None, None

    monkeypatch.setattr(edit_router, "_load_generated_clip_row", _no_db)

    owner = _user("owner-1")
    clean_framed = tmp_path / "framed_mem.mp4"
    clean_framed.write_bytes(b"framed-mem-video")
    staged_broll = tmp_path / library_media._name(owner.id, ASSET_TOKEN)
    staged_broll.write_bytes(b"broll-mem-bytes")

    captured_calls: list[dict] = []

    class SyncQueue:
        def __init__(self) -> None:
            self.seq = 0

        def submit_edit_render(self, document, factory, **kwargs):  # noqa: ANN001
            self.seq += 1
            out = factory()
            return SimpleNamespace(
                job_id=f"job_sep_{self.seq}",
                task_id=kwargs.get("task_id"),
                clip_id=document["clip_id"],
                status="done",
                output_path=str(out),
                as_dict=lambda: {
                    "job_id": f"job_sep_{self.seq}",
                    "status": "done",
                    "clip_id": document["clip_id"],
                    "output_path": str(out),
                },
            )

        def get(self, job_id):
            return None

    def fake_render_final_mp4(document, **kwargs):
        captured_calls.append(kwargs)
        out = Path(kwargs["output_path"])
        out.write_bytes(b"mp4-out")
        return out

    monkeypatch.setattr(edit_router, "final_render_queue", lambda: SyncQueue())
    monkeypatch.setattr(edit_router, "render_final_mp4", fake_render_final_mp4)

    with task_store._lock:
        task_store._tasks["task_mem_only"] = {
            "task_id": "task_mem_only",
            "user_id": owner.id,
            "clips": [
                {
                    "clip_id": "clip_mem_brief",
                    "start": 0.0,
                    "end": 5.0,
                    "duration_s": 5.0,
                    "framed_video_path": str(clean_framed),
                    "framed_has_subtitles": False,
                    "creative_options": {
                        "brief": {
                            "prompt": "Keep focus",
                            "broll": [{"asset_id": ASSET_TOKEN, "t0": 0.5, "t1": 2.0}],
                        }
                    },
                }
            ],
        }
    try:
        owner_client = _edit_app(owner)
        res = owner_client.get("/api/v1/edit/clip_mem_brief")
        assert res.status_code == 200
        doc = res.json()["edit"]
        assert doc["meta"]["style_overrides"]["broll_cutaways"][0]["src"] == ASSET_TOKEN

        # Strip broll_cutaways so remotion_enabled(has_brief=False) stays False and
        # prove require_remotion separates cache keys even on identical edit documents.
        plain_doc = {**doc, "meta": {"schema_version": "1.0.0", "hashes": {}}}
        r_plain = owner_client.post(
            "/api/v1/edit/clip_mem_brief/render",
            json={"edit": plain_doc, "require_remotion": False},
        )
        r_remotion = owner_client.post(
            "/api/v1/edit/clip_mem_brief/render",
            json={"edit": plain_doc, "require_remotion": True},
        )
        assert r_plain.status_code == 202
        assert r_remotion.status_code == 202
        assert r_plain.json()["cache_key"] != r_remotion.json()["cache_key"]
        assert "output_path" not in r_remotion.json()
        assert captured_calls[0]["force_remotion"] is False
        assert captured_calls[1]["force_remotion"] is True
    finally:
        with task_store._lock:
            task_store._tasks.pop("task_mem_only", None)


def test_status_endpoint_strips_internal_edit_and_broll_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from starlette.requests import Request
    from backend import main as backend_main
    from backend.database import session as db_session
    from backend.models import TaskStatus
    from backend.utils.task_store import task_store

    monkeypatch.setattr(db_session, "_DB_AVAILABLE", False)
    monkeypatch.setenv("PIPELINE_ROLE", "legacy")

    from unittest.mock import AsyncMock
    monkeypatch.setattr(auth_router, "get_current_user", AsyncMock(return_value=SimpleNamespace(id="owner")))
    with task_store._lock:
        task_store._tasks["task_status_clean"] = {
            "user_id": "owner",
            "task_id": "task_status_clean",
            "status": TaskStatus.COMPLETE,
            "clips": [
                {
                    "clip_id": "clip_pub_1",
                    "start": 0.0,
                    "end": 10.0,
                    "duration_s": 10.0,
                    "file_path": "/secret/clip.mp4",
                    "framed_video_path": "/secret/framed.mp4",
                    "hyperframes_project_dir": "/secret/hf",
                    "_edit_document_video_src": "/secret/src.mp4",
                    "edit_document": {"source": {"path": "/secret/src.mp4"}},
                    "edit_document_result": {"ok": True},
                    "creative_options": {
                        "brief": {"prompt": "Tight pacing"},
                        "broll_assets": {"broll_1.mp4": "/secret/broll.mp4"},
                        "library_media": ["/secret/lib.mp4"],
                    },
                }
            ],
        }
    try:
        req = Request({"type": "http", "method": "GET", "path": "/status/task_status_clean", "headers": []})
        resp = asyncio.run(backend_main.get_status("task_status_clean", req))
        clip = resp.clips[0]
        assert clip["download_url"] == "/download/clip_pub_1"
        for hidden in (
            "file_path",
            "framed_video_path",
            "hyperframes_project_dir",
            "_edit_document_video_src",
            "edit_document",
            "edit_document_result",
        ):
            assert hidden not in clip
        assert clip["creative_options"] == {"brief": {"prompt": "Tight pacing"}}
    finally:
        with task_store._lock:
            task_store._tasks.pop("task_status_clean", None)


@pytest.mark.parametrize("skill", ["th1", "th2", "th3", "faceless"])
def test_compiled_skills_never_fall_back_to_plain_video(tmp_path, monkeypatch, skill):
    monkeypatch.setenv("EDIT_RENDER_ENGINE", "ffmpeg")
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")

    def unavailable(*args, **kwargs):
        raise RuntimeError("renderer unavailable")

    monkeypatch.setattr(edit_render, "_render_with_remotion", unavailable)
    plan = {"style": skill.upper(), "runs": [{"t0": 0, "t1": 5}]}
    with pytest.raises(RuntimeError, match="Remotion render failed .*renderer unavailable"):
        edit_render.render_final_mp4_with_result(
            {"duration": 5, "meta": {"style_overrides": {skill: plan}}},
            source_path=str(source), start=0, end=5, output_path=tmp_path / "final.mp4",
            allow_fallback=True, use_cache=False,
        )
