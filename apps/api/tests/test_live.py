"""Live conversation protocol tests (fake providers, real pipeline)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.providers.base import ProviderError
from app.providers.llm.fake import FakeLanguageModel
from app.providers.stt.fake import FakeSpeechToText
from app.providers.tts.fake import FakeTextToSpeech
from tests.conftest import create_session, silence_pcm, tone_pcm, wait_for

FRAME = 3200


def connect(client: TestClient, session_id: str, **kwargs: Any) -> Any:
    return client.websocket_connect(f"/api/v1/sessions/{session_id}/live", **kwargs)


def recv_until(
    ws: WebSocketTestSession, predicate: Callable[[dict[str, Any]], bool], limit: int = 200
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []
    for _ in range(limit):
        event = ws.receive_json()
        seen.append(event)
        if predicate(event):
            return event, seen
    raise AssertionError(f"event not received; saw {[e['type'] for e in seen]}")


def is_state(state: str) -> Callable[[dict[str, Any]], bool]:
    return lambda e: e["type"] == "session.state" and e["state"] == state


def is_type(kind: str) -> Callable[[dict[str, Any]], bool]:
    return lambda e: e["type"] == kind


def speak(ws: WebSocketTestSession, turn_id: str, pcm: bytes, *, interrupt: bool = False) -> None:
    ws.send_json({"type": "input_audio.start", "turn_id": turn_id, "interrupt": interrupt})
    for i in range(0, len(pcm), FRAME):
        ws.send_bytes(pcm[i : i + FRAME])
    ws.send_json({"type": "input_audio.commit", "turn_id": turn_id})


def finish_playback(ws: WebSocketTestSession, response_id: str) -> None:
    ws.send_json({"type": "playback.started", "response_id": response_id})
    recv_until(ws, is_state("SPEAKING"))
    ws.send_json({"type": "playback.finished", "response_id": response_id})
    recv_until(ws, is_state("READY"))


def test_text_turn_full_cycle_and_speaking_only_after_playback(client: TestClient, container: Any) -> None:
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "session.snapshot"
        assert snapshot["state"] == "READY"
        assert snapshot["awaiting_begin"] is False
        assert snapshot["limits"]["sample_rate"] == 16000
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hi! Is this the queue for coffee?"})
        done, seen = recv_until(ws, is_type("response.done"))
        types = [e["type"] for e in seen]
        assert "transcript.final" in types
        assert types.index("transcript.final") < types.index("response.started")
        assert any(e["type"] == "response.audio.chunk" for e in seen)
        assert not any(is_state("SPEAKING")(e) for e in seen), "SPEAKING before playback began"
        assert done["status"] == "completed"
        assert done["turn"]["role"] == "assistant"
        metrics = next(e for e in seen if e["type"] == "metrics.turn")
        assert metrics["first_audio_ms"] is not None
        finish_playback(ws, done["response_id"])
    turns = client.get(f"/api/v1/sessions/{session['id']}/turns").json()
    assert [(t["role"], t["source"]) for t in turns] == [("user", "text"), ("assistant", "voice")]
    assert turns[1]["latency"]["llm_total_ms"] is not None


def test_opening_line_is_spoken_after_begin(client: TestClient) -> None:
    session = create_session(client, "hr-interview")
    with connect(client, session["id"]) as ws:
        snapshot = ws.receive_json()
        assert snapshot["awaiting_begin"] is True
        ws.send_json({"type": "session.begin"})
        done, seen = recv_until(ws, is_type("response.done"))
        text = " ".join(e["text"] for e in seen if e["type"] == "response.text.delta")
        assert text.startswith("Hi, thanks for making the time today.")
        assert done["turn"]["source"] == "scripted"
        finish_playback(ws, done["response_id"])
        ws.send_json({"type": "session.begin"})  # idempotent
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_voice_turn_transcribes_and_replies(client: TestClient, container: Any) -> None:
    container.registry.override("stt", FakeSpeechToText(["I work on mobile apps, mostly in Kotlin."]))
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        speak(ws, "v1", tone_pcm(1.2))
        recv_until(ws, is_state("LISTENING"))
        final, _ = recv_until(ws, is_type("transcript.final"))
        assert final["turn"]["text"] == "I work on mobile apps, mostly in Kotlin."
        assert final["turn"]["audio_duration_ms"] == 1200
        assert final["client_turn_id"] == "v1"
        done, _ = recv_until(ws, is_type("response.done"))
        finish_playback(ws, done["response_id"])
        speak(ws, "v1", tone_pcm(0.5))  # duplicate turn id
        error, _ = recv_until(ws, is_type("error"))
        assert error["code"] == "duplicate_turn"


def test_silence_and_short_audio_are_not_sent_to_stt(client: TestClient, container: Any) -> None:
    stt = FakeSpeechToText()
    container.registry.override("stt", stt)
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        speak(ws, "s1", silence_pcm(1.5))
        empty, _ = recv_until(ws, is_type("transcript.empty"))
        assert empty["reason"] == "no_speech"
        recv_until(ws, is_state("READY"))
        speak(ws, "s2", tone_pcm(0.1))
        empty, _ = recv_until(ws, is_type("transcript.empty"))
        assert empty["reason"] == "too_short"
    assert stt.calls == 0
    # Nothing was ever said, so the session is discarded when the connection closes.
    assert wait_for(lambda: client.get(f"/api/v1/sessions/{session['id']}").status_code == 404)


def test_barge_in_cancels_reply_and_never_sends_stale_audio(client: TestClient, container: Any) -> None:
    reply = "First sentence is here. " + " ".join(["More words keep coming."] * 30)
    container.registry.override(
        "llm", FakeLanguageModel(replies=[reply, "Okay, go ahead."], token_delay_s=0.03)
    )
    container.registry.override("stt", FakeSpeechToText(["Sorry, can I jump in?"]))
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Tell me everything about your job."})
        first, _ = recv_until(ws, is_type("response.text.delta"))
        old_response = first["response_id"]
        speak(ws, "t2", tone_pcm(1.0), interrupt=True)
        interrupted, seen = recv_until(
            ws, lambda e: e["type"] == "response.done" and e["response_id"] == old_response
        )
        assert interrupted["status"] == "interrupted"
        assert interrupted["turn"]["status"] == "interrupted"
        new_done, after = recv_until(
            ws, lambda e: e["type"] == "response.done" and e["response_id"] != old_response
        )
        stale = [
            e for e in after if e.get("response_id") == old_response and e["type"] == "response.audio.chunk"
        ]
        assert stale == [], "audio from the interrupted reply was sent after the interruption"
        states = [e["state"] for e in seen + after if e["type"] == "session.state"]
        assert "INTERRUPTED" in states and "LISTENING" in states
        finish_playback(ws, new_done["response_id"])
    turns = client.get(f"/api/v1/sessions/{session['id']}/turns").json()
    assert [t["status"] for t in turns] == ["completed", "interrupted", "completed", "completed"]


def test_stop_button_cancels_reply(client: TestClient, container: Any) -> None:
    container.registry.override("llm", FakeLanguageModel(replies=["Hello. " * 80], token_delay_s=0.02))
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hi"})
        delta, _ = recv_until(ws, is_type("response.text.delta"))
        ws.send_json({"type": "response.cancel", "response_id": delta["response_id"]})
        done, _ = recv_until(ws, is_type("response.done"))
        assert done["status"] == "interrupted"
        recv_until(ws, is_state("READY"))


def test_stt_failure_then_retry(client: TestClient, container: Any) -> None:
    stt = FakeSpeechToText(
        ["Retry worked."],
        fail_with=ProviderError(
            "Speech recognition took too long.", code="timeout", provider="fake", retryable=True
        ),
    )
    container.registry.override("stt", stt)
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        speak(ws, "f1", tone_pcm(1.0))
        error, _ = recv_until(ws, is_type("error"))
        assert error["stage"] == "stt" and error["retryable"] is True and error["fatal"] is True
        recv_until(ws, is_state("ERROR"))
        stt.fail_with = None
        ws.send_json({"type": "turn.retry"})
        final, _ = recv_until(ws, is_type("transcript.final"))
        assert final["turn"]["text"] == "Retry worked."
        done, _ = recv_until(ws, is_type("response.done"))
        assert done["status"] == "completed"


def test_llm_failure_then_retry_and_dismiss(client: TestClient, container: Any) -> None:
    llm = FakeLanguageModel(
        fail_with=ProviderError(
            "Cannot reach Ollama.",
            code="unreachable",
            provider="ollama",
            retryable=True,
            recovery="Start Ollama.",
        )
    )
    container.registry.override("llm", llm)
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hello there"})
        error, _ = recv_until(ws, is_type("error"))
        assert error["stage"] == "llm" and error["recovery"] == "Start Ollama."
        recv_until(ws, is_state("ERROR"))
        llm.fail_with = None
        ws.send_json({"type": "turn.retry"})
        done, _ = recv_until(ws, is_type("response.done"))
        assert done["status"] == "completed"
        finish_playback(ws, done["response_id"])
        llm.fail_with = ProviderError("boom", code="x", provider="fake")
        ws.send_json({"type": "text_input", "turn_id": "t2", "text": "Again"})
        recv_until(ws, is_state("ERROR"))
        ws.send_json({"type": "error.dismiss"})
        recv_until(ws, is_state("READY"))
    roles = [t["role"] for t in client.get(f"/api/v1/sessions/{session['id']}/turns").json()]
    assert roles == ["user", "assistant", "user"]  # the failed reply is not persisted


def test_tts_failure_degrades_to_text(client: TestClient, container: Any) -> None:
    container.registry.override(
        "tts",
        FakeTextToSpeech(
            fail_with=ProviderError("Voice model missing.", code="voice_not_found", provider="fake")
        ),
    )
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hi"})
        error, seen = recv_until(ws, is_type("error"))
        assert error["stage"] == "tts" and error["fatal"] is False
        done, more = recv_until(ws, is_type("response.done"))
        assert done["status"] == "completed"
        assert not any(e["type"] == "response.audio.chunk" for e in seen + more)
        recv_until(ws, is_state("READY"))


def test_voice_off_session_is_text_only(client: TestClient) -> None:
    session = create_session(client, voice_enabled=False)
    with connect(client, session["id"]) as ws:
        assert ws.receive_json()["voice_enabled"] is False
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hi"})
        _, seen = recv_until(ws, is_state("READY"))
        assert not any(e["type"] == "response.audio.chunk" for e in seen)


def test_pause_resume_and_end(client: TestClient, container: Any) -> None:
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "session.pause"})
        recv_until(ws, is_state("PAUSED"))
        speak(ws, "p1", tone_pcm(1))
        error, _ = recv_until(ws, is_type("error"))
        assert error["code"] == "session_paused"
        assert client.get(f"/api/v1/sessions/{session['id']}").json()["status"] == "paused"
        ws.send_json({"type": "session.resume"})
        recv_until(ws, is_state("READY"))
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Nice weather today, isn't it?"})
        recv_until(ws, is_type("response.done"))
        ws.send_json({"type": "session.end"})
        recv_until(ws, is_state("COMPLETED"))
        ended, _ = recv_until(ws, is_type("session.ended"))
        assert ended["session_id"] == session["id"]
    detail = client.get(f"/api/v1/sessions/{session['id']}").json()
    assert detail["status"] == "completed" and detail["end_reason"] == "user_ended"
    report = wait_for(
        lambda: (
            (r := client.get(f"/api/v1/sessions/{session['id']}/feedback")).status_code == 200 and r.json()
        )
    )
    assert report["session_id"] == session["id"]
    with pytest.raises(WebSocketDisconnect) as exc, connect(client, session["id"]) as ws:
        ws.receive_json()
    assert exc.value.code == 4410


def test_protocol_errors_are_reported_not_fatal(client: TestClient) -> None:
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_text("not json")
        error, _ = recv_until(ws, is_type("error"))
        assert error["code"] == "invalid_message" and error["fatal"] is False
        ws.send_json({"type": "input_audio.start", "turn_id": "../../etc"})
        error, _ = recv_until(ws, is_type("error"))
        assert error["code"] == "invalid_message"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_foreign_origin_and_unknown_session_rejected(client: TestClient) -> None:
    session = create_session(client)
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        connect(client, session["id"], headers={"Origin": "https://evil.example"}) as ws,
    ):
        ws.receive_json()
    assert exc.value.code == 4403
    with (
        pytest.raises(WebSocketDisconnect) as missing,
        connect(client, "00000000-0000-0000-0000-000000000000") as ws,
    ):
        ws.receive_json()
    assert missing.value.code == 4404


def test_reconnect_resumes_with_history(client: TestClient) -> None:
    session = create_session(client)
    with connect(client, session["id"]) as ws:
        ws.receive_json()
        ws.send_json({"type": "text_input", "turn_id": "t1", "text": "Hello"})
        recv_until(ws, is_type("response.done"))
    with connect(client, session["id"]) as ws:
        snapshot = ws.receive_json()
        assert [t["role"] for t in snapshot["session"]["turns"]] == ["user", "assistant"]
        assert snapshot["awaiting_begin"] is False
        assert snapshot["state"] == "READY"


async def test_close_after_socket_failure_still_marks_session_interrupted(tmp_path: Any) -> None:
    import asyncio

    from app.container import build_container
    from app.conversation.live import LiveDeps, LiveSession
    from app.core.credentials import StaticCredentials
    from app.db.migrations import upgrade_to_head
    from app.scenarios.loader import load_definitions, sync_scenarios
    from app.schemas.sessions import CreateSessionRequest
    from tests.conftest import make_settings

    settings = make_settings(tmp_path)
    upgrade_to_head(settings)
    container = build_container(settings, credentials=StaticCredentials())
    sync_scenarios(container.db, load_definitions(settings.scenarios_dir))
    detail = await container.conversation.create_session(
        "local", CreateSessionRequest(scenario_id="casual-coffee-chat")
    )
    sent: list[dict[str, Any]] = []
    fail = {"now": False}

    async def send_json(payload: dict[str, Any]) -> None:
        if fail["now"]:
            raise RuntimeError("socket closed")
        sent.append(payload)

    container.sessions.add_turn(detail.id, role="user", text="Hello there", source="text")
    live = LiveSession(
        detail,
        {"ai_role": "Sam", "context": "c", "goal": "g"},
        LiveDeps(
            settings=settings,
            registry=container.registry,
            sessions=container.sessions,
            finalize_session=container.conversation.finalize,
        ),
        send_json,
    )
    await live.start()
    await asyncio.sleep(0.05)
    assert sent[0]["type"] == "session.snapshot"
    fail["now"] = True
    await live.handle_text('{"type": "ping"}')  # the writer fails on this send
    await asyncio.sleep(0.05)
    await live.close(reason="disconnected")
    await live.close(reason="disconnected")  # idempotent
    assert live.closed
    assert container.sessions.get("local", detail.id).status == "interrupted"

    # A session that never received a user turn is discarded instead.
    unused = await container.conversation.create_session(
        "local", CreateSessionRequest(scenario_id="casual-coffee-chat")
    )
    fail["now"] = False
    idle = LiveSession(
        unused,
        {"ai_role": "Sam", "context": "c", "goal": "g"},
        LiveDeps(
            settings=settings,
            registry=container.registry,
            sessions=container.sessions,
            finalize_session=container.conversation.finalize,
        ),
        send_json,
    )
    await idle.start()
    await idle.close(reason="disconnected")
    assert not container.sessions.exists("local", unused.id)
    await container.aclose()
