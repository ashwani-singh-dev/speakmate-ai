/**
 * View state for the live studio. The conversation state itself (`serverState`)
 * is never invented here: it only changes when the server broadcasts it.
 * This module is pure and has unit tests.
 */
import type { ConnectionStatus } from "@/features/conversation/live-client";
import type {
  ConversationStateName,
  ErrorEvent,
  ServerEvent,
  SessionDetail,
  SessionSnapshot,
  Turn,
  TurnMetrics,
} from "@/lib/api/types";

export interface TranscriptEntry {
  key: string;
  role: "user" | "assistant";
  text: string;
  status: "completed" | "interrupted" | "streaming" | "processing";
  source?: Turn["source"];
  turnId?: string;
  responseId?: string;
}

export interface Notice {
  kind: "info" | "warning";
  message: string;
}

export interface ConversationViewState {
  connection: ConnectionStatus;
  connectionDetail?: string;
  serverState: ConversationStateName;
  session: SessionDetail | null;
  awaitingBegin: boolean;
  voiceEnabled: boolean;
  capabilities: SessionSnapshot["capabilities"] | null;
  limits: SessionSnapshot["limits"] | null;
  entries: TranscriptEntry[];
  activeResponseId: string | null;
  error: ErrorEvent | null;
  notice: Notice | null;
  lastMetrics: TurnMetrics | null;
  ended: boolean;
}

export const initialConversationState: ConversationViewState = {
  connection: "connecting",
  serverState: "IDLE",
  session: null,
  awaitingBegin: false,
  voiceEnabled: true,
  capabilities: null,
  limits: null,
  entries: [],
  activeResponseId: null,
  error: null,
  notice: null,
  lastMetrics: null,
  ended: false,
};

export type ConversationAction =
  | { type: "connection"; status: ConnectionStatus; detail?: string }
  | { type: "server"; event: ServerEvent }
  | { type: "user_turn_pending"; clientTurnId: string; text?: string }
  | { type: "user_turn_cancelled"; clientTurnId: string }
  | { type: "notice"; notice: Notice | null }
  | { type: "voice"; enabled: boolean };

function turnEntry(turn: Turn): TranscriptEntry {
  return {
    key: turn.id,
    role: turn.role,
    text: turn.text,
    status: turn.status,
    source: turn.source,
    turnId: turn.id,
  };
}

function joinText(current: string, delta: string): string {
  if (!current) return delta;
  return /\s$/.test(current) || /^[\s,.!?;:]/.test(delta) ? current + delta : `${current} ${delta}`;
}

export function conversationReducer(
  state: ConversationViewState,
  action: ConversationAction,
): ConversationViewState {
  switch (action.type) {
    case "connection":
      return { ...state, connection: action.status, connectionDetail: action.detail };
    case "notice":
      return { ...state, notice: action.notice };
    case "voice":
      return { ...state, voiceEnabled: action.enabled };
    case "user_turn_pending": {
      const key = `pending-${action.clientTurnId}`;
      if (state.entries.some((e) => e.key === key)) return state;
      return {
        ...state,
        notice: null,
        entries: [
          ...state.entries,
          { key, role: "user", text: action.text ?? "", status: "processing", source: action.text ? "text" : "voice" },
        ],
      };
    }
    case "user_turn_cancelled":
      return { ...state, entries: state.entries.filter((e) => e.key !== `pending-${action.clientTurnId}`) };
    case "server":
      return applyServerEvent(state, action.event);
  }
}

function applyServerEvent(state: ConversationViewState, event: ServerEvent): ConversationViewState {
  switch (event.type) {
    case "session.snapshot":
      return {
        ...state,
        connection: "open",
        serverState: event.state,
        session: event.session,
        awaitingBegin: event.awaiting_begin,
        voiceEnabled: event.voice_enabled,
        capabilities: event.capabilities,
        limits: event.limits,
        entries: event.session.turns.map(turnEntry),
        activeResponseId: null,
        error: event.state === "ERROR" ? state.error : null,
      };
    case "session.state":
      return {
        ...state,
        serverState: event.state,
        // Leaving ERROR (retry, dismiss, or speaking again) clears the error.
        error: event.state === "ERROR" ? state.error : null,
        awaitingBegin: event.state === "READY" || event.state === "IDLE" ? state.awaitingBegin : false,
      };
    case "transcript.final": {
      const key = `pending-${event.client_turn_id}`;
      const entry = turnEntry(event.turn);
      const exists = state.entries.some((e) => e.key === key);
      return {
        ...state,
        entries: exists ? state.entries.map((e) => (e.key === key ? entry : e)) : [...state.entries, entry],
      };
    }
    case "transcript.empty":
      return {
        ...state,
        entries: state.entries.filter((e) => e.key !== `pending-${event.client_turn_id}`),
        notice: { kind: "info", message: event.message },
      };
    case "response.started":
      return {
        ...state,
        activeResponseId: event.response_id,
        entries: [
          ...state.entries,
          { key: `response-${event.response_id}`, role: "assistant", text: "", status: "streaming", responseId: event.response_id },
        ],
      };
    case "response.text.delta":
      return {
        ...state,
        entries: state.entries.map((e) =>
          e.responseId === event.response_id ? { ...e, text: joinText(e.text, event.text) } : e,
        ),
      };
    case "response.done": {
      const key = `response-${event.response_id}`;
      let entries: TranscriptEntry[];
      if (event.status === "failed") {
        entries = state.entries.filter((e) => e.key !== key);
      } else {
        entries = state.entries.flatMap((e) => {
          if (e.key !== key) return [e];
          if (event.turn) return [{ ...turnEntry(event.turn), key, responseId: event.response_id }];
          // Interrupted before any text was produced: nothing was said, so nothing to show.
          return e.text ? [{ ...e, status: "interrupted" as const }] : [];
        });
      }
      return {
        ...state,
        entries,
        activeResponseId: state.activeResponseId === event.response_id ? null : state.activeResponseId,
      };
    }
    case "metrics.turn":
      return { ...state, lastMetrics: event };
    case "error":
      if (event.fatal) {
        return {
          ...state,
          error: event,
          entries: state.entries.filter((e) => !(e.status === "processing" && event.stage !== "stt")),
        };
      }
      return { ...state, notice: { kind: "warning", message: event.message } };
    case "session.notice":
      return { ...state, notice: { kind: "info", message: event.message } };
    case "session.ended":
      return { ...state, ended: true, activeResponseId: null };
    case "response.audio.chunk":
    case "response.audio.done":
    case "pong":
      return state;
  }
}

/** Human-readable state, for the visible label and the screen-reader announcement. */
export const STATE_COPY: Record<ConversationStateName, { label: string; announce: string }> = {
  IDLE: { label: "Connecting", announce: "Connecting to your practice partner." },
  READY: { label: "Your turn", announce: "Your turn. Press the microphone button to speak." },
  LISTENING: { label: "Listening", announce: "Listening. Press again when you have finished speaking." },
  TRANSCRIBING: { label: "Transcribing", announce: "Converting your speech to text." },
  THINKING: { label: "Thinking", announce: "Your partner is preparing a reply." },
  SPEAKING: { label: "Speaking", announce: "Your partner is speaking." },
  INTERRUPTED: { label: "Interrupted", announce: "Reply stopped." },
  PAUSED: { label: "Paused", announce: "Session paused." },
  COMPLETED: { label: "Ended", announce: "Session ended." },
  ERROR: { label: "Needs attention", announce: "Something went wrong. See the message for how to recover." },
};
