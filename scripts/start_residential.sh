#!/usr/bin/env bash
# Entrypoint for an authenticated residential YouTube downloader instance.
# The shared secret lives in .residential_token (mode 600) and is never echoed.
set -euo pipefail

ROOT="${RELATIV_ROOT:-/home/deeprajsharma/relativ server}"
cd "$ROOT"

TOKEN_FILE="${RESIDENTIAL_TOKEN_FILE:-$ROOT/.residential_token}"
if [[ ! -s "$TOKEN_FILE" ]]; then
  echo "FATAL: $TOKEN_FILE is missing or empty" >&2
  exit 1
fi
export RESIDENTIAL_DOWNLOAD_TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"

# Prefer the installed FFmpeg build for local range extraction.
if [[ -z "${FFMPEG_CMD:-}" && -x "$HOME/ffmpeg-bounded/bin/ffmpeg" ]]; then
  export FFMPEG_CMD="$HOME/ffmpeg-bounded/bin/ffmpeg"
  export FFPROBE_PATH="$HOME/ffmpeg-bounded/bin/ffprobe"
fi
if [[ -s "$ROOT/cookies.txt" ]]; then
  export COOKIES_PATH="$ROOT/cookies.txt"
else
  export COOKIES_PATH=""
fi
export HOST="${HOST:-127.0.0.1}"
export PORT="${PORT:-8765}"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export PATH="$ROOT/venv/bin:/home/deeprajsharma/node22/bin:/usr/local/bin:/usr/bin:/bin"
# 4K sources exceed the bridge wait; 1080p is enough for 9:16 crops.
export YTAGENT_MAX_HEIGHT="${YTAGENT_MAX_HEIGHT:-1080}"

exec "$ROOT/venv/bin/python" "$ROOT/backend/ytdlp-server.py"
