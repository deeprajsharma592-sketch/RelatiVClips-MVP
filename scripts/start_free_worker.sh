#!/usr/bin/env bash
# Entrypoint for the homelab LOQ free-tier worker (PIPELINE_ROLE=free).
# Claims only free-pool jobs from Postgres, uses LOQ's residential IP for
# YouTube downloads, and runs Whisper locally on the LOQ GPU.
set -euo pipefail

ROOT="${RELATIV_ROOT:-/home/deeprajsharma/relativ server}"
cd "$ROOT"

export APP_ENV=production
export PYTHONUNBUFFERED=1
export PIPELINE_ROLE=free
# Concurrent native scene/framing passes crashed libc10 on the LOQ.
export PIPELINE_CLIP_PARALLELISM=1
export PIPELINE_PROGRESSIVE_CLIPS=1
export TRANSCRIPTION_PROVIDER=local
export PATH="$ROOT/venv/bin:/home/deeprajsharma/node22/bin:/usr/local/bin:/usr/bin:/bin"
if [[ -d "$ROOT/.runtime/ytdlp-20261212/yt_dlp_ejs" && -d "$ROOT/.runtime/ytdlp-20261212/yt_dlp" ]]; then
  export YTDLP_PATH="${YTDLP_PATH:-$ROOT/scripts/free_worker_ytdlp.sh}"
fi
export LD_LIBRARY_PATH="$ROOT/.runtime/cuda12/nvidia/cublas/lib:$ROOT/.runtime/cuda12/nvidia/cudnn/lib:$ROOT/.runtime/cuda12/nvidia/cuda_nvrtc/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TMPDIR="${TMPDIR:-$ROOT/temp}"
mkdir -p "$TMPDIR" "$ROOT/logs"

if command -v flock >/dev/null 2>&1; then
  exec flock -n "$ROOT/logs/free-worker.lock" "$ROOT/venv/bin/python" -m backend.worker
fi
exec "$ROOT/venv/bin/python" -m backend.worker
