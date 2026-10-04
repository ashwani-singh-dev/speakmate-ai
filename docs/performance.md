# Performance and resource use

All numbers here were **measured** on the development machine (MacBook Air M4, 16 GB, macOS 26.6,
whisper.cpp 1.9.2, Ollama 0.33.1 with `llama3.2:latest`, Piper 1.8.0 with
`en_US-ljspeech-medium`). They will differ on your machine — measure your own with the tools below.

## Latency (warm models)

From a four-turn HR-interview benchmark over the real WebSocket protocol (`make smoke`):

| Stage | Median | Max |
|---|---|---|
| Speech recognition (whisper.cpp base.en, 3–7 s answers, incl. model load) | 381 ms | 516 ms |
| Language model first token | 99 ms | 1.04 s |
| Language model full reply | 1.21 s | 1.66 s |
| First sentence synthesised (Piper) | 179 ms | 210 ms |
| **End of user speech → first reply audio sent** | **1.17 s** | 1.99 s |

Replies are streamed: the first sentence is synthesised while the model is still writing the next
one, so the partner starts speaking long before the full reply exists.

## Cold starts

| Event | Measured |
|---|---|
| First reply after Ollama unloaded the model | ~3.0 s to first token (2.3–2.6 s of model loading) |
| First whisper.cpp run after installation | ~7 s (one-time Metal shader compilation) |
| First whisper.cpp run after a while | ~0.9 s (model file not in the OS cache) |
| Piper voice load (once per API start; preloaded in the background) | ~0.5 s |

The studio's status bar shows the measured start time of the last reply and flags cold starts;
Settings → Diagnostics separates warm and cold measurements.

## Memory

| Process | Resident memory |
|---|---|
| Ollama runner with llama3.2 (3B, Q4_K_M) | 2.56 GB |
| SpeakMate API (incl. loaded Piper voice) | 0.37 GB |
| whisper-cli during a turn | ~0.2–0.3 GB, released after each turn |

A 7–8B model needs ~5 GB instead of 2.6 GB.

## Disk

| Item | Size |
|---|---|
| Speech models (Whisper base.en + one Piper voice) | 202 MB |
| Language model `llama3.2` | 2.0 GB |
| Python environment (`apps/api/.venv`) | ~300 MB |
| Node dependencies | ~950 MB |
| Next.js dev cache (`apps/web/.next`, removable with `make clean`) | ~360 MB |
| Database | ~0.1 MB per session |

## Measuring your own machine

1. **Live benchmark:** `make dev`, then `make smoke` (default scenario) or
   `cd apps/api && uv run python scripts/live_smoke.py --scenario hr-interview --say "…" --say "…"`.
   It prints median/max per stage and how many replies hit a cold start.
2. **In the app:** Settings → Diagnostics → Measured latency, aggregated over your last 50 replies.
3. **Per provider:** the **Test** buttons in Settings run one real request each and report its time
   (and whether it included loading the model).
4. **Memory:** `ps -axo rss,comm | grep -iE "llama-server|uvicorn"` during a conversation;
   `curl -s localhost:11434/api/ps` shows what Ollama has loaded.

## Making it faster or lighter

- Keep the model loaded between turns: `OLLAMA_KEEP_ALIVE=30m`.
- Smaller speech model: `whisper-tiny.en` (~2× faster, less accurate).
- Smaller language model if memory is tight; a 7–8B model if quality matters more than speed.
- Shorter replies: `MAX_RESPONSE_CHARS` (default 260) and `LLM_MAX_RESPONSE_TOKENS`.
- Close other memory-heavy apps; swapping makes every stage slower.

## Limits (configurable in `.env`)

| Setting | Default | Purpose |
|---|---|---|
| `MAX_TURN_AUDIO_SECONDS` | 60 | Recording stops at this length; frames beyond it are never buffered |
| `MAX_TRANSCRIPT_CHARS` | 4000 | Longer transcripts are truncated before reaching the model |
| `MAX_TEXT_INPUT_CHARS` | 2000 | Typed replies |
| `MAX_HISTORY_TURNS` | 16 | Turns of this session sent to the model (older ones are summarised as "omitted") |
| `MAX_RESPONSE_CHARS` | 260 | Reply cap at a sentence boundary |
| `LLM_FIRST_TOKEN_TIMEOUT_SECONDS` / `LLM_TIMEOUT_SECONDS` | 30 / 90 | Model timeouts |
| `STT_TIMEOUT_SECONDS` / `TTS_TIMEOUT_SECONDS` | 30 / 20 | Speech timeouts (the whisper process is killed on timeout) |
| `MAX_LIVE_CONNECTIONS` | 4 | Concurrent studio connections |
| `MAX_REQUEST_BODY_BYTES` | 1 MiB | REST request bodies |
