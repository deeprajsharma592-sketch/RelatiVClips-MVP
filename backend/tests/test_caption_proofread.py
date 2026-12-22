"""Tests for context-aware caption word proofreading."""
from __future__ import annotations

import json

from backend.captioning import proofread


def _sample_words():
    return [
        {"w": "Alex", "start": 0.0, "end": 0.3, "emph": False},
        {"w": "prayer,", "start": 0.3, "end": 0.7, "emph": False},
        {"w": "is", "start": 0.7, "end": 0.9, "emph": False},
        {"w": "fighting", "start": 0.9, "end": 1.3, "emph": False},
        {"w": "serial", "start": 1.3, "end": 1.7, "emph": False},
        {"w": "gun.", "start": 1.7, "end": 2.1, "emph": True},
    ]


def test_proofread_fixes_misheard_names_preserving_timestamps_and_punctuation():
    words = _sample_words()
    seen_prompt = {}

    def fake_llm(prompt: str) -> str:
        seen_prompt["text"] = prompt
        return json.dumps({"1": "Pereira", "4": "Ciryl", "5": "Gane"})

    fixed, count = proofread.proofread_clip_words(
        words,
        title="Alex Pereira vs Ciryl Gane UFC Breakdown",
        channel="Deep Waters",
        llm_callable=fake_llm,
    )

    assert count == 3
    assert "Alex Pereira vs Ciryl Gane" in seen_prompt["text"]
    assert "Deep Waters" in seen_prompt["text"]
    assert [w["w"] for w in fixed] == ["Alex", "Pereira,", "is", "fighting", "Ciryl", "Gane."]
    # Exact 1-to-1 timestamps and emphasis flags are untouched.
    for orig, out in zip(words, fixed):
        assert out["start"] == orig["start"]
        assert out["end"] == orig["end"]
        assert out["emph"] == orig["emph"]


def test_proofread_rejects_hallucinated_bulk_rewrites_and_invalid_entries():
    words = [{"w": f"word{i}", "start": i * 0.2, "end": (i + 1) * 0.2} for i in range(60)]

    # >25% rewrite attempt (20 of 60 words) -> rejected entirely
    bulk_patch = {str(i): f"changed{i}" for i in range(20)}
    out, count = proofread.proofread_clip_words(words, llm_callable=lambda _p: json.dumps(bulk_patch))
    assert count == 0
    assert out == words

    # Invalid indices, newlines, and multi-sentence injections are ignored while valid fix applies
    mixed_patch = {
        "999": "out_of_range",
        "-1": "negative",
        "1": "contains\nnewline",
        "2": "three separate words injected",
        "3": "validFix",
    }
    out2, count2 = proofread.proofread_clip_words(words, llm_callable=lambda _p: json.dumps(mixed_patch))
    assert count2 == 1
    assert out2[3]["w"] == "validFix"
    assert out2[1]["w"] == "word1"
    assert out2[2]["w"] == "word2"


def test_proofread_fails_open_on_llm_error_and_respects_disable_env(monkeypatch):
    words = _sample_words()

    def boom(_prompt: str) -> str:
        raise RuntimeError("network timeout")

    out, count = proofread.proofread_clip_words(words, llm_callable=boom)
    assert count == 0
    assert out == words

    monkeypatch.setenv("CAPTION_PROOFREAD_ENABLED", "0")
    called = []
    out2, count2 = proofread.proofread_clip_words(
        words,
        llm_callable=lambda p: (called.append(p), '{"1": "Pereira"}')[1],
    )
    assert count2 == 0
    assert called == []
    assert out2 == words


def test_proofread_clip_captions_updates_clip_and_edit_engine_in_place():
    words = _sample_words()
    clip = {
        "source_title": "Alex Pereira vs Ciryl Gane",
        "source_channel": "Deep Waters",
        "words": words,
        "edit_engine": {
            "transcript": {
                "words": [{"word": w["w"], "start": w["start"], "end": w["end"]} for w in words]
            }
        },
    }

    fixes = proofread.proofread_clip_captions(
        clip,
        llm_callable=lambda _p: '```json\n{"1": "Pereira", "4": "Ciryl", "5": "Gane"}\n```',
    )

    assert fixes == 3
    assert clip["caption_proofread_fixes"] == 3
    assert [w["w"] for w in clip["words"]] == ["Alex", "Pereira,", "is", "fighting", "Ciryl", "Gane."]
    assert [w["word"] for w in clip["edit_engine"]["transcript"]["words"]] == [
        "Alex", "Pereira,", "is", "fighting", "Ciryl", "Gane."
    ]


def test_provider_chain_prefers_groq_then_falls_back_to_jarvislabs(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "groq-test")
    monkeypatch.setenv("JARVISLABS_API_KEY", "jarvis-test")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    calls = []

    def fake_call(*, base_url, api_key, model, prompt, timeout_s, **kwargs):
        calls.append((base_url, api_key, model))
        if api_key == "groq-test":
            raise RuntimeError("groq 429")
        return '{"1": "Pereira"}'

    monkeypatch.setattr(proofread, "_call_openai_compatible", fake_call)
    out = proofread._call_proofread_llm("test prompt")

    assert out == '{"1": "Pereira"}'
    assert len(calls) == 2
    assert calls[0][1] == "groq-test"
    assert calls[1][1] == "jarvis-test"


def test_proofread_replaces_retired_v3_model_with_v41(monkeypatch):
    for key in ("GROQ_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    monkeypatch.setenv("OPENROUTER_PROOFREAD_MODEL", "deepseek/deepseek-chat")
    seen = {}

    def fake_call(**kwargs):
        seen.update(kwargs)
        return '{"1": "Pereira"}'

    monkeypatch.setattr(proofread, "_call_openai_compatible", fake_call)
    assert proofread._call_proofread_llm("test prompt") == '{"1": "Pereira"}'
    assert seen["model"] == "deepseek/deepseek-v4.1-flash-1017"
    assert seen["reasoning_effort"] == "none"


def test_proofread_prefers_native_v41_deepseek_before_openrouter(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("JARVISLABS_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")  # stale V3 value
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    calls = []

    def fake_call(**kwargs):
        calls.append(kwargs)
        return '{"1": "Pereira"}'

    monkeypatch.setattr(proofread, "_call_openai_compatible", fake_call)
    assert proofread._call_proofread_llm("test prompt") == '{"1": "Pereira"}'
    assert len(calls) == 1
    assert calls[0]["model"] == "deepseek-flash"
    assert calls[0]["base_url"] == "https://api.deepseek.com/v1"
    assert calls[0]["reasoning_effort"] == "none"


def test_proofread_skips_duplicate_call_unless_forced():
    clip = {"source_title": "Alex Pereira", "words": _sample_words()}
    calls = []

    def fake_llm(_prompt):
        calls.append(1)
        return '{"1": "Pereira"}'

    assert proofread.proofread_clip_captions(clip, llm_callable=fake_llm) == 1
    assert clip["_captions_proofread"] is True
    # Second call without force skips the LLM (already proofread on worker before GPU transfer)
    assert proofread.proofread_clip_captions(clip, llm_callable=fake_llm) == 1
    assert len(calls) == 1
    # Forced call (e.g. after local Whisper re-sync) runs again
    assert proofread.proofread_clip_captions(clip, llm_callable=fake_llm, force=True) == 0
    assert len(calls) == 2
