#!/bin/sh
set -eu
cd /srv/relativ/app
export JL_YUNET_CUDA=1 FFMPEG_ENCODER=nvenc
exec /srv/relativ/venv/bin/python -m backend.services.jarvis_render
