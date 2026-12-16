#!/bin/sh
# Forced SSH command entrypoint for Azure -> LOQ GPU fallback renders.
set -eu

ROOT="${RELATIV_ROOT:-/home/deeprajsharma/relativ server}"
cd "$ROOT"

export JL_YUNET_CUDA=1
export FFMPEG_ENCODER=nvenc
export PATH="$ROOT/venv/bin:/usr/local/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$ROOT/.runtime/cuda12/nvidia/cublas/lib:$ROOT/.runtime/cuda12/nvidia/cudnn/lib:$ROOT/.runtime/cuda12/nvidia/cuda_nvrtc/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

exec "$ROOT/venv/bin/python" -m backend.services.jarvis_render
