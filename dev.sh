#!/usr/bin/env bash
# Runs the backend and the frontend (against it, not the mock) together.
# Ctrl-C stops both.
#
#   ./dev.sh
#
# BACKEND_PORT (default 8000) and FRONTEND_PORT (default 5173) change the
# ports; each side is told about the other's.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

if lsof -nP -iTCP:"$BACKEND_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $BACKEND_PORT is in use (a leftover backend?). Stop it or set BACKEND_PORT:" >&2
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
