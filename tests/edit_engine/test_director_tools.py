"""director_tools tests: the editing agent's function-calling tool layer.

Covers the registry (schemas, wire formats, dispatch safety), document
composition, timeline adjustments, revision patching, source analysis and the
asset library. Rendering tools are exercised through mocks — the real CLI is
covered by the slow render tests elsewhere.
"""

from __future__ import annotations

import importlib
import json
import math
import struct
import wave
from types import SimpleNamespace

import pytest

import director_tools as dt
from director_tools import registry
from director_tools.revision_tools import parse_path

RENDER_MODULE = importlib.import_module("composer.render")
EDIT_DOCUMENT_MODULE = importlib.import_module("composer.edit_document")
PLAYGROUND_HYPERFRAMES = importlib.import_module("director_playground.hyperframes")

HASH = "a" * 64
GROUPS = {"analysis", "assets", "composition", "timeline", "rendering", "revision"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def small_document(duration: float = 12.0, fps: int = 30) -> dict:
    """A minimal valid V2 document for timeline/revision tests (no files needed)."""
    return {
        "clip_id": "tool_test",
        "fps": fps,
        "size": [1080, 1920],
        "duration": duration,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "tracks": [
            {
                "id": "v1",
                "kind": "video",
                "clips": [
                    {"id": "c1", "t0": 0.0, "t1": 4.0, "node_ids": []},
                    {"id": "c2", "t0": 4.0, "t1": duration, "node_ids": []},
                ],
            }
        ],
        "scene": [],
        "transitions": [],
        "audio_cues": [],
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "2.0.0"},
    }


def write_test_wav(path, bursts=((0.5, 0.15), (1.5, 0.15), (2.5, 0.15)), sr=22050, duration=4.0):
    """A mono 16-bit WAV with sine bursts separated by silence."""
    total = int(duration * sr)
    loud = [False] * total
    for start, length in bursts:
        for index in range(int(start * sr), min(total, int((start + length) * sr))):
            loud[index] = True
    frames = bytearray()
    for index in range(total):
        sample = int(32000 * math.sin(2 * math.pi * 440 * index / sr)) if loud[index] else 0
        frames += struct.pack("<h", sample)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(bytes(frames))
    return path


# --------------------------------------------------------------------------- #
# Registry: specs, wire formats, dispatch
# --------------------------------------------------------------------------- #


def test_every_tool_spec_is_wellformed_and_implemented():
    names = [spec["name"] for spec in registry.TOOL_SPECS]
    assert len(names) == len(set(names))
    for spec in registry.TOOL_SPECS:
        assert spec["group"] in GROUPS, spec["name"]
        assert spec["description"].strip(), spec["name"]
        parameters = spec["parameters"]
        assert parameters["type"] == "object"
        assert isinstance(parameters["properties"], dict)
        assert isinstance(parameters.get("required", []), list)
        for required_key in parameters["required"]:
            assert required_key in parameters["properties"], spec["name"]
        assert spec["name"] in registry._IMPLEMENTATIONS
    assert set(names) == set(registry._IMPLEMENTATIONS)
    assert set(names) == set(dt.tool_names())


def test_wire_formats_for_openai_and_anthropic():
    openai = registry.openai_tools()
    anthropic = registry.anthropic_tools()
    assert len(openai) == len(anthropic) == len(registry.TOOL_SPECS)

    first = openai[0]
    assert first["type"] == "function"
    assert set(first["function"]) == {"name", "description", "parameters"}

    by_name = {item["name"]: item for item in anthropic}
    for spec in registry.TOOL_SPECS:
        assert by_name[spec["name"]]["input_schema"] == spec["parameters"]


def test_dispatch_unknown_tool_is_a_structured_error():
    result = dt.dispatch_tool("does_not_exist", {})
    assert result["ok"] is False
    assert "unknown tool" in result["error"]
    assert "inspect_source" in result["error"]  # names the alternatives


def test_dispatch_accepts_json_string_arguments():
    result = dt.dispatch_tool("find_beats", json.dumps({"path": "missing.wav"}))
    assert result["ok"] is False
    assert "not found" in result["error"]


def test_dispatch_bad_arguments_and_crashes_never_raise():
    for name in registry.tool_names():
        result = dt.dispatch_tool(name, {})
        assert isinstance(result, dict) and "ok" in result, name

    # add_scene_node with a non-mapping document crashes internally; dispatch
    # must turn that into data, not an exception.
    result = dt.dispatch_tool("add_scene_node", {"document": None, "node": {}})
    assert result["ok"] is False
    assert "error" in result

    # Non-JSON string arguments.
    result = dt.dispatch_tool("find_beats", "{not json")
    assert result["ok"] is False and "valid JSON" in result["error"]

    # Non-object JSON arguments.
    assert dt.dispatch_tool("find_beats", "[1,2]")["ok"] is False


# --------------------------------------------------------------------------- #
# Composition: create_document, scene nodes, captions, tracks
# --------------------------------------------------------------------------- #


def test_create_document_probes_and_validates_clean(sample_clip):
    result = dt.create_document("demo_01", str(sample_clip), style="hormozi")
    assert result["ok"] is True
    document = result["document"]
    assert document["meta"]["schema_version"] == "2.0.0"
    assert document["source"]["sha256"] and len(document["source"]["sha256"]) == 64
    assert document["duration"] > 0
    assert document["layout_segments"][0]["t1"] == document["duration"]
    assert document["tracks"][0]["kind"] == "video"
    assert result["validation_errors"] == []


def test_create_document_rejects_missing_source():
    result = dt.create_document("demo_01", "no/such/file.mp4")
    assert result["ok"] is False
    assert "not found" in result["error"]


def test_scene_nodes_add_update_remove(sample_clip):
    document = dt.create_document("demo_01", str(sample_clip))["document"]

    added = dt.add_scene_node(
        document,
        {
            "id": "title",
            "kind": "text",
            "t0": 0.5,
            "t1": 2.5,
            "text": "WAIT FOR IT",
            "transform": {"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.2},
        },
    )
    assert added["ok"] is True
    with_node = added["document"]

    # Duplicate ids and invalid payloads are rejected with precise errors.
    # Tools never mutate their input, so the duplicates are tested against the
    # updated copy that actually contains the node.
    assert "already exists" in dt.add_scene_node(with_node, {"id": "title", "kind": "text", "t0": 0, "t1": 1, "text": "x"})["error"]
    assert "requires src" in dt.add_scene_node(document, {"id": "v", "kind": "video", "t0": 0, "t1": 1})["error"]
    assert "requires text" in dt.add_scene_node(document, {"id": "t", "kind": "text", "t0": 0, "t1": 1})["error"]
    assert "kind must be one of" in dt.add_scene_node(document, {"id": "t", "kind": "laser", "t0": 0, "t1": 1})["error"]
    assert "t1 must be greater" in dt.add_scene_node(document, {"id": "t", "kind": "shape", "t0": 1, "t1": 1})["error"]

    # Update merges transform key-wise without touching other fields.
    updated = dt.update_scene_node(
        with_node, "title", {"transform": {"y": 0.3}, "text": "HOLD UP"}
    )
    assert updated["ok"] is True
    node = updated["document"]["scene"][0]
    assert node["text"] == "HOLD UP"
    assert node["transform"]["y"] == 0.3
    assert node["transform"]["x"] == 0.1  # merged, not replaced

    # replace: true swaps everything but the id.
    replaced = dt.update_scene_node(
        with_node, "title", {"kind": "shape", "t0": 0.0, "t1": 1.0}, replace=True
    )
    assert replaced["ok"] is True
    node = replaced["document"]["scene"][0]
    assert node["kind"] == "shape" and node["id"] == "title"
    assert "text" not in node

    # update preserves the input document (tools never mutate their argument).
    assert "scene" not in document or document["scene"] == []

    # Removal strips track-clip references too.
    with_clip = dt.add_track_clip(
        replaced["document"], track_id="v1", clip_id="c9", t0=0.0, t1=1.0, node_ids=["title"]
    )
    assert with_clip["ok"] is True
    removed = dt.remove_scene_node(with_clip["document"], "title")
    assert removed["ok"] is True and removed["stripped_references"] == 1
    assert removed["document"]["scene"] == []
    assert removed["document"]["tracks"][0]["clips"][-1]["node_ids"] == []
    assert "not found" in dt.remove_scene_node(removed["document"], "title")["error"]


def test_add_caption_auto_times_plain_strings(sample_clip):
    document = dt.create_document("demo_01", str(sample_clip))["document"]
    result = dt.add_caption(document, t0=0.5, t1=2.0, words=["wait", "for", "it"], emphasis=[2])
    assert result["ok"] is True
    caption = result["document"]["captions"][0]
    assert [w["w"] for w in caption["words"]] == ["wait", "for", "it"]
    assert caption["words"][0]["t0"] == pytest.approx(0.5)
    assert caption["words"][-1]["t1"] == pytest.approx(2.0)
    assert caption["emphasis"] == [2]
    assert result["validation_errors"] == []

    # Overlapping captions still apply but surface validator feedback.
    overlap = dt.add_caption(result["document"], t0=1.0, t1=3.0, words=["nope"])
    assert overlap["ok"] is True
    assert any("overlaps captions" in message for message in overlap["validation_errors"])

    assert dt.add_caption(document, t0=2.0, t1=1.0, words=["x"])["ok"] is False
    assert dt.add_caption(document, t0=0.0, t1=1.0, words=[])["ok"] is False

    # Explicit word timings pass through untouched.
    explicit = dt.add_caption(
        document,
        t0=3.0,
        t1=4.0,
        words=[{"w": "one", "t0": 3.0, "t1": 3.5}, {"w": "two", "t0": 3.5, "t1": 4.0}],
    )
    assert [w["t0"] for w in explicit["document"]["captions"][0]["words"]] == [3.0, 3.5]


def test_tracks_and_clips_reference_scene_nodes(sample_clip):
    document = dt.create_document("demo_01", str(sample_clip))["document"]

    assert "kind must be one of" in dt.add_track(document, track_id="x", kind="hologram")["error"]
    assert "already exists" in dt.add_track(document, track_id="v1", kind="video")["error"]

    overlay = dt.add_track(
        document,
        track_id="o1",
        kind="overlay",
        name="Popups",
        clips=[{"clip_id": "bad_ref", "t0": 0.0, "t1": 1.0, "node_ids": ["ghost"]}],
    )
    assert overlay["ok"] is False and "unknown scene nodes" in overlay["error"]

    node = dt.add_scene_node(
        document, {"id": "pop", "kind": "image", "t0": 0.0, "t1": 1.0, "src": "assets/pop.png"}
    )
    track = dt.add_track(
        node["document"],
        track_id="o1",
        kind="overlay",
        clips=[{"clip_id": "pop_clip", "t0": 0.02, "t1": 1.0, "node_ids": ["pop"]}],
    )
    assert track["ok"] is True
    clip = track["document"]["tracks"][-1]["clips"][0]
    assert clip["t0"] == pytest.approx(1 / 30)  # 0.02 snaps up to frame 1 at 30fps
    assert clip["node_ids"] == ["pop"]

    assert "already exists" in dt.add_track_clip(
        track["document"], track_id="o1", clip_id="pop_clip", t0=2.0, t1=3.0
    )["error"]
    assert "not found" in dt.add_track_clip(
        track["document"], track_id="nope", clip_id="c", t0=2.0, t1=3.0
    )["error"]
    assert "inside [0" in dt.add_track_clip(
        track["document"], track_id="o1", clip_id="c", t0=-1.0, t1=3.0
    )["error"]
    assert "greater than t0" in dt.add_track_clip(
        track["document"], track_id="o1", clip_id="c", t0=3.0, t1=3.0
    )["error"]


# --------------------------------------------------------------------------- #
# Timeline: clip timing, transitions, audio cues
# --------------------------------------------------------------------------- #


def test_move_clip_keeps_length_snaps_and_clamps():
    document = small_document()

    moved = dt.move_clip(document, clip_id="c1", new_t0=0.02)
    assert moved["ok"] is True
    assert moved["t0"] == pytest.approx(1 / 30)
    assert moved["t1"] == pytest.approx(4 + 1 / 30)

    shifted = dt.move_clip(document, clip_id="c1", delta_s=1.0)
    assert shifted["t0"] == 1.0 and shifted["t1"] == 5.0

    clamped = dt.move_clip(document, clip_id="c1", new_t0=11.0)
    assert clamped["ok"] is True
    assert (clamped["t0"], clamped["t1"]) == (8.0, 12.0)  # clamped into [0, duration]

    assert "exactly one" in dt.move_clip(document, clip_id="c1")["error"]
    assert "exactly one" in dt.move_clip(document, clip_id="c1", new_t0=1.0, delta_s=1.0)["error"]
    assert "not found" in dt.move_clip(document, clip_id="zz", new_t0=1.0)["error"]


def test_resize_clip_trims_and_validates():
    document = small_document()
    trimmed = dt.resize_clip(document, clip_id="c1", new_t0=1.0, new_t1=2.5)
    assert trimmed["ok"] is True
    assert trimmed["length_s"] == 1.5

    grid = dt.resize_clip(document, clip_id="c1", new_t1=4.016)
    assert grid["t1"] == pytest.approx(4.0)  # 4.016*30 = 120.48 -> frame 120

    assert "t1 > t0" in dt.resize_clip(document, clip_id="c1", new_t0=3.0, new_t1=3.0)["error"]
    assert "not found" in dt.resize_clip(document, clip_id="zz", new_t1=1.0)["error"]


def test_transitions_follow_the_contract():
    document = small_document()

    assert "dur 0" in dt.add_transition(document, type="cut", t=4.0, dur=0.4)["error"]
    assert "duration > 0" in dt.add_transition(document, type="cross_dissolve", t=4.0)["error"]
    assert "type must be one of" in dt.add_transition(document, type="iris", t=4.0)["error"]

    first = dt.add_transition(document, type="cross_dissolve", t=4.0, dur=0.5, before_id="c1", after_id="c2")
    assert first["ok"] is True
    assert first["validation_errors"] == []

    second = dt.add_transition(first["document"], type="fade_to_black", t=2.0, dur=0.51)
    assert second["ok"] is True
    # dur snapped to the grid (0.51 -> 0.5) and the list stays time-ordered.
    assert second["document"]["transitions"][0]["t"] == 2.0
    assert second["document"]["transitions"][0]["dur"] == pytest.approx(0.5)
    assert second["document"]["transitions"][1]["t"] == 4.0

    by_index = dt.remove_transition(second["document"], index=0)
    assert by_index["removed"]["type"] == "fade_to_black"
    by_time = dt.remove_transition(by_index["document"], t=4.0, type="cross_dissolve")
    assert by_time["document"]["transitions"] == []
    assert "out of range" in dt.remove_transition(document, index=5)["error"]
    assert "no transition" in dt.remove_transition(document, t=9.0)["error"]
    assert "index or t" in dt.remove_transition(document)["error"]


def test_audio_cues_order_dedupe_and_fades():
    document = small_document()

    first = dt.add_audio_cue(document, id="hit", kind="sfx", t0=0.5, dur=0.4)
    assert first["ok"] is True and first["validation_errors"] == []

    second = dt.add_audio_cue(first["document"], id="bed", kind="music", t0=0.2, dur=10.0, lufs=-18)
    assert [cue["id"] for cue in second["document"]["audio_cues"]] == ["bed", "hit"]  # ordered

    assert "duplicated" in dt.add_audio_cue(
        second["document"], id="hit", kind="sfx", t0=1.0, dur=0.4
    )["error"]
    assert "kind must be one of" in dt.add_audio_cue(
        document, id="x", kind="vinyl", t0=1.0, dur=0.4
    )["error"]
    assert "must be <= dur" in dt.add_audio_cue(
        document, id="x", kind="sfx", t0=1.0, dur=0.4, fade_in=0.3, fade_out=0.3
    )["error"]
    assert "dur must be > 0" in dt.add_audio_cue(document, id="x", kind="sfx", t0=1.0, dur=0.0)["error"]

    # An over-hanging cue applies but the validator feedback flags it.
    late = dt.add_audio_cue(document, id="late", kind="sfx", t0=11.9, dur=0.4)
    assert late["ok"] is True
    assert any("past duration" in message for message in late["validation_errors"])

    removed = dt.remove_audio_cue(second["document"], id="bed")
    assert removed["removed"]["id"] == "bed"
    assert "not found" in dt.remove_audio_cue(document, id="bed")["error"]


# --------------------------------------------------------------------------- #
# Revision: validate, read, patch
# --------------------------------------------------------------------------- #


def test_validate_document_returns_repair_ready_errors():
    document = small_document()
    assert dt.validate_document(document) == {"ok": True, "errors": [], "error_count": 0}

    broken = small_document()
    broken["audio_cues"] = [{"id": "x", "kind": "sfx", "t0": 0.0333, "dur": 0.4}]
    result = dt.validate_document(broken)
    assert result["ok"] is False
    assert any("not on the 30fps frame grid" in message for message in result["errors"])


def test_parse_path_matches_validator_paths():
    assert parse_path("$.scene[0].transform.x") == [
        ("key", "scene"),
        ("index", 0),
        ("key", "transform"),
        ("key", "x"),
    ]
    assert parse_path('$["weird key"][2]') == [("key", "weird key"), ("index", 2)]
    with pytest.raises(ValueError):
        parse_path("scene[0]")
    with pytest.raises(ValueError):
        parse_path("$.scene[0].")


def test_read_document_and_patch_ops_round_trip():
    document = small_document()

    whole = dt.read_document(document)
    assert whole["ok"] is True and whole["value"]["clip_id"] == "tool_test"

    node = dt.add_scene_node(
        document,
        {
            "id": "title",
            "kind": "text",
            "t0": 0.5,
            "t1": 2.5,
            "text": "WAIT",
            "transform": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.2},
        },
    )["document"]
    picked = dt.read_document(node, path="$.scene[0].transform.x")
    assert picked == {"ok": True, "path": "$.scene[0].transform.x", "value": 0.1}
    assert dt.read_document(node, path="$.scene[9].id")["ok"] is False

    # set / append / remove round trip.
    patched = dt.apply_patch(
        node,
        [
            {"op": "set", "path": "$.scene[0].transform.x", "value": 0.25},
            {"op": "append", "path": "$.scene", "value": {"id": "n2", "kind": "shape", "t0": 0.0, "t1": 1.0}},
            {"op": "set", "path": "$.scene[2]", "value": {"id": "n3", "kind": "shape", "t0": 1.0, "t1": 2.0}},
            {"op": "set", "path": "$.captions", "value": []},
            {"op": "remove", "path": "$.scene[1]"},
        ],
    )
    assert patched["ok"] is True
    assert [n["id"] for n in patched["document"]["scene"]] == ["title", "n3"]
    assert patched["document"]["scene"][0]["transform"]["x"] == 0.25
    assert len(patched["applied"]) == 5

    # The input document was never mutated.
    assert node["scene"][0]["transform"]["x"] == 0.1
    assert len(node["scene"]) == 1

    bad = [
        ("set without value", {"op": "set", "path": "$.duration"}),
        ("unknown op", {"op": "swap", "path": "$.duration", "value": 1}),
        ("bad path", {"op": "set", "path": "duration", "value": 1}),
        ("root", {"op": "set", "path": "$", "value": 1}),
        ("missing parent", {"op": "set", "path": "$.scene[0].ghost.x", "value": 1}),
        ("out of range", {"op": "set", "path": "$.scene[99]", "value": {}}),
        ("remove missing key", {"op": "remove", "path": "$.ghost"}),
        ("append to object", {"op": "append", "path": "$.duration", "value": 1}),
    ]
    for label, op in bad:
        result = dt.apply_patch(node, [op])
        assert result["ok"] is False, label


def test_patch_repair_loop_from_validator_messages():
    """The canonical loop: validate -> patch the reported $-paths -> validate."""
    document = small_document()
    broken = dt.apply_patch(document, [{"op": "set", "path": "$.duration", "value": 12.037}])
    assert broken["ok"] is True
    messages = broken["validation_errors"]
    assert any("not on the 30fps frame grid" in message for message in messages)
    assert any("must equal duration" in message for message in messages)

    fps = document["fps"]
    fixed_value = round(12.037 * fps) / fps
    fixed = dt.apply_patch(
        broken["document"],
        [
            {"op": "set", "path": "$.duration", "value": fixed_value},
            {"op": "set", "path": "$.layout_segments[0].t1", "value": fixed_value},
        ],
    )
    assert fixed["ok"] is True
    assert fixed["validation_errors"] == []


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #


def test_find_beats_finds_synth_bursts(tmp_path):
    wav = write_test_wav(tmp_path / "bursts.wav")
    result = dt.find_beats(str(wav), min_gap_s=0.4, include_energy=True)
    assert result["ok"] is True
    times = [beat["t"] for beat in result["beats"]]
    strengths = [beat["strength"] for beat in result["beats"]]
    assert len(times) == 3
    for expected in (0.5, 1.5, 2.5):
        assert min(abs(t - expected) for t in times) <= 0.1
    assert all(0.0 <= s <= 1.0 for s in strengths)
    assert result["energy"] and result["energy"][0]["t0"] == 0.0

    # Deterministic: same input, same beats.
    assert dt.find_beats(str(wav))["beats"] == result["beats"]


def test_find_beats_handles_quiet_and_missing_audio(tmp_path):
    silent = write_test_wav(tmp_path / "flat.wav", bursts=())
    flat = dt.find_beats(str(silent))
    assert flat["ok"] is True and flat["beats"] == []

    missing = dt.find_beats(str(tmp_path / "nope.wav"))
    assert missing["ok"] is False and "not found" in missing["error"]


def test_audio_overview_reports_loudness_and_energy(tmp_path):
    wav = write_test_wav(tmp_path / "bursts.wav")
    result = dt.audio_overview(str(wav), bucket_s=1.0)
    assert result["ok"] is True
    assert result["has_audio"] is True
    assert result["duration_s"] == pytest.approx(4.0, abs=0.05)
    assert isinstance(result["lufs"], float)
    assert len(result["energy"]) >= 3

    silent = write_test_wav(tmp_path / "nope.wav", bursts=())  # exists but no audio events
    overview = dt.audio_overview(str(silent))
    assert overview["ok"] is True and overview["lufs"] is not None


def test_inspect_source_and_extract_frame(sample_clip, tmp_path):
    probe = dt.inspect_source(str(sample_clip))
    assert probe["ok"] is True
    assert probe["duration_s"] == pytest.approx(5.0, abs=0.3)
    assert probe["has_video"] is True
    assert probe["width"] > 0 and probe["height"] > 0

    hashed = dt.inspect_source(str(sample_clip), include_sha256=True)
    assert len(hashed["sha256"]) == 64

    assert dt.inspect_source("no/such.mp4")["ok"] is False

    frame = dt.extract_frame(str(sample_clip), 1.0, out_path=str(tmp_path / "f.jpg"))
    assert frame["ok"] is True
    assert (tmp_path / "f.jpg").stat().st_size > 0
    assert dt.extract_frame(str(sample_clip), 99.0, out_path=str(tmp_path / "x.jpg"))["ok"] is False


# --------------------------------------------------------------------------- #
# Assets
# --------------------------------------------------------------------------- #


@pytest.fixture
def asset_env(tmp_path, monkeypatch):
    """Point the asset library at a throwaway dir seeded with one SFX."""
    assets = tmp_path / "assets"
    sfx_dir = assets / "sfx"
    sfx_dir.mkdir(parents=True)
    write_test_wav(sfx_dir / "whoosh_soft.wav", bursts=((0.0, 0.2),), duration=0.3)
    (assets / "manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "assets": [
                    {
                        "id": "whoosh_soft",
                        "type": "sfx",
                        "file": "sfx/whoosh_soft.wav",
                        "tags": ["transition", "hook"],
                        "license": "CC0",
                        "description": "Soft sweep.",
                    }
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("EDIT_ASSETS_DIR", str(assets))
    import engine_config

    engine_config.reset_settings_cache()
    yield assets
    engine_config.reset_settings_cache()


def test_search_assets_filters_by_query_type_and_tags(asset_env):
    result = dt.search_assets(query="sweep")
    assert result["ok"] is True and result["count"] == 1
    row = result["assets"][0]
    assert row["id"] == "whoosh_soft" and row["exists"] is True

    assert dt.search_assets(query="zzz")["count"] == 0
    assert dt.search_assets(type="popup")["count"] == 0
    assert dt.search_assets(tags=["transition"])["count"] == 1
    assert dt.search_assets(tags=["not-a-tag"])["count"] == 0


def test_register_asset_copies_and_updates_manifest(asset_env):
    source = write_test_wav(asset_env.parent / "new_hit.wav", bursts=((0.0, 0.1),), duration=0.2)
    result = dt.register_asset(
        str(source),
        asset_id="impact_new",
        type="sfx",
        tags=["impact"],
        license="owned",
        description="Test hit.",
    )
    assert result["ok"] is True
    assert result["file"] == "sfx/new_hit.wav"
    assert result["duration_s"] == pytest.approx(0.2, abs=0.05)

    # The new asset is searchable and the manifest row is complete.
    found = dt.search_assets(query="impact_new")["assets"][0]
    assert found["license"] == "owned" and found["exists"] is True
    assert found["duration_s"] == result["duration_s"]

    manifest = json.loads((asset_env / "manifest.json").read_text())
    rows = {row["id"]: row for row in manifest["assets"]}
    assert set(rows) == {"whoosh_soft", "impact_new"}
    assert rows["whoosh_soft"]["tags"] == ["transition", "hook"]  # untouched


def test_register_asset_validations(asset_env):
    missing = dt.register_asset("no/file.wav", asset_id="x", type="sfx", license="CC0")
    assert missing["ok"] is False and "not found" in missing["error"]

    dup = dt.register_asset(
        str(asset_env / "sfx" / "whoosh_soft.wav"),
        asset_id="whoosh_soft",
        type="sfx",
        license="CC0",
    )
    assert dup["ok"] is False and "already registered" in dup["error"]
    overwritten = dt.register_asset(
        str(asset_env / "sfx" / "whoosh_soft.wav"),
        asset_id="whoosh_soft",
        type="sfx",
        license="CC0",
        overwrite=True,
    )
    assert overwritten["ok"] is True

    assert "license is required" in dt.register_asset(
        str(asset_env / "sfx" / "whoosh_soft.wav"), asset_id="y", type="sfx"
    )["error"]
    assert "type must be one of" in dt.register_asset(
        str(asset_env / "sfx" / "whoosh_soft.wav"), asset_id="y", type="font", license="CC0"
    )["error"]
    assert "without spaces" in dt.register_asset(
        str(asset_env / "sfx" / "whoosh_soft.wav"), asset_id="two words", type="sfx", license="CC0"
    )["error"]


# --------------------------------------------------------------------------- #
# Rendering (mocked CLI)
# --------------------------------------------------------------------------- #


def test_build_project_delegates_to_the_composer(monkeypatch):
    seen = {}

    def fake_build(edit, style=None, video_path=None, *, out_dir=None, fps=None, duration_s=None):
        seen.update(edit=edit, style=style, video_path=video_path, out_dir=out_dir)
        return SimpleNamespace(
            ok=True,
            to_dict=lambda: {"ok": True, "project_dir": "p", "html_path": "p/index.html", "warnings": ["w"]},
        )

    monkeypatch.setattr(EDIT_DOCUMENT_MODULE, "build_edit_project", fake_build)
    document = small_document()
    result = dt.dispatch_tool(
        "build_project", {"document": document, "out_dir": "p", "style": "p2"}
    )
    assert result["ok"] is True
    assert result["warnings"] == ["w"]
    assert seen["edit"] is not None and seen["video_path"] == "data/fixtures/sample_5s.mp4"
    assert seen["style"] == "p2" and seen["out_dir"] == "p"


def test_lint_project_adapts_the_renderer_payload(monkeypatch):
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
    result = dt.dispatch_tool("lint_project", {"project_dir": "proj", "timeout": 5.0})
    assert result["ok"] is False
    assert result["errors"] == ["boom"] and result["warnings"] == ["meh"]
    assert result["project_dir"] == "proj"


def test_render_project_delegates_and_reports_failure(monkeypatch):
    seen = {}

    def fake_render(project_dir, out_path=None, *, fps=None, quality="looks",
                    timeout=1200.0, run_lint=True, workers=None):
        seen.update(project=project_dir, out=out_path, quality=quality, run_lint=run_lint)
        return RENDER_MODULE.RenderResult(ok=True, mp4_path=str(out_path))

    monkeypatch.setattr(RENDER_MODULE, "render", fake_render)
    result = dt.dispatch_tool(
        "render_project",
        {"project_dir": "proj", "out_path": "out.mp4", "quality": "draft", "run_lint": False},
    )
    assert result["ok"] is True and result["mp4_path"] == "out.mp4"
    assert seen == {"project": "proj", "out": "out.mp4", "quality": "draft", "run_lint": False}

    def failing_render(*args, **kwargs):
        return RENDER_MODULE.RenderResult(ok=False, error="encoder died")

    monkeypatch.setattr(RENDER_MODULE, "render", failing_render)
    failed = dt.dispatch_tool("render_project", {"project_dir": "proj"})
    assert failed["ok"] is False and failed["error"] == "encoder died"


def test_preview_frames_captures_or_rejects(monkeypatch):
    seen = {}

    def fake_snapshot(project, output_dir, *, at=None, frames=None, timeout=180.0, **_):
        seen.update(project=project, output=output_dir, at=at, frames=frames)
        return SimpleNamespace(
            ok=True,
            output_dir=output_dir,
            frames=[{"path": f"{output_dir}/f0.png", "time": 0.0}],
            contact_sheets=[],
            errors=[],
            error="",
            seconds=1.2,
        )

    monkeypatch.setattr(PLAYGROUND_HYPERFRAMES, "snapshot", fake_snapshot)
    result = dt.dispatch_tool(
        "preview_frames", {"project_dir": "proj", "at": [0.5, 2.0], "out_dir": "prev"}
    )
    assert result["ok"] is True
    assert result["frames"][0]["path"] == "prev/f0.png"
    assert seen["at"] == [0.5, 2.0] and seen["frames"] is None

    spaced = dt.dispatch_tool("preview_frames", {"project_dir": "proj", "frames": 6})
    assert spaced["ok"] is True and seen["frames"] == 6 and seen["at"] is None

    assert dt.dispatch_tool("preview_frames", {"project_dir": "proj", "frames": 0})["ok"] is False
