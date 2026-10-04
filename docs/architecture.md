# SpeakMate AI — Architecture

SpeakMate is a **modular monolith**: one FastAPI process (`apps/api`) and one Next.js app
(`apps/web`). AI engines sit behind provider interfaces, so the conversation and feedback logic
never import an SDK directly.

```mermaid
flowchart LR
  subgraph Browser["Browser — Next.js 16 / React 19"]
    MIC["Mic capture<br/>AudioWorklet → 16 kHz PCM<br/>levels · pre-roll"] --> VAD["Hands-free VAD<br/>(optional)"]
    MIC --> WS
    VAD --> WS
    WS["Live WebSocket client"] --> PLAY["Playback queue<br/>(single AudioContext)"]
    UI["Screens: Dashboard · Library · Setup · Studio · Review · History · Progress · Settings"]
  end

  subgraph API["FastAPI — 127.0.0.1:8765"]
    REST["REST /api/v1/*"]
    LIVE["WS /api/v1/sessions/{id}/live"]
    CONV["Conversation engine<br/>state machine · prompts · bounded context"]
    FB["Feedback engine<br/>metrics · evidence validation · coaching"]
    REG["ProviderRegistry"]
    DB[("SQLite · SQLAlchemy · Alembic")]
    LIVE --> CONV --> REG
    REST --> CONV
    REST --> FB --> REG
    CONV --> DB
    FB --> DB
  end

  subgraph Providers["Providers (replaceable)"]
    STT["STT: whisper.cpp · OpenAI* · fake"]
    LLM["LLM: Ollama · Anthropic* · OpenAI-compatible* · fake"]
    TTS["TTS: Piper · macOS say · text only · OpenAI* · fake"]
  end

  WS <--> LIVE
  UI <--> REST
  REG --> STT & LLM & TTS
```

`*` cloud adapters: only with `AI_MODE=hybrid`, enablement, a credential and explicit consent.

## Repository layout

```
apps/api/                 FastAPI backend (Python 3.12, uv)
  app/core/               settings (validated), logging (redacting), errors, security, credentials
  app/db/                 engine (SQLite pragmas), sessions, migrations helper
  app/models/             SQLAlchemy models
  app/schemas/            Pydantic API + live-protocol schemas (source of the TS contracts)
  app/providers/          base protocols, registry, llm/, stt/, tts/, audio/, cloud speech
  app/conversation/       state machine, prompts, context, text sanitising, LiveSession, service
  app/feedback/           filler rules, metrics, evidence validation, evaluator
  app/services/           sessions, feedback, scenarios, preferences persistence
  app/api/v1/             routers (REST + WebSocket)
  migrations/             Alembic
  scripts/                export_openapi.py, live_smoke.py (benchmark)
  tests/                  pytest (fakes + mocked I/O; no models or network)
apps/web/                 Next.js app (TypeScript strict, Tailwind v4, shadcn/ui on Radix)
  src/app/                routes: (app)/ with the shell, practice/[sessionId] full-screen studio
  src/features/           conversation (audio, live client, reducer, studio), scenarios,
                          feedback, history, progress, settings, dashboard
  src/lib/api/            typed client (openapi-fetch) and TanStack Query hooks
  public/worklets/        pcm-capture-worklet.js (audio thread)
  tests/ e2e/             vitest unit tests; Playwright real-stack tests
packages/shared-contracts OpenAPI document + generated TypeScript types
scenarios/                14 validated scenario definitions (YAML)
scripts/                  setup-macos.sh, doctor.sh, dev.sh, models.py (explicit downloads)
```

## Key decisions

| Decision | Rationale |
|---|---|
| Modular monolith | Single user on a laptop; services would add cost without benefit. |
| Provider protocols + registry | Business logic depends on `SpeechToTextProvider`, `LanguageModelProvider`, `TextToSpeechProvider`; adapters own formats, auth, retries, streaming. Capabilities drive UI features. |
| Backend owns the conversation state | The UI renders the state the server broadcasts. `SPEAKING` starts only when the client reports that audio playback actually began. |
| Browser converts audio to 16 kHz PCM | The API needs no ffmpeg and validates one simple, bounded format. |
| Sentence-level streaming | Model tokens stream; each finished sentence is sanitised, shown, and synthesised while the next is generated. |
| Single outbound writer per connection | Events are sent in order, and audio chunks for a cancelled response are dropped before they leave the server. |
| SQLite + SQLAlchemy 2 + Alembic | Zero-ops locally; the repositories and migrations keep a PostgreSQL path open. |
| `owner_id` on user data | Single user (`"local"`) today, but every query is scoped — the seam for authentication. |
| Generated contracts | TypeScript types (REST and live events) are generated from the backend's OpenAPI; a test fails if they drift. |

## Voice pipeline

```
Microphone (getUserMedia with echo cancellation, noise suppression, AGC)
  → AudioWorklet: mono, box-filter resample to 16 kHz, Int16, 100 ms frames; RMS levels ~20/s;
    500 ms ring buffer for hands-free pre-roll
  → [hands-free] voice activity detection: adaptive noise floor, 150 ms onset, 900 ms end,
    cooldown after the partner speaks
  → WebSocket binary frames (bounded at MAX_TURN_AUDIO_SECONDS; auto-commit at the limit)
  → validation (length, format) and signal analysis — silent audio never reaches STT
  → whisper.cpp (subprocess, fixed argv, private temp dir; killed on timeout/cancel)
  → transcript cleaning (non-speech annotations, silence hallucinations) → persist user turn
  → system prompt (scenario, style, difficulty, rules) + bounded history of this session
  → Ollama /api/chat stream (first-token and total timeouts; closing the stream stops generation)
  → sentence chunker + sanitiser (markdown, emoji, stage directions, speaker labels, scripted
    "User:" lines) + reply cap at a sentence boundary
  → Piper per sentence (concurrently with generation) → base64 PCM chunks with response_id/seq
  → browser playback queue (no overlap) → playback.started / playback.finished
  → persist assistant turn (completed or interrupted) and measured latencies
```

| Stage | Timeout | Cancel | Cleanup |
|---|---|---|---|
| Capture | `MAX_TURN_AUDIO_SECONDS` | `input_audio.cancel` | buffer released at commit |
| STT | `STT_TIMEOUT_SECONDS` | subprocess killed | temp WAV/JSON deleted in `finally` |
| LLM | first token / total | stream closed | — |
| TTS | `TTS_TIMEOUT_SECONDS` per sentence | queue dropped; stale results discarded | — |
| Playback | audio length + 5 s safety timer | client flushes on cancel/end | sources stopped |

## Conversation state machine

```
IDLE ─▶ READY ─start─▶ LISTENING ─commit─▶ TRANSCRIBING ─▶ THINKING ─playback.started─▶ SPEAKING
          ▲              │cancel              │empty/silent      │text only             │playback.finished
          └──────────────┴────────────────────┴──────────────────┴──────────────────────┘
THINKING/SPEAKING ─barge-in or stop─▶ INTERRUPTED ─▶ LISTENING | READY
most states ─pause─▶ PAUSED ─resume─▶ READY        any ─failure─▶ ERROR ─retry/dismiss/speak─▶ …
any non-terminal ─end─▶ COMPLETED
```

Transitions are declared in `app/conversation/state_machine.py`; an invalid transition raises (in
tests) instead of being applied silently. Every change is broadcast as `session.state`.

Session lifecycle: a dropped connection marks the session `interrupted` (resumable); a session that
never received a user turn is discarded; ending computes metrics and starts feedback in the
background.

## Feedback engine

1. **Observed (deterministic)** — counts with the exact excerpts: likely fillers (configurable,
   conservative rules in `filler_rules.yaml`), questions (incl. indirect ones), long answers,
   very short replies to questions.
2. **Measured from audio** — approximate speaking pace from recogniser segment timings, only with
   enough timed speech.
3. **AI coaching** — the model returns schema-constrained JSON (items, objective checks, next
   exercise). Each quote must match a stored turn **verbatim** (normalised only for case,
   whitespace and quote style); items without valid evidence, or that comment on personal traits,
   are discarded and counted. The summary is composed only from validated items, and evidence
   strength is the number of validated excerpts — never the model's self-reported confidence.

## Security boundaries

Loopback binding; `TrustedHostMiddleware`; strict CORS; WebSocket Origin check; required
`X-SpeakMate-Client` header on state changes; payload limits; secrets only in env/Keychain and
redacted from logs; transcripts excluded from logs by default; no shell or model-generated code is
ever executed; subprocesses use fixed argument vectors; model and voice names are validated and
confined to the models directory. Details: [privacy.md](privacy.md), [api.md](api.md).
