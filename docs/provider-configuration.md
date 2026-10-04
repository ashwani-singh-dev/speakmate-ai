# Providers and switching

SpeakMate's conversation engine talks to three interfaces — speech-to-text, language model and
text-to-speech — defined in `apps/api/app/providers/base.py`. Every engine is an adapter behind
one of them, and `ProviderRegistry` (`apps/api/app/providers/registry.py`) is the only place that
knows which adapters exist.

| Component | Local adapters | Optional cloud adapters | Test adapter |
|---|---|---|---|
| Speech-to-text | `whisper_cpp` | `openai` | `fake` |
| Language model | `ollama` | `anthropic`, `openai_compatible` | `fake` |
| Text-to-speech | `piper`, `macos_say`, `none` (text only) | `openai` | `fake` |

## Choosing providers

**In the app:** Settings → AI providers. Each component shows its readiness, model or voice,
limitations, and a **Test** button that runs a real end-to-end check (for example, Piper speaks a
sentence and whisper.cpp transcribes it back) and reports the measured time. Your choice is stored
in the local database and survives restarts.

**In `.env`:** the defaults, used until you choose something else in the app:

```dotenv
LLM_PROVIDER=ollama
OLLAMA_MODEL=llama3.2:latest
STT_PROVIDER=whisper_cpp
STT_MODEL_PATH=./models/whisper/ggml-base.en.bin
TTS_PROVIDER=piper            # piper | macos_say | none
TTS_MODEL_PATH=./models/piper/en_US-ljspeech-medium.onnx
```

Each session records which providers and models handled it (visible in the studio's status bar
and in exports), so history stays accurate after you switch.

## Mixing local and cloud

Any combination is allowed — for example a cloud language model with local speech recognition
and voice. Cloud providers are guarded at several levels:

1. **`AI_MODE=local` (default)** — cloud adapters are not offered and cannot be selected or built,
   even if API keys exist.
2. **`AI_MODE=hybrid`** — cloud adapters can be offered, one component at a time:
   ```dotenv
   AI_MODE=hybrid
   CLOUD_LLM_PROVIDER=anthropic          # none | anthropic | openai_compatible
   CLOUD_STT_PROVIDER=none               # none | openai
   CLOUD_TTS_PROVIDER=none               # none | openai
   ANTHROPIC_MODEL=claude-opus-5-5       # any current Claude model ID
   OPENAI_BASE_URL=https://api.openai.com/v1
   ```
3. **A credential** — `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` in the environment, or stored in the
   macOS Keychain from Settings → Cloud credentials. Keys are never written to the database, never
   logged, and never returned by the API (the app only learns whether one is configured).
4. **Explicit consent** — selecting a cloud provider opens a notice listing exactly what will be
   sent (e.g. "your recorded audio for each turn"). Nothing is selected until you confirm; consent
   is recorded with a timestamp and can be withdrawn, which switches the component back to its
   local default.

There is **no automatic fallback**: if a provider fails, SpeakMate shows the error and a recovery
step. It never silently switches you to a cloud service (or to anything else).

The current mode is visible everywhere: the sidebar badge (Local mode / Cloud in use), the
studio header, Settings → Privacy, and each session's review.

### Cloud adapter notes

- **Anthropic Claude** uses the official `anthropic` SDK (`uv sync --extra cloud`). Conversation
  turns use low effort for responsiveness; coaching uses medium effort with structured JSON output.
  Server-side refusal fallback (`fallbacks: "default"`) is enabled, and a final refusal is shown
  as an error. Smaller models such as `claude-haiku-4-5` reply faster.
- **OpenAI-compatible** works with any service exposing `/chat/completions` streaming.
- **OpenAI transcription** returns no word timings, so speaking pace is not reported with it.
- **OpenAI speech** returns 24 kHz PCM, played the same way as local voices.

The cloud adapters are covered by tests with mocked HTTP. They have not been exercised against the
live services in this build because no API keys were configured — treat them as ready to try, not
as verified.

## Writing a new adapter

1. Implement the protocol from `app/providers/base.py` (`capabilities()`, `health_check()`, the
   operation, `aclose()`); keep request formats, auth, retries and streaming inside the adapter.
2. Declare it with an `AdapterSpec` (kind, name, locality, what data it sends, credential name).
3. Add its construction to `ProviderRegistry._build` / `_build_cloud`.
4. Report honest capabilities — the UI enables features (streaming, voices, languages) from them.
5. Add tests with mocked I/O (see `tests/test_ollama.py` and `tests/test_cloud_providers.py`).
