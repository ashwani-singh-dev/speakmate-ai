#!/usr/bin/env python3
"""Real-stack smoke test and latency benchmark for the live conversation protocol.

Drives a running API exactly like the browser does: creates a session, opens the
WebSocket, streams 16 kHz PCM in 100 ms frames, acknowledges playback, ends the
session and fetches the feedback. Speech input is generated with macOS `say`, so
no microphone is needed. Nothing here is mocked: it exercises whisper.cpp, Ollama
and the selected TTS provider.

Usage (API must be running):
  uv run python scripts/live_smoke.py
  uv run python scripts/live_smoke.py --scenario hr-interview --say "Hi, I'm a backend developer." \
      --say "I enjoy solving performance problems."
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path
from typing import Any

import httpx
import websockets

HEADERS = {"X-SpeakMate-Client": "live-smoke", "Content-Type": "application/json"}
FRAME_BYTES = 3200  # 100 ms of 16 kHz mono 16-bit PCM

DEFAULT_LINES = [
    "Hi! Thanks for having me. I'm a software developer, and I mostly build web apps with Python and React.",
    "Recently I built a voice app that helps people practise conversations. The hardest part was keeping the "
    "response time low.",
    "I'd love to know what the team is working on right now, and what success looks like in the first few months.",
]


def say_to_pcm(text: str, voice: str = "Samantha") -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "speech.wav"
        subprocess.run(
            [
                "/usr/bin/say",
                "-v",
                voice,
                "--file-format=WAVE",
                "--data-format=LEI16@16000",
                "-o",
                str(out),
                text,
            ],
            check=True,
        )
        with wave.open(str(out), "rb") as wav:
            assert wav.getframerate() == 16000 and wav.getnchannels() == 1
            pcm = wav.readframes(wav.getnframes())
    # Append half a second of silence, like a real pause before releasing the mic.
    return pcm + b"\x00\x00" * 8000


class LiveClient:
    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.events: list[dict[str, Any]] = []
        self.state = "IDLE"

    async def recv(self) -> dict[str, Any]:
        raw = await asyncio.wait_for(self.ws.recv(), timeout=120)
        event = json.loads(raw)
        self.events.append(event)
        if event["type"] == "session.state":
            self.state = event["state"]
        return event

    async def send(self, payload: dict[str, Any]) -> None:
        await self.ws.send(json.dumps(payload))

    async def run_response(self, t0: float) -> dict[str, Any]:
        """Consume one assistant response, acknowledging playback like the browser."""
        response_id = None
        audio_ms = 0
        first_chunk_at = None
        text_parts: list[str] = []
        metrics: dict[str, Any] = {}
        transcript = None
        while True:
            event = await self.recv()
            kind = event["type"]
            if kind == "transcript.final":
                transcript = event["turn"]["text"]
                print(f"   you said ({time.perf_counter() - t0:.2f}s): {transcript}")
            elif kind == "transcript.empty":
                print(f"   (empty transcript: {event['message']})")
                return {"empty": True}
            elif kind == "response.started":
                response_id = event["response_id"]
            elif kind == "response.text.delta":
                text_parts.append(event["text"])
            elif kind == "response.audio.chunk" and event["response_id"] == response_id:
                if first_chunk_at is None:
                    first_chunk_at = time.perf_counter() - t0
                    await self.send({"type": "playback.started", "response_id": response_id})
                audio_ms += event["duration_ms"]
            elif kind == "metrics.turn":
                metrics = event
            elif kind == "error":
                print(f"   ERROR [{event['stage']}] {event['code']}: {event['message']}")
                if event.get("fatal", True):
                    return {"error": event}
            elif kind == "response.done":
                if event["status"] != "completed":
                    return {"status": event["status"]}
                if audio_ms == 0:
                    break
            elif kind == "response.audio.done" and event["response_id"] == response_id:
                # Real playback would take audio_ms; the benchmark acknowledges immediately.
                await self.send({"type": "playback.finished", "response_id": response_id})
            elif kind == "session.state" and event["state"] == "READY" and response_id:
                break
        reply = " ".join(text_parts)
        print(f"   partner ({audio_ms / 1000:.1f}s audio): {reply}")
        return {"transcript": transcript, "reply": reply, "metrics": metrics, "first_chunk_s": first_chunk_at}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8765")
    parser.add_argument("--scenario", default="introduce-yourself-at-work")
    parser.add_argument("--say", action="append", help="sentence to speak (repeatable)")
    parser.add_argument("--voice", default="Samantha", help="macOS voice used to generate input speech")
    parser.add_argument("--no-feedback", action="store_true")
    args = parser.parse_args()
    lines = args.say or DEFAULT_LINES

    async with httpx.AsyncClient(base_url=args.api, headers=HEADERS, timeout=30) as http:
        created = (
            await http.post("/api/v1/sessions", json={"scenario_id": args.scenario})
        ).raise_for_status()
        session = created.json()
        print(f"session {session['id']} · {session['title']} · privacy={session['privacy_level']}")
        ws_url = args.api.replace("http", "ws", 1) + f"/api/v1/sessions/{session['id']}/live"
        results = []
        async with websockets.connect(ws_url, max_size=2**22) as ws:
            client = LiveClient(ws)
            snapshot = await client.recv()
            assert snapshot["type"] == "session.snapshot", snapshot
            print(f"connected · state={snapshot['state']} awaiting_begin={snapshot['awaiting_begin']}")
            if snapshot["awaiting_begin"]:
                await client.send({"type": "session.begin"})
                print(" > opening line")
                await client.run_response(time.perf_counter())
            for index, line in enumerate(lines, start=1):
                pcm = say_to_pcm(line, args.voice)
                turn_id = uuid.uuid4().hex
                print(f" > turn {index}: speaking {len(pcm) / 32000:.1f}s of audio")
                await client.send({"type": "input_audio.start", "turn_id": turn_id})
                for offset in range(0, len(pcm), FRAME_BYTES):
                    await ws.send(pcm[offset : offset + FRAME_BYTES])
                t0 = time.perf_counter()
                await client.send({"type": "input_audio.commit", "turn_id": turn_id})
                results.append(await client.run_response(t0))
            await client.send({"type": "session.end"})
            while True:
                event = await client.recv()
                if event["type"] == "session.ended":
                    break

        metrics = [r["metrics"] for r in results if r.get("metrics")]
        if metrics:
            print("\nLatency (ms)       median    max")
            for key in (
                "stt_ms",
                "llm_first_token_ms",
                "llm_total_ms",
                "tts_first_chunk_ms",
                "first_audio_ms",
            ):
                values = [m[key] for m in metrics if m.get(key) is not None]
                if values:
                    print(f"  {key:<18} {statistics.median(values):>7.0f} {max(values):>7.0f}")
            colds = [m.get("llm_cold_start") for m in metrics]
            print(f"  llm cold starts: {sum(1 for c in colds if c)} of {len(colds)}")

        if not args.no_feedback:
            print("\nwaiting for feedback…")
            for _ in range(120):
                report = (await http.get(f"/api/v1/sessions/{session['id']}/feedback")).json()
                if report.get("status") in ("ready", "insufficient_data", "failed"):
                    break
                await asyncio.sleep(1)
            print(
                f"feedback status={report.get('status')} ai={report.get('ai_status')} "
                f"discarded={report.get('discarded_items')}"
            )
            if report.get("summary"):
                print(f"summary: {report['summary']}")
            for item in report.get("items", []):
                quotes = " | ".join(e["excerpt"] for e in item["evidence"])
                print(f"  [{item['kind']}] {item['title']}: {item['observation'][:110]}")
                if quotes:
                    print(f"      evidence: {quotes[:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
