#!/usr/bin/env bash
# Compare the running Azure images to the reviewed checkout without starting a job.
set -euo pipefail
cd "$(dirname "$0")/.."
services=(backend worker-premium)
files=(backend/routers/youtube_router.py backend/services/dispatch.py backend/worker.py
       backend/pipeline/moment_detector.py backend/pipeline/source_window.py)
expected=$(sha256sum "${files[@]}")
failed=0
for service in "${services[@]}"; do
  echo "Checking $service"
  if ! docker compose -f deploy/azure/docker-compose.yml exec -T "$service" \
      sh -c 'cd /app && sha256sum --check -' <<<"$expected"; then
    echo "$service is unavailable or differs from this checkout." >&2
    failed=1
  fi
done
exit "$failed"
