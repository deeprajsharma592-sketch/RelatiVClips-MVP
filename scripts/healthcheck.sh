#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# RelatiV — stack health report. Exit code 0 = all critical checks pass.
#   ./scripts/healthcheck.sh          human-readable report
#   ./scripts/healthcheck.sh --quiet  exit code only
# ─────────────────────────────────────────────────────────────────────────────
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
QUIET=0
[[ "${1:-}" == "--quiet" ]] && QUIET=1

GREEN=$'\033[32m'; RED=$'\033[31m'; YELLOW=$'\033[33m'; DIM=$'\033[2m'; RESET=$'\033[0m'
FAILS=0

say() { (( QUIET )) || echo "$@"; }
pass() { (( QUIET )) || echo "  ${GREEN}✓${RESET} $*"; }
bad()  { FAILS=$((FAILS+1)); echo "  ${RED}✗${RESET} $*"; }
warn() { (( QUIET )) || echo "  ${YELLOW}!${RESET} $*"; }

COMPOSE=""
if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then COMPOSE="docker-compose"
else COMPOSE=""; fi

# Runtime auto-detect: a live bare-metal stack takes precedence over Docker.
# Bare when supervisor PID files exist at all, or when a venv checkout is
# present and no Docker containers are running (a dead pid must still report
# bare-runtime failures, not docker noise).
BARE=0
if [[ -f logs/backend.pid || -f logs/frontend.pid ]]; then
  BARE=1
elif [[ -d venv && -f scripts/stack.sh ]] && { [[ -z "$COMPOSE" ]] || [[ -z "$($COMPOSE ps -q 2>/dev/null | head -1)" ]]; }; then
  BARE=1
fi

say "RelatiV health — $(date)"
say "${DIM}────────────────────────────────────────${RESET}"

if (( BARE )); then
  say "${DIM}runtime: bare-metal (venv + next start)${RESET}"
  if curl -fsS -m 4 http://127.0.0.1:9000/health >/dev/null 2>&1; then pass "backend :9000/health"; else bad "backend :9000/health"; fi
  CODE="$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:3000/ || echo 000)"
  [[ "$CODE" == "200" ]] && pass "frontend :3000 → 200" || bad "frontend :3000 → $CODE"
else
  say "${DIM}runtime: docker compose${RESET}"
  if [[ -z "$COMPOSE" ]]; then bad "Docker Compose v2 not installed"; exit 1; fi
  for svc in caddy frontend backend db bgutil; do
    state="$($COMPOSE ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null | awk -v s="$svc" '$1==s {print $2, $3}')"
    if [[ "$state" == "running"* ]]; then
      if [[ "$state" == *"unhealthy"* ]]; then bad "$svc unhealthy"; else pass "$svc running"; fi
    else
      bad "$svc not running (${state:-absent})"
    fi
  done
  if curl -fsS -m 4 http://127.0.0.1:9000/health >/dev/null 2>&1; then pass "backend :9000/health"; else bad "backend :9000/health"; fi
  if $COMPOSE exec -T frontend wget -qO- http://127.0.0.1:3000/ >/dev/null 2>&1; then pass "frontend :3000"; else bad "frontend :3000"; fi
fi

# Public
if curl -fsS -m 8 https://api.relativclips.com/health >/dev/null 2>&1; then pass "api.relativclips.com"; else warn "api.relativclips.com unreachable"; fi
CODE="$(curl -s -o /dev/null -w '%{http_code}' -m 8 https://relativclips.com || echo 000)"
[[ "$CODE" == "200" ]] && pass "relativclips.com → 200" || warn "relativclips.com → $CODE"

# Disk + memory pressure (deploy killer #1 is a full disk)
DISK="$(df -P "$ROOT" | awk 'NR==2 {gsub("%","",$5); print $5}')"
if [[ -n "${DISK:-}" ]]; then
  if (( DISK >= 90 )); then bad "disk ${DISK}% full"
  elif (( DISK >= 80 )); then warn "disk ${DISK}% full"
  else pass "disk ${DISK}% used"; fi
fi

# Secrets present (names only — never print values)
if (( BARE )); then
  [[ -f .env ]] && pass ".env present (bare runtime)" || warn ".env missing"
else
  [[ -f .env.server ]] && pass ".env.server present" || warn ".env.server missing"
fi
[[ -f .env ]] && pass ".env present" || warn ".env missing"

say "${DIM}────────────────────────────────────────${RESET}"
if (( FAILS == 0 )); then
  (( QUIET )) || echo "${GREEN}All critical checks passed.${RESET}"
  exit 0
fi
echo "${RED}${FAILS} critical check(s) failed.${RESET}"
exit 1
