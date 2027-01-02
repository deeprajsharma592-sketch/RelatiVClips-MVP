# Step 8 Local Edit Benchmark & Private Evidence Guide

Offline, Python standard-library helper for collecting repeatable local benchmark evidence on **Qwen semantic vision (`qwen`)**, **rendering (`render`)**, and **take selection (`take_selection`)**, and bundling test results, timestamped preview/export frames, and decision notes privately outside Git.

> **Status note:** This tool and guide implement the local Step 8 measurement helper only. They do **not** run live models, execute external network requests, touch secrets, or replace the 19 fresh authorized recordings (`R01`–`R19`) and human creative review tracked in [PILOT-VALIDATION-PLAN.md](PILOT-VALIDATION-PLAN.md).

## How this complements existing scripts

| Script | Role |
|---|---|
| `scripts/benchmark-unified-edit.py` | End-to-end API harness (upload → plan → export → cost ledger) for authorized recordings. |
| `scripts/check-preview-export-parity.py` | Pixel/structural comparison on 2×N browser-vs-export contact sheets. |
| `scripts/benchmark_edit_evidence.py` | Offline/local statistical comparator (repeat-run median, bootstrap speedup CI, control noise %, min gain gate, GPU wait vs. inference, CPU vs. peak RAM, isolated copies) + private evidence bundler. |

## CLI quickstart

```bash
# 1. Analyze previously recorded offline JSON runs and bundle evidence privately
python3 scripts/benchmark_edit_evidence.py analyze \
  --input /path/to/private/runs.json \
  --frames /path/to/private/frames.json \
  --notes /path/to/private/decision_notes.txt \
  --artifact /path/to/private/pytest.log \
  --out ~/private-edit-evidence/R01-step8

# 2. Execute local argv commands (shell=False) inside fresh isolated copies
python3 scripts/benchmark_edit_evidence.py run \
  --config /path/to/private/bench_config.json \
  --out ~/private-edit-evidence/R01-step8-run

# 3. Verify permissions (0700/0600), checksums, symlink containment & secret hygiene
python3 scripts/benchmark_edit_evidence.py verify \
  --bundle ~/private-edit-evidence/R01-step8
```

Use `--paired` when baseline and candidate run on matched recording IDs of equal length. Use `--min-gain-pct` (default `5.0`), `--noise-multiplier` (default `2.0`), `--bootstrap-iters` (default `2000`), `--confidence` (default `0.95`), and `--seed` (default `42`).

## Measurement methodology

- **Repeat-run median:** Discards optional warmup runs (`warmup`), then reports `n`, `median`, `mean`, `min`, `max`, `p25`, `p75`, `p90` (linear interpolation), `iqr`, `stdev`, and `mad` for successful runs. Empty groups return `null` rather than fabricated zeros.
- **Bootstrap speedup confidence interval:** Deterministic seeded percentile bootstrap on `speedup_ratio = median(baseline) / median(candidate)` (values `> 1.0` mean candidate is faster) alongside `reduction_pct = (median(baseline) - median(candidate)) / median(baseline) * 100`. Resamples independently by default or by index pairs when `--paired` is set. Skips degenerate non-positive resamples, tracks `valid_resamples`, and emits `low_sample_warning` when `min(n_baseline, n_candidate) < 5`.
- **Control noise %:** Uses explicit A/A control arms (`control_a`/`control_b`), a dedicated `control` arm, or repeated `baseline` runs (in that preference order), labeled explicitly via `control_noise.source`. Reports scaled MAD (`1.4826 * MAD / median * 100`), CV %, IQR %, range %, and A/A median drift %. The conservative `noise_pct` is `max(mad_pct, aa_delta_pct)` when A/A runs are present.
- **Minimum gain gate:** Computes `effective_min_gain_pct = max(min_gain_pct, noise_multiplier * noise_pct)` (falls back to `min_gain_pct` when control noise is unavailable). Verdicts:
  - `improved`: CI lower bound `> 1.0`, reduction `>= effective_min_gain_pct`, and optional CPU/RAM guardrails pass.
  - `tradeoff_review`: wall time improved, but `max_peak_ram_increase_pct` or `max_cpu_increase_pct` exceeded.
  - `below_min_gain`: CI excludes `1.0`, but reduction is below `effective_min_gain_pct`.
  - `within_noise`: shift is smaller than control noise or CI crosses `1.0`.
  - `regression`: CI upper bound `< 1.0`.
  - `insufficient_data`: missing or non-positive samples.
- **GPU wait vs. inference time (`qwen`):** Reads `semantic_vision.py`'s `perf_telemetry` schema directly (`lock_wait_ms_total`, `thread_lock_wait_ms_total`, `file_lock_wait_ms_total`, `lock_hold_ms_total`, `inference_ms_total`, `load_ms_total`, `prompt_eval_ms_total`, `eval_ms_total`, `contention_events`, `lock_timeouts`, `inference_timeouts`, `deadline_timeouts`, `retry_count`, `cache_hit`, `degraded`, `degraded_reason`). Reports:
  - `wait_share_pct` and `inference_share_pct` to separate lock contention from inference speed;
  - `http_minus_load_ms = max(0, inference_ms - load_ms)` and `cold_load_count` (`load_ms >= 500 ms` or `model_resident=false`);
  - `unaccounted_wall_ms = max(0, wall_ms - (gpu_wait_ms + inference_ms))` to surface SSH bridge waits or frame-extraction overhead;
  - separate cache-hit counts and a `mixed_cache_hit_warning` so warm-cache hits never masquerade as inference speedups.
- **CPU vs. peak RAM comparisons:** Subprocess runs use `os.wait4` per-child rusage (avoiding the cumulative high-water mark pitfall of `getrusage(RUSAGE_CHILDREN)`), normalizing `ru_maxrss` explicitly (`bytes` on macOS, `KiB * 1024` on Linux). In-process callables via `run_callable_measured` use `RUSAGE_SELF` deltas and `tracemalloc`, honestly labeled `peak_ram_source="tracemalloc"`. Classifies workloads via median CPU utilization (`>= 70%` `cpu_bound`, `<= 35%` `wait_or_io_bound`, else `mixed`) and labels wall-vs-RAM trade-offs (`faster_less_ram`, `faster_same_ram`, `faster_more_ram`, etc.).
- **Isolated copies:** `run` copies every input into a fresh `0o700` workspace (`copies/`, `store/`, `tx_v2_cache/`, `vlm_cache/`, per-run `gpu.lock`, `telemetry.json`), rejects symlinks escaping `base_dir`, records SHA-256 and mtime before execution, and verifies originals stayed unchanged after each run. Supports placeholders `{isolated_root}`, `{copies_dir}`, `{first_copy}`, `{copies}`, and `{telemetry_file}` in argv lists (`shell=False`).

## Private evidence bundle layout

Directories are created with mode `0o700` and files with mode `0o600`:

```text
<private-bundle-dir>/
  manifest.json        # private=true, do_not_commit=true, verdicts, frame pairs, file SHA-256s
  report.json          # full structured stats, raw runs, isolation checks, environment summary
  summary.md           # tables for stages, GPU wait vs. inference, CPU vs. peak RAM, frames
  decision_notes.md    # automated verdicts + operator notes + blank human creative rubric
  checksums.sha256     # SHA-256 manifest verified by `verify`
  frames/              # {recording_id}_{role}_{t_ms:07d}ms_{label}.{ext} (preview & export)
  artifacts/           # copied test logs/reports (max 50 MiB each)
```

Privacy & hygiene rules enforced automatically:

- Refuses writing into an unignored git worktree path unless `--allow-repo-path` is passed (gitignored paths and directories outside Git are allowed).
- Refuses staging or bundling secret filenames (`.env*`, `cookies.txt*`, `.residential_token`, `*.playwright-auth.json`, `*.pem`, `*.key`, etc.).
- Refuses decision notes or report JSON containing secret-like patterns (private keys, bearer tokens, `sk-` keys, GitHub/AWS/Google tokens, JWTs, or secret assignments) without echoing the matched secret.
- Never captures `os.environ` values in the bundle.
- `frames.json` accepts pre-extracted image `path` entries or `video_path` entries. When `ffmpeg` is not installed locally, `video_path` requests are honestly recorded under `frames.skipped` with `status: "ffmpeg_unavailable"`.
- `verify` fails on loose permissions, symlinks, forbidden filenames, unlisted/missing files, path traversal, or checksum mismatches.

## Offline unit tests

```bash
pytest backend/tests/test_edit_evidence.py -q
```

All tests are offline and use no live models, network calls, FFmpeg binaries, or secrets.
