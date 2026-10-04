# macOS setup

Tested on a MacBook Air M4 (16 GB, macOS 26). Any Apple Silicon Mac with 8 GB or more should work;
with 8 GB, use a smaller language model (see [local-models.md](local-models.md)).

## 1. Tools

| Tool | Why | Install |
|---|---|---|
| Homebrew | installs whisper.cpp | <https://brew.sh> |
| uv | Python 3.12 environment for the API | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js 20.9+ and pnpm | the web app | Node from <https://nodejs.org> or nvm; then `corepack enable` |
| Ollama | runs the local language model | <https://ollama.com/download> (open the app once) |
| whisper.cpp | local speech recognition (Metal-accelerated) | `brew install whisper-cpp` |

Disk space: about 1.8 GB for dependencies and caches, ~200 MB for speech models, and ~2 GB per
language model. `make doctor` shows your free space.

## 2. Install

```bash
make setup
```

This is safe to re-run. It:

1. checks the tools above (and tells you what is missing);
2. creates `.env` from `.env.example` if you don't have one (existing files are never changed);
3. installs the API's Python environment (including the optional Piper voice engine);
4. installs the web app's dependencies;
5. creates/migrates the SQLite database at `data/speakmate.db`.

It **does not download any AI model**.

## 3. Models (explicit downloads)

```bash
make models                # Whisper base.en (141 MB) + Piper LJSpeech voice (61 MB)
ollama pull llama3.2       # only if `ollama list` doesn't show it already (2.0 GB)
```

`make models` shows each file's size and licence and your free disk space, asks for confirmation,
downloads over HTTPS, verifies the published checksum (SHA-256 / MD5) and only then moves the file
into `models/`. Other models: `make models-list`, then
`python3 scripts/models.py download <id>`.

## 4. Check

```bash
make doctor
```

Every line should be a ✓. Each ✗ comes with the command that fixes it.

## 5. Run

```bash
make dev
```

- API: <http://127.0.0.1:8765> (interactive docs at `/api/docs` in development)
- App: <http://localhost:3000>

Use **localhost** in the browser — microphones only work on secure origins, and `localhost`
counts as one. The first time you speak, your browser asks for microphone permission.

Ports: if 8765 is taken, set `API_PORT` and `NEXT_PUBLIC_API_BASE_URL` in `.env`. If 3000 is
taken, set `WEB_PORT=3001 make dev` and add `http://localhost:3001` to `CORS_ORIGINS`.

## Why not Docker on a Mac?

Containers on macOS run in a Linux VM: they cannot use Metal (so whisper.cpp and Ollama would run
on the CPU, several times slower) and the microphone belongs to the browser on the host anyway.
SpeakMate is therefore run natively on macOS. Responsibilities are split like this:

| Runs where | Component |
|---|---|
| Browser (host) | microphone capture, playback, UI |
| Host process | API, whisper.cpp (Metal), Piper (CPU) |
| Ollama app (host) | language model (Metal) |

A Linux/container deployment profile is listed in [roadmap.md](roadmap.md).

## Updating

```bash
git pull
make setup          # picks up new dependencies and migrations
make contracts-check
```

## Uninstalling

```bash
rm -rf data models apps/api/.venv node_modules apps/web/.next
brew uninstall whisper-cpp            # if you no longer need it
ollama rm llama3.2                    # frees ~2 GB
```
