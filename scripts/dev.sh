#!/usr/bin/env bash
# Run the SpeakMate API and/or web app for local development.
#   scripts/dev.sh          both (Ctrl+C stops both)
#   scripts/dev.sh api      API only
#   scripts/dev.sh web      web only
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-all}"

# Read a key from .env without executing the file.
env_value() {
  local key="$1" default="$2" value=""
  if [[ -f "$ROOT/.env" ]]; then
    value="$(grep -E "^${key}=" "$ROOT/.env" | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//')"
  fi
  echo "${value:-$default}"
}

API_HOST="$(env_value API_HOST 127.0.0.1)"
API_PORT="$(env_value API_PORT 8765)"
WEB_PORT="${WEB_PORT:-3000}"
export NEXT_PUBLIC_API_BASE_URL="$(env_value NEXT_PUBLIC_API_BASE_URL "http://${API_HOST}:${API_PORT}")"
# Homebrew binaries (whisper-cli) must be visible to the API.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
unset VIRTUAL_ENV

port_busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

run_api() {
  if port_busy "$API_PORT"; then
    echo "Port $API_PORT is already in use. Set API_PORT in .env (and NEXT_PUBLIC_API_BASE_URL to match)." >&2
    return 1
  fi
  echo "→ API on http://${API_HOST}:${API_PORT}"
  cd "$ROOT/apps/api"
  exec uv run uvicorn app.main:create_app --factory --host "$API_HOST" --port "$API_PORT" \
    --ws-max-size 1048576 --reload --reload-dir app
}

run_web() {
  if port_busy "$WEB_PORT"; then
    echo "Port $WEB_PORT is already in use. Stop the other server or set WEB_PORT." >&2
    return 1
  fi
  echo "→ Web app on http://localhost:${WEB_PORT}  (API: $NEXT_PUBLIC_API_BASE_URL)"
  cd "$ROOT/apps/web"
  exec pnpm exec next dev --port "$WEB_PORT"
}

case "$MODE" in
  api) run_api ;;
  web) run_web ;;
  all)
    trap 'kill 0' EXIT INT TERM
    (run_api) &
    (run_web) &
    wait
    ;;
  *) echo "usage: scripts/dev.sh [api|web]" >&2; exit 2 ;;
esac
