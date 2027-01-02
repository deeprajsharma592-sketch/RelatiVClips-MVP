from types import SimpleNamespace

import pytest

from backend.pipeline.unified_edit.card_library import library, shortlist, sync_cards


def test_library_is_optional_and_bounded():
    assert len(library()) == 100
    assert len({c["family"] for c in library()}) == 20
    assert shortlist([dict(word="xyzzy", start=0)]) == []
    hits = shortlist([dict(word=w, start=i) for i, w in enumerate("growth sales profits change".split())])
    assert 1 <= len(hits) <= 3
    assert hits[0]["id"].startswith("trend-")
    assert hits[0]["at"] == 0


@pytest.mark.parametrize("kind", ["step_cards", "comparison"])
def test_speech_and_protected_frames(kind):
    params = dict(diagram_kind=kind, nodes=["Record", "Publish"],
                  left={"title": "Record"}, right={"title": "Publish"})
    scene = dict(start=2, end=5, primitive="concept_diagram", params=params)
    words = [dict(word="record!", start=2.25), dict(word="publish", start=3.5)]
    sync_cards(dict(scenes=[scene]), words)
    assert params["reveal_sec"] == [.25, 1.5]
    sync_cards(dict(scenes=[scene]), words[:1])
    assert "reveal_sec" not in params
    for t in (2, 3.5, 4.99):
        for demo in (False, True):
            copy = dict(scene, params=dict(params))
            observation = SimpleNamespace(t_cut=t, demonstration_active=demo, protected_moment_candidate=not demo)
            sync_cards(dict(scenes=[copy]), words, SimpleNamespace(observations=[observation]))
            assert copy["primitive"] == "speaker_camera"
            assert copy["params"]["fit_mode"] == "fit_width"


@pytest.mark.parametrize("kind", ["step_cards", "comparison"])
def test_export_reveal_frames_match_preview_boundaries(kind, monkeypatch):
    from backend.pipeline.unified_edit import primitives
    from backend.pipeline.unified_edit.schema import timeline_from_dict
    from backend.pipeline.unified_edit.surfaces import FontBank

    labels = []
    draw = primitives.draw_centered_text
    def record(*args, **kwargs):
        labels.append(args[2])
        return draw(*args, **kwargs)
    monkeypatch.setattr(primitives, "draw_centered_text", record)
    params = dict(diagram_kind=kind, nodes=["Record", "Publish"], reveal_sec=[.25, 1.5],
                  left={"title": "Record"}, right={"title": "Publish"})
    tl = timeline_from_dict(dict(duration=3, scenes=[
        dict(id="s", start=0, end=3, primitive="concept_diagram", params=params)]))
    fonts = FontBank()
    for t in (0, .25, 1.49, 1.5, 2.99):
        labels.clear()
        primitives.render_concept_diagram(tl, t, tl.scenes[0], fonts, None)
        assert ("Record" in labels) == (t >= .25)
        assert ("Publish" in labels) == (t >= 1.5)
