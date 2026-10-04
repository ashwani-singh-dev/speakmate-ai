"""OpenAI-compatible Chat Completions adapter (optional cloud provider).

Works with OpenAI and services exposing the same `/chat/completions` streaming API.
Treated as a cloud provider: requires AI_MODE=hybrid, OPENAI_API_KEY and consent.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.providers.base import (
    ChatMessage,
    GenerationOptions,
    GenerationResult,
    LlmDelta,
    LlmDone,
    LlmStreamEvent,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
)
from app.providers.schema_tools import to_strict_json_schema

NAME = "openai_compatible"
KEY_HINT = "Check OPENAI_API_KEY in Settings → Cloud credentials."


def http_error(provider: str, status: int, body: str) -> ProviderError:
    detail = body[:200]
    with contextlib.suppress(json.JSONDecodeError, AttributeError):
        detail = str(json.loads(body).get("error", {}).get("message", detail))[:200]
    if status == 401:
        return ProviderError(
            "The API key was rejected.", code="auth_failed", provider=provider, recovery=KEY_HINT
        )
    if status == 404:
        return ProviderError(f"Not found: {detail}", code="model_not_found", provider=provider)
    if status == 429:
        return ProviderError(
            "Rate limit or quota reached.",
            code="rate_limited",
            provider=provider,
            retryable=True,
            recovery="Wait a moment, or check your plan's quota.",
        )
    return ProviderError(
        f"HTTP {status}: {detail}", code="http_error", provider=provider, retryable=status >= 500
    )


class OpenAICompatibleProvider:
    name = NAME

    def __init__(
        self, base_url: str, api_key: str, model: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(connect=5.0, read=None, write=15.0, pool=5.0),
            transport=transport,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="llm",
            provider=NAME,
            display_name="OpenAI-compatible API",
            locality="cloud",
            model=self.model,
            streaming_output=True,
            structured_output=True,
            languages=["multilingual"],
            data_sent=["conversation transcripts", "scenario and coaching prompts"],
            limitations=[f"Sends conversation text to {self.base_url}. Usage may be billed by the provider."],
        )

    async def health_check(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            response = await self._client.get("/models", timeout=10.0)
        except httpx.HTTPError:
            return ProviderHealth(
                status="unavailable",
                message=f"Cannot reach {self.base_url}.",
                recovery="Check your internet connection and OPENAI_BASE_URL.",
            )
        if response.status_code != 200:
            error = http_error(NAME, response.status_code, response.text)
            return ProviderHealth(status="unavailable", message=error.message, recovery=error.recovery)
        return ProviderHealth(
            status="ready",
            message=f"{self.base_url} reachable; model {self.model}.",
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    async def generate(self, messages: list[ChatMessage], options: GenerationOptions) -> GenerationResult:
        result: GenerationResult | None = None
        async for event in self.stream(messages, options):
            if isinstance(event, LlmDone):
                result = event.result
        assert result is not None
        return result

    async def stream(
        self, messages: list[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[LlmStreamEvent]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": True,
            "max_tokens": options.max_tokens,
            "temperature": options.temperature,
        }
        if options.stop:
            payload["stop"] = options.stop[:4]
        if options.json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "coaching",
                    "strict": True,
                    "schema": to_strict_json_schema(options.json_schema),
                },
            }
        started = time.perf_counter()
        first_token_ms: float | None = None
        parts: list[str] = []
        finish: str | None = None
        try:
            async with asyncio.timeout(options.total_timeout_s):
                async with self._client.stream("POST", "/chat/completions", json=payload) as response:
                    if response.status_code != 200:
                        raise http_error(
                            NAME, response.status_code, (await response.aread()).decode("utf-8", "replace")
                        )
                    lines = response.aiter_lines()
                    while True:
                        try:
                            if first_token_ms is None:
                                line = await asyncio.wait_for(anext(lines), options.first_token_timeout_s)
                            else:
                                line = await anext(lines)
                        except StopAsyncIteration:
                            break
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        chunk = json.loads(data)
                        choice = (chunk.get("choices") or [{}])[0]
                        delta = (choice.get("delta") or {}).get("content") or ""
                        finish = choice.get("finish_reason") or finish
                        if delta:
                            if first_token_ms is None:
                                first_token_ms = (time.perf_counter() - started) * 1000
                            parts.append(delta)
                            yield LlmDelta(delta)
        except TimeoutError as exc:
            raise ProviderError(
                "The model took too long to respond.", code="timeout", provider=NAME, retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Cannot reach {self.base_url}.", code="unreachable", provider=NAME, retryable=True
            ) from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(
                "The provider returned malformed data.", code="bad_response", provider=NAME
            ) from exc
        yield LlmDone(
            GenerationResult(
                text="".join(parts),
                model=self.model,
                finish_reason=finish,
                first_token_ms=first_token_ms,
                total_ms=(time.perf_counter() - started) * 1000,
            )
        )

    async def aclose(self) -> None:
        await self._client.aclose()
