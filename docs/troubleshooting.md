# Troubleshooting

Start with `make doctor` — it checks tools, models, Ollama, ports and privacy settings and prints
the fix for each problem. In the app, **Settings → Diagnostics** runs live checks and real
self-tests for each provider.

## The app says "SpeakMate API is not running"

- Start it: `make dev` (or `make api`).
- Check the port: the API defaults to **8765**. If something else uses it,
  `lsof -nP -iTCP:8765 -sTCP:LISTEN` shows what; set `API_PORT` and `NEXT_PUBLIC_API_BASE_URL` in
  `.env` and restart both servers.
- The app reads `NEXT_PUBLIC_API_BASE_URL` when the web server starts — restart `make dev` after
  changing it.

## Microphone

| Symptom | Fix |
|---|---|
| "Microphone access was blocked" | Click the site-settings icon in the address bar → allow Microphone. On macOS also check System Settings → Privacy & Security → Microphone for your browser. Then reload. |
| "No microphone was found" | Connect a microphone or headset; check System Settings → Sound → Input. |
| "The microphone is in use by another app" | Quit video-call or recording apps, then try again. |
| "only allows microphone access on secure pages" | Open `http://localhost:3000`, not an IP address. |
| "I didn't hear anything" after speaking | Wrong input device or muted. Use Settings → Microphone → Test microphone: the level meter should move when you speak. |
| Hands-free starts recording on its own | Background noise or the partner's voice from the speakers. Use headphones, keep "Interrupt by speaking" off, or switch to tap-to-talk. |

You can always continue a session by typing (the **Type instead** button).

## Speech recognition

- "whisper.cpp is not installed" → `brew install whisper-cpp`. If it's installed somewhere else,
  set `WHISPER_CPP_BINARY` to the full path.
- "The speech model file is missing" → `make models`.
- The very first transcription after installing whisper.cpp can take several seconds while macOS
  compiles Metal shaders; later runs take a fraction of a second.
- Transcripts are poor → speak closer to the microphone, reduce background noise, or switch to
  `whisper-small.en` (Settings → AI providers).
- Non-English speech with the default model → `.en` models only understand English; download
  `whisper-base`.

## Language model (Ollama)

- "Cannot reach Ollama" → open the Ollama app (or run `ollama serve`).
- "model … is not installed" → `ollama pull llama3.2`, or pick an installed chat model in Settings.
- "… is not a chat model" → you selected an embedding model; choose a chat model.
- First reply is slow (~3 s) → the model was loading; later replies are fast. Increase
  `OLLAMA_KEEP_ALIVE` to keep it loaded longer.
- Replies are slow every time, or the Mac swaps → use a smaller model and close memory-heavy apps.
- The partner goes off-script or talks too long → small models do this; a 7–8B model follows
  roles better. Replies are capped at about two sentences (`MAX_RESPONSE_CHARS`).

## Voice

- "Piper is not installed" → `cd apps/api && uv sync --extra piper`.
- "voice … is not downloaded" → `make models` or `python3 scripts/models.py download <voice id>`.
- No sound → check the system output device and volume; make sure **Voice on** is enabled in the
  studio. If voice output fails mid-session, replies continue as text and a notice explains why.
- Prefer no download → set `TTS_PROVIDER=macos_say`, or choose macOS speech in Settings.

## Feedback

- "Not enough conversation for detailed coaching" → AI coaching needs at least two turns and about
  25 words from you. Observations are still shown.
- "AI coaching could not be generated" → usually Ollama stopped; start it and press **Try again**.
- "N AI suggestions were removed" → the model quoted words you didn't say (or commented on
  personal traits). SpeakMate only keeps suggestions whose quotes match your transcript exactly.

## Development

- `uv` prints "VIRTUAL_ENV … does not match": harmless (pyenv sets it). The Makefile unsets it.
- Contracts out of date (`make contracts-check` fails) → `make contracts`, commit the result.
- Database migration errors → `make migrate`. To start fresh, stop the API and delete
  `data/speakmate.db` (this deletes your history).
- A test hangs → backend tests time out after 60 s (`pytest-timeout`); run one file with
  `cd apps/api && uv run pytest tests/test_live.py -x -q`.
