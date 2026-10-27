#!/usr/bin/env bash
# Runs the backend and the frontend (against it, not the mock) together, plus
# Ollama when PRIVACY_LAYER_RISK=ollama and it isn't already running.
# Ctrl-C stops them all.
#
#   ./dev.sh
#
# BACKEND_PORT (default 8000) and FRONTEND_PORT (default 5173) change the
# ports; each side is told about the other's.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

# A run that didn't exit cleanly (e.g. its terminal was force-closed) can leave
# the uvicorn reloader behind, orphaned. Stop it if it's ours; refuse otherwise.
# A reloader whose worker has died ignores SIGTERM, so fall back to SIGKILL.
BACKEND_PIDS="$(lsof -nP -t -iTCP:"$BACKEND_PORT" -sTCP:LISTEN 2>/dev/null || true)"
for pid in $BACKEND_PIDS; do
  if ps -o command= -p "$pid" | grep -q "uvicorn privacy_layer.app:app"; then
    echo "Stopping a leftover backend on :$BACKEND_PORT (pid $pid)."
    children="$(pgrep -P "$pid" || true)"
    kill "$pid" 2>/dev/null || true
    for _ in {1..20}; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.25
    done
    kill -9 "$pid" $children 2>/dev/null || true
  fi
done
for _ in {1..20}; do
  lsof -nP -iTCP:"$BACKEND_PORT" -sTCP:LISTEN >/dev/null 2>&1 || break
  sleep 0.25
done
if lsof -nP -iTCP:"$BACKEND_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $BACKEND_PORT is in use. Stop it or set BACKEND_PORT:" >&2
  lsof -nP -iTCP:"$BACKEND_PORT" -sTCP:LISTEN >&2
  exit 1
fi
if lsof -nP -iTCP:"$FRONTEND_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $FRONTEND_PORT is in use (another dev server?). Stop it or set FRONTEND_PORT." >&2
  exit 1
fi

if [[ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]]; then
  echo "Backend venv missing or out of date. See backend/README.md (Setup)." >&2
  exit 1
fi
if [[ ! -d "$ROOT/frontend/node_modules" ]]; then
  echo "Frontend dependencies missing. Run: (cd frontend && npm install)" >&2
  exit 1
fi

# Stop both servers when this script exits, however it exits.
trap 'kill 0' EXIT

# A shell variable overrides backend/.env, as in the backend itself.
env_setting() {
  local name="$1" default="$2" value="${!1:-}"
  if [[ -z "$value" && -f "$ROOT/backend/.env" ]]; then
    value="$(grep -E "^$name=" "$ROOT/backend/.env" | tail -n 1 | cut -d= -f2- || true)"
  fi
  echo "${value:-$default}"
}

# The ollama risk analyzer needs an Ollama server. Use a running one (e.g. the
# desktop app); otherwise start one, which stops with this script.
if [[ "$(env_setting PRIVACY_LAYER_RISK fake)" == ollama ]]; then
  OLLAMA_URL="$(env_setting OLLAMA_BASE_URL http://localhost:11434)"
  if ! curl -sf "$OLLAMA_URL/api/version" >/dev/null; then
    if ! command -v ollama >/dev/null; then
      echo "PRIVACY_LAYER_RISK=ollama but Ollama isn't installed (brew install ollama)." >&2
      exit 1
    fi
    echo "Starting Ollama..."
    OLLAMA_HOST="${OLLAMA_URL#*://}" ollama serve >/dev/null 2>&1 &
    until curl -sf "$OLLAMA_URL/api/version" >/dev/null; do
      sleep 0.5
    done
  fi
fi

# The backend only accepts requests from the frontend's exact origin (CORS).
(cd "$ROOT/backend" &&
  PRIVACY_LAYER_CORS_ORIGINS="http://localhost:$FRONTEND_PORT,http://127.0.0.1:$FRONTEND_PORT" \
    .venv/bin/uvicorn privacy_layer.app:app --port "$BACKEND_PORT" --reload) &

# Presidio loads its spaCy model at startup, which takes a few seconds.
echo "Waiting for the backend on :$BACKEND_PORT..."
until curl -sf "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null; do
  sleep 0.5
done

(cd "$ROOT/frontend" && VITE_API_MODE=http VITE_API_BASE_URL="http://127.0.0.1:$BACKEND_PORT" \
  npm run dev -- --port "$FRONTEND_PORT" --strictPort) &

wait
