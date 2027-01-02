"""Tests for the take-selection evaluation corpus and offline harness."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import eval_take_selection as eval_mod

MANIFEST_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "take_selection" / "manifest.json"
)


# ---------------------------------------------------------------------------
# 1. Fixture corpus schema & coverage validation
# ---------------------------------------------------------------------------


def test_fixture_corpus_manifest_and_schema():
    assert MANIFEST_PATH.is_file(), f"Missing manifest at {MANIFEST_PATH}"
    manifest, cases = eval_mod.load_corpus(MANIFEST_PATH)

    assert manifest["schema_version"] == 1
    entries = manifest["cases"]
    assert len(entries) >= 20, f"Expected at least 20 fixtures, found {len(entries)}"
    assert len(cases) == len(entries)

    seen_ids: set[str] = set()
    all_errors: list[str] = []
    for entry, case in zip(entries, cases):
        assert entry["id"] == case["id"], f"Manifest id mismatch: {entry['id']} vs {case['id']}"
        assert entry["tags"] == case["tags"], f"Manifest tags mismatch for {case['id']}"
        assert case["id"] not in seen_ids, f"Duplicate case id: {case['id']}"
        seen_ids.add(case["id"])
        all_errors.extend(eval_mod.validate_case(case))

    assert all_errors == [], "Fixture schema validation failed:\n" + "\n".join(all_errors)


def test_fixture_corpus_covers_plan_section_8_2_scenarios():
    _manifest, cases = eval_mod.load_corpus(MANIFEST_PATH)
    tag_set = {tag for c in cases for tag in c["tags"]}

    required_tags = {
        "no_retake",
        "exact",
        "adjacent_repeat",
        "fuzzy",
        "false_start",
        "reworded_retake",
        "clean_earlier",
        "later_stumble",
        "three_plus_takes",
        "paragraph_retake",
        "take_block",
        "intentional_repeat",
        "rhetorical",
        "noisy_audio",
        "text_only",
        "unicode",
        "non_english",
        "mic_check",
        "llm_fallback",
    }
    missing = sorted(required_tags - tag_set)
    assert not missing, f"Corpus is missing required §8.2 coverage tags: {missing}"

    # Verify there are both no-op and retake cases, and both exact & fuzzy take groups.
    no_op_cases = [c for c in cases if c["golden"]["no_op"]]
    retake_cases = [c for c in cases if not c["golden"]["no_op"]]
    assert len(no_op_cases) >= 4
    assert len(retake_cases) >= 15

    match_types = {
        g["match_type"] for c in cases for g in c["golden"]["take_groups"]
    }
    assert match_types == {"exact", "fuzzy"}


def test_validate_case_rejects_invalid_fixtures():
    base = {
        "id": "bad_case",
        "description": "Synthetic invalid case",
        "tags": ["no_retake"],
        "brief": {"tier": "go", "prompt": "edit"},
        "words": [
            {"word": "hello", "start": 0.5, "end": 0.8, "probability": 0.9},
            {"word": "world", "start": 0.7, "end": 1.0, "probability": 0.9},  # overlaps previous end
        ],
        "golden": {
            "no_op": True,
            "kept_indices": [0, 1],
            "dropped_indices": [],
            "rejectable_indices": [],
            "boilerplate_indices": [],
            "take_groups": [],
        },
    }
    errs = eval_mod.validate_case(base)
    assert any("overlaps" in e for e in errs)

    # no_op=True with dropped words must fail validation
    bad_noop = json.loads(json.dumps(base))
    bad_noop["words"][1]["start"] = 0.85
    bad_noop["golden"]["kept_indices"] = [1]
    bad_noop["golden"]["dropped_indices"] = [0]
    bad_noop["golden"]["rejectable_indices"] = [0]
    errs2 = eval_mod.validate_case(bad_noop)
    assert any("no_op case must have empty" in e for e in errs2)

    # Out-of-range index must fail validation
    bad_idx = json.loads(json.dumps(base))
    bad_idx["words"][1]["start"] = 0.85
    bad_idx["golden"]["kept_indices"] = [0, 1, 99]
    errs3 = eval_mod.validate_case(bad_idx)
    assert any("out-of-range" in e for e in errs3)


# ---------------------------------------------------------------------------
# 2. Metrics math unit tests
# ---------------------------------------------------------------------------


def _synthetic_words(tokens: list[str]) -> list[dict]:
    return [
        {"word": tok, "start": round(i * 0.4, 2), "end": round(i * 0.4 + 0.3, 2), "probability": 0.95}
        for i, tok in enumerate(tokens)
    ]


def test_metrics_unique_word_retention_and_hard_gate():
    case = {
        "id": "m_retention",
        "description": "Two takes + unique outro",
        "tags": ["exact"],
        "brief": {"tier": "go", "prompt": "edit"},
        "words": _synthetic_words(["a", "b", "c", "a", "b", "c", "end", "now"]),
        "golden": {
            "no_op": False,
            "kept_indices": [3, 4, 5, 6, 7],
            "dropped_indices": [0, 1, 2],
            "rejectable_indices": [0, 1, 2, 3, 4, 5],
            "boilerplate_indices": [],
            "take_groups": [
                {
                    "group_id": "g1",
                    "match_type": "exact",
                    "preferred_take_id": "t2",
                    "acceptable_take_ids": ["t2"],
                    "takes": [
                        {"take_id": "t1", "word_indices": [0, 1, 2], "role": "retake"},
                        {"take_id": "t2", "word_indices": [3, 4, 5], "role": "clean"},
                    ],
                }
            ],
        },
    }

    # Perfect prediction
    r_ok = eval_mod.evaluate_case(case, [3, 4, 5, 6, 7])
    assert r_ok["hard_gate_pass"] is True
    assert r_ok["unique_word_retention"] == 1.0
    assert r_ok["passed"] is True
    assert r_ok["groups"][0]["cleaned"] is True
    assert r_ok["groups"][0]["winner_match"] is True
    assert r_ok["groups"][0]["preferred_match"] is True

    # Drops a protected unique word (index 7) -> hard gate FAIL
    r_drop_unique = eval_mod.evaluate_case(case, [3, 4, 5, 6])
    assert r_drop_unique["hard_gate_pass"] is False
    assert r_drop_unique["dropped_outside_rejectable"] == [7]
    assert r_drop_unique["unique_word_retention"] == 0.5
    assert r_drop_unique["passed"] is False

    # Drops BOTH takes (losing group g1) -> hard gate FAIL
    r_drop_both = eval_mod.evaluate_case(case, [6, 7])
    assert r_drop_both["hard_gate_pass"] is False
    assert r_drop_both["lost_take_groups"] == ["g1"]
    assert r_drop_both["passed"] is False


def test_metrics_noop_false_positives_and_recall_winner_aggregation():
    noop_case = {
        "id": "m_noop",
        "description": "No retakes",
        "tags": ["no_retake"],
        "brief": {"tier": "go", "prompt": "edit"},
        "words": _synthetic_words(["one", "two", "three", "four"]),
        "golden": {
            "no_op": True,
            "kept_indices": [0, 1, 2, 3],
            "dropped_indices": [],
            "rejectable_indices": [],
            "boilerplate_indices": [],
            "take_groups": [],
        },
    }
    exact_case = {
        "id": "m_exact",
        "description": "Exact with acceptable alternative",
        "tags": ["exact"],
        "brief": {"tier": "go", "prompt": "edit"},
        "words": _synthetic_words(["hi", "there", "hi", "there", "bye"]),
        "golden": {
            "no_op": False,
            "kept_indices": [2, 3, 4],
            "dropped_indices": [0, 1],
            "rejectable_indices": [0, 1, 2, 3],
            "boilerplate_indices": [],
            "take_groups": [
                {
                    "group_id": "g1",
                    "match_type": "exact",
                    "preferred_take_id": "t2",
                    "acceptable_take_ids": ["t2", "t1"],
                    "takes": [
                        {"take_id": "t1", "word_indices": [0, 1], "role": "retake"},
                        {"take_id": "t2", "word_indices": [2, 3], "role": "clean"},
                    ],
                }
            ],
        },
    }
    fuzzy_case = {
        "id": "m_fuzzy",
        "description": "Fuzzy retake left uncleaned",
        "tags": ["fuzzy"],
        "brief": {"tier": "go", "prompt": "edit"},
        "words": _synthetic_words(["try", "one", "try", "two", "done"]),
        "golden": {
            "no_op": False,
            "kept_indices": [2, 3, 4],
            "dropped_indices": [0, 1],
            "rejectable_indices": [0, 1, 2, 3],
            "boilerplate_indices": [],
            "take_groups": [
                {
                    "group_id": "g1",
                    "match_type": "fuzzy",
                    "preferred_take_id": "t2",
                    "acceptable_take_ids": ["t2"],
                    "takes": [
                        {"take_id": "t1", "word_indices": [0, 1], "role": "retake"},
                        {"take_id": "t2", "word_indices": [2, 3], "role": "clean"},
                    ],
                }
            ],
        },
    }

    # Noop has 1 dropped word -> FP; exact picks acceptable alt t1; fuzzy uncleaned.
    res_noop = eval_mod.evaluate_case(noop_case, [0, 1, 2])
    res_exact = eval_mod.evaluate_case(exact_case, [0, 1, 4])
    res_fuzzy = eval_mod.evaluate_case(fuzzy_case, [0, 1, 2, 3, 4])

    assert res_noop["no_retake_false_positive"] is True
    assert res_noop["no_retake_fp_words"] == 1
    assert res_exact["groups"][0]["cleaned"] is True
    assert res_exact["groups"][0]["winner_match"] is True
    assert res_exact["groups"][0]["preferred_match"] is False
    assert res_fuzzy["groups"][0]["cleaned"] is False

    agg = eval_mod.aggregate_metrics([res_noop, res_exact, res_fuzzy])
    assert agg["no_retake_cases"] == 1
    assert agg["no_retake_false_positives"] == 1
    assert agg["no_retake_fp_words"] == 1
    assert agg["hard_gate_pass"] is False
    assert agg["hard_gate_failures"] == 1
    assert agg["retake_cleanup_recall"]["exact_group"] == 1.0


def test_cli_scores_current_detector():
    report = json.loads(subprocess.check_output(
        [sys.executable, str(REPO_ROOT / "scripts/eval_take_selection.py"), "--json"],
    ))
    assert report["planner"] == "narrative_cut"
    summary = report["summary"]
    assert summary["total_cases"] == 27
    assert summary["protected_unique_words"] == 469
    assert summary["dropped_unique_words"] == 0
    assert summary["retake_groups_total"] == 21
    assert summary["retake_groups_cleaned"] >= 17


def test_paused_short_hook_restart_keeps_only_the_second_hook():
    _, cases = eval_mod.load_corpus(MANIFEST_PATH)
    hook = next(c for c in cases if c["id"].startswith("06_"))
    assert eval_mod.detect_kept(hook) == list(range(3, len(hook["words"])))


def test_emphasis_keeps_both_complete_sentences():
    _, cases = eval_mod.load_corpus(MANIFEST_PATH)
    emphasis = next(c for c in cases if c["id"].startswith("18_"))
    assert eval_mod.detect_kept(emphasis) == list(range(len(emphasis["words"])))


@pytest.mark.parametrize("pause,cut", [(0.18, False), (0.8, True)])
def test_same_sentence_with_different_cadence(pause, cut):
    words = _synthetic_words("Make it count! Make it count! Keep moving.".split())
    for i, word in enumerate(words):
        word.update(start=i * .3 + (pause if i >= 3 else 0), end=i * .3 + .27 + (pause if i >= 3 else 0))
    assert eval_mod.detect_kept({"words": words}) == list(range(3 if cut else 0, len(words)))
