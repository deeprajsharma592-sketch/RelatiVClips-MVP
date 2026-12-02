"""Exclusive caption identity: copy, emphasis, visual uniqueness, validation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts.caption_identity import (
    apply_to_document,
    audit_document,
    build_captions,
    exclusive_captions,
    load_profile,
    visual_identity,
)

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "caption_identity.py"


def _transcript() -> dict:
    tokens = [
        ("um", 0.00, 0.18),
        ("this", 0.18, 0.34),
        ("is", 0.34, 0.46),
        ("actually", 0.46, 0.75),
        ("$42K", 0.75, 1.10),
        ("revenue", 1.10, 1.55),
        ("in", 1.55, 1.65),
        ("30", 1.65, 1.85),
        ("days", 1.85, 2.10),
        ("you", 2.20, 2.30),
        ("know", 2.30, 2.45),
        ("the", 2.60, 2.70),
        ("truth", 2.70, 2.95),
        ("is", 2.95, 3.05),
    ]
    return {"words": [{"word": word, "start": t0, "end": t1} for word, t0, t1 in tokens]}


def _document() -> dict:
    return {
        "clip_id": "exclusive-demo",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 3.2,
        "source": {"path": "missing.mp4", "sha256": "a" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 3.2,
                "type": "single_face",
                "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]}],
            }
        ],
        "captions": [
            {
                "t0": 0.0,
                "t1": 3.2,
                "words": [
                    {"w": "um", "t0": 0.0, "t1": 0.2},
                    {"w": "this", "t0": 0.2, "t1": 0.5},
                    {"w": "thing", "t0": 0.5, "t1": 1.0},
                ],
                "emphasis": [2],
                "anim": "pop",
                "style": "p1",
            }
        ],
        "fx": [],
        "sfx": [],
    }


def test_filler_is_removed_and_emphasis_is_specific():
    captions = build_captions(
        [
            {"w": word, "t0": start, "t1": end}
            for word, start, end in [
                ("um", 0.0, 0.2),
                ("this", 0.2, 0.4),
                ("is", 0.4, 0.55),
                ("actually", 0.55, 0.8),
                ("$42K", 0.8, 1.15),
                ("revenue", 1.15, 1.6),
            ]
        ],
        duration=2.0,
        clip_id="clip-a",
        style="p1",
        profile=load_profile(),
    )
    text = " ".join(word["w"] for caption in captions for word in caption["words"]).lower()
    assert "um" not in text.split()
    assert "actually" not in text.split()
    emphasis = [caption["words"][index]["w"] for caption in captions for index in caption["emphasis"]]
    assert "$42K" in emphasis or "revenue" in emphasis
    assert all("this" not in term.lower() for term in emphasis)


def test_generic_hype_is_never_emphasised():
    captions = build_captions(
        [
            {"w": "wait", "t0": 0.0, "t1": 0.3},
            {"w": "for", "t0": 0.3, "t1": 0.5},
            {"w": "it", "t0": 0.5, "t1": 0.8},
            {"w": "here", "t0": 0.9, "t1": 1.1},
            {"w": "is", "t0": 1.1, "t1": 1.2},
            {"w": "the", "t0": 1.2, "t1": 1.3},
            {"w": "truth", "t0": 1.3, "t1": 1.6},
        ],
        duration=2.0,
        clip_id="generic",
        style="p1",
        profile=load_profile(),
    )
    emphasis = [caption["words"][index]["w"].lower() for caption in captions for index in caption["emphasis"]]
    assert not set(emphasis) & {"wait", "it", "truth"}


def test_visual_identity_is_deterministic_and_clip_specific():
    profile = load_profile()
    first = visual_identity("clip-a", "same transcript", profile)
    again = visual_identity("clip-a", "same transcript", profile)
    other = visual_identity("clip-b", "same transcript", profile)
    assert first == again
    assert first["identity"]["fingerprint"] != other["identity"]["fingerprint"]
    assert first["overrides"]["emphasis"]["colors"][0].startswith("#")
    assert 60 <= first["identity"]["y_center_pct"] <= 68


def test_apply_writes_schema_safe_overrides_and_audits_clean_copy():
    from schemas.edit import validate_edit_document

    profile = load_profile()
    result, audit = apply_to_document(_document(), transcript=_transcript(), profile=profile)
    assert validate_edit_document(result) == []
    assert result["style"] == "p1"
    assert result["captions"]
    assert all("um" not in [word["w"] for word in caption["words"]] for caption in result["captions"])
    identity = result["meta"]["style_overrides"]["caption_identity"]
    assert identity["profile"] == "exclusive"
    assert len(identity["fingerprint"]) == 12
    assert identity["audit"]["caption_count"] == len(result["captions"])
    assert audit["passed"] is True


def test_audit_catches_filler_and_generic_emphasis():
    document = _document()
    audit = audit_document(document, load_profile())
    assert audit["passed"] is False
    assert "um" in audit["filler_hits"]
    assert "thing" in audit["generic_emphasis"]


def test_provider_matches_edit_stage_contract():
    class Clip:
        clip_id = "provider-clip"
        duration = 3.2

    captions = exclusive_captions(Clip(), _transcript(), "p1")
    assert captions
    assert all(caption["style"] == "p1" for caption in captions)
    assert all(caption["t1"] > caption["t0"] for caption in captions)


def test_cli_writes_an_exclusive_document(tmp_path):
    document = tmp_path / "edit.json"
    transcript = tmp_path / "transcript.json"
    document.write_text(json.dumps(_document()))
    transcript.write_text(json.dumps(_transcript()))
    output = tmp_path / "edit.exclusive.json"
    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "--edit-json",
            str(document),
            "--transcript",
            str(transcript),
            "--out",
            str(output),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert output.is_file()
    written = json.loads(output.read_text())
    assert written["meta"]["style_overrides"]["caption_identity"]["fingerprint"]
