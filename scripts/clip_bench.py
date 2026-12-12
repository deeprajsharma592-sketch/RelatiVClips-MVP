#!/usr/bin/env python3
"""
clip_bench.py - compare LLMs on RelatiV clip selection through OpenRouter.

Setup:
    pip install requests
    export OPENROUTER_API_KEY=...        # never hardcode or commit this (also reads .env)

Transcripts:
    Put .txt ([00:00] / [MM:SS] / [123s] / L0001|12.3|A|text) or Whisper .json files
    in --dir (default: ./transcripts) or pass --files explicitly.

Usage:
    python scripts/clip_bench.py --check-models
    python scripts/clip_bench.py --files e2e_youtube_run/transcript_full.json --runs 2
    python scripts/clip_bench.py --mode sauce --files e2e_youtube_run/transcript_full.json
    python scripts/clip_bench.py --system master_prompt.md --runs 2
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import statistics
import sys
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

API = "https://openrouter.ai/api/v1"

DEFAULT_MODELS = [
    "anthropic/claude-haiku-5.5",
    "thinkingmachines/inkling-2-small",
]

CLIP_MIN, CLIP_MAX = 15.0, 90.0
HOOK_WINDOW = 10.0

SIMPLE_SYSTEM = """You are a short-form clip editor. From the timestamped transcript,
pick up to 3 clips that could go viral. Rules:
- The hook must be in the first 10 seconds of the clip and must be an EXACT verbatim quote from the transcript.
- Each clip needs a complete setup -> payoff arc and must land cleanly at a sentence boundary (never cut off mid-thought).
- Clip duration must be between 15 and 90 seconds. Only use timestamps that exist in the transcript.
- Clips must cover distinct moments (no overlapping duplicates).
- If the transcript has no complete strong moments, return {"clips": []}.
- If callbacks link two moments, list them as [earlier_sec, later_sec] pairs.
Return ONLY valid JSON (no markdown fences, no prose) in this exact shape:
{"clips":[{"start":<sec>,"end":<sec>,"hook":"<exact quote>","info":"...",
"rehook":"...","cta":"...","callbacks":[[<sec>,<sec>]],"reason":"..."}]}"""

SAUCE_SYSTEM = """You are RelatiVSauce (rubric_ver = "sauce-0.3"), a strict short-form clip editor.
From the timestamped transcript, find up to 8 distinct complete-thought candidate moments (typically 15-60s, max 90s).
Rules:
- Open directly on the hook (no preamble, greetings, or dangling pronouns). hook_line must be an EXACT verbatim quote from the opening 10s of the candidate.
- Never start or end mid-sentence; only use timestamps supported by the transcript.
- Score each candidate honestly 0-100 across hook(0-30), reach(0-25), completeness(0-20), payoff(0-10), delivery(0-10), risk(0 to -20). 80+ is rare.
- Set chosen: true for at most 3 distinct candidates with score >= 65. Return [] / fewer chosen if none qualify.
- Preserve exact spoken wording (keep Hinglish/Hindi Romanized if spoken that way).
Return ONLY valid JSON (no prose, no fences) with this shape:
{"rubric_ver":"sauce-0.3","candidates":[{"start_s":0.0,"end_s":35.0,"hook_line":"exact quote",
"hook_type":"contrarian|bizarre|paradoxical|revealing|high_stakes|visceral|curiosity_gap|identity_challenge|none",
"broad_angle":"health|wealth|relationships|status|none",
"scores":{"hook":0,"reach":0,"completeness":0,"payoff":0,"delivery":0,"risk":0},
"score":0,"context_risk":"low|medium|high","needs_fact_check":false,"chosen":false,"is_experiment":false,
"reason":"one concise sentence","suggested_title":"short accurate title"}]}"""

SAUCE_HOOK_TYPES = {
    "contrarian", "bizarre", "paradoxical", "revealing", "high_stakes",
    "visceral", "curiosity_gap", "identity_challenge", "none",
}
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    speaker: str = ""


def load_dotenv_file(path: Path = Path(".env")) -> None:
    """Populate os.environ from .env without overriding already-set variables."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def build_headers(require_key: bool = True) -> dict[str, str]:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if require_key and not key:
        sys.exit("Set OPENROUTER_API_KEY in your environment or .env before calling chat completions.")
    out = {
        "Content-Type": "application/json",
        "HTTP-Referer": "https://relativclips.com",
        "X-Title": "RelatiV Clip Bench",
    }
    if key:
        out["Authorization"] = f"Bearer {key}"
    return out


def fetch_catalog(session: requests.Session) -> dict[str, dict[str, Any]]:
    r = session.get(f"{API}/models", headers=build_headers(require_key=False), timeout=30)
    r.raise_for_status()
    return {m["id"]: m for m in r.json().get("data", []) if isinstance(m, dict) and "id" in m}


def check_models(models: list[str]) -> int:
    session = requests.Session()
    live = fetch_catalog(session)
    missing = 0
    for slug in models:
        m = live.get(slug)
        if not m:
            missing += 1
            print(f"MISSING  {slug}")
            stem = slug.split("/")[-1].split("-")[0]
            close = [k for k in live if stem and stem in k.lower()][:5]
            if close:
                print("   similar:", ", ".join(close))
            continue
        p = m.get("pricing") or {}
        in_cost = float(p.get("prompt") or 0) * 1e6
        out_cost = float(p.get("completion") or 0) * 1e6
        ctx = m.get("context_length") or "?"
        params = set(m.get("supported_parameters") or [])
        json_mode = "response_format" in params or "structured_outputs" in params
        print(f"OK       {slug}  in=${in_cost:.3f}/M  out=${out_cost:.3f}/M  ctx={ctx}  json_mode={json_mode}")
    return 1 if missing else 0


def _parse_ts(token: str) -> float:
    parts = token.strip().split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(token)


def parse_transcript(path: str | Path) -> list[Segment]:
    """Load timestamped transcript segments from .json (Whisper) or .txt files."""
    file_path = Path(path)
    raw = file_path.read_text(encoding="utf-8")

    if file_path.suffix.lower() == ".json":
        payload = json.loads(raw)
        raw_segs = payload.get("segments") if isinstance(payload, dict) else payload
        if not isinstance(raw_segs, list) or not raw_segs:
            raise ValueError(f"No segments array in JSON transcript {file_path}")
        duration_hint = float(payload.get("duration_s") or 0) if isinstance(payload, dict) else 0.0
        segs: list[Segment] = []
        for idx, item in enumerate(raw_segs):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            start = float(item.get("start", 0.0))
            if "end" in item and item["end"] is not None:
                end = float(item["end"])
            elif idx + 1 < len(raw_segs):
                end = float(raw_segs[idx + 1].get("start", start + 5.0))
            elif duration_hint > start:
                end = duration_hint
            else:
                end = start + 6.0
            segs.append(Segment(start=start, end=max(start + 0.1, end), text=text, speaker=str(item.get("speaker") or "")))
        if not segs:
            raise ValueError(f"No non-empty segments in JSON transcript {file_path}")
        return segs

    parsed: list[tuple[float, str, str]] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_pipe = re.match(r"^L\d+\|(\d+(?:\.\d+)?)\|([^|]*)\|(.*)$", stripped)
        if m_pipe:
            t_s, speaker, text = m_pipe.groups()
            parsed.append((float(t_s), text.strip(), speaker.strip()))
            continue
        m_sec = re.match(r"^\[?(\d+(?:\.\d+)?)s\]?\s+(.*)$", stripped)
        if m_sec:
            t_s, text = m_sec.groups()
            parsed.append((float(t_s), text.strip(), ""))
            continue
        m_ts = re.match(r"^\[?(\d+:\d{2}(?::\d{2})?(?:\.\d+)?)\]?\s+(.*)$", stripped)
        if m_ts:
            ts, text = m_ts.groups()
            parsed.append((_parse_ts(ts), text.strip(), ""))
    if not parsed:
        raise ValueError(f"No timestamped lines parsed in {file_path}")

    segs = []
    for i, (start, text, speaker) in enumerate(parsed):
        end = parsed[i + 1][0] if i + 1 < len(parsed) and parsed[i + 1][0] > start else start + 6.0
        segs.append(Segment(start=start, end=end, text=text, speaker=speaker))
    return segs


def format_transcript(segs: list[Segment], max_chars: int = 120000) -> str:
    """Format segments with both start and end seconds so the model sees clip boundaries."""
    lines = []
    total = 0
    for idx, seg in enumerate(segs):
        spk = f" [{seg.speaker}]" if seg.speaker else ""
        line = f"[{seg.start:.2f}s - {seg.end:.2f}s]{spk} {seg.text}"
        if total + len(line) + 1 > max_chars:
            lines.append(f"... (truncated after segment {idx}/{len(segs)})")
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def norm(text: str) -> str:
    """Unicode-safe normalization for verbatim quote matching (supports Hinglish/Devanagari)."""
    deapostrophized = re.sub(r"[\'’`]", "", unicodedata.normalize("NFKC", text.lower()))
    kept = "".join(
        ch if (ch.isspace() or unicodedata.category(ch)[0] in ("L", "M", "N")) else " "
        for ch in deapostrophized
    )
    return re.sub(r"\s+", " ", kept).strip()


def extract_json(text: str) -> Any:
    """Extract first balanced JSON object from response text, stripping think blocks and fences."""
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S | re.I).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.M).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    start = cleaned.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    escaped = False
    for idx in range(start, len(cleaned)):
        ch = cleaned[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(cleaned[start : idx + 1])
                except Exception:
                    return None
    return None


def _estimate_cost(usage: dict[str, Any], model_meta: dict[str, Any] | None) -> tuple[float | None, bool]:
    raw_cost = usage.get("cost")
    if raw_cost is not None:
        return float(raw_cost), False
    if not model_meta:
        return None, False
    pricing = model_meta.get("pricing") or {}
    try:
        in_rate = float(pricing.get("prompt") or 0.0)
        out_rate = float(pricing.get("completion") or 0.0)
    except (TypeError, ValueError):
        return None, False
    in_tok = int(usage.get("prompt_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or 0)
    return in_tok * in_rate + out_tok * out_rate, True


def call_model(
    session: requests.Session,
    model: str,
    system: str,
    user: str,
    *,
    max_tokens: int = 4096,
    retries: int = 3,
    model_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "usage": {"include": True},
    }
    headers = build_headers(require_key=True)
    last_err = "unknown error"
    attempt = 0
    json_stripped = False

    while attempt < max(1, retries):
        t0 = time.time()
        try:
            r = session.post(f"{API}/chat/completions", headers=headers, json=body, timeout=180)
            if r.status_code == 400 and "response_format" in body and not json_stripped:
                body.pop("response_format")
                json_stripped = True
                continue
            if r.status_code in RETRYABLE_STATUS:
                last_err = f"HTTP {r.status_code}: {r.text[:240]}"
                retry_after = r.headers.get("Retry-After")
                wait_s = float(retry_after) if retry_after and retry_after.isdigit() else (2 ** attempt) * 3
                attempt += 1
                if attempt < retries:
                    time.sleep(min(wait_s, 30.0))
                continue
            if r.status_code >= 400:
                return {
                    "text": "",
                    "latency": time.time() - t0,
                    "finish_reason": None,
                    "in_tok": None,
                    "out_tok": None,
                    "reasoning_tok": None,
                    "cached_tok": None,
                    "cost": None,
                    "cost_estimated": False,
                    "error": f"HTTP {r.status_code}: {r.text[:300]}",
                }
            data = r.json()
            if "error" in data:
                err_obj = data["error"]
                raise RuntimeError(json.dumps(err_obj) if isinstance(err_obj, dict) else str(err_obj))

            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            usage = data.get("usage") or {}
            out_details = usage.get("completion_tokens_details") or {}
            in_details = usage.get("prompt_tokens_details") or {}
            cost, estimated = _estimate_cost(usage, model_meta)
            return {
                "text": msg.get("content") or "",
                "latency": time.time() - t0,
                "finish_reason": choice.get("finish_reason"),
                "in_tok": usage.get("prompt_tokens"),
                "out_tok": usage.get("completion_tokens"),
                "reasoning_tok": out_details.get("reasoning_tokens"),
                "cached_tok": in_details.get("cached_tokens"),
                "cost": cost,
                "cost_estimated": estimated,
                "error": None,
            }
        except Exception as exc:
            last_err = str(exc)
            attempt += 1
            if attempt < retries:
                time.sleep(min(2 ** (attempt - 1), 15.0))

    return {
        "text": "",
        "latency": 0.0,
        "finish_reason": None,
        "in_tok": None,
        "out_tok": None,
        "reasoning_tok": None,
        "cached_tok": None,
        "cost": None,
        "cost_estimated": False,
        "error": last_err,
    }


def _interval_iou(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


def _hook_matches_opening(hook_text: str, s: float, e: float, segs: list[Segment]) -> bool:
    nh = norm(hook_text)
    if len(nh) < 6:
        return False
    win_end = min(e, s + HOOK_WINDOW)
    opening_text = " ".join(seg.text for seg in segs if seg.end > s + 0.05 and seg.start <= win_end)
    return nh in norm(opening_text)


def _check_boundary_alignment(s: float, e: float, segs: list[Segment], tol: float = 2.0) -> bool:
    starts = [seg.start for seg in segs]
    ends = [seg.end for seg in segs]
    s_ok = any(abs(s - st) <= tol for st in starts)
    e_ok = any(abs(e - en) <= tol for en in ends)
    return s_ok and e_ok


def validate_simple(obj: Any, segs: list[Segment]) -> list[str]:
    """Validate simple benchmark output schema; empty list = clean."""
    if not isinstance(obj, dict) or not isinstance(obj.get("clips"), list):
        return ["missing clips list"]
    clips = obj["clips"]
    if not clips:
        return []  # Honest empty pick is valid JSON when source lacks strong clips.

    v: list[str] = []
    video_end = max(seg.end for seg in segs) + 1.0
    seen_spans: list[tuple[float, float]] = []

    for i, c in enumerate(clips):
        tag = f"clip{i + 1}"
        if not isinstance(c, dict):
            v.append(f"{tag}: not an object")
            continue
        try:
            s, e = float(c["start"]), float(c["end"])
        except Exception:
            v.append(f"{tag}: bad start/end")
            continue
        if not (0.0 <= s < e <= video_end):
            v.append(f"{tag}: timestamps outside transcript (0..{video_end:.1f}s)")
        if not (CLIP_MIN <= e - s <= CLIP_MAX):
            v.append(f"{tag}: length {e - s:.1f}s outside {CLIP_MIN:.0f}-{CLIP_MAX:.0f}s")
        if any(_interval_iou((s, e), prev) > 0.5 for prev in seen_spans):
            v.append(f"{tag}: overlapping duplicate span")
        seen_spans.append((s, e))
        if not _check_boundary_alignment(s, e, segs):
            v.append(f"{tag}: start/end not aligned within 2s of segment boundaries")

        for k in ("hook", "info", "rehook", "cta"):
            if not str(c.get(k, "")).strip():
                v.append(f"{tag}: missing {k}")
        if not _hook_matches_opening(str(c.get("hook", "")), s, e, segs):
            v.append(f"{tag}: hook not an exact quote inside first {HOOK_WINDOW:.0f}s of clip")

        for cb in c.get("callbacks") or []:
            if not isinstance(cb, (list, tuple)) or len(cb) != 2:
                v.append(f"{tag}: callback must be [t1, t2]")
                continue
            try:
                t1, t2 = float(cb[0]), float(cb[1])
                if not (0.0 <= t1 <= video_end and 0.0 <= t2 <= video_end):
                    v.append(f"{tag}: callback timestamp outside transcript")
            except Exception:
                v.append(f"{tag}: malformed callback")
    return v


def validate_sauce(obj: Any, segs: list[Segment]) -> list[str]:
    """Validate RelatiVSauce sauce-0.3 output schema."""
    if not isinstance(obj, dict) or not isinstance(obj.get("candidates"), list):
        return ["missing candidates list"]
    v: list[str] = []
    if obj.get("rubric_ver") != "sauce-0.3":
        v.append(f"bad rubric_ver={obj.get('rubric_ver')!r}")
    cands = obj["candidates"]
    if not cands:
        return v

    video_end = max(seg.end for seg in segs) + 1.0
    chosen_count = 0
    seen_spans: list[tuple[float, float]] = []
    for i, c in enumerate(cands):
        tag = f"cand{i + 1}"
        if not isinstance(c, dict):
            v.append(f"{tag}: not an object")
            continue
        try:
            s, e = float(c["start_s"]), float(c["end_s"])
        except Exception:
            v.append(f"{tag}: bad start_s/end_s")
            continue
        if not (0.0 <= s < e <= video_end):
            v.append(f"{tag}: timestamps outside transcript")
        if not (CLIP_MIN <= e - s <= CLIP_MAX):
            v.append(f"{tag}: length {e - s:.1f}s outside {CLIP_MIN:.0f}-{CLIP_MAX:.0f}s")
        if any(_interval_iou((s, e), prev) > 0.5 for prev in seen_spans):
            v.append(f"{tag}: duplicate/overlapping candidate")
        seen_spans.append((s, e))
        if not _check_boundary_alignment(s, e, segs):
            v.append(f"{tag}: boundaries >2s from transcript segments")
        if not _hook_matches_opening(str(c.get("hook_line", "")), s, e, segs):
            v.append(f"{tag}: hook_line not an exact quote near clip start")
        if str(c.get("hook_type") or "") not in SAUCE_HOOK_TYPES:
            v.append(f"{tag}: invalid hook_type={c.get('hook_type')!r}")
        score = c.get("score")
        if not isinstance(score, (int, float)) or not (0 <= float(score) <= 100):
            v.append(f"{tag}: invalid score={score!r}")
        if c.get("chosen") is True:
            chosen_count += 1
            if isinstance(score, (int, float)) and float(score) < 65:
                v.append(f"{tag}: chosen=true with score {score} < 65")
    if chosen_count > 3:
        v.append(f"chosen_count={chosen_count} exceeds max 3")
    return v


def _extract_item_count(obj: Any, mode: str) -> int:
    if not isinstance(obj, dict):
        return 0
    key = "candidates" if mode == "sauce" else "clips"
    items = obj.get(key)
    if not isinstance(items, list):
        return 0
    if mode == "sauce":
        return sum(1 for c in items if isinstance(c, dict) and c.get("chosen") is True)
    return len(items)


def _format_summary(rows: list[dict[str, Any]], models: list[str]) -> str:
    lines = [
        "| model | runs | valid JSON | fully clean | avg violations | truncated | avg latency s | in/out tok | total $ |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for m in models:
        rs = [r for r in rows if r["model"] == m]
        if not rs:
            continue
        costs = [r["cost"] for r in rs if r["cost"] is not None]
        est = any(r.get("cost_estimated") for r in rs)
        in_tok = sum(r["in_tok"] or 0 for r in rs)
        out_tok = sum(r["out_tok"] or 0 for r in rs)
        trunc = sum(1 for r in rs if r.get("finish_reason") == "length")
        cost_str = f"${sum(costs):.4f}" if costs else "n/a"
        if costs and len(costs) < len(rs):
            cost_str += " (partial)"
        elif costs and est:
            cost_str += " (est)"
        lines.append(
            f"| {m} | {len(rs)} | {sum(r['parse_ok'] for r in rs)}/{len(rs)} | "
            f"{sum(not r['violations'] for r in rs)}/{len(rs)} | "
            f"{statistics.mean(len(r['violations']) for r in rs):.2f} | "
            f"{trunc}/{len(rs)} | "
            f"{statistics.mean(r['latency'] for r in rs):.1f} | "
            f"{in_tok}/{out_tok} | {cost_str} |"
        )
    return "\n".join(lines)


def _write_blind_review(rows: list[dict[str, Any]], files: list[Path], out: Path) -> None:
    random.seed(7)
    sheet: list[dict[str, Any]] = []
    key: dict[str, dict[str, Any]] = {}
    for f in files:
        # Pick each model's first parseable run so run 1 parse failures don't vanish if run 2 worked.
        per_model: dict[str, dict[str, Any]] = {}
        for r in rows:
            if r["video"] == f.name and r["parse_ok"] and r["model"] not in per_model:
                per_model[r["model"]] = r
        candidates = list(per_model.values())
        random.shuffle(candidates)
        for i, r in enumerate(candidates):
            label = f"{f.stem}-{chr(65 + i)}"
            key[label] = {"model": r["model"], "run": r["run"], "violations": r["violations"]}
            sheet.append(
                {
                    "id": label,
                    "video": f.name,
                    "picked_count": r["n_clips"],
                    "output": json.dumps(r["obj"], ensure_ascii=False),
                    "would_post_0_3": "",
                    "hook_1_5": "",
                    "arc_1_5": "",
                    "notes": "",
                }
            )
    fields = list(sheet[0].keys()) if sheet else ["id", "video", "picked_count", "output", "would_post_0_3", "hook_1_5", "arc_1_5", "notes"]
    with open(out / "blind_review.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        if sheet:
            w.writerows(sheet)
    (out / "blind_key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")


def _resolve_input_files(dir_arg: str, files_arg: list[str] | None) -> list[Path]:
    if files_arg:
        files = [Path(p) for p in files_arg]
        missing = [str(p) for p in files if not p.is_file()]
        if missing:
            sys.exit(f"Transcript file(s) not found: {', '.join(missing)}")
        return files
    base = Path(dir_arg)
    files = sorted([*base.glob("*.txt"), *base.glob("*.json")])
    if not files:
        sys.exit(f"No .txt or .json transcripts found in {base}/ (pass --files or put files in {base}/)")
    return files


def main(argv: list[str] | None = None) -> int:
    load_dotenv_file()
    ap = argparse.ArgumentParser(description="Benchmark RelatiV clip selection LLMs on OpenRouter.")
    ap.add_argument("--check-models", action="store_true", help="Verify OpenRouter model slugs & pricing")
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS, help="OpenRouter model slugs to compare")
    ap.add_argument("--mode", choices=("simple", "sauce"), default="simple", help="Prompt/validator contract")
    ap.add_argument("--dir", default="transcripts", help="Directory of .txt/.json transcripts")
    ap.add_argument("--files", nargs="+", help="Explicit .txt/.json transcript files")
    ap.add_argument("--system", help="Optional custom system prompt file")
    ap.add_argument("--runs", type=int, default=2, help="Repeats per model per video")
    ap.add_argument("--max-tokens", type=int, default=4096, help="Max output tokens per completion")
    ap.add_argument("--out", default="temp/bench_out", help="Output directory for summary & blind review")
    a = ap.parse_args(argv)

    if a.check_models:
        return check_models(a.models)

    system = Path(a.system).read_text(encoding="utf-8") if a.system else (
        SAUCE_SYSTEM if a.mode == "sauce" else SIMPLE_SYSTEM
    )
    validator = validate_sauce if a.mode == "sauce" else validate_simple
    files = _resolve_input_files(a.dir, a.files)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    catalog: dict[str, dict[str, Any]] = {}
    try:
        catalog = fetch_catalog(session)
    except Exception:
        pass

    rows: list[dict[str, Any]] = []
    for f in files:
        segs = parse_transcript(f)
        user = "TRANSCRIPT:\n" + format_transcript(segs)
        for model in a.models:
            for run in range(a.runs):
                print(f"{f.name} | {model} | run {run + 1}/{a.runs}", flush=True)
                res = call_model(
                    session, model, system, user,
                    max_tokens=a.max_tokens, model_meta=catalog.get(model),
                )
                obj, parse_ok = None, False
                if not res["error"]:
                    obj = extract_json(res["text"])
                    parse_ok = obj is not None
                viol = validator(obj, segs) if parse_ok else [res["error"] or "invalid JSON"]
                rows.append({
                    "video": f.name,
                    "model": model,
                    "mode": a.mode,
                    "run": run + 1,
                    "parse_ok": parse_ok,
                    "violations": viol,
                    "n_clips": _extract_item_count(obj, a.mode) if parse_ok else 0,
                    "obj": obj,
                    "raw": res["text"],
                    **{k: res[k] for k in ("latency", "finish_reason", "in_tok", "out_tok", "reasoning_tok", "cached_tok", "cost", "cost_estimated", "error")},
                })

    (out / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = _format_summary(rows, a.models)
    (out / "summary.md").write_text(summary + "\n", encoding="utf-8")
    print("\n" + summary)

    _write_blind_review(rows, files, out)
    print(f"\nWrote {out}/summary.md, results.json, blind_review.csv (score it BEFORE opening blind_key.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
