"""Ollama adapter (local LLM runtime).

Uses Ollama's HTTP API: /api/chat (NDJSON streaming), /api/tags, /api/show, /api/ps.
Cancellation: closing the streaming response makes Ollama stop generating.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import is_loopback_host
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

NAME = "ollama"
START_HINT = "Start Ollama (open the Ollama app, or run `ollama serve`), then retry."


class OllamaProvider:
    name = NAME

    def __init__(
        self,
        base_url: str,
        model: str,
        keep_alive: str = "10m",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.keep_alive = keep_alive
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(connect=3.0, read=None, write=10.0, pool=5.0),
            transport=transport,
        )
        self._model_capabilities: list[str] | None = None

    @property
    def locality(self) -> str:
        return "local" if is_loopback_host(urlparse(self.base_url).hostname) else "network"

    def capabilities(self) -> ProviderCapabilities:
        limitations = ["Response quality and speed depend on the selected model and available memory."]
        if self.locality != "local":
            limitations.append(f"Ollama is configured at {self.base_url}, which is not this machine.")
        return ProviderCapabilities(
            kind="llm",
            provider=NAME,
            display_name="Ollama",
            locality="local" if self.locality == "local" else "network",
            model=self.model,
            streaming_output=True,
            structured_output=True,
            languages=["multilingual (model dependent)"],
            data_sent=[] if self.locality == "local" else ["transcripts and prompts to your Ollama host"],
            limitations=limitations,
        )

    # --- discovery -------------------------------------------------------------------

    async def list_models(self) -> list[dict[str, Any]]:
        response = await self._request("GET", "/api/tags")
        models = response.json().get("models", [])
        # Embedding-only models (e.g. nomic-embed-text) cannot hold a conversation. Older Ollama
        # versions omit `capabilities`; those models are listed.
        chat_models = [m for m in models if "completion" in (m.get("capabilities") or ["completion"])]
        return [
            {
                "name": m.get("name"),
                "size_bytes": m.get("size"),
                "parameter_size": (m.get("details") or {}).get("parameter_size"),
                "quantization": (m.get("details") or {}).get("quantization_level"),
                "family": (m.get("details") or {}).get("family"),
                "modified_at": m.get("modified_at"),
            }
            for m in chat_models
        ]

    async def _installed_but_not_chat(self) -> bool:
        try:
            response = await self._request("GET", "/api/tags")
        except ProviderError:
            return False
        for m in response.json().get("models", []):
            if m.get("name") in (self.model, f"{self.model}:latest"):
                return "completion" not in (m.get("capabilities") or ["completion"])
        return False

    async def loaded_models(self) -> list[str]:
        response = await self._request("GET", "/api/ps")
        return [m.get("name", "") for m in response.json().get("models", [])]

    async def _ensure_model_capabilities(self) -> list[str]:
        if self._model_capabilities is None:
            try:
                response = await self._request("POST", "/api/show", json={"model": self.model})
                self._model_capabilities = list(response.json().get("capabilities") or [])
            except ProviderError:
                self._model_capabilities = []
        return self._model_capabilities

    async def health_check(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            version = (await self._request("GET", "/api/version")).json().get("version")
            models = await self.list_models()
        except ProviderError as exc:
            return ProviderHealth(status="unavailable", message=exc.message, recovery=exc.recovery)
        latency = (time.perf_counter() - started) * 1000
        names = [m["name"] for m in models]
        match = next((m for m in models if m["name"] == self.model), None)
        if match is None and ":" not in self.model:
            match = next((m for m in models if m["name"] == f"{self.model}:latest"), None)
        if match is None:
            installed_any = await self._installed_but_not_chat()
            if installed_any:
                return ProviderHealth(
                    status="unavailable",
                    message=f"'{self.model}' is installed, but it is not a chat model (it cannot hold a conversation).",
                    recovery="Choose a chat model such as llama3.2 in Settings → AI providers.",
                    latency_ms=latency,
                    details={"version": version, "installed_models": names},
                )
            return ProviderHealth(
                status="unavailable",
                message=f"The model '{self.model}' is not installed in Ollama.",
                recovery=(
                    f"Install it with `ollama pull {self.model}`, or choose one of the installed models."
                    if names
                    else f"Install a model, for example `ollama pull {self.model}`."
                ),
                latency_ms=latency,
                details={"version": version, "installed_models": names},
            )
        try:
            loaded = await self.loaded_models()
        except ProviderError:
            loaded = []
        return ProviderHealth(
            status="ready",
            message=f"Ollama {version} is running with {match['name']}.",
            latency_ms=latency,
            details={
                "version": version,
                "model": match,
                "installed_models": names,
                "loaded_in_memory": match["name"] in loaded,
            },
        )

    # --- generation -------------------------------------------------------------------

    async def _payload(
        self, messages: list[ChatMessage], options: GenerationOptions, stream: bool
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
            "keep_alive": self.keep_alive,
            "options": {"temperature": options.temperature, "num_predict": options.max_tokens},
        }
        if options.stop:
            payload["options"]["stop"] = options.stop
        if options.json_schema is not None:
            payload["format"] = options.json_schema
        # Reasoning models would otherwise spend seconds "thinking" before speaking.
        if "thinking" in await self._ensure_model_capabilities():
            payload["think"] = False
        return payload

    async def generate(self, messages: list[ChatMessage], options: GenerationOptions) -> GenerationResult:
        text_parts: list[str] = []
        result: GenerationResult | None = None
        async for event in self.stream(messages, options):
            if isinstance(event, LlmDelta):
                text_parts.append(event.text)
            else:
                result = event.result
        if result is None:  # pragma: no cover - stream always ends with LlmDone
            raise ProviderError("Ollama ended without a result.", code="bad_response", provider=NAME)
        return result

    async def stream(
        self, messages: list[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[LlmStreamEvent]:
        payload = await self._payload(messages, options, stream=True)
        started = time.perf_counter()
        first_token_ms: float | None = None
        parts: list[str] = []
        try:
            async with asyncio.timeout(options.total_timeout_s):
                async with self._client.stream("POST", "/api/chat", json=payload) as response:
                    if response.status_code != 200:
                        body = (await response.aread()).decode("utf-8", "replace")
                        raise self._http_error(response.status_code, body)
                    lines = response.aiter_lines()
                    while True:
                        try:
                            if first_token_ms is None:
                                line = await asyncio.wait_for(anext(lines), options.first_token_timeout_s)
                            else:
                                line = await anext(lines)
                        except StopAsyncIteration:
                            break
                        if not line.strip():
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise ProviderError(
                                "Ollama returned malformed data.", code="bad_response", provider=NAME
                            ) from exc
                        if chunk.get("error"):
                            raise ProviderError(
                                f"Ollama error: {chunk['error']}", code="generation_failed", provider=NAME
                            )
                        delta = (chunk.get("message") or {}).get("content") or ""
                        if delta:
                            if first_token_ms is None:
                                first_token_ms = (time.perf_counter() - started) * 1000
                            parts.append(delta)
                            yield LlmDelta(delta)
                        if chunk.get("done"):
                            yield LlmDone(
                                GenerationResult(
                                    text="".join(parts),
                                    model=chunk.get("model") or self.model,
                                    finish_reason=chunk.get("done_reason"),
                                    prompt_tokens=chunk.get("prompt_eval_count"),
                                    completion_tokens=chunk.get("eval_count"),
                                    first_token_ms=first_token_ms,
                                    total_ms=(time.perf_counter() - started) * 1000,
                                    load_ms=(chunk.get("load_duration") or 0) / 1e6 or None,
                                )
                            )
                            return
        except TimeoutError as exc:
            stage = "first response" if first_token_ms is None else "response"
            raise ProviderError(
                f"The language model took too long to produce a {stage}.",
                code="timeout",
                provider=NAME,
                retryable=True,
                recovery="Retry. If this keeps happening, choose a smaller model in Settings.",
            ) from exc
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Cannot reach Ollama at {self.base_url}.",
                code="unreachable",
                provider=NAME,
                retryable=True,
                recovery=START_HINT,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "The connection to Ollama failed during generation.",
                code="connection_failed",
                provider=NAME,
                retryable=True,
                recovery=START_HINT,
            ) from exc
        raise ProviderError(
            "Ollama closed the stream before finishing.", code="incomplete", provider=NAME, retryable=True
        )

    # --- helpers ------------------------------------------------------------------------

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await self._client.request(method, path, timeout=10.0, **kwargs)
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Cannot reach Ollama at {self.base_url}.",
                code="unreachable",
                provider=NAME,
                retryable=True,
                recovery=START_HINT,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Ollama request failed: {type(exc).__name__}.",
                code="connection_failed",
                provider=NAME,
                retryable=True,
                recovery=START_HINT,
            ) from exc
        if response.status_code != 200:
            raise self._http_error(response.status_code, response.text)
        return response

    def _http_error(self, status: int, body: str) -> ProviderError:
        try:
            detail = json.loads(body).get("error", body)
        except (json.JSONDecodeError, AttributeError):
            detail = body
        detail = str(detail)[:300]
        if status == 404 or "not found" in detail.lower():
            return ProviderError(
                f"The model '{self.model}' is not installed in Ollama.",
                code="model_not_found",
                provider=NAME,
                recovery=f"Run `ollama pull {self.model}` or select an installed model in Settings.",
            )
        return ProviderError(
            f"Ollama returned HTTP {status}: {detail}",
            code="http_error",
            provider=NAME,
            retryable=status >= 500,
        )

    async def aclose(self) -> None:
        await self._client.aclose()
