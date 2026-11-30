#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# RelatiV — one-command production pipeline.
#
#   ./scripts/deploy.sh                 full: preflight → pull → build → up → verify
#   ./scripts/deploy.sh --check         preflight only (no changes)
#   ./scripts/deploy.sh --no-pull       deploy the current checkout as-is
#   ./scripts/deploy.sh --frontend-only rebuild/restart frontend only
#   ./scripts/deploy.sh --skip-public   skip checks against the public domains
#
# Safe to re-run. Aborts on a dirty tree, missing compose plugin, or failed
# health gate. Secrets stay in .env.server / .env (both gitignored).
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GREEN=$'\033[32m'
YELLOW=$'\033[33m'; BLUE=$'\033[34m'; RESET=$'\033[0m'

step()  { echo; echo "${BOLD}${BLUE}▸ $*${RESET}"; }
ok()    { echo "  ${GREEN}✓${RESET} $*"; }
warn()  { echo "  ${YELLOW}!${RESET} $*"; }
fail()  { echo "  ${RED}✗ $*${RESET}" >&2; exit 1; }
info()  { echo "  ${DIM}$*${RESET}"; }

MODE="full"; DO_PULL=1; SKIP_PUBLIC=0; RUNTIME_FLAG=""
for arg in "$@"; do
  case "$arg" in
    --check) MODE="check" ;;
    --no-pull) DO_PULL=0 ;;
    --frontend-only) MODE="frontend" ;;
    --skip-public) SKIP_PUBLIC=1 ;;
    --bare) RUNTIME_FLAG="bare" ;;
    --docker) RUNTIME_FLAG="docker" ;;
    -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) fail "Unknown flag: $arg (try --help)" ;;
  esac
done

# ── 1. Preflight ────────────────────────────────────────────────────────────
step "Preflight"

command -v docker >/dev/null 2>&1 || fail "docker is not installed."

COMPOSE=""
if docker compose version >/dev/null 2>&1; then
  COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE="docker-compose"
  warn "Using legacy docker-compose. Install the plugin for best results:"
  info "  sudo apt-get install -y docker-compose-v2   # or docker-compose-plugin"
else
  echo
  fail "Docker Compose v2 is missing.
  Install it, then re-run:
    sudo apt-get update && sudo apt-get install -y docker-compose-v2
  (Docker's official repo equivalent: docker-compose-plugin)"
fi
ok "Compose: $($COMPOSE version --short 2>/dev/null || echo present)"

# Runtime auto-detection: use Docker when a compose stack is actually running,
# otherwise fall back to the bare-metal supervisor (venv + Next).
RUNTIME="${RUNTIME_FLAG:-}"
if [[ -z "$RUNTIME" ]]; then
  if docker info >/dev/null 2>&1 && [[ -n "$($COMPOSE ps -q 2>/dev/null | head -1)" ]]; then
    RUNTIME="docker"
  elif [[ -f ./scripts/stack.sh && -d venv ]]; then
    RUNTIME="bare"
  else
    RUNTIME="docker"
  fi
fi
ok "Runtime: $RUNTIME"

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail "Not a git repository."
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  fail "Tracked files have local changes. Commit or stash them before deploying.
  $(git status --short --untracked-files=no | head -5)"
fi
UNTRACKED="$(git status --porcelain --untracked-files=normal | grep -c '^??' || true)"
[[ "$UNTRACKED" -gt 0 ]] && warn "$UNTRACKED untracked path(s) present (ignored by deploy)"
ok "Git tree clean ($(git rev-parse --short HEAD) on $(git branch --show-current || echo detached))"

if [[ "$RUNTIME" == "bare" ]]; then
  if [[ -f .env ]]; then
    grep -q '^JARVISLABS_API_KEY=' .env && ok "JarvisLabs key configured (.env)" \
      || warn "JARVISLABS_API_KEY not set in .env — critique/outreach LLM calls will fall back or fail"
  else
    warn ".env missing — backend has no secrets (JARVISLABS_API_KEY, JWT_SECRET, DATABASE_URL)"
  fi
elif [[ -f .env.server ]]; then
  ok ".env.server present (backend secrets)"
  grep -q '^JARVISLABS_API_KEY=' .env.server && ok "JarvisLabs key configured" \
    || warn "JARVISLABS_API_KEY not set in .env.server — critique/outreach LLM calls will fall back or fail"
else
  warn ".env.server missing — backend runs without secrets (JarvisLabs, SMTP, payments)."
  info "Create it on the server only: JARVISLABS_API_KEY, JWT_SECRET, DATABASE_URL, SMTP_*"
fi

if [[ -f .env ]]; then
  grep -q '^NEXT_PUBLIC_SUPABASE_URL=' .env && ok ".env present (frontend build args)" \
    || warn ".env has no NEXT_PUBLIC_SUPABASE_URL — frontend build will ship without Supabase config"
else
  warn ".env missing — copy .env.vps.example to .env and fill the Supabase keys."
fi

if [[ "$MODE" == "check" ]]; then
  step "Preflight only — no changes made"
  ok "Ready to deploy. Run ./scripts/deploy.sh"
  exit 0
fi

# ── 2. Pull ─────────────────────────────────────────────────────────────────
if [[ "$DO_PULL" == "1" && "$MODE" == "full" ]]; then
  step "Pull latest main"
  git fetch --quiet origin main
  CURRENT="$(git rev-parse HEAD)"
  TARGET="$(git rev-parse origin/main)"
  if [[ "$CURRENT" == "$TARGET" ]]; then
    ok "Already up to date ($(git rev-parse --short HEAD))"
  else
    git pull --ff-only --quiet origin main
    ok "Updated $(git rev-parse --short "$CURRENT") → $(git rev-parse --short HEAD)"
  fi
fi

# ── 3. Build ────────────────────────────────────────────────────────────────
step "Build"
if [[ "$RUNTIME" == "bare" ]]; then
  bash ./scripts/stack.sh build
elif [[ "$MODE" == "frontend" ]]; then
  $COMPOSE build frontend
else
  $COMPOSE build frontend backend
fi
ok "Build complete"

# ── 4. Up ───────────────────────────────────────────────────────────────────
step "Start stack"
if [[ "$RUNTIME" == "bare" ]]; then
  bash ./scripts/stack.sh restart
elif [[ "$MODE" == "frontend" ]]; then
  $COMPOSE up -d --no-deps frontend
else
  $COMPOSE up -d --remove-orphans
fi
ok "Stack started"

# ── 5. Health gate ──────────────────────────────────────────────────────────
step "Health gate"
if [[ "$RUNTIME" == "bare" ]]; then
  if ! bash ./scripts/stack.sh health; then
    echo "${RED}Health gate failed.${RESET}"
    tail -n 40 logs/backend.log logs/frontend.log 2>/dev/null || true
    fail "Deploy incomplete — fix the failing service and re-run."
  fi
else

wait_for() { # name, command, attempts
  local name="$1" cmd="$2" attempts="${3:-60}" i=0
  while (( i < attempts )); do
    if eval "$cmd" >/dev/null 2>&1; then ok "$name healthy"; return 0; fi
    sleep 2; (( i++ ))
  done
  warn "$name did not report healthy after $((attempts * 2))s"
  return 1
}

FAILED=0
wait_for "backend /health" "curl -fsS -m 3 http://127.0.0.1:9000/health" 60 || FAILED=1
wait_for "frontend :3000"   "$COMPOSE exec -T frontend wget -qO- http://127.0.0.1:3000/ >/dev/null" 45 || FAILED=1
wait_for "caddy"            "$COMPOSE exec -T caddy wget -qO- http://127.0.0.1:2019/config/ >/dev/null" 30 || FAILED=1

if (( FAILED )); then
  echo
  echo "${RED}Health gate failed. Last 40 lines of each service:${RESET}"
  $COMPOSE ps
  $COMPOSE logs --tail=40 --no-color backend frontend caddy || true
  fail "Deploy incomplete — fix the failing service and re-run."
fi
fi  # end docker health gate

# ── 6. Smoke test ───────────────────────────────────────────────────────────
if [[ "$SKIP_PUBLIC" == "0" ]]; then
  step "Public smoke test"
  if curl -fsS -m 10 https://api.relativclips.com/health >/dev/null 2>&1; then
    ok "https://api.relativclips.com/health"
  else
    warn "api.relativclips.com not answering (DNS/cert/backend) — check Caddy + DNS"
  fi
  CODE="$(curl -s -o /dev/null -w '%{http_code}' -m 10 https://relativclips.com || echo 000)"
  if [[ "$CODE" == "200" ]]; then ok "https://relativclips.com → 200"
  else warn "https://relativclips.com → $CODE"; fi
else
  step "Skipping public smoke test (--skip-public)"
fi

# ── 7. Summary ──────────────────────────────────────────────────────────────
step "Deployed"
if [[ "$RUNTIME" == "bare" ]]; then
  BUILD_ID="$(cat frontend-next/.next/BUILD_ID 2>/dev/null || true)"
else
  BUILD_ID="$($COMPOSE exec -T frontend sh -c 'cat .next/BUILD_ID 2>/dev/null' | tr -d '\r' || true)"
fi
echo "  commit:   $(git rev-parse --short HEAD)  ($(date -u +%FT%TZ))"
echo "  runtime:  $RUNTIME"
echo "  frontend: ${BUILD_ID:-unknown build}"
echo "  site:     https://relativclips.com"
echo "  api:      https://api.relativclips.com/health"
echo
echo "${GREEN}Next:${RESET} hard-refresh the admin portal (Cmd/Ctrl+Shift+R)."
echo "${DIM}Logs: make logs   Health: ./scripts/healthcheck.sh${RESET}"
