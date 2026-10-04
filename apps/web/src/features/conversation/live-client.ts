import { WS_BASE_URL } from "@/lib/api/client";
import type { ClientEvent, ServerEvent } from "@/lib/api/types";

/** Close codes that mean "do not reconnect" (see apps/api/app/api/v1/live.py). */
const TERMINAL_CLOSE_CODES = new Set([1000, 4403, 4404, 4410, 4429]);
const BACKOFF_MS = [500, 1000, 2000, 4000, 8000];

export type ConnectionStatus = "connecting" | "open" | "reconnecting" | "closed" | "failed";

export interface LiveClientHandlers {
  onEvent: (event: ServerEvent) => void;
  onStatus: (status: ConnectionStatus, detail?: { code?: number; reason?: string }) => void;
}

export function closeReason(code: number | undefined): string {
  switch (code) {
    case 4403:
      return "This page's address is not allowed to connect to the SpeakMate API.";
    case 4404:
      return "This practice session no longer exists.";
    case 4410:
      return "This session has already ended.";
    case 4429:
      return "Too many practice sessions are open. Close other tabs and try again.";
    default:
      return "The connection to the SpeakMate API was lost.";
  }
}

export class LiveClient {
  private socket: WebSocket | null = null;
  private attempt = 0;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private disposed = false;

  constructor(
    private readonly sessionId: string,
    private readonly handlers: LiveClientHandlers,
  ) {}

  connect(): void {
    if (this.disposed) return;
    this.handlers.onStatus(this.attempt === 0 ? "connecting" : "reconnecting");
    const socket = new WebSocket(`${WS_BASE_URL}/api/v1/sessions/${this.sessionId}/live`);
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    socket.onopen = () => {
      this.attempt = 0;
      this.handlers.onStatus("open");
    };
    socket.onmessage = (message: MessageEvent<string | ArrayBuffer>) => {
      if (typeof message.data !== "string") return;
      try {
        this.handlers.onEvent(JSON.parse(message.data) as ServerEvent);
      } catch {
        // Ignore malformed frames; the server only sends JSON text frames.
      }
    };
    socket.onclose = (event) => {
      if (this.socket !== socket) return;
      this.socket = null;
      if (this.disposed) return;
      if (TERMINAL_CLOSE_CODES.has(event.code) || this.attempt >= BACKOFF_MS.length) {
        this.handlers.onStatus(event.code === 1000 ? "closed" : "failed", { code: event.code, reason: event.reason });
        return;
      }
      const delay = BACKOFF_MS[this.attempt];
      this.attempt += 1;
      this.handlers.onStatus("reconnecting", { code: event.code });
      this.retryTimer = setTimeout(() => this.connect(), delay);
    };
  }

  get isOpen(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  send(event: ClientEvent): boolean {
    if (!this.isOpen || !this.socket) return false;
    this.socket.send(JSON.stringify(event));
    return true;
  }

  sendAudio(frame: ArrayBuffer): boolean {
    if (!this.isOpen || !this.socket) return false;
    // Avoid unbounded buffering if the connection stalls.
    if (this.socket.bufferedAmount > 2_000_000) return false;
    this.socket.send(frame);
    return true;
  }

  retryNow(): void {
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.attempt = 0;
    this.socket?.close();
    this.socket = null;
    this.connect();
  }

  dispose(): void {
    this.disposed = true;
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.socket?.close(1000, "client closed");
    this.socket = null;
  }
}
