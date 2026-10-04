"""Optional cloud adapters, tested against mocked HTTP (no network, no API keys)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from anthropic import DefaultAsyncHttpxClient

from app.core.credentials import StaticCredentials
from app.core.errors import ForbiddenError
from app.feedback.evaluator import COACHING_SCHEMA
from app.providers.base import (
    AudioInput,
    ChatMessage,
    GenerationOptions,
    LlmDelta,
    LlmDone,
    ProviderError,
    SpeechOptions,
    TranscriptionOptions,
)
from app.providers.cloud_speech import OpenAISpeechToText, OpenAITextToSpeech
from app.providers.llm.anthropic import FALLBACK_BETA, AnthropicProvider
from app.providers.llm.openai_compatible import OpenAICompatibleProvider
from app.providers.registry import ProviderRegistry, Selection
from app.providers.schema_tools import to_strict_json_schema
from tests.conftest import make_settings, tone_pcm
from tests.test_registry import MemoryConsents, MemorySelections

MESSAGES = [
    ChatMessage(role="system", content="You are Sam."),
    ChatMessage(role="assistant", content="Hi! How are you?"),
    ChatMessage(role="user", content="Good, thanks."),
]


def sse(*events: dict[str, Any]) -> bytes:
    return b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events)


def anthropic_stream(text_parts: list[str], stop_reason: str = "end_turn") -> bytes:
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 12, "output_tokens": 1},
            },
        },
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    ]
    events += [
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}
        for t in text_parts
    ]
    events += [
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 9},
        },
        {"type": "message_stop"},
    ]
    return sse(*events)


def anthropic_provider(handler: Any) -> AnthropicProvider:
    client = DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return AnthropicProvider("sk-ant-test-key-0000000000", "claude-opus-5-5", http_client=client)


async def test_anthropic_streams_with_current_request_shape() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta")
        return httpx2.Response(
            200, content=anthropic_stream(["Doing ", "well!"]), headers={"content-type": "text/event-stream"}
        )

    provider = anthropic_provider(handler)
    events = [e async for e in provider.stream(MESSAGES, GenerationOptions(max_tokens=200, stop=["\nUser:"]))]
    assert [e.text for e in events if isinstance(e, LlmDelta)] == ["Doing ", "well!"]
    done = events[-1]
    assert isinstance(done, LlmDone)
    assert done.result.text == "Doing well!"
    assert done.result.completion_tokens == 9
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default"
    assert FALLBACK_BETA in seen["beta"]
    assert body["output_config"] == {"effort": "low"}
    assert "temperature" not in body
    assert body["system"] == "You are Sam."
    assert body["messages"][0]["role"] == "user"  # conversation must open with a user turn
    assert body["stop_sequences"] == ["\nUser:"]
    await provider.aclose()


async def test_anthropic_structured_output_uses_strict_schema() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        return httpx2.Response(
            200, content=anthropic_stream(['{"items": []}']), headers={"content-type": "text/event-stream"}
        )

    provider = anthropic_provider(handler)
    result = await provider.generate(MESSAGES, GenerationOptions(json_schema=COACHING_SCHEMA))
    assert result.text == '{"items": []}'
    output = seen["body"]["output_config"]
    assert output["effort"] == "medium"
    assert output["format"]["type"] == "json_schema"
    assert "$defs" not in json.dumps(output["format"]["schema"])
    await provider.aclose()


async def test_anthropic_refusal_is_reported() -> None:
    provider = anthropic_provider(
        lambda r: httpx2.Response(
            200, content=anthropic_stream([], "refusal"), headers={"content-type": "text/event-stream"}
        )
    )
    with pytest.raises(ProviderError) as exc:
        await provider.generate(MESSAGES, GenerationOptions())
    assert exc.value.code == "refusal"
    await provider.aclose()


async def test_anthropic_auth_error_is_actionable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            401,
            json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}},
        )

    provider = anthropic_provider(handler)
    with pytest.raises(ProviderError) as exc:
        await provider.generate(MESSAGES, GenerationOptions())
    assert exc.value.code == "auth_failed"
    assert "ANTHROPIC_API_KEY" in (exc.value.recovery or "")
    health = await provider.health_check()
    assert health.status == "unavailable"
    await provider.aclose()


async def test_openai_compatible_streams_and_requests_json_schema() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        lines = [
            'data: {"choices":[{"delta":{"content":"Hello"}}]}',
            'data: {"choices":[{"delta":{"content":" there"},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ]
        return httpx.Response(200, content=("\n\n".join(lines) + "\n\n").encode())

    provider = OpenAICompatibleProvider(
        "https://api.example.com/v1", "sk-test", "gpt-test", transport=httpx.MockTransport(handler)
    )
    result = await provider.generate(MESSAGES, GenerationOptions(json_schema=COACHING_SCHEMA))
    assert result.text == "Hello there"
    assert result.finish_reason == "stop"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["response_format"]["json_schema"]["strict"] is True
    await provider.aclose()


async def test_openai_compatible_maps_errors() -> None:
    provider = OpenAICompatibleProvider(
        "https://api.example.com/v1",
        "sk-bad",
        "gpt-test",
        transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": "bad key"}})),
    )
    with pytest.raises(ProviderError) as exc:
        await provider.generate(MESSAGES, GenerationOptions())
    assert exc.value.code == "auth_failed"
    await provider.aclose()


async def test_openai_speech_round_trip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/audio/transcriptions"):
            assert b'name="file"; filename="turn.wav"' in request.content
            assert b"RIFF" in request.content
            return httpx.Response(200, json={"text": " Hello from the cloud. "})
        assert json.loads(request.content)["response_format"] == "pcm"
        return httpx.Response(200, content=b"\x01\x00" * 2400)

    transport = httpx.MockTransport(handler)
    stt = OpenAISpeechToText(
        "https://api.example.com/v1", "sk-test", "gpt-4o-mini-transcribe", transport=transport
    )
    result = await stt.transcribe(AudioInput(tone_pcm(1)), TranscriptionOptions(language="en"))
    assert result.text == "Hello from the cloud."
    assert result.speech_span_ms is None  # no timings → speaking pace is not claimed
    tts = OpenAITextToSpeech(
        "https://api.example.com/v1", "sk-test", "gpt-4o-mini-tts", "alloy", transport=transport
    )
    audio = await tts.synthesize("Hi", None, SpeechOptions())
    assert audio.sample_rate == 24_000
    assert audio.duration_ms == 100
    await stt.aclose()
    await tts.aclose()


def test_strict_schema_inlines_refs_and_closes_objects() -> None:
    strict = to_strict_json_schema(COACHING_SCHEMA)
    text = json.dumps(strict)
    assert "$ref" not in text and "$defs" not in text and "maxLength" not in text

    def check(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)

    check(strict)


def _registry(tmp_path: Path, **overrides: Any) -> ProviderRegistry:
    settings = make_settings(tmp_path, **overrides)
    return ProviderRegistry(
        settings,
        MemorySelections(),
        MemoryConsents(),
        StaticCredentials(
            {"ANTHROPIC_API_KEY": "sk-ant-test-key-0000000000", "OPENAI_API_KEY": "sk-test-0000000000000000"}
        ),
    )


def test_local_mode_never_offers_cloud_providers(tmp_path: Path) -> None:
    registry = _registry(
        tmp_path,
        enable_fake_providers=False,
        llm_provider="ollama",
        stt_provider="whisper_cpp",
        tts_provider="macos_say",
    )
    for kind in ("llm", "stt", "tts"):
        assert all(o.locality != "cloud" for o in registry.options(kind))  # type: ignore[arg-type]
    privacy = registry.privacy()
    assert privacy.level == "local"
    assert all(flow.data_sent == [] for flow in privacy.flows)


async def test_local_mode_refuses_cloud_selection_even_with_keys(tmp_path: Path) -> None:
    registry = _registry(tmp_path, cloud_llm_provider="anthropic")
    with pytest.raises(ForbiddenError, match="AI_MODE=local"):
        await registry.select("llm", Selection("anthropic"), confirm_data_transmission=True)


async def test_hybrid_mode_requires_enablement_and_consent(tmp_path: Path) -> None:
    not_enabled = _registry(tmp_path, ai_mode="hybrid")
    option = next(o for o in not_enabled.options("llm") if o.provider == "anthropic")
    assert not option.available and "CLOUD_LLM_PROVIDER=anthropic" in (option.unavailable_reason or "")

    registry = _registry(
        tmp_path, ai_mode="hybrid", cloud_llm_provider="anthropic", cloud_tts_provider="openai"
    )
    with pytest.raises(ForbiddenError) as exc:
        await registry.select("llm", Selection("anthropic"), confirm_data_transmission=False)
    assert exc.value.code == "consent_required"
    await registry.select("llm", Selection("anthropic"), confirm_data_transmission=True)
    llm = registry.llm()
    assert isinstance(llm, AnthropicProvider)
    assert llm.capabilities().locality == "cloud"
    assert registry.privacy().level == "cloud"
    await registry.aclose()
