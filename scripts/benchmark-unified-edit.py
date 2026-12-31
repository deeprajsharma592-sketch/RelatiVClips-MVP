#!/usr/bin/env python3
"""Repeatable 19-recording benchmark & speed/cost/QA runner for RelatiV Edit (Steps 8 & 9).

Runs real local Whisper (-ml 1 -sow -ojf), optional LOQ Qwen VLM, live DeepSeek planning,
localized revision, and explicit FFmpeg export on authorized recordings, keeping automated
technical metrics strictly separate from human creative rubric ratings.

Usage:
  python scripts/benchmark-unified-edit.py --manifest benchmark_manifest.json --out benchmark_report.json
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def run_benchmark(manifest: List[Dict[str, Any]], *, out_dir: Path, enable_vlm: bool = False) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ["UNIFIED_EDIT_STORE_DIR"] = str(out_dir / "store")
    os.environ["UNIFIED_TRANSCRIPT_CACHE_DIR"] = str(out_dir / "tx_v2_cache")
    os.environ["UNIFIED_VLM_ENABLED"] = "1" if enable_vlm else "0"

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.routers import auth_router, unified_edit_router

    app = FastAPI()
    app.include_router(unified_edit_router.router)
    owner = SimpleNamespace(id="benchmark-runner", email="siddharthc050505@gmail.com", is_admin=True)
    app.dependency_overrides[auth_router.get_current_user] = lambda: owner
    client = TestClient(app)

    records: List[Dict[str, Any]] = []
    total_actual_usd = 0.0
    total_commercial_usd = 0.0
    successful_exports = 0

    for idx, item in enumerate(manifest, 1):
        name = str(item.get("name") or f"clip_{idx}")
        paths = [Path(p).resolve() for p in (item.get("files") or [])]
        content_type = str(item.get("content_type") or "educational")
        language = str(item.get("language") or "en")

        t0 = time.monotonic()
        entry: Dict[str, Any] = {
            "index": idx,
            "name": name,
            "language": language,
            "content_type": content_type,
            "files": [p.name for p in paths],
            "technical": {},
            "human_rubric_pending": {
                "story_clarity_1_to_5": None,
                "pacing_1_to_5": None,
                "visual_relevance_1_to_5": None,
                "emotional_appropriateness_1_to_5": None,
                "caption_quality_1_to_5": None,
                "professional_appearance_1_to_5": None,
                "publishability_1_to_5": None,
                "important_content_lost": None,
                "reviewer_notes": "",
            },
        }
        try:
            upload_files = [("files", (p.name, p.read_bytes(), "video/mp4")) for p in paths]
            up = client.post("/api/v1/edit/unified/media", files=upload_files)
            up.raise_for_status()
            mids = [m["media_id"] for m in up.json()["media"]]

            t_plan = time.monotonic()
            s_resp = client.post(
                "/api/v1/edit/unified/sessions",
                json={
                    "title": name,
                    "media_ids": mids,
                    "prompt": str(item.get("prompt") or ""),
                    "content_type": content_type,
                },
            )
            plan_sec = round(time.monotonic() - t_plan, 2)
            s_resp.raise_for_status()
            sess = s_resp.json()

            t_exp = time.monotonic()
            e_resp = client.post(
                f"/api/v1/edit/unified/sessions/{sess['session_id']}/export",
                json={
                    "explicit_export": True,
                    "approved_version_id": sess["version_id"],
                    "approved_timeline_hash": sess["timeline_hash"],
                    "polish_audio": False,
                },
            )
            exp_sec = round(time.monotonic() - t_exp, 2)
            e_resp.raise_for_status()
            exp = e_resp.json()

            ledger = exp.get("cost_ledger") or {}
            act_usd = float(ledger.get("actual_spend_usd") or 0.0)
            com_usd = float(ledger.get("commercial_cost_usd") or 0.0)
            total_actual_usd += act_usd
            total_commercial_usd += com_usd
            ok = bool(exp.get("ok"))
            if ok:
                successful_exports += 1

            entry["technical"] = {
                "ok": ok,
                "model_mode": sess.get("model_mode"),
                "model_used": sess.get("model_used"),
                "vlm_status": (sess.get("semantic_vision") or {}).get("status", "disabled"),
                "plan_sec": plan_sec,
                "export_sec": exp_sec,
                "total_sec": round(time.monotonic() - t0, 2),
                "duration_sec": sess["timeline"]["duration"],
                "scene_count": len(sess["timeline"]["scenes"]),
                "av_sync_delta_ms": (exp.get("parity_check") or {}).get("av_sync_delta_ms"),
                "qa_passed": (exp.get("qa_report") or {}).get("passed"),
                "actual_spend_usd": act_usd,
                "commercial_cost_usd": com_usd,
                "retries": ledger.get("retries", 0),
            }
        except Exception as exc:
            entry["technical"] = {"ok": False, "error": str(exc)[:300], "total_sec": round(time.monotonic() - t0, 2)}
        records.append(entry)

    return {
        "total_attempted": len(records),
        "successful_exports": successful_exports,
        "success_rate_pct": round((100.0 * successful_exports / max(1, len(records))), 1),
        "total_actual_spend_usd": round(total_actual_usd, 6),
        "total_commercial_cost_usd": round(total_commercial_usd, 6),
        "actual_cost_per_successful_export_usd": (
            round(total_actual_usd / successful_exports, 6) if successful_exports else None
        ),
        "commercial_cost_per_successful_export_usd": (
            round(total_commercial_usd / successful_exports, 6) if successful_exports else None
        ),
        "records": records,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run RelatiV Edit benchmark manifest.")
    ap.add_argument("--manifest", required=True, help="JSON list of {name, files, language, content_type}")
    ap.add_argument("--out", required=True, help="Output directory for report and isolated store")
    ap.add_argument("--enable-vlm", action="store_true", help="Enable LOQ Ollama VLM during benchmark")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out_dir = Path(args.out).resolve()
    report = run_benchmark(manifest, out_dir=out_dir, enable_vlm=args.enable_vlm)
    (out_dir / "benchmark_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "records"}, indent=2))
    return 0 if report["successful_exports"] == report["total_attempted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
