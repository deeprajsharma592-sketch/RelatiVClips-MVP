"""Offline fixtures for panel identity, timing and scene protection."""

import pytest

from framing.layout_engine import _classify, build_edit_segments
from framing.speaker_layout import SpeakerFocus


def _fixture(voice, duration=8):
    tracks = [
        dict(track_id=tid, identity_id=tid, panel_label=label, shot_id=0,
             start_s=0, end_s=duration, samples=[
                 dict(t=i/8, box=[x, 140, 48, 48], mouth=.1 if voice(i/8) == label else .005)
                 for i in range(duration*8 + 1)])
        for tid, label, x in [(9, "P2", 55), (4, "P3", 285), (7, "P1", 520)]
    ]
    frames = [dict(t=i/20, speaker=voice(i/20), confidence=.8, diarized=True)
              for i in range(duration*20)]
    return tracks, frames


def _plan(tracks, frames, hint=None):
    result = build_edit_segments(
        tracks, [dict(shot_id=0, start_s=0, end_s=8)], 640, 360, 24, {},
        speech_frames=frames, content_hints={"by_shot": {0: hint or {}}},
    )
    return [item["segment"] for item in result["planned"]]


def test_featured_slot_switches_without_changing_the_cast():
    tracks, frames = _fixture(lambda t: "P1" if t < 3 else "P3")
    segments = _plan(tracks, frames)
    assert [(s.reason, s.track_ids) for s in segments] == [
        ("speaker_group", [7, 9, 4]), ("speaker_group", [4, 9, 7])]
    assert 3.5 <= segments[1].t0 <= 4
    assert segments[0].t1 == segments[1].t0


def test_neutral_geometry_returns_even_when_featured_order_was_left_to_right():
    tracks, frames = _fixture(lambda t: "P2" if t < 3 else "silence")
    segments = _plan(tracks, frames)
    assert [s.reason for s in segments] == ["speaker_group", "group"]
    assert segments[0].track_ids == segments[1].track_ids == [9, 4, 7]


@pytest.mark.parametrize("case", ["short", "low", "tie", "wrong", "missing", "sparse", "duplicate"])
def test_ambiguous_evidence_is_neutral(case):
    tracks, frames = _fixture(lambda t: "P1")
    if case == "short":
        frames = frames[:10]
    if case == "low":
        for f in frames:
            f["confidence"] = .4
    if case == "tie":
        for sample in tracks[0]["samples"]:
            sample["mouth"] = .1
    if case == "wrong":
        for f in frames:
            f["speaker"] = "P3"
    if case == "missing":
        frames = []
    if case == "sparse":
        frames = frames[::10]
    if case == "duplicate":
        tracks[0]["panel_label"] = "P1"
    assert _classify(tracks, .8, 640, 360, {}, frames, None, []) == (
        "stack_n", [9, 4, 7], "group")


def test_hold_then_promote_and_release_on_disappearance():
    tracks, frames = _fixture(lambda t: "P1" if t < 1 else "P3")
    focus = SpeakerFocus(frames, 0, 8)
    assert focus.update(tracks, 0) == 7
    assert focus.update(tracks, 1.9) == 7
    assert focus.update(tracks, 2.1) == 4
    assert focus.update(tracks[::2], 2.2) is None


def test_two_people_follow_a_confirmed_switch():
    tracks, frames = _fixture(lambda t: "P1" if t < 3 else "P2")
    assert [s.track_ids for s in _plan(tracks[::2], frames)] == [[7, 9], [9, 7]]


@pytest.mark.parametrize("key", ["preserve_scene", "preserve_collage"])
def test_preservation_precedes_speech_and_inset_crop(key):
    tracks, frames = _fixture(lambda t: "P1")
    hint = {key: True, "center_content_box_norm": [.2, 0, .6, 1]}
    if key == "preserve_collage":
        hint.update(analyze_hosts=True, context=True)
    seg, = _plan(tracks, frames, hint)
    assert (seg.type, seg.reason, seg.track_ids, seg.content_box_norm) == (
        "blur_fit", "preserve_scene", [], None)


def test_s4_motion_only_requires_stronger_confidence_than_diarization():
    tracks, frames = _fixture(lambda t: "P1")
    for frame in frames:
        frame.update(diarized=False, confidence=.65)
    assert SpeakerFocus(frames, 0, 8).update(tracks, 1) is None
    for frame in frames:
        frame.update(diarized=True)
    assert SpeakerFocus(frames, 0, 8).update(tracks, 1) == 7


def test_conversation_selects_speaker_first_even_with_previous_pair():
    tracks, frames = _fixture(lambda t: "P1")
    kind, ids, reason = _classify(tracks, 1, 640, 360, {}, frames, "stack_2", [9, 4],
                                  {"mode": "conversation"})
    assert (kind, reason) == ("stack_2", "explicit_conversation")
    assert ids[0] == 7


def test_shot_boundary_excludes_previous_speech_for_reused_panel_label():
    tracks, frames = _fixture(lambda t: "P1")
    assert SpeakerFocus(frames[:80], 4, 8).update(tracks, 4.1) is None
