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

export YT_DLP_CMD="${YT_DLP_CMD:-$ROOT/venv/bin/yt-dlp}"
if [[ -s "$ROOT/cookies.txt" ]]; then
  export COOKIES_PATH="$ROOT/cookies.txt"
else
  export COOKIES_PATH=""
fi
export HOST="${HOST:-127.0.0.1}"
export PORT="${PORT:-8765}"
export PATH="$ROOT/venv/bin:/home/deeprajsharma/node22/bin:/usr/local/bin:/usr/bin:/bin"

exec "$ROOT/venv/bin/python" "$ROOT/backend/ytdlp-server.py"
