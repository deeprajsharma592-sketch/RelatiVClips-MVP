"""Offline mock tests for explicit clip counts 1..4 across selection, director, and LLM payloads."""

from __future__ import annotations

import json
import types

import pytest

from backend.pipeline.clip_count import (
    MAX_ALTERNATE_CLIPS,
    MAX_CLIPS_PER_RUN,
    clamp_alternate_count,
    clamp_clip_count,
    director_candidate_cap,
    resolve_target_clip_count,
    selection_max_output_tokens,
)
from backend.segmentation.recovery import select_checked_stories
from backend.segmentation.units import NarrativeUnit
from backend.taste.icl import (
    RELATIVSAUCE_SYSTEM_PROMPT,
    WORLD_CLASS_CLIPPER_SYSTEM_PROMPT,
    build_relativsauce_prompt,
    build_selection_prompt_v3,
    extract_clip_count_targets,
    parse_moment_response,
    select_system_prompt,
    selection_max_output_tokens_for_prompt,
)
from backend.taste.providers import ClaudeProvider
from backend.taste.staged_selection import (
    director_generate,
    recover_omitted_candidates,
    scout_candidates,
)


def _candidates(count: int = 30) -> list[dict]:
    return [
        {
            "index": i + 1,
            "start": float(i * 45),
            "end": float(i * 45 + 36),
            "hook_score": 0.85 - i * 0.01,
            "energy": 0.7,
            "narrative_unit": 1.0,
            "words_per_second": 3.0,
            "pause_before": 0.5,
            "pause_after": 0.5,
            "snippet": f"Story candidate {i + 1} opens with stakes and delivers a clear payoff.",
        }
        for i in range(count)
    ]


class _FakeHTTPResponse:
    status_code = 200

    def __init__(self, payload: dict):
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict:
        return self._payload


class _RecordingHTTPXClient:
    requests: list[dict] = []
    response_factory = None

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        type(self).requests.append({"url": url, "json": json, "headers": headers})
        if type(self).response_factory is not None:
            body = type(self).response_factory(url, json)
        else:
            body = {"status": "ok", "prompt_version": "selection-v3", "picks": []}
        if "api.anthropic.com" in url:
            return _FakeHTTPResponse({
                "content": [{"type": "text", "text": __import__("json").dumps(body)}],
                "usage": {"input_tokens": 120, "output_tokens": 45},
            })
        return _FakeHTTPResponse({
            "model": (json or {}).get("model", "mock"),
            "choices": [{"message": {"content": __import__("json").dumps(body)}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 45},
        })


@pytest.fixture
def recording_httpx(monkeypatch):
    import httpx

    _RecordingHTTPXClient.requests = []
    _RecordingHTTPXClient.response_factory = None
    monkeypatch.setattr(httpx, "Client", _RecordingHTTPXClient)
    return _RecordingHTTPXClient


def _set_chain_keys(monkeypatch, *, anthropic="", openrouter="", jarvis_key="", jarvis_url="", jarvis_model=""):
    import backend.llm.chain as chain_mod
    import backend.llm.openrouter_client as or_mod

    monkeypatch.setattr(chain_mod, "ANTHROPIC_API_KEY", anthropic)
    monkeypatch.setattr(chain_mod, "OPENROUTER_API_KEY", openrouter)
    monkeypatch.setattr(chain_mod, "JARVISLABS_API_KEY", jarvis_key)
    monkeypatch.setattr(chain_mod, "JARVISLABS_BASE_URL", jarvis_url or "https://models.example.invalid/v1")
    monkeypatch.setattr(chain_mod, "JARVISLABS_MODEL", jarvis_model or "deepseek-v4.1-flash-1017")
    monkeypatch.setattr(or_mod, "OPENROUTER_API_KEY", openrouter)
    for env_key, env_val in (
        ("ANTHROPIC_API_KEY", anthropic),
        ("OPENROUTER_API_KEY", openrouter),
        ("JARVISLABS_API_KEY", jarvis_key),
        ("EDIT_LLM_API_KEY", ""),
    ):
        if env_val:
            monkeypatch.setenv(env_key, env_val)
        else:
            monkeypatch.delenv(env_key, raising=False)
    return chain_mod, or_mod


def test_clip_count_helpers_enforce_bounds_and_scale():
    assert clamp_clip_count(0) == 1
    assert clamp_clip_count(9) == MAX_CLIPS_PER_RUN == 4
    assert clamp_alternate_count(-1) == 0
    assert clamp_alternate_count(9) == MAX_ALTERNATE_CLIPS == 3
    assert resolve_target_clip_count(3600, 4) == 4
    assert director_candidate_cap(1, 2) == 12
    assert director_candidate_cap(2, 2) == 16
    assert director_candidate_cap(3, 2) == 20
    assert director_candidate_cap(4, 2) == 24
    assert selection_max_output_tokens(4, 2, candidate_count=24) > selection_max_output_tokens(1, 2, candidate_count=12)


@pytest.mark.parametrize("clip_count", [1, 2, 3, 4])
def test_v3_prompt_and_dynamic_system_prompt_for_counts_1_to_4(clip_count):
    cands = _candidates(30)
    prompt = build_selection_prompt_v3(
        cands,
        {"title": "Long Podcast", "duration_s": 1800.0, "niche": "podcast", "language": "en"},
        max_picks=clip_count,
        alternate_picks=2,
    )
    expected_cap = director_candidate_cap(clip_count, 2)
    assert f"MAX_CLIPS: {clip_count}" in prompt
    assert "ALTERNATE_CLIPS: 2" in prompt
    assert f"CANDIDATES ({expected_cap}):" in prompt
    assert f"[{expected_cap}] " in prompt
    assert f"[{expected_cap + 1}] " not in prompt
    assert '"role": "<primary|alternate|reject>"' in prompt
    assert "never pad" in prompt.lower()

    assert extract_clip_count_targets(prompt) == (clip_count, 2)
    sys_prompt = select_system_prompt(prompt)
    assert sys_prompt.startswith(WORLD_CLASS_CLIPPER_SYSTEM_PROMPT)
    assert f"N = {clip_count}." in sys_prompt
    assert f"Select exactly {clip_count} distinct" in sys_prompt
    assert f"Primary stories requested: {clip_count}" in sys_prompt
    assert "Qualified alternates requested: up to 2" in sys_prompt
    assert f"mark at most {clip_count} picks as `role=\"primary\"`" in sys_prompt
    assert f"just to hit {clip_count} primaries" in sys_prompt


def test_v3_prompt_clamps_out_of_range_counts_and_v2_propagates():
    prompt_high = build_selection_prompt_v3(_candidates(30), {"title": "T", "duration_s": 1200}, max_picks=7, alternate_picks=9)
    assert extract_clip_count_targets(prompt_high) == (4, 3)
    assert "CANDIDATES (24):" in prompt_high

    v2 = build_relativsauce_prompt(
        [{"start": 0.0, "end": 35.0, "speaker": "A", "text": "Hook then payoff."}],
        [],
        {"title": "T", "duration_s": 600.0},
        max_picks=4,
        alternate_picks=2,
    )
    assert "max_clips: 4" in v2
    assert "alternate_clips: 2" in v2
    v2_sys = select_system_prompt(v2)
    assert v2_sys.startswith(RELATIVSAUCE_SYSTEM_PROMPT)
    assert "Primary clips requested: 4" in v2_sys
    assert "up to 2 qualified backup stories" in v2_sys


@pytest.mark.parametrize("clip_count", [1, 2, 3, 4])
def test_anthropic_haiku_direct_payload_receives_dynamic_system_and_caps(monkeypatch, recording_httpx, clip_count):
    _set_chain_keys(monkeypatch, anthropic="test-anthropic-key")

    prompt = build_selection_prompt_v3(
        _candidates(24),
        {"title": "Founder Interview", "duration_s": 1500.0},
        max_picks=clip_count,
        alternate_picks=2,
    )
    raw, provider = director_generate(prompt)
    assert provider == "anthropic_direct_haiku_5_5"
    assert json.loads(raw)["picks"] == []

    req = recording_httpx.requests[-1]
    assert req["url"] == "https://api.anthropic.com/v1/messages"
    payload = req["json"]
    assert payload["model"] == "claude-haiku-5-5"
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["max_tokens"] == selection_max_output_tokens_for_prompt(prompt)
    assert isinstance(payload["system"], list)
    sys_text = payload["system"][0]["text"]
    assert f"Primary stories requested: {clip_count}" in sys_text
    assert "Qualified alternates requested: up to 2" in sys_text
    assert "Never pad:" in sys_text
    assert payload["messages"] == [{"role": "user", "content": prompt}]


def test_openrouter_haiku_and_jarvislabs_and_openrouter_deepseek_payloads_for_count_4(monkeypatch, recording_httpx):
    prompt = build_selection_prompt_v3(
        _candidates(24),
        {"title": "Four Clip Episode", "duration_s": 2400.0},
        max_picks=4,
        alternate_picks=2,
    )
    expected_tokens = selection_max_output_tokens_for_prompt(prompt)

    # 1) OpenRouter Haiku 5.5 via director_generate when Anthropic key is absent
    _chain_mod, or_mod = _set_chain_keys(monkeypatch, openrouter="test-or-key")
    _, provider = director_generate(prompt)
    assert provider == "openrouter_haiku_5_5"
    or_payload = recording_httpx.requests[-1]["json"]
    assert or_payload["model"] == "anthropic/claude-haiku-5.5"
    assert or_payload["max_tokens"] == expected_tokens
    assert "Primary stories requested: 4" in or_payload["messages"][0]["content"]
    assert "Qualified alternates requested: up to 2" in or_payload["messages"][0]["content"]
    assert or_payload["messages"][1]["content"] == prompt

    # 2) OpenRouter DeepSeek direct call
    or_mod.generate_deepseek(prompt)
    ds_payload = recording_httpx.requests[-1]["json"]
    assert ds_payload["model"] == "deepseek/deepseek-v4.1-flash-1017"
    assert ds_payload["max_tokens"] == expected_tokens
    assert "Primary stories requested: 4" in ds_payload["messages"][0]["content"]

    # 3) JarvisLabs DeepSeek via director_generate
    chain_mod, _ = _set_chain_keys(
        monkeypatch,
        jarvis_key="test-jl-key",
        jarvis_url="https://models.example.invalid/v1",
        jarvis_model="deepseek-v4.1-flash-1017",
    )
    _, provider_jl = director_generate(prompt)
    assert provider_jl == chain_mod.JARVISLABS_PROVIDER
    jl_payload = recording_httpx.requests[-1]["json"]
    assert jl_payload["max_tokens"] == expected_tokens
    assert "Primary stories requested: 4" in jl_payload["messages"][0]["content"]
    assert jl_payload["messages"][1]["content"] == prompt


def test_claude_provider_sends_dynamic_system_and_scaled_tokens(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    captured = []

    class _FakeAnthropic:
        class Anthropic:
            def __init__(self, api_key):
                self.messages = types.SimpleNamespace(create=self._create)

            def _create(self, **kwargs):
                captured.append(kwargs)
                return types.SimpleNamespace(
                    content=[types.SimpleNamespace(type="text", text='{"picks": []}')]
                )

    provider = ClaudeProvider()
    monkeypatch.setattr(provider, "_anthropic", _FakeAnthropic)
    monkeypatch.setattr(provider, "_client", None)

    prompt = build_selection_prompt_v3(_candidates(24), {"title": "T", "duration_s": 1800}, max_picks=4, alternate_picks=2)
    assert provider.generate(prompt) == '{"picks": []}'
    assert captured
    sent = captured[0]
    assert sent["thinking"] == {"type": "disabled"}
    assert sent["max_tokens"] == selection_max_output_tokens_for_prompt(prompt)
    assert "Primary stories requested: 4" in sent["system"]


def test_director_generate_injects_targets_when_passed_explicitly(monkeypatch, recording_httpx):
    _set_chain_keys(monkeypatch, anthropic="test-anthropic-key")

    base_prompt = "SELECTION_PROMPT_VERSION: selection-v3\nMAX_CLIPS: 2\nCANDIDATES (12):\n[1] t=0-35s"
    director_generate(base_prompt, max_clips=4, alternate_clips=2)
    payload = recording_httpx.requests[-1]["json"]
    assert "MAX_CLIPS: 4" in payload["messages"][0]["content"]
    assert "ALTERNATE_CLIPS: 2" in payload["messages"][0]["content"]
    assert "Primary stories requested: 4" in payload["system"][0]["text"]


def test_scout_candidates_propagates_count_1_to_4_and_dynamic_system_prompt(monkeypatch, recording_httpx):
    _set_chain_keys(
        monkeypatch,
        jarvis_key="test-jl-key",
        jarvis_url="https://models.example.invalid/v1",
        jarvis_model="deepseek-v4.1-flash-1017",
    )

    segs = [
        {"start": float(i * 10), "end": float(i * 10 + 10), "text": f"Segment {i} with story content."}
        for i in range(6)
    ]
    scout_candidates(segs, requested_count=4, alternate_count=2, max_duration=58.75, video_meta={"title": "Demo", "duration_s": 60})
    payload = recording_httpx.requests[-1]["json"]
    sys_msg = payload["messages"][0]["content"]
    user_msg = payload["messages"][1]["content"]
    assert "SCOUT TARGET CONTRACT" in sys_msg
    assert "exactly 4 distinct primary" in sys_msg
    assert "up to 2 qualified alternate" in sys_msg
    assert '"requested_clips": 4' in user_msg
    assert '"alternate_clips": 2' in user_msg
    assert "Find up to 24 genuinely strong" in user_msg
    assert "to 58.75 seconds" in user_msg


def test_youtube_moment_pipeline_propagates_count_4_to_actual_haiku_http_payload(monkeypatch, tmp_path, recording_httpx):
    from backend.pipeline.moment_detector import Moment
    from backend.routers import youtube_router
    import backend.pipeline.cache as cache_mod
    import backend.pipeline.critic as critic_mod
    import backend.segmentation as seg_mod
    import backend.signals as signals_mod

    _set_chain_keys(monkeypatch, anthropic="test-anthropic-key")

    fake_video = tmp_path / "seg.mp4"
    fake_video.write_bytes(b"mp4data")

    moments = [
        Moment(
            index=i + 1,
            start=float(i * 45),
            end=float(i * 45 + 36),
            signal_type="density",
            score=0.90 - i * 0.02,
            snippet=f"Speaker tells complete story {i + 1} from beginning to final punchline.",
        )
        for i in range(12)
    ]
    info = {
        "duration_s": 600.0,
        "source": "captions",
        "transcript": {
            "video_id": "vid_count4",
            "title": "Four Story Episode",
            "language": "en",
            "segments": [
                {"start": m.start, "end": m.end, "text": m.snippet}
                for m in moments
            ],
        },
    }

    def fake_response(_url, req_json):
        return {
            "status": "ok",
            "prompt_version": "selection-v3",
            "picks": [
                {
                    "moment_index": i + 1,
                    "start": moments[i].start,
                    "end": moments[i].end,
                    "score": 90 - i * 3,
                    "role": "primary" if i < 4 else ("alternate" if i < 6 else "reject"),
                    "chosen": i < 4,
                    "title": f"Distinct Story {i + 1}",
                    "hook_quote": f"Speaker tells complete story {i + 1}",
                    "payoff_quote": "final punchline.",
                    "description": f"Story {i + 1} breakdown for viewers.",
                    "hashtags": ["#Podcast", "#Stories", "#Clips"],
                    "reason": f"Complete arc {i + 1}",
                }
                for i in range(8)
            ],
        }

    recording_httpx.response_factory = fake_response
    monkeypatch.setattr(signals_mod, "fetch_youtube_replay_signal", lambda _u: None)
    monkeypatch.setattr(seg_mod, "refine_clip_candidate", lambda p, _nu: (p, None))
    monkeypatch.setattr(seg_mod, "run_clip_check_pass", lambda cand, _nu, llm_callable=None: (True, cand))
    monkeypatch.setattr(cache_mod, "get_cached_segment", lambda *_a, **_kw: fake_video)
    monkeypatch.setattr(
        critic_mod,
        "run_critic_loop",
        lambda **kw: {
            "file_path": str(fake_video),
            "clip_id": f"c_{kw['clip_index']}",
            "duration_s": 36.0,
            "start": kw["clip"]["start"],
            "end": kw["clip"]["end"],
        },
    )

    result = youtube_router._run_moment_pipeline(
        url="https://youtu.be/vid_count4",
        task_id="task-count-4",
        moments=moments,
        top_for_surgery=moments,
        prompt="unused",
        video_meta={"title": "Four Story Episode", "duration_s": 600.0},
        video_duration_s=600.0,
        callback=lambda *a, **kw: None,
        info=info,
        target_clip_count=4,
        explicit_clip_request=4,
        enable_editing=False,
    )

    assert len(result["clips"]) == 4
    assert result["target_clip_count"] == 4
    haiku_req = next(r for r in recording_httpx.requests if "api.anthropic.com" in r["url"])
    payload = haiku_req["json"]
    sys_text = payload["system"][0]["text"]
    user_text = payload["messages"][0]["content"]
    assert "Primary stories requested: 4" in sys_text
    assert "Qualified alternates requested: up to 2" in sys_text
    assert "MAX_CLIPS: 4" in user_text
    assert "ALTERNATE_CLIPS: 2" in user_text


def test_schema_parsing_caps_and_no_padding_and_tier_order():
    # Over-eager model returns 5 primaries and 3 alternates when cap is 4 + 2.
    raw = json.dumps({
        "status": "ok",
        "prompt_version": "selection-v3",
        "picks": [
            {"moment_index": 1, "start": 0, "end": 35, "score": 91, "role": "primary", "chosen": True, "title": "Story One"},
            {"moment_index": 2, "start": 45, "end": 80, "score": 88, "role": "primary", "chosen": True, "title": "Story Two"},
            {"moment_index": 3, "start": 90, "end": 125, "score": 84, "role": "primary", "chosen": True, "title": "Story Three"},
            {"moment_index": 4, "start": 135, "end": 170, "score": 80, "role": "primary", "chosen": True, "title": "Story Four"},
            {"moment_index": 5, "start": 180, "end": 215, "score": 76, "role": "primary", "chosen": True, "title": "Overflow Five"},
            {"moment_index": 6, "start": 225, "end": 260, "score": 74, "role": "alternate", "chosen": False, "title": "Alt Six"},
            {"moment_index": 7, "start": 270, "end": 305, "score": 71, "role": "alternate", "chosen": False, "title": "Alt Seven"},
            {"moment_index": 8, "start": 315, "end": 350, "score": 68, "role": "alternate", "chosen": False, "title": "Alt Eight"},
        ],
    })
    parsed = parse_moment_response(raw, max_picks=4, alternate_picks=2)
    primaries = [p for p in parsed if p["role"] == "primary"]
    alternates = [p for p in parsed if p["role"] == "alternate"]
    rejects = [p for p in parsed if p["role"] == "reject"]
    assert [p["moment_index"] for p in primaries] == [1, 2, 3, 4]
    assert all(p["chosen"] is True for p in primaries)
    assert [p["moment_index"] for p in alternates] == [5, 6]
    assert all(p["chosen"] is False and p["is_alternate"] is True for p in alternates)
    assert [p["moment_index"] for p in rejects] == [7, 8]

    # Never pads when source only has 2 qualifying stories for a 4-clip request.
    sparse = parse_moment_response(json.dumps({
        "status": "ok",
        "picks": [
            {"moment_index": 1, "start": 0, "end": 35, "score": 85, "role": "primary"},
            {"moment_index": 2, "start": 45, "end": 80, "score": 79, "role": "primary"},
        ],
    }), max_picks=4, alternate_picks=2)
    assert len(sparse) == 2
    assert all(p["role"] == "primary" and p["chosen"] is True for p in sparse)

    # Qualified alternate beats a higher-scoring reject in select_checked_stories.
    units = [
        NarrativeUnit(0, 0.0, 35.0, "First complete story opens cleanly and resolves."),
        NarrativeUnit(1, 45.0, 80.0, "Second candidate had a rejected flaw in the source."),
        NarrativeUnit(2, 90.0, 125.0, "Third qualified alternate opens cleanly and lands its point."),
    ]
    picks = [
        {"moment_index": 1, "start": 0.0, "end": 35.0, "score": 86, "role": "primary", "chosen": True, "confidence": 0.9, "verified": True},
        {"moment_index": 2, "start": 45.0, "end": 80.0, "score": 78, "role": "reject", "chosen": False, "confidence": 0.4, "verified": False},
        {"moment_index": 3, "start": 90.0, "end": 125.0, "score": 73, "role": "alternate", "chosen": False, "is_alternate": True, "confidence": 0.8, "verified": True},
    ]
    selected = select_checked_stories(
        picks, units, target=1, window=None, duration=150.0, max_duration=None,
        report=lambda _m: None, reserve_count=1,
    )
    assert [round(c["start"], 1) for c in selected] == [0.0, 90.0]


def test_recover_omitted_candidates_supports_count_4_and_alternates():
    picks = [
        {"moment_index": 1, "start": 0, "end": 35, "role": "primary", "chosen": True},
        {"moment_index": 2, "start": 45, "end": 80, "role": "primary", "chosen": True},
    ]
    cands = [{"start": i * 45, "end": i * 45 + 35} for i in range(6)]
    calls = []

    def fake_gen(recovery_prompt: str):
        calls.append(recovery_prompt)
        return json.dumps({
            "picks": [
                {"moment_index": 3, "start": 90, "end": 125, "role": "primary", "chosen": True, "score": 81},
                {"moment_index": 4, "start": 135, "end": 170, "role": "primary", "chosen": True, "score": 77},
                {"moment_index": 5, "start": 180, "end": 215, "role": "alternate", "chosen": False, "score": 72},
            ]
        }), "mock"

    recovered = recover_omitted_candidates(
        picks, cands, 4, fake_gen, parse_moment_response, "PROMPT", alternate_count=2,
    )
    assert len(calls) == 1
    assert "indices [3, 4, 5, 6]" in calls[0]
    assert "Return exactly 2 additional distinct complete primary stories" in calls[0]
    assert "up to 2 qualified alternate(s)" in calls[0]
    assert [p["moment_index"] for p in recovered] == [1, 2, 3, 4, 5]
    assert recovered[-1]["role"] == "alternate" and recovered[-1]["chosen"] is False
