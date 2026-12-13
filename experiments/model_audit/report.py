"""Empirical scorecard generator for the isolated multi-model audit."""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from .ingest import SharedIngest
from .render_and_deliver import ModelDeliveryResult
from .selector_runner import SelectionAuditResult


def _build_model_record(sel: SelectionAuditResult, deliv: ModelDeliveryResult) -> dict[str, Any]:
    tels = sel.telemetry
    total_calls = len(tels)
    strict_ok = sum(1 for t in tels if t.strict_json_ok)
    extracted_ok = sum(1 for t in tels if t.extracted_json_ok)
    had_think = sum(1 for t in tels if t.had_think_block)
    total_cost = sum(t.cost_usd for t in tels)
    total_latency = sum(t.latency_s for t in tels)
    in_tok = sum(t.prompt_tokens for t in tels)
    out_tok = sum(t.completion_tokens for t in tels)
    reasoning_tok = sum(t.reasoning_tokens for t in tels)
    cached_tok = sum(t.cached_tokens for t in tels)

    scores = [int(c.get("story_score") or 0) for c in sel.selected_clips]
    avg_score = round(statistics.mean(scores), 1) if scores else 0.0

    return {
        "slug": sel.model.slug,
        "short_id": sel.model.short_id,
        "label": sel.model.label,
        "is_baseline": sel.model.is_baseline,
        "task_id": deliv.task_id,
        "calls": [t.summary_dict() for t in tels],
        "json_reliability": {
            "total_calls": total_calls,
            "strict_json_ok": strict_ok,
            "extracted_json_ok": extracted_ok,
            "had_think_block": had_think,
        },
        "tokens": {
            "prompt": in_tok,
            "completion": out_tok,
            "reasoning": reasoning_tok,
            "cached": cached_tok,
        },
        "total_latency_s": round(total_latency, 2),
        "actual_cost_usd": round(total_cost, 6),
        "cost_estimated": any(t.cost_estimated for t in tels),
        "selection": {
            "scout_candidates": sel.scout_candidates_count,
            "prefiltered": sel.prefiltered_count,
            "director_parsed": sel.director_parsed_count,
            "director_chosen": sel.director_chosen_count,
            "director_reserve": sel.director_reserve_count,
            "final_selected": len(sel.selected_clips),
            "avg_story_score": avg_score,
            "refinement_rejections": sel.refinement_rejections,
            "check_pass_rejections": sel.check_pass_rejections,
            "error": sel.selection_error,
            "clips": [
                {
                    "index": i + 1,
                    "start": float(c.get("start", 0)),
                    "end": float(c.get("end", 0)),
                    "duration_s": float(c.get("duration_s", 0)),
                    "title": c.get("viral_title") or c.get("title") or "",
                    "story_score": int(c.get("story_score") or 0),
                    "hook_type": c.get("hook_type", ""),
                    "hook_text": c.get("hook_text", ""),
                }
                for i, c in enumerate(sel.selected_clips)
            ],
        },
        "rendering": {
            "rendered_count": len(deliv.rendered_clips),
            "hyperframes_count": sum(1 for c in deliv.rendered_clips if c.hyperframes_rendered),
            "render_errors": deliv.render_errors,
            "vault_persisted": deliv.vault_persisted,
            "vault_error": deliv.vault_error,
            "clips": [
                {
                    "clip_index": c.clip_index,
                    "clip_id": c.clip_id,
                    "start": c.start,
                    "end": c.end,
                    "duration_s": c.duration_s,
                    "viral_title": c.viral_title,
                    "story_score": c.story_score,
                    "hook_type": c.hook_type,
                    "hook_text": c.hook_text,
                    "render_path": c.render_path,
                    "hyperframes_rendered": c.hyperframes_rendered,
                    "style_name": c.style_name,
                    "director_skills": c.director_skills,
                    "file_path": c.file_path,
                    "storage_url": c.storage_url,
                    "thumb_storage_url": c.thumb_storage_url,
                }
                for c in deliv.rendered_clips
            ],
        },
    }


def write_audit_reports(
    *,
    run_id: str,
    ingest: SharedIngest,
    results: list[tuple[SelectionAuditResult, ModelDeliveryResult]],
    reports_dir: Path,
    key_label: str | None = None,
) -> tuple[Path, Path]:
    records = [_build_model_record(sel, deliv) for sel, deliv in results]
    total_llm_cost = sum(r["actual_cost_usd"] for r in records)

    payload = {
        "run_id": run_id,
        "video": {
            "url": ingest.url,
            "video_id": ingest.video_id,
            "title": ingest.video_meta.get("title"),
            "duration_s": round(ingest.duration_s, 2),
            "source_kind": ingest.source_kind,
            "ingest_elapsed_s": round(ingest.ingest_elapsed_s, 2),
        },
        "key_label": key_label,
        "total_llm_cost_usd": round(total_llm_cost, 6),
        "models": records,
    }
    json_path = reports_dir / "audit_report.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# RelatiV Server Model Audit — `{ingest.video_id}` (`{run_id}`)",
        "",
        f"- **Source:** {ingest.url} (*{ingest.video_meta.get('title')}*, `{ingest.duration_s:.1f}s`, ingest via `{ingest.source_kind}` in `{ingest.ingest_elapsed_s:.1f}s`)",
        f"- **Total OpenRouter Spend:** `${total_llm_cost:.4f}` (no cross-model fallback, shared transcript/signals, identical LLM2 + HyperFrames)",
        "",
        "## Empirical Comparison",
        "",
        "| Model | Selected | Rendered (HF) | Scout → Pick | Strict JSON | Extracted JSON | Avg Score | Latency (s) | Tokens (in/out/reason) | Cost ($) | Vault |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|",
    ]
    for rec in records:
        jr = rec["json_reliability"]
        sel_r = rec["selection"]
        ren_r = rec["rendering"]
        tok = rec["tokens"]
        cost_tag = f"${rec['actual_cost_usd']:.4f}" + (" (est)" if rec["cost_estimated"] else "")
        vault_tag = "OK" if ren_r["vault_persisted"] else (f"ERR: {ren_r['vault_error']}" if ren_r["vault_error"] else "skipped")
        lines.append(
            f"| {rec['label']} (`{rec['slug']}`) "
            f"| {sel_r['final_selected']}/3 "
            f"| {ren_r['rendered_count']} ({ren_r['hyperframes_count']}) "
            f"| {sel_r['scout_candidates']} → {sel_r['director_chosen']} "
            f"| {jr['strict_json_ok']}/{jr['total_calls']} "
            f"| {jr['extracted_json_ok']}/{jr['total_calls']} "
            f"| {sel_r['avg_story_score']} "
            f"| {rec['total_latency_s']:.1f} "
            f"| {tok['prompt']}/{tok['completion']}/{tok['reasoning']} "
            f"| {cost_tag} "
            f"| {vault_tag} |"
        )

    lines.extend(["", "## Model Picks", ""])
    for rec in records:
        lines.append(f"### {rec['label']} (`{rec['slug']}`)")
        picks = rec["selection"]["clips"]
        if not picks:
            lines.append(f"- *No picks.* {rec['selection']['error'] or ''}".rstrip())
        for c in picks:
            lines.append(
                f"- **Pick {c['index']}** (`{c['start']:.1f}s–{c['end']:.1f}s`, `{c['duration_s']:.1f}s`, "
                f"score `{c['story_score']}`, hook=`{c['hook_type']}`): {c['title']}"
            )
        lines.append("")

    lines.extend(["", "## Delivered Clips & Rejections", ""])
    for rec in records:
        lines.append(f"### {rec['label']} (`{rec['slug']}`)")
        if rec["selection"]["error"]:
            lines.append(f"- **Selection note:** `{rec['selection']['error']}`")
        if rec["selection"]["check_pass_rejections"]:
            lines.append(f"- **Check-pass rejections:** `{json.dumps(rec['selection']['check_pass_rejections'])}`")
        if rec["rendering"]["render_errors"]:
            lines.append(f"- **Render errors:** `{'; '.join(rec['rendering']['render_errors'])}`")
        if not rec["rendering"]["clips"]:
            lines.append("- *No rendered clips produced.*")
        for c in rec["rendering"]["clips"]:
            link = c["storage_url"] or c["file_path"]
            lines.append(
                f"- **Clip {c['clip_index']}** (`{c['start']:.1f}s–{c['end']:.1f}s`, `{c['duration_s']:.1f}s`, "
                f"score `{c['story_score']}`, hook=`{c['hook_type']}`, path=`{c['render_path']}`): "
                f"{c['viral_title']} — {link}"
            )
        lines.append("")

    md_path = reports_dir / "audit_report.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
