#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# RelatiV bare-metal supervisor (for hosts that run the app without Docker).
#
#   ./scripts/stack.sh start|stop|restart|status|logs|build|health|install-cron
#
# Backend : venv/bin/uvicorn backend.main:app on 127.0.0.1:9000
# Frontend: Next.js `npm start` on :3000 (Node 22 from ~/node22/bin)
#
# Logs + PID files live in ./logs/ (gitignored). Safe to re-run; `restart`
# replaces the old process only after the new one is healthy.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GREEN=$'\033[32m'
YELLOW=$'\033[33m'; BLUE=$'\033[34m'; RESET=$'\033[0m'
step() { echo; echo "${BOLD}${BLUE}▸ $*${RESET}"; }
ok()   { echo "  ${GREEN}✓${RESET} $*"; }
warn() { echo "  ${YELLOW}!${RESET} $*"; }
fail() { echo "  ${RED}✗ $*${RESET}" >&2; exit 1; }

LOG_DIR="$ROOT/logs"
PID_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

# Node 22 is installed at ~/node22 on this host (system node is 18, too old for Next 16).
export PATH="$HOME/node22/bin:$PATH"

BACKEND_PORT="${BACKEND_PORT:-9000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
BACKEND_PID="$PID_DIR/backend.pid"
FRONTEND_PID="$PID_DIR/frontend.pid"

alive() { [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

load_frontend_env() {
  # Runtime env for `next start`; values are not printed.
  export BACKEND_BASE_URL="$(grep -E '^BACKEND_BASE_URL=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)"
  : "${BACKEND_BASE_URL:=http://127.0.0.1:9000}"
  export NODE_ENV=production
  export PORT="$FRONTEND_PORT"
}

build_frontend() {
  step "Build frontend"
  local missing=0
  for key in NEXT_PUBLIC_SUPABASE_URL NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY NEXT_PUBLIC_SUPABASE_ANON_KEY; do
    if ! grep -qE "^${key}=.+" .env 2>/dev/null; then warn "$key missing from .env — build will lack Supabase config"; missing=1; fi
  done
  ( cd frontend-next
    set -a
    # Only NEXT_PUBLIC_* are needed at build time.
    eval "$(grep -E '^NEXT_PUBLIC_[A-Z_]+=' "$ROOT/.env" | sed 's/^/export /')"
    set +a
    npm run build )
  ok "Frontend built ($(cat frontend-next/.next/BUILD_ID 2>/dev/null || echo no-build-id))"
}

start_backend() {
  step "Start backend"
  if alive "$BACKEND_PID"; then ok "already running (pid $(cat "$BACKEND_PID"))"; return; fi
  [[ -x venv/bin/uvicorn ]] || fail "venv/bin/uvicorn missing — create the venv first."
  # CTranslate2 needs CUDA 12 even when PyTorch ships CUDA 13. Keep its
  # runtime isolated: pip install --target .runtime/cuda12 nvidia-cublas-cu12 nvidia-cudnn-cu12
  if [[ -d "$ROOT/.runtime/cuda12/nvidia" ]]; then
    export LD_LIBRARY_PATH="$ROOT/.runtime/cuda12/nvidia/cublas/lib:$ROOT/.runtime/cuda12/nvidia/cudnn/lib:$ROOT/.runtime/cuda12/nvidia/cuda_nvrtc/lib:${LD_LIBRARY_PATH:-}"
  fi
  # A stale process from a previous run can still hold the port.
  if ss -tln 2>/dev/null | grep -q ":$BACKEND_PORT\b"; then
    warn "port :$BACKEND_PORT busy — stopping untracked listener"
    fuser -k "$BACKEND_PORT/tcp" 2>/dev/null || true
    sleep 2
  fi
  nohup venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port "$BACKEND_PORT" \
    >> "$LOG_DIR/backend.log" 2>&1 < /dev/null &
  echo $! > "$BACKEND_PID"
  # Torch/whisper imports make cold startup slow; 120s budget.
  for _ in $(seq 1 120); do
    if curl -fsS -m 2 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then
      ok "backend healthy on :$BACKEND_PORT (pid $(cat "$BACKEND_PID"))"; return
    fi
    alive "$BACKEND_PID" || break
    sleep 1
  done
  tail -n 40 "$LOG_DIR/backend.log" || true
  fail "backend failed to become healthy — see logs/backend.log"
}

start_frontend() {
  step "Start frontend"
  if alive "$FRONTEND_PID"; then ok "already running (pid $(cat "$FRONTEND_PID"))"; return; fi
  [[ -d frontend-next/node_modules ]] || fail "frontend-next/node_modules missing — run npm ci in frontend-next."
  [[ -x frontend-next/node_modules/.bin/next ]] || fail "next binary missing — run npm ci in frontend-next."
  load_frontend_env
  if ss -tln 2>/dev/null | grep -q ":$FRONTEND_PORT\b"; then
    warn "port :$FRONTEND_PORT busy — stopping untracked listener"
    fuser -k "$FRONTEND_PORT/tcp" 2>/dev/null || true
    sleep 2
  fi
  # Run the server binary directly: npm would record the wrapper PID and leave
  # an orphaned next-server behind on stop/restart.
  (
    cd frontend-next
    exec nohup ./node_modules/.bin/next start -p "$FRONTEND_PORT"
  ) >> "$LOG_DIR/frontend.log" 2>&1 < /dev/null &
  echo $! > "$FRONTEND_PID"
  for _ in $(seq 1 60); do
    if curl -fsS -m 2 "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null 2>&1; then
      ok "frontend healthy on :$FRONTEND_PORT (pid $(cat "$FRONTEND_PID"))"; return
    fi
    sleep 1
  done
  tail -n 40 "$LOG_DIR/frontend.log" || true
  fail "frontend failed to become healthy — see logs/frontend.log"
}

stop_one() { # name, pidfile
  local name="$1" pidfile="$2"
  if alive "$pidfile"; then
    local pid; pid="$(cat "$pidfile")"
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 10); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$pid" 2>/dev/null || true
    rm -f "$pidfile"
    ok "$name stopped"
  else
    rm -f "$pidfile"
    warn "$name not running"
  fi
}

health() {
  local bad=0
  if curl -fsS -m 3 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then ok "backend :$BACKEND_PORT"; else warn "backend :$BACKEND_PORT down"; bad=1; fi
  CODE="$(curl -s -o /dev/null -w '%{http_code}' -m 5 "http://127.0.0.1:$FRONTEND_PORT/" || echo 000)"
  if [[ "$CODE" == "200" ]]; then ok "frontend :$FRONTEND_PORT → 200"; else warn "frontend :$FRONTEND_PORT → $CODE"; bad=1; fi
  return $bad
}

case "${1:-}" in
  build)   build_frontend ;;
  start)   start_backend; start_frontend; health || true ;;
  restart-frontend)
    stop_one frontend "$FRONTEND_PID"
    start_frontend
    health || fail "stack unhealthy after frontend restart"
    ;;
  stop)    stop_one frontend "$FRONTEND_PID"; stop_one backend "$BACKEND_PID" ;;
  restart)
    step "Restart (git $(git rev-parse --short HEAD 2>/dev/null || echo n/a))"
    stop_one backend "$BACKEND_PID"
    start_backend            # if this fails, the old frontend keeps serving
    stop_one frontend "$FRONTEND_PID"
    start_frontend
    health || fail "stack unhealthy after restart"
    ;;
  status)
    step "Stack status"
    if alive "$BACKEND_PID"; then ok "backend pid $(cat "$BACKEND_PID")"; else warn "backend stopped"; fi
    if alive "$FRONTEND_PID"; then ok "frontend pid $(cat "$FRONTEND_PID")"; else warn "frontend stopped"; fi
    health || true
    ;;
  logs)
    exec tail -n 100 -f "$LOG_DIR/backend.log" "$LOG_DIR/frontend.log"
    ;;
  health)  health ;;
  install-cron)
    step "Install @reboot autostart (user crontab)"
    ENTRY="@reboot cd \"$ROOT\" && ./scripts/stack.sh start >> logs/boot.log 2>&1"
    { crontab -l 2>/dev/null | grep -vF "scripts/stack.sh start" || true; echo "$ENTRY"; } | crontab -
    ok "crontab entry installed"
    crontab -l | grep -F "stack.sh start" || true
    ;;
  *) echo "Usage: $0 {start|stop|restart|status|logs|build|health|install-cron}"; exit 1 ;;
esac
