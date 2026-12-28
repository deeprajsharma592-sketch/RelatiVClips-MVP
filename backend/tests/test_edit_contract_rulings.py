"""Contract rulings from docs/EDIT-PIVOT.md §3.2–§3.3.

Pins the shared Edit schema decisions before either renderer or frontend
depends on them:

- EditDocument V2 is a superset of V1 and carries ``matte_ranges``/``hero_text``.
- ``Track.band`` is explicit; legacy docs default by track kind, never node kind.
- FPS is bounded at 120 in both schema versions.
- Backdrop approval requires an accepted, enabled matte covering the whole span
  (union of accepted ranges, no gaps).
"""

from __future__ import annotations

from backend.pipeline.graphics_catalog import (
    BACKDROP_KIND,
    matte_covering,
    validate_graphic_choice,
)
from schemas.edit import (
    EDIT_SCHEMA_VERSION_V2,
    TRACK_BANDS,
    EditDocument,
    EditDocumentV2,
    Track,
    edit_document_json_schema,
    edit_document_v2_json_schema,
    parse_edit_document,
    validate_edit_document,
)

HASH = "a" * 64
SAFE = (0.06, 0.10, 0.88, 0.80)
# A head that clears bd_word_behind's bottom copy band.
HEAD = (0.28, 0.08, 0.44, 0.48)


def _v1_document() -> dict:
    return {
        "clip_id": "rule_v1",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 12.0,
        "source": {"path": "source.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 12.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "captions": [],
        "meta": {"schema_version": "1.0.0"},
    }


def _v2_document() -> dict:
    doc = _v1_document()
    doc["clip_id"] = "rule_v2"
    doc["meta"]["schema_version"] = EDIT_SCHEMA_VERSION_V2
    doc["tracks"] = [
        {
            "id": "source",
            "kind": "video",
            "clips": [{"id": "source_clip", "t0": 0.0, "t1": 12.0, "node_ids": ["source_node"]}],
        }
    ]
    doc["scene"] = [
        {
            "id": "source_node",
            "kind": "video",
            "t0": 0.0,
            "t1": 12.0,
            "src": "source.mp4",
        }
    ]
    return doc


def _matte(t0: float, t1: float, *, enabled: bool = True, accepted: bool = True) -> dict:
    return {
        "t0": t0,
        "t1": t1,
        "enabled": enabled,
        "cutout_path": "cutout_0.webm",
        "qc": {"accepted": accepted},
    }


def _hero(t0: float, t1: float) -> dict:
    return {"t0": t0, "t1": t1, "word": "PROOF", "anim": "slam_scale", "enabled": True}


def test_cache_pipeline_version_default_matches_stage_runner(monkeypatch):
    from backend.pipeline import edit_cache, edit_stages

    monkeypatch.delenv("EDIT_PIPELINE_VERSION", raising=False)
    assert edit_cache.DEFAULT_PIPELINE_VERSION == "edit-v2-curated"
    assert edit_cache._pipeline_version() == edit_stages.PIPELINE_VERSION
    monkeypatch.setenv("EDIT_PIPELINE_VERSION", "custom-version")
    assert edit_cache._pipeline_version() == "custom-version"


def test_fps_cap_is_120_in_v1_and_v2_schema():
    for builder in (_v1_document, _v2_document):
        doc = builder()
        doc["fps"] = 120
        assert validate_edit_document(doc) == [], builder.__name__

        doc["fps"] = 121
        errors = validate_edit_document(doc)
        assert any("$.fps: must be <= 120" in error for error in errors), errors

    assert edit_document_json_schema()["properties"]["fps"]["maximum"] == 120
    assert edit_document_v2_json_schema()["properties"]["fps"]["maximum"] == 120


def test_v2_is_a_superset_and_carries_matte_and_hero_unchanged():
    doc = _v2_document()
    doc["matte_ranges"] = [_matte(2.0, 3.0), _matte(3.0, 4.0)]
    doc["hero_text"] = [_hero(2.0, 3.0), _hero(3.0, 4.0)]

    errors = validate_edit_document(doc)
    assert errors == []
    parsed = parse_edit_document(doc)
    assert isinstance(parsed, EditDocumentV2)
    dumped = parsed.model_dump(mode="json")
    assert dumped["matte_ranges"][0]["t0"] == 2.0
    assert dumped["matte_ranges"][0]["t1"] == 3.0
    assert dumped["matte_ranges"][0]["cutout_path"] == "cutout_0.webm"
    assert dumped["matte_ranges"][0]["qc"]["accepted"] is True
    assert dumped["hero_text"][0]["word"] == "PROOF"
    assert dumped["hero_text"][0]["anim"] == "slam_scale"
    assert dumped["hero_text"][0]["t0"] == 2.0

    schema = edit_document_v2_json_schema()
    assert "matte_ranges" in schema["properties"]
    assert "hero_text" in schema["properties"]
    assert "MatteRange" in schema["$defs"]
    assert "HeroText" in schema["$defs"]


def test_v2_applies_v1_matte_and_hero_gates():
    doc = _v2_document()
    doc["matte_ranges"] = [_matte(2.0, 3.0, accepted=False)]
    messages = validate_edit_document(doc)
    assert any("$.matte_ranges[0].qc.accepted" in message for message in messages)

    doc = _v2_document()
    doc["hero_text"] = [_hero(2.0, 3.0)]
    doc["layout_segments"][0]["type"] = "blur_fit"
    messages = validate_edit_document(doc)
    assert any("enabled hero text requires single_face layout coverage" in m for m in messages)

    # Malformed carried fields are still rejected structurally on V2.
    structural = _v2_document()
    structural["hero_text"] = [{"t0": 2.0, "t1": 3.0, "word": "PROOF"}]
    assert any("$.hero_text[0].anim" in m for m in validate_edit_document(structural))


def test_track_band_accepts_six_semantic_values_and_rejects_others():
    assert TRACK_BANDS == (
        "background",
        "graphics",
        "person",
        "text",
        "overlay",
        "captions",
    )
    for band in TRACK_BANDS:
        track = Track(id="track", kind="overlay", band=band)
        assert track.band == band

    doc = _v2_document()
    doc["tracks"][0]["band"] = "foreground"
    errors = validate_edit_document(doc)
    assert any("$.tracks[0].band" in message for message in errors), errors

    schema = edit_document_v2_json_schema()
    band_schema = schema["$defs"]["Track"]["properties"]["band"]
    assert band_schema["enum"] == list(TRACK_BANDS)


def test_legacy_tracks_default_band_by_kind_not_node_kind():
    assert Track(id="v", kind="video").band == "background"
    assert Track(id="o", kind="overlay").band == "graphics"
    assert Track(id="t", kind="text").band == "captions"
    assert Track(id="a", kind="audio").band == "graphics"

    # An overlay track holding a video node must not be silently promoted to
    # the person band by the old (track.kind, node.kind) inference.
    doc = _v2_document()
    doc["tracks"] = [
        {
            "id": "overlay_video",
            "kind": "overlay",
            "clips": [{"id": "clip", "t0": 0.0, "t1": 12.0, "node_ids": ["hero_video"]}],
        }
    ]
    doc["scene"] = [
        {
            "id": "hero_video",
            "kind": "video",
            "t0": 0.0,
            "t1": 12.0,
            "src": "hero.mp4",
        }
    ]
    parsed = parse_edit_document(doc)
    assert isinstance(parsed, EditDocumentV2)
    assert parsed.tracks[0].band == "graphics"

    # Explicit band wins even when the kinds would have derived something else.
    doc["tracks"][0]["band"] = "person"
    parsed = parse_edit_document(doc)
    assert parsed.tracks[0].band == "person"


def test_legacy_document_dump_includes_band_defaults():
    doc = _v2_document()
    # Legacy document has no band field on any track.
    assert "band" not in doc["tracks"][0]
    parsed = parse_edit_document(doc)
    dumped = parsed.model_dump(mode="json")
    assert dumped["tracks"][0]["band"] == "background"
    assert parsed.fps == 30
    assert isinstance(parse_edit_document(_v1_document()), EditDocument)


def _doc_with_mattes(*mattes: object) -> dict:
    return {"matte_ranges": list(mattes)}


def test_matte_covering_requires_union_coverage_of_whole_span():
    # cases.json backdrop vector in seconds at 30 fps: frames 60..180 = 2..6s.
    t0, t1 = 60 / 30, 180 / 30
    contiguous = _doc_with_mattes(_matte(2.0, 3.333333), _matte(3.333333, 6.0))
    assert matte_covering(contiguous, t0, t1) is True

    # One frame short leaves the last instant uncovered.
    short = _doc_with_mattes(_matte(2.0, 179 / 30))
    assert matte_covering(short, t0, t1) is False

    # A gap anywhere in the span fails.
    gapped = _doc_with_mattes(_matte(2.0, 3.0), _matte(3.1, 6.0))
    assert matte_covering(gapped, t0, t1) is False

    # Outer ranges clip to the requested span; extra coverage is harmless.
    wide = _doc_with_mattes(_matte(0.0, 6.0))
    assert matte_covering(wide, t0, t1) is True

    # Unsorted input is fine; coverage is evaluated by union, not order.
    unsorted = _doc_with_mattes(_matte(4.0, 6.0), _matte(2.0, 4.0))
    assert matte_covering(unsorted, t0, t1) is True

    assert matte_covering(_doc_with_mattes(), t0, t1) is False
    assert matte_covering(wide, t1, t0) is False
    assert matte_covering(wide, float("nan"), t1) is False
    assert matte_covering(wide, 2.0, 2.0) is False


def test_matte_covering_requires_enabled_and_literal_accepted_true():
    assert matte_covering(_doc_with_mattes(_matte(0.0, 6.0, enabled=False)), 0.0, 6.0) is False
    assert matte_covering(_doc_with_mattes(_matte(0.0, 6.0, accepted=False)), 0.0, 6.0) is False
    # A disabled accepted range cannot fill a gap in an enabled one.
    mixed = _doc_with_mattes(
        _matte(0.0, 3.0, accepted=True),
        _matte(3.0, 6.0, enabled=False, accepted=True),
    )
    assert matte_covering(mixed, 0.0, 6.0) is False
    # Truthy coercion must not approve a matte.
    for accepted in (1, "true", [1]):
        bad = {"matte_ranges": [{"t0": 0.0, "t1": 6.0, "enabled": True, "qc": {"accepted": accepted}}]}
        assert matte_covering(bad, 0.0, 6.0) is False, accepted
    # Models work as well as raw mappings.
    model = parse_edit_document(_v1_document())
    assert model is not None
    assert matte_covering({"matte_ranges": [{"t0": 0.0, "t1": 6.0, "enabled": False}]}, 0.0, 6.0) is False


def test_gate_uses_whole_span_matte_when_doc_or_ranges_are_supplied():
    # Full accepted coverage: backdrop allowed (copy clears the head).
    doc = _doc_with_mattes(_matte(2.0, 6.0))
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None, doc=doc, t0=2.0, t1=6.0
    ) == (True, None)

    # Partial coverage refused even though "a matte exists somewhere".
    partial = _doc_with_mattes(_matte(2.0, 5.0))
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None, doc=partial, t0=2.0, t1=6.0
    ) == (False, "matte_required")

    # Raw ranges list is equivalent to a document.
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None,
        matte_ranges=[_matte(2.0, 4.0), _matte(4.0, 6.0)], t0=2.0, t1=6.0,
    ) == (True, None)
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None,
        matte_ranges=[_matte(2.0, 4.0), _matte(4.1, 6.0)], t0=2.0, t1=6.0,
    ) == (False, "matte_required")

    # Missing span or an explicit denial fails closed.
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None, doc=doc
    ) == (False, "matte_required")
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None,
        doc=doc, t0=2.0, t1=6.0, matte_accepted=False,
    ) == (False, "matte_required")

    # Copy still cannot land on the tracked face.
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, (0.12, 0.16, 0.76, 0.66), SAFE, None,
        doc=doc, t0=2.0, t1=6.0,
    ) == (False, "copy_overlaps_face")

    # Legacy proxy callers keep working unchanged.
    assert validate_graphic_choice(
        "bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None
    ) == (True, None)
    assert validate_graphic_choice(
        "bd_brand_wash", BACKDROP_KIND, HEAD, SAFE, None, matte_accepted=False
    ) == (False, "matte_required")
