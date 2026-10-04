"""LiveSession — one live conversation over a WebSocket.

Pipeline per user turn:
  capture (bounded PCM) → silence check → STT → transcript validation → persist
  → bounded context → streamed LLM → sanitise + sentence chunking
  → TTS per sentence (concurrently with generation) → audio chunks → client playback

Guarantees:
* One pipeline task at a time; starting a new turn while busy is rejected unless it
  is an explicit barge-in, which cancels the in-flight response first.
* A single writer task sends events in order and drops audio chunks that belong to
  a response that is no longer active, so stale audio is never sent.
* `SPEAKING` is entered only when the client reports that playback actually began.
* Captured audio is released as soon as it is transcribed (or the turn is abandoned).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, TypeAdapter, ValidationError

from app.conversation.context import build_messages
from app.conversation.prompts import PromptInputs, build_system_prompt
from app.conversation.state_machine import (
    CAN_START_LISTENING,
    ConversationState,
    InvalidTransition,
    StateMachine,
)
from app.conversation.text import SentenceChunker, find_foreign_speaker, sanitize_for_speech
from app.core.config import Settings
from app.core.logging import sensitive
from app.providers.audio.pcm import AudioValidationError, analyse, clean_transcript, validate_pcm
from app.providers.base import (
    AudioInput,
    ChatMessage,
    GenerationOptions,
    GenerationResult,
    LlmDelta,
    ProviderError,
    SpeechOptions,
    TextToSpeechProvider,
    TranscriptionOptions,
)
from app.providers.registry import ProviderRegistry
from app.schemas import realtime as rt
from app.schemas.sessions import SessionDetail, TurnOut
from app.services.sessions import SessionService

logger = logging.getLogger(__name__)
S = ConversationState
_client_event: TypeAdapter[Any] = TypeAdapter(rt.ClientEvent)
_STOP_SEQUENCES = ["\nUser:", "\nYou:", "\nHuman:", "User:"]
SENTENCE_END_CHARS = (".", "!", "?", "…", '"', "”")
OPENING_INSTRUCTION = "(The conversation is starting now. Open it in character with a natural greeting.)"
_PLAYBACK_GRACE_S = 5.0
_TICK_S = 5.0


def _short_id() -> str:
    return secrets.token_hex(8)


@dataclass
class Capture:
    turn_id: str
    started: float
    interrupt: bool
    buffer: bytearray = field(default_factory=bytearray)


@dataclass
class ActiveResponse:
    id: str
    in_reply_to: str | None
    speech_end: float
    voice: bool
    sentences: list[str] = field(default_factory=list)
    chunks_sent: int = 0
    audio_ms_sent: int = 0
    audio_done: bool = False
    playback_started: bool = False
    playback_finished: bool = False
    cancelled: bool = False
    persisted_turn: TurnOut | None = None
    first_audio_at: float | None = None
    tts_first_ms: float | None = None
    voice_failed: bool = False


@dataclass
class FailedStage:
    stage: str  # stt | llm
    client_turn_id: str | None = None
    pcm: bytes | None = None
    capture_ms: int | None = None
    user_turn: TurnOut | None = None


@dataclass
class LiveDeps:
    settings: Settings
    registry: ProviderRegistry
    sessions: SessionService
    finalize_session: Callable[[str, str], Awaitable[None]]
    user_name: str | None = None


class LiveSession:
    def __init__(
        self,
        session: SessionDetail,
        scenario_snapshot: dict[str, Any],
        deps: LiveDeps,
        send_json: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        self.session = session
        self.session_id = session.id
        self._scenario_snapshot = scenario_snapshot
        self.deps = deps
        self.settings = deps.settings
        self._send_json = send_json
        self.sm = StateMachine(S.IDLE)
        self.capture: Capture | None = None
        self.response: ActiveResponse | None = None
        self.pipeline: asyncio.Task[None] | None = None
        self.failed: FailedStage | None = None
        self.voice_enabled = session.settings.voice_enabled and deps.registry.tts() is not None
        self.closed = False
        self._closing = False
        self._send_failed = False
        self._outbox: asyncio.Queue[BaseModel | None] = asyncio.Queue(maxsize=512)
        self._writer: asyncio.Task[None] | None = None
        self._ticker: asyncio.Task[None] | None = None
        self._playback_timer: asyncio.TimerHandle | None = None
        self._active_since: float | None = None
        self._unsaved_active = 0.0
        self._time_notice_sent = False
        self._seen_turn_ids: set[str] = set()
        self._strict = self.settings.app_env == "test"
        has_turns = bool(session.turns)
        self.awaiting_begin = session.scenario.who_starts == "ai" and not has_turns
        self.system_prompt = build_system_prompt(
            PromptInputs(
                scenario=scenario_snapshot,
                style=session.settings.style,
                difficulty=session.settings.difficulty,
                language=session.settings.language,
                user_name=deps.user_name,
            )
        )

    # ------------------------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------------------------

    async def start(self) -> None:
        self._writer = asyncio.create_task(self._write_loop(), name=f"live-writer-{self.session_id}")
        self._ticker = asyncio.create_task(self._tick_loop(), name=f"live-ticker-{self.session_id}")
        self.sm.transition(S.READY)
        self._clock_start()
        stt_caps = self.deps.registry.stt().capabilities()
        llm_caps = self.deps.registry.llm().capabilities()
        await self._send(
            rt.SessionSnapshot(
                session=self.session,
                state=self.sm.state.value,
                awaiting_begin=self.awaiting_begin,
                voice_enabled=self.voice_enabled,
                capabilities=rt.LiveCapabilities(
                    voice_output=self.deps.registry.tts() is not None,
                    streaming_text=llm_caps.streaming_output,
                    partial_transcripts=stt_caps.streaming_input,
                    stt_languages=stt_caps.languages,
                ),
                limits=rt.LiveLimits(
                    max_turn_seconds=self.settings.max_turn_audio_seconds,
                    min_turn_ms=self.settings.min_turn_audio_ms,
                    max_text_chars=self.settings.max_text_input_chars,
                ),
            )
        )

    async def close(self, *, reason: str = "disconnected") -> None:
        """Connection closed without ending the session: stop work, keep it resumable.

        Idempotent, and safe to call after the socket has already failed.
        """
        if self._closing or self.sm.terminal:
            return
        self._closing = True
        await self._cancel_pipeline()
        self.capture = None
        self.failed = None
        self.response = None
        self._cancel_playback_timer()
        self._clock_stop()
        # Shielded: persisting the resumable state must finish even if this task is cancelled.
        with contextlib.suppress(Exception):
            await asyncio.shield(asyncio.to_thread(self._persist_interrupted))
        await self._shutdown_tasks()
        logger.info("live_session_closed", extra={"session_id": self.session_id, "reason": reason})

    def _persist_interrupted(self) -> None:
        # A session left before the user said anything has nothing to continue or review.
        if self.deps.sessions.user_turn_count(self.session_id) == 0:
            self.deps.sessions.delete_unused(self.session_id)
            return
        self._flush_active_time()
        self.deps.sessions.set_status(self.session_id, "interrupted")

    async def _shutdown_tasks(self) -> None:
        self.closed = True
        if self._ticker:
            self._ticker.cancel()
        if self._writer:
            with contextlib.suppress(asyncio.QueueFull):
                self._outbox.put_nowait(None)
            try:
                await asyncio.wait_for(self._writer, timeout=2)
            except (TimeoutError, asyncio.CancelledError):
                self._writer.cancel()

    async def end(self, reason: str = "user_ended") -> None:
        if self.sm.terminal or self._closing:
            return
        self._closing = True
        await self._cancel_pipeline()
        if self.response is not None:
            await self._finish_interrupted_response()
        self.capture = None
        self.failed = None
        self._cancel_playback_timer()
        self._clock_stop()
        await asyncio.to_thread(self._flush_active_time)
        self._set_state(S.COMPLETED, reason=reason)
        await self.deps.finalize_session(self.session_id, reason)
        await self._send(rt.SessionEnded(session_id=self.session_id, status="completed"))
        await self._shutdown_tasks()

    # ------------------------------------------------------------------------------------
    # inbound
    # ------------------------------------------------------------------------------------

    async def handle_text(self, raw: str) -> None:
        if len(raw) > self.settings.max_text_input_chars * 4 + 1024:
            await self._protocol_error("message_too_large", "That message is too large.")
            return
        try:
            event = _client_event.validate_json(raw)
        except ValidationError:
            await self._protocol_error(
                "invalid_message", "The app sent a message the server did not understand."
            )
            return
        handler = getattr(self, "_on_" + event.type.replace(".", "_"), None)
        if handler is None:  # pragma: no cover - every event type has a handler
            return
        try:
            await handler(event)
        except InvalidTransition as exc:
            logger.warning("invalid_transition", extra={"session_id": self.session_id, "error": str(exc)})
            if self._strict:
                raise
            await self._protocol_error("invalid_state", "That action is not possible right now.")

    async def handle_binary(self, data: bytes) -> None:
        capture = self.capture
        if capture is None or self.sm.state != S.LISTENING:
            return  # late frames after commit/cancel are expected; ignore them
        remaining = self.settings.max_turn_audio_bytes - len(capture.buffer)
        if remaining <= 0:
            return
        capture.buffer.extend(data[:remaining])
        if len(capture.buffer) >= self.settings.max_turn_audio_bytes:
            await self._send(
                rt.SessionNotice(
                    kind="time_limit_reached",
                    message=f"Recording stopped at the {self.settings.max_turn_audio_seconds}-second limit.",
                )
            )
            await self._commit_capture(capture.turn_id)

    # --- handlers ------------------------------------------------------------------------

    async def _on_ping(self, _: rt.Ping) -> None:
        await self._send(rt.Pong())

    async def _on_session_begin(self, _: rt.SessionBegin) -> None:
        if not self.awaiting_begin or self.sm.state != S.READY:
            return
        self.awaiting_begin = False
        opening = self._scenario_snapshot.get("opening_line")
        self._start_pipeline(
            self.generate_assistant_turn(
                in_reply_to=None, scripted=opening or None, speech_end=time.perf_counter()
            )
        )

    async def _on_input_audio_start(self, event: rt.InputAudioStart) -> None:
        state = self.sm.state
        if state == S.PAUSED:
            await self._protocol_error("session_paused", "Resume the session before speaking.")
            return
        if state == S.LISTENING:
            return  # already capturing
        if state not in CAN_START_LISTENING:
            await self._protocol_error("busy", "Please wait — the previous turn is still being processed.")
            return
        if event.turn_id in self._seen_turn_ids:
            await self._protocol_error("duplicate_turn", "That turn was already submitted.")
            return
        if state in (S.THINKING, S.SPEAKING):
            if not event.interrupt:
                await self._protocol_error("busy", "The partner is replying. Interrupt to speak now.")
                return
            await self.cancel_generation(reason="barge_in", next_state=S.LISTENING)
        self.failed = None
        self.awaiting_begin = False
        self.capture = Capture(turn_id=event.turn_id, started=time.perf_counter(), interrupt=event.interrupt)
        if self.sm.state != S.LISTENING:
            self._set_state(S.LISTENING, turn_id=event.turn_id)

    async def _on_input_audio_commit(self, event: rt.InputAudioCommit) -> None:
        await self._commit_capture(event.turn_id)

    async def _commit_capture(self, turn_id: str) -> None:
        capture = self.capture
        if capture is None or capture.turn_id != turn_id or self.sm.state != S.LISTENING:
            return
        self.capture = None
        self._seen_turn_ids.add(turn_id)
        pcm = bytes(capture.buffer)
        capture.buffer.clear()
        capture_ms = int((time.perf_counter() - capture.started) * 1000)
        self._set_state(S.TRANSCRIBING, turn_id=turn_id)
        self._start_pipeline(self.process_user_turn(turn_id, pcm, capture_ms, speech_end=time.perf_counter()))

    async def _on_input_audio_cancel(self, event: rt.InputAudioCancel) -> None:
        if self.capture is not None and self.capture.turn_id == event.turn_id:
            self.capture = None
            if self.sm.state == S.LISTENING:
                self._set_state(S.READY, reason="capture_cancelled")

    async def _on_text_input(self, event: rt.TextInput) -> None:
        state = self.sm.state
        if state == S.PAUSED:
            await self._protocol_error("session_paused", "Resume the session before replying.")
            return
        if event.turn_id in self._seen_turn_ids:
            await self._protocol_error("duplicate_turn", "That reply was already sent.")
            return
        text = event.text.strip()
        if not text or len(text) > self.settings.max_text_input_chars:
            await self._protocol_error(
                "invalid_text",
                f"Replies must be between 1 and {self.settings.max_text_input_chars} characters.",
            )
            return
        if state in (S.THINKING, S.SPEAKING):
            await self.cancel_generation(reason="text_interrupt", next_state=S.READY)
        elif state in (S.LISTENING,):
            self.capture = None
            self._set_state(S.READY, reason="switched_to_text")
        elif state not in (S.READY, S.ERROR, S.INTERRUPTED):
            await self._protocol_error("busy", "Please wait — the previous turn is still being processed.")
            return
        self.failed = None
        self.awaiting_begin = False
        self._seen_turn_ids.add(event.turn_id)
        self._start_pipeline(self._process_text_turn(event.turn_id, text))

    async def _on_response_cancel(self, event: rt.ResponseCancel) -> None:
        response = self.response
        if response is None or (event.response_id and event.response_id != response.id):
            return
        await self.cancel_generation(reason="user_stopped", next_state=S.READY)

    async def _on_playback_started(self, event: rt.PlaybackStarted) -> None:
        response = self.response
        if response is None or response.id != event.response_id or response.cancelled:
            return
        response.playback_started = True
        if self.sm.state == S.THINKING:
            self._set_state(S.SPEAKING, response_id=response.id)

    async def _on_playback_finished(self, event: rt.PlaybackFinished) -> None:
        response = self.response
        if response is None or response.id != event.response_id:
            return
        response.playback_finished = True
        if response.audio_done:
            self._complete_response(reason="playback_finished")

    async def _on_turn_retry(self, _: rt.TurnRetry) -> None:
        failed = self.failed
        if self.sm.state != S.ERROR or failed is None:
            return
        self.failed = None
        if failed.stage == "stt" and failed.pcm is not None and failed.client_turn_id:
            self._start_pipeline(
                self.process_user_turn(
                    failed.client_turn_id, failed.pcm, failed.capture_ms or 0, speech_end=time.perf_counter()
                )
            )
        else:
            self._start_pipeline(
                self.generate_assistant_turn(in_reply_to=failed.user_turn, speech_end=time.perf_counter())
            )

    async def _on_error_dismiss(self, _: rt.ErrorDismiss) -> None:
        if self.sm.state == S.ERROR:
            self.failed = None
            self._set_state(S.READY, reason="error_dismissed")

    async def _on_session_pause(self, _: rt.SessionPause) -> None:
        state = self.sm.state
        if state in (S.PAUSED, S.COMPLETED):
            return
        if state in (S.THINKING, S.SPEAKING):
            await self.cancel_generation(reason="paused", next_state=S.PAUSED)
        elif state == S.TRANSCRIBING:
            await self._protocol_error("busy", "Wait for the transcript before pausing.")
            return
        else:
            self.capture = None
            self._set_state(S.PAUSED, reason="user_paused")
        self._clock_stop()
        await asyncio.to_thread(self._flush_active_time)
        await asyncio.to_thread(self.deps.sessions.set_status, self.session_id, "paused")

    async def _on_session_resume(self, _: rt.SessionResume) -> None:
        if self.sm.state != S.PAUSED:
            return
        self._set_state(S.READY, reason="resumed")
        self._clock_start()
        await asyncio.to_thread(self.deps.sessions.set_status, self.session_id, "active")

    async def _on_session_end(self, event: rt.SessionEnd) -> None:
        await self.end(event.reason)

    async def _on_session_update(self, event: rt.SessionUpdate) -> None:
        if event.voice_enabled is not None:
            self.voice_enabled = event.voice_enabled and self.deps.registry.tts() is not None

    # ------------------------------------------------------------------------------------
    # ConversationService operations
    # ------------------------------------------------------------------------------------

    async def process_user_turn(
        self, client_turn_id: str, pcm: bytes, capture_ms: int, *, speech_end: float
    ) -> None:
        """Validate and transcribe one captured user turn, then reply to it."""
        if self.sm.state != S.TRANSCRIBING:
            self._set_state(S.TRANSCRIBING, turn_id=client_turn_id)
        try:
            validate_pcm(
                pcm, min_ms=self.settings.min_turn_audio_ms, max_bytes=self.settings.max_turn_audio_bytes
            )
        except AudioValidationError as exc:
            if exc.code == "audio_too_short":
                await self._empty_transcript(
                    client_turn_id,
                    "too_short",
                    "That was very short. Tap the microphone, speak, then tap again.",
                )
                return
            await self._fail("capture", ProviderError(str(exc), code=exc.code, provider="capture"))
            return
        stats = analyse(pcm)
        if stats.likely_silent:
            await self._empty_transcript(
                client_turn_id,
                "no_speech",
                "I didn't hear anything. Check that the right microphone is selected and not muted.",
            )
            return
        language = self.session.settings.language
        try:
            result = await self.deps.registry.stt().transcribe(
                AudioInput(pcm=pcm),
                TranscriptionOptions(language=language, timeout_s=self.settings.stt_timeout_seconds),
            )
        except ProviderError as exc:
            self.failed = FailedStage(
                stage="stt", client_turn_id=client_turn_id, pcm=pcm, capture_ms=capture_ms
            )
            await self._fail("stt", exc)
            return
        text = clean_transcript(result.text, stats)[: self.settings.max_transcript_chars]
        if not text:
            await self._empty_transcript(
                client_turn_id,
                "unclear",
                "I couldn't make out any words. Try speaking a little closer to the microphone.",
            )
            return
        latency = {"capture_ms": capture_ms, "stt_ms": round(result.processing_ms, 1)}
        turn = await asyncio.to_thread(
            self.deps.sessions.add_turn,
            self.session_id,
            role="user",
            text=text,
            source="voice",
            client_turn_id=client_turn_id,
            audio_duration_ms=result.audio_duration_ms,
            speech_duration_ms=result.speech_span_ms,
            stt_segments=[s.model_dump() for s in result.segments][:200],
            latency=latency,
        )
        del pcm
        logger.info(
            "user_turn",
            extra={
                "session_id": self.session_id,
                "chars": len(text),
                "text": sensitive(text),
                "stt_ms": latency["stt_ms"],
            },
        )
        await self._send(rt.TranscriptFinal(client_turn_id=client_turn_id, turn=turn))
        await self.generate_assistant_turn(in_reply_to=turn, speech_end=speech_end, base_metrics=latency)

    async def _process_text_turn(self, client_turn_id: str, text: str) -> None:
        turn = await asyncio.to_thread(
            self.deps.sessions.add_turn,
            self.session_id,
            role="user",
            text=text,
            source="text",
            client_turn_id=client_turn_id,
        )
        await self._send(rt.TranscriptFinal(client_turn_id=client_turn_id, turn=turn))
        await self.generate_assistant_turn(in_reply_to=turn, speech_end=time.perf_counter())

    async def generate_assistant_turn(
        self,
        *,
        in_reply_to: TurnOut | None,
        speech_end: float,
        scripted: str | None = None,
        base_metrics: dict[str, Any] | None = None,
    ) -> None:
        response = ActiveResponse(
            id=_short_id(),
            in_reply_to=in_reply_to.id if in_reply_to else None,
            speech_end=speech_end,
            voice=self.voice_enabled,
        )
        self.response = response
        self._set_state(S.THINKING, response_id=response.id)
        await self._send(rt.ResponseStarted(response_id=response.id, in_reply_to=response.in_reply_to))

        tts = self.deps.registry.tts() if response.voice else None
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        tts_task = asyncio.create_task(self._tts_worker(response, tts, queue)) if tts else None
        llm_result: GenerationResult | None = None
        try:
            chunker = SentenceChunker()
            if scripted is not None:
                for sentence in chunker.feed(scripted + " ") + chunker.flush():
                    await self._emit_sentence(response, sentence, queue if tts else None)
            else:
                llm_result = await self._stream_reply(response, chunker, queue if tts else None)
            if not response.sentences:
                raise ProviderError(
                    "The language model returned an empty reply.",
                    code="empty_response",
                    provider="llm",
                    retryable=True,
                )
            if tts_task is not None:
                await queue.put(None)
            full_text = " ".join(response.sentences)
            response.persisted_turn = await asyncio.to_thread(
                self.deps.sessions.add_turn,
                self.session_id,
                role="assistant",
                text=full_text,
                source="scripted" if scripted is not None else ("voice" if tts else "text"),
            )
            if tts_task is not None:
                await tts_task
                await self._send(rt.ResponseAudioDone(response_id=response.id, chunks=response.chunks_sent))
            response.audio_done = True
            metrics = self._metrics(response, llm_result, base_metrics)
            await asyncio.to_thread(
                self.deps.sessions.update_turn_latency,
                response.persisted_turn.id,
                metrics.model_dump(exclude={"type", "response_id"}, exclude_none=True),
            )
            await self._send(metrics)
            await self._send(
                rt.ResponseDone(response_id=response.id, status="completed", turn=response.persisted_turn)
            )
            if response.chunks_sent == 0 or response.playback_finished:
                self._complete_response(reason="reply_complete")
            else:
                self._arm_playback_timer(response)
        except asyncio.CancelledError:
            response.cancelled = True
            if tts_task is not None:
                tts_task.cancel()
            if response.sentences and response.persisted_turn is None:
                response.persisted_turn = await asyncio.shield(
                    asyncio.to_thread(
                        self.deps.sessions.add_turn,
                        self.session_id,
                        role="assistant",
                        text=" ".join(response.sentences),
                        source="voice" if tts else "text",
                        status="interrupted",
                    )
                )
            raise
        except ProviderError as exc:
            response.cancelled = True
            if tts_task is not None:
                tts_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await tts_task
            await self._send(rt.ResponseDone(response_id=response.id, status="failed"))
            self.response = None
            self.failed = FailedStage(stage="llm", user_turn=in_reply_to)
            await self._fail("llm", exc)
        finally:
            if tts_task is not None and not tts_task.done():
                tts_task.cancel()

    async def cancel_generation(self, *, reason: str, next_state: ConversationState = S.READY) -> None:
        """Stop the current reply (text and audio) and move to `next_state`."""
        await self._cancel_pipeline()
        if self.response is not None:
            await self._finish_interrupted_response()
        self._cancel_playback_timer()
        if self.sm.state in (S.THINKING, S.SPEAKING):
            self._set_state(S.INTERRUPTED, reason=reason)
        if self.sm.state != next_state:
            self._set_state(next_state, reason=reason)

    # ------------------------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------------------------

    async def _stream_reply(
        self, response: ActiveResponse, chunker: SentenceChunker, queue: asyncio.Queue[str | None] | None
    ) -> GenerationResult | None:
        history = await asyncio.to_thread(self.deps.sessions.history, self.session_id)
        messages = build_messages(self.system_prompt, history, max_turns=self.settings.max_history_turns)
        if not history:
            # The AI opens the conversation: a transient instruction, never persisted.
            messages.append(ChatMessage(role="user", content=OPENING_INSTRUCTION))
        options = GenerationOptions(
            temperature=self.settings.llm_temperature,
            max_tokens=self.settings.llm_max_response_tokens,
            stop=_STOP_SEQUENCES,
            first_token_timeout_s=self.settings.llm_first_token_timeout_seconds,
            total_timeout_s=self.settings.llm_timeout_seconds,
        )
        result: GenerationResult | None = None
        stopped = False
        stream = self.deps.registry.llm().stream(messages, options)
        try:
            async for event in stream:
                if not isinstance(event, LlmDelta):
                    result = event.result
                    break
                for sentence in chunker.feed(event.text):
                    if not await self._emit_sentence(response, sentence, queue):
                        stopped = True
                        break
                if stopped:
                    break
        finally:
            with contextlib.suppress(Exception):
                await stream.aclose()  # type: ignore[attr-defined]
        if not stopped:
            truncated = result is not None and result.finish_reason == "length"
            for sentence in chunker.flush():
                # A reply cut off by the token limit ends mid-sentence; never speak the fragment.
                if truncated and response.sentences and not sentence.rstrip().endswith(SENTENCE_END_CHARS):
                    break
                if not await self._emit_sentence(response, sentence, queue):
                    break
        return result

    async def _emit_sentence(
        self, response: ActiveResponse, sentence: str, queue: asyncio.Queue[str | None] | None
    ) -> bool:
        """Sanitise and publish one sentence. Returns False when generation should stop."""
        cut = find_foreign_speaker(sentence)
        if cut is not None:
            sentence = sentence[:cut]
        clean = sanitize_for_speech(sentence)
        if clean:
            used = sum(len(s) for s in response.sentences)
            if response.sentences and used + len(clean) > self.settings.max_response_chars:
                return False
            response.sentences.append(clean)
            await self._send(
                rt.ResponseTextDelta(response_id=response.id, index=len(response.sentences) - 1, text=clean)
            )
            if queue is not None:
                await queue.put(clean)
        return cut is None

    async def _tts_worker(
        self, response: ActiveResponse, tts: TextToSpeechProvider | None, queue: asyncio.Queue[str | None]
    ) -> None:
        if tts is None:
            return
        options = SpeechOptions(
            speed=self.session.settings.speech_speed, timeout_s=self.settings.tts_timeout_seconds
        )
        voice = self.session.settings.voice
        while True:
            sentence = await queue.get()
            if sentence is None or response.cancelled:
                return
            if not self.voice_enabled or response.voice_failed:
                continue
            try:
                audio = await tts.synthesize(sentence, voice, options)
            except ProviderError as exc:
                response.voice_failed = True
                await self._send(
                    rt.ErrorEvent(
                        code=exc.code,
                        message=f"Voice output failed: {exc.message} The reply is shown as text.",
                        stage="tts",
                        recovery=exc.recovery,
                        retryable=False,
                        fatal=False,
                    )
                )
                continue
            if response.cancelled:
                return
            if not audio.pcm:
                continue
            if response.tts_first_ms is None:
                response.tts_first_ms = audio.processing_ms
            if response.first_audio_at is None:
                response.first_audio_at = time.perf_counter()
            await self._send(
                rt.ResponseAudioChunk(
                    response_id=response.id,
                    seq=response.chunks_sent,
                    sample_rate=audio.sample_rate,
                    duration_ms=audio.duration_ms,
                    pcm_base64=base64.b64encode(audio.pcm).decode("ascii"),
                    text=sentence,
                )
            )
            response.chunks_sent += 1
            response.audio_ms_sent += audio.duration_ms

    def _metrics(
        self, response: ActiveResponse, llm: GenerationResult | None, base: dict[str, Any] | None
    ) -> rt.TurnMetrics:
        base = base or {}
        first_audio = (
            round((response.first_audio_at - response.speech_end) * 1000, 1)
            if response.first_audio_at
            else None
        )
        return rt.TurnMetrics(
            response_id=response.id,
            capture_ms=base.get("capture_ms"),
            stt_ms=base.get("stt_ms"),
            llm_first_token_ms=round(llm.first_token_ms, 1) if llm and llm.first_token_ms else None,
            llm_total_ms=round(llm.total_ms, 1) if llm and llm.total_ms else None,
            tts_first_chunk_ms=round(response.tts_first_ms, 1) if response.tts_first_ms else None,
            first_audio_ms=first_audio,
            llm_cold_start=(llm.load_ms or 0) > 500 if llm else None,
        )

    async def _finish_interrupted_response(self) -> None:
        response = self.response
        if response is None:
            return
        response.cancelled = True
        self.response = None
        turn = response.persisted_turn
        if turn is not None and turn.status != "interrupted" and not response.playback_finished:
            await asyncio.to_thread(
                self.deps.sessions.update_turn_latency, turn.id, {"interrupted_playback": True}
            )
        await self._send(rt.ResponseDone(response_id=response.id, status="interrupted", turn=turn))

    def _complete_response(self, *, reason: str) -> None:
        self._cancel_playback_timer()
        self.response = None
        if self.sm.state in (S.THINKING, S.SPEAKING):
            self._set_state(S.READY, reason=reason)

    def _arm_playback_timer(self, response: ActiveResponse) -> None:
        self._cancel_playback_timer()
        delay = response.audio_ms_sent / 1000 + _PLAYBACK_GRACE_S

        def _expire() -> None:
            if self.response is response and not response.playback_finished:
                logger.warning("playback_finished_not_reported", extra={"session_id": self.session_id})
                self._complete_response(reason="playback_timeout")

        self._playback_timer = asyncio.get_running_loop().call_later(delay, _expire)

    def _cancel_playback_timer(self) -> None:
        if self._playback_timer is not None:
            self._playback_timer.cancel()
            self._playback_timer = None

    def _start_pipeline(self, coro: Awaitable[None]) -> None:
        if self.pipeline is not None and not self.pipeline.done():
            raise RuntimeError("A pipeline is already running")  # guarded by state checks
        self.pipeline = asyncio.create_task(self._guard(coro), name=f"live-pipeline-{self.session_id}")

    async def _guard(self, coro: Awaitable[None]) -> None:
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("pipeline_failed", extra={"session_id": self.session_id})
            await self._fail(
                "session",
                ProviderError(
                    "Something went wrong while processing that turn.",
                    code="internal_error",
                    provider="speakmate",
                    retryable=False,
                ),
            )

    async def _cancel_pipeline(self) -> None:
        task = self.pipeline
        self.pipeline = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _empty_transcript(self, client_turn_id: str, reason: str, message: str) -> None:
        await self._send(
            rt.TranscriptEmpty(
                client_turn_id=client_turn_id,
                reason=reason,
                message=message,
            )
        )
        if self.sm.state != S.READY:
            self._set_state(S.READY, reason=reason)

    async def _fail(self, stage: str, exc: ProviderError) -> None:
        logger.warning(
            "turn_failed",
            extra={"session_id": self.session_id, "stage": stage, "code": exc.code, "provider": exc.provider},
        )
        await self._send(
            rt.ErrorEvent(
                code=exc.code,
                message=exc.message,
                stage=stage,
                recovery=exc.recovery,
                retryable=exc.retryable and self.failed is not None,
            )
        )
        if not self.sm.terminal:
            self._set_state(S.ERROR, reason=exc.code)

    async def reject_frame(self, message: str) -> None:
        await self._protocol_error("frame_too_large", message)

    async def _protocol_error(self, code: str, message: str) -> None:
        await self._send(rt.ErrorEvent(code=code, message=message, stage="protocol", fatal=False))

    def _set_state(
        self,
        target: ConversationState,
        *,
        reason: str | None = None,
        turn_id: str | None = None,
        response_id: str | None = None,
    ) -> None:
        previous = self.sm.transition(target)
        if previous == target:
            return
        self._enqueue(
            rt.StateChanged(
                state=target.value,
                previous=previous.value,
                reason=reason,
                turn_id=turn_id,
                response_id=response_id,
            )
        )

    # --- outbound ------------------------------------------------------------------------

    async def _send(self, event: BaseModel) -> None:
        if self.closed or self._send_failed:
            return
        await self._outbox.put(event)

    def _enqueue(self, event: BaseModel) -> None:
        if self.closed or self._send_failed:
            return
        try:
            self._outbox.put_nowait(event)
        except asyncio.QueueFull:
            logger.error("outbox_full", extra={"session_id": self.session_id})

    async def _write_loop(self) -> None:
        while True:
            event = await self._outbox.get()
            if event is None:
                return
            if isinstance(event, rt.ResponseAudioChunk):
                active = self.response
                if active is None or active.id != event.response_id or active.cancelled:
                    continue  # stale audio is dropped here, never sent
            try:
                await self._send_json(event.model_dump(mode="json"))
            except Exception:
                # The socket is gone. Cleanup still happens via close(), called by the endpoint.
                self._send_failed = True
                while not self._outbox.empty():  # unblock any producer waiting on a full queue
                    self._outbox.get_nowait()
                return

    # --- active-time accounting ------------------------------------------------------------

    def _clock_start(self) -> None:
        if self._active_since is None:
            self._active_since = time.monotonic()

    def _clock_stop(self) -> None:
        if self._active_since is not None:
            self._unsaved_active += time.monotonic() - self._active_since
            self._active_since = None

    def _flush_active_time(self) -> None:
        running = self._active_since is not None
        if running:
            self._clock_stop()
        seconds, self._unsaved_active = self._unsaved_active, 0.0
        self.deps.sessions.add_active_time(self.session_id, seconds)
        self.session.active_seconds += seconds
        if running:
            self._clock_start()

    async def _tick_loop(self) -> None:
        limit = self.session.settings.duration_minutes
        while True:
            await asyncio.sleep(_TICK_S)
            if limit is None or self._time_notice_sent:
                continue
            elapsed = self.session.active_seconds + self._unsaved_active
            if self._active_since is not None:
                elapsed += time.monotonic() - self._active_since
            if elapsed >= limit * 60:
                self._time_notice_sent = True
                await self._send(
                    rt.SessionNotice(
                        kind="time_limit_reached",
                        message=f"You've reached your {limit}-minute goal. Finish your thought, then end the session "
                        "when you're ready.",
                    )
                )
