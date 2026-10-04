from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest

from app.providers.base import ChatMessage, GenerationOptions, LlmDelta, LlmDone, ProviderError
from app.providers.llm.ollama import OllamaProvider

MESSAGES = [ChatMessage(role="system", content="s"), ChatMessage(role="user", content="hi")]


def ndjson(*chunks: dict[str, Any]) -> bytes:
    return b"".join(json.dumps(c).encode() + b"\n" for c in chunks)


def make(
    handler: Callable[[httpx.Request], httpx.Response], model: str = "llama3.2:latest"
) -> OllamaProvider:
    return OllamaProvider("http://127.0.0.1:11434", model, transport=httpx.MockTransport(handler))


def tags(*names: str) -> dict[str, Any]:
    return {
        "models": [{"name": n, "size": 2_000_000_000, "details": {"parameter_size": "3.2B"}} for n in names]
    }


async def collect(provider: OllamaProvider, options: GenerationOptions | None = None) -> list[Any]:
    return [e async for e in provider.stream(MESSAGES, options or GenerationOptions())]


async def test_stream_yields_deltas_then_done() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            content=ndjson(
                {"message": {"content": "Hello"}, "done": False},
                {"message": {"content": " there."}, "done": False},
                {
                    "message": {"content": ""},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 2,
                    "prompt_eval_count": 10,
                    "load_duration": 1_500_000_000,
                },
            ),
        )

    events = await collect(make(handler), GenerationOptions(max_tokens=50, stop=["\nUser:"]))
    assert [e.text for e in events if isinstance(e, LlmDelta)] == ["Hello", " there."]
    done = events[-1]
    assert isinstance(done, LlmDone)
    assert done.result.text == "Hello there."
    assert done.result.completion_tokens == 2
    assert done.result.load_ms == pytest.approx(1500)
    assert seen["body"]["options"] == {"temperature": 0.7, "num_predict": 50, "stop": ["\nUser:"]}
    assert seen["body"]["keep_alive"] == "10m"
    assert "think" not in seen["body"]


async def test_thinking_models_get_think_false() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion", "thinking"]})
        bodies.append(json.loads(request.content))
        return httpx.Response(200, content=ndjson({"message": {"content": "ok"}, "done": True}))

    await collect(make(handler, "qwen3:4b"))
    assert bodies[0]["think"] is False


async def test_missing_model_maps_to_actionable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(404, json={"error": "model not found"})
        return httpx.Response(404, json={"error": "model 'nope' not found"})

    with pytest.raises(ProviderError) as exc:
        await collect(make(handler, "nope"))
    assert exc.value.code == "model_not_found"
    assert "ollama pull nope" in (exc.value.recovery or "")


async def test_unreachable_server() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    provider = make(handler)
    with pytest.raises(ProviderError) as exc:
        await collect(provider)
    assert exc.value.code == "unreachable"
    health = await provider.health_check()
    assert health.status == "unavailable"
    assert "ollama serve" in (health.recovery or "")


async def test_first_token_timeout() -> None:
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            await asyncio.sleep(5)
            yield b""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": []})
        return httpx.Response(200, stream=SlowStream())

    with pytest.raises(ProviderError) as exc:
        await collect(make(handler), GenerationOptions(first_token_timeout_s=0.2, total_timeout_s=5))
    assert exc.value.code == "timeout"
    assert exc.value.retryable


async def test_health_reports_missing_and_installed_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return {
            "/api/version": httpx.Response(200, json={"version": "0.33.1"}),
            "/api/tags": httpx.Response(200, json=tags("llama3.2:latest")),
            "/api/ps": httpx.Response(200, json={"models": []}),
        }[request.url.path]

    ok = await make(handler).health_check()
    assert ok.status == "ready"
    assert ok.details["loaded_in_memory"] is False
    missing = await make(handler, "mistral:7b").health_check()
    assert missing.status == "unavailable"
    assert missing.details["installed_models"] == ["llama3.2:latest"]
    assert "ollama pull mistral:7b" in (missing.recovery or "")


async def test_bare_model_name_matches_latest_tag() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return {
            "/api/version": httpx.Response(200, json={"version": "1"}),
            "/api/tags": httpx.Response(200, json=tags("llama3.2:latest")),
            "/api/ps": httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]}),
        }[request.url.path]

    health = await make(handler, "llama3.2").health_check()
    assert health.status == "ready"
    assert health.details["loaded_in_memory"] is True


def test_remote_ollama_is_not_reported_as_local() -> None:
    provider = OllamaProvider("http://192.168.1.20:11434", "m")
    caps = provider.capabilities()
    assert caps.locality == "network"
    assert caps.data_sent
