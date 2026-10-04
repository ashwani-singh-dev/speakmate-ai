# SpeakMate AI

**Practice conversations. Build confidence.**

SpeakMate is a private, local-first voice conversation coach. Pick a situation — small talk, an
HR interview, a freelance discovery call, a difficult disagreement — and talk it through with a
patient AI partner. When you finish, you get feedback that quotes what you actually said.

Everything runs on your Mac by default: speech recognition (whisper.cpp), the conversation
partner (a local model in Ollama) and its voice (Piper). No API keys, no subscription, and no
audio ever leaves the machine.

> SpeakMate is a practice tool. It does not diagnose anything, does not judge your personality,
> voice or accent, and does not try to "fix" introversion. It helps you rehearse at your own pace.

## What it does

- **Live conversation studio** — push-to-talk (tap or hold), or hands-free voice detection;
  barge-in to interrupt the partner; typed replies as an alternative; live transcript; real audio
  level meters; pause, resume and end at any time.
- **14 scenarios** across everyday life, workplace, interviews, freelancing, English practice and
  difficult conversations, each with goals, learning objectives, hints and success criteria.
- **Session setup** — partner style (friendly, neutral, busy client, curious interviewer,
  sceptical stakeholder), difficulty, length, focus objectives, feedback depth, voice and pace.
- **Evidence-based review** — three clearly separated kinds of feedback:
  - *observed in your transcript* (rule-based counts with the exact excerpts),
  - *measured from audio* (approximate, shown only with enough speech),
  - *AI coaching suggestions* — kept only if every quote matches your transcript word for word.
- **History, progress and export** — search, filter, delete one or all, JSON export, trends that
  only appear once there is enough data.
- **Settings** — provider selection with real self-tests, microphone test, privacy overview,
  retention, appearance and accessibility options, model catalogue, measured latency diagnostics.

## Quick start (macOS, Apple Silicon)

Prerequisites: [Homebrew](https://brew.sh), [uv](https://docs.astral.sh/uv/), Node.js 20.9+ with
pnpm, and the [Ollama app](https://ollama.com/download).

```bash
# 1. Local speech recognition
brew install whisper-cpp

# 2. Dependencies, .env and database (downloads no AI models)
make setup

# 3. Speech models: Whisper base.en + one Piper voice (~200 MB, asks before downloading)
make models

# 4. A language model, if you don't have one yet (~2 GB)
ollama pull llama3.2

# 5. Check everything, then start
make doctor
make dev          # API on http://127.0.0.1:8765, app on http://localhost:3000
```

Open <http://localhost:3000>, choose **Start a conversation**, allow the microphone, and talk.

Detailed instructions: [docs/setup-macos.md](docs/setup-macos.md).

## Measured on a MacBook Air M4 (16 GB)

| Stage (warm) | Median |
|---|---|
| Speech recognition (whisper.cpp base.en) | 0.38 s |
| Language model first token (llama3.2 3B) | 0.10 s |
| First spoken sentence synthesised (Piper) | 0.18 s |
| **End of your speech → partner starts speaking** | **1.2 s** |

The first reply after the model has been unloaded takes about 3 s longer (cold start). Memory in
use during a session: about 2.6 GB for the language model plus 0.4 GB for the API. How these were
measured, and how to measure your own machine: [docs/performance.md](docs/performance.md).

## Architecture in one picture

```
Browser (Next.js)                        FastAPI (127.0.0.1)                 Providers
mic → AudioWorklet → 16 kHz PCM ──WS──▶  live session state machine ──▶  STT: whisper.cpp
playback queue ◀── audio chunks ──WS───  streamed reply → sentences  ──▶  LLM: Ollama
screens ◀────────── REST + typed client ─ feedback · history · settings ─▶ TTS: Piper / macOS say
                                         SQLite (transcripts, never audio)
```

The UI and domain code depend only on provider interfaces; local, cloud and test adapters plug in
behind them. See [docs/architecture.md](docs/architecture.md).

## Optional cloud providers

Cloud providers exist behind the same interfaces (Anthropic Claude, any OpenAI-compatible chat
API, OpenAI transcription and speech) but are **off** unless you set `AI_MODE=hybrid`, enable one
with `CLOUD_*_PROVIDER`, add a key, and confirm a data-transmission notice in the app. There is
never an automatic fallback to the cloud. See [docs/provider-configuration.md](docs/provider-configuration.md).

## Commands

| Command | What it does |
|---|---|
| `make setup` | Install dependencies, create `.env`, migrate the database |
| `make models` / `make models-list` | Download or list speech models (explicit, checksum-verified) |
| `make doctor` | Check tools, models, Ollama, ports and privacy settings |
| `make dev` / `make api` / `make web` | Run the app |
| `make test` | Backend + frontend tests (no models or network needed) |
| `make lint` / `make typecheck` | Ruff, ESLint, mypy (strict), tsc (strict) |
| `make e2e` | Browser acceptance test on the real local stack (servers running) |
| `make smoke` | Real-stack protocol smoke test with a latency report |
| `make contracts` | Regenerate TypeScript API types from the backend |

## Documentation

| Topic | Document |
|---|---|
| macOS installation | [docs/setup-macos.md](docs/setup-macos.md) |
| Local models (choice, size, licences) | [docs/local-models.md](docs/local-models.md) |
| Switching providers, cloud mode | [docs/provider-configuration.md](docs/provider-configuration.md) |
| Privacy | [docs/privacy.md](docs/privacy.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| API and live protocol | [docs/api.md](docs/api.md) |
| Testing | [docs/testing.md](docs/testing.md) |
| Performance and benchmarks | [docs/performance.md](docs/performance.md) |
| Troubleshooting | [docs/troubleshooting.md](docs/troubleshooting.md) |
| Known limitations and roadmap | [docs/roadmap.md](docs/roadmap.md) |
| Milestone status | [docs/milestones.md](docs/milestones.md) |

## Licences of third-party components

SpeakMate's own code has no licence file yet — add one before distributing it. Components it uses:

- **whisper.cpp** (MIT) and the Whisper models (MIT).
- **Piper** (`piper-tts`, GPL-3.0) is an optional dependency, imported only when Piper is the
  selected voice. If you distribute SpeakMate together with Piper, GPL-3.0 obligations apply. The
  default voice (`en_US-ljspeech-medium`) was trained on the public-domain LJ Speech dataset.
  Some other Piper voices have non-commercial licences — check the model card before use.
- **Ollama** (MIT); each language model has its own licence (e.g. Llama 3.2 Community License).
