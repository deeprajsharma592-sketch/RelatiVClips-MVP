"""Opt-in revision sources and scoped changes to persisted Remotion edits."""
import asyncio
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.pipeline.creative_profile import revise_motion
from backend.routers import edit_router
from backend.services import edit_revision_source as sources
from backend.services.edit_access import submission_options

CLIP = "ab" * 16
OWNER = SimpleNamespace(id="owner", email="siddharthc050505@gmail.com", is_admin=False)


@pytest.fixture
def document():
    return {
        "clip_id": CLIP, "duration": 8, "layout_segments": [{"t0": 0, "t1": 8}],
        "meta": {"style_overrides": {
            "creative": {"revisions": True},
            "th2": {"style": "TH2", "runs": [{"t0": 0, "t1": 8}]},
            "library_cues": [
                {"id": "clock-iris", "text": "Hello", "color": "#abcdef", "sound": "shutter",
                 "start": 1, "end": 3},
                {"id": "chapter-snap", "text": "World", "color": "#123456", "sound": "none",
                 "start": 4, "end": 6},
            ],
        }},
    }


@pytest.fixture
def source(tmp_path, monkeypatch, document):
    monkeypatch.setattr(sources, "ROOT", tmp_path / "revisions")
    monkeypatch.setattr(sources.shutil, "disk_usage", lambda _: SimpleNamespace(free=4 * 1024**3))
    path = tmp_path / "framed.mp4"
    path.write_bytes(b"clean take")
    row = {"clip_id": CLIP, "edit_document": document}
    return {"framed_video_path": str(path)}, row


def test_options_are_scoped_to_the_private_skill():
    brief = {"skill": "th2", "prompt": "cut", "creative": {
        "motion": "chapter-snap", "revisions": True, "sound": "off", "bad": "ignore",
        "texture": "unknown", "color": "blue", "font": "display", "pace": "fast",
    }}
    assert submission_options(OWNER, brief)["brief"]["creative"] == {
        "motion": "chapter-snap", "revisions": True, "sound": "off", "font": "display", "pace": "fast",
    }
    assert "creative" not in submission_options(OWNER, {**brief, "skill": ""})["brief"]


def test_retained_source_survives_job_cleanup_then_expires(source, monkeypatch):
    clip, row = source
    sources.retain(clip, row)
    path = sources.lookup(CLIP)
    assert path.samefile(clip["framed_video_path"])
    with pytest.raises(HTTPException) as denied:
        edit_router._validated_source(str(path))
    assert denied.value.status_code == 403
    Path(clip["framed_video_path"]).unlink()
    assert path.read_bytes() == b"clean take"
    monkeypatch.setattr(sources, "time", SimpleNamespace(time=lambda: path.stat().st_mtime + sources.TTL))
    assert sources.lookup(CLIP) is None
    sources.expire()
    assert not path.exists()


def test_no_retention_without_clean_media_consent_and_space(source, monkeypatch):
    clip, row = source
    sources.retain({**clip, "framed_has_subtitles": True}, row)
    assert not sources.lookup(CLIP)
    creative = row["edit_document"]["meta"]["style_overrides"]["creative"]
    creative.clear()
    sources.retain(clip, row)
    assert not sources.lookup(CLIP)
    creative["revisions"] = True
    monkeypatch.setattr(sources.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    sources.retain(clip, row)
    assert not sources.lookup(CLIP)


@pytest.mark.parametrize("change", [
    {"start": -1, "end": 1}, {"start": 3, "end": 5}, {"start": 1, "end": 2},
    {"start": float("nan")}, {"id": "missing"}, {"color": "url(example)"},
])
def test_timing_and_style_bounds(document, change):
    proposed = deepcopy(document)
    proposed["meta"]["style_overrides"]["library_cues"][0].update(change)
    with pytest.raises((ValueError, KeyError)):
        revise_motion(document, proposed)


def test_owned_revision_uses_only_retained_source_and_original_plan(document, source, monkeypatch):
    db_clip = SimpleNamespace(start=0, end=8, duration_s=8, task_id="task", file_path=None,
                              storage_key=None, storage_url=None, thumb_storage_url=None,
                              caption_words=None, caption_style=None, edit_document=document)
    db_task = SimpleNamespace(user_id=OWNER.id, job_kind="edit", job_payload={})

    async def load(_):
        return db_clip, db_task

    monkeypatch.setattr(edit_router, "_load_generated_clip_row", load)
    sources.retain(*source)
    other = SimpleNamespace(id="other", email="other@example.com", is_admin=True)
    with pytest.raises(HTTPException) as denied:
        asyncio.run(edit_router._lookup_generated_clip(CLIP, other))
    assert denied.value.status_code == 403
    proposed = deepcopy(document)
    proposed["duration"] = 10
    overrides = proposed["meta"]["style_overrides"]
    overrides.pop("th2")
    overrides["library_cues"][0].update(start=.7, end=2.7, text="rewrite", id="idea-fold", color="#001122")
    request = edit_router.ClipRenderRequest(edit=proposed, source_path="ignored.mp4", start=2, end=3)
    result = asyncio.run(edit_router._resolve_clip_render_inputs(CLIP, request, user=OWNER))
    revised, path, url, start, end, task_id, _, _ = result
    assert (path, url, start, end, task_id) == (str(sources.lookup(CLIP)), None, 0, 8, "task")
    assert revised["duration"] == 8
    new = revised["meta"]["style_overrides"]
    old = document["meta"]["style_overrides"]
    assert new["th2"] == old["th2"]
    cue, untouched = new["library_cues"]
    assert (cue["start"], cue["end"], cue["id"], cue["text"], cue["color"]) == (
        .7, 2.7, "idea-fold", "Hello", "#001122")
    assert untouched == old["library_cues"][1] and old["library_cues"][0]["start"] == 1
    sources.lookup(CLIP).unlink()
    with pytest.raises(HTTPException) as expired:
        asyncio.run(edit_router._resolve_clip_render_inputs(CLIP, request, user=OWNER))
    assert expired.value.status_code == 409


def test_only_successful_edit_claims_retain_media(source, monkeypatch):
    from backend import worker

    clip, row = source
    monkeypatch.setattr(worker.worker_media, "stage_clips", lambda *_: [row])
    claim = SimpleNamespace(task_id="task", token="token", kind="local")
    clip["remotion_rendered"] = True
    asyncio.run(worker._stage(claim, [clip]))
    assert sources.lookup(CLIP) is None
    claim.kind = "edit"
    clip["remotion_rendered"] = False
    asyncio.run(worker._stage(claim, [clip]))
    assert sources.lookup(CLIP) is None
    clip["remotion_rendered"] = True
    asyncio.run(worker._stage(claim, [clip]))
    assert sources.lookup(CLIP).read_bytes() == b"clean take"
