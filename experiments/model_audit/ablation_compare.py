#!/usr/bin/env python3
"""Compare DeepSeek selection ablations across transcript/sound/video signal modes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MODES = ("transcript", "sound", "video")


def load_run(base: Path, vid: str, mode: str) -> dict | None:
    path = base / f"abl-{vid}-{mode}" / "reports" / "audit_report.json"
    if not path.exists():
        return None
    report = json.loads(path.read_text())
    rec = (report.get("models") or [None])[0]
    if not rec:
        return None
    return {
        "tokens": rec.get("tokens") or {},
        "cost_usd": float(rec.get("actual_cost_usd") or 0.0),
        "latency_s": float(rec.get("total_latency_s") or 0.0),
        "calls": int((rec.get("json_reliability") or {}).get("total_calls") or 0),
        "strict_ok": int((rec.get("json_reliability") or {}).get("strict_json_ok") or 0),
        "avg_score": float((rec.get("selection") or {}).get("avg_story_score") or 0.0),
        "scout": int((rec.get("selection") or {}).get("scout_candidates") or 0),
        "clips": list((rec.get("selection") or {}).get("clips") or []),
        "error": (rec.get("selection") or {}).get("error"),
    }


def matched_pairs(left: list[dict], right: list[dict], min_frac: float = 0.5) -> int:
    used: set[int] = set()
    matched = 0
    for a in left:
        best_idx, best_frac = None, 0.0
        for j, b in enumerate(right):
            if j in used:
                continue
            overlap = min(float(a["end"]), float(b["end"])) - max(float(a["start"]), float(b["start"]))
            if overlap <= 0:
                continue
            shorter = min(float(a["end"]) - float(a["start"]), float(b["end"]) - float(b["start"]))
            if shorter <= 0:
                continue
            frac = overlap / shorter
            if frac > best_frac:
                best_idx, best_frac = j, frac
        if best_idx is not None and best_frac >= min_frac:
            used.add(best_idx)
            matched += 1
    return matched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", nargs="+", default=["i0dfntgO7dc", "L0D09APGVfU"])
    ap.add_argument("--base", default="temp/model_audit")
    ap.add_argument("--out", default="temp/model_audit/ablation_summary.json")
    args = ap.parse_args()

    base = Path(args.base)
    summary: dict = {"videos": {}}
    for vid in args.videos:
        runs = {mode: load_run(base, vid, mode) for mode in MODES}
        entry: dict = {"runs": runs, "overlap": {}}
        present = [m for m in MODES if runs[m]]
        for a in present:
            for b in present:
                if a < b:
                    entry["overlap"][f"{a}__{b}"] = {
                        "matched": matched_pairs(runs[a]["clips"], runs[b]["clips"]),
                        "n": len(runs[a]["clips"]) + len(runs[b]["clips"]),
                    }
        summary["videos"][vid] = entry

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    for vid, entry in summary["videos"].items():
        print(f"\n## {vid}")
        print("| Mode | Clips | Avg self-score | Scout | Calls | Tokens in | Tokens out | LLM $ | Latency s | Error |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for mode in MODES:
            run = entry["runs"][mode]
            if not run:
                print(f"| {mode} | missing | | | | | | | | |")
                continue
            tok = run["tokens"]
            err = (run["error"] or "").replace("|", "/")[:60]
            print(
                f"| {mode} | {len(run['clips'])} | {run['avg_score']:.1f} | {run['scout']} | "
                f"{run['calls']} | {int(tok.get('prompt') or 0)} | {int(tok.get('completion') or 0)} | "
                f"${run['cost_usd']:.5f} | {run['latency_s']:.1f} | {err} |"
            )
        for pair, ov in entry["overlap"].items():
            a, b = pair.split("__")
            n = ov["n"] or 1
            print(f"- overlap {a} vs {b}: {ov['matched']} matched of {ov['n']} picks ({100*ov['matched']/n:.0f}% of pooled)")
    print(f"\nsummary written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
