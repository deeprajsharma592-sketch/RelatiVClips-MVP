"""Benchmark accounting, without any media processing or model calls."""
from pathlib import Path
import runpy

import httpx


benchmark = runpy.run_path(str(Path(__file__).parents[2] / "scripts/benchmark-unified-edit.py"))


def test_failed_plan_costs_count_once_and_unknowns_are_not_free(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    def post(_client, url, **_kwargs):
        if url.endswith("/media"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={"media": [{"media_id": "m"}]})
        assert url.endswith("/sessions")
        ledger = {"actual_spend_usd": .03, "commercial_cost_usd": .05, "failed_attempts": 2, "retries": 1}
        return httpx.Response(503, request=httpx.Request("POST", url),
                              json={"detail": {"code": "planner_gateway_failed", "cost_ledger": ledger}})

    monkeypatch.setattr(TestClient, "post", post)
    for key in ("UNIFIED_EDIT_STORE_DIR", "UNIFIED_TRANSCRIPT_CACHE_DIR", "UNIFIED_VLM_ENABLED"):
        monkeypatch.setenv(key, "")
    result = benchmark["run_benchmark"]([{"files": []}], out_dir=tmp_path)
    row = result["records"][0]["technical"]
    assert (row["failure_stage"], row["failed_attempts"], row["retries"]) == ("plan", 2, 1)
    assert result["total_actual_spend_usd"] == .03
    assert result["actual_cost_per_successful_export_usd"] is None
    success = {"technical": {"ok": True, "actual_spend_usd": .04, "commercial_cost_usd": .08}}
    records = result["records"] + [success]
    assert benchmark["summarize"](records)["actual_cost_per_successful_export_usd"] == .07
    unknown = benchmark["summarize"](records + [{"technical": {"ok": False}}])
    assert unknown["known_actual_spend_usd"] == .07
    assert unknown["total_actual_spend_usd"] is None
    assert unknown["commercial_cost_per_successful_export_usd"] is None
