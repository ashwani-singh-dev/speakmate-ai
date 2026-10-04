from __future__ import annotations

import asyncio
import base64
import platform
import re
import shutil
import sys
import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text

from app.api.deps import ContainerDep
from app.api.v1.health import API_VERSION
from app.core.errors import PayloadTooLarge, ValidationFailed
from app.models import ConversationSession, ConversationTurn
from app.providers.audio.pcm import AudioValidationError, analyse, clean_transcript, pcm_to_wav, wav_to_pcm16k
from app.providers.base import (
    AudioInput,
    ChatMessage,
    GenerationOptions,
    ProviderError,
    SpeechOptions,
    TranscriptionOptions,
)
from app.providers.registry import PrivacySummary, ProviderStatus

router = APIRouter(tags=["diagnostics"])
LOW_DISK_BYTES = 5 * 1024**3
STT_TEST_PHRASE = "Please call Stella and ask her to bring these things with her from the store."
LATENCY_FIELDS = {
    "stt_ms": "Speech recognition",
    "llm_first_token_ms": "Language model first token",
    "llm_total_ms": "Language model full reply",
    "tts_first_chunk_ms": "First sentence synthesis",
    "first_audio_ms": "End of speech → first audio",
}


class SystemInfo(BaseModel):
    platform: str
    machine: str
    python: str
    api_version: str
    uptime_seconds: float
    api_host: str
    loopback_only: bool
    ai_mode: str
    app_env: str


class DatabaseInfo(BaseModel):
    status: Literal["ok", "error"]
    schema_revision: str | None
    sessions: int
    turns: int
    size_bytes: int | None


class StorageInfo(BaseModel):
    disk_free_bytes: int
    disk_total_bytes: int
    models_dir: str
    models_bytes: int
    low_space_warning: bool


class LatencyStat(BaseModel):
    metric: str
    label: str
    count: int
    p50_ms: float | None
    p90_ms: float | None
    max_ms: float | None


class LatencyReport(BaseModel):
    window_turns: int
    warm: list[LatencyStat]
    cold_llm_first_token: LatencyStat | None
    note: str


class DiagnosticsOut(BaseModel):
    system: SystemInfo
    database: DatabaseInfo
    storage: StorageInfo
    providers: list[ProviderStatus]
    privacy: PrivacySummary
    latency: LatencyReport


class SelfTestResult(BaseModel):
    kind: Literal["llm", "stt", "tts"]
    ok: bool
    message: str
    latency_ms: float | None = None
    cold_start: bool | None = None
    detail: dict[str, Any] = {}
    audio_base64: str | None = None
    sample_rate: int | None = None


class TranscribeResult(BaseModel):
    text: str
    audio_ms: int
    processing_ms: float
    speech_detected: bool


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))
    return round(ordered[index], 1)


def _stat(metric: str, label: str, values: list[float]) -> LatencyStat:
    return LatencyStat(
        metric=metric,
        label=label,
        count=len(values),
        p50_ms=_percentile(values, 50),
        p90_ms=_percentile(values, 90),
        max_ms=round(max(values), 1) if values else None,
    )


def _dir_size(path: Any) -> int:
    total = 0
    if path.is_dir():
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
    return total


@router.get(
    "/diagnostics", response_model=DiagnosticsOut, summary="System, storage, provider and latency report"
)
async def diagnostics(container: ContainerDep) -> DiagnosticsOut:
    settings = container.settings

    def _database() -> tuple[DatabaseInfo, list[dict[str, Any]]]:
        try:
            with container.db.session() as s:
                revision = s.execute(text("SELECT version_num FROM alembic_version")).scalar()
                sessions = s.scalar(select(func.count()).select_from(ConversationSession)) or 0
                turns = s.scalar(select(func.count()).select_from(ConversationTurn)) or 0
                latencies = s.scalars(
                    select(ConversationTurn.latency)
                    .where(ConversationTurn.role == "assistant", ConversationTurn.latency.is_not(None))
                    .order_by(ConversationTurn.created_at.desc())
                    .limit(50)
                ).all()
            path = settings.sqlite_path
            size = path.stat().st_size if path and path.exists() else None
            return DatabaseInfo(
                status="ok",
                schema_revision=revision,
                sessions=int(sessions),
                turns=int(turns),
                size_bytes=size,
            ), [lat for lat in latencies if isinstance(lat, dict)]
        except Exception:
            return DatabaseInfo(
                status="error", schema_revision=None, sessions=0, turns=0, size_bytes=None
            ), []

    (database, latencies), providers = await asyncio.gather(
        asyncio.to_thread(_database), container.registry.statuses()
    )
    warm = [lat for lat in latencies if not lat.get("llm_cold_start")]
    cold = [lat for lat in latencies if lat.get("llm_cold_start")]
    warm_stats = [
        _stat(key, label, [float(lat[key]) for lat in warm if isinstance(lat.get(key), (int, float))])
        for key, label in LATENCY_FIELDS.items()
    ]
    cold_values = [
        float(lat["llm_first_token_ms"])
        for lat in cold
        if isinstance(lat.get("llm_first_token_ms"), (int, float))
    ]
    usage = shutil.disk_usage(settings.models_dir if settings.models_dir.exists() else ".")
    models_bytes = await asyncio.to_thread(_dir_size, settings.models_dir)
    return DiagnosticsOut(
        system=SystemInfo(
            platform=f"{platform.system()} {platform.release()}",
            machine=platform.machine(),
            python=sys.version.split()[0],
            api_version=API_VERSION,
            uptime_seconds=round(time.time() - container.started_at, 1),
            api_host=settings.api_host,
            loopback_only=settings.bind_is_loopback,
            ai_mode=settings.ai_mode,
            app_env=settings.app_env,
        ),
        database=database,
        storage=StorageInfo(
            disk_free_bytes=usage.free,
            disk_total_bytes=usage.total,
            models_dir=str(settings.models_dir),
            models_bytes=models_bytes,
            low_space_warning=usage.free < LOW_DISK_BYTES,
        ),
        providers=providers,
        privacy=container.registry.privacy(),
        latency=LatencyReport(
            window_turns=len(latencies),
            warm=warm_stats,
            cold_llm_first_token=_stat(
                "llm_first_token_ms", "Language model first token (cold start)", cold_values
            )
            if cold_values
            else None,
            note="Measured from your recent conversation turns (most recent 50). Cold starts — when the model had "
            "to be loaded into memory — are reported separately.",
        ),
    )


@router.post(
    "/diagnostics/self-test/{kind}",
    response_model=SelfTestResult,
    summary="Run a real end-to-end check of one provider",
)
async def self_test(
    kind: Annotated[Literal["llm", "stt", "tts"], Path()], container: ContainerDep
) -> SelfTestResult:
    registry = container.registry
    started = time.perf_counter()
    try:
        if kind == "llm":
            result = await registry.llm().generate(
                [
                    ChatMessage(
                        role="system", content="You are a health check. Reply with exactly one word: ready"
                    ),
                    ChatMessage(role="user", content="Status?"),
                ],
                GenerationOptions(temperature=0, max_tokens=8, first_token_timeout_s=60, total_timeout_s=90),
            )
            reply = result.text.strip()
            return SelfTestResult(
                kind=kind,
                ok=bool(reply),
                message=f"The model replied: “{reply[:60]}”"
                if reply
                else "The model returned an empty reply.",
                latency_ms=round(result.total_ms or 0, 1),
                cold_start=(result.load_ms or 0) > 500,
                detail={
                    "model": result.model,
                    "first_token_ms": result.first_token_ms,
                    "load_ms": result.load_ms,
                },
            )
        tts = registry.tts()
        if kind == "tts":
            if tts is None:
                return SelfTestResult(
                    kind=kind, ok=False, message="Voice replies are turned off (text only)."
                )
            audio = await tts.synthesize(
                "This is a SpeakMate voice check. Everything sounds good.", None, SpeechOptions()
            )
            return SelfTestResult(
                kind=kind,
                ok=bool(audio.pcm),
                message=f"Synthesised {audio.duration_ms / 1000:.1f} s of speech.",
                latency_ms=round(audio.processing_ms, 1),
                audio_base64=base64.b64encode(audio.pcm).decode("ascii"),
                sample_rate=audio.sample_rate,
                detail={"audio_ms": audio.duration_ms},
            )
        if tts is None:
            return SelfTestResult(
                kind=kind,
                ok=False,
                message="The speech-recognition self-test generates test "
                "speech with your voice provider, which is turned off. Use the microphone test.",
            )
        audio = await tts.synthesize(STT_TEST_PHRASE, None, SpeechOptions())
        pcm = wav_to_pcm16k(pcm_to_wav(audio.pcm, audio.sample_rate), max_bytes=10_000_000)
        stt_started = time.perf_counter()
        transcript = await registry.stt().transcribe(AudioInput(pcm=pcm), TranscriptionOptions(language="en"))
        expected = set(re.findall(r"[a-z]+", STT_TEST_PHRASE.lower()))
        heard = set(re.findall(r"[a-z]+", transcript.text.lower()))
        accuracy = len(expected & heard) / len(expected)
        return SelfTestResult(
            kind=kind,
            ok=accuracy >= 0.6,
            message=f"Recognised {round(accuracy * 100)}% of the test sentence's words.",
            latency_ms=round((time.perf_counter() - stt_started) * 1000, 1),
            detail={
                "expected": STT_TEST_PHRASE,
                "heard": transcript.text,
                "audio_ms": transcript.audio_duration_ms,
            },
        )
    except ProviderError as exc:
        return SelfTestResult(
            kind=kind,
            ok=False,
            message=exc.message,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
            detail={"code": exc.code, "recovery": exc.recovery},
        )


@router.post(
    "/diagnostics/transcribe",
    response_model=TranscribeResult,
    summary="Microphone test: transcribe a short WAV recording (not stored)",
    openapi_extra={
        "requestBody": {
            "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
            "required": True,
        }
    },
)
async def transcribe_test(request: Request, container: ContainerDep) -> TranscribeResult:
    settings = container.settings
    if request.headers.get("content-type", "").split(";")[0].strip() not in ("audio/wav", "audio/x-wav"):
        raise ValidationFailed("Send the recording as audio/wav.", code="invalid_audio_format")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > settings.max_request_body_bytes:
            raise PayloadTooLarge("The recording is too long for the microphone test (about 30 seconds max).")
    try:
        pcm = wav_to_pcm16k(bytes(body), max_bytes=settings.max_turn_audio_bytes)
    except AudioValidationError as exc:
        raise ValidationFailed(str(exc), code=exc.code) from exc
    stats = analyse(pcm)
    if stats.likely_silent:
        return TranscribeResult(text="", audio_ms=stats.duration_ms, processing_ms=0, speech_detected=False)
    try:
        result = await container.registry.stt().transcribe(
            AudioInput(pcm=pcm), TranscriptionOptions(language="en", timeout_s=settings.stt_timeout_seconds)
        )
    except ProviderError as exc:
        raise ValidationFailed(exc.message, code=exc.code, status_code=503) from exc
    return TranscribeResult(
        text=clean_transcript(result.text, stats),
        audio_ms=result.audio_duration_ms,
        processing_ms=round(result.processing_ms, 1),
        speech_detected=True,
    )
