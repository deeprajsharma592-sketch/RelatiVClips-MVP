# Homelab Pipeline Audit — relativserver

**Date:** 2026-12-12 15:10 UTC · **Host:** relativserver (Ubuntu 24.04, kernel 6.8.0-151, up 14d 20h)
**Method:** read-only SSH probes, local imports, 1s-silence Whisper run, yt-dlp metadata extraction, ffmpeg/ASS probe.
No service changes, no reboots, no paid LLM/RunPod calls. No job was started by this audit. A concurrent operator
ran job `e05cacfc…` during the audit; its evidence is used below.

**Verdict: PASS (degraded).** The box can execute a production clip job end-to-end — job `e05cacfc-bccb-4a1f-a22e-4404c45eb2e1`
completed in 121s, rendered a 51.7s clip, uploaded it to R2 and verified it (LLM cost $0.0007). But the premium HyperFrames
editing path is disabled, one live P0 (`NameError: center`) was hit and hot-patched mid-audit, and deploy/secret state needs cleanup.
**Counts: P0 = 1 (incident, hotfix loaded, uncommitted) · P1 = 5 · P2 = 7**

## Pass/fail table

| Area | Check | Result | Evidence |
|---|---|---|---|
| Python | venv 3.12.3; fastapi/uvicorn/torch/faster-whisper | PASS | 0.110.0 / 0.28.0 / 2.15.0+cu132 / 1.2.1 |
| GPU | CUDA available, real matmul, GPU Whisper | PASS | RTX 5050 Laptop 8.1GB; turbo float16 load 2.4s, 1s clip 0.6s |
| GPU | `.runtime/cuda12` libs (cublas/cudnn/nvrtc) | PASS | 17 `.so` files; Whisper requires unit's `LD_LIBRARY_PATH` |
| GPU | `nvidia-smi` / NVML | FAIL | NVML 595.112 vs kernel module 595.99.02 ("Driver/library version mismatch") |
| Media | ffmpeg/ffprobe 6.1.1; libx264, libx265, aac, libass | PASS | encoders and ass/subtitles/drawtext filters present |
| Media | yt-dlp 2026.10.26 + cookies | PASS | metadata + 1080p formats fetched; 18 cookies, 0 expired, `__Secure-3PSID`, 600 |
| Media | yt-dlp JS runtime | DEGRADED | `--js-runtimes node` warns "No supported JS runtime" (Node 18 < 22) |
| Media | bgutil PO-token :4416 | PASS | HTTP 200, v2.0.2, up since boot |
| Media | HyperFrames 0.9.104 | FAIL | CLI refuses: "requires Node.js >= 22 (current 18.19.1)" |
| Media | Chromium headless / fonts | PASS | Chrome-for-Testing 158 runs; brand TTFs render via ffmpeg ASS/drawtext |
| Media | Playwright (Python) | N/A | only screenshot scripts use it; not pipeline |
| Storage | R2 config + live upload | PASS | bucket `relativclips`; job's clip URL on `r2.cloudflarestorage.com` |
| Storage | temp/outputs/cache writable, 328G free | PASS | 27% used; probes OK |
| Storage | retention | PARTIAL | 6h scheduler, 7d outputs; temp cleanup only top-level files (34G temp, 20G nested) |
| DB | Supabase reachable / schema / rows | PASS | "tables initialized"; 157 tasks, 84 clips, 19 users |
| DB | query latency | DEGRADED | connect ~1.0s; 183–384ms per `SELECT 1` |
| Queue | durable job resume | FAIL | in-memory queue; restart → "Interrupted by server restart" |
| Service | systemd enabled + unit syntax | PASS | backend/frontend/cloudflared enabled, active; `systemd-analyze verify` clean |
| Edge | public API / frontend / tunnel | PASS | api 200, www 200, loq 403 (Cloudflare Access) |
| Logs | backend.log freshness | DEGRADED | file stale since 14:58; journald is now the source of truth |
| Config | production env | PASS | values below |
| Code | moment padding | PASS now | hotfix `center = …` loaded 15:06; unit probe returns 3 moments |
| Deploy | server vs local HEAD | DEGRADED | server `28618b8`, local `33adc65` (12 commits behind), uncommitted edits |
| Secrets | backup env perms | FAIL | `.env.bak-20261208-160927` is 664, untracked and not gitignored |

## P0 — live incident (hotfix loaded, must be committed)

**`NameError: name 'center' is not defined`** at `backend/pipeline/moment_detector.py:460` (`_pad_with_temporal_candidates`).
It killed job `e9b8d6e4…` at 15:05:20 after captions were fetched; it triggers whenever caption moments < 3 (common for
monotonous pacing). An operator added `center = (i + 0.5) * seg_dur` at 15:05:54 and restarted at 15:06:02. Verified by a direct
function call and by job `e05cacfc…`, which passed detection and completed. The fix is **uncommitted in local and server trees** —
commit it before any `git pull/reset`.

## P1 — blockers / high risk

1. **Node 18.19.1 vs required Node 22.** HyperFrames preflight fails on every clip and the renderer silently degrades to
   `framed_passthrough`/`framed_ass`. yt-dlp's JS runtime is also unsupported (min 22.0.0), so YouTube extraction is on its
   deprecation path. One Node 22 install fixes both; `/usr/local/bin` is first in the unit PATH.
2. **No durable job resume.** `backend/pipeline/render_queue.py` is an in-memory FIFO with a semaphore of 1. Pre-audit job
   `95ec763e…` failed at 85% with "Interrupted by server restart"; every planned restart loses in-flight and queued work.
3. **Driver/NVML mismatch.** Loaded module 595.99.02 vs userspace 595.112.07; `nvidia-smi` exits with a driver/library mismatch.
   Compute still works (torch/ctranslate2), so this is monitoring blindness, not a compute blocker. **A reboot fixes it**: the
   on-disk module is 595.112.07 for both kernels and `/var/run/reboot-required` is set (kernel 6.8.0-155 also installed).
4. **Deploy drift.** Server HEAD is 12 commits behind local main, with uncommitted edits in `moment_detector.py`,
   `production_director.py`, `staged_selection.py`, `renderer.py` and LLM files. A clean pull would overwrite the center fix.
5. **Secret hygiene.** `.env.bak-20261208-160927` (664) contains credentials and is not gitignored; `.env` itself is correctly 600.

## P2 — degraded, non-fatal

- **Temp retention gap:** `cleanup_temp_files()` only globs `TEMP_DIR/*` files, so nested dirs are never pruned
  (`temp/model_audit` alone is 20G, temp 34G, cache 28G). Disk is not at risk yet (328G free).
- **`audio_energy` timeouts:** 33 "Timeout after 8.0s" entries. The wrapper logs a timeout but its `ThreadPoolExecutor`
  context still waits for the worker; the signal is dropped and alignment degrades. Whisper sync now works, so this is quality/latency only.
- **YouTube 429s:** 19 historical subtitle `HTTP Error 429` entries. Caption fallbacks (InnerTube/ytagent) and audio download
  succeeded; cookies are fresh. Still a rate-limit risk on bursts.
- **Stale `logs/backend.log`:** systemd logs only to journald; the file stopped at 14:58 and no logrotate rule exists.
- **Supabase latency:** ~200–400ms per query; acceptable for one job, adds drag under load.
- **R2 cap:** `R2_MAX_BYTES=9,200,000,000`; public URL unset → presigned GETs (work, but expire). 160MB clips could hit the cap in ~57 clips.
- **`pip check`:** `opentelemetry-exporter-otlp-common` wants `opentelemetry-sdk~=1.45.2`, installed 1.27.0; no pipeline import observed.

## Config observed (non-secret)

`APP_ENV=production` · `PIPELINE_VERSION` default 2 · `MAX_CONCURRENT_TASKS=1` · `FFMPEG_ENCODER=libx264` ·
`TRANSCRIPTION_PROVIDER=auto` (RunPod unset → local faster-whisper "turbo") · `HYPERFRAMES_ENABLED=1` (effectively disabled by Node) ·
`PUBLIC_BACKEND_URL=https://api.relativclips.com` · `CORS_ORIGINS` unset → code defaults include `www.relativclips.com`.

## Exact follow-up commands (operator; not run by this audit)

```bash
# 1) Node 22 → re-enables HyperFrames and yt-dlp JS runtime
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt-get install -y nodejs
node --version                                   # expect v22.x
cd "/home/deeprajsharma/relativ server"
PATH="/usr/local/bin:$PATH" npx -y hyperframes@0.9.104 --version
sudo systemctl restart relativ-backend
journalctl -u relativ-backend -f | grep -i hyperframes   # expect no "requires Node.js >= 22"

# 2) Persist the live hotfix
cd "/home/deeprajsharma/relativ server"
git diff backend/pipeline/moment_detector.py
git add backend/pipeline/moment_detector.py
git commit -m "fix(moment_detector): define center in temporal padding"
git push origin main

# 3) Driver/NVML (after the current job finishes; expect ~1 min downtime)
sudo systemctl is-enabled relativ-backend relativ-frontend cloudflared
sudo reboot
nvidia-smi                                       # post-boot
cd "/home/deeprajsharma/relativ server" && ./venv/bin/python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"

# 4) Secret hygiene
chmod 600 "/home/deeprajsharma/relativ server/.env.bak-20261208-160927"   # or shred -u it
printf '\n.env.bak*\n' >> "/home/deeprajsharma/relativ server/.gitignore"

# 5) Reclaim stale media
du -sh "/home/deeprajsharma/relativ server/temp/model_audit"
find "/home/deeprajsharma/relativ server/temp/model_audit" -type f -mtime +2 -delete

# 6) Verify a real job after Node 22: render_path must not be framed_passthrough/framed_ass
curl -s https://api.relativclips.com/health
# then inspect /api/v1/status/<task_id> for render_path and fallback_reason
```

**Bottom line:** today's box renders clips reliably (ffmpeg + libass + GPU Whisper + R2). It is not yet running the intended
HyperFrames edit pipeline, every restart kills in-flight jobs, and the P0 fix exists only as an uncommitted working-tree change.
