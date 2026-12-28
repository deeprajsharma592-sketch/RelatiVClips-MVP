import json
import pytest
from backend.pipeline import th1
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.pipeline.edit_cache import EditCache


def load(name):
    return json.loads((th1.REF / (name + ".json")).read_text())


@pytest.mark.parametrize("brief,direction", [
    ({"prompt": "[TH1] teach"}, "teach"),
    ({"skill": "th1", "prompt": "teach"}, "teach"),
    ({"skill": "th1"}, ""),
])
def test_th1_route(tmp_path, brief, direction):
    src = tmp_path / "s.mp4"
    src.write_bytes(b"fixture")
    fixture = load("input")
    calls = []
    def request(prompt):
        calls.append(prompt)
        return json.dumps(load("example"))
    words = [dict(word=w["text"], start=w["start"], end=w["end"]) for w in fixture["words"]]
    clip = ClipWindow(clip_id="th1_demo", source_path=str(src), proxy_path=str(src),
                      start=0, end=5, clip_context={"brief": brief})
    providers = Providers(transcript=lambda *_: {"words": words}, director_request_fn=request,
                          layout=lambda *_: {"layout_segments": [{"type":"blur_fit","t0":0,"t1":5,"crops":[]}],
                                             "detections": [],"provenance":"test"})
    result = run_edit_stages(clip, cache=EditCache(tmp_path/"cache"), providers=providers,
                             style="p1", emit=False)
    assert result.ok, result.errors
    doc = result.document
    assert not doc["fx"] and not doc["sfx"]
    plan = doc["meta"]["style_overrides"]["th1"]
    assert len(calls) == 1 and "Footage-first routing" in calls[0]
    assert json.dumps({"direction": direction})[1:] in calls[0]
    assert plan["runs"][1]["t0"] == 3.7 and plan["runs"][1]["t1"] == 5


def test_media_timing_and_invalid_asset():
    source = load("footage-input")
    plan = load("footage-example")
    job = load("media-example")
    out = th1.compile_plan(source, plan, 4.85, job)
    assert out["runs"][1]["beats"][0]["t"] == 2.5
    job["catalog"][0]["approved"] = False
    with pytest.raises(ValueError):
        th1.compile_plan(source, plan, 4.85, job)


def test_opt_in_only():
    assert th1.requested({"prompt": "[th1] test"})
    assert not th1.requested({"prompt": "not [TH1]"})
    assert not th1.requested(None)
