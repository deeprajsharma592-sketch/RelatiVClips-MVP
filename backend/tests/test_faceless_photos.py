from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.pipeline import library_media
from backend.pipeline.edit_render import _remotion_props
from backend.pipeline.edit_skills import direct_skill
from backend.pipeline.edit_stages import brief_cutaways
from backend.services.edit_access import submission_options

OWNER = SimpleNamespace(id="tester", email="deeprajsharma592@gmail.com", is_admin=False)
PHOTO = "a" * 32 + ".image"
PIN = "b" * 32 + ".image"
OTHER = "c" * 32 + ".image"


def test_owner_photos_are_placed_and_staged_on_the_edited_timeline(tmp_path, monkeypatch):
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)
    paths = {}
    for token, owner in [(PHOTO, OWNER.id), (PIN, OWNER.id), (OTHER, "other")]:
        path = tmp_path / library_media._name(owner, token)
        path.write_bytes(b"fixture")
        paths[token] = str(path)
    brief = {"skill": "faceless", "prompt": "Explain the story", "broll": [
        {"asset_id": PHOTO, "label": "red bicycle.jpg"},
        {"asset_id": PIN, "label": "irrelevant", "t0": 2.5},
        {"asset_id": OTHER, "label": "sky", "path": paths[OTHER]},
    ]}
    options = submission_options(OWNER, brief)
    assert not brief_cutaways(options["brief"], 7.5)
    words = [{"w": word, "t0": i / 2, "t1": (i + 1) / 2}
             for i, word in enumerate("The sky is blue today A bicycle made for two The red bicycle rolls away".split())]
    doc = direct_skill("faceless", {"duration": 7.5}, words, options["brief"], lambda _: "{}")
    runs = doc["meta"]["style_overrides"]["faceless"]["runs"]
    assert [r.get("asset") for r in runs] == [None, PIN, PHOTO]
    props = _remotion_props(doc, window=tmp_path / "source.mp4", duration=7.5,
                            asset_paths=options["broll_assets"])
    assert props["brollUrls"] == {PHOTO: paths[PHOTO], PIN: paths[PIN]}
    assert not _remotion_props(doc, window=tmp_path / "source.mp4", duration=7.5, asset_paths={})["brollUrls"]


@pytest.mark.parametrize("entry", [{"asset_id": PHOTO}, {"asset_id": "d"*32+".video", "label": "bike"}])
def test_photos_need_a_label_or_timing_and_image_type(tmp_path, monkeypatch, entry):
    monkeypatch.setattr(library_media, "TEMP_DIR", tmp_path)
    (tmp_path / library_media._name(OWNER.id, entry["asset_id"])).touch()
    with pytest.raises(HTTPException) as denied:
        submission_options(OWNER, {"skill": "faceless", "prompt": "Story", "broll": [entry]})
    assert denied.value.status_code == 422
