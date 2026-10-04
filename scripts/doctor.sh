#!/usr/bin/env bash
# SpeakMate AI — environment check. Read-only: changes nothing.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

ok()   { printf "  \033[32m✓\033[0m %s\n" "$1"; }
warn() { printf "  \033[33m!\033[0m %s\n" "$1"; }
fail() { printf "  \033[31m✗\033[0m %s\n" "$1"; problems=$((problems + 1)); }
problems=0

env_value() {
  local key="$1" default="$2" value=""
  [[ -f .env ]] && value="$(grep -E "^${key}=" .env | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//')"
  echo "${value:-$default}"
}

echo "System"
ok "$(sw_vers -productName 2>/dev/null) $(sw_vers -productVersion 2>/dev/null) · $(sysctl -n machdep.cpu.brand_string 2>/dev/null) · $(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824 )) GB"
free_gb=$(df -g "$ROOT" | awk 'NR==2 {print $4}')
if [[ "${free_gb:-0}" -lt 5 ]]; then warn "only ${free_gb} GB free disk space"; else ok "${free_gb} GB free disk space"; fi

echo
echo "Tools"
for cmd in uv node pnpm; do
  if command -v "$cmd" >/dev/null; then ok "$cmd $($cmd --version 2>&1 | head -1)"; else fail "$cmd missing (run make setup)"; fi
done

echo
echo "Speech recognition (whisper.cpp)"
binary="$(env_value WHISPER_CPP_BINARY whisper-cli)"
if command -v "$binary" >/dev/null 2>&1; then ok "$binary found"; else fail "$binary not found — brew install whisper-cpp"; fi
stt_model="$(env_value STT_MODEL_PATH ./models/whisper/ggml-base.en.bin)"
[[ "$stt_model" = /* ]] || stt_model="$ROOT/${stt_model#./}"
if [[ -f "$stt_model" ]]; then ok "model $(basename "$stt_model") ($(du -h "$stt_model" | cut -f1))"; else fail "model missing: $stt_model — run make models"; fi

echo
echo "Language model (Ollama)"
ollama_url="$(env_value OLLAMA_BASE_URL http://127.0.0.1:11434)"
ollama_model="$(env_value OLLAMA_MODEL llama3.2:latest)"
if version=$(curl -s -m 3 "$ollama_url/api/version"); then
  ok "Ollama reachable at $ollama_url $version"
  if curl -s -m 3 "$ollama_url/api/tags" | grep -q "\"$ollama_model\""; then
    ok "model $ollama_model installed"
  else
    fail "model $ollama_model not installed — ollama pull $ollama_model"
  fi
else
  fail "Ollama not reachable at $ollama_url — open the Ollama app or run: ollama serve"
fi

echo
echo "Voice (text-to-speech)"
tts="$(env_value TTS_PROVIDER piper)"
case "$tts" in
  piper)
    if (cd apps/api && env -u VIRTUAL_ENV uv run python -c "import piper" >/dev/null 2>&1); then ok "Piper installed"; else fail "Piper not installed — cd apps/api && uv sync --extra piper"; fi
    voice="$(env_value TTS_MODEL_PATH ./models/piper/en_US-ljspeech-medium.onnx)"
    [[ "$voice" = /* ]] || voice="$ROOT/${voice#./}"
    if [[ -f "$voice" && -f "$voice.json" ]]; then ok "voice $(basename "$voice" .onnx)"; else fail "voice missing: $voice — run make models"; fi
    ;;
  macos_say) command -v say >/dev/null && ok "macOS speech available" || fail "macOS say not available" ;;
  none) warn "voice replies disabled (TTS_PROVIDER=none)" ;;
  *) warn "TTS_PROVIDER=$tts" ;;
esac

echo
echo "Ports"
api_port="$(env_value API_PORT 8765)"
for port in "$api_port" 3000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    who=$(lsof -nP -iTCP:"$port" -sTCP:LISTEN | awk 'NR==2 {print $1}')
    warn "port $port in use by $who (fine if it is SpeakMate already running)"
  else
    ok "port $port free"
  fi
done

echo
echo "Privacy"
[[ "$(env_value AI_MODE local)" == "local" ]] && ok "AI_MODE=local — cloud providers disabled" || warn "AI_MODE=$(env_value AI_MODE local) — cloud providers can be enabled with consent"
[[ "$(env_value API_HOST 127.0.0.1)" =~ ^(127\.0\.0\.1|localhost|::1)$ ]] && ok "API bound to this Mac only" || warn "API_HOST is not loopback — reachable from your network"

echo
if [[ $problems -eq 0 ]]; then echo "All checks passed. Start with: make dev"; else echo "$problems problem(s) found — see the hints above."; fi
exit $(( problems > 0 ))
