#!/usr/bin/env bash
# SpeakMate AI — macOS setup. Safe to re-run.
#
# Installs application dependencies only. It never downloads AI models: those are an
# explicit step (`make models` for speech, `ollama pull` for language models) so you can
# see their size and licence first.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
unset VIRTUAL_ENV

ok()   { printf "  \033[32m✓\033[0m %s\n" "$1"; }
warn() { printf "  \033[33m!\033[0m %s\n" "$1"; }
fail() { printf "  \033[31m✗\033[0m %s\n" "$1"; }

echo "SpeakMate AI setup"
echo

missing=0
need() {
  local cmd="$1" hint="$2"
  if command -v "$cmd" >/dev/null 2>&1; then ok "$cmd found"; else fail "$cmd missing — $hint"; missing=1; fi
}

echo "1. Required tools"
need uv "install: curl -LsSf https://astral.sh/uv/install.sh | sh"
need node "install Node.js 20.9+ (https://nodejs.org or nvm)"
need pnpm "install: corepack enable && corepack prepare pnpm@latest --activate"
need python3 "install Python 3.12 (uv can provide it)"
if [[ $missing -ne 0 ]]; then
  echo
  echo "Install the missing tools above, then run this script again."
  exit 1
fi

echo
echo "2. Local AI runtimes"
if command -v whisper-cli >/dev/null 2>&1; then
  ok "whisper.cpp ($(whisper-cli --version 2>&1 | grep -m1 -o 'version: .*' || echo installed))"
else
  warn "whisper.cpp not installed. Install with: brew install whisper-cpp"
fi
if command -v ollama >/dev/null 2>&1; then
  ok "Ollama installed"
  if curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null; then ok "Ollama is running"; else warn "Ollama is not running — open the Ollama app or run: ollama serve"; fi
else
  warn "Ollama not installed. Get it from https://ollama.com/download"
fi

echo
echo "3. Configuration"
if [[ -f .env ]]; then
  ok ".env exists (left unchanged)"
else
  cp .env.example .env
  ok "created .env from .env.example"
fi
mkdir -p data models

echo
echo "4. Backend dependencies (Python, including the optional Piper voice engine)"
(cd apps/api && uv sync --extra piper --quiet) && ok "backend environment ready"

echo
echo "5. Frontend dependencies"
pnpm install --silent && ok "frontend dependencies installed"

echo
echo "6. Database"
(cd apps/api && uv run alembic upgrade head >/dev/null 2>&1) && ok "database migrated ($ROOT/data/speakmate.db)"

echo
echo "Next steps"
echo "  • Speech models (~200 MB, asks before downloading):  make models"
echo "  • A language model, if you have none yet:              ollama pull llama3.2"
echo "  • Check everything:                                    make doctor"
echo "  • Start SpeakMate:                                     make dev  → http://localhost:3000"
