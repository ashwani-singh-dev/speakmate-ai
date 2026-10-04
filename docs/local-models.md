# Local models

SpeakMate uses three local engines. None of them is downloaded automatically: you choose what to
install and when.

## Speech recognition — whisper.cpp

Installed with `brew install whisper-cpp` (whisper.cpp 1.9, Metal-accelerated). SpeakMate runs
`whisper-cli` once per turn with a fixed argument list; the OS keeps the model file cached, so a
6-second answer takes about 0.3–0.5 s including model load on an M4.

| Model id (`scripts/models.py`) | Size | Languages | Notes |
|---|---|---|---|
| `whisper-base.en` (default) | 141 MB | English | Good balance of accuracy and speed |
| `whisper-tiny.en` | 74 MB | English | Fastest, noticeably less accurate |
| `whisper-small.en` | 465 MB | English | Better with accents and noise; ~3× slower |
| `whisper-base` | 141 MB | Multilingual | Needed for non-English practice |

Switch models in **Settings → AI providers → Speech recognition**, or set `STT_MODEL_PATH`.

Known behaviour, reflected in the product:

- Whisper usually omits hesitation sounds ("um", "uh"), so filler counts are an undercount. The
  review says so.
- On silence Whisper can hallucinate a word ("You", "Thank you."). SpeakMate checks the audio
  energy first and never sends silent recordings to the recogniser, and drops these phrases when
  little speech was detected.

## Language model — Ollama

Default: `llama3.2:latest` (3.2B, Q4_K_M, 2.0 GB on disk, ~2.6 GB in memory). Set `OLLAMA_MODEL`
or choose any installed chat model in **Settings → AI providers**. Embedding-only models (such as
`nomic-embed-text`) are hidden because they cannot hold a conversation.

Choosing for a 16 GB Mac:

| Size | Examples | Trade-off |
|---|---|---|
| 1–4B | `llama3.2`, `qwen2.5:3b`, `gemma3:4b` | Fast replies (~0.1 s to first token warm), but may drift from the role or over-talk |
| 7–8B | `llama3.1:8b`, `qwen2.5:7b` | Better role-play and coaching; ~5 GB memory, slower |

`OLLAMA_KEEP_ALIVE` (default `10m`) keeps the model in memory between turns. The first reply after
it unloads includes a load time of ~2–3 s; diagnostics report these cold starts separately.

Reasoning models (those with a "thinking" capability) are asked not to think, so replies start
quickly.

## Voice — Piper (default) or macOS speech

**Piper** (`piper-tts` 1.8, maintained at OHF-Voice/piper1-gpl, **GPL-3.0**) runs ONNX voices on
the CPU: ~0.5 s to load a voice once, then ~0.17 s to synthesise six seconds of speech. It is an
optional dependency (`uv sync --extra piper`) imported only when selected.

| Voice id | Licence of the training data | Notes |
|---|---|---|
| `piper-en_US-ljspeech-medium` (default) | Public domain (LJ Speech) | Clear female US voice, trained from scratch |
| `piper-en_US-norman-medium` | Public domain (LibriVox) | Male US voice |
| `piper-en_US-kristin-medium` | Public domain (LibriVox) | Warm female US voice |
| `piper-en_GB-alba-medium` | CC BY 4.0 data, fine-tuned from Lessac | Check the Lessac licence before non-personal use |

Popular voices such as `lessac`, `ryan` and `hfc_*` were deliberately not made defaults: their
datasets have non-commercial or restricted licences.

**macOS speech** (`TTS_PROVIDER=macos_say`) uses the system's built-in voices with no download.
It is slower (~0.7 s per sentence). Better voices can be added in System Settings → Accessibility
→ Spoken Content → System Voice → Manage Voices.

**Text only** (`TTS_PROVIDER=none`) shows replies without speaking them.

## Managing downloads

```bash
python3 scripts/models.py list                       # catalogue with sizes and licences
python3 scripts/models.py status                     # what is installed, free space
python3 scripts/models.py download whisper-small.en  # asks first; --yes for scripts
python3 scripts/models.py remove whisper-small.en
```

Downloads keep a 2 GB safety margin of free disk space and are verified against the checksums
published with the models.
