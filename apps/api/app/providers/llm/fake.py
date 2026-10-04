"""Deterministic fake LLM for automated tests (never used for real practice)."""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from collections.abc import AsyncIterator, Callable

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

NAME = "fake"


def _default_reply(messages: list[ChatMessage]) -> str:
    last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
    words = last_user.split()
    echo = " ".join(words[:8])
    return f"Thanks for sharing that. You mentioned {echo}. What would you like to talk about next?"


class FakeLanguageModel:
    name = NAME

    def __init__(
        self,
        replies: list[str] | None = None,
        json_reply: Callable[[list[ChatMessage]], dict[str, object]] | None = None,
        token_delay_s: float = 0.0,
        fail_with: ProviderError | None = None,
    ) -> None:
        self.replies: deque[str] = deque(replies or [])
        self.json_reply = json_reply
        self.token_delay_s = token_delay_s
        self.fail_with = fail_with
        self.calls: list[list[ChatMessage]] = []
        self.cancelled = 0

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="llm",
            provider=NAME,
            display_name="Test provider (fake LLM)",
            locality="test",
            model="fake-llm",
            streaming_output=True,
            structured_output=True,
            languages=["en"],
            limitations=["Deterministic test double. Not a real language model."],
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(status="ready", message="Fake LLM is ready (test mode).")

    def _reply_for(self, messages: list[ChatMessage], options: GenerationOptions) -> str:
        if options.json_schema is not None:
            payload = self.json_reply(messages) if self.json_reply else {"summary": "", "items": []}
            return json.dumps(payload)
        if self.replies:
            return self.replies.popleft()
        return _default_reply(messages)

    async def generate(self, messages: list[ChatMessage], options: GenerationOptions) -> GenerationResult:
        text = ""
        result: GenerationResult | None = None
        async for event in self.stream(messages, options):
            if isinstance(event, LlmDelta):
                text += event.text
            else:
                result = event.result
        assert result is not None
        return result

    async def stream(
        self, messages: list[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[LlmStreamEvent]:
        self.calls.append(list(messages))
        if self.fail_with is not None:
            raise self.fail_with
        started = time.perf_counter()
        reply = self._reply_for(messages, options)
        tokens = reply.split(" ")
        first_ms: float | None = None
        try:
            for index, token in enumerate(tokens):
                if self.token_delay_s:
                    await asyncio.sleep(self.token_delay_s)
                if first_ms is None:
                    first_ms = (time.perf_counter() - started) * 1000
                yield LlmDelta(token if index == 0 else f" {token}")
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        yield LlmDone(
            GenerationResult(
                text=reply,
                model="fake-llm",
                finish_reason="stop",
                completion_tokens=len(tokens),
                first_token_ms=first_ms,
                total_ms=(time.perf_counter() - started) * 1000,
            )
        )

    async def aclose(self) -> None:
        return None
