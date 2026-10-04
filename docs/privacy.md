# Privacy

SpeakMate treats "local-first" as a security property, not a label. This page describes what the
code does; the app shows the same information live in **Settings → Privacy and data**.

## What runs where (default, `AI_MODE=local`)

| Component | Runs on | Receives |
|---|---|---|
| Microphone capture | Your browser | Audio from your microphone, only while a turn is being recorded |
| Speech recognition (whisper.cpp) | This Mac | The audio of each turn |
| Language model (Ollama) | This Mac | Transcripts and the scenario prompt |
| Voice (Piper or macOS speech) | This Mac | The partner's reply text |
| Database (SQLite) | This Mac (`data/speakmate.db`) | Transcripts, feedback, settings |

If `OLLAMA_BASE_URL` points to another machine, the language model is reported as running on
"your network", and the app's privacy level changes accordingly.

## What is stored

| Data | Stored? | Details |
|---|---|---|
| Audio | **Never** | Captured audio stays in memory until it is transcribed, then is released. Temporary WAV files for whisper.cpp live in a private directory and are deleted immediately. |
| Transcripts | Yes, locally | So you can review sessions. Delete any time. |
| Feedback and metrics | Yes, locally | Linked to the transcript excerpts they quote. |
| Preferences, provider choices, cloud consent | Yes, locally | No secrets. |
| API keys | Never in the database | Environment variables or the macOS Keychain only; never logged, never returned by the API. |
| Logs | Console only | Transcripts and audio are excluded unless you set `LOG_SENSITIVE_CONTENT=true`. Secrets are redacted. |
| Telemetry / analytics | **None** | SpeakMate sends no usage data anywhere. |

Sessions abandoned before you said anything are discarded automatically.

## Deleting data

- One session: the trash icon in History or on a review page.
- Everything: History → Delete all, or Settings → Privacy → Delete all history.
- Automatically: Settings → Privacy → "Automatically delete sessions older than" (7, 30, 90 or 365
  days), applied at startup and every six hours.
- Export first if you like: History → Export all (JSON).
- To remove everything including settings: stop the app and delete the `data/` directory.

## What cloud mode changes

Only with `AI_MODE=hybrid` **and** a configured provider **and** a key **and** your confirmation
in the app (see [provider-configuration.md](provider-configuration.md)):

| Cloud component | Data sent |
|---|---|
| Language model (Anthropic or OpenAI-compatible) | Conversation transcripts, scenario and coaching prompts |
| OpenAI transcription | Your recorded audio for each turn |
| OpenAI speech | The partner's reply text |

The providers' own privacy policies, retention and costs then apply. There is never an automatic
fallback from local to cloud. Withdrawing consent switches that component back to local.

## Network exposure

- The API binds to `127.0.0.1` by default; `make doctor` warns if `API_HOST` is not a loopback
  address.
- The API rejects unexpected `Host` headers (DNS-rebinding protection) and allows browser
  requests only from the configured web origins (CORS). WebSocket connections are checked against
  the same origins.
- State-changing requests must carry the `X-SpeakMate-Client` header, which a foreign website
  cannot add without a CORS preflight that the API refuses — this blocks cross-site request forgery.
- The browser only allows microphone access on secure origins; use `http://localhost:3000`.

SpeakMate is a single-user local app. Exposing it on a network would require authentication,
per-user data isolation and TLS first (see [roadmap.md](roadmap.md)).

## Feedback ethics

SpeakMate never infers personality, intelligence, emotional state, confidence or other traits from
your voice, and never scores accent or voice quality. AI suggestions that make such claims are
discarded automatically, and the review says how many were removed.
