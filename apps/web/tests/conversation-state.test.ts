import { describe, expect, it } from "vitest";

import {
  conversationReducer,
  initialConversationState,
  type ConversationViewState,
} from "@/features/conversation/conversation-state";
import type { ServerEvent } from "@/lib/api/types";

import { SESSION, turn } from "./fixtures";

const apply = (state: ConversationViewState, ...events: ServerEvent[]) =>
  events.reduce((s, event) => conversationReducer(s, { type: "server", event }), state);

const snapshot: ServerEvent = {
  type: "session.snapshot",
  protocol_version: 1,
  session: { ...SESSION, turns: [] },
  state: "READY",
  awaiting_begin: false,
  voice_enabled: true,
  capabilities: { voice_output: true, streaming_text: true, partial_transcripts: false, stt_languages: ["en"] },
  limits: { sample_rate: 16000, max_turn_seconds: 60, min_turn_ms: 300, max_text_chars: 2000 },
};

describe("conversationReducer", () => {
  it("takes the conversation state only from the server", () => {
    const state = apply(initialConversationState, snapshot);
    expect(state.serverState).toBe("READY");
    expect(state.connection).toBe("open");
    const listening = apply(state, { type: "session.state", state: "LISTENING", previous: "READY", reason: null, turn_id: "a", response_id: null });
    expect(listening.serverState).toBe("LISTENING");
  });

  it("replaces the pending user entry with the persisted transcript", () => {
    let state = apply(initialConversationState, snapshot);
    state = conversationReducer(state, { type: "user_turn_pending", clientTurnId: "c1" });
    expect(state.entries).toHaveLength(1);
    expect(state.entries[0].status).toBe("processing");
    state = apply(state, {
      type: "transcript.final",
      client_turn_id: "c1",
      turn: turn({ id: "t1", sequence: 0, role: "user", text: "Hello there" }),
    });
    expect(state.entries).toEqual([expect.objectContaining({ key: "t1", text: "Hello there", status: "completed" })]);
  });

  it("removes the pending entry and explains when nothing was heard", () => {
    let state = conversationReducer(apply(initialConversationState, snapshot), { type: "user_turn_pending", clientTurnId: "c1" });
    state = apply(state, { type: "transcript.empty", client_turn_id: "c1", reason: "no_speech", message: "I didn't hear anything." });
    expect(state.entries).toEqual([]);
    expect(state.notice?.message).toBe("I didn't hear anything.");
  });

  it("streams a reply sentence by sentence and settles on the persisted text", () => {
    let state = apply(
      initialConversationState,
      snapshot,
      { type: "response.started", response_id: "r1", in_reply_to: null },
      { type: "response.text.delta", response_id: "r1", index: 0, text: "Nice to meet you." },
      { type: "response.text.delta", response_id: "r1", index: 1, text: "What brings you here?" },
    );
    expect(state.activeResponseId).toBe("r1");
    expect(state.entries[0]).toMatchObject({ role: "assistant", status: "streaming", text: "Nice to meet you. What brings you here?" });
    state = apply(state, {
      type: "response.done",
      response_id: "r1",
      status: "completed",
      turn: turn({ id: "a1", sequence: 1, role: "assistant", text: "Nice to meet you. What brings you here?" }),
    });
    expect(state.activeResponseId).toBeNull();
    expect(state.entries[0]).toMatchObject({ turnId: "a1", status: "completed" });
  });

  it("drops a reply that was interrupted before any words were produced", () => {
    const state = apply(
      initialConversationState,
      snapshot,
      { type: "response.started", response_id: "r1", in_reply_to: null },
      { type: "response.done", response_id: "r1", status: "interrupted", turn: null },
    );
    expect(state.entries).toEqual([]);
  });

  it("marks a partially spoken reply as interrupted", () => {
    const state = apply(
      initialConversationState,
      snapshot,
      { type: "response.started", response_id: "r1", in_reply_to: null },
      { type: "response.text.delta", response_id: "r1", index: 0, text: "Well, I think" },
      { type: "response.done", response_id: "r1", status: "interrupted", turn: null },
    );
    expect(state.entries[0]).toMatchObject({ status: "interrupted", text: "Well, I think" });
  });

  it("separates fatal errors (state ERROR) from non-fatal notices", () => {
    let state = apply(initialConversationState, snapshot, {
      type: "error",
      code: "voice_not_found",
      message: "Voice output failed.",
      stage: "tts",
      recovery: null,
      retryable: false,
      fatal: false,
    });
    expect(state.error).toBeNull();
    expect(state.notice?.kind).toBe("warning");
    state = apply(state, { type: "error", code: "unreachable", message: "Cannot reach Ollama.", stage: "llm", recovery: "Start Ollama.", retryable: true, fatal: true });
    expect(state.error?.code).toBe("unreachable");
    state = apply(state, { type: "session.state", state: "READY", previous: "ERROR", reason: "error_dismissed", turn_id: null, response_id: null });
    expect(state.error).toBeNull();
  });

  it("records the end of the session", () => {
    const state = apply(initialConversationState, snapshot, { type: "session.ended", session_id: SESSION.id, status: "completed" });
    expect(state.ended).toBe(true);
  });
});
