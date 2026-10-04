from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import create_session


def test_health(client: TestClient) -> None:
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


def test_security_headers_and_boundaries(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    raw = TestClient(client.app)
    assert raw.post("/api/v1/sessions", json={"scenario_id": "casual-coffee-chat"}).status_code == 403
    evil = client.post(
        "/api/v1/sessions",
        json={"scenario_id": "casual-coffee-chat"},
        headers={"Origin": "https://evil.example"},
    )
    assert evil.status_code == 403
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400


def test_cors_preflight_allows_web_origin_only(client: TestClient) -> None:
    ok = client.options(
        "/api/v1/sessions",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-speakmate-client",
        },
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(
        "/api/v1/sessions",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_scenario_catalog_and_filters(client: TestClient) -> None:
    catalog = client.get("/api/v1/scenarios").json()
    assert len(catalog["items"]) >= 12
    assert {c["id"] for c in catalog["categories"]} == {
        "everyday",
        "workplace",
        "interviews",
        "freelancing",
        "english",
        "difficult",
    }
    interviews = client.get("/api/v1/scenarios", params={"category": "interviews"}).json()["items"]
    assert interviews and all(i["category"] == "interviews" for i in interviews)
    search = client.get("/api/v1/scenarios", params={"q": "freelance"}).json()["items"]
    assert any(i["id"] == "freelance-discovery-call" for i in search)
    detail = client.get("/api/v1/scenarios/hr-interview").json()
    assert detail["who_starts"] == "ai" and detail["opening_line"]
    assert client.get("/api/v1/scenarios/does-not-exist").status_code == 404
    assert client.get("/api/v1/scenarios/INVALID!").status_code == 422


def test_create_session_validation(client: TestClient) -> None:
    session = create_session(client, "hr-interview", style="curious_interviewer", duration_minutes=10)
    assert session["status"] == "active"
    assert session["scenario"]["who_starts"] == "ai"
    assert session["privacy_level"] == "test"
    assert session["providers"]["llm"]["provider"] == "fake"
    bad = client.post("/api/v1/sessions", json={"scenario_id": "hr-interview", "settings": {"style": "rude"}})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_failed"
    extra = client.post("/api/v1/sessions", json={"scenario_id": "hr-interview", "evil": True})
    assert extra.status_code == 422
    missing = client.post("/api/v1/sessions", json={"scenario_id": "nope"})
    assert missing.status_code == 404
    objectives = client.post(
        "/api/v1/sessions",
        json={"scenario_id": "hr-interview", "settings": {"focus_objectives": ["Invented objective"]}},
    )
    assert objectives.status_code == 422


def _add_turns(container: Any, session_id: str, texts: list[tuple[str, str]]) -> None:
    for role, text in texts:
        container.sessions.add_turn(session_id, role=role, text=text, source="text")


def test_history_search_delete_and_export(client: TestClient, container: Any) -> None:
    first = create_session(client, "casual-coffee-chat")
    second = create_session(client, "hr-interview")
    _add_turns(container, first["id"], [("user", "I love hiking near the river."), ("assistant", "Nice!")])
    _add_turns(container, second["id"], [("user", "I build backend services.")])

    page = client.get("/api/v1/history").json()
    assert page["total"] == 2
    assert page["items"][0]["id"] == second["id"]  # newest first
    hits = client.get("/api/v1/history", params={"q": "hiking"}).json()
    assert [i["id"] for i in hits["items"]] == [first["id"]]
    assert hits["items"][0]["user_words"] == 6
    by_category = client.get("/api/v1/history", params={"category": "interviews"}).json()
    assert [i["id"] for i in by_category["items"]] == [second["id"]]

    export = client.get("/api/v1/sessions/export")
    assert export.status_code == 200
    assert len(export.json()["sessions"]) == 2

    assert client.delete(f"/api/v1/sessions/{first['id']}").json() == {"deleted": 1}
    assert client.get(f"/api/v1/sessions/{first['id']}").status_code == 404
    assert client.delete(f"/api/v1/sessions/{first['id']}").status_code == 404
    assert client.delete("/api/v1/sessions").status_code == 422  # confirmation required
    assert client.delete("/api/v1/sessions", params={"confirm": "nope"}).status_code == 422
    assert client.delete("/api/v1/sessions", params={"confirm": "delete-all"}).json() == {"deleted": 1}
    assert client.get("/api/v1/history").json()["total"] == 0


def test_turn_idempotency(client: TestClient, container: Any) -> None:
    session = create_session(client)
    a = container.sessions.add_turn(
        session["id"], role="user", text="Hello", source="voice", client_turn_id="t1"
    )
    b = container.sessions.add_turn(
        session["id"], role="user", text="Hello again", source="voice", client_turn_id="t1"
    )
    assert a.id == b.id
    c = container.sessions.add_turn(session["id"], role="assistant", text="Hi", source="text")
    assert c.sequence == a.sequence + 1
    assert len(client.get(f"/api/v1/sessions/{session['id']}/turns").json()) == 2


def test_end_session_generates_feedback(client: TestClient, container: Any) -> None:
    from tests.conftest import wait_for

    session = create_session(client, "keep-it-going-party")
    _add_turns(
        container,
        session["id"],
        [
            ("assistant", "Hi! How do you know the host?"),
            ("user", "Um, we worked together at a startup a few years ago, building scheduling software."),
            ("assistant", "Oh nice. What was that like?"),
            ("user", "It was busy but fun. I learned a lot about clinics. What do you do for work?"),
        ],
    )
    assert client.post(f"/api/v1/sessions/{session['id']}/end").status_code == 202
    assert client.post(f"/api/v1/sessions/{session['id']}/end").status_code == 409
    report = wait_for(
        lambda: (
            (r := client.get(f"/api/v1/sessions/{session['id']}/feedback").json())
            and r.get("status") in ("ready", "insufficient_data")
            and r
        )
    )
    assert report["metrics"]["user_turns"] == 2
    assert report["metrics"]["filler_count"] == 1
    observed = [i for i in report["items"] if i["kind"] == "observed"]
    assert observed
    item_id = observed[0]["id"]
    rate = client.put(
        f"/api/v1/sessions/{session['id']}/feedback/items/{item_id}/rating", json={"rating": "useful"}
    )
    assert rate.status_code == 204
    updated = client.get(f"/api/v1/sessions/{session['id']}/feedback").json()
    assert next(i for i in updated["items"] if i["id"] == item_id)["user_rating"] == "useful"
    detail = client.get(f"/api/v1/sessions/{session['id']}").json()
    assert detail["status"] == "completed" and detail["ended_at"]


def test_preferences_roundtrip_and_validation(client: TestClient) -> None:
    prefs = client.get("/api/v1/settings/preferences").json()
    assert prefs["default_style"] == "friendly"
    updated = client.patch(
        "/api/v1/settings/preferences",
        json={"display_name": "Ash", "default_duration_minutes": 0, "retention_days": 30},
    ).json()
    assert updated["display_name"] == "Ash"
    assert updated["default_duration_minutes"] is None
    assert updated["retention_days"] == 30
    assert client.patch("/api/v1/settings/preferences", json={"unknown": 1}).status_code == 422
    assert client.patch("/api/v1/settings/preferences", json={"speech_speed": 3}).status_code == 422


def test_privacy_and_credentials_never_expose_values(client: TestClient) -> None:
    privacy = client.get("/api/v1/settings/privacy").json()
    assert privacy["audio_persisted"] is False
    assert privacy["api_bound_to_loopback"] is True
    creds = client.get("/api/v1/settings/credentials").json()
    assert {c["name"] for c in creds} == {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"}
    assert all(set(c) == {"name", "configured", "source", "used_by", "editable"} for c in creds)


def test_providers_and_diagnostics(client: TestClient) -> None:
    providers = client.get("/api/v1/providers").json()
    assert [c["kind"] for c in providers["components"]] == ["stt", "llm", "tts"]
    assert all(c["status"]["health"]["status"] == "ready" for c in providers["components"])
    selected = client.put("/api/v1/providers/tts", json={"provider": "none"}).json()
    assert selected["selection"]["provider"] == "none"
    assert client.put("/api/v1/providers/tts", json={"provider": "hacker"}).status_code == 403
    diagnostics = client.get("/api/v1/diagnostics").json()
    assert diagnostics["database"]["status"] == "ok"
    assert diagnostics["database"]["schema_revision"] == "0001"
    assert diagnostics["system"]["loopback_only"] is True
    llm_test = client.post("/api/v1/diagnostics/self-test/llm").json()
    assert llm_test["ok"] is True
    catalog = client.get("/api/v1/providers/catalog").json()
    assert any(m["id"] == "whisper-base.en" and m["recommended"] for m in catalog)


def test_progress_requires_enough_sessions(client: TestClient) -> None:
    body = client.get("/api/v1/progress").json()
    assert body["sessions_completed"] == 0
    assert body["sufficient_data"] is False
    assert "3 completed sessions" in body["message"]


def test_openapi_includes_live_protocol(client: TestClient) -> None:
    schema = client.get("/api/v1/openapi.json").json()
    components = schema["components"]["schemas"]
    assert "ClientEvent" in components and "ServerEvent" in components
    assert "ResponseAudioChunk" in components
    assert schema["info"]["x-live-protocol-version"] == 1
