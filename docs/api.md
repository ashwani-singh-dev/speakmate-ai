# API reference

Base URL: `http://127.0.0.1:8765/api/v1`. The OpenAPI document is served at
`/api/v1/openapi.json` (interactive docs at `/api/docs` in development) and committed as
`packages/shared-contracts/openapi.json`; the frontend's TypeScript types are generated from it
(`make contracts`), including the live-protocol event schemas.

## Boundaries

- **Authentication:** none — single-user, loopback-only. Every query is scoped by an `owner_id`
  (`"local"`), resolved in one dependency (`get_owner_id`), which is where authentication would plug in.
- **Host check:** requests with a `Host` other than `ALLOWED_HOSTS` get `400`.
- **CORS:** only `CORS_ORIGINS` (the web app) may call from a browser.
- **CSRF:** non-GET requests require the `X-SpeakMate-Client` header (any value) and, if an `Origin`
  is sent, an allowed one; otherwise `403`.
- **Bodies:** capped at `MAX_REQUEST_BODY_BYTES` (`413`). Unknown fields are rejected (`422`).

## Errors

Every error body has the same shape:

```json
{"error": {"code": "session_not_found", "message": "That practice session does not exist or was deleted.",
           "recovery": "optional next step", "details": {}}}
```

| Status | Typical codes |
|---|---|
| 400 | `bad_request` |
| 403 | `missing_client_header`, `origin_not_allowed`, `provider_not_selectable`, `consent_required` |
| 404 | `not_found`, `session_not_found`, `scenario_not_found`, `feedback_not_found` |
| 409 | `session_already_ended` |
| 413 | `payload_too_large` |
| 422 | `validation_failed` (with `details.issues`), `confirmation_required`, `voice_not_found`, `model_missing` |
| 429 | `too_many_live_sessions` |
| 503 | provider failures surfaced from diagnostics endpoints |
| 500 | `internal_error` (details only in the server log) |

## Endpoints

| Method & path | Purpose |
|---|---|
| `GET /health` | Liveness (does not contact providers) |
| `GET /providers` | Selected providers, health, capabilities, options, privacy summary |
| `GET /providers/health` | Run health checks |
| `PUT /providers/{kind}` | Select a provider/model/voice (`confirm_data_transmission` for cloud) |
| `DELETE /providers/{kind}/consent/{provider}` | Withdraw cloud consent (reverts to local default) |
| `GET /providers/llm/models` | Installed chat models (Ollama) |
| `GET /providers/tts/voices` | Voices for the selected TTS provider |
| `GET /providers/catalog` | Downloadable speech models with size, licence, install status, command |
| `GET /scenarios?q=&category=&difficulty=` | Scenario library |
| `GET /scenarios/{id}` | Scenario details |
| `GET /conversation-options` | Styles, difficulties, feedback levels, languages |
| `POST /sessions` | Create a session (`scenario_id`, `settings`) |
| `GET /sessions/{id}` / `GET /sessions/{id}/turns` | Session with transcript |
| `POST /sessions/{id}/end` | End and start feedback generation (`409` if already ended) |
| `POST /sessions/{id}/cancel` | Cancel the reply being generated |
| `DELETE /sessions/{id}` | Delete one session |
| `DELETE /sessions?confirm=delete-all` | Delete all history |
| `GET /sessions/export?ids=` | JSON export |
| `GET /history?q=&category=&status=&date_from=&limit=&offset=` | Search and filter sessions |
| `GET /sessions/{id}/feedback` | Review: metrics, items with evidence, status |
| `POST /sessions/{id}/feedback/regenerate` | Retry AI coaching |
| `PUT /sessions/{id}/feedback/items/{item_id}/rating` | `useful` / `not_useful` / `null` |
| `GET /progress` | Practice totals and per-session metrics (with method notes) |
| `GET, PATCH /settings/preferences` | Preferences |
| `GET /settings/privacy` | What runs where and what is stored |
| `GET /settings/credentials` | Which keys are configured (values never returned) |
| `PUT, DELETE /settings/credentials/{name}` | Store/remove a key in the macOS Keychain |
| `GET /diagnostics` | System, database, storage, providers, measured latency |
| `POST /diagnostics/self-test/{kind}` | Real end-to-end provider check |
| `POST /diagnostics/transcribe` | Microphone test (`audio/wav`, ≤ 1 MiB, not stored) |

## Live conversation — `WS /sessions/{id}/live`

Origin-checked like REST. Close codes: `4403` origin not allowed, `4404` unknown session, `4410`
session already ended, `4429` too many live sessions. One connection per session; a new one (e.g.
a refreshed tab) replaces the old.

**Client → server** (JSON text frames, `type` discriminator; plus binary frames of mono 16 kHz
signed 16-bit little-endian PCM while a capture is open, ≤ 64 KiB each):

| `type` | Meaning |
|---|---|
| `session.begin` | After a user gesture unlocks audio; plays the opening line if the partner starts |
| `input_audio.start` `{turn_id, interrupt}` | Open a capture; `interrupt: true` while the partner is replying (barge-in) |
| `input_audio.commit` / `input_audio.cancel` `{turn_id}` | Send or discard the capture |
| `text_input` `{turn_id, text}` | Typed reply |
| `response.cancel` `{response_id}` | Stop the current reply |
| `playback.started` / `playback.finished` `{response_id}` | Client audio actually began / finished |
| `turn.retry` / `error.dismiss` | Recover from `ERROR` |
| `session.pause` / `session.resume` / `session.end` | Session control |
| `session.update` `{voice_enabled}` | Toggle spoken replies |
| `ping` | Keep-alive (`pong`) |

**Server → client:** `session.snapshot` (session, state, capabilities, limits) · `session.state`
`{state, previous, reason}` · `transcript.final` / `transcript.empty` · `response.started` ·
`response.text.delta` (one sanitised sentence) · `response.audio.chunk` (base64 PCM + sample
rate + seq) · `response.audio.done` · `response.done` `{status: completed|interrupted|failed}` ·
`metrics.turn` (measured latencies) · `session.notice` · `error` `{code, message, stage,
recovery, retryable, fatal}` · `session.ended`.

### Cancellation semantics

- **Barge-in / stop:** the client stops playback immediately; the server cancels the generation
  task (closing the model stream stops Ollama), drops queued synthesis, persists any spoken part as
  an `interrupted` turn, and never sends further audio for that `response_id` — the single writer
  filters stale chunks, and clients ignore any `response_id` that is not active.
- **End:** cancels everything in flight, marks the session completed, starts feedback, sends
  `session.ended`, closes the socket.
- **Disconnect:** cancels work; the session becomes `interrupted` and can be resumed (or is
  discarded if you never spoke).
- **Duplicate submissions:** client `turn_id`s are unique per session (database constraint and
  in-memory check); a busy state rejects new turns unless it is an explicit barge-in.
