"use client";

import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";

import { AudioPlayer } from "@/features/conversation/audio/audio-player";
import { LevelStore } from "@/features/conversation/audio/level-store";
import { VoiceActivityDetector } from "@/features/conversation/audio/vad";
import {
  BrowserMicCapture,
  MicError,
  micSupported,
  type AudioInputCapabilities,
} from "@/features/conversation/audio/mic-capture";
import {
  conversationReducer,
  initialConversationState,
  type ConversationViewState,
} from "@/features/conversation/conversation-state";
import { LiveClient, closeReason } from "@/features/conversation/live-client";
import type { ServerEvent } from "@/lib/api/types";
import { newId } from "@/lib/utils";

export type MicStatus = "idle" | "requesting" | "ready" | "blocked" | "unsupported";
export interface Recording {
  turnId: string;
  startedAt: number;
  /** "vad": started by hands-free voice detection; it also ends automatically after a pause. */
  source: "manual" | "vad";
}
export interface LiveOptions {
  /** Detect speech automatically instead of push-to-talk. */
  handsFree: boolean;
  /** Hands-free only: speaking while the partner talks interrupts it (headphones recommended). */
  voiceInterrupts: boolean;
}
const MIN_TURN_MS = 250;
const CAN_TALK = new Set(["READY", "ERROR", "INTERRUPTED", "THINKING", "SPEAKING"]);
// Hands-free listens in these states; SPEAKING too when voice interrupts are allowed.
const HANDS_FREE_LISTEN = new Set(["READY", "INTERRUPTED"]);

export interface LiveConversation {
  state: ConversationViewState;
  levels: LevelStore;
  outputLevel: () => number;
  mic: { status: MicStatus; error: MicError | null; info: AudioInputCapabilities | null };
  recording: Recording | null;
  started: boolean;
  begin: (options?: { withMic?: boolean }) => Promise<void>;
  startTalking: (options?: { source?: "manual" | "vad" }) => Promise<void>;
  stopTalking: () => Promise<void>;
  cancelTalking: () => Promise<void>;
  sendText: (text: string) => boolean;
  stopSpeaking: () => void;
  pause: () => void;
  resume: () => void;
  end: () => boolean;
  retry: () => void;
  dismissError: () => void;
  dismissNotice: () => void;
  setVoiceEnabled: (enabled: boolean) => void;
  reconnect: () => void;
}

export function useLiveConversation(
  sessionId: string,
  options: LiveOptions = { handsFree: false, voiceInterrupts: false },
): LiveConversation {
  const [state, dispatch] = useReducer(conversationReducer, initialConversationState);
  const levels = useMemo(() => new LevelStore(48), []);
  const stateRef = useRef(state);
  const clientRef = useRef<LiveClient | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const micRef = useRef<BrowserMicCapture | null>(null);
  const playerRef = useRef<AudioPlayer | null>(null);
  const recordingRef = useRef<Recording | null>(null);
  const [recording, setRecording] = useState<Recording | null>(null);
  const vad = useMemo(() => new VoiceActivityDetector(), []);
  const optionsRef = useRef(options);
  const startedRef = useRef(false);
  const vadArmedRef = useRef(false);
  const vadHandlerRef = useRef<(rms: number) => void>(() => {});
  const [micStatus, setMicStatus] = useState<MicStatus>("idle");
  const [micError, setMicError] = useState<MicError | null>(null);
  const [micInfo, setMicInfo] = useState<AudioInputCapabilities | null>(null);
  const [started, setStarted] = useState(false);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    optionsRef.current = options;
    vadArmedRef.current = false; // re-arm with a fresh cooldown when the mode changes
  }, [options]);

  const setRecordingState = useCallback((value: Recording | null) => {
    recordingRef.current = value;
    setRecording(value);
  }, []);

  const stopLocalCapture = useCallback(async () => {
    const mic = micRef.current;
    setRecordingState(null);
    if (mic) await mic.stop();
  }, [setRecordingState]);

  // --- server events that drive audio (kept out of React state) ------------------------
  const handleEvent = useCallback(
    (event: ServerEvent) => {
      const player = playerRef.current;
      switch (event.type) {
        case "response.started":
          if (player?.activeResponse && player.activeResponse !== event.response_id) player.stop();
          break;
        case "response.audio.chunk":
          if (player && stateRef.current.voiceEnabled) {
            player.enqueue(event.response_id, event.pcm_base64, event.sample_rate);
          }
          break;
        case "response.audio.done":
          if (player && player.activeResponse === event.response_id) {
            player.markDone(event.response_id);
          } else if (event.chunks > 0) {
            // Audio was not played here (voice muted or already stopped): tell the server,
            // so it does not wait for playback that will never happen.
            clientRef.current?.send({ type: "playback.finished", response_id: event.response_id });
          }
          break;
        case "response.done":
          if (event.status !== "completed" && player?.activeResponse === event.response_id) player.stop();
          break;
        case "session.state":
          // The server stopped listening on its own (e.g. the turn reached the time limit).
          if (event.previous === "LISTENING" && event.state !== "LISTENING" && recordingRef.current) {
            void stopLocalCapture();
          }
          if (event.state === "PAUSED" || event.state === "COMPLETED") player?.stop();
          break;
        case "session.ended":
          player?.stop();
          micRef.current?.close();
          break;
        default:
          break;
      }
      dispatch({ type: "server", event });
    },
    [stopLocalCapture],
  );

  const handleEventRef = useRef(handleEvent);
  useEffect(() => {
    handleEventRef.current = handleEvent;
  }, [handleEvent]);

  useEffect(() => {
    const client = new LiveClient(sessionId, {
      onEvent: (event) => handleEventRef.current(event),
      onStatus: (status, detail) =>
        dispatch({
          type: "connection",
          status,
          detail: status === "failed" || status === "closed" ? closeReason(detail?.code) : undefined,
        }),
    });
    clientRef.current = client;
    client.connect();
    return () => {
      client.dispose();
      clientRef.current = null;
      playerRef.current?.dispose();
      playerRef.current = null;
      micRef.current?.close();
      micRef.current = null;
      void contextRef.current?.close();
      contextRef.current = null;
    };
  }, [sessionId]);

  // --- audio setup (must run inside a user gesture) --------------------------------------
  const ensureAudio = useCallback(async (): Promise<AudioContext> => {
    let context = contextRef.current;
    if (!context) {
      context = new AudioContext({ latencyHint: "interactive" });
      contextRef.current = context;
      playerRef.current = new AudioPlayer(context, {
        onStart: (responseId) => clientRef.current?.send({ type: "playback.started", response_id: responseId }),
        onEnd: (responseId) => clientRef.current?.send({ type: "playback.finished", response_id: responseId }),
      });
    }
    if (context.state === "suspended") await context.resume();
    return context;
  }, []);

  const openMic = useCallback(async (): Promise<boolean> => {
    if (micRef.current?.isOpen) return true;
    if (!micSupported()) {
      setMicStatus("unsupported");
      setMicError(
        new MicError("unsupported", "This browser cannot capture the microphone.", "Use a current Chrome, Edge, Safari or Firefox."),
      );
      return false;
    }
    setMicStatus("requesting");
    try {
      const context = await ensureAudio();
      const mic =
        micRef.current ??
        new BrowserMicCapture(context, (rms) => {
          levels.push("mic", rms);
          vadHandlerRef.current(rms);
        });
      micRef.current = mic;
      setMicInfo(await mic.open());
      setMicStatus("ready");
      setMicError(null);
      return true;
    } catch (error) {
      const micErr = error instanceof MicError ? error : new MicError("failed", "The microphone could not start.", "Try again.");
      setMicError(micErr);
      setMicStatus(micErr.code === "unsupported" ? "unsupported" : "blocked");
      return false;
    }
  }, [ensureAudio, levels]);

  const begin = useCallback(
    async ({ withMic = true }: { withMic?: boolean } = {}) => {
      await ensureAudio();
      if (withMic) await openMic();
      setStarted(true);
      startedRef.current = true;
      clientRef.current?.send({ type: "session.begin" });
    },
    [ensureAudio, openMic],
  );

  // --- talking ---------------------------------------------------------------------------
  const startTalking = useCallback(
    async ({ source = "manual" }: { source?: "manual" | "vad" } = {}) => {
      if (recordingRef.current) return;
      const current = stateRef.current;
      if (!CAN_TALK.has(current.serverState) || !clientRef.current?.isOpen) return;
      if (!(await openMic())) return;
      const interrupt = current.serverState === "THINKING" || current.serverState === "SPEAKING";
      if (interrupt) playerRef.current?.stop(); // silence the partner immediately
      const turnId = newId();
      if (!clientRef.current?.send({ type: "input_audio.start", turn_id: turnId, sample_rate: 16000, interrupt })) return;
      if (source === "manual") levels.clear("mic");
      micRef.current?.capture(
        (frame) => {
          clientRef.current?.sendAudio(frame);
        },
        // Voice-triggered turns include the audio that triggered detection.
        { preroll: source === "vad" },
      );
      setRecordingState({ turnId, startedAt: performance.now(), source });
      dispatch({ type: "notice", notice: null });
    },
    [levels, openMic, setRecordingState],
  );

  const stopTalking = useCallback(async () => {
    const current = recordingRef.current;
    if (!current) return;
    await stopLocalCapture();
    const elapsed = performance.now() - current.startedAt;
    if (elapsed < MIN_TURN_MS) {
      clientRef.current?.send({ type: "input_audio.cancel", turn_id: current.turnId });
      dispatch({
        type: "notice",
        notice: { kind: "info", message: "That was very short. Tap the microphone, speak, then tap again to send." },
      });
      return;
    }
    if (clientRef.current?.send({ type: "input_audio.commit", turn_id: current.turnId })) {
      dispatch({ type: "user_turn_pending", clientTurnId: current.turnId });
    }
  }, [stopLocalCapture]);

  // --- hands-free: voice activity detection on real microphone levels ----------------------
  useEffect(() => {
    vadHandlerRef.current = (rms: number) => {
      const { handsFree, voiceInterrupts } = optionsRef.current;
      if (!handsFree || !startedRef.current || !clientRef.current?.isOpen) return;
      const now = performance.now();
      const current = recordingRef.current;
      if (current) {
        // Only voice-started turns end automatically; a manual turn ends when the user says so.
        if (current.source === "vad" && vad.update(rms, now) === "speech_end") void stopTalking();
        return;
      }
      const serverState = stateRef.current.serverState;
      const listening = HANDS_FREE_LISTEN.has(serverState) || (voiceInterrupts && serverState === "SPEAKING");
      if (!listening) {
        vadArmedRef.current = false;
        return;
      }
      if (!vadArmedRef.current) {
        vad.arm(now); // cooldown avoids triggering on the tail of the partner's voice
        vadArmedRef.current = true;
      }
      if (vad.update(rms, now) === "speech_start") void startTalking({ source: "vad" });
    };
  }, [vad, startTalking, stopTalking]);

  const cancelTalking = useCallback(async () => {
    const current = recordingRef.current;
    if (!current) return;
    await stopLocalCapture();
    clientRef.current?.send({ type: "input_audio.cancel", turn_id: current.turnId });
  }, [stopLocalCapture]);

  const sendText = useCallback((text: string): boolean => {
    const trimmed = text.trim();
    if (!trimmed) return false;
    const turnId = newId();
    playerRef.current?.stop();
    if (!clientRef.current?.send({ type: "text_input", turn_id: turnId, text: trimmed })) return false;
    dispatch({ type: "user_turn_pending", clientTurnId: turnId, text: trimmed });
    return true;
  }, []);

  const stopSpeaking = useCallback(() => {
    playerRef.current?.stop();
    clientRef.current?.send({ type: "response.cancel", response_id: stateRef.current.activeResponseId });
  }, []);

  const pause = useCallback(() => {
    void cancelTalking();
    playerRef.current?.stop();
    clientRef.current?.send({ type: "session.pause" });
    micRef.current?.close(); // release the microphone while paused
    setMicStatus((s) => (s === "ready" ? "idle" : s));
  }, [cancelTalking]);

  const resume = useCallback(() => {
    clientRef.current?.send({ type: "session.resume" });
  }, []);

  const end = useCallback((): boolean => {
    void cancelTalking();
    playerRef.current?.stop();
    micRef.current?.close();
    return clientRef.current?.send({ type: "session.end", reason: "user_ended" }) ?? false;
  }, [cancelTalking]);

  const retry = useCallback(() => {
    clientRef.current?.send({ type: "turn.retry" });
  }, []);

  const dismissError = useCallback(() => {
    clientRef.current?.send({ type: "error.dismiss" });
  }, []);

  const dismissNotice = useCallback(() => dispatch({ type: "notice", notice: null }), []);

  const setVoiceEnabled = useCallback((enabled: boolean) => {
    if (!enabled) playerRef.current?.stop();
    dispatch({ type: "voice", enabled });
    clientRef.current?.send({ type: "session.update", voice_enabled: enabled });
  }, []);

  const reconnect = useCallback(() => clientRef.current?.retryNow(), []);
  const outputLevel = useCallback(() => playerRef.current?.outputLevel() ?? 0, []);

  return {
    state,
    levels,
    outputLevel,
    mic: { status: micStatus, error: micError, info: micInfo },
    recording,
    started,
    begin,
    startTalking,
    stopTalking,
    cancelTalking,
    sendText,
    stopSpeaking,
    pause,
    resume,
    end,
    retry,
    dismissError,
    dismissNotice,
    setVoiceEnabled,
    reconnect,
  };
}
