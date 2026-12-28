#!/bin/bash
set -eu
base="$HOME/relativ server"
cuda="$base/.runtime/cuda12/nvidia"
export LD_LIBRARY_PATH="$cuda/cublas/lib:$cuda/cudnn/lib:$cuda/cuda_nvrtc/lib:${LD_LIBRARY_PATH:-}"
export HF_HUB_OFFLINE=1
export OMP_NUM_THREADS=3
exec "$base/venv/bin/python" "$@"
