"""Anthropic Claude adapter (optional cloud provider).

Uses the official `anthropic` SDK (install with `uv sync --extra cloud`). Only
constructed when AI_MODE=hybrid, ANTHROPIC_API_KEY is configured and the user has
consented to sending conversation text to Anthropic.

Request shape follows the current Messages API:
* conversation turns use `output_config.effort = "low"` (latency-sensitive chat);
  coaching (structured JSON) uses `"medium"`;
* no sampling parameters (current models reject `temperature`);
* server-side refusal fallback is enabled by default (`fallbacks="default"`), and a
  final `stop_reason == "refusal"` is surfaced as a clear error.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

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

NAME = "anthropic"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
KEY_HINT = "Check ANTHROPIC_API_KEY in Settings → Cloud credentials."


def anthropic_installed() -> bool:
    import importlib.util

    return importlib.util.find_spec("anthropic") is not None


class AnthropicProvider:
    name = NAME

    def __init__(self, api_key: str, model: str, *, http_client: Any = None) -> None:
        import anthropic

        self._sdk = anthropic
        self.model = model
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=2, timeout=60.0, http_client=http_client
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="llm",
            provider=NAME,
            display_name="Anthropic Claude",
            locality="cloud",
            model=self.model,
            streaming_output=True,
            structured_output=True,
            languages=["multilingual"],
            data_sent=["conversation transcripts", "scenario and coaching prompts"],
            limitations=[
                "Requires an internet connection and an Anthropic API key; usage is billed by Anthropic.",
                "Conversation text is sent to Anthropic and handled under its data policies.",
            ],
        )

    async def health_check(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            await self._client.models.retrieve(self.model)
        except Exception as exc:
            error = self._map_error(exc)
            return ProviderHealth(status="unavailable", message=error.message, recovery=error.recovery)
        return ProviderHealth(
            status="ready",
            message=f"Anthropic API reachable; {self.model} is available.",
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    @staticmethod
    def _split(messages: list[ChatMessage]) -> tuple[str, list[dict[str, str]]]:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        # The Messages API expects the conversation to start with a user turn.
        if not turns or turns[0]["role"] != "user":
            turns.insert(0, {"role": "user", "content": "(The conversation begins.)"})
        return system, turns

    def _request(self, messages: list[ChatMessage], options: GenerationOptions) -> dict[str, Any]:
        system, turns = self._split(messages)
        output_config: dict[str, Any] = {"effort": "medium" if options.json_schema is not None else "low"}
        if options.json_schema is not None:
            output_config["format"] = {
                "type": "json_schema",
                "schema": to_strict_json_schema(options.json_schema),
            }
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max(options.max_tokens, 1024),
            "system": system,
            "messages": turns,
            "output_config": output_config,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if options.stop:
            request["stop_sequences"] = [s for s in options.stop if s.strip()][:4]
        return request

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
        started = time.perf_counter()
        first_token_ms: float | None = None
        parts: list[str] = []
        try:
            async with asyncio.timeout(options.total_timeout_s):
                async with self._client.beta.messages.stream(**self._request(messages, options)) as stream:
                    texts = stream.text_stream.__aiter__()
                    while True:
                        try:
                            if first_token_ms is None:
                                text = await asyncio.wait_for(anext(texts), options.first_token_timeout_s)
                            else:
                                text = await anext(texts)
                        except StopAsyncIteration:
                            break
                        if not text:
                            continue
                        if first_token_ms is None:
                            first_token_ms = (time.perf_counter() - started) * 1000
                        parts.append(text)
                        yield LlmDelta(text)
                    final = await stream.get_final_message()
        except TimeoutError as exc:
            raise ProviderError(
                "Claude took too long to respond.",
                code="timeout",
                provider=NAME,
                retryable=True,
                recovery="Retry, or switch back to the local model in Settings.",
            ) from exc
        except ProviderError:
            raise
        except Exception as exc:
            raise self._map_error(exc) from exc

        if final.stop_reason == "refusal":
            raise ProviderError(
                "Claude declined to continue this conversation.",
                code="refusal",
                provider=NAME,
                recovery="Rephrase or try a different scenario, or switch to the local model.",
            )
        usage = getattr(final, "usage", None)
        yield LlmDone(
            GenerationResult(
                text="".join(parts),
                model=getattr(final, "model", self.model),
                finish_reason="length" if final.stop_reason == "max_tokens" else final.stop_reason,
                prompt_tokens=getattr(usage, "input_tokens", None),
                completion_tokens=getattr(usage, "output_tokens", None),
                first_token_ms=first_token_ms,
                total_ms=(time.perf_counter() - started) * 1000,
            )
        )

    def _map_error(self, exc: Exception) -> ProviderError:
        sdk = self._sdk
        if isinstance(exc, sdk.AuthenticationError):
            return ProviderError(
                "Anthropic rejected the API key.", code="auth_failed", provider=NAME, recovery=KEY_HINT
            )
        if isinstance(exc, sdk.PermissionDeniedError):
            return ProviderError(
                "This API key cannot use the selected model.",
                code="permission_denied",
                provider=NAME,
                recovery=KEY_HINT,
            )
        if isinstance(exc, sdk.NotFoundError):
            return ProviderError(
                f"The model '{self.model}' was not found.",
                code="model_not_found",
                provider=NAME,
                recovery="Set ANTHROPIC_MODEL to a current model ID, e.g. claude-opus-5-5.",
            )
        if isinstance(exc, sdk.RateLimitError):
            return ProviderError(
                "Anthropic rate limit reached.",
                code="rate_limited",
                provider=NAME,
                retryable=True,
                recovery="Wait a moment and retry.",
            )
        if isinstance(exc, sdk.BadRequestError):
            return ProviderError(
                f"Anthropic rejected the request: {getattr(exc, 'message', exc)}"[:300],
                code="bad_request",
                provider=NAME,
            )
        if isinstance(exc, sdk.APIStatusError):
            return ProviderError(
                f"Anthropic returned HTTP {exc.status_code}.",
                code="http_error",
                provider=NAME,
                retryable=exc.status_code >= 500,
            )
        if isinstance(exc, sdk.APIConnectionError):
            return ProviderError(
                "Cannot reach the Anthropic API.",
                code="unreachable",
                provider=NAME,
                retryable=True,
                recovery="Check your internet connection, or switch to the local model.",
            )
        return ProviderError(f"Anthropic request failed: {type(exc).__name__}", code="failed", provider=NAME)

    async def aclose(self) -> None:
        await self._client.close()
