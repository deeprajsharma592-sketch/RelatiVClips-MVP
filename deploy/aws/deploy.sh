#!/usr/bin/env bash
# RelatiV AWS deploy/update helper. Run from the repo root on the EC2 box.
#
#   ./deploy/aws/deploy.sh                 pull, build, restart, health-check
#   ./deploy/aws/deploy.sh --no-pull       build the current checkout
#   ./deploy/aws/deploy.sh --skip-public   skip the public HTTPS check
#
# The image tag is the short git SHA, so a previous tag can be re-deployed
# without rebuilding:  IMAGE_TAG=<sha> docker compose ... up -d
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

BRANCH="${BRANCH:-RelatiV_Piv}"
COMPOSE_FILE="deploy/aws/docker-compose.yml"
DO_PULL=1
SKIP_PUBLIC=0

for arg in "$@"; do
  case "$arg" in
    --no-pull) DO_PULL=0 ;;
    --skip-public) SKIP_PUBLIC=1 ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown flag: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '\n\033[1;34m▸ %s\033[0m\n' "$*"; }
ok()  { printf '  \033[32m✓\033[0m %s\n' "$*"; }
die() { printf '  \033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || die "Docker is not installed. Run deploy/aws/user-data.sh first."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is missing."
[[ -f .env.server ]] || die ".env.server is missing (backend secrets)."
[[ -f .env ]] || die ".env is missing (public build args)."

if [[ "$DO_PULL" == "1" ]]; then
  say "Pull $BRANCH"
  [[ -z "$(git status --porcelain --untracked-files=no)" ]] || die "Tracked files have local changes. Commit/stash before deploying."
  git fetch origin "$BRANCH"
  git checkout "$BRANCH"
  git pull --ff-only origin "$BRANCH"
  ok "at $(git rev-parse --short HEAD)"
fi

export IMAGE_TAG="$(git rev-parse --short HEAD)"
say "Build images ($IMAGE_TAG)"
docker compose -f "$COMPOSE_FILE" build

say "Start stack"
docker compose -f "$COMPOSE_FILE" up -d --remove-orphans
ok "containers started"

say "Health gate"
BACKEND_OK=0
for _ in $(seq 1 60); do
  if docker compose -f "$COMPOSE_FILE" exec -T backend \
      curl -fsS http://127.0.0.1:9000/health >/dev/null 2>&1; then
    BACKEND_OK=1
    break
  fi
  sleep 2
done
if [[ "$BACKEND_OK" != "1" ]]; then
  docker compose -f "$COMPOSE_FILE" ps || true
  docker compose -f "$COMPOSE_FILE" logs --tail=80 --no-color backend frontend caddy || true
  die "backend did not become healthy in 120s"
fi
ok "backend /health"

if docker compose -f "$COMPOSE_FILE" exec -T frontend \
    wget -qO- http://127.0.0.1:3000/ >/dev/null 2>&1; then
  ok "frontend :3000"
else
  docker compose -f "$COMPOSE_FILE" logs --tail=60 --no-color frontend || true
  die "frontend health check failed"
fi

if [[ "$SKIP_PUBLIC" == "0" ]]; then
  say "Public check"
  if curl -fsS -m 15 https://api.relativclips.com/health >/dev/null; then
    ok "https://api.relativclips.com/health"
  else
    die "public API is not healthy (DNS/Caddy/certificate?)"
  fi
fi

say "Deployed"
echo "  commit:  $(git rev-parse --short HEAD)"
echo "  image:   $IMAGE_TAG"
echo "  logs:    docker compose -f $COMPOSE_FILE logs -f --tail=100"
echo "  rollback: IMAGE_TAG=<previous-sha> docker compose -f $COMPOSE_FILE up -d"
echo "  data:    /srv/relativ/{outputs,temp,cache,chroma}"
