from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_FIXTURES_PATH = (
    REPO_ROOT / "backend" / "tests" / "fixtures" / "take_selection" / "manifest.json"
)

TAKE_KEPT_THRESHOLD = 0.8
TAKE_DROPPED_THRESHOLD = 0.2
BOILERPLATE_DROPPED_THRESHOLD = 0.8


# ---------------------------------------------------------------------------
# Fixture loading & schema validation
# ---------------------------------------------------------------------------


def load_corpus(manifest_path: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load manifest and all referenced fixture cases."""
    path = Path(manifest_path)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    base_dir = path.parent
    cases: list[dict[str, Any]] = []
    for entry in manifest.get("cases", []):
        case_path = base_dir / entry["path"]
        case = json.loads(case_path.read_text(encoding="utf-8"))
        cases.append(case)
    return manifest, cases


def validate_case(case: Mapping[str, Any]) -> list[str]:
    """Validate a single fixture case against the corpus schema. Returns error messages."""
    errors: list[str] = []
    cid = str(case.get("id") or "<missing-id>")

    for req in ("id", "description", "tags", "brief", "words", "golden"):
        if req not in case:
            errors.append(f"{cid}: missing required field '{req}'")
    if errors:
        return errors

    if not isinstance(case["id"], str) or not case["id"].strip():
        errors.append(f"{cid}: 'id' must be a non-empty string")
    if not isinstance(case["description"], str) or not case["description"].strip():
        errors.append(f"{cid}: 'description' must be a non-empty string")
    if not isinstance(case["tags"], list) or not case["tags"] or not all(
        isinstance(t, str) and t.strip() for t in case["tags"]
    ):
        errors.append(f"{cid}: 'tags' must be a non-empty list of strings")

    audio_mode = case.get("audio_mode", "text_only")
    if audio_mode not in ("text_only", "audio"):
        errors.append(f"{cid}: invalid audio_mode {audio_mode!r}")

    brief = case["brief"]
    if not isinstance(brief, Mapping) or "tier" not in brief or "prompt" not in brief:
        errors.append(f"{cid}: 'brief' must include 'tier' and 'prompt'")

    words = case["words"]
    if not isinstance(words, list) or not words:
        errors.append(f"{cid}: 'words' must be a non-empty list")
        return errors

    prev_start: float | None = None
    prev_end: float | None = None
    for idx, w in enumerate(words):
        if not isinstance(w, Mapping):
            errors.append(f"{cid}: words[{idx}] must be an object")
            continue
        tok = w.get("word")
        if not isinstance(tok, str) or not tok.strip():
            errors.append(f"{cid}: words[{idx}].word must be a non-empty string")
        start = w.get("start")
        end = w.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            errors.append(f"{cid}: words[{idx}] start/end must be numbers")
            continue
        if not (math.isfinite(start) and math.isfinite(end)):
            errors.append(f"{cid}: words[{idx}] start/end must be finite")
            continue
        if start < 0 or end <= start:
            errors.append(f"{cid}: words[{idx}] invalid interval [{start}, {end}]")
        if prev_start is not None and start < prev_start:
            errors.append(f"{cid}: words[{idx}].start ({start}) < previous start ({prev_start})")
        if prev_end is not None and start < prev_end - 1e-6:
            errors.append(f"{cid}: words[{idx}].start ({start}) overlaps previous end ({prev_end})")
        prev_start, prev_end = float(start), float(end)

        if "probability" in w and w["probability"] is not None:
            prob = w["probability"]
            if not isinstance(prob, (int, float)) or not (0.0 <= float(prob) <= 1.0):
                errors.append(f"{cid}: words[{idx}].probability out of [0, 1]: {prob!r}")

    golden = case["golden"]
    if not isinstance(golden, Mapping):
        errors.append(f"{cid}: 'golden' must be an object")
        return errors

    n = len(words)
    all_idx = set(range(n))

    for gfield in ("no_op", "kept_indices", "dropped_indices", "rejectable_indices", "take_groups"):
        if gfield not in golden:
            errors.append(f"{cid}: golden missing '{gfield}'")
    if errors:
        return errors

    if not isinstance(golden["no_op"], bool):
        errors.append(f"{cid}: golden.no_op must be bool")

    def _check_idx_list(name: str, vals: Any) -> set[int]:
        if not isinstance(vals, list) or not all(type(i) is int for i in vals):
            errors.append(f"{cid}: golden.{name} must be a list of ints")
            return set()
        if vals != sorted(set(vals)):
            errors.append(f"{cid}: golden.{name} must be strictly sorted with unique ints")
        out_of_range = [i for i in vals if i < 0 or i >= n]
        if out_of_range:
            errors.append(f"{cid}: golden.{name} has out-of-range indices: {out_of_range}")
        return set(vals)

    kept_set = _check_idx_list("kept_indices", golden["kept_indices"])
    dropped_set = _check_idx_list("dropped_indices", golden["dropped_indices"])
    rejectable_set = _check_idx_list("rejectable_indices", golden["rejectable_indices"])
    boilerplate_set = _check_idx_list("boilerplate_indices", golden.get("boilerplate_indices", []))

    if kept_set & dropped_set:
        errors.append(f"{cid}: golden.kept_indices and dropped_indices overlap")
    if (kept_set | dropped_set) != all_idx:
        errors.append(f"{cid}: golden.kept_indices U dropped_indices != range({n})")
    if not dropped_set.issubset(rejectable_set):
        errors.append(f"{cid}: golden.dropped_indices must be a subset of rejectable_indices")
    if not boilerplate_set.issubset(dropped_set):
        errors.append(f"{cid}: golden.boilerplate_indices must be a subset of dropped_indices")

    take_groups = golden["take_groups"]
    if not isinstance(take_groups, list):
        errors.append(f"{cid}: golden.take_groups must be a list")
        return errors

    if golden["no_op"]:
        if dropped_set or rejectable_set or boilerplate_set or take_groups:
            errors.append(f"{cid}: no_op case must have empty drops, rejectable, boilerplate, and take_groups")
    else:
        if not dropped_set:
            errors.append(f"{cid}: non-no_op case must drop at least one word")

    seen_group_ids: set[str] = set()
    claimed_indices: set[int] = set(boilerplate_set)
    accounted_drops: set[int] = set(boilerplate_set)

    for grp in take_groups:
        gid = grp.get("group_id")
        if not isinstance(gid, str) or not gid.strip():
            errors.append(f"{cid}: take_group missing valid group_id")
            continue
        if gid in seen_group_ids:
            errors.append(f"{cid}: duplicate group_id {gid!r}")
        seen_group_ids.add(gid)

        mtype = grp.get("match_type")
        if mtype not in ("exact", "fuzzy"):
            errors.append(f"{cid}/{gid}: match_type must be 'exact' or 'fuzzy', got {mtype!r}")

        takes = grp.get("takes")
        if not isinstance(takes, list) or len(takes) < 2:
            errors.append(f"{cid}/{gid}: take_group must contain at least 2 takes")
            continue

        take_ids: dict[str, set[int]] = {}
        for t in takes:
            tid = t.get("take_id")
            if not isinstance(tid, str) or not tid.strip():
                errors.append(f"{cid}/{gid}: take missing take_id")
                continue
            if tid in take_ids:
                errors.append(f"{cid}/{gid}: duplicate take_id {tid!r}")
            t_idx = _check_idx_list(f"take_groups[{gid}].{tid}.word_indices", t.get("word_indices"))
            if not t_idx:
                errors.append(f"{cid}/{gid}/{tid}: empty word_indices")
            if claimed_indices & t_idx:
                errors.append(f"{cid}/{gid}/{tid}: word_indices overlap another take or boilerplate")
            claimed_indices |= t_idx
            take_ids[tid] = t_idx

        pref = grp.get("preferred_take_id")
        acc = grp.get("acceptable_take_ids")
        if pref not in take_ids:
            errors.append(f"{cid}/{gid}: preferred_take_id {pref!r} not in takes")
        if not isinstance(acc, list) or not acc or any(a not in take_ids for a in acc):
            errors.append(f"{cid}/{gid}: acceptable_take_ids invalid: {acc!r}")
        elif pref not in acc:
            errors.append(f"{cid}/{gid}: preferred_take_id {pref!r} must be in acceptable_take_ids")

        for tid, t_idx in take_ids.items():
            if tid == pref:
                if not t_idx.issubset(kept_set):
                    errors.append(f"{cid}/{gid}/{tid}: preferred take indices must all be in kept_indices")
            else:
                if not t_idx.issubset(dropped_set):
                    errors.append(f"{cid}/{gid}/{tid}: non-preferred take indices must all be in dropped_indices")
                accounted_drops |= t_idx

    unaccounted = dropped_set - accounted_drops
    if unaccounted:
        errors.append(f"{cid}: dropped_indices not covered by boilerplate or non-preferred takes: {sorted(unaccounted)}")

    return errors


def evaluate_case(
    case: Mapping[str, Any],
    predicted_kept: Sequence[int],
) -> dict[str, Any]:
    """Score a single planner output against a fixture's golden labels."""
    words = case["words"]
    n = len(words)
    all_idx = set(range(n))
    pred_kept_set = {int(i) for i in predicted_kept if 0 <= int(i) < n}
    pred_dropped_set = all_idx - pred_kept_set

    golden = case["golden"]
    no_op = bool(golden["no_op"])
    golden_dropped = set(golden["dropped_indices"])
    golden_rejectable = set(golden["rejectable_indices"])
    boilerplate_set = set(golden.get("boilerplate_indices", []))
    take_groups = golden.get("take_groups", [])

    protected_unique = all_idx - golden_rejectable
    dropped_outside_rejectable = sorted(pred_dropped_set - golden_rejectable)

    # Evaluate each take group
    group_results: list[dict[str, Any]] = []
    lost_take_groups: list[str] = []

    for grp in take_groups:
        gid = grp["group_id"]
        mtype = grp["match_type"]
        pref_id = grp["preferred_take_id"]
        acceptable_ids = set(grp["acceptable_take_ids"])
        takes = grp["takes"]

        take_ratios: dict[str, float] = {}
        kept_takes: list[str] = []
        dropped_takes: list[str] = []
        complete_takes: list[str] = []

        for t in takes:
            tid = t["take_id"]
            t_idx = set(t["word_indices"])
            ratio = len(t_idx & pred_kept_set) / len(t_idx) if t_idx else 1.0
            take_ratios[tid] = round(ratio, 4)
            if ratio >= TAKE_KEPT_THRESHOLD:
                kept_takes.append(tid)
            elif ratio <= TAKE_DROPPED_THRESHOLD:
                dropped_takes.append(tid)
            if t.get("role") != "false_start":
                complete_takes.append(tid)

        # Unique content check within group: at least one complete take (or any take
        # if all marked false_start) must be kept.
        required_pool = complete_takes or [t["take_id"] for t in takes]
        if not any(take_ratios.get(tid, 0.0) >= TAKE_KEPT_THRESHOLD for tid in required_pool):
            lost_take_groups.append(gid)

        cleaned = len(kept_takes) == 1 and len(dropped_takes) == len(takes) - 1
        chosen_take_id = kept_takes[0] if cleaned else None
        winner_match = bool(cleaned and chosen_take_id in acceptable_ids)
        preferred_match = bool(cleaned and chosen_take_id == pref_id)

        # Word-level recall for this group's losing takes
        losing_words = set()
        for t in takes:
            if t["take_id"] != pref_id:
                losing_words.update(t["word_indices"])
        word_recall = (
            len(pred_dropped_set & losing_words) / len(losing_words)
            if losing_words
            else 1.0
        )

        group_results.append(
            {
                "group_id": gid,
                "match_type": mtype,
                "preferred_take_id": pref_id,
                "acceptable_take_ids": sorted(acceptable_ids),
                "chosen_take_id": chosen_take_id,
                "take_kept_ratios": take_ratios,
                "cleaned": cleaned,
                "winner_match": winner_match,
                "preferred_match": preferred_match,
                "losing_word_count": len(losing_words),
                "losing_word_dropped": len(pred_dropped_set & losing_words),
                "word_recall": round(word_recall, 4),
            }
        )

    # Unique-word retention & hard gate
    hard_gate_pass = len(dropped_outside_rejectable) == 0 and len(lost_take_groups) == 0
    if protected_unique:
        unique_retention = (len(protected_unique) - len(dropped_outside_rejectable)) / len(protected_unique)
    else:
        unique_retention = 1.0 if not lost_take_groups else 0.0

    # Boilerplate (mic check) recall
    boilerplate_dropped = len(pred_dropped_set & boilerplate_set)
    boilerplate_recall = (
        boilerplate_dropped / len(boilerplate_set) if boilerplate_set else None
    )
    boilerplate_pass = (
        True
        if not boilerplate_set
        else (boilerplate_dropped / len(boilerplate_set)) >= BOILERPLATE_DROPPED_THRESHOLD
    )

    # No-retake false positive check
    no_retake_fp = bool(no_op and len(pred_dropped_set) > 0)
    no_retake_fp_words = len(pred_dropped_set) if no_op else 0

    # Overall case pass/fail
    if no_op:
        passed = hard_gate_pass and not no_retake_fp
    else:
        groups_ok = all(g["cleaned"] and g["winner_match"] for g in group_results)
        passed = hard_gate_pass and groups_ok and boilerplate_pass

    notes: list[str] = []
    if dropped_outside_rejectable:
        notes.append(f"dropped_unique={dropped_outside_rejectable}")
    if lost_take_groups:
        notes.append(f"lost_groups={lost_take_groups}")
    if no_retake_fp:
        notes.append(f"no_op_fp_words={sorted(pred_dropped_set)}")
    for g in group_results:
        if not g["cleaned"]:
            notes.append(f"{g['group_id']}:uncleaned")
        elif not g["winner_match"]:
            notes.append(f"{g['group_id']}:winner={g['chosen_take_id']}!=pref({g['preferred_take_id']})")
    if not boilerplate_pass:
        notes.append(f"boilerplate={boilerplate_dropped}/{len(boilerplate_set)}")

    return {
        "id": case["id"],
        "tags": list(case["tags"]),
        "no_op": no_op,
        "word_count": n,
        "predicted_kept_count": len(pred_kept_set),
        "predicted_dropped_count": len(pred_dropped_set),
        "golden_dropped_count": len(golden_dropped),
        "protected_unique_count": len(protected_unique),
        "dropped_outside_rejectable": dropped_outside_rejectable,
        "lost_take_groups": lost_take_groups,
        "unique_word_retention": round(unique_retention, 4),
        "hard_gate_pass": hard_gate_pass,
        "no_retake_false_positive": no_retake_fp,
        "no_retake_fp_words": no_retake_fp_words,
        "boilerplate_total": len(boilerplate_set),
        "boilerplate_dropped": boilerplate_dropped,
        "boilerplate_recall": round(boilerplate_recall, 4) if boilerplate_recall is not None else None,
        "groups": group_results,
        "passed": passed,
        "notes": notes,
    }


def aggregate_metrics(case_results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute corpus-level aggregate metrics from per-case results."""
    total_cases = len(case_results)
    passed_cases = sum(1 for r in case_results if r["passed"])
    hard_gate_failures = sum(1 for r in case_results if not r["hard_gate_pass"])

    total_protected = sum(r["protected_unique_count"] for r in case_results)
    total_dropped_unique = sum(len(r["dropped_outside_rejectable"]) for r in case_results)
    unique_word_retention = (
        (total_protected - total_dropped_unique) / total_protected
        if total_protected > 0
        else 1.0
    )

    no_op_cases = [r for r in case_results if r["no_op"]]
    no_retake_fp_count = sum(1 for r in no_op_cases if r["no_retake_false_positive"])
    no_retake_fp_words = sum(r["no_retake_fp_words"] for r in no_op_cases)

    all_groups = [g for r in case_results for g in r["groups"]]
    exact_groups = [g for g in all_groups if g["match_type"] == "exact"]
    fuzzy_groups = [g for g in all_groups if g["match_type"] == "fuzzy"]

    def _group_recall(groups: Sequence[Mapping[str, Any]]) -> float | None:
        if not groups:
            return None
        return round(sum(1 for g in groups if g["cleaned"]) / len(groups), 4)

    def _word_recall(groups: Sequence[Mapping[str, Any]]) -> float | None:
        total_w = sum(g["losing_word_count"] for g in groups)
        if total_w == 0:
            return None
        dropped_w = sum(g["losing_word_dropped"] for g in groups)
        return round(dropped_w / total_w, 4)

    total_groups = len(all_groups)
    winner_matches = sum(1 for g in all_groups if g["winner_match"])
    preferred_matches = sum(1 for g in all_groups if g["preferred_match"])
    winner_match_rate = round(winner_matches / total_groups, 4) if total_groups else None
    preferred_match_rate = round(preferred_matches / total_groups, 4) if total_groups else None

    bp_total = sum(r["boilerplate_total"] for r in case_results)
    bp_dropped = sum(r["boilerplate_dropped"] for r in case_results)
    bp_recall = round(bp_dropped / bp_total, 4) if bp_total else None

    return {
        "total_cases": total_cases,
        "passed_cases": passed_cases,
        "case_pass_rate": round(passed_cases / total_cases, 4) if total_cases else 0.0,
        "hard_gate_pass": hard_gate_failures == 0,
        "hard_gate_failures": hard_gate_failures,
        "unique_word_retention": round(unique_word_retention, 4),
        "protected_unique_words": total_protected,
        "dropped_unique_words": total_dropped_unique,
        "retake_groups_total": total_groups,
        "retake_groups_cleaned": sum(1 for g in all_groups if g["cleaned"]),
        "retake_cleanup_recall": {
            "overall_group": _group_recall(all_groups),
            "exact_group": _group_recall(exact_groups),
            "fuzzy_group": _group_recall(fuzzy_groups),
            "exact_groups_count": len(exact_groups),
            "exact_groups_cleaned": sum(1 for g in exact_groups if g["cleaned"]),
            "fuzzy_groups_count": len(fuzzy_groups),
            "fuzzy_groups_cleaned": sum(1 for g in fuzzy_groups if g["cleaned"]),
            "overall_word": _word_recall(all_groups),
            "exact_word": _word_recall(exact_groups),
            "fuzzy_word": _word_recall(fuzzy_groups),
            "boilerplate_word": bp_recall,
            "boilerplate_words_total": bp_total,
            "boilerplate_words_dropped": bp_dropped,
        },
        "winner_match_rate": winner_match_rate,
        "winner_matches": winner_matches,
        "preferred_winner_match_rate": preferred_match_rate,
        "preferred_winner_matches": preferred_matches,
        "no_retake_cases": len(no_op_cases),
        "no_retake_false_positives": no_retake_fp_count,
        "no_retake_fp_words": no_retake_fp_words,
    }


def evaluate_corpus(
    cases: Sequence[Mapping[str, Any]],
    planner_fn: Callable[[Mapping[str, Any]], list[int]],
    planner_name: str,
) -> dict[str, Any]:
    """Run a planner over all cases and return per-case + aggregate evaluation report."""
    per_case: list[dict[str, Any]] = []
    for case in cases:
        kept = planner_fn(case)
        per_case.append(evaluate_case(case, kept))
    return {
        "planner": planner_name,
        "summary": aggregate_metrics(per_case),
        "cases": per_case,
    }


# ---------------------------------------------------------------------------
# Formatting & CLI
# ---------------------------------------------------------------------------


def _fmt_pct(val: float | None) -> str:
    return "n/a" if val is None else f"{val * 100:.1f}%"


def format_report_table(report: Mapping[str, Any]) -> str:
    """Format a human-readable per-case table and aggregate metric summary."""
    lines: list[str] = []
    summary = report["summary"]
    lines.append(f"=== Take Selection Evaluation ({report['planner']}) ===")
    lines.append("")

    header = (
        f"{'CASE ID':<46} {'GATE':<5} {'RETAIN':<7} {'CLEAN':<7} "
        f"{'WINNER':<7} {'FP':<3} {'STATUS':<6} NOTES"
    )
    lines.append(header)
    lines.append("-" * len(header) + "--------------------")

    for r in report["cases"]:
        gate = "OK" if r["hard_gate_pass"] else "FAIL"
        ret = _fmt_pct(r["unique_word_retention"])
        groups = r["groups"]
        if groups:
            c_cnt = sum(1 for g in groups if g["cleaned"])
            w_cnt = sum(1 for g in groups if g["winner_match"])
            clean_str = f"{c_cnt}/{len(groups)}"
            win_str = f"{w_cnt}/{len(groups)}"
        elif r["boilerplate_total"] > 0:
            clean_str = f"bp:{r['boilerplate_dropped']}/{r['boilerplate_total']}"
            win_str = "-"
        else:
            clean_str = "no-op"
            win_str = "-"
        fp_str = "YES" if r["no_retake_false_positive"] else ("no" if r["no_op"] else "-")
        status = "PASS" if r["passed"] else "FAIL"
        notes = "; ".join(r["notes"])
        lines.append(
            f"{r['id']:<46} {gate:<5} {ret:<7} {clean_str:<7} "
            f"{win_str:<7} {fp_str:<3} {status:<6} {notes}"
        )

    rc = summary["retake_cleanup_recall"]
    lines.append("")
    lines.append("--- Aggregate Metrics (Plan §8.2) ---")
    lines.append(
        f"Cases passed:               {summary['passed_cases']}/{summary['total_cases']} "
        f"({_fmt_pct(summary['case_pass_rate'])})"
    )
    lines.append(
        f"Unique-word retention:      {_fmt_pct(summary['unique_word_retention'])} "
        f"({summary['protected_unique_words'] - summary['dropped_unique_words']}/"
        f"{summary['protected_unique_words']} protected words; "
        f"hard-gate failures: {summary['hard_gate_failures']})"
    )
    lines.append(
        f"Retake cleanup recall:      overall {_fmt_pct(rc['overall_group'])} "
        f"({summary['retake_groups_cleaned']}/{summary['retake_groups_total']} groups) | "
        f"exact {_fmt_pct(rc['exact_group'])} ({rc['exact_groups_cleaned']}/{rc['exact_groups_count']}) | "
        f"fuzzy {_fmt_pct(rc['fuzzy_group'])} ({rc['fuzzy_groups_cleaned']}/{rc['fuzzy_groups_count']})"
    )
    lines.append(
        f"Retake word-level recall:   overall {_fmt_pct(rc['overall_word'])} | "
        f"exact {_fmt_pct(rc['exact_word'])} | fuzzy {_fmt_pct(rc['fuzzy_word'])} | "
        f"boilerplate {_fmt_pct(rc['boilerplate_word'])} "
        f"({rc['boilerplate_words_dropped']}/{rc['boilerplate_words_total']})"
    )
    lines.append(
        f"Winner match rate:          {_fmt_pct(summary['winner_match_rate'])} acceptable "
        f"({summary['winner_matches']}/{summary['retake_groups_total']}) | "
        f"{_fmt_pct(summary['preferred_winner_match_rate'])} preferred "
        f"({summary['preferred_winner_matches']}/{summary['retake_groups_total']})"
    )
    lines.append(
        f"No-retake false positives:  {summary['no_retake_false_positives']}/{summary['no_retake_cases']} cases "
        f"({summary['no_retake_fp_words']} words)"
    )
    return "\n".join(lines)


def detect_kept(case):
    from backend.pipeline.narrative_cut import detect_single_take_drop_indices, load_whisper_words
    words = load_whisper_words(case["words"])
    if len(words) != len(case["words"]):
        raise ValueError(f"Token count changed in {case['id']}")
    dropped, _ = detect_single_take_drop_indices(words)
    return [i for i in range(len(words)) if i not in dropped]


def main():
    parser = argparse.ArgumentParser(description="Offline single-source narrative cut evaluation")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    _, cases = load_corpus(DEFAULT_FIXTURES_PATH)
    for case in cases:
        errors = validate_case(case)
        if errors:
            parser.error(f"{case['id']}: {errors}")
    report = evaluate_corpus(cases, detect_kept, "narrative_cut")
    print(json.dumps(report, ensure_ascii=False) if args.json else format_report_table(report))


if __name__ == "__main__":
    main()
