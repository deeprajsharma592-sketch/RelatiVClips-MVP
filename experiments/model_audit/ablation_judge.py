#!/usr/bin/env python3
"""Blind LLM judge for selection ablations: score each unique picked window from transcript only."""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

import requests

from experiments.model_audit.ingest import run_shared_ingest
from experiments.model_audit.sandbox import AuditSandbox

MODES = ("transcript", "sound", "video")
JUDGE_MODEL = "thinkingmachines/inkling-2-mini"
OPENROUTER_API = "https://openrouter.ai/api/v1"

RUBRIC = (
    "Score each candidate window 0-100 using RelatiVSauce sauce-0.3: hook 30, reach 25, "
    "completeness 20, payoff 10, delivery 10, risk penalty up to 20. Judge only from the transcript. "
    "A cold viewer must understand who/what matters, why it matters, and what changed. "
    "Reject misleading cuts and unresolved setups. 80+ is rare, 90+ exceptional."
)


def load_clips(base: Path, vid: str, mode: str) -> list[dict]:
    path = base / f"abl-{vid}-{mode}" / "reports" / "audit_report.json"
    if not path.exists():
        return []
    rec = (json.loads(path.read_text()).get("models") or [None])[0]
    if not rec:
        return []
    return list((rec.get("selection") or {}).get("clips") or [])


def dedup_windows(clips_by_mode: dict[str, list[dict]]) -> list[dict]:
    unique: list[dict] = []
    for mode in MODES:
        for clip in clips_by_mode.get(mode) or []:
            start, end = float(clip["start"]), float(clip["end"])
            placed = False
            for win in unique:
                overlap = min(end, win["end"]) - max(start, win["start"])
                shorter = min(end - start, win["end"] - win["start"])
                if shorter > 0 and overlap / shorter >= 0.6:
                    win["modes"].append(mode)
                    placed = True
                    break
            if not placed:
                unique.append({"start": start, "end": end, "modes": [mode]})
    return unique


def text_for_window(segments: list[dict], start: float, end: float, limit: int = 1100) -> str:
    parts = [
        str(seg.get("text", "")).strip()
        for seg in segments
        if float(seg.get("end", 0)) > start and float(seg.get("start", 0)) < end
    ]
    text = " ".join(p for p in parts if p)
    return text[:limit]


def judge(prompt: str) -> tuple[dict, dict]:
    key = (os.environ.get("OPENROUTER_AUDIT_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("OPENROUTER_AUDIT_API_KEY is required")
    resp = requests.post(
        f"{OPENROUTER_API}/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": JUDGE_MODEL,
            "temperature": 0.0,
            "max_tokens": 3000,
            "usage": {"include": True},
            "reasoning": {"effort": "none"},
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=(15, 240),
    )
    resp.raise_for_status()
    payload = resp.json()
    choice = (payload.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content") or ""
    if not content.strip():
        raise RuntimeError(
            f"Empty judge content (finish_reason={choice.get('finish_reason')}, usage={payload.get('usage')})"
        )
    match = re.search(r"\{[\s\S]*\}", content)
    data = json.loads(match.group(0) if match else content)
    return data, payload.get("usage") or {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", nargs="+", default=["i0dfntgO7dc", "L0D09APGVfU"])
    ap.add_argument("--base", default="temp/model_audit")
    args = ap.parse_args()
    base = Path(args.base)
    urls = {
        "i0dfntgO7dc": "https://youtu.be/i0dfntgO7dc",
        "L0D09APGVfU": "https://youtu.be/L0D09APGVfU",
    }
    results: dict = {}

    for vid in args.videos:
        clips_by_mode = {mode: load_clips(base, vid, mode) for mode in MODES}
        windows = dedup_windows(clips_by_mode)
        sandbox = AuditSandbox.create(run_id=f"judge-{vid}", base_dir=args.base)
        log = sandbox.setup_logging(f"judge-{vid}")
        ingest = run_shared_ingest(urls[vid], sandbox, log, run_id=f"judge-{vid}", signal_mode="transcript")
        segments = ingest.segments

        lines = [
            "You are a strict, blind short-form clip judge.",
            RUBRIC,
            'Return strict JSON only: {"scores":[{"id":"W1","score":0,"reason":"..."}]}',
            "Candidate windows are transcript slices from one long video. Timestamps are source seconds.",
            "",
        ]
        for i, win in enumerate(windows, 1):
            win["id"] = f"W{i}"
            lines.append(f'{win["id"]} [{win["start"]:.0f}-{win["end"]:.0f}s]: {text_for_window(segments, win["start"], win["end"])}')
        data, usage = judge("\n".join(lines))

        scores = {row["id"]: float(row["score"]) for row in data.get("scores", []) if "id" in row}
        for win in windows:
            win["score"] = scores.get(win["id"])
        per_mode = {}
        for mode in MODES:
            vals = [w["score"] for w in windows if mode in w["modes"] and w["score"] is not None]
            per_mode[mode] = round(sum(vals) / len(vals), 1) if vals else None
        results[vid] = {
            "windows": windows,
            "per_mode_mean": per_mode,
            "judge_usage": usage,
        }
        print(f"\n## {vid} — judge {JUDGE_MODEL}")
        for win in windows:
            print(f'{win["id"]} {win["start"]:.1f}-{win["end"]:.1f}s score={win["score"]} modes={",".join(win["modes"])}')
        print("per-mode mean:", per_mode)
        print("judge usage:", {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "cost")})

    out = base / "ablation_judge.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
