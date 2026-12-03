"""EditDocument V2 contract tests (scene graph, tracks, transitions, audio).

V2 is dispatched by ``meta.schema_version`` inside the shared entry points, so
these tests also pin the V1 back-compat guarantees of that dispatch.
"""

from __future__ import annotations

import importlib

import pytest

from composer.render import RenderResult
from schemas.edit import (
    EDIT_SCHEMA_VERSION_V2,
    EditDocument,
    EditDocumentV2,
    EditValidationError,
    edit_document_json_schema,
    edit_document_v2_json_schema,
    parse_edit_document,
    validate_edit_document,
)

RENDER_MODULE = importlib.import_module("composer.render")

HASH = "a" * 64


def valid_v2_document() -> dict:
    return {
        "style": "hormozi",
        "clip_id": "demo_v2",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 10.0,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "tracks": [
            {
                "id": "v1",
                "kind": "video",
                "name": "A-roll",
                "clips": [
                    {"id": "c1", "t0": 0.0, "t1": 4.0, "node_ids": ["face_1"]},
                    {"id": "c2", "t0": 4.0, "t1": 10.0, "node_ids": ["face_2"]},
                ],
            },
            {
                "id": "t1",
                "kind": "text",
                "clips": [
                    {"id": "cap_clip", "t0": 0.5, "t1": 2.5, "node_ids": ["title"]}
                ],
            },
            {
                "id": "a1",
                "kind": "audio",
                "clips": [{"id": "bed", "t0": 0.0, "t1": 10.0}],
            },
        ],
        "scene": [
            {
                "id": "face_1",
                "kind": "video",
                "t0": 0.0,
                "t1": 4.0,
                "src": "assets/face_1.mp4",
                "transform": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
            },
            {
                "id": "face_2",
                "kind": "video",
                "t0": 4.0,
                "t1": 10.0,
                "src": "assets/face_2.mp4",
            },
            {
                "id": "stack",
                "kind": "group",
                "t0": 0.0,
                "t1": 10.0,
                "children": [
                    {
                        "id": "title",
                        "kind": "text",
                        "t0": 0.5,
                        "t1": 2.5,
                        "text": "WAIT FOR IT",
                        "transform": {"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.2},
                    }
                ],
            },
        ],
        "transitions": [
            {
                "type": "cross_dissolve",
                "t": 4.0,
                "dur": 0.5,
                "easing": "ease_in_out",
                "before_id": "c1",
                "after_id": "c2",
            }
        ],
        "audio_cues": [
            {
                "id": "bed_music",
                "kind": "music",
                "t0": 0.0,
                "dur": 10.0,
                "src": "assets/bed.mp3",
                "lufs": -18,
                "fade_in": 0.5,
                "fade_out": 1.0,
            },
            {"id": "hit", "kind": "sfx", "t0": 0.5, "dur": 0.5},
        ],
        "captions": [
            {
                "t0": 0.5,
                "t1": 2.0,
                "words": [
                    {"w": "wait", "t0": 0.5, "t1": 1.0},
                    {"w": "for", "t0": 1.0, "t1": 1.5},
                    {"w": "it", "t0": 1.5, "t1": 2.0},
                ],
                "emphasis": [2],
                "anim": "pop",
            }
        ],
        "fx": [{"t": 0.2, "type": "shake", "intensity": 0.5, "dur": 0.4, "seed": 7}],
        "sfx": [{"t": 0.5, "id": "whoosh", "lufs": -16}],
        "meta": {"schema_version": EDIT_SCHEMA_VERSION_V2, "hashes": {"transcript": HASH}},
    }


def valid_v1_document() -> dict:
    return {
        "clip_id": "demo_01",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 2.0,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 2.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.31, "y": 0.08, "w": 0.34, "h": 0.60}
                        ],
                    }
                ],
            }
        ],
        "meta": {"schema_version": "1.0.0"},
    }


def errors(doc: dict) -> list[str]:
    return validate_edit_document(doc)


# --------------------------------------------------------------------------- #
# Structure, round trip, version dispatch
# --------------------------------------------------------------------------- #


def test_valid_v2_document_parses_as_v2_model():
    doc = valid_v2_document()
    assert errors(doc) == []
    parsed = parse_edit_document(doc)
    assert isinstance(parsed, EditDocumentV2)
    assert parsed.clip_id == "demo_v2"
    assert parsed.tracks[0].clips[1].t1 == 10.0
    assert parsed.scene[2].children[0].id == "title"
    assert parsed.meta.schema_version == "2.0.0"
    dumped = parsed.model_dump(mode="json")
    assert dumped["size"] == [1080, 1920]
    assert validate_edit_document(dumped) == []


def test_v2_hash_is_stable_and_content_sensitive():
    parsed = parse_edit_document(valid_v2_document())
    reparsed = parse_edit_document(parsed.model_dump(mode="json"))
    assert parsed.hash() == reparsed.hash()

    mutated = valid_v2_document()
    mutated["fx"][0]["seed"] = 8
    assert parse_edit_document(mutated).hash() != parsed.hash()


def test_v1_documents_still_validate_through_the_shared_entry_points():
    doc = valid_v1_document()
    assert errors(doc) == []
    assert type(parse_edit_document(doc)) is EditDocument

    # A V1-shaped document stamped 2.0.0 keeps the frozen V1 version pin.
    upgraded = valid_v1_document()
    upgraded["meta"]["schema_version"] = EDIT_SCHEMA_VERSION_V2
    assert any("meta.schema_version" in message for message in errors(upgraded))

    # Adding a V2 capability field opts the document into the V2 contract.
    upgraded["tracks"] = [
        {
            "id": "v1",
            "kind": "video",
            "clips": [{"id": "c1", "t0": 0.0, "t1": 2.0}],
        }
    ]
    assert errors(upgraded) == []
    assert type(parse_edit_document(upgraded)) is EditDocumentV2


def test_v2_documents_require_the_v2_schema_version():
    doc = valid_v2_document()
    doc["meta"]["schema_version"] = "1.0.0"
    messages = errors(doc)
    assert any("unknown field 'tracks'" in message for message in messages)

    doc = valid_v2_document()
    doc["meta"]["schema_version"] = "3.0.0"
    assert any("meta.schema_version" in message for message in errors(doc))


def test_parse_edit_document_raises_with_repair_feedback():
    doc = valid_v2_document()
    doc["scene"][0]["id"] = "dup"
    doc["scene"][2]["children"][0]["id"] = "dup"
    with pytest.raises(EditValidationError) as caught:
        parse_edit_document(doc)
    assert any(
        "$.scene[2].children[0].id: 'dup' is duplicated" in error
        for error in caught.value.errors
    )


def test_v2_json_schema_export():
    schema = edit_document_v2_json_schema()
    assert schema["title"] == "EditDocumentV2"
    for key in ("tracks", "scene", "transitions", "audio_cues"):
        assert key in schema["properties"]
    assert schema["$defs"]["MetaV2"]["properties"]["schema_version"]["const"] == "2.0.0"

    # The frozen V1 export is untouched by the V2 extension.
    v1 = edit_document_json_schema()
    assert v1["title"] == "EditDocument"
    assert v1["$defs"]["Meta"]["properties"]["schema_version"]["const"] == "1.0.0"


# --------------------------------------------------------------------------- #
# Scene graph
# --------------------------------------------------------------------------- #


def test_scene_node_ids_must_be_unique_across_the_graph():
    doc = valid_v2_document()
    doc["scene"][2]["children"][0]["id"] = "face_1"
    messages = errors(doc)
    assert (
        "$.scene[2].children[0].id: 'face_1' is duplicated; scene node ids must be unique"
        in messages
    )


def test_scene_nodes_require_media_or_text_payload():
    doc = valid_v2_document()
    del doc["scene"][0]["src"]
    assert any("$.scene[0]: kind 'video' requires src" in m for m in errors(doc))

    text_doc = valid_v2_document()
    text_doc["scene"][2]["children"][0]["text"] = "   "
    assert any("kind 'text' requires text" in m for m in errors(text_doc))


def test_scene_nodes_must_stay_inside_the_clip_and_be_ordered():
    doc = valid_v2_document()
    doc["scene"][0]["t1"] = 10.5
    assert any(
        "$.scene[0]: must be inside [0, 10] (got [0, 10.5])" in m for m in errors(doc)
    )

    doc = valid_v2_document()
    doc["scene"][1]["t1"] = 4.0
    assert any("must be greater than t0 (4)" in m for m in errors(doc))


def test_scene_transforms_are_normalised():
    doc = valid_v2_document()
    doc["scene"][2]["children"][0]["transform"]["x"] = 0.9
    doc["scene"][2]["children"][0]["transform"]["w"] = 0.3
    messages = errors(doc)
    assert any("x + w must be <= 1 (got 1.2)" in m for m in messages)
    assert any("normalised canvas coordinates" in m for m in messages)


# --------------------------------------------------------------------------- #
# Tracks / layers
# --------------------------------------------------------------------------- #


def test_track_and_clip_ids_must_be_unique():
    doc = valid_v2_document()
    doc["tracks"][1]["id"] = "v1"
    assert any("track ids must be unique" in m for m in errors(doc))

    doc = valid_v2_document()
    doc["tracks"][1]["clips"][0]["id"] = "c1"
    assert any("clip ids must be unique" in m for m in errors(doc))


def test_clips_on_one_track_must_not_overlap():
    doc = valid_v2_document()
    doc["tracks"][0]["clips"][1]["t0"] = 3.5
    messages = errors(doc)
    assert any("clips on one track must not overlap" in m for m in messages)


def test_clips_must_stay_inside_the_clip():
    doc = valid_v2_document()
    doc["tracks"][0]["clips"][1]["t1"] = 10.5
    assert any(
        "$.tracks[0].clips[1]: must be inside [0, 10] (got [4, 10.5])" in m
        for m in errors(doc)
    )


def test_clip_node_references_must_resolve():
    doc = valid_v2_document()
    doc["tracks"][0]["clips"][0]["node_ids"] = ["ghost"]
    messages = errors(doc)
    assert (
        "$.tracks[0].clips[0].node_ids[0]: 'ghost' does not match any scene node id"
        in messages
    )


def test_video_tracks_must_cover_the_clip_when_layout_segments_is_empty():
    gap = valid_v2_document()
    gap["tracks"][0]["clips"][0]["t1"] = 3.0
    messages = errors(gap)
    assert any("video clips leave a gap between 3 and 4" in m for m in messages)

    short = valid_v2_document()
    short["tracks"] = [short["tracks"][0]]
    short["tracks"][0]["clips"] = short["tracks"][0]["clips"][:1]
    messages = errors(short)
    assert any("video clips end at 4, before duration (10)" in m for m in messages)

    empty = valid_v2_document()
    empty["tracks"] = []
    empty["scene"] = []
    assert any(
        "needs layout_segments or tracks to place visuals" in m for m in errors(empty)
    )


# --------------------------------------------------------------------------- #
# Transitions
# --------------------------------------------------------------------------- #


def test_cut_transitions_must_have_zero_duration_and_others_positive():
    doc = valid_v2_document()
    doc["transitions"][0]["type"] = "cut"
    assert (
        "$.transitions[0].dur: cut transitions must have dur 0 (got 0.5)" in errors(doc)
    )

    doc = valid_v2_document()
    doc["transitions"][0]["dur"] = 0
    messages = errors(doc)
    assert "$.transitions[0].dur: cross_dissolve transitions need a duration > 0 (got 0)" in messages


def test_transitions_must_be_ordered_and_non_overlapping():
    doc = valid_v2_document()
    doc["transitions"].append({"type": "wipe_left", "t": 4.2, "dur": 0.5})
    messages = errors(doc)
    assert any("overlaps transitions[0]" in m for m in messages)

    doc = valid_v2_document()
    doc["transitions"].append({"type": "wipe_left", "t": 3.0, "dur": 0.5})
    assert any("transitions must be ordered by time" in m for m in errors(doc))


def test_transition_spans_stay_inside_the_clip():
    doc = valid_v2_document()
    doc["transitions"][0]["t"] = 9.9
    messages = errors(doc)
    assert any("span [9.65, 10.15] is outside [0, 10]" in m for m in messages)


def test_transition_clip_references_must_resolve():
    doc = valid_v2_document()
    doc["transitions"][0]["before_id"] = "ghost"
    messages = errors(doc)
    assert (
        "$.transitions[0].before_id: 'ghost' does not match any track clip id" in messages
    )


# --------------------------------------------------------------------------- #
# Audio cues
# --------------------------------------------------------------------------- #


def test_audio_cues_stay_inside_the_clip_and_keep_fades_within_the_cue():
    doc = valid_v2_document()
    doc["audio_cues"][1]["t0"] = 9.8
    doc["audio_cues"][1]["dur"] = 0.5
    assert any("cue ends at 10.3, past duration (10)" in m for m in errors(doc))

    doc = valid_v2_document()
    doc["audio_cues"][1]["fade_in"] = 0.4
    doc["audio_cues"][1]["fade_out"] = 0.4
    messages = errors(doc)
    assert any("fade_in + fade_out (0.8) must be <= dur (0.5)" in m for m in messages)


def test_audio_cue_ids_must_be_unique_and_ordered():
    doc = valid_v2_document()
    doc["audio_cues"][1]["id"] = "bed_music"
    assert any("audio cue ids must be unique" in m for m in errors(doc))

    doc = valid_v2_document()
    doc["audio_cues"] = list(reversed(doc["audio_cues"]))
    assert any("audio_cues must be ordered by start time" in m for m in errors(doc))


# --------------------------------------------------------------------------- #
# Deterministic (frame-aligned) timestamps
# --------------------------------------------------------------------------- #


def test_v2_timestamps_must_sit_on_the_frame_grid():
    doc = valid_v2_document()
    doc["tracks"][0]["clips"][0]["t0"] = 0.02
    messages = errors(doc)
    assert any(
        "$.tracks[0].clips[0].t0: 0.02 is not on the 30fps frame grid" in m
        for m in messages
    )
    assert any(
        "V2 times must be frame-aligned for deterministic rendering" in m
        for m in messages
    )

    doc = valid_v2_document()
    doc["duration"] = 10.05
    assert any(
        "$.duration: 10.05 is not on the 30fps frame grid" in m for m in errors(doc)
    )

    doc = valid_v2_document()
    doc["transitions"][0]["dur"] = 0.02
    assert any(
        "$.transitions[0].dur: 0.02 is not on the 30fps frame grid" in m
        for m in errors(doc)
    )

    doc = valid_v2_document()
    doc["audio_cues"][1]["t0"] = 0.02
    assert any(
        "$.audio_cues[1].t0: 0.02 is not on the 30fps frame grid" in m
        for m in errors(doc)
    )


def test_frame_grid_follows_the_document_fps():
    doc = valid_v2_document()
    doc["fps"] = 60
    doc["audio_cues"][1]["t0"] = 0.025
    messages = errors(doc)
    assert any("not on the 60fps frame grid" in m for m in messages)

    # 1/30 is exactly two frames at 60fps.
    doc["audio_cues"][1]["t0"] = 1.0 / 30.0
    assert errors(doc) == []


# --------------------------------------------------------------------------- #
# composer.renderer_base (Renderer abstraction)
# --------------------------------------------------------------------------- #

from composer.renderer_base import (  # noqa: E402
    HyperFramesRenderer,
    LintResult,
    NullRenderer,
    Renderer,
    get_renderer,
    register_renderer,
)


class FakeRenderer(Renderer):
    name = "fake"

    def lint(self, project_dir, *, timeout=180.0):
        return LintResult(ok=True, info=["fake lint"])

    def render(
        self,
        project_dir,
        out_path=None,
        *,
        fps=None,
        quality="looks",
        timeout=1200.0,
        run_lint=True,
        workers=None,
    ):
        return RenderResult(ok=True, mp4_path=str(out_path or ""))

    def render_composed(self, compose_result, *, out_path=None, quality="looks"):
        return RenderResult(ok=True, mp4_path=str(out_path or ""))


def test_renderer_interface_is_abstract():
    with pytest.raises(TypeError):
        Renderer()  # type: ignore[abstract]
    fake = FakeRenderer()
    assert fake.name == "fake"
    assert fake.lint("proj").ok is True


def test_get_renderer_registry():
    renderer = get_renderer("hyperframes")
    assert isinstance(renderer, HyperFramesRenderer)
    assert renderer.name == "hyperframes"
    assert isinstance(get_renderer(" NULL "), NullRenderer)

    register_renderer("fake", FakeRenderer)
    assert isinstance(get_renderer("fake"), FakeRenderer)

    with pytest.raises(KeyError) as caught:
        get_renderer("nope")
    assert "unknown renderer" in str(caught.value)


def test_hyperframes_renderer_adapts_lint_payload(monkeypatch):
    def fake_lint(project_dir, *, timeout=180.0):
        assert timeout == 5.0
        return {
            "ok": False,
            "errors": ["boom"],
            "warnings": ["meh"],
            "info": ["fyi"],
            "command": ["hyperframes", "lint"],
            "raw": {"errorCount": 1},
        }

    monkeypatch.setattr(RENDER_MODULE, "lint", fake_lint)
    result = HyperFramesRenderer().lint("some/project", timeout=5.0)
    assert isinstance(result, LintResult)
    assert result.ok is False
    assert result.errors == ["boom"]
    assert result.warnings == ["meh"]
    assert result.info == ["fyi"]
    assert result.command == ["hyperframes", "lint"]
    assert result.raw == {"errorCount": 1}
    assert result.to_dict() == {
        "ok": False,
        "errors": ["boom"],
        "warnings": ["meh"],
        "info": ["fyi"],
    }


def test_hyperframes_renderer_delegates_render(monkeypatch):
    seen = {}

    def fake_render(
        project_dir,
        out_path=None,
        *,
        fps=None,
        quality="looks",
        timeout=1200.0,
        run_lint=True,
        workers=None,
    ):
        seen.update(
            project=project_dir,
            out=out_path,
            fps=fps,
            quality=quality,
            run_lint=run_lint,
            workers=workers,
        )
        return RenderResult(ok=True, mp4_path=str(out_path))

    monkeypatch.setattr(RENDER_MODULE, "render", fake_render)
    result = HyperFramesRenderer().render(
        "proj", "out.mp4", fps=24, quality="draft", run_lint=False, workers=2
    )
    assert result.ok is True
    assert result.mp4_path == "out.mp4"
    assert seen == {
        "project": "proj",
        "out": "out.mp4",
        "fps": 24,
        "quality": "draft",
        "run_lint": False,
        "workers": 2,
    }


def test_hyperframes_renderer_delegates_render_composed(monkeypatch):
    seen = {}

    def fake_render_and_persist(compose_result, *, out_path=None, quality="looks"):
        seen.update(compose=compose_result, out=out_path, quality=quality)
        return RenderResult(ok=True, mp4_path=str(out_path))

    monkeypatch.setattr(RENDER_MODULE, "render_and_persist", fake_render_and_persist)
    marker = object()
    result = HyperFramesRenderer().render_composed(
        marker, out_path="x.mp4", quality="draft"
    )
    assert result.ok is True
    assert seen == {"compose": marker, "out": "x.mp4", "quality": "draft"}


def test_null_renderer_never_renders():
    renderer = NullRenderer()
    assert renderer.lint("proj").ok is True
    result = renderer.render("proj", "out.mp4")
    assert result.ok is False
    assert "null renderer" in result.error
    assert renderer.render_composed(object()).ok is False
