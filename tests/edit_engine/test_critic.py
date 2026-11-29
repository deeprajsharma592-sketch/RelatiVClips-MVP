"""Critic: schema, parse/retry, verdicts, the refine loop, and exception safety."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from critic import critique, run_critique_loop
from critic.critic import CritiqueResult, build_messages
from critic.schema import (
    ACTIONS,
    APPROVE_THRESHOLD,
    DEFECT_KINDS,
    MAX_INSTRUCTIONS,
    SCORE_KEYS,
    error_critique,
    normalize_critique,
    validate_critique,
    weighted_score,
)
from editor.llm import ScriptedClient


def _edl(clip_id: str = "demo_01", duration_s: float = 5.0) -> dict:
    return {
        "schema_version": "1.0.0",
        "clip_id": clip_id,
        "niche": "livestream_comedy",
        "effects": [
            {"id": "cap", "type": "caption_style", "start": 0.0, "end": duration_s, "params": {}},
            {"id": "zoom", "type": "zoom", "start": 1.0, "end": 1.6, "params": {}},
        ],
    }


def _critique(
    *,
    verdict: str = "approve",
    scores: dict | None = None,
    defects: list | None = None,
    instructions: list | None = None,
    note: str = "",
) -> dict:
    return {
        "verdict": verdict,
        "scores": scores or {"hook": 9, "story": 8, "readability": 9, "technical": 8},
        "defects": defects if defects is not None else [],
        "instructions": instructions if instructions is not None else [],
        "editor_note": note,
    }


def test_weighted_score_uses_frozen_weights():
    assert weighted_score({"hook": 10, "story": 10, "readability": 10, "technical": 10}) == 10.0
    assert weighted_score({"hook": 0, "story": 0, "readability": 0, "technical": 0}) == 0.0
    mixed = weighted_score({"hook": 10, "story": 5, "readability": 5, "technical": 5})
    assert mixed == pytest.approx(0.3 * 10 + 0.3 * 5 + 0.2 * 5 + 0.2 * 5)


def test_valid_approve_passes_the_validator():
    assert validate_critique(_critique()) == []


def test_approve_with_blocker_or_low_score_is_rejected_by_the_validator():
    blocker = {
        "ts": 1.2,
        "kind": "stacking",
        "severity": "blocker",
        "evidence": "the same person is painted in both panels at 1.2s",
        "fix": "collapse the stack to a portrait crop",
    }
    errors = validate_critique(_critique(defects=[blocker]))
    assert any("approve is not allowed with a blocker" in e for e in errors)

    low = _critique(scores={"hook": 6, "story": 6, "readability": 7, "technical": 7})
    errors = validate_critique(low)
    assert any("weighted score >= 8.0" in e for e in errors)
    assert weighted_score(low["scores"]) < APPROVE_THRESHOLD


def test_every_defect_needs_a_timestamp_and_a_fix():
    defects = [
        {"kind": "caption", "severity": "major", "evidence": "caption covers the face", "fix": "move it"},
        {
            "ts": 2.0,
            "kind": "caption",
            "severity": "major",
            "evidence": "",
            "fix": "move it",
        },
    ]
    errors = validate_critique(_critique(verdict="refine", defects=defects))
    assert any("$.defects[0].ts" in e for e in errors)
    assert any("$.defects[1].evidence" in e for e in errors)


def test_instruction_cap_and_enums():
    instructions = [
        {"action": "re_edit", "target": f"caption_{i}", "params": {}, "why": "clearer"}
        for i in range(MAX_INSTRUCTIONS + 1)
    ]
    errors = validate_critique(_critique(verdict="refine", instructions=instructions))
    assert any(f"at most {MAX_INSTRUCTIONS}" in e for e in errors)

    bad = [{"action": "recolour", "target": "", "params": {}, "why": ""}]
    errors = validate_critique(_critique(verdict="refine", instructions=bad))
    assert any("$.instructions[0].action" in e for e in errors)
    assert any("$.instructions[0].target" in e for e in errors)
    assert any("$.instructions[0].why" in e for e in errors)


def test_defect_and_action_enums_are_frozen():
    assert set(SCORE_KEYS) == {"hook", "story", "readability", "technical"}
    assert "stacking" in DEFECT_KINDS and "reframe" in ACTIONS


def test_editor_note_length_limit():
    errors = validate_critique(_critique(verdict="refine", note="x" * 601))
    assert any("$.editor_note" in e for e in errors)


def test_reject_requires_a_recut():
    reject = _critique(verdict="reject", note="wrong beat")
    errors = validate_critique(reject)
    assert any("re_cut" in e for e in errors)

    recut = [{"action": "re_cut", "target": "next_candidate", "params": {}, "why": "no hook"}]
    assert validate_critique(_critique(verdict="reject", instructions=recut)) == []


def test_normalize_never_lets_a_borderline_approve_ship():
    low = _critique(scores={"hook": 7, "story": 7, "readability": 8, "technical": 8})
    normalized = normalize_critique(low)
    assert normalized["verdict"] == "refine"

    blocker = {
        "ts": 0.4,
        "kind": "framing",
        "severity": "blocker",
        "evidence": "face cut in half",
        "fix": "re-centre the crop",
    }
    normalized = normalize_critique(_critique(defects=[blocker]))
    assert normalized["verdict"] == "refine"

    # A reject with no next window is only a complaint.
    assert normalize_critique(_critique(verdict="reject"))["verdict"] == "refine"


def test_normalize_truncates_instructions_and_fills_params():
    instructions = [
        {"action": "re_edit", "target": f"t{i}", "why": "because"} for i in range(5)
    ]
    normalized = normalize_critique(_critique(verdict="refine", instructions=instructions))
    assert len(normalized["instructions"]) == MAX_INSTRUCTIONS
    assert normalized["instructions"][0]["params"] == {}


def test_error_critique_is_contract_shaped():
    failed = error_critique("boom")
    assert failed["verdict"] == "reject"
    assert failed["instructions"][0]["action"] == "re_cut"
    assert failed["error"] == "boom"


def test_critique_parses_json_then_retries_with_validator_errors(sample_clip, transcript):
    bad = _critique(verdict="approve", scores={"hook": 10})
    good = _critique()
    client = ScriptedClient([json.dumps(bad), json.dumps(good)], model="scripted-vision")

    result = critique(
        sample_clip,
        _edl(),
        transcript,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        client=client,
        use_mock=False,
    )

    assert result.ok, result.errors
    assert result.verdict == "approve"
    assert len(result.attempts) == 2
    assert not result.attempts[0].ok
    assert any("$.scores.story" in e for e in result.attempts[0].errors)
    # The retry message must carry the validator's exact errors.
    retry_text = json.dumps(client.calls[1])
    assert "$.scores.story" in retry_text


def test_critique_twice_invalid_returns_reject_with_error(sample_clip, transcript):
    bad = _critique(defects=[{"kind": "caption", "severity": "major"}])
    client = ScriptedClient([json.dumps(bad), json.dumps(bad)], model="scripted-vision")

    result = critique(
        sample_clip,
        _edl(),
        transcript,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        client=client,
        use_mock=False,
    )

    assert not result.ok
    assert result.verdict == "reject"
    assert result.critique["error"]
    assert len(result.attempts) == 2


def test_critique_client_exception_never_raises(sample_clip, transcript):
    class ExplodingClient:
        model = "exploding"

        def chat(self, *args, **kwargs):
            raise RuntimeError("socket closed")

    result = critique(
        sample_clip,
        _edl(),
        transcript,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        client=ExplodingClient(),
        use_mock=False,
    )

    assert not result.ok
    assert result.verdict == "reject"
    assert "socket closed" in result.errors[0]


def test_critique_missing_render_returns_reject(tmp_path):
    result = critique(tmp_path / "nope.mp4", _edl(), None, {"clip_id": "x", "duration_s": 5.0})
    assert not result.ok
    assert result.verdict == "reject"
    assert "render not found" in result.errors[0]


def test_critique_samples_six_frames_and_reports_them(sample_clip, transcript):
    client = ScriptedClient([json.dumps(_critique())], model="scripted-vision")
    result = critique(
        sample_clip,
        _edl(),
        transcript,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        client=client,
        use_mock=False,
    )

    assert result.ok, result.errors
    labels = [frame["label"] for frame in result.frames]
    # 5 s clip: open .3, quarter 1.25, middle 2.5, three_quarter 3.75, close 4.7,
    # plus the highest-impact effect (zoom 2.0-2.6 -> 2.3). Six distinct points.
    assert len(result.frames) == 6
    assert labels[0] == "open" and labels[-1] == "close"
    assert any(label.startswith("effect:") for label in labels)
    # Six images must actually be attached to the message.
    image_parts = [
        part
        for message in client.calls[0]
        if isinstance(message.get("content"), list)
        for part in message["content"]
        if part.get("type") == "image_url"
    ]
    assert len(image_parts) == 6
    assert result.prompt_tokens > 0


def test_mock_critique_is_contract_shaped(sample_clip):
    result = critique(
        sample_clip,
        _edl(),
        None,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        use_mock=True,
    )
    assert result.ok
    assert validate_critique(result.critique) == []
    assert result.verdict == "approve"


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #


def _fake_edit(edl: dict, *, ok: bool = True):
    return SimpleNamespace(ok=ok, edl=edl if ok else None, errors=[] if ok else ["editor said no"])


def _loop_args(tmp_path, transcript):
    plan = {"clip_id": "demo_01", "duration_s": 5.0}
    mp4 = tmp_path / "winner.mp4"
    mp4.write_bytes(b"not really a video")
    return str(mp4), _edl(), transcript, plan


def test_loop_refine_then_approve_calls_editor_once(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)
    refined_edl = _edl()
    refined_edl["effects"][0]["start"] = 0.1
    calls: dict[str, list] = {"critic": [], "editor": [], "render": []}

    def critic_fn(mp4_path, edl_doc, transcript_doc, story_plan, **kwargs):
        calls["critic"].append({"mp4": mp4_path, "edl": edl_doc, **kwargs})
        index = len(calls["critic"])
        if index == 1:
            return CritiqueResult(
                ok=True,
                critique=normalize_critique(
                    _critique(
                        verdict="refine",
                        defects=[
                            {
                                "ts": 1.9,
                                "kind": "caption",
                                "severity": "major",
                                "evidence": "caption sits on the face",
                                "fix": "move the caption to the lower third",
                            }
                        ],
                        instructions=[
                            {
                                "action": "re_edit",
                                "target": "caption",
                                "params": {"move": "caption"},
                                "why": "keep the face readable",
                            }
                        ],
                        note="Move the caption off the face at 1.9s and re-render.",
                    )
                ),
            )
        return CritiqueResult(ok=True, critique=normalize_critique(_critique()))

    def editor_fn(*args, **kwargs):
        calls["editor"].append(kwargs)
        return _fake_edit(refined_edl)

    def render_fn(new_edl):
        calls["render"].append(new_edl)
        return str(tmp_path / "refined.mp4"), new_edl

    result = run_critique_loop(
        mp4, edl, tr, plan,
        max_rounds=2,
        render_fn=render_fn,
        critic_fn=critic_fn,
        editor_fn=editor_fn,
    )

    assert result["approved"] is True
    assert result["rounds"] == 2
    assert len(calls["editor"]) == 1
    assert calls["editor"][0]["refine_context"].startswith("Move the caption off the face")
    assert calls["editor"][0]["refine_edl"] == edl
    assert len(calls["render"]) == 1
    assert result["mp4_path"].endswith("refined.mp4")
    assert result["edl"] is not None
    assert len(result["critiques"]) == 2


def test_loop_stops_at_max_rounds(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)
    edits = {"n": 0}

    def critic_fn(*args, **kwargs):
        return CritiqueResult(
            ok=True,
            critique=normalize_critique(_critique(verdict="refine", note="still bad")),
        )

    def editor_fn(*args, **kwargs):
        edits["n"] += 1
        return _fake_edit(_edl())

    def render_fn(new_edl):
        return str(mp4), new_edl

    result = run_critique_loop(
        mp4, edl, tr, plan,
        max_rounds=2,
        render_fn=render_fn,
        critic_fn=critic_fn,
        editor_fn=editor_fn,
    )

    assert result["approved"] is False
    assert result["rounds"] == 2
    assert edits["n"] == 1  # one refine between two critique passes
    assert "refine" in result["error"]


def test_loop_reject_does_not_retry_the_window(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)
    calls = {"critic": 0, "editor": 0}

    reject = normalize_critique(
        _critique(
            verdict="reject",
            instructions=[
                {"action": "re_cut", "target": "next_candidate", "params": {}, "why": "no hook"}
            ],
            note="No hook at all; cut the next window.",
        )
    )

    def critic_fn(*args, **kwargs):
        calls["critic"] += 1
        return CritiqueResult(ok=True, critique=reject)

    def editor_fn(*args, **kwargs):
        calls["editor"] += 1
        return _fake_edit(_edl())

    result = run_critique_loop(
        mp4, edl, tr, plan, max_rounds=2, critic_fn=critic_fn, editor_fn=editor_fn
    )

    assert result["approved"] is False
    assert calls == {"critic": 1, "editor": 0}
    assert result["critique"]["instructions"][0]["action"] == "re_cut"


def test_loop_survives_critic_exception(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)

    def critic_fn(*args, **kwargs):
        raise ValueError("model exploded")

    result = run_critique_loop(mp4, edl, tr, plan, critic_fn=critic_fn)
    assert result["approved"] is False
    assert "ValueError" in result["error"]
    assert result["critique"]["verdict"] == "reject"


def test_loop_survives_render_exception(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)

    def critic_fn(*args, **kwargs):
        return CritiqueResult(
            ok=True,
            critique=normalize_critique(_critique(verdict="refine", note="fix the caption")),
        )

    def editor_fn(*args, **kwargs):
        return _fake_edit(_edl())

    def render_fn(_edl):
        raise RuntimeError("ffmpeg died")

    result = run_critique_loop(
        mp4, edl, tr, plan,
        render_fn=render_fn, critic_fn=critic_fn, editor_fn=editor_fn,
    )
    assert result["approved"] is False
    assert "ffmpeg died" in result["error"]


def test_loop_fails_cleanly_when_editor_fails(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)

    def critic_fn(*args, **kwargs):
        return CritiqueResult(
            ok=True,
            critique=normalize_critique(_critique(verdict="refine", note="fix it")),
        )

    def editor_fn(*args, **kwargs):
        return _fake_edit(_edl(), ok=False)

    result = run_critique_loop(
        mp4, edl, tr, plan, critic_fn=critic_fn, editor_fn=editor_fn
    )
    assert result["approved"] is False
    assert "refine edit failed" in result["error"]


def test_loop_without_render_fn_and_without_source_fails_cleanly(tmp_path, transcript):
    mp4, edl, tr, plan = _loop_args(tmp_path, transcript)

    def critic_fn(*args, **kwargs):
        return CritiqueResult(
            ok=True,
            critique=normalize_critique(_critique(verdict="refine", note="fix it")),
        )

    def editor_fn(*args, **kwargs):
        return _fake_edit(_edl())

    result = run_critique_loop(
        mp4, edl, tr, plan, critic_fn=critic_fn, editor_fn=editor_fn
    )
    assert result["approved"] is False
    assert "no source path" in result["error"]


def test_build_messages_labels_every_frame(tmp_path):
    class Frame:
        def __init__(self, ts, label):
            self.ts = ts
            self.label = label
            self.path = Path(tmp_path) / f"{label}.jpg"

        def data_url(self):
            return "data:image/jpeg;base64,AAAA"

    class FrameSet:
        frames = [Frame(0.3, "open"), Frame(4.7, "close")]

        def as_prompt_lines(self):
            return "- 0.30s (open): hello\n- 4.70s (close): bye"

    messages = build_messages(
        FrameSet(),
        _edl(),
        None,
        {"clip_id": "demo_01", "duration_s": 5.0},
        clip_id="demo_01",
        duration_s=5.0,
        system_prompt="SYSTEM",
    )
    assert messages[0]["content"] == "SYSTEM"
    content = messages[1]["content"]
    assert content[0]["type"] == "text"
    assert "STORY PLAN" in content[0]["text"]
    assert sum(1 for part in content if part["type"] == "image_url") == 2
