"""Unit tests for Phase 8 ``backend.pipeline.creative_director``.

Everything here runs offline: the gateway transport is either injected or the
whole gateway is a ``MockGateway`` returning canned :class:`DirectorResponse`
turns. No API key, network, ffmpeg or render is required.
"""

from __future__ import annotations

import copy
import json

import pytest

from backend.pipeline.creative_director import (
    ANTHROPIC_MESSAGES_URL,
    CreativeDirectorAgent,
    CreativeDirectorError,
    DirectorGatewayError,
    DirectorModelConfig,
    DirectorModelGateway,
    DirectorResponse,
    StoryboardPlan,
    ToolCall,
    build_director_prompt,
    build_director_system_prompt,
    director_tool_specs,
    plan_storyboard,
)
from director_skills import select_skills_for_context
from schemas.edit import EditDocumentV2, validate_edit_document
from schemas.media_context import (
    AudioContext,
    CreativeContextPacket,
    HookPayoffSpan,
    HookPayoffSummary,
    MediaMetadata,
    SemanticBeat,
    SubjectTrack,
    VisualSceneDescriptor,
)

HASH = "a" * 64


# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #


def make_packet() -> CreativeContextPacket:
    """A small but structurally rich packet (hook -> info -> reveal)."""
    return CreativeContextPacket(
        clip_id="phase8_demo",
        media=MediaMetadata(
            source_path="data/fixtures/sample_5s.mp4",
            duration_s=6.0,
            fps=30,
            width=1080,
            height=1920,
        ),
        semantic_beats=[
            SemanticBeat(
                beat_id="b1",
                t0=0.0,
                t1=1.5,
                role="hook",
                text="Nobody tells you this about editing",
                word_count=7,
                keywords=["editing"],
                energy_level="high",
                score=0.9,
            ),
            SemanticBeat(
                beat_id="b2",
                t0=1.5,
                t1=4.0,
                role="info",
                text="We tested 42 variants and only three won",
                word_count=9,
                keywords=["42", "variants"],
                energy_level="medium",
                score=0.6,
            ),
            SemanticBeat(
                beat_id="b3",
                t0=4.0,
                t1=6.0,
                role="reveal",
                text="The winner was the quietest cut",
                word_count=7,
                keywords=["winner", "quiet"],
                energy_level="high",
                score=0.8,
            ),
        ],
        hook_payoff=HookPayoffSummary(
            hook=HookPayoffSpan(t0=0.0, t1=1.5, text="Nobody tells you this", strength=0.9),
            payoff=HookPayoffSpan(t0=4.0, t1=6.0, text="the quietest cut", strength=0.8),
            has_valley_to_peak=True,
            arc_score=0.82,
        ),
        visual_scenes=[
            VisualSceneDescriptor(
                scene_id="s1",
                t0=0.0,
                t1=3.0,
                shot_index=0,
                subject_count=1,
                motion_intensity=0.4,
                tags=["portrait", "talking_head"],
            ),
            VisualSceneDescriptor(
                scene_id="s2",
                t0=3.0,
                t1=6.0,
                shot_index=1,
                subject_count=1,
                motion_intensity=0.2,
                tags=["portrait", "reveal"],
            ),
        ],
        audio=AudioContext(mean_energy=0.4, peak_energy=0.9, speech_ratio=0.8),
        subjects=[
            SubjectTrack(
                track_id=1,
                label="speaker",
                is_primary=True,
                t0=0.0,
                t1=6.0,
                safe_text_zone="bottom",
            )
        ],
        primary_subject_id=1,
        transcript_text="Nobody tells you this about editing. We tested 42 variants and only three won.",
        word_count=23,
        summary_tags=["talking_head", "editorial"],
    )


def base_document(duration: float = 6.0, fps: int = 30) -> dict:
    """A minimal valid V2 document with no filesystem dependency."""
    return {
        "clip_id": "phase8_demo",
        "fps": fps,
        "size": [1080, 1920],
        "duration": duration,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "tracks": [
            {
                "id": "v1",
                "kind": "video",
                "clips": [{"id": "c1", "t0": 0.0, "t1": duration, "node_ids": []}],
            }
        ],
        "scene": [],
        "transitions": [],
        "audio_cues": [],
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "2.0.0"},
    }


class MockGateway:
    """A scripted gateway: pops one canned response per model turn."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, messages, *, tools=None, system=None, **kwargs):
        self.calls.append(
            {
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "system": system,
                "kwargs": kwargs,
            }
        )
        if not self.responses:
            raise AssertionError("MockGateway ran out of scripted responses")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def tool_call(call_id: str, name: str, arguments: dict) -> ToolCall:
    return ToolCall(id=call_id, name=name, arguments=arguments)


# --------------------------------------------------------------------------- #
# Config / provider selection
# --------------------------------------------------------------------------- #


def test_claude_haiku_config_uses_native_anthropic_messages():
    config = DirectorModelConfig.claude_haiku(api_key="test-key")
    assert config.provider == "anthropic"
    assert config.model == "claude-haiku-5-5"
    assert config.endpoint == ANTHROPIC_MESSAGES_URL
    headers = config.headers()
    assert headers["x-api-key"] == "test-key"
    assert headers["anthropic-version"] == "2023-06-01"


def test_openai_compatible_config_joins_chat_completions():
    config = DirectorModelConfig.openai_compatible(
        base_url="https://models.jarvislabs.net/v1/",
        model="deepseek-v4.1-flash-1017",
        api_key="jl-key",
    )
    assert config.provider == "openai"
    assert config.endpoint == "https://models.jarvislabs.net/v1/chat/completions"
    assert config.headers()["Authorization"] == "Bearer jl-key"

    explicit = DirectorModelConfig.openai_compatible(
        base_url="http://localhost:8000/v1/chat/completions",
        model="local-model",
    )
    assert explicit.endpoint == "http://localhost:8000/v1/chat/completions"


def test_jarvislabs_factory_reads_env_for_benchmarks(monkeypatch):
    monkeypatch.setenv("JARVISLABS_BASE_URL", "https://bench.example/v1")
    monkeypatch.setenv("JARVISLABS_MODEL", "bench-model")
    monkeypatch.setenv("JARVISLABS_API_KEY", "bench-key")
    config = DirectorModelConfig.jarvislabs()
    assert config.base_url == "https://bench.example/v1"
    assert config.model == "bench-model"
    assert config.api_key == "bench-key"


def test_jarvislabs_factory_falls_back_to_edit_llm_key(monkeypatch):
    monkeypatch.delenv("JARVISLABS_API_KEY", raising=False)
    monkeypatch.setenv("EDIT_LLM_API_KEY", "shared-edit-key")

    config = DirectorModelConfig.jarvislabs()

    assert config.api_key == "shared-edit-key"


def test_invalid_provider_is_rejected():
    with pytest.raises(ValueError, match="provider"):
        DirectorModelConfig(provider="mystery")


# --------------------------------------------------------------------------- #
# Gateway wire rendering / response parsing
# --------------------------------------------------------------------------- #


def test_anthropic_wire_format_and_tool_use_parsing():
    captured = {}

    def fake_request(url, headers, payload, timeout):
        captured.update(url=url, headers=headers, payload=payload, timeout=timeout)
        return {
            "model": "claude-haiku-5-5",
            "content": [
                {"type": "text", "text": "Adding a caption."},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "add_caption",
                    "input": {"t0": 0.0, "t1": 1.5, "words": ["Big", "idea"]},
                },
            ],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 100, "output_tokens": 20},
        }

    gateway = DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=fake_request,
    )
    response = gateway.complete(
        [
            {"role": "user", "content": "Build the edit."},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "call_a", "name": "read_document", "arguments": {}}],
            },
            {
                "role": "tool",
                "tool_call_id": "call_a",
                "name": "read_document",
                "content": '{"ok": true}',
            },
        ],
        tools=[{"name": "add_caption", "description": "Add", "parameters": {"type": "object"}}],
        system="You are the director.",
    )

    payload = captured["payload"]
    assert captured["url"] == ANTHROPIC_MESSAGES_URL
    assert payload["system"] == "You are the director."
    assert payload["tools"][0]["name"] == "add_caption"
    assert payload["tools"][0]["input_schema"] == {"type": "object"}
    # tool result renders as an Anthropic user block
    assert payload["messages"][-1]["role"] == "user"
    assert payload["messages"][-1]["content"][0]["type"] == "tool_result"
    # assistant tool_use block is reconstructed
    assert payload["messages"][1]["content"][0]["type"] == "tool_use"

    assert response.text == "Adding a caption."
    assert response.stop_reason == "tool_use"
    assert response.usage == {"input_tokens": 100, "output_tokens": 20}
    assert response.has_tool_calls
    call = response.tool_calls[0]
    assert call.name == "add_caption"
    assert call.id == "toolu_1"
    assert call.arguments == {"t0": 0.0, "t1": 1.5, "words": ["Big", "idea"]}
    assert call.arguments_error is None


def test_openai_wire_format_and_tool_call_parsing():
    captured = {}

    def fake_request(url, headers, payload, timeout):
        captured.update(url=url, headers=headers, payload=payload)
        return {
            "model": "bench-model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Working.",
                        "tool_calls": [
                            {
                                "id": "call_9",
                                "type": "function",
                                "function": {
                                    "name": "add_caption",
                                    "arguments": json.dumps({"t0": 0.0, "t1": 1.0}),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10},
        }

    gateway = DirectorModelGateway(
        DirectorModelConfig.openai_compatible(
            base_url="https://bench.example/v1",
            model="bench-model",
            api_key="bench-key",
        ),
        request_fn=fake_request,
    )
    response = gateway.complete(
        [{"role": "user", "content": "Build the edit."}],
        tools=director_tool_specs(["add_caption"]),
        system="You are the director.",
    )

    payload = captured["payload"]
    assert captured["url"] == "https://bench.example/v1/chat/completions"
    assert payload["messages"][0] == {"role": "system", "content": "You are the director."}
    assert payload["tools"][0]["type"] == "function"
    assert payload["tools"][0]["function"]["name"] == "add_caption"
    assert response.text == "Working."
    assert response.stop_reason == "tool_calls"
    assert response.usage == {"prompt_tokens": 50, "completion_tokens": 10}
    assert response.tool_calls[0].arguments == {"t0": 0.0, "t1": 1.0}


def test_malformed_tool_arguments_are_reported_not_raised():
    def fake_request(url, headers, payload, timeout):
        return {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_bad",
                                "function": {"name": "add_caption", "arguments": "{not json"},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    gateway = DirectorModelGateway(
        DirectorModelConfig.openai_compatible(
            base_url="https://bench.example/v1", model="bench", api_key="k"
        ),
        request_fn=fake_request,
    )
    response = gateway.complete([{"role": "user", "content": "x"}])
    call = response.tool_calls[0]
    assert call.arguments == {}
    assert "not valid JSON" in call.arguments_error


def test_missing_api_key_raises_before_network(monkeypatch):
    for name in (
        "ANTHROPIC_API_KEY",
        "DIRECTOR_API_KEY",
        "JARVISLABS_API_KEY",
        "EDIT_LLM_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    gateway = DirectorModelGateway(DirectorModelConfig.claude_haiku())
    with pytest.raises(DirectorGatewayError, match="no API key"):
        gateway.complete([{"role": "user", "content": "hi"}])


def test_http_error_is_wrapped(monkeypatch):
    gateway = DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="k"),
        request_fn=lambda *args: (_ for _ in ()).throw(DirectorGatewayError("HTTP 500")),
    )
    with pytest.raises(DirectorGatewayError, match="HTTP 500"):
        gateway.complete([{"role": "user", "content": "hi"}])


# --------------------------------------------------------------------------- #
# Storyboard planning
# --------------------------------------------------------------------------- #


def test_plan_storyboard_maps_beats_roles_and_skills():
    packet = make_packet()
    skills = select_skills_for_context(packet, max_skills=2)
    plan = plan_storyboard(packet, skills)

    assert isinstance(plan, StoryboardPlan)
    assert plan.clip_id == "phase8_demo"
    assert plan.duration_s == 6.0
    assert [beat.beat_id for beat in plan.beats] == ["b1", "b2", "b3"]
    assert [beat.role for beat in plan.beats] == ["hook", "info", "reveal"]
    assert plan.beats[0].skill in {skill.name for skill in skills}
    # the reveal should prefer depth typography whenever it is available
    if "depth_typography" in plan.skills:
        assert plan.beats[2].skill == "depth_typography"
    assert plan.thesis.startswith("Nobody tells you this")
    assert "valley-to-peak" in plan.arc

    block = plan.render_prompt_block()
    assert "## Storyboard" in block
    assert "| b2 |" in block
    assert "reveal" in block

    payload = plan.to_dict()
    assert payload["beats"][1]["role"] == "info"
    assert payload["skills"] == [skill.name for skill in skills]


def test_plan_storyboard_falls_back_when_packet_has_no_beats():
    packet = CreativeContextPacket(
        clip_id="empty",
        media=MediaMetadata(duration_s=3.0),
    )
    plan = plan_storyboard(packet, [])
    assert len(plan.beats) == 1
    assert plan.beats[0].t0 == 0.0
    assert plan.beats[0].t1 == 3.0
    assert "flat packet arc" in plan.arc


def test_director_prompts_include_skills_storyboard_and_contract():
    packet = make_packet()
    skills = select_skills_for_context(packet, max_skills=2)
    plan = plan_storyboard(packet, skills)
    system = build_director_system_prompt(skills)
    user = build_director_prompt(
        packet,
        plan,
        document=base_document(),
        tool_names=["add_caption", "validate_document"],
    )

    assert "EditDocumentV2" in system
    assert "max" not in system.lower() or "max_steps" not in system
    assert "Storyboard" in user
    assert "42 variants" in user
    assert "Current document (base)" in user
    assert "add_caption, validate_document" in user
    for skill in skills:
        assert f"`{skill.name}`" in system


# --------------------------------------------------------------------------- #
# Agent: bounded tool loop
# --------------------------------------------------------------------------- #


def test_agent_authors_valid_document_with_real_tool_dispatch():
    packet = make_packet()
    gateway = MockGateway(
        [
            DirectorResponse(
                text="Captioning the hook.",
                tool_calls=[
                    tool_call(
                        "call_1",
                        "add_caption",
                        {
                            "document": base_document(),
                            "t0": 0.0,
                            "t1": 1.5,
                            "words": ["Nobody", "tells", "you"],
                            "emphasis": [0],
                            "anim": "pop",
                        },
                    )
                ],
                stop_reason="tool_use",
            ),
            DirectorResponse(
                text="Validating.",
                tool_calls=[tool_call("call_2", "validate_document", {})],
                stop_reason="tool_use",
            ),
            DirectorResponse(text="Delivered the hook-led cut.", stop_reason="end_turn"),
        ]
    )
    agent = CreativeDirectorAgent(gateway, max_steps=5)
    result = agent.run(packet, base_document=base_document())

    assert result.ok, result.errors
    assert result.stop_reason == "final"
    assert len(gateway.calls) == 3
    assert len(result.steps) == 3
    assert isinstance(result.document_model, EditDocumentV2)
    assert len(result.document_model.captions) == 1
    assert result.document_model.captions[0].words[0].w == "Nobody"
    assert validate_edit_document(result.document) == []
    assert result.skill_names
    assert result.storyboard.clip_id == "phase8_demo"

    # The gateway must receive provider-neutral tools and the skill system prompt.
    first_call = gateway.calls[0]
    assert any(tool["name"] == "add_caption" for tool in first_call["tools"])
    assert "Editing skills" in first_call["system"]

    # The second turn must carry the first tool result back to the model.
    follow_up = gateway.calls[1]["messages"]
    assert any(message["role"] == "tool" and message["name"] == "add_caption" for message in follow_up)
    tool_message = next(message for message in follow_up if message["role"] == "tool")
    summary = json.loads(tool_message["content"])
    assert summary["ok"] is True
    assert summary["caption_index"] == 0
    assert summary["document"].startswith("<updated EditDocumentV2")


def test_agent_never_exceeds_max_steps():
    packet = make_packet()
    always_tool = DirectorResponse(
        text="Reading.",
        tool_calls=[tool_call("call_x", "read_document", {"path": "$.duration"})],
        stop_reason="tool_use",
    )
    gateway = MockGateway([always_tool for _ in range(10)])
    agent = CreativeDirectorAgent(gateway, max_steps=3)
    result = agent.run(packet, base_document=base_document())

    assert len(gateway.calls) == 3
    assert len(result.steps) == 3
    assert result.stop_reason == "max_steps"
    # The base document was already valid, so the authoring outcome is still valid.
    assert result.ok
    assert result.document_model is not None


def test_agent_auto_injects_latest_document_into_document_tools():
    packet = make_packet()
    seen = {}

    def fake_dispatch(name, arguments):
        seen[name] = copy.deepcopy(arguments)
        if name == "add_caption":
            doc = copy.deepcopy(arguments["document"])
            doc["captions"] = [
                {
                    "t0": 0.0,
                    "t1": 1.0,
                    "words": [{"w": "Big", "t0": 0.0, "t1": 1.0}],
                    "emphasis": [],
                    "anim": "pop",
                }
            ]
            return {"ok": True, "document": doc, "validation_errors": []}
        return {"ok": True, "errors": [], "error_count": 0}

    gateway = MockGateway(
        [
            DirectorResponse(
                tool_calls=[
                    tool_call(
                        "call_1",
                        "add_caption",
                        {"t0": 0.0, "t1": 1.0, "words": ["Big"]},
                    )
                ],
                stop_reason="tool_use",
            ),
            DirectorResponse(text="done", stop_reason="end_turn"),
        ]
    )
    agent = CreativeDirectorAgent(gateway, max_steps=3, tool_dispatch=fake_dispatch)
    stale = base_document()
    stale["captions"] = []  # the model never receives a document argument
    result = agent.run(packet, base_document=stale)

    assert result.ok
    assert seen["add_caption"]["document"]["clip_id"] == "phase8_demo"
    # the fake returned a caption, which the agent adopts before validation
    assert result.document["captions"]


def test_agent_create_document_flow_with_injected_dispatcher():
    packet = make_packet()
    calls = []

    def fake_dispatch(name, arguments):
        calls.append((name, copy.deepcopy(dict(arguments))))
        if name == "create_document":
            return {"ok": True, "document": base_document(), "validation_errors": []}
        return {"ok": False, "error": "unexpected"}

    gateway = MockGateway(
        [
            DirectorResponse(
                tool_calls=[
                    tool_call(
                        "call_1",
                        "create_document",
                        {
                            "clip_id": "phase8_demo",
                            "source_path": "data/fixtures/sample_5s.mp4",
                            "duration_s": 6.0,
                        },
                    )
                ],
                stop_reason="tool_use",
            ),
            DirectorResponse(text="Created.", stop_reason="end_turn"),
        ]
    )
    agent = CreativeDirectorAgent(gateway, max_steps=3, tool_dispatch=fake_dispatch)
    result = agent.run(packet)

    assert result.ok
    assert result.document_model is not None
    assert calls[0][0] == "create_document"
    assert calls[0][1]["clip_id"] == "phase8_demo"
    # The base-less prompt told the model to create first.
    assert "No base document was supplied" in gateway.calls[0]["messages"][0]["content"]


def test_agent_reports_tool_errors_and_can_still_finish():
    packet = make_packet()
    gateway = MockGateway(
        [
            DirectorResponse(
                tool_calls=[tool_call("call_1", "not_a_real_tool", {})],
                stop_reason="tool_use",
            ),
            DirectorResponse(text="Recovered.", stop_reason="end_turn"),
        ]
    )
    agent = CreativeDirectorAgent(gateway, max_steps=3)
    result = agent.run(packet, base_document=base_document())

    assert result.ok
    failed = result.steps[0].tool_results[0]
    assert failed["ok"] is False
    assert "unknown tool" in failed["error"]


def test_agent_no_document_is_not_ok():
    packet = make_packet()
    gateway = MockGateway([DirectorResponse(text="I have no idea.", stop_reason="end_turn")])
    agent = CreativeDirectorAgent(gateway, max_steps=2)
    result = agent.run(packet)

    assert result.ok is False
    assert result.stop_reason == "no_document"
    assert any("no EditDocumentV2" in error for error in result.errors)


def test_agent_invalid_base_document_is_not_ok():
    packet = make_packet()
    invalid = base_document()
    invalid["duration"] = 6.013  # off the 30fps grid
    gateway = MockGateway([DirectorResponse(text="Done.", stop_reason="end_turn")])
    agent = CreativeDirectorAgent(gateway, max_steps=2)
    result = agent.run(packet, base_document=invalid)

    assert result.ok is False
    assert result.stop_reason == "invalid_document"
    assert any("frame grid" in error for error in result.errors)


def test_agent_can_parse_document_from_final_text():
    packet = make_packet()
    final_document = base_document()
    gateway = MockGateway(
        [
            DirectorResponse(
                text="```json\n" + json.dumps(final_document) + "\n```",
                stop_reason="end_turn",
            )
        ]
    )
    agent = CreativeDirectorAgent(gateway, max_steps=2)
    result = agent.run(packet)

    assert result.ok, result.errors
    assert result.stop_reason == "final"
    assert isinstance(result.document_model, EditDocumentV2)


def test_agent_gateway_error_is_captured():
    packet = make_packet()
    gateway = MockGateway([DirectorGatewayError("endpoint down")])
    agent = CreativeDirectorAgent(gateway, max_steps=2)
    result = agent.run(packet, base_document=base_document())

    assert result.ok is False
    assert result.stop_reason == "gateway_error"
    assert result.errors == ["endpoint down"]


def test_agent_rejects_zero_max_steps():
    with pytest.raises(CreativeDirectorError):
        CreativeDirectorAgent(MockGateway([]), max_steps=0)


def test_agent_accepts_a_mapping_packet_and_rejects_garbage():
    packet = make_packet()
    gateway = MockGateway([DirectorResponse(text="done", stop_reason="end_turn")])
    agent = CreativeDirectorAgent(gateway, max_steps=2)
    result = agent.run(packet.model_dump(), base_document=base_document())
    assert result.ok

    with pytest.raises(CreativeDirectorError, match="invalid CreativeContextPacket"):
        agent.run({"clip_id": "broken"})


# --------------------------------------------------------------------------- #
# Gateway -> agent integration through an injected transport
# --------------------------------------------------------------------------- #


def test_gateway_and_agent_work_end_to_end_over_fake_transport():
    packet = make_packet()
    turns = [
        {
            "model": "claude-haiku-5-5",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_caption",
                    "name": "add_caption",
                    "input": {
                        "document": base_document(),
                        "t0": 0.0,
                        "t1": 2.0,
                        "words": ["Nobody", "tells", "you"],
                        "anim": "swipe_up",
                    },
                }
            ],
            "stop_reason": "tool_use",
        },
        {
            "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": "Cut delivered."}],
            "stop_reason": "end_turn",
        },
    ]
    payloads = []

    def fake_request(url, headers, payload, timeout):
        payloads.append(payload)
        return turns[len(payloads) - 1]

    gateway = DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=fake_request,
    )
    agent = CreativeDirectorAgent(gateway, max_steps=4)
    result = agent.run(packet, base_document=base_document())

    assert result.ok, result.errors
    assert len(payloads) == 2
    assert payloads[0]["model"] == "claude-haiku-5-5"
    assert len(result.document_model.captions) == 1


def test_anthropic_haiku_5_5_omits_deprecated_temperature():
    captured = {}

    def fake_request(_url, _headers, payload, _timeout):
        captured.update(payload)
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "stop"}

    gateway = DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=fake_request,
    )
    gateway.complete([{"role": "user", "content": "hi"}])

    assert "temperature" not in captured
    assert captured["model"] == "claude-haiku-5-5"


def test_openai_compatible_keeps_temperature():
    captured = {}

    def fake_request(_url, _headers, payload, _timeout):
        captured.update(payload)
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}

    gateway = DirectorModelGateway(
        DirectorModelConfig.openai_compatible(
            base_url="https://bench.example/v1", model="bench", api_key="k"
        ),
        request_fn=fake_request,
    )
    gateway.complete([{"role": "user", "content": "hi"}])

    assert captured["temperature"] == 0.7
