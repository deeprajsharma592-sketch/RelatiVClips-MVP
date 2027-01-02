"""Offline unit tests for Step 8 local edit benchmark & private evidence bundler.

Uses no live models, network access, FFmpeg binaries, or secrets.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).parents[2] / "scripts" / "benchmark_edit_evidence.py"


def _load_module() -> Any:
    name = "benchmark_edit_evidence_mod"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ev = _load_module()


def _qwen_run(
    run_id: str,
    *,
    wall_ms: float,
    wait_ms: float,
    inf_ms: float,
    load_ms: float = 5.0,
    cpu_ms: float = 120.0,
    ram_mib: float = 150.0,
    cache_hit: bool = False,
    contention_events: int = 0,
    lock_timeouts: int = 0,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "ok": True,
        "wall_ms": wall_ms,
        "cpu_total_ms": cpu_ms,
        "peak_rss_mib": ram_mib,
        "perf_telemetry": {
            "cache_hit": cache_hit,
            "lock_wait_ms_total": wait_ms,
            "thread_lock_wait_ms_total": round(wait_ms * 0.2, 1),
            "file_lock_wait_ms_total": round(wait_ms * 0.8, 1),
            "lock_hold_ms_total": inf_ms,
            "inference_ms_total": inf_ms,
            "load_ms_total": load_ms,
            "prompt_eval_ms_total": round(inf_ms * 0.3, 1),
            "eval_ms_total": round(inf_ms * 0.7, 1),
            "contention_events": contention_events,
            "lock_timeouts": lock_timeouts,
            "inference_timeouts": 0,
            "deadline_timeouts": 0,
            "retry_count": 0,
            "degraded": False,
            "degraded_reason": "",
        },
    }


def test_repeat_run_summary_handles_odd_even_single_and_empty():
    empty = ev.summarize_series([])
    assert empty["n"] == 0 and empty["median"] is None and empty["p90"] is None

    one = ev.summarize_series([42.5])
    assert one["n"] == 1 and one["median"] == 42.5 and one["stdev"] is None and one["mad"] is None

    odd = ev.summarize_series([30.0, 10.0, 20.0, 50.0, 40.0])
    assert odd["median"] == 30.0 and odd["p90"] == 46.0 and odd["iqr"] == 20.0

    even = ev.summarize_series([10.0, 20.0, 30.0, 40.0, None])
    assert even["n"] == 4 and even["median"] == 25.0 and even["mean"] == 25.0


def test_bootstrap_speedup_ci_deterministic_paired_and_edge_cases():
    base = [100.0, 102.0, 99.0, 101.0, 103.0]
    cand = [80.0, 81.0, 79.0, 80.5, 82.0]

    r1 = ev.bootstrap_speedup_ci(base, cand, iterations=500, seed=7)
    r2 = ev.bootstrap_speedup_ci(base, cand, iterations=500, seed=7)
    r3 = ev.bootstrap_speedup_ci(base, cand, iterations=500, seed=99)
    assert r1 == r2
    assert r1["ci_direction"] == "faster"
    assert r1["speedup_ratio"] > 1.2
    assert r1["speedup_ci_low"] > 1.0
    assert r1["low_sample_warning"] is False
    # Different seed can shift interval endpoints slightly without altering observed ratio.
    assert r1["speedup_ratio"] == r3["speedup_ratio"]

    paired = ev.bootstrap_speedup_ci(base, cand, iterations=400, seed=7, paired=True)
    assert paired["paired"] is True and paired["ci_direction"] == "faster"

    with pytest.raises(ValueError, match="equal sample counts"):
        ev.bootstrap_speedup_ci(base, cand[:3], paired=True)

    zero_case = ev.bootstrap_speedup_ci([10.0, 12.0], [0.0, 0.0], iterations=100)
    assert zero_case["status"] == "non_positive_median"
    assert zero_case["ci_direction"] == "inconclusive"

    tiny = ev.bootstrap_speedup_ci([10.0, 11.0], [9.0, 9.5], iterations=100)
    assert tiny["low_sample_warning"] is True


def test_control_noise_and_minimum_gain_verdicts():
    # Conservative max between repeat noise and explicit A/A drift.
    aa = ev.compute_control_noise(
        [100.0, 101.0, 100.5],
        control_a=[100.0, 100.2, 99.8],
        control_b=[106.0, 105.8, 106.2],
    )
    assert aa["source"] == "aa_control"
    assert aa["aa_delta_pct"] == pytest.approx(6.0, abs=0.05)
    assert aa["noise_pct"] >= 6.0

    # Improved: clears min_gain (5%) and 2x low noise floor, CI excludes 1.0.
    improved = ev.evaluate_comparison(
        [100.0, 101.0, 99.5, 100.5, 100.2],
        [80.0, 81.0, 79.5, 80.5, 80.2],
        min_gain_pct=5.0,
        noise_multiplier=2.0,
        bootstrap_iters=400,
        seed=1,
    )
    assert improved["verdict"] == "improved"
    assert improved["meets_ci_lower_bound_min_gain"] is True

    # Below min gain: consistent ~2% speedup excludes 1.0, yet below 5% min gain.
    small = ev.evaluate_comparison(
        [100.0, 100.1, 99.9, 100.0, 100.05],
        [98.0, 98.1, 97.9, 98.0, 98.05],
        min_gain_pct=5.0,
        noise_multiplier=2.0,
        bootstrap_iters=400,
        seed=2,
    )
    assert small["verdict"] == "below_min_gain"

    # Within noise: noisy baseline masks a 6% median shift.
    noisy = ev.evaluate_comparison(
        [80.0, 100.0, 120.0, 95.0, 115.0],
        [94.0, 95.0, 93.0, 96.0, 94.5],
        control_a=[100.0, 100.0, 100.0],
        control_b=[110.0, 110.0, 110.0],
        min_gain_pct=5.0,
        noise_multiplier=2.0,
        bootstrap_iters=400,
        seed=3,
    )
    assert noisy["verdict"] == "within_noise"

    # Regression: candidate clearly slower.
    reg = ev.evaluate_comparison(
        [100.0, 101.0, 99.0, 100.5, 99.5],
        [120.0, 121.0, 119.0, 120.5, 119.5],
        bootstrap_iters=400,
        seed=4,
    )
    assert reg["verdict"] == "regression"

    # Missing data stays insufficient_data (never fabricated 0%).
    missing = ev.evaluate_comparison([], [10.0, 11.0])
    assert missing["verdict"] == "insufficient_data"
    assert missing["control_noise"]["noise_pct"] is None


def test_qwen_gpu_wait_vs_inference_cold_load_and_cache_warning():
    payload = {
        "benchmark_id": "step8-qwen-check",
        "recording_id": "R01",
        "stages": {
            "qwen": {
                "options": {"min_gain_pct": 5.0},
                "baseline": [
                    _qwen_run("b1", wall_ms=7200, wait_ms=4200, inf_ms=2600, load_ms=600, contention_events=1),
                    _qwen_run("b2", wall_ms=7100, wait_ms=4100, inf_ms=2600, load_ms=4, contention_events=1),
                    _qwen_run("b3", wall_ms=7300, wait_ms=4300, inf_ms=2600, load_ms=3, contention_events=1),
                    _qwen_run("b4", wall_ms=7150, wait_ms=4150, inf_ms=2600, load_ms=4, contention_events=1),
                    _qwen_run("b5", wall_ms=7250, wait_ms=4250, inf_ms=2600, load_ms=5, contention_events=1),
                ],
                "candidate": [
                    _qwen_run("c1", wall_ms=3100, wait_ms=100, inf_ms=2600, load_ms=4),
                    _qwen_run("c2", wall_ms=3120, wait_ms=120, inf_ms=2600, load_ms=4),
                    _qwen_run("c3", wall_ms=3080, wait_ms=90, inf_ms=2600, load_ms=4),
                    _qwen_run("c4", wall_ms=3110, wait_ms=110, inf_ms=2600, load_ms=4),
                    _qwen_run("c5", wall_ms=3090, wait_ms=95, inf_ms=2600, load_ms=4),
                ],
            }
        },
    }
    report = ev.analyze_benchmark(payload, bootstrap_iters=400, seed=11)
    q = report["stages"]["qwen"]
    gpu = q["gpu_wait_vs_inference"]
    assert q["verdict"] == "improved"
    assert gpu["dominant_driver"] == "gpu_lock_wait_driven"
    assert gpu["baseline"]["cold_load_count"] == 1
    assert gpu["baseline"]["contention_events_total"] == 5
    # Unaccounted wall captures extraction / SSH overhead beyond lock_wait + inference.
    assert gpu["baseline"]["unaccounted_wall_ms"]["median"] == pytest.approx(400.0, abs=1.0)
    assert gpu["baseline"]["http_minus_load_ms"]["median"] == pytest.approx(2596.0, abs=1.0)
    # Inference itself did not speed up; wait time did.
    assert gpu["inference_bootstrap"]["speedup_ratio"] == pytest.approx(1.0, abs=0.01)
    assert gpu["gpu_wait_bootstrap"]["speedup_ratio"] > 30.0
    assert gpu["mixed_cache_hit_warning"] is False

    # Mixing cache hits with uncached runs triggers explicit warning.
    mixed = {
        "stages": {
            "qwen": {
                "baseline": [
                    _qwen_run("b1", wall_ms=2600, wait_ms=0, inf_ms=2500),
                    _qwen_run("b2", wall_ms=2600, wait_ms=0, inf_ms=2500),
                ],
                "candidate": [
                    _qwen_run("c1", wall_ms=2, wait_ms=0, inf_ms=0, load_ms=0, cache_hit=True),
                    _qwen_run("c2", wall_ms=2600, wait_ms=0, inf_ms=2500, load_ms=4, cache_hit=False),
                ],
            }
        }
    }
    mixed_report = ev.analyze_benchmark(mixed, bootstrap_iters=200)
    assert mixed_report["stages"]["qwen"]["gpu_wait_vs_inference"]["mixed_cache_hit_warning"] is True
    assert any("mixed_cache_hit_warning" in w for w in mixed_report["stages"]["qwen"]["warnings"])


def test_cpu_vs_peak_ram_guardrails_and_rusage_units():
    assert ev.rusage_maxrss_to_bytes(2048, sys_platform="darwin") == 2048
    assert ev.rusage_maxrss_to_bytes(2048, sys_platform="linux") == 2048 * 1024

    payload = {
        "stages": {
            "render": {
                "options": {
                    "min_gain_pct": 5.0,
                    "max_peak_ram_increase_pct": 20.0,
                    "max_cpu_increase_pct": 25.0,
                },
                "baseline": [
                    {"wall_ms": 1000, "cpu_total_ms": 850, "peak_rss_mib": 200},
                    {"wall_ms": 1010, "cpu_total_ms": 860, "peak_rss_mib": 202},
                    {"wall_ms": 990, "cpu_total_ms": 840, "peak_rss_mib": 198},
                    {"wall_ms": 1005, "cpu_total_ms": 855, "peak_rss_mib": 201},
                    {"wall_ms": 995, "cpu_total_ms": 845, "peak_rss_mib": 199},
                ],
                "candidate": [
                    {"wall_ms": 700, "cpu_total_ms": 620, "peak_rss_mib": 320},
                    {"wall_ms": 705, "cpu_total_ms": 625, "peak_rss_mib": 325},
                    {"wall_ms": 695, "cpu_total_ms": 615, "peak_rss_mib": 318},
                    {"wall_ms": 702, "cpu_total_ms": 622, "peak_rss_mib": 322},
                    {"wall_ms": 698, "cpu_total_ms": 618, "peak_rss_mib": 319},
                ],
            },
            "take_selection": {
                "baseline": [
                    {"wall_ms": 500, "cpu_total_ms": 100, "peak_rss_mib": 80},
                    {"wall_ms": 505, "cpu_total_ms": 102, "peak_rss_mib": 81},
                    {"wall_ms": 495, "cpu_total_ms": 98, "peak_rss_mib": 79},
                    {"wall_ms": 502, "cpu_total_ms": 101, "peak_rss_mib": 80},
                    {"wall_ms": 498, "cpu_total_ms": 99, "peak_rss_mib": 80},
                ],
                "candidate": [
                    {"wall_ms": 400, "cpu_total_ms": 90, "peak_rss_mib": 65},
                    {"wall_ms": 405, "cpu_total_ms": 91, "peak_rss_mib": 64},
                    {"wall_ms": 395, "cpu_total_ms": 89, "peak_rss_mib": 66},
                    {"wall_ms": 402, "cpu_total_ms": 90, "peak_rss_mib": 65},
                    {"wall_ms": 398, "cpu_total_ms": 88, "peak_rss_mib": 65},
                ],
            },
        }
    }
    rep = ev.analyze_benchmark(payload, bootstrap_iters=400, seed=5)
    render = rep["stages"]["render"]
    assert render["verdict"] == "tradeoff_review"
    assert render["gpu_wait_vs_inference"] is None
    assert render["cpu_vs_peak_ram"]["tradeoff"] == "faster_more_ram"
    assert render["cpu_vs_peak_ram"]["cpu_utilization_pct"]["baseline_profile"] == "cpu_bound"
    assert any("ram_guardrail_exceeded" in g for g in render["cpu_vs_peak_ram"]["guardrail_failures"])

    take = rep["stages"]["take_selection"]
    assert take["verdict"] == "improved"
    assert take["cpu_vs_peak_ram"]["tradeoff"] == "faster_less_ram"
    assert take["cpu_vs_peak_ram"]["cpu_utilization_pct"]["baseline_profile"] == "wait_or_io_bound"


def test_isolated_copies_preserve_originals_and_measure_subprocess_and_callable(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    src_file = src_dir / "sample.json"
    src_file.write_text('{"frames": 3}', encoding="utf-8")
    before_hash = ev.sha256_file(src_file)
    before_mtime = src_file.stat().st_mtime_ns

    # Reject symlink escaping base_dir.
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = src_dir / "escape.txt"
    link.symlink_to(outside)
    with pytest.raises(ValueError, match="Symlink escapes"):
        ev.stage_isolated_copy([link], tmp_path / "work", base_dir=src_dir)

    # Subprocess mutates and deletes its isolated copy, emits GPU telemetry JSON.
    worker_code = (
        "import json, os, pathlib, time; "
        "p = pathlib.Path(os.environ['EDIT_EVIDENCE_COPIES_DIR']) / 'sample.json'; "
        "assert p.is_file(); "
        "p.write_text('MUTATED', encoding='utf-8'); "
        "p.unlink(); "
        "buf = bytearray(2 * 1024 * 1024); "
        "x = sum(range(20000)); "
        "pathlib.Path(os.environ['EDIT_EVIDENCE_TELEMETRY_FILE']).write_text("
        "json.dumps({'perf_telemetry': {'lock_wait_ms_total': 12.0, 'inference_ms_total': 34.0, 'load_ms_total': 1.0, 'cache_hit': False}})); "
        "assert x >= 0 and len(buf) > 0"
    )
    config = {
        "benchmark_id": "offline-isolated-exec",
        "recording_id": "R01",
        "repeats": 2,
        "warmup": 1,
        "stages": {
            "qwen": {
                "inputs": [str(src_file)],
                "base_dir": str(src_dir),
                "baseline_cmd": [sys.executable, "-c", worker_code],
                "candidate_cmd": [sys.executable, "-c", worker_code],
            },
            "render": {
                "inputs": [str(src_file)],
                "base_dir": str(src_dir),
                "baseline_cmd": [sys.executable, "-c", "print('render_b')"],
                "candidate_cmd": [sys.executable, "-c", "print('render_c')"],
            },
            "take_selection": {
                "inputs": [str(src_file)],
                "base_dir": str(src_dir),
                "baseline_cmd": [sys.executable, "-c", "print('take_b')"],
                "candidate_cmd": [sys.executable, "-c", "print('take_c')"],
            },
        },
    }
    report = ev.run_benchmark_config(config, work_root=tmp_path / "work_run", bootstrap_iters=100)
    assert set(report["stage_order"]) == {"qwen", "render", "take_selection"}
    assert report["stages"]["qwen"]["isolation"]["originals_unchanged"] is True
    assert report["stages"]["qwen"]["warmup_discarded"] == {"baseline": 1, "candidate": 1}
    assert report["stages"]["qwen"]["raw_runs"]["baseline"][0]["peak_ram_source"] == "rusage_wait4"
    assert report["stages"]["qwen"]["raw_runs"]["baseline"][0]["gpu"]["gpu_wait_ms"] == 12.0
    assert report["stages"]["qwen"]["raw_runs"]["baseline"][0]["gpu"]["inference_ms"] == 34.0
    assert ev.sha256_file(src_file) == before_hash
    assert src_file.stat().st_mtime_ns == before_mtime

    # Callable helper honestly labels tracemalloc rather than OS RSS.
    call_rec = ev.run_callable_measured(lambda: [0] * 10000 or time.sleep(0.002), run_id="c1")
    assert call_rec["ok"] is True
    assert call_rec["peak_ram_source"] == "tracemalloc"
    assert call_rec["peak_rss_bytes"] > 0

    with pytest.raises(ValueError, match="list/tuple"):
        ev.run_command_measured("echo nope")  # type: ignore[arg-type]


def test_private_bundle_frames_secrets_ffmpeg_and_verification(tmp_path, monkeypatch):
    # Create tiny valid dummy PNG bytes (no PIL/ffmpeg needed).
    frames_src = tmp_path / "frames_in"
    frames_src.mkdir()
    prev = frames_src / "p.png"
    exp = frames_src / "e.png"
    prev.write_bytes(b"\x89PNG\r\n\x1a\nPREVIEW")
    exp.write_bytes(b"\x89PNG\r\n\x1a\nEXPORT")
    artifact = frames_src / "pytest_output.txt"
    artifact.write_text("1 passed\n", encoding="utf-8")

    # Missing ffmpeg returns honest status instead of faking frames.
    monkeypatch.setattr(ev.shutil, "which", lambda _cmd: None)
    report = ev.analyze_benchmark(
        {
            "benchmark_id": "bundle-test",
            "recording_id": "R01",
            "stages": {
                "render": {
                    "baseline": [{"wall_ms": 100, "cpu_total_ms": 80, "peak_rss_mib": 120}],
                    "candidate": [{"wall_ms": 80, "cpu_total_ms": 70, "peak_rss_mib": 115}],
                }
            },
        },
        bootstrap_iters=200,
    )

    bundle_dir = tmp_path / "private_bundle"
    info = ev.write_private_bundle(
        report,
        bundle_dir,
        frame_specs=[
            {"role": "preview", "timestamp_sec": 2.7, "path": str(prev), "label": "hook", "pair_id": "t27"},
            {"role": "export", "timestamp_sec": 2.705, "path": str(exp), "label": "hook", "pair_id": "t27"},
            {"role": "export", "timestamp_sec": 5.0, "video_path": str(prev), "label": "missing_ff"},
        ],
        artifact_paths=[artifact],
        decision_notes="Keep candidate pending 19-recording benchmark.",
    )
    assert info["frame_count"] == 2
    assert info["pair_count"] == 1
    assert info["artifact_count"] == 1

    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["private"] is True and manifest["do_not_commit"] is True
    assert manifest["frames"]["pairs"][0]["timestamp_delta_ms"] == 5
    assert manifest["frames"]["skipped"][0]["status"] == "ffmpeg_unavailable"
    assert [f["file"] for f in manifest["frames"]["frames"]] == [
        "frames/R01_preview_0002700ms_hook.png",
        "frames/R01_export_0002705ms_hook.png",
    ]
    notes_md = (bundle_dir / "decision_notes.md").read_text(encoding="utf-8")
    assert "Story clarity (1–5): _blank_" in notes_md
    assert "Keep candidate pending" in notes_md

    if os.name == "posix":
        assert (bundle_dir.stat().st_mode & 0o777) == 0o700
        assert ((bundle_dir / "manifest.json").stat().st_mode & 0o777) == 0o600

    assert ev.verify_bundle(bundle_dir)["ok"] is True

    # Secret filenames & secret-like content are refused.
    secret_file = frames_src / ".env.local"
    secret_file.write_text("DUMMY=1", encoding="utf-8")
    with pytest.raises(ValueError, match="forbidden secret file"):
        ev.write_private_bundle(report, tmp_path / "bad_file_bundle", artifact_paths=[secret_file])
    with pytest.raises(ValueError, match="secret-like pattern"):
        ev.write_private_bundle(
            report,
            tmp_path / "bad_note_bundle",
            decision_notes="Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456",
        )

    # Unignored git repo path is refused by default.
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="unignored git worktree"):
        ev.write_private_bundle(report, fake_repo / "private_out")

    # Loose permissions and tampering fail verification.
    os.chmod(bundle_dir / "summary.md", 0o644)
    loose = ev.verify_bundle(bundle_dir)
    assert loose["ok"] is False
    assert "loose_file_permissions:0o644:summary.md" in loose["issues"]
    os.chmod(bundle_dir / "summary.md", 0o600)

    (bundle_dir / "summary.md").write_text("tampered\n", encoding="utf-8")
    tampered = ev.verify_bundle(bundle_dir)
    assert tampered["ok"] is False
    assert "checksum_mismatch:summary.md" in tampered["issues"]


def test_cli_analyze_and_verify_offline(tmp_path, capsys):
    in_file = tmp_path / "runs.json"
    in_file.write_text(
        json.dumps(
            {
                "benchmark_id": "cli-test",
                "recording_id": "R02",
                "stages": {
                    "qwen": {
                        "baseline": [_qwen_run(f"b{i}", wall_ms=1000, wait_ms=200, inf_ms=750) for i in range(5)],
                        "candidate": [_qwen_run(f"c{i}", wall_ms=750, wait_ms=50, inf_ms=650) for i in range(5)],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "cli_bundle"
    rc = ev.main(
        [
            "analyze",
            "--input", str(in_file),
            "--out", str(out_dir),
            "--bootstrap-iters", "200",
            "--seed", "42",
        ]
    )
    assert rc == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["stage_verdicts"]["qwen"] == "improved"

    rc_v = ev.main(["verify", "--bundle", str(out_dir)])
    assert rc_v == 0
    ver = json.loads(capsys.readouterr().out)
    assert ver["ok"] is True
