"""Unit tests for Phase 13-15: Cost Accounting and Director MCP Server."""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from backend.pipeline.cost_accounting import (
    BudgetExceededError,
    CostTracker,
    ModelPricing,
)
from director_mcp import (
    DirectorMCPServer,
    call_tool,
    handle_jsonrpc_request,
    list_tools,
    serve_stdio,
)
from director_tools import TOOL_SPECS, tool_names


# --------------------------------------------------------------------------- #
# Cost Accounting (Phase 13)
# --------------------------------------------------------------------------- #


class TestModelPricing:
    def test_compute_cost_exact(self) -> None:
        pricing = ModelPricing(
            model="test-model",
            input_cost_per_million=2.0,
            output_cost_per_million=10.0,
            cached_input_cost_per_million=0.5,
        )
        cost = pricing.compute_cost(
            input_tokens=500_000,
            output_tokens=100_000,
            cached_input_tokens=200_000,
        )
        # 1.0 + 1.0 + 0.1 = 2.1
        assert cost == pytest.approx(2.1)

    def test_negative_rates_or_tokens_raise(self) -> None:
        with pytest.raises(ValueError):
            ModelPricing("bad", input_cost_per_million=-1.0)
        pricing = ModelPricing("ok", input_cost_per_million=1.0)
        with pytest.raises(ValueError):
            pricing.compute_cost(input_tokens=-5)


class TestCostTracker:
    def test_tracks_llm_tokens_and_render_time_per_clip_and_model(self) -> None:
        tracker = CostTracker(
            job_id="job-1",
            pricing_table={
                "model-a": ModelPricing("model-a", 1.0, 4.0, 0.2),
                "model-b": ModelPricing("model-b", 2.0, 8.0),
            },
            render_cost_per_second=0.01,
        )

        c1 = tracker.record_llm_usage(
            "clip-1",
            "model-a",
            input_tokens=100_000,
            output_tokens=50_000,
            cached_input_tokens=50_000,
        )
        # 0.10 + 0.20 + 0.01 = 0.31
        assert c1 == pytest.approx(0.31)

        # OpenAI-style usage dict on clip-1 with model-b
        c2 = tracker.record_llm_usage(
            "clip-1",
            "model-b",
            usage={"prompt_tokens": 50_000, "completion_tokens": 25_000},
        )
        # 0.10 + 0.20 = 0.30
        assert c2 == pytest.approx(0.30)

        r1 = tracker.record_render_time("clip-1", 12.5)
        assert r1 == pytest.approx(0.125)

        # Second clip
        tracker.record_llm_usage("clip-2", "model-a", input_tokens=50_000, output_tokens=0)

        clip1 = tracker.clip_summary("clip-1")
        assert clip1["llm_calls"] == 2
        assert clip1["input_tokens"] == 150_000
        assert clip1["output_tokens"] == 75_000
        assert clip1["cached_input_tokens"] == 50_000
        assert clip1["llm_cost_usd"] == pytest.approx(0.61)
        assert clip1["render_calls"] == 1
        assert clip1["render_seconds"] == pytest.approx(12.5)
        assert clip1["render_cost_usd"] == pytest.approx(0.125)
        assert clip1["total_cost_usd"] == pytest.approx(0.735)
        assert set(clip1["by_model"].keys()) == {"model-a", "model-b"}

        model_a = tracker.model_summary("model-a")
        assert model_a["calls"] == 2
        assert model_a["input_tokens"] == 150_000
        assert model_a["cost_usd"] == pytest.approx(0.36)

        job = tracker.job_summary()
        assert job["job_id"] == "job-1"
        assert job["clip_count"] == 2
        assert job["total_render_seconds"] == pytest.approx(12.5)
        assert job["total_cost_usd"] == pytest.approx(0.785)
        assert tracker.total_cost_usd == pytest.approx(0.785)

    def test_per_clip_budget_cap_raises(self) -> None:
        tracker = CostTracker(
            pricing_table={"m": ModelPricing("m", 10.0, 10.0)},
            per_clip_budget_usd=0.05,
        )
        tracker.record_llm_usage("clip-1", "m", input_tokens=3_000, output_tokens=0)
        with pytest.raises(BudgetExceededError) as exc_info:
            tracker.record_llm_usage("clip-1", "m", input_tokens=3_000, output_tokens=0)

        assert exc_info.value.scope == "clip"
        assert exc_info.value.clip_id == "clip-1"
        assert exc_info.value.cap_usd == pytest.approx(0.05)

    def test_per_job_budget_cap_raises_across_clips(self) -> None:
        tracker = CostTracker(
            pricing_table={"m": ModelPricing("m", 10.0, 10.0)},
            render_cost_per_second=0.02,
            per_clip_budget_usd=0.10,
            per_job_budget_usd=0.12,
        )
        tracker.record_llm_usage("clip-1", "m", input_tokens=8_000)  # $0.08
        tracker.record_render_time("clip-1", 1.0)  # +$0.02 -> $0.10 (at clip cap)

        with pytest.raises(BudgetExceededError) as exc_info:
            tracker.record_render_time("clip-2", 2.0)  # +$0.04 -> job $0.14 > $0.12

        assert exc_info.value.scope == "job"
        assert exc_info.value.clip_id == "clip-2"

    def test_render_seconds_cap_and_preflight_check(self) -> None:
        tracker = CostTracker(
            render_cost_per_second=0.0,
            per_clip_render_seconds_cap=10.0,
        )
        tracker.record_render_time("clip-a", 6.0)
        with pytest.raises(BudgetExceededError) as exc_info:
            tracker.check_budget("clip-a", additional_render_seconds=5.0)
        assert exc_info.value.metric == "render_seconds"

        with pytest.raises(BudgetExceededError):
            tracker.record_render_time("clip-a", 5.0)

    def test_validation_and_reset(self) -> None:
        tracker = CostTracker()
        with pytest.raises(ValueError):
            tracker.record_llm_usage("", "claude-haiku-5-5", input_tokens=10)
        with pytest.raises(ValueError):
            tracker.record_render_time("clip-1", -1.0)

        tracker.record_llm_usage("clip-1", "unknown-custom-model", input_tokens=1_000)
        assert tracker.clip_cost("clip-1") > 0.0
        tracker.reset()
        assert tracker.total_cost_usd == 0.0
        assert tracker.clip_cost("clip-1") == 0.0


# --------------------------------------------------------------------------- #
# Director MCP Server (Phase 14-15)
# --------------------------------------------------------------------------- #


class TestDirectorMCPServer:
    def test_list_tools_matches_director_tools_registry(self) -> None:
        tools = list_tools()
        assert len(tools) == len(TOOL_SPECS)
        assert [t["name"] for t in tools] == tool_names()
        for tool in tools:
            assert isinstance(tool["name"], str) and tool["name"]
            assert isinstance(tool["description"], str) and tool["description"]
            assert isinstance(tool["inputSchema"], dict)
            assert tool["inputSchema"].get("type") == "object"

    def test_call_tool_executes_real_director_tools(self) -> None:
        created = call_tool(
            "create_document",
            {"clip_id": "mcp-clip-1", "source_path": "data/fixtures/sample_5s.mp4"},
        )
        assert created["ok"] is True
        doc = created["document"]
        assert doc["clip_id"] == "mcp-clip-1"

        validated = call_tool("validate_document", {"document": doc})
        assert validated["ok"] is True

        unknown = call_tool("does_not_exist", {})
        assert unknown["ok"] is False
        assert "unknown tool" in unknown["error"]

    def test_jsonrpc_lifecycle_and_tool_call(self) -> None:
        server = DirectorMCPServer()

        init_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            }
        )
        assert init_resp is not None
        assert init_resp["id"] == 1
        assert init_resp["result"]["protocolVersion"] == "2024-11-05"
        assert "tools" in init_resp["result"]["capabilities"]

        notif_resp = server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        assert notif_resp is None
        assert server.initialized is True

        ping_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert ping_resp == {"jsonrpc": "2.0", "id": 2, "result": {}}

        list_resp = server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        assert list_resp is not None
        assert len(list_resp["result"]["tools"]) == len(TOOL_SPECS)

        call_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "create_document",
                    "arguments": {
                        "clip_id": "rpc-clip",
                        "source_path": "data/fixtures/sample_5s.mp4",
                    },
                },
            }
        )
        assert call_resp is not None
        assert call_resp["result"]["isError"] is False
        payload = json.loads(call_resp["result"]["content"][0]["text"])
        assert payload["ok"] is True
        assert payload["document"]["clip_id"] == "rpc-clip"

        err_call = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "nonexistent_tool", "arguments": {}},
            }
        )
        assert err_call is not None
        assert err_call["result"]["isError"] is True

    def test_jsonrpc_error_codes(self) -> None:
        bad_method = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 10, "method": "nope"})
        assert bad_method is not None
        assert bad_method["error"]["code"] == -32601

        bad_params = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {}}
        )
        assert bad_params is not None
        assert bad_params["error"]["code"] == -32602

        bad_ver = handle_jsonrpc_request({"jsonrpc": "1.0", "id": 12, "method": "ping"})
        assert bad_ver is not None
        assert bad_ver["error"]["code"] == -32600

    def test_serve_stdio_round_trip(self) -> None:
        requests = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            "",
            "{not valid json",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "create_document",
                        "arguments": {
                            "clip_id": "stdio-clip",
                            "source_path": "data/fixtures/sample_5s.mp4",
                        },
                    },
                }
            ),
        ]
        stdin = io.StringIO("\n".join(requests) + "\n")
        stdout = io.StringIO()

        exit_code = serve_stdio(stdin=stdin, stdout=stdout)
        assert exit_code == 0

        lines = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
        # 4 responses: initialize, parse error, tools/list, tools/call (notification & blank skipped)
        assert len(lines) == 4
        assert lines[0]["id"] == 1
        assert lines[1]["error"]["code"] == -32700
        assert lines[2]["id"] == 2
        assert len(lines[2]["result"]["tools"]) == len(TOOL_SPECS)
        assert lines[3]["id"] == 3
        assert lines[3]["result"]["isError"] is False

    def test_cli_module_stdio_subprocess(self) -> None:
        payload = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"}) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "director_mcp.server"],
            input=payload,
            text=True,
            capture_output=True,
            check=True,
        )
        resp = json.loads(proc.stdout.strip())
        assert resp == {"jsonrpc": "2.0", "id": 99, "result": {}}
