# SpeakMate AI — Milestone status

Legend: `[x]` done and verified · `[~]` partly done (see note) · `[ ]` not done.
This records what is **actually** complete and how it was verified.

## M0 — Inspection and planning
- [x] Repository inspected (empty), tooling inventoried, disk checked (~25 GB free at start)
- [x] Existing models found: Ollama `llama3.2:latest` (reused; nothing new pulled)
- [x] STT/TTS chosen after checking maintenance, install path and licences (whisper.cpp 1.9 via
      Homebrew; Piper 1.8 / piper1-gpl as an optional GPL dependency; public-domain default voice)
- [x] Architecture plan — [architecture.md](architecture.md)

## M1 — Foundation
- [x] FastAPI app factory, validated settings, JSON logging with redaction, error model, security middleware
- [x] SQLAlchemy models + Alembic migration (verified: no drift, downgrade works)
- [x] Next.js 16 app, design tokens (light/dark, motion, focus), shadcn/ui on Radix, app shell
- [x] Typed contracts generated from OpenAPI (REST + live events), drift test

## M2 — Provider abstraction
- [x] Protocols, capabilities, typed errors, registry with selection persistence and consent
- [x] Fake providers (test-only, flag-gated)
- [x] Provider status UI with real self-tests

## M3 — Local LLM (Ollama)
- [x] Streaming chat, availability checks, first-token/total timeouts, cancellation, chat-model filtering

## M4 — Speech-to-text (whisper.cpp)
- [x] Per-turn subprocess adapter, WAV handling, silence detection, hallucination filtering, cleanup
- [x] Verified on real speech (100 % word accuracy on a TTS-generated test sentence)

## M5 — Text-to-speech
- [x] Piper (preloaded voice, per-sentence synthesis), macOS `say`, text-only mode

## M6 — First complete voice loop
- [x] WebSocket protocol, state machine, persistence
- [x] Browser capture (AudioWorklet, 16 kHz PCM) and playback queue
- [x] Verified in Chrome on the real local stack (`e2e/voice-loop.spec.ts`)

## M7 — Conversation studio
- [x] Focused desktop layout and mobile dock; state indicator with icon + label; real level meter;
      transcript; controls; hints; status bar; begin overlay; screen-reader announcements; shortcuts

## M8 — Scenarios and feedback
- [x] 14 validated scenarios in six categories; library with search/filters; session setup form
- [x] Evidence-validated feedback (observed / audio / AI), discarded-item reporting, ratings
- [x] Review, history (search, filters, delete, export), progress (charts + table view)

## M9 — Natural interaction
- [x] Streamed LLM output with sentence-level TTS while generating
- [x] Barge-in and stop (stale audio never sent — tested)
- [x] Hands-free mode (voice activity detection with pre-roll; verified in Chrome on the real stack)
- [x] Latency measured and benchmarked (`make smoke`, Settings → Diagnostics)
- [ ] Live partial transcripts (not supported by the whisper.cpp CLI adapter — see roadmap)

## M10 — Optional cloud providers
- [x] Anthropic (official SDK), OpenAI-compatible LLM, OpenAI STT and TTS behind the same interfaces
- [x] `AI_MODE`, per-component enablement, Keychain credentials, explicit consent, no fallback
- [x] Tests: mocked HTTP; "local mode never offers or builds a cloud provider"
- [~] Not exercised against live services (no API keys available)

## M11 — Production readiness
- [x] Documentation (README and `docs/`)
- [x] Backend: ruff, ruff format, mypy --strict, 113 tests · Frontend: ESLint, tsc --strict, 32 tests,
      production build · Contracts in sync
- [x] Dependency audit: Python clean; Node production tree clean (shadcn CLI is dev-only)
- [x] Security/privacy boundaries reviewed and tested (Host, CORS, Origin, CSRF header, limits,
      redaction, path confinement, subprocess argv, no secrets in DB)
- [x] Automated end-to-end acceptance on the real stack
- [~] Manual check with a physical microphone and speakers — please run the checklist in
      [testing.md](testing.md)

## Deliberately not done
- Docker/Linux deployment profile — on macOS it would lose Metal acceleration and cannot reach the
  microphone; documented in [setup-macos.md](setup-macos.md) and [roadmap.md](roadmap.md).
- Conversation-history summarisation beyond the bounded window — see [roadmap.md](roadmap.md).
