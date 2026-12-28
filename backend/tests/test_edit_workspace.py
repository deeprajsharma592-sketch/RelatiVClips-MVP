"""Unit tests for the RelatiV Edit workspace access, brief store, profiles, router, and prompt wiring."""

from __future__ import annotations

from datetime import datetime
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.database.models import UserModel
from backend.pipeline import creative_director, director_pipeline, edit_llm, edit_profiles
from backend.pipeline.creative_director import DirectorModelConfig, DirectorModelGateway
from backend.routers import auth_router, edit_router
from backend.services import edit_access, edit_brief

_EDIT_ENV_VARS = (
    "EDIT_BETA_GATE",
    "EDIT_BETA_EMAILS",
    "EDIT_DEFAULT_TIER",
    "EDIT_PRO_ENABLED",
    "EDIT_TIER",
    "EDIT_GO_MODEL",
    "EDIT_LLM_MODEL",
    "JARVISLABS_MODEL",
    "EDIT_GO_BASE_URL",
    "EDIT_LLM_BASE_URL",
    "JARVISLABS_BASE_URL",
    "EDIT_GO_API_KEY",
    "EDIT_LLM_API_KEY",
    "JARVISLABS_API_KEY",
    "EDIT_GO_MAX_TOKENS",
    "EDIT_GO_TIMEOUT",
    "EDIT_GO_ATTEMPTS",
    "EDIT_PRO_MODEL",
    "EDIT_PRO_BASE_URL",
    "EDIT_PRO_API_KEY",
    "ANTHROPIC_API_KEY",
    "DIRECTOR_API_KEY",
    "EDIT_PRO_MAX_TOKENS",
    "EDIT_PRO_TEMPERATURE",
    "EDIT_PRO_TIMEOUT",
    "EDIT_PRO_ATTEMPTS",
)


@pytest.fixture(autouse=True)
def _clean_edit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests hermetic against any host shell or .env settings."""
    for name in _EDIT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _make_user(
    *,
    user_id: str = "user_1",
    email: str = "other@example.com",
    is_admin: bool = False,
) -> UserModel:
    return UserModel(
        id=user_id,
        auth_user_id=user_id,
        email=email,
        role="creator",
        name="Tester",
        is_active=True,
        is_admin=is_admin,
    )


def _make_edit_client(user: UserModel) -> TestClient:
    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[auth_router.get_current_user] = lambda: user
    return TestClient(app)


# --------------------------------------------------------------------------- #
# 1. edit_access
# --------------------------------------------------------------------------- #


def test_is_edit_beta_user_defaults_allow_testers_and_admins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDIT_BETA_GATE", "1")

    assert edit_access.beta_gate_enabled() is True
    assert edit_access.is_edit_beta_user("deeprajsharma592@gmail.com") is True
    assert edit_access.is_edit_beta_user("siddharthc050505@gmail.com") is True
    assert edit_access.is_edit_beta_user("  DeepRajSharma592@GMAIL.com  ") is True
    assert edit_access.is_edit_beta_user("\tSIDDHARTHC050505@Gmail.COM\n") is True

    assert edit_access.is_edit_beta_user("other@example.com") is False
    assert edit_access.is_edit_beta_user("") is False
    assert edit_access.is_edit_beta_user("   ") is False
    assert edit_access.is_edit_beta_user(None) is False

    assert edit_access.is_edit_beta_user("other@example.com", is_admin=True) is True
    assert edit_access.is_edit_beta_user(None, is_admin=True) is True


def test_edit_beta_gate_zero_opens_access_to_everyone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDIT_BETA_GATE", "0")

    assert edit_access.beta_gate_enabled() is False
    assert edit_access.is_edit_beta_user("random@example.com") is True
    assert edit_access.is_edit_beta_user(None) is True


def test_edit_beta_emails_override_controls_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("EDIT_BETA_EMAILS", "Alice@Example.com,  bob@test.org  ")

    assert edit_access.beta_emails() == frozenset({"alice@example.com", "bob@test.org"})
    assert edit_access.is_edit_beta_user("alice@example.com") is True
    assert edit_access.is_edit_beta_user("BOB@TEST.ORG") is True
    assert edit_access.is_edit_beta_user("deeprajsharma592@gmail.com") is False

    # Empty override disables non-admin access rather than opening it.
    monkeypatch.setenv("EDIT_BETA_EMAILS", "")
    assert edit_access.beta_emails() == frozenset()
    assert edit_access.is_edit_beta_user("deeprajsharma592@gmail.com") is False
    assert edit_access.is_edit_beta_user("deeprajsharma592@gmail.com", is_admin=True) is True


def test_edit_pro_enabled_gating_and_resolve_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default (unset / 0) restricts to Go.
    assert edit_access.pro_enabled() is False
    assert edit_access.available_tiers() == ("go",)
    assert edit_access.resolve_tier("pro") == "go"
    assert edit_access.resolve_tier("PRO") == "go"
    assert edit_access.resolve_tier("go") == "go"
    assert edit_access.resolve_tier("unknown") == "go"
    assert edit_access.resolve_tier(None) == "go"

    monkeypatch.setenv("EDIT_PRO_ENABLED", "0")
    assert edit_access.pro_enabled() is False
    assert edit_access.resolve_tier("pro") == "go"

    payload_go_only = edit_access.access_payload("deeprajsharma592@gmail.com")
    assert payload_go_only["allowed"] is True
    assert payload_go_only["default_tier"] == "go"
    assert {t["id"]: t["available"] for t in payload_go_only["tiers"]} == {"go": True, "pro": False}

    monkeypatch.setenv("EDIT_PRO_ENABLED", "1")
    assert edit_access.pro_enabled() is True
    assert edit_access.available_tiers() == ("go", "pro")
    assert edit_access.resolve_tier("pro") == "pro"
    assert edit_access.resolve_tier("  PRO ") == "pro"
    assert edit_access.resolve_tier("go") == "go"

    payload_with_pro = edit_access.access_payload("deeprajsharma592@gmail.com")
    assert {t["id"]: t["available"] for t in payload_with_pro["tiers"]} == {"go": True, "pro": True}


def test_sanitize_brief_strips_caps_and_filters() -> None:
    assert edit_access.sanitize_brief(None) == {}
    assert edit_access.sanitize_brief({"prompt": "   \n\t  ", "tier": "go"}) == {}

    cleaned = edit_access.sanitize_brief(
        {
            "id": "brief_should_drop",
            "user_id": "secret_user",
            "prompt": "  Make   the \n hook   punchy  ",
            "tier": " PRO ",
            "effort": " HIGH ",
            "reference_url": "https://example.com/ref?v=1",
        }
    )
    assert cleaned == {
        "prompt": "Make the hook punchy",
        "tier": "pro",
        "effort": "high",
        "reference_url": "https://example.com/ref?v=1",
    }

    # Prompt capped at 800 characters.
    long_prompt = "a" * 950
    capped = edit_access.sanitize_brief({"prompt": long_prompt})
    assert len(capped["prompt"]) == 800

    # http:// is kept by sanitize_brief; non-http(s) and invalid tier/effort are dropped.
    http_kept = edit_access.sanitize_brief(
        {
            "prompt": "Keep http",
            "tier": "ultra",
            "effort": "extreme",
            "reference_url": "http://example.com/clip",
        }
    )
    assert http_kept == {"prompt": "Keep http", "reference_url": "http://example.com/clip"}

    for bad_ref in ("ftp://example.com/ref", "javascript:alert(1)", "/local/path.mp4", 42):
        res = edit_access.sanitize_brief({"prompt": "Valid", "reference_url": bad_ref})
        assert "reference_url" not in res


# --------------------------------------------------------------------------- #
# 2. edit_brief
# --------------------------------------------------------------------------- #


def test_normalize_brief_validation_and_shaping(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(edit_brief.BriefValidationError):
        edit_brief.normalize_brief("not-a-dict")  # type: ignore[arg-type]

    for empty_prompt in ("", "   \n\t "):
        with pytest.raises(edit_brief.BriefValidationError):
            edit_brief.normalize_brief({"prompt": empty_prompt})

    with pytest.raises(edit_brief.BriefValidationError):
        edit_brief.normalize_brief({"prompt": "x" * (edit_brief.MAX_PROMPT_CHARS + 1)})

    for bad_url in ("http://example.com/video", "ftp://example.com/video", "not-a-url", "https://", 123):
        with pytest.raises(edit_brief.BriefValidationError):
            edit_brief.normalize_brief({"prompt": "Valid prompt", "source_url": bad_url})
        with pytest.raises(edit_brief.BriefValidationError):
            edit_brief.normalize_brief({"prompt": "Valid prompt", "reference_url": bad_url})

    with pytest.raises(edit_brief.BriefValidationError):
        edit_brief.normalize_brief(
            {"prompt": "Valid prompt", "reference_url": "https://example.com/" + ("a" * 500)}
        )

    # When EDIT_PRO_ENABLED is off (default), requested "pro" resolves to "go".
    go_resolved = edit_brief.normalize_brief({"prompt": "Keep default tier", "tier": "pro"})
    assert go_resolved["tier"] == "go"

    monkeypatch.setenv("EDIT_PRO_ENABLED", "1")
    normalized = edit_brief.normalize_brief(
        {
            "prompt": "  Fast   cuts\nwith bold captions  ",
            "tier": "pro",
            "effort": "invalid_effort",
            "source_url": "  https://youtube.com/watch?v=abc  ",
            "reference_url": "https://example.com/ref",
            "reference_file": {"name": "  ref_cut.mp4  "},
            "project_id": " proj_1 ",
            "clip_id": " clip_1 ",
        }
    )
    assert normalized["id"].startswith("brief_")
    datetime.fromisoformat(normalized["created_at"])
    assert normalized["status"] == "draft"
    assert normalized["prompt"] == "Fast cuts with bold captions"
    assert normalized["tier"] == "pro"
    assert normalized["effort"] == "medium"
    assert normalized["source_url"] == "https://youtube.com/watch?v=abc"
    assert normalized["reference_url"] == "https://example.com/ref"
    assert normalized["reference_name"] == "ref_cut.mp4"
    assert normalized["project_id"] == "proj_1"
    assert normalized["clip_id"] == "clip_1"

    # Valid explicit effort and empty optional URLs; omitted tier defaults to "go".
    high_brief = edit_brief.normalize_brief(
        {"prompt": "x" * edit_brief.MAX_PROMPT_CHARS, "effort": "HIGH", "source_url": "", "reference_url": None}
    )
    assert high_brief["effort"] == "high"
    assert high_brief["source_url"] is None
    assert high_brief["reference_url"] is None
    assert high_brief["tier"] == "go"


def test_append_and_list_briefs_newest_first_user_isolation_and_strips_user_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    briefs_root = tmp_path / "brief_store"
    monkeypatch.setattr(edit_brief, "TEMP_DIR", briefs_root)

    assert edit_brief.list_briefs("user_a") == []

    b1 = {**edit_brief.normalize_brief({"prompt": "First for A"}), "user_id": "user_a"}
    b2 = {**edit_brief.normalize_brief({"prompt": "First for B"}), "user_id": "user_b"}
    b3 = {**edit_brief.normalize_brief({"prompt": "Second for A"}), "user_id": "user_a"}
    b4 = {**edit_brief.normalize_brief({"prompt": "Third for A"}), "user_id": "user_a"}

    for record in (b1, b2, b3, b4):
        edit_brief.append_brief(record)

    # Corrupt lines should be skipped cleanly.
    with edit_brief._brief_path().open("a", encoding="utf-8") as handle:
        handle.write("{not-valid-json\n")
        handle.write('"just-a-string"\n')

    briefs_a = edit_brief.list_briefs("user_a")
    assert [item["prompt"] for item in briefs_a] == ["Third for A", "Second for A", "First for A"]
    assert all("user_id" not in item for item in briefs_a)

    briefs_b = edit_brief.list_briefs("user_b")
    assert [item["prompt"] for item in briefs_b] == ["First for B"]
    assert all("user_id" not in item for item in briefs_b)

    limited_a = edit_brief.list_briefs("user_a", limit=2)
    assert [item["prompt"] for item in limited_a] == ["Third for A", "Second for A"]


# --------------------------------------------------------------------------- #
# 3. edit_profiles & DirectorModelGateway
# --------------------------------------------------------------------------- #


def test_resolve_profile_go_defaults_and_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    default_go = edit_profiles.resolve_profile("go")
    assert default_go.tier == "go"
    assert default_go.provider == "openai"
    assert default_go.model == "deepseek-v4.1-flash-1214"
    assert default_go.base_url == edit_profiles.DEFAULT_JARVISLABS_BASE_URL
    assert default_go.api_key == ""
    assert default_go.available is False
    assert default_go.send_temperature is True

    monkeypatch.setenv("EDIT_GO_MODEL", "custom-go-model")
    monkeypatch.setenv("EDIT_GO_BASE_URL", "https://custom.go.example/v1")
    monkeypatch.setenv("EDIT_GO_API_KEY", "go-secret-key")

    custom_go = edit_profiles.resolve_profile("go")
    assert custom_go.tier == "go"
    assert custom_go.provider == "openai"
    assert custom_go.model == "custom-go-model"
    assert custom_go.base_url == "https://custom.go.example/v1"
    assert custom_go.api_key == "go-secret-key"
    assert custom_go.available is True
    assert "api_key" not in custom_go.public()
    assert "go-secret-key" not in str(custom_go.public())


def test_resolve_profile_pro_fallback_and_key_activation(monkeypatch: pytest.MonkeyPatch) -> None:
    # No Pro API key -> falls back to Go.
    fallback = edit_profiles.resolve_profile("pro")
    assert fallback.tier == "go"
    assert fallback.model == "deepseek-v4.1-flash-1214"
    assert fallback.provider == "openai"

    # EDIT_PRO_API_KEY activates Pro with send_temperature=False by default.
    monkeypatch.setenv("EDIT_PRO_API_KEY", "pro-secret-key")
    pro_via_edit_key = edit_profiles.resolve_profile("pro")
    assert pro_via_edit_key.tier == "pro"
    assert pro_via_edit_key.provider == "anthropic"
    assert pro_via_edit_key.model == "claude-opus-5-6"
    assert pro_via_edit_key.api_key == "pro-secret-key"
    assert pro_via_edit_key.available is True
    assert pro_via_edit_key.send_temperature is False

    # ANTHROPIC_API_KEY fallback also activates Pro.
    monkeypatch.delenv("EDIT_PRO_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-secret-key")
    pro_via_anthropic = edit_profiles.resolve_profile("pro")
    assert pro_via_anthropic.tier == "pro"
    assert pro_via_anthropic.provider == "anthropic"
    assert pro_via_anthropic.model == "claude-opus-5-6"
    assert pro_via_anthropic.api_key == "anthropic-secret-key"
    assert pro_via_anthropic.send_temperature is False

    # Setting EDIT_PRO_TEMPERATURE turns send_temperature back on.
    monkeypatch.setenv("EDIT_PRO_TEMPERATURE", "0.35")
    pro_with_temp = edit_profiles.resolve_profile("pro")
    assert pro_with_temp.send_temperature is True
    assert pro_with_temp.temperature == pytest.approx(0.35)


def test_tokens_for_scales_and_clamps(monkeypatch: pytest.MonkeyPatch) -> None:
    go_profile = edit_profiles.resolve_profile("go")
    assert go_profile.max_tokens == 8192
    assert go_profile.tokens_for("low") == 4096
    assert go_profile.tokens_for("medium") == 8192
    assert go_profile.tokens_for("high") == 12288
    assert go_profile.tokens_for("unexpected") == 8192

    # Clamp at floor (_EFFORT_FLOOR = 1024).
    small_profile = edit_profiles.EditModelProfile(
        tier="go",
        label="Edit Go",
        provider="openai",
        model="m",
        base_url="https://example.com",
        api_key="k",
        max_tokens=1000,
        temperature=0.3,
        timeout=30.0,
        max_attempts=1,
    )
    assert small_profile.tokens_for("low") == edit_profiles._EFFORT_FLOOR
    assert small_profile.tokens_for("medium") == edit_profiles._EFFORT_FLOOR
    assert small_profile.tokens_for("high") == 1500

    # Clamp at ceiling (_EFFORT_CEILING = 16384).
    monkeypatch.setenv("EDIT_PRO_API_KEY", "pro-secret-key")
    pro_profile = edit_profiles.resolve_profile("pro")
    assert pro_profile.max_tokens == 16384
    assert pro_profile.tokens_for("low") == 8192
    assert pro_profile.tokens_for("medium") == 16384
    assert pro_profile.tokens_for("high") == edit_profiles._EFFORT_CEILING


def test_director_model_gateway_build_payload_respects_send_temperature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    messages = [{"role": "user", "content": "Edit this clip"}]

    no_temp_gw = DirectorModelGateway(
        DirectorModelConfig(
            provider="anthropic",
            model="claude-opus-5-6",
            api_key="test-key",
            send_temperature=False,
            temperature=0.7,
        )
    )
    payload_no_temp = no_temp_gw.build_payload(messages, temperature=0.5)
    assert "temperature" not in payload_no_temp
    assert payload_no_temp["model"] == "claude-opus-5-6"

    with_temp_gw = DirectorModelGateway(
        DirectorModelConfig(
            provider="anthropic",
            model="claude-opus-5-6",
            api_key="test-key",
            send_temperature=True,
            temperature=0.7,
        )
    )
    assert with_temp_gw.build_payload(messages)["temperature"] == pytest.approx(0.7)
    assert with_temp_gw.build_payload(messages, temperature=0.25)["temperature"] == pytest.approx(0.25)

    # Also verify via resolve_profile("pro") gateway integration.
    monkeypatch.setenv("EDIT_PRO_API_KEY", "pro-secret-key")
    assert "temperature" not in edit_profiles.resolve_profile("pro").gateway().build_payload(messages)

    monkeypatch.setenv("EDIT_PRO_TEMPERATURE", "0.4")
    assert edit_profiles.resolve_profile("pro").gateway().build_payload(messages)[
        "temperature"
    ] == pytest.approx(0.4)


# --------------------------------------------------------------------------- #
# 4. edit_router
# --------------------------------------------------------------------------- #


def test_edit_access_endpoint_gate_and_no_secret_leak(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("EDIT_PRO_ENABLED", "1")
    monkeypatch.setenv("EDIT_GO_API_KEY", "super-secret-go-api-key")
    monkeypatch.setenv("EDIT_PRO_API_KEY", "super-secret-pro-api-key")

    for email in ("deeprajsharma592@gmail.com", "siddharthc050505@gmail.com"):
        client = _make_edit_client(_make_user(user_id=f"id_{email}", email=email))
        resp = client.get("/api/v1/edit/access")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["allowed"] is True
        assert data["gate_enabled"] is True
        assert data["brief_max_chars"] == edit_brief.MAX_PROMPT_CHARS
        assert {m["tier"] for m in data["models"]} == {"go", "pro"}
        assert "super-secret-go-api-key" not in resp.text
        assert "super-secret-pro-api-key" not in resp.text
        assert all("api_key" not in model for model in data["models"])

    non_tester_client = _make_edit_client(_make_user(user_id="id_other", email="other@example.com"))
    resp = non_tester_client.get("/api/v1/edit/access")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["allowed"] is False
    assert "super-secret-go-api-key" not in resp.text
    assert "super-secret-pro-api-key" not in resp.text
    assert all("api_key" not in model for model in data["models"])

    # Every Edit route except /access rejects a signed-in non-tester: the gate
    # is enforced server-side, not just by hiding the workspace UI.
    assert non_tester_client.get("/api/v1/edit/cache/stats").status_code == 403
    assert non_tester_client.get("/api/v1/edit/runs/edit_x").status_code == 403
    assert non_tester_client.get("/api/v1/edit/clip_x").status_code == 403
    assert non_tester_client.get("/api/v1/edit/sfx/chime.wav").status_code == 403
    assert non_tester_client.post(
        "/api/v1/edit/runs",
        json={"clip_id": "c1", "source_path": "/tmp/x.mp4", "start": 0, "end": 4},
    ).status_code == 403
    assert non_tester_client.post(
        "/api/v1/edit/clip_x/render",
        json={"edit": {"clip_id": "clip_x"}},
    ).status_code == 403


def test_edit_briefs_endpoints_gate_validation_and_persistence(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setattr(edit_brief, "TEMP_DIR", tmp_path)

    non_tester_client = _make_edit_client(_make_user(user_id="u_other", email="other@example.com"))
    assert non_tester_client.get("/api/v1/edit/briefs").status_code == 403
    assert (
        non_tester_client.post("/api/v1/edit/briefs", json={"prompt": "Make it punchy"}).status_code
        == 403
    )

    tester_one = _make_edit_client(_make_user(user_id="u_deepraj", email="deeprajsharma592@gmail.com"))
    assert tester_one.get("/api/v1/edit/briefs").json() == {"success": True, "briefs": []}

    for bad_ref in ("http://example.com/ref", "not-a-url"):
        bad_resp = tester_one.post(
            "/api/v1/edit/briefs",
            json={"prompt": "Punchy hook", "reference_url": bad_ref},
        )
        assert bad_resp.status_code == 422

    first = tester_one.post(
        "/api/v1/edit/briefs",
        json={
            "prompt": "Punchy hook with bold captions",
            "effort": "high",
            "reference_url": "https://example.com/ref",
        },
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["success"] is True
    assert first_body["brief"]["prompt"] == "Punchy hook with bold captions"
    assert first_body["brief"]["effort"] == "high"
    assert "user_id" not in first_body["brief"]

    second = tester_one.post(
        "/api/v1/edit/briefs",
        json={"prompt": "Second edit direction"},
    )
    assert second.status_code == 201, second.text

    listed = tester_one.get("/api/v1/edit/briefs")
    assert listed.status_code == 200, listed.text
    listed_body = listed.json()
    assert listed_body["success"] is True
    assert [b["prompt"] for b in listed_body["briefs"]] == [
        "Second edit direction",
        "Punchy hook with bold captions",
    ]
    assert all("user_id" not in b for b in listed_body["briefs"])

    # Second tester has isolated brief storage.
    tester_two = _make_edit_client(_make_user(user_id="u_sid", email="siddharthc050505@gmail.com"))
    listed_two = tester_two.get("/api/v1/edit/briefs")
    assert listed_two.status_code == 200
    assert listed_two.json() == {"success": True, "briefs": []}


# --------------------------------------------------------------------------- #
# 5. Prompt brief propagation
# --------------------------------------------------------------------------- #


def test_build_edit_prompt_includes_creator_direction_and_reference_cut() -> None:
    prompt_from_context = edit_llm.build_edit_prompt(
        {
            "base": {"clip_id": "clip_1"},
            "transcript": {"words": []},
            "brief": {
                "prompt": "  Fast cuts   with bold captions ",
                "reference_url": "https://example.com/ref-cut",
            },
        }
    )
    assert (
        "Creator direction (follow unless it breaks the rules above): Fast cuts with bold captions"
        in prompt_from_context
    )
    assert "Reference cut to match in energy and pacing: https://example.com/ref-cut" in prompt_from_context

    prompt_from_meta = edit_llm.build_edit_prompt(
        {
            "base": {
                "clip_id": "clip_2",
                "meta": {
                    "brief": {
                        "prompt": "Calm documentary feel",
                        "reference_url": "https://example.com/doc-cut",
                    }
                },
            },
            "transcript": {"words": []},
        }
    )
    assert (
        "Creator direction (follow unless it breaks the rules above): Calm documentary feel"
        in prompt_from_meta
    )
    assert "Reference cut to match in energy and pacing: https://example.com/doc-cut" in prompt_from_meta

    prompt_without_brief = edit_llm.build_edit_prompt(
        {"base": {"clip_id": "clip_3"}, "transcript": {"words": []}}
    )
    assert "Creator direction" not in prompt_without_brief
    assert "Reference cut" not in prompt_without_brief


def test_build_context_packet_and_prompt_block_propagate_brief() -> None:
    packet = director_pipeline.build_context_packet_from_clip(
        "clip_42",
        duration_s=12.0,
        transcript_text="We shipped the update today.",
        clip_context={
            "brief": {
                "prompt": "  Zoom   on every punchline  ",
                "tier": "PRO",
            }
        },
    )
    assert packet.provenance["creative_brief"] == "Zoom on every punchline"
    assert packet.provenance["edit_tier"] == "pro"

    block = creative_director._packet_prompt_block(packet)
    assert "### Creator direction (quoted instruction)\nZoom on every punchline" in block

    plain_packet = director_pipeline.build_context_packet_from_clip(
        "clip_43",
        duration_s=10.0,
        transcript_text="Plain clip.",
    )
    assert "creative_brief" not in plain_packet.provenance
    assert "edit_tier" not in plain_packet.provenance
    assert "### Creator direction (quoted instruction)" not in creative_director._packet_prompt_block(
        plain_packet
    )


def test_renderer_clip_context_and_production_director_wire_brief_and_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.pipeline import production_director, renderer

    clip = {
        "niche": "tech",
        "creative_options": {
            "brief": {
                "prompt": "Keep punchy pacing",
                "tier": "pro",
                "effort": "high",
            }
        },
    }
    ctx = renderer._build_clip_context(clip)
    assert ctx["brief"]["prompt"] == "Keep punchy pacing"
    assert ctx["brief"]["tier"] == "pro"

    monkeypatch.setenv("EDIT_PRO_API_KEY", "pro-key")
    captured: dict[str, object] = {}

    class _FakeDirectorResult:
        skill_names = ["kinetic_type"]
        steps = [1]
        stop_reason = "final"

        class storyboard:
            @staticmethod
            def to_dict() -> dict:
                return {}

    def _fake_run_director(clip_id, *, source_path, words, duration_s, framing_data, clip_context, agent, base_document, **kwargs):
        captured["model"] = agent.gateway.config.model
        captured["provider"] = agent.gateway.config.provider
        captured["brief"] = clip_context.get("brief")
        return type(
            "Res",
            (),
            {
                "ok": True,
                "errors": [],
                "document": base_document,
                "director_result": _FakeDirectorResult(),
            },
        )()

    monkeypatch.setattr(production_director, "run_director_edit_for_clip", _fake_run_director)
    base = {
        "style": "hormozi",
        "clip_id": "clip_99",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "/tmp/sample.mp4", "sha256": "0" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 4.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "captions": [],
        "fx": [],
        "sfx": [],
    }
    authored, receipt = production_director.direct_production_edit(
        base,
        clip_context=ctx,
        transcript={"words": []},
    )
    assert authored["clip_id"] == "clip_99"
    assert captured["model"] == "claude-opus-5-6"
    assert captured["provider"] == "anthropic"
    assert receipt["model"] == "claude-opus-5-6"


def test_edit_router_enforces_run_ownership(tmp_path) -> None:
    sample = tmp_path / "clip.mp4"
    sample.write_bytes(b"video")

    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()

    req = edit_router.AnalyzeRequest(
        clip_id="clip_owned",
        source_path=str(sample),
        start=0.0,
        end=4.0,
    )
    with edit_router._RUNS_LOCK:
        edit_router._RUNS["edit_owned_1"] = edit_router.RunState(
            run_id="edit_owned_1",
            request=req,
            source_path=str(sample),
            user_id="owner-1",
            status="done",
        )

    app = FastAPI()
    app.include_router(edit_router.router)
    app.dependency_overrides[auth_router.get_current_user] = lambda: UserModel(
        id="other-2",
        email="siddharthc050505@gmail.com",
        role="creator",
        name="Other",
        hashed_password="!",
        is_admin=False,
    )
    other_client = TestClient(app)
    assert other_client.get("/api/v1/edit/runs/edit_owned_1").status_code == 403
    assert other_client.get("/api/v1/edit/runs/edit_owned_1/document").status_code == 403
    assert other_client.post("/api/v1/edit/runs/edit_owned_1/approve", json={"trigger": "approve"}).status_code == 403
    assert other_client.get("/api/v1/edit/clip_owned").status_code == 404

    app.dependency_overrides[auth_router.get_current_user] = lambda: UserModel(
        id="owner-1",
        email="deeprajsharma592@gmail.com",
        role="creator",
        name="Owner",
        hashed_password="!",
        is_admin=False,
    )
    owner_client = TestClient(app)
    assert owner_client.get("/api/v1/edit/runs/edit_owned_1").status_code == 200

    with edit_router._RUNS_LOCK:
        edit_router._RUNS.clear()


def test_edit_access_does_not_duplicate_tiers_or_advertise_pro_without_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Pro tier without its key must not be listed as available or twice."""
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("EDIT_PRO_ENABLED", "1")
    monkeypatch.setenv("EDIT_GO_API_KEY", "go-only-key")

    client = _make_edit_client(_make_user(email="deeprajsharma592@gmail.com"))
    data = client.get("/api/v1/edit/access").json()

    assert [model["tier"] for model in data["models"]] == ["go"]
    pro = next(tier for tier in data["tiers"] if tier["id"] == "pro")
    assert pro["available"] is False
    assert data["default_tier"] == "go"


def test_go_profile_sends_reasoning_effort_without_overriding_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDIT_GO_MODEL", "deepseek-v4.1-flash-1214")
    monkeypatch.setenv("EDIT_LLM_REASONING_EFFORT", "none")

    profile = edit_profiles.resolve_profile("go")
    assert profile.model == "deepseek-v4.1-flash-1214"
    assert profile.extra_body == {"reasoning_effort": "none"}

    config = DirectorModelConfig(
        provider="openai",
        model="deepseek-v4.1-flash-1214",
        api_key="test-key",
        base_url="https://example.invalid/v1",
        extra_body={"reasoning_effort": "none", "model": "must-not-win"},
    )
    payload = DirectorModelGateway(config).build_payload(
        [{"role": "user", "content": "hi"}]
    )
    assert payload["model"] == "deepseek-v4.1-flash-1214"
    assert payload["reasoning_effort"] == "none"


def test_shared_admission_checks_invitation_and_resolves_tier(monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setenv("EDIT_BETA_GATE", "1")
    monkeypatch.setenv("EDIT_BETA_EMAILS", "tester@example.com")
    user = UserModel(id="owner", email="other@example.com", is_admin=False)
    assert edit_access.submission_options(user, None) == {}
    with pytest.raises(HTTPException) as error:
        edit_access.submission_options(user, {"prompt": "zoom"})
    assert error.value.status_code == 403
    user.email = "tester@example.com"
    options = edit_access.submission_options(user, {"prompt": " zoom ", "tier": "pro", "path": "/private"})
    assert options == {"brief": {"prompt": "zoom", "tier": "go"}}


def test_private_remotion_skill_submission(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException

    monkeypatch.setenv("EDIT_BETA_GATE", "0")
    raw = {"prompt": "[TH1] use the narration", "skill": "faceless",
           "faceless_mode": "parallax_story", "language": "hi-en", "path": "/untrusted"}
    for email in ("deeprajsharma592@gmail.com", "siddharthc050505@gmail.com"):
        user = SimpleNamespace(email=email, id="fixture", is_admin=False)
        assert edit_access.access_payload(email)["remotion_skills"]
        clean = edit_access.submission_options(user, raw)["brief"]
        assert clean["skill"] == "faceless" and clean["language"] == "hi-en"
        assert clean["faceless_mode"] == "parallax_story" and "path" not in clean
    other = SimpleNamespace(email="another@example.com", id="other", is_admin=True)
    assert not edit_access.access_payload(other.email, is_admin=True)["remotion_skills"]
    with pytest.raises(HTTPException) as denied:
        edit_access.submission_options(other, raw)
    assert denied.value.status_code == 403
