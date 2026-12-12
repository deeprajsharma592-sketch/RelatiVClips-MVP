"""Offline unit tests for scripts/clip_bench.py parser, extractor, retry logic, and validators."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import clip_bench


def test_parse_transcript_formats_txt_and_whisper_json(tmp_path: Path) -> None:
    txt = tmp_path / "sample.txt"
    txt.write_text(
        "[00:00] okay chat so today we build a rocket\n"
        "[00:18] and then the kitchen caught fire immediately\n"
        "[00:42] that is why you never trust microwaves.\n",
        encoding="utf-8",
    )
    segs = clip_bench.parse_transcript(txt)
    assert [(s.start, s.end) for s in segs] == [(0.0, 18.0), (18.0, 42.0), (42.0, 48.0)]

    whisper = tmp_path / "whisper.json"
    whisper.write_text(
        json.dumps(
            {
                "duration_s": 50.0,
                "segments": [
                    {"start": 0.0, "end": 12.4, "text": "Wait, why did nobody warn us about this?"},
                    {"start": 12.4, "end": 35.2, "text": "We lost twenty five lakh rupees in two weeks."},
                ],
            }
        ),
        encoding="utf-8",
    )
    w_segs = clip_bench.parse_transcript(whisper)
    assert len(w_segs) == 2
    assert w_segs[1].end == 35.2


def test_norm_preserves_hindi_and_unicode_characters() -> None:
    assert clip_bench.norm("यह देखो 25 लाख रुपये!") == "यह देखो 25 लाख रुपये"
    assert clip_bench.norm("Wait, don't stop-now!") == "wait dont stop now"


def test_extract_json_handles_think_blocks_and_multiple_brace_pairs() -> None:
    raw = '<think>First note {a: 1}</think>\n```json\n{"clips": []}\n```'
    assert clip_bench.extract_json(raw) == {"clips": []}


def test_validate_simple_catches_pre_start_hook_and_duplicates() -> None:
    segs = [
        clip_bench.Segment(0.0, 10.0, "Earlier context line that happens before clip start"),
        clip_bench.Segment(10.0, 22.0, "Why did we lose half our revenue on launch day?"),
        clip_bench.Segment(22.0, 38.0, "Because our cache key dropped user sessions across regions."),
    ]
    bad = {
        "clips": [
            {
                "start": 10.0,
                "end": 38.0,
                "hook": "earlier context line",  # at t=0..10 (before start=10!)
                "info": "bug explanation",
                "rehook": "lost half revenue",
                "cta": "check your cache keys",
                "callbacks": [],
                "reason": "hook was before clip start",
            }
        ]
    }
    viols = clip_bench.validate_simple(bad, segs)
    assert any("hook not an exact quote inside first 10s of clip" in msg for msg in viols)

    good = {
        "clips": [
            {
                "start": 10.0,
                "end": 38.0,
                "hook": "Why did we lose half our revenue on launch day?",
                "info": "bug explanation",
                "rehook": "cache key bug",
                "cta": "audit cache keys",
                "callbacks": [[10.0, 22.0]],
                "reason": "self contained technical postmortem",
            }
        ]
    }
    assert clip_bench.validate_simple(good, segs) == []


def test_validate_sauce_checks_rubric_score_and_bounds() -> None:
    segs = [
        clip_bench.Segment(0.0, 15.0, "Everyone says retention comes from fancy animations."),
        clip_bench.Segment(15.0, 38.0, "In reality the opening sentence determines 80 percent of your views."),
    ]
    ok = {
        "rubric_ver": "sauce-0.3",
        "candidates": [
            {
                "start_s": 0.0,
                "end_s": 38.0,
                "hook_line": "Everyone says retention comes from fancy animations.",
                "hook_type": "contrarian",
                "broad_angle": "wealth",
                "scores": {"hook": 24, "reach": 18, "completeness": 18, "payoff": 8, "delivery": 7, "risk": 0},
                "score": 75,
                "context_risk": "low",
                "needs_fact_check": False,
                "chosen": True,
                "is_experiment": False,
                "reason": "Contrarian opening resolved cleanly inside 38s.",
                "suggested_title": "Why Retention Comes From The Opening Line",
            }
        ],
    }
    assert clip_bench.validate_sauce(ok, segs) == []

    bad = {"rubric_ver": "wrong", "candidates": [{**ok["candidates"][0], "score": 40, "chosen": True}]}
    viols = clip_bench.validate_sauce(bad, segs)
    assert any("rubric_ver" in m for m in viols)
    assert any("< 65" in m for m in viols)


def test_call_model_handles_429_exhaustion_without_unbound_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-123")
    monkeypatch.setattr(clip_bench.time, "sleep", lambda _: None)
    resp = Mock()
    resp.status_code = 429
    resp.text = "rate limited"
    resp.headers = {}
    session = Mock()
    session.post.return_value = resp

    res = clip_bench.call_model(session, "anthropic/claude-haiku-5.5", "sys", "usr", retries=2)
    assert res["error"] and "HTTP 429" in res["error"]


def test_write_blind_review_handles_empty_or_partial_rows(tmp_path: Path) -> None:
    v = tmp_path / "demo.txt"
    v.write_text("[00:00] hello world", encoding="utf-8")
    clip_bench._write_blind_review([], [v], tmp_path)
    with open(tmp_path / "blind_review.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows == []
    assert json.loads((tmp_path / "blind_key.json").read_text(encoding="utf-8")) == {}
