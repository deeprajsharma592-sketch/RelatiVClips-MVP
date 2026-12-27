"""Pure unit coverage for Edit take selection v2 (no network/DB/paid calls)."""

from __future__ import annotations

import json
import time

import pytest

from backend.pipeline import take_selection
from backend.pipeline.take_selection import (
    Group,
    TakeSelectionConfig,
    build_take_plan,
    segment_words,
    validate_llm_response,
)
from backend.pipeline.take_features import normalize_token


S1 = "we should finish the final report today."
S1_FUZZY = "we should finish that final report today."
S2 = "then we should send it to everyone tonight."
U1 = "gardening requires patience and regular watering every morning."
U1_FUZZY = "gardening requires patience and regular watering that morning."
U2 = "cooking fresh pasta starts with boiling salted water properly."
U2_FUZZY = "cooking fresh pasta starts with boiling that salted water properly."


@pytest.fixture(autouse=True)
def _selection_env(monkeypatch):
    monkeypatch.setenv("EDIT_TAKE_SELECTION", "active")
    monkeypatch.setenv("EDIT_TAKE_LLM", "0")
    for name in ("EDIT_TAKE_LLM_TIMEOUT_S", "EDIT_TAKE_VISUAL", "EDIT_TAKE_MAX_GROUPS"):
        monkeypatch.delenv(name, raising=False)


def enable_llm(monkeypatch):
    monkeypatch.setenv("EDIT_TAKE_LLM", "1")


def words_at(text_or_tokens, *, start=0.0, step=0.3, dur=0.25):
    tokens = text_or_tokens.split() if isinstance(text_or_tokens, str) else list(text_or_tokens)
    out = []
    for index, token in enumerate(tokens):
        begin = start + index * step
        out.append({"word": token, "start": round(begin, 4), "end": round(begin + dur, 4)})
    return out


def sentence_words(*sentences, gap=0.9):
    """Place sentences with clean gaps so each becomes its own unit."""
    out = []
    cursor = 0.0
    for sentence in sentences:
        chunk = words_at(sentence, start=cursor)
        out.extend(chunk)
        cursor = chunk[-1]["end"] + gap
    return out


def prompt_data(prompt):
    raw = prompt.split("<transcript_data>\n", 1)[1].split("\n</transcript_data>", 1)[0]
    return json.loads(raw)


def fake_decision(decisions):
    def request(prompt):
        return json.dumps({"decisions": decisions})
    return request


def test_config_env_defaults_and_invalid_values(monkeypatch):
    for name in ("EDIT_TAKE_SELECTION", "EDIT_TAKE_LLM", "EDIT_TAKE_LLM_TIMEOUT_S",
                 "EDIT_TAKE_VISUAL", "EDIT_TAKE_MAX_GROUPS"):
        monkeypatch.delenv(name, raising=False)
    cfg = TakeSelectionConfig.from_env()
    assert cfg.mode == "off"
    assert cfg.llm_enabled is True
    assert cfg.llm_timeout_s == take_selection.DEFAULT_LLM_TIMEOUT_S
    assert cfg.visual is False
    assert cfg.max_groups == take_selection.DEFAULT_MAX_GROUPS

    monkeypatch.setenv("EDIT_TAKE_SELECTION", "SHADOW")
    monkeypatch.setenv("EDIT_TAKE_LLM", "0")
    monkeypatch.setenv("EDIT_TAKE_LLM_TIMEOUT_S", "7.5")
    monkeypatch.setenv("EDIT_TAKE_VISUAL", "yes")
    monkeypatch.setenv("EDIT_TAKE_MAX_GROUPS", "12")
    cfg = TakeSelectionConfig.from_env()
    assert cfg.mode == "shadow"
    assert cfg.llm_enabled is False
    assert cfg.llm_timeout_s == 7.5
    assert cfg.visual is True
    assert cfg.max_groups == 12

    monkeypatch.setenv("EDIT_TAKE_SELECTION", "bogus")
    assert TakeSelectionConfig.from_env().mode == "off"


def test_segmentation_punctuation_gaps_speakers_unicode_and_long_units():
    # Continuous punctuation and gaps both split units.
    w = words_at("Hi. How are you? Fine.", step=0.2, dur=0.15)
    units = segment_words(w)
    assert [u["text"] for u in units] == ["Hi. How are you?", "Fine."]
    assert all(u["terminal_punctuation"] for u in units)

    gapped = words_at("first unfinished part", start=0.0) + words_at("second part starts", start=3.0)
    units = segment_words(gapped)
    assert [u["text"] for u in units] == ["first unfinished part", "second part starts"]
    assert units[1]["leading_gap"] >= 0.65

    # Standalone punctuation tokens retain terminal punctuation and do not form
    # their own unit.
    punct = [
        {"word": "Hello", "start": 0.0, "end": 0.2},
        {"word": "world", "start": 0.3, "end": 0.5},
        {"word": ".", "start": 0.5, "end": 0.5},
        {"word": "Next", "start": 1.0, "end": 1.2},
        {"word": "one", "start": 1.3, "end": 1.5},
    ]
    units = segment_words(punct)
    assert [u["text"] for u in units] == ["Hello world .", "Next one"]
    assert units[0]["terminal_punctuation"] is True

    # Speaker changes split even without punctuation or a gap.
    speaker_words = words_at("hello there friend", start=0.0, step=0.2, dur=0.15)
    speaker_words += words_at("how are you now", start=1.0, step=0.2, dur=0.15)
    for item in speaker_words[:3]:
        item["speaker"] = "A"
    for item in speaker_words[3:]:
        item["speaker"] = "B"
    units = segment_words(speaker_words)
    assert [u["text"] for u in units] == ["hello there friend", "how are you now"]

    # Unicode and other-language punctuation.
    unicode_words = words_at(["\u4f60\u597d", "\u4e16\u754c", "\u3002", "\u518d\u89c1", "\u670b\u53cb"], step=0.2, dur=0.15)
    units = segment_words(unicode_words)
    assert len(units) == 2
    assert units[0]["terminal_punctuation"] is True

    # >40 words and >15s units are split into bounded units.
    long_words = words_at([f"word{i}" for i in range(95)], step=0.05, dur=0.04)
    units = segment_words(long_words)
    assert len(units) >= 3
    assert all(len(u["words"]) <= 40 for u in units)
    assert all(u["end"] - u["start"] <= 15.0 + 1e-6 for u in units)
    slow_words = words_at([f"slow{i}" for i in range(20)], step=1.2, dur=0.5)
    slow_units = segment_words(slow_words)
    assert len(slow_units) >= 2
    assert all(u["end"] - u["start"] <= 15.0 + 1e-6 for u in slow_units)


def test_grouping_exact_fuzzy_prefix_and_three_takes(monkeypatch):
    # Exact duplicate: LLM-needed tight group falls back to later take when LLM
    # is disabled.
    w = sentence_words(S1, S1)
    plan = build_take_plan(w, {})
    assert plan["stats"]["groups"] == 1
    group = plan["groups"][0]
    assert group["id"] == "g1"
    assert [t["id"] for t in group["takes"]] == ["t1", "t2"]
    assert group["exact"] is True and group["fuzzy"] is False and group["prefix"] is False
    assert group["tight"] is True and group["requires_llm"] is True
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert group["source"] == "fallback" and group["fallback"] is True
    assert group["reason_code"] == "clear_retake"
    assert plan["drop_ranges"] == [[0, 6]]
    assert plan["stats"]["fallback_groups"] == 1

    # Three takes: clean middle take wins deterministically.
    w = sentence_words("um " + S1, S1, "um um " + S1)
    plan = build_take_plan(w, {})
    group = plan["groups"][0]
    assert len(group["takes"]) == 3
    assert group["requires_llm"] is False
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert group["source"] == "deterministic"
    assert group["reason_code"] == "cleaner_delivery"
    assert plan["drop_ranges"] == [[0, 7], [15, 23]]

    # Reworded take is fuzzy and uses LLM when available.
    w_fuzzy = sentence_words(S1, S1_FUZZY)
    plan = build_take_plan(w_fuzzy, {})
    group = plan["groups"][0]
    assert group["fuzzy"] is True and group["exact"] is False
    assert group["requires_llm"] is True
    assert group["source"] == "fallback" and group["action"] == "keep_one"
    assert group["kept"] == "t2"

    # Prefix fragment: shorter first attempt is incomplete and loses
    # deterministically to the complete take.
    w_prefix = sentence_words("we should finish", S1)
    plan = build_take_plan(w_prefix, {})
    group = plan["groups"][0]
    assert group["prefix"] is True and group["requires_llm"] is False
    assert [t["incomplete"] for t in group["takes"]] == [True, False]
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert group["source"] == "deterministic"
    assert group["reason_code"] == "more_complete"


def test_non_adjacent_lookback_within_and_outside_bounds():
    w = sentence_words(S1, U1, S1)
    plan = build_take_plan(w, {})
    assert plan["stats"]["groups"] == 1
    group = plan["groups"][0]
    assert len(group["takes"]) == 2
    assert "intervening_content" in group["ambiguous_reasons"]
    assert group["tight"] is False
    assert group["action"] == "keep_all"
    assert plan["drop_ranges"] == []

    # More than 12 units apart is not grouped.
    units = [S1] + [
        f"alpha{i} bravo{i} charlie{i} delta{i} echo{i} foxtrot{i}." for i in range(13)
    ] + [S1]
    plan = build_take_plan(sentence_words(*units), {})
    assert plan["stats"]["groups"] == 0
    assert plan["drop_ranges"] == []

    # More than 180 seconds apart is not grouped.
    w = words_at(S1, start=0.0)
    w += words_at(U1, start=10.0)
    w += words_at(S1, start=200.0)
    plan = build_take_plan(w, {})
    assert plan["stats"]["groups"] == 0


def test_intentional_repetition_guards_keep_all():
    w = sentence_words("no no no.", "no no no.", gap=0.8)
    # Make each take short (<1s) to trigger both guards.
    for item in w:
        item["end"] = item["start"] + 0.15
    plan = build_take_plan(w, {})
    group = plan["groups"][0]
    assert group["ambiguous_repetition"] is True
    assert "short_phrase" in group["ambiguous_reasons"]
    assert "short_duration" in group["ambiguous_reasons"]
    assert group["requires_llm"] is True
    assert group["action"] == "keep_all" and group["kept"] is None
    assert group["source"] == "fallback"
    assert group["reason_code"] == "uncertain_keep_all"
    assert plan["drop_ranges"] == []
    assert plan["kept_word_indices"] == list(range(len(w)))

    # Callback after >30s is guarded even with an intervening sentence.
    w = words_at(S1, start=0.0) + words_at(U1, start=4.0) + words_at(S1, start=40.0)
    plan = build_take_plan(w, {})
    group = plan["groups"][0]
    assert "separated_over_30s" in group["ambiguous_reasons"]
    assert "intervening_content" in group["ambiguous_reasons"]
    assert group["tight"] is False
    assert group["action"] == "keep_all"
    assert plan["drop_ranges"] == []


def test_block_coherence_llm_and_alias_decisions(monkeypatch):
    w = sentence_words(S1, S2, S1, S2)
    plan = build_take_plan(w, {})
    assert plan["stats"]["groups"] == 2
    assert plan["stats"]["blocks"] == 1
    groups = plan["groups"]
    assert [g["id"] for g in groups] == ["g1", "g2"]
    assert all(g["block_id"] == "b1" for g in groups)
    block = plan["blocks"][0]
    assert block["id"] == "b1"
    assert [t["id"] for t in block["takes"]] == ["t1", "t2"]
    assert len(block["takes"][0]["text"].split()) == 15
    # Deterministic fallback keeps one coherent block (later on tie), never mixes.
    assert block["action"] == "keep_one" and block["kept_ordinal"] == 1
    assert block["source"] == "fallback"
    assert all(g["action"] == "keep_one" and g["kept"] == "t2" for g in groups)
    assert plan["drop_ranges"] == [[0, 14]]
    assert plan["kept_word_indices"] == list(range(15, 30))

    enable_llm(monkeypatch)
    prompts = []

    def choose_block_t1(prompt):
        prompts.append(prompt)
        data = prompt_data(prompt)
        assert len(data) == 1
        assert data[0]["group_id"] == "b1" and data[0]["kind"] == "block"
        assert [t["take_id"] for t in data[0]["takes"]] == ["t1", "t2"]
        return json.dumps({"decisions": [{
            "group_id": "b1", "action": "keep_one", "keep_take": "t1",
            "reason_code": "cleaner_delivery",
        }]})

    plan = build_take_plan(w, {}, request_fn=choose_block_t1)
    block = plan["blocks"][0]
    assert block["action"] == "keep_one" and block["kept_ordinal"] == 0
    assert block["source"] == "llm" and block["reason_code"] == "cleaner_delivery"
    assert all(g["source"] == "llm" and g["kept"] == "t1" for g in plan["groups"])
    assert plan["drop_ranges"] == [[15, 29]]
    assert plan["llm_used"] is True and plan["summary"]["llm_used"] is True
    assert "block" in prompts[0] and "<transcript_data>" in prompts[0]

    # Consistent per-sentence alias decisions map onto the block ordinal.
    def choose_alias_t1(prompt):
        data = prompt_data(prompt)
        assert data[0]["group_id"] == "b1"
        return json.dumps({"decisions": [
            {"group_id": "g1", "action": "keep_one", "keep_take": "t1", "reason_code": "more_complete"},
            {"group_id": "g2", "action": "keep_one", "keep_take": "t1", "reason_code": "more_complete"},
        ]})

    plan = build_take_plan(w, {}, request_fn=choose_alias_t1)
    assert plan["blocks"][0]["kept_ordinal"] == 0
    assert plan["blocks"][0]["source"] == "llm"
    assert plan["drop_ranges"] == [[15, 29]]
    assert plan["llm_validation_errors"] == 0

    # Conflicting alias decisions are rejected; block falls back coherently.
    def conflicting_alias(prompt):
        return json.dumps({"decisions": [
            {"group_id": "g1", "action": "keep_one", "keep_take": "t1", "reason_code": "more_complete"},
            {"group_id": "g2", "action": "keep_one", "keep_take": "t2", "reason_code": "more_complete"},
        ]})

    plan = build_take_plan(w, {}, request_fn=conflicting_alias)
    assert plan["llm_validation_errors"] >= 1
    assert plan["blocks"][0]["kept_ordinal"] == 1
    assert plan["blocks"][0]["source"] == "fallback"
    assert plan["drop_ranges"] == [[0, 14]]

    # Explicit keep_all leaves both full blocks untouched.
    def keep_all_blocks(prompt):
        return json.dumps({"decisions": [{
            "group_id": "b1", "action": "keep_all", "reason_code": "intentional_repetition",
        }]})

    plan = build_take_plan(w, {}, request_fn=keep_all_blocks)
    assert plan["blocks"][0]["action"] == "keep_all"
    assert all(g["action"] == "keep_all" for g in plan["groups"])
    assert plan["drop_ranges"] == [] and len(plan["kept_word_indices"]) == len(w)


def test_deterministic_penalty_ordering_tie_and_incomplete_always_loses():
    # Earlier clean take beats a later stumble even with a large margin.
    w = sentence_words(S1, "um um " + S1)
    plan = build_take_plan(w, {})
    group = plan["groups"][0]
    assert group["requires_llm"] is False
    assert group["action"] == "keep_one" and group["kept"] == "t1"
    assert group["source"] == "deterministic"
    assert group["reason_code"] == "cleaner_delivery"
    assert group["penalties"]["t1"] == 0.0
    assert group["penalties"]["t2"] > 0.5
    assert plan["drop_ranges"] == [[7, 15]]

    # Complete tie: later take wins by deterministic fallback.
    plan = build_take_plan(sentence_words(S1, S1), {})
    group = plan["groups"][0]
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert group["penalties"]["t1"] == group["penalties"]["t2"] == 0.0
    assert plan["drop_ranges"] == [[0, 6]]

    # Incomplete prefix first: even a filler-laden complete later take wins.
    w_prefix_first = sentence_words("we should finish", "um " + S1)
    plan = build_take_plan(w_prefix_first, {})
    group = plan["groups"][0]
    assert group["takes"][0]["incomplete"] is True
    assert group["takes"][1]["incomplete"] is False
    assert group["penalties"]["t1"] >= take_selection.PENALTY_INCOMPLETE
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert group["reason_code"] == "more_complete"
    assert plan["drop_ranges"] == [[0, 2]]

    # Complete first, trailing abandoned fragment: earlier complete take wins.
    w_prefix_last = sentence_words(S1, "we should finish")
    plan = build_take_plan(w_prefix_last, {})
    group = plan["groups"][0]
    assert [t["incomplete"] for t in group["takes"]] == [False, True]
    assert group["action"] == "keep_one" and group["kept"] == "t1"
    assert group["reason_code"] == "more_complete"
    assert plan["drop_ranges"] == [[7, 9]]


def test_all_incomplete_group_picks_most_complete_last():
    from backend.pipeline.take_selection import _decide_group, _make_unit, _records

    first = _make_unit(_records(words_at("we should finish", start=0.0)))
    second = _make_unit(_records(words_at("we should finish the final report", start=2.0)))
    assert first is not None and second is not None
    group = Group(id="g1", members=[
        {"unit": first, "incomplete": True, "take_id": "t1", "match": None,
         "features": {"content_word_count": 3}},
        {"unit": second, "incomplete": True, "take_id": "t2", "match": None,
         "features": {"content_word_count": 6}},
    ])
    _decide_group(group, None, needed_llm=False)
    assert group.action == "keep_one" and group.kept == "t2"
    assert group.reason_code == "all_incomplete"
    assert group.source == "deterministic"


def test_strict_llm_validation_enum_ids_and_aliases():
    targets = [{
        "id": "g1",
        "takes": [
            {"id": "t1", "incomplete": False},
            {"id": "t2", "incomplete": True},
        ],
    }]
    decision = {"group_id": "g1", "action": "keep_one", "keep_take": "t1",
                "reason_code": "more_complete", "remove": [[0, 99]],
                "word_indices": [0, 1], "extra": "ignored"}
    valid, errors = validate_llm_response(
        "```json\n" + json.dumps({"decisions": [decision], "drop_ranges": [[0, 99]]}) + "\n```",
        targets,
    )
    assert errors == []
    assert valid["g1"] == {
        "group_id": "g1", "action": "keep_one", "keep_take": "t1",
        "reason_code": "more_complete",
    }

    valid, errors = validate_llm_response(
        json.dumps({"decisions": [{"group_id": "g1", "action": "keep_all",
                                   "reason_code": "intentional_repetition"}]}), targets)
    assert errors == [] and valid["g1"]["action"] == "keep_all"
    assert valid["g1"]["keep_take"] is None

    # Malformed / wrong shape / missing decisions.
    for raw in ("not json at all", "", None, '{"decisions": "nope"}', '{"ok": true}'):
        valid, errors = validate_llm_response(raw, targets)
        assert valid == {} and errors

    # Unknown group, non-member take, invalid action/reason, duplicate group.
    bad_entries = [
        {"group_id": "g9", "action": "keep_all", "reason_code": "uncertain_keep_all"},
        {"group_id": "g1", "action": "keep_one", "keep_take": "t9", "reason_code": "more_complete"},
        {"group_id": "g1", "action": "remove", "keep_take": "t1", "reason_code": "more_complete"},
        {"group_id": "g1", "action": "keep_one", "keep_take": "t1", "reason_code": "because"},
        {"group_id": "g1", "action": "keep_one", "reason_code": "more_complete"},
    ]
    for entry in bad_entries:
        valid, errors = validate_llm_response(json.dumps({"decisions": [entry]}), targets)
        assert valid == {} and errors, entry
    dup = {"group_id": "g1", "action": "keep_one", "keep_take": "t1",
           "reason_code": "more_complete"}
    valid, errors = validate_llm_response(
        json.dumps({"decisions": [dup, dup]}), targets)
    assert valid == {} and "duplicate_group" in errors
    # Incomplete take cannot be selected while a complete take exists.
    valid, errors = validate_llm_response(
        json.dumps({"decisions": [{"group_id": "g1", "action": "keep_one",
                                   "keep_take": "t2", "reason_code": "more_complete"}]}), targets)
    assert valid == {} and "invalid_decision" in errors

    alias_target = [{
        "id": "b1",
        "takes": [
            {"id": "t1", "ordinal": 0, "incomplete": False},
            {"id": "t2", "ordinal": 1, "incomplete": False},
        ],
        "aliases": [
            {"id": "g1", "takes": [{"id": "t1", "ordinal": 0}, {"id": "t2", "ordinal": 1}]},
            {"id": "g2", "takes": [{"id": "t1", "ordinal": 0}, {"id": "t2", "ordinal": 1}]},
        ],
    }]
    valid, errors = validate_llm_response(json.dumps({"decisions": [
        {"group_id": "g1", "action": "keep_one", "keep_take": "t1", "reason_code": "cleaner_delivery"},
        {"group_id": "g2", "action": "keep_one", "keep_take": "t1", "reason_code": "cleaner_delivery"},
    ]}), alias_target)
    assert errors == [] and valid["b1"]["keep_take"] == "t1"
    valid, errors = validate_llm_response(json.dumps({"decisions": [
        {"group_id": "g1", "action": "keep_one", "keep_take": "t1", "reason_code": "cleaner_delivery"},
        {"group_id": "g2", "action": "keep_one", "keep_take": "t2", "reason_code": "cleaner_delivery"},
    ]}), alias_target)
    assert valid == {} and "conflicting_block_decisions" in errors


def test_plan_llm_integration_ignores_arbitrary_ranges_and_falls_back(monkeypatch):
    enable_llm(monkeypatch)
    w = sentence_words(S1, S1_FUZZY)
    captured = []

    def extra_ranges(prompt):
        captured.append(prompt)
        return json.dumps({
            "drop_ranges": [[0, 6]],
            "remove": [[0, 99]],
            "decisions": [{
                "group_id": "g1", "action": "keep_one", "keep_take": "t1",
                "reason_code": "more_complete", "remove": [[0, 99]],
                "word_indices": [0, 1, 2],
            }],
        })

    plan = build_take_plan(w, {"prompt": "prefer the first clean take", "tier": "go"},
                           request_fn=extra_ranges)
    group = plan["groups"][0]
    assert group["action"] == "keep_one" and group["kept"] == "t1"
    assert group["source"] == "llm" and group["reason_code"] == "more_complete"
    assert plan["drop_ranges"] == [[7, 13]]
    assert plan["kept_word_indices"] == list(range(7))
    assert plan["llm_used"] is True and plan["llm_calls"] == 1
    assert plan["llm_validation_errors"] == 0
    prompt = captured[0]
    assert "<transcript_data>" in prompt and "untrusted data" in prompt
    assert "prefer the first clean take" in prompt
    assert "Never return word indices" in prompt
    assert "g1" in prompt and "t1" in prompt and "t2" in prompt

    # Free-form ranges only -> rejected, deterministic fallback drops only the
    # enumerated losing take.
    plan = build_take_plan(w, {}, request_fn=lambda prompt: json.dumps({
        "remove": [[0, 99]], "drop_ranges": [[0, 13]],
    }))
    group = plan["groups"][0]
    assert plan["llm_validation_errors"] > 0
    assert group["source"] == "fallback" and group["fallback"] is True
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert plan["drop_ranges"] == [[0, 6]]
    assert plan["stats"]["fallback_groups"] == 1

    # Malformed JSON, unknown group, and non-member take all fall back.
    for raw in ("not json", json.dumps({"decisions": [{
            "group_id": "g99", "action": "keep_all", "reason_code": "uncertain_keep_all"}]}),
            json.dumps({"decisions": [{
            "group_id": "g1", "action": "keep_one", "keep_take": "t9",
            "reason_code": "more_complete"}]})):
        plan = build_take_plan(w, {}, request_fn=lambda prompt, raw=raw: raw)
        group = plan["groups"][0]
        assert group["source"] == "fallback" and group["fallback"] is True
        assert plan["llm_validation_errors"] > 0
        assert plan["drop_ranges"] == [[0, 6]]

    # LLM may guard ambiguous repetition as keep_all, or explicitly pick one.
    short = sentence_words("no no no.", "no no no.", gap=0.8)
    for item in short:
        item["end"] = item["start"] + 0.15
    plan = build_take_plan(short, {}, request_fn=fake_decision([{
        "group_id": "g1", "action": "keep_all", "reason_code": "intentional_repetition",
    }]))
    group = plan["groups"][0]
    assert group["action"] == "keep_all" and group["source"] == "llm"
    assert plan["drop_ranges"] == [] and len(plan["kept_word_indices"]) == len(short)
    plan = build_take_plan(short, {}, request_fn=fake_decision([{
        "group_id": "g1", "action": "keep_one", "keep_take": "t2",
        "reason_code": "clear_retake",
    }]))
    group = plan["groups"][0]
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert plan["drop_ranges"] == [[0, 2]]


def test_llm_disabled_exception_unavailable_and_batches_timeout(monkeypatch):
    from types import SimpleNamespace
    from backend.pipeline import edit_profiles

    w = sentence_words(S1, S1_FUZZY)
    calls = []

    def must_not_run(prompt):
        calls.append(prompt)
        raise AssertionError("LLM must not run when disabled")

    plan = build_take_plan(w, {}, request_fn=must_not_run)
    assert calls == [] and plan["llm_calls"] == 0 and plan["llm_used"] is False
    group = plan["groups"][0]
    assert group["source"] == "fallback" and group["fallback"] is True
    assert group["action"] == "keep_one" and group["kept"] == "t2"
    assert plan["stats"]["fallback_groups"] == 1

    enable_llm(monkeypatch)

    def boom(prompt):
        calls.append(prompt)
        raise TimeoutError("slow model")

    plan = build_take_plan(w, {}, request_fn=boom)
    assert len(calls) == 1 and plan["llm_calls"] == 1
    assert plan["llm_used"] is False and plan["llm_validation_errors"] == 0
    assert plan["groups"][0]["source"] == "fallback"
    assert plan["stats"]["fallback_groups"] == 1

    calls.clear()

    def unauthorized(prompt):
        calls.append(prompt)
        raise RuntimeError("provider down")

    plan = build_take_plan(w, {}, request_fn=unauthorized)
    assert len(calls) == 1 and plan["groups"][0]["source"] == "fallback"

    # Unavailable profile makes no call and falls back safely.
    monkeypatch.setattr(edit_profiles, "resolve_profile",
                        lambda tier=None, **kw: SimpleNamespace(available=False))
    plan = build_take_plan(w, {"tier": "go"})
    assert plan["llm_calls"] == 0 and plan["groups"][0]["source"] == "fallback"

    # Two fuzzy groups, one target per batch, slow first batch exhausts the
    # overall deadline -> second target falls back without another call.
    monkeypatch.setattr(take_selection, "MAX_LLM_BATCH_GROUPS", 1)
    monkeypatch.setenv("EDIT_TAKE_LLM_TIMEOUT_S", "0.05")
    two = sentence_words(U1, U1_FUZZY, U2, U2_FUZZY)

    def slow_first(prompt):
        data = prompt_data(prompt)
        assert len(data) == 1
        time.sleep(0.08)
        return json.dumps({"decisions": [{
            "group_id": data[0]["group_id"], "action": "keep_one",
            "keep_take": "t1", "reason_code": "more_complete",
        }]})

    plan = build_take_plan(two, {}, request_fn=slow_first)
    assert plan["stats"]["groups"] == 2
    assert plan["llm_calls"] == 1
    assert plan["groups"][0]["source"] == "llm" and plan["groups"][0]["kept"] == "t1"
    assert plan["groups"][1]["source"] == "fallback"
    assert plan["stats"]["fallback_groups"] == 1
    assert plan["llm_used"] is True


def test_profile_request_fn_timeout_override_and_legacy_positional(monkeypatch):
    from backend.pipeline import edit_profiles

    enable_llm(monkeypatch)
    monkeypatch.setenv("EDIT_TAKE_LLM_TIMEOUT_S", "9.25")
    w = sentence_words(S1, S1_FUZZY)

    def response_for(prompt):
        data = prompt_data(prompt)
        return json.dumps({"decisions": [{
            "group_id": data[0]["group_id"], "action": "keep_one",
            "keep_take": "t1", "reason_code": "more_complete",
        }]})

    seen = []

    class TimeoutProfile:
        available = True

        def request_fn(self, effort="medium", *, timeout=None):
            seen.append((effort, timeout))
            return response_for

    monkeypatch.setattr(edit_profiles, "resolve_profile",
                        lambda tier=None, **kw: TimeoutProfile())
    plan = build_take_plan(w, {"tier": "go", "effort": "high"})
    assert [seen[0][0], round(seen[0][1], 2)] == ["high", 9.25]
    assert plan["groups"][0]["source"] == "llm"
    assert plan["llm_calls"] == 1

    # Older custom profiles that accept only (effort) remain compatible.
    seen.clear()

    class LegacyProfile:
        available = True

        def request_fn(self, effort="medium"):
            seen.append(effort)
            return response_for

    monkeypatch.setattr(edit_profiles, "resolve_profile",
                        lambda tier=None, **kw: LegacyProfile())
    plan = build_take_plan(w, {"tier": "go", "effort": "low"})
    assert seen == ["low"]
    assert plan["groups"][0]["source"] == "llm"
    assert plan["llm_calls"] == 1


def test_no_groups_keep_all_noop_mic_check_summary_contract_and_audio_fallback(tmp_path):
    # No repeated units -> no groups and no drops.
    plan = build_take_plan(sentence_words(U1, U2), {})
    assert plan["groups"] == [] and plan["blocks"] == []
    assert plan["drop_ranges"] == []
    assert plan["kept_word_indices"] == list(range(len(sentence_words(U1, U2))))
    assert plan["summary"]["groups"] == []
    assert plan["summary"]["version"] == take_selection.VERSION
    assert plan["summary"]["mode"] == "active"
    assert plan["summary"]["llm_used"] is False
    assert plan["summary"]["stats"]["groups"] == 0
    assert set(plan["stage_timings_ms"]) >= {
        "segment_ms", "group_ms", "features_ms", "llm_ms", "decide_ms", "total_ms",
    }
    json.dumps(plan)  # JSON-safe

    # Mic-check cleanup is preserved from legacy behavior.
    mic = sentence_words("hello mic test one two here is my story today.")
    assert len(mic) == 10
    plan = build_take_plan(mic, {})
    assert plan["drop_ranges"] == [[0, 4]]
    assert plan["kept_word_indices"] == [5, 6, 7, 8, 9]
    # Never reduce below three words: safety net clears all drops.
    tiny_mic = sentence_words("hello mic test one two hi there")
    assert len(tiny_mic) == 7
    plan = build_take_plan(tiny_mic, {})
    assert plan["drop_ranges"] == []
    assert plan["kept_word_indices"] == list(range(7))

    # Long text is present in rich takes but bounded in the persisted summary.
    long_sentence = " ".join(f"longword{'a' * 12}{i}" for i in range(35)) + "."
    w_long = sentence_words(long_sentence, long_sentence)
    plan = build_take_plan(w_long, {})
    group = plan["groups"][0]
    assert group["exact"] is True
    for take in group["takes"]:
        assert len(take["words"]) == 35
        assert len(take["word_indices"]) == 35
        assert "score" in take
    summary_group = plan["summary"]["groups"][0]
    summary_take = summary_group["takes"][0]
    assert len(summary_take["text"]) <= take_selection.MAX_SUMMARY_TEXT + 3
    assert summary_take["text"].endswith("...")
    for key in ("score", "word_indices", "words"):
        assert key not in summary_take
    assert len(summary_group["takes"][0]["features"]) < len(group["takes"][0]["features"])
    assert set(summary_group) == {
        "id", "block_id", "takes", "action", "kept", "source", "reason_code",
    }
    json.dumps(plan["summary"])

    # Missing audio path degrades to text features instead of failing.
    plan = build_take_plan(sentence_words(S1, S1), {},
                           audio_path=str(tmp_path / "missing.wav"))
    assert plan["audio_degraded"] is True
    assert plan["groups"][0]["action"] == "keep_one"
