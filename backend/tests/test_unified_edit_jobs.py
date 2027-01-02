"""Phase 5.5 — Durable HTTP 202 background editing & export job tests."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.routers import auth_router, unified_edit_router


def _make_client(user_box: dict) -> TestClient:
    app = FastAPI()
    app.include_router(unified_edit_router.router)

    async def _get_user():
        return user_box["user"]

    app.dependency_overrides[auth_router.get_current_user] = _get_user
    return TestClient(app)


def _sample_tx() -> dict:
    words = [
        {"word": w, "start": round(0.1 + i * 0.25, 3), "end": round(0.3 + i * 0.25, 3)}
        for i, w in enumerate("Build durable background editing jobs for every creator today".split())
    ]
    return {
        "language": "en",
        "duration_s": 3.0,
        "text": " ".join(w["word"] for w in words),
        "segments": [{"start": 0.1, "end": 2.6, "words": words}],
    }


def _fake_plan(_prompt: str) -> str:
    return json.dumps({
        "title": "Async Job Proof",
        "duration": 3.0,
        "art_direction": {"preset": "minimal_editorial"},
        "camera_tracks": [{"start": 0.0, "end": 3.0, "caption_y": 0.72, "fit_mode": "cover"}],
        "captions": [{"start": 0.1, "end": 2.8, "lead": "Durable", "hero": "background jobs"}],
        "scenes": [
            {"id": "scene_1", "primitive": "speaker_camera", "start": 0.0, "end": 3.0, "params": {"motion": "none", "transition_in": "cut"}},
        ],
    })


def _poll_until_done(client: TestClient, job_id: str, timeout_sec: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    last = {}
    while time.monotonic() < deadline:
        r = client.get(f"/api/v1/edit/unified/jobs/{job_id}")
        assert r.status_code == 200
        last = r.json()
        if last.get("status") in {"completed", "failed"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish in {timeout_sec}s; last={last}")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not in PATH")
def test_http_202_session_and_export_jobs_dedupe_isolation_and_failure_preservation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("UNIFIED_TRANSCRIPT_CACHE_DIR", str(tmp_path / "tx"))
    monkeypatch.setenv("UNIFIED_VLM_ENABLED", "0")
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", _fake_plan)

    src = tmp_path / "demo.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=360x640:d=3.0:r=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=3.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(src),
        ],
        check=True,
    )

    user_a = SimpleNamespace(id="job-owner-a", email="siddharthc050505@gmail.com", is_admin=True)
    user_b = SimpleNamespace(id="job-owner-b", email="deeprajsharma592@gmail.com", is_admin=True)
    box = {"user": user_a}
    client = _make_client(box)

    up = client.post("/api/v1/edit/unified/media", files=[("files", ("demo.mp4", src.read_bytes(), "video/mp4"))])
    assert up.status_code == 201
    mid = up.json()["media"][0]["media_id"]

    # 1. Start session job -> immediate HTTP 202 + Location header + stage checklist
    req = {"title": "Async Proof", "media_ids": [mid], "transcript": _sample_tx(), "idempotency_key": "job-k1"}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        submissions = list(pool.map(lambda _: client.post("/api/v1/edit/unified/jobs", json=req), range(4)))
    assert len({r.json()["job_id"] for r in submissions}) == 1
    assert sum(not r.json()["reused_existing_job"] for r in submissions) == 1
    j1 = submissions[0]
    assert j1.status_code == 202
    assert j1.headers.get("location", "").endswith(f"/jobs/{j1.json()['job_id']}")
    job_id = j1.json()["job_id"]
    assert len(j1.json()["stages"]) == 6

    # 2. Duplicate submit with same idempotency_key -> reuses same job_id!
    j1_dup = client.post("/api/v1/edit/unified/jobs", json=req)
    assert j1_dup.status_code == 202
    assert j1_dup.json()["job_id"] == job_id
    assert j1_dup.json()["reused_existing_job"] is True

    # 3. Poll until completed -> full session payload returned
    done = _poll_until_done(client, job_id)
    assert done["status"] == "completed", done
    assert done["progress_pct"] == 100
    assert all(st["status"] == "done" for st in done["stages"])
    sess = done["result"]
    sid = sess["session_id"]

    # 4. Cross-user isolation: user_b gets 404 on user_a's job_id
    box["user"] = user_b
    assert client.get(f"/api/v1/edit/unified/jobs/{job_id}").status_code == 404
    box["user"] = user_a

    # 5. Export job -> HTTP 202 + dedupe + completed downloadable MP4!
    exp_req = {
        "explicit_export": True,
        "approved_version_id": sess["version_id"],
        "approved_timeline_hash": sess["timeline_hash"],
        "polish_audio": False,
    }
    assert client.post(f"/api/v1/edit/unified/sessions/{sid}/export-jobs",
                       json={**exp_req, "approved_version_id": "stale"}).status_code == 409
    ej1 = client.post(f"/api/v1/edit/unified/sessions/{sid}/export-jobs", json=exp_req)
    assert ej1.status_code == 202
    ej_id = ej1.json()["job_id"]
    ej_dup = client.post(f"/api/v1/edit/unified/sessions/{sid}/export-jobs", json=exp_req)
    assert ej_dup.status_code == 202 and ej_dup.json()["job_id"] == ej_id and ej_dup.json()["reused_existing_job"] is True

    ej_done = _poll_until_done(client, ej_id, timeout_sec=30.0)
    assert ej_done["status"] == "completed", ej_done
    assert ej_done["result"]["ok"] is True
    dl = client.get(ej_done["result"]["download_url"])
    assert dl.status_code == 200 and len(dl.content) > 10_000

    # 6. Failure preservation: unconfigured planner records structured retryable failure cleanly
    for k in ("EDIT_GO_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", None)
    jf = client.post(
        "/api/v1/edit/unified/jobs",
        json={"title": "Fail Preserve", "media_ids": [mid], "transcript": _sample_tx(), "idempotency_key": "job-fail-1"},
    )
    assert jf.status_code == 202
    jf_done = _poll_until_done(client, jf.json()["job_id"])
    assert jf_done["status"] == "failed"
    assert jf_done["error"]["status_code"] == 503
    assert jf_done["error"]["retryable"] is True
    assert jf_done["last_completed_stage"] is not None
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", _fake_plan)
    retry = client.post("/api/v1/edit/unified/jobs", json={**req, "idempotency_key": "job-fail-1"})
    assert retry.json()["job_id"] == jf.json()["job_id"]
    assert _poll_until_done(client, retry.json()["job_id"])["status"] == "completed"


@pytest.mark.parametrize("kind", ["create_session", "export_session"])
def test_process_death_releases_job_lease(tmp_path, monkeypatch, kind):
    import os
    import sys
    from concurrent.futures import ThreadPoolExecutor
    from backend.services import unified_edit_store as store

    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path))
    user = SimpleNamespace(id="test", email="test@example.org", is_admin=True)
    jid = "job_crash"
    payload = ({"title": "Recovery", "media_ids": ["media1"]} if kind == "create_session" else
               {"explicit_export": True, "approved_version_id": "v1", "approved_timeline_hash": "a"*64})
    store.job_input(user.id, jid, payload)
    job = dict(job_id=jid, kind=kind, stage="transcribing" if kind == "create_session" else "assembling_cut",
               status="running", session_id="session", progress_pct=25)
    store.save_edit_job(user.id, job)
    script = """
import os
from backend.services.unified_edit_store import job_lease
with job_lease("test", "job_crash") as acquired:
    assert acquired
    os._exit(17)
"""
    assert subprocess.run([sys.executable, "-c", script], env=os.environ).returncode == 17
    calls = []
    async def recovered(*args, **kwargs):
        calls.append(args[-1].model_dump())
        time.sleep(.05)
        return {"session_id": "session", "ok": True}
    monkeypatch.setattr(unified_edit_router, "create_session" if kind == "create_session" else "export_approved_session", recovered)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: unified_edit_router._execute_job(user, jid), range(4)))
    assert len(calls) == 1
    assert store.load_edit_job(user.id, jid)["status"] == "completed"
    assert store.load_edit_job("other", jid) is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")
def test_recover_persisted_session_and_render_after_abrupt_exit(tmp_path, monkeypatch):
    """Lose the process between the durable side effect and job acknowledgement."""
    import sys
    from backend.services import unified_edit_store as store

    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("UNIFIED_VLM_ENABLED", "0")
    monkeypatch.setattr(unified_edit_router, "_resume", lambda *_: None)
    user = SimpleNamespace(id="crash-owner", email="test@example.org", is_admin=True)
    client = _make_client({"user": user})
    src = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=360x640:d=3",
                    "-f", "lavfi", "-i", "sine=frequency=420:duration=3", str(src)], check=True)
    base = "/api/v1/edit/unified"
    up = client.post(base + "/media", files={"files": ("clip.mp4", src.read_bytes(), "video/mp4")})
    mid = up.json()["media"][0]["media_id"]
    crash = """
import os, sys, runpy
from types import SimpleNamespace
from backend.routers import unified_edit_router as r
r._TEST_PLANNER_FN = runpy.run_path("backend/tests/test_unified_edit_jobs.py")["_fake_plan"]
update = r._update_job
def fail_before_ack(*args, **kwargs):
    if kwargs.get("status") == "completed":
        os._exit(17)
    return update(*args, **kwargs)
r._update_job = fail_before_ack
r._execute_job(SimpleNamespace(id="crash-owner", email="test@example.org", is_admin=True), sys.argv[1])
"""
    def recover(url, data):
        response = client.post(base + url, json=data)
        assert response.status_code == 202, response.text
        jid = response.json()["job_id"]
        assert subprocess.run([sys.executable, "-c", crash, jid], timeout=60).returncode == 17
        assert store.load_edit_job(user.id, jid)["status"] == "running"
        unified_edit_router._execute_job(user, jid)
        job = store.load_edit_job(user.id, jid)
        assert job["status"] == "completed", job["error"]
        return job["result"]

    session = recover("/jobs", {"media_ids": [mid], "transcript": _sample_tx()})
    assert session["reused_existing_session"]
    assert len(store.list_user_sessions(user.id)) == 1
    exported = recover(f"/sessions/{session['session_id']}/export-jobs", {
        "explicit_export": True, "approved_version_id": session["version_id"],
        "approved_timeline_hash": session["timeline_hash"], "polish_audio": False,
    })
    assert exported["reused_existing_export"]
    assert client.get(exported["download_url"]).status_code == 200


@pytest.mark.parametrize("stage", ["planning_edit", "preparing_preview"])
def test_abandoned_plan_without_session_blocks_provider_replay(tmp_path, monkeypatch, stage):
    from fastapi import HTTPException, Response
    from backend.services import unified_edit_store as store

    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path))
    user = SimpleNamespace(id="test", email="test@example.org", is_admin=True)
    payload = {"media_ids": ["media1"], "idempotency_key": "lost-ack"}
    monkeypatch.setattr(unified_edit_router, "_resume", lambda *_: None)
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", lambda *_: pytest.fail("Duplicate planner call"))

    def submit():
        return unified_edit_router._submit(user, Response(), "create_session", "lost-ack", payload)

    job = submit()
    jid = job["job_id"]
    store.save_edit_job(user.id, {**job, "status": "running", "stage": stage})
    unified_edit_router._execute_job(user, jid)
    failed = store.load_edit_job(user.id, jid)
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "planner_outcome_unknown"
    assert failed["error"]["retryable"] is False
    with pytest.raises(HTTPException) as blocked:
        submit()
    assert blocked.value.status_code == 409
    assert blocked.value.detail == failed["error"]
