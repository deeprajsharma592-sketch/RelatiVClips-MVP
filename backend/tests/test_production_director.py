"""Tests for the production creative-director adapter.

The adapter is the bridge between ``edit_stages`` (measured V1 media/layout)
and the V2 creative-director loop. These tests stay offline: they pin endpoint
selection and the V1 -> V2 promotion, not the model call itself.
"""

from __future__ import annotations

from backend.pipeline.production_director import (
    CREATIVE_DIRECTOR_ROLE,
    _to_v2_base,
    build_creative_director_gateway,
)
from schemas.edit import EditDocumentV2, parse_edit_document

HASH = "a" * 64


def _legacy_document() -> dict:
    return {
        "style": "p3",
        "clip_id": "legacy_clip",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 10.0,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 10.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.31, "y": 0.08, "w": 0.34, "h": 0.60},
                            {"t": 10.0, "x": 0.30, "y": 0.07, "w": 0.35, "h": 0.62},
                        ],
                    }
                ],
            }
        ],
        "captions": [],
        "matte_ranges": [{"t0": 0.0, "t1": 1.0, "enabled": False}],
        "hero_text": [{"t0": 0.0, "t1": 1.0, "word": "HI"}],
        "fx": [],
        "sfx": [],
        "layout_diagnostics": {"dwell": "measured"},
        "meta": {
            "schema_version": "1.0.0",
            "niche": "tech",
            "hashes": {},
            "style_overrides": {"director_skills": ["editorial_explainer"]},
        },
    }


def test_gateway_defaults_to_claude_haiku_for_llm2_creative_director(monkeypatch):
    for name in (
        "CREATIVE_DIRECTOR_PROVIDER",
        "CREATIVE_DIRECTOR_MODEL",
        "CREATIVE_DIRECTOR_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    gateway = build_creative_director_gateway()

    assert CREATIVE_DIRECTOR_ROLE == "LLM2_Creative_Director"
    assert gateway.config.provider == "anthropic"
    assert gateway.config.model == "claude-haiku-5-5"
    assert gateway.config.endpoint == "https://api.anthropic.com/v1/messages"


def test_gateway_reads_anthropic_key_from_process_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "server-side-key")

    gateway = build_creative_director_gateway()

    assert gateway.config.provider == "anthropic"
    assert gateway.config.api_key == "server-side-key"


def test_gateway_can_opt_into_jarvislabs_deepseek(monkeypatch):
    monkeypatch.setenv("CREATIVE_DIRECTOR_PROVIDER", "jarvislabs")
    monkeypatch.delenv("CREATIVE_DIRECTOR_MODEL", raising=False)
    monkeypatch.delenv("CREATIVE_DIRECTOR_BASE_URL", raising=False)
    monkeypatch.setenv("JARVISLABS_MODEL", "deepseek-v4.1-flash-1017")
    monkeypatch.setenv("JARVISLABS_BASE_URL", "https://models.jarvislabs.net/v1")

    gateway = build_creative_director_gateway()

    assert gateway.config.provider == "openai"
    assert gateway.config.model == "deepseek-v4.1-flash-1017"
    assert gateway.config.base_url == "https://models.jarvislabs.net/v1"


def test_gateway_honours_explicit_overrides(monkeypatch):
    monkeypatch.setenv("CREATIVE_DIRECTOR_PROVIDER", "anthropic")
    monkeypatch.setenv("CREATIVE_DIRECTOR_MODEL", "claude-haiku-5-5")

    gateway = build_creative_director_gateway()

    assert gateway.config.provider == "anthropic"
    assert gateway.config.model == "claude-haiku-5-5"


def test_to_v2_base_drops_v1_only_fields_and_keeps_measured_media():
    promoted = _to_v2_base(_legacy_document())

    assert promoted["meta"]["schema_version"] == "2.0.0"
    assert promoted["meta"]["niche"] == "tech"
    assert promoted["meta"]["style_overrides"] == {
        "director_skills": ["editorial_explainer"]
    }
    assert "matte_ranges" not in promoted
    assert "hero_text" not in promoted
    assert "layout_diagnostics" not in promoted

    parsed = parse_edit_document(promoted)
    assert isinstance(parsed, EditDocumentV2)
    dumped = parsed.model_dump(mode="json")
    assert dumped["clip_id"] == "legacy_clip"
    assert dumped["duration"] == 10.0
    assert dumped["layout_segments"] == _legacy_document()["layout_segments"]
    assert dumped["scene"] == []


def test_to_v2_base_snaps_off_grid_duration_and_layout_tail():
    document = _legacy_document()
    document["duration"] = 47.49
    document["layout_segments"][0]["t1"] = 47.49

    promoted = _to_v2_base(document)

    assert promoted["duration"] == 47.5
    assert promoted["layout_segments"][0]["t1"] == 47.5
    parsed = parse_edit_document(promoted)
    assert parsed.duration == 47.5


def test_anthropic_haiku_disables_default_thinking_in_chain_and_director(monkeypatch):
    from backend.llm import chain
    from backend.pipeline.creative_director import DirectorModelConfig, DirectorModelGateway

    gw = DirectorModelGateway(DirectorModelConfig(provider="anthropic", model="claude-haiku-5-5", api_key="k"))
    payload = gw.build_payload([{"role": "user", "content": "hi"}])
    assert payload.get("thinking") == {"type": "disabled"}
    assert "temperature" not in payload

    captured = []
    class _Resp:
        status_code = 200
        text = ""
        def json(self):
            return {
                "content": [{"type": "text", "text": '{"clips": []}'}],
                "usage": {"input_tokens": 10, "output_tokens": 5},
            }
    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def post(self, url, json, headers):
            captured.append(json)
            return _Resp()

    monkeypatch.setattr("backend.utils.config.ANTHROPIC_API_KEY", "test-key", raising=False)
    monkeypatch.setattr("backend.llm.chain._httpx_client", lambda **kw: _Client(), raising=False)
    import httpx
    monkeypatch.setattr(httpx, "Client", _Client)
    fn = chain._build_claude_callable()
    if fn is not None:
        assert fn("hello") == '{"clips": []}'
        assert captured and captured[0].get("thinking") == {"type": "disabled"}
