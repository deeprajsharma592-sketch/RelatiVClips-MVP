"""Submit-time tests for the graphics catalog parity layer.

Charter: docs/EDIT-PIVOT.md §3.1 (layer law). The law that must hold *before* a
render is queued:

- an overlay may never overlap the mouth box (hard fail);
- a backdrop is exempt from the mouth box because the matte restores the face,
  but requires an accepted matte range, and its copy may not land on a face;
- an unknown graphic id is a hard error naming the valid ids.

These tests read the same JSON snapshot the renderer writes, so they fail if the
TypeScript catalog and the Python side ever drift.
"""

from __future__ import annotations

import json

import pytest

from backend.pipeline.graphics_catalog import (
    BACKDROP_KIND,
    ID_PATTERN,
    OVERLAY_KIND,
    SNAPSHOT_PATH,
    CatalogSnapshotInvalid,
    UnknownGraphic,
    catalog_entries,
    load_catalog,
    mouth_box_for_face,
    resolve_spec,
    spec_class,
    spec_ids,
    validate_graphic_choice,
    validate_snapshot,
)

# The same 9:16 platform safe area the TypeScript tests use.
SAFE = (0.06, 0.10, 0.88, 0.80)
# A head that clears the bottom copy band: a framing a backdrop can serve.
HEAD = (0.28, 0.08, 0.44, 0.48)
# A typical tracked talking head: chin near 82% of the frame.
WIDE_FACE = (0.12, 0.16, 0.76, 0.66)
# The whole canvas as a mouth box.
FULL = (0.0, 0.0, 1.0, 1.0)


def _write_snapshot(tmp_path, mutate):
    """Copy the real snapshot, mutate it, and write it somewhere temporary."""
    data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    mutate(data)
    target = tmp_path / "catalog.json"
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def test_snapshot_loads_and_validates():
    assert SNAPSHOT_PATH.exists(), "run node scripts/catalog-json.mjs"

    snapshot = load_catalog()
    assert validate_snapshot(snapshot) == []

    overlay = snapshot["classes"][OVERLAY_KIND]
    backdrop = snapshot["classes"][BACKDROP_KIND]
    assert overlay["count"] == 12
    assert backdrop["count"] == 6
    assert len(overlay["ids"]) == 12
    assert len(backdrop["ids"]) == 6

    # Stable order and one id grammar across both classes.
    assert snapshot["ids"] == sorted(snapshot["ids"])
    assert snapshot["ids"] == sorted(overlay["ids"] + backdrop["ids"])
    for spec_id in snapshot["ids"]:
        assert ID_PATTERN.match(spec_id), spec_id

    # The charter's class law is visible in the data.
    for spec_id in backdrop["ids"]:
        assert backdrop["specs"][spec_id]["requiresMatte"] is True
        assert backdrop["specs"][spec_id]["kind"] == BACKDROP_KIND


def test_every_snapshot_id_resolves():
    snapshot = load_catalog()
    entries = catalog_entries(snapshot)
    assert set(entries) == set(snapshot["ids"])

    for spec_id in spec_ids(snapshot):
        entry = resolve_spec(spec_id, snapshot)
        assert entry["spec"]["id"] == spec_id
        assert spec_class(spec_id, snapshot) == entry["kind"]
        assert entry["kind"] in (OVERLAY_KIND, BACKDROP_KIND)


def test_unknown_id_is_a_hard_error_naming_valid_ids():
    with pytest.raises(UnknownGraphic) as caught:
        validate_graphic_choice("gfx_not_a_thing", OVERLAY_KIND, None, SAFE, None)

    message = str(caught.value)
    assert "gfx_not_a_thing" in message
    # The error has to be actionable: it lists what may be chosen instead.
    assert "gfx_hook_card" in message
    assert "bd_brand_wash" in message
    assert len(spec_ids()) == 18


def test_overlay_choice_is_rejected_over_the_mouth_box():
    # A mouth box covering the frame blocks every anchor and every fallback.
    ok, reason = validate_graphic_choice("gfx_quote_card", OVERLAY_KIND, WIDE_FACE, SAFE, FULL)
    assert ok is False
    assert reason == "overlaps_mouth_box"

    # A face whose mouth box fills the safe area blocks the banded overlays too.
    big_mouth = (0.0, 0.05, 1.0, 0.9)
    for spec_id in ("gfx_lower_third", "gfx_progress_bar", "gfx_quote_card"):
        assert validate_graphic_choice(
            spec_id, OVERLAY_KIND, WIDE_FACE, SAFE, big_mouth
        ) == (False, "overlaps_mouth_box"), spec_id

    # The same overlay in a normal framing is legal.
    assert validate_graphic_choice("gfx_lower_third", OVERLAY_KIND, WIDE_FACE, SAFE, None) == (
        True,
        None,
    )


def test_backdrop_choice_is_exempt_from_the_mouth_box():
    # FULL mouth box: the overlay above failed here, the backdrop must not. The
    # matte puts the face back on top of the plate.
    for spec_id in ("bd_chapter_plate", "bd_word_behind", "bd_focus_dim"):
        assert validate_graphic_choice(spec_id, BACKDROP_KIND, HEAD, SAFE, FULL) == (
            True,
            None,
        ), spec_id


def test_backdrop_without_an_accepted_matte_is_rejected():
    # No tracked face at all: no matte range, so no plate over an uncut face.
    ok, reason = validate_graphic_choice("bd_brand_wash", BACKDROP_KIND, None, SAFE, None)
    assert (ok, reason) == (False, "matte_required")

    # A face exists but the range was disabled: still no plate.
    ok, reason = validate_graphic_choice(
        "bd_brand_wash", BACKDROP_KIND, WIDE_FACE, SAFE, None, matte_accepted=False
    )
    assert (ok, reason) == (False, "matte_required")


def test_backdrop_copy_may_not_land_on_the_face():
    # word_behind prints in the bottom band: safe for a high head, unsafe for a
    # head that fills the frame. The picker degrades to overlay-only.
    ok, reason = validate_graphic_choice("bd_word_behind", BACKDROP_KIND, HEAD, SAFE, None)
    assert (ok, reason) == (True, None)

    ok, reason = validate_graphic_choice("bd_word_behind", BACKDROP_KIND, WIDE_FACE, SAFE, None)
    assert (ok, reason) == (False, "copy_overlaps_face")


def test_class_claims_must_match_the_catalog():
    # Relabelling is how a caller would dodge either gate.
    ok, reason = validate_graphic_choice("gfx_hook_card", BACKDROP_KIND, WIDE_FACE, SAFE, None)
    assert (ok, reason) == (False, "kind_mismatch")

    ok, reason = validate_graphic_choice("bd_focus_dim", OVERLAY_KIND, WIDE_FACE, SAFE, FULL)
    assert (ok, reason) == (False, "kind_mismatch")

    ok, reason = validate_graphic_choice("gfx_hook_card", "plate", None, SAFE, None)
    assert (ok, reason) == (False, "unknown_kind")


def test_degenerate_and_malformed_boxes_are_rejected_not_raised():
    ok, reason = validate_graphic_choice("gfx_hook_card", OVERLAY_KIND, None, (0.5, 0.5, 0, 0), None)
    assert (ok, reason) == (False, "degenerate_safe_area")

    ok, reason = validate_graphic_choice("gfx_hook_card", OVERLAY_KIND, None, "nonsense", None)
    assert (ok, reason) == (False, "invalid_safe_area")

    ok, reason = validate_graphic_choice(
        "gfx_hook_card", OVERLAY_KIND, None, SAFE, (0.1, 0.2, float("nan"), 0.3)
    )
    assert (ok, reason) == (False, "invalid_mouth_box")


def test_mapping_boxes_match_sequence_boxes():
    # Detectors pass dicts, the API passes tuples; both must agree.
    as_mapping = validate_graphic_choice(
        "bd_chapter_plate",
        BACKDROP_KIND,
        {"x": HEAD[0], "y": HEAD[1], "w": HEAD[2], "h": HEAD[3]},
        {"x": SAFE[0], "y": SAFE[1], "w": SAFE[2], "h": SAFE[3]},
        {"x": FULL[0], "y": FULL[1], "w": FULL[2], "h": FULL[3]},
    )
    assert as_mapping == (True, None)

    # And the derived mouth box stays inside the face, as in resolve.ts.
    mouth = mouth_box_for_face(WIDE_FACE)
    assert WIDE_FACE[0] <= mouth[0] and mouth[0] + mouth[2] <= WIDE_FACE[0] + WIDE_FACE[2]
    assert WIDE_FACE[1] <= mouth[1] and mouth[1] + mouth[3] <= WIDE_FACE[1] + WIDE_FACE[3]


def test_a_broken_snapshot_is_refused(tmp_path):
    def drop_matte_law(data):
        data["classes"][BACKDROP_KIND]["specs"]["bd_brand_wash"]["requiresMatte"] = False

    with pytest.raises(CatalogSnapshotInvalid):
        load_catalog(_write_snapshot(tmp_path, drop_matte_law))

    def cross_the_namespace(data):
        data["classes"][BACKDROP_KIND]["ids"].append("gfx_hook_card")

    with pytest.raises(CatalogSnapshotInvalid):
        load_catalog(_write_snapshot(tmp_path, cross_the_namespace))

    def break_grammar(data):
        data["classes"][OVERLAY_KIND]["ids"][0] = "not an id"

    with pytest.raises(CatalogSnapshotInvalid):
        load_catalog(_write_snapshot(tmp_path, break_grammar))

    # The live catalog keeps its copy in negative space (the sibling TS test
    # proves the geometry); a copy zone that escapes the safe area is a designer
    # bug the Python side reports as a rejection, not a traceback.
    snapshot = load_catalog()
    for entry in catalog_entries(snapshot).values():
        if entry["kind"] != BACKDROP_KIND:
            continue
        for zone in entry["spec"]["copyZones"]:
            rect = zone["rect"]
            assert rect["x"] >= SAFE[0] - 1e-9
            assert rect["y"] >= SAFE[1] - 1e-9
            assert rect["x"] + rect["w"] <= SAFE[0] + SAFE[2] + 1e-9
            assert rect["y"] + rect["h"] <= SAFE[1] + SAFE[3] + 1e-9
