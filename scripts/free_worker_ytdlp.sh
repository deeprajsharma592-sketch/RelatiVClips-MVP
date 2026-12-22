#!/usr/bin/env bash
# Keep the LOQ downloader dependencies out of the API and renderer environments.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/node22/bin:$PATH"
export PYTHONPATH="$root/.runtime/ytdlp-20261212${PYTHONPATH:+:$PYTHONPATH}"
exec "$root/venv/bin/python" -m yt_dlp --js-runtimes node "$@"
