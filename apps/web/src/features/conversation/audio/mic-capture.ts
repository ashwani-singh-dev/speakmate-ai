/**
 * Browser microphone capture (the frontend side of the AudioInputProvider contract).
 * The backend never touches the microphone; it receives 16 kHz PCM frames from here.
 */

export type MicErrorCode =
  | "permission_denied"
  | "no_device"
  | "device_busy"
  | "insecure_context"
  | "unsupported"
  | "failed";

export class MicError extends Error {
  readonly code: MicErrorCode;
  readonly recovery: string;

  constructor(code: MicErrorCode, message: string, recovery: string) {
    super(message);
    this.name = "MicError";
    this.code = code;
    this.recovery = recovery;
  }
}

export interface AudioInputCapabilities {
  deviceId: string | null;
  deviceLabel: string;
  sampleRate: number;
  echoCancellation: boolean;
  noiseSuppression: boolean;
  autoGainControl: boolean;
}

export interface AudioInputProvider {
  enumerateDevices(): Promise<MediaDeviceInfo[]>;
  open(deviceId?: string): Promise<AudioInputCapabilities>;
  capture(onFrame: (pcm: ArrayBuffer) => void, options?: { preroll?: boolean }): void;
  stop(): Promise<void>;
  close(): void;
  capabilities(): AudioInputCapabilities | null;
}

export function toMicError(error: unknown): MicError {
  const name = error instanceof DOMException ? error.name : "";
  switch (name) {
    case "NotAllowedError":
    case "PermissionDeniedError":
      return new MicError(
        "permission_denied",
        "Microphone access was blocked.",
        "Allow microphone access for this site in your browser's address bar or site settings, then try again. On macOS also check System Settings → Privacy & Security → Microphone.",
      );
    case "NotFoundError":
    case "DevicesNotFoundError":
    case "OverconstrainedError":
      return new MicError(
        "no_device",
        "No microphone was found.",
        "Connect a microphone or headset, or pick a different input device, then try again.",
      );
    case "NotReadableError":
    case "TrackStartError":
    case "AbortError":
      return new MicError(
        "device_busy",
        "The microphone is in use by another app or could not start.",
        "Close other apps using the microphone (video calls, recorders), then try again.",
      );
    case "SecurityError":
      return new MicError(
        "insecure_context",
        "The browser only allows microphone access on secure pages.",
        "Open SpeakMate at http://localhost:3000 (not a network address).",
      );
    default:
      return new MicError("failed", "The microphone could not be started.", "Try again, or reload the page.");
  }
}

export function micSupported(): boolean {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof AudioWorkletNode !== "undefined"
  );
}

export class BrowserMicCapture implements AudioInputProvider {
  private stream: MediaStream | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private node: AudioWorkletNode | null = null;
  private caps: AudioInputCapabilities | null = null;
  private onFrame: ((pcm: ArrayBuffer) => void) | null = null;
  private stopWaiter: (() => void) | null = null;
  private static readonly loaded = new WeakSet<BaseAudioContext>();

  constructor(
    private readonly context: AudioContext,
    private readonly onLevel: (rms: number, peak: number) => void,
  ) {}

  async enumerateDevices(): Promise<MediaDeviceInfo[]> {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.filter((d) => d.kind === "audioinput");
  }

  async open(deviceId?: string): Promise<AudioInputCapabilities> {
    if (!window.isSecureContext) throw toMicError(new DOMException("insecure", "SecurityError"));
    if (!micSupported()) {
      throw new MicError(
        "unsupported",
        "This browser does not support live microphone capture.",
        "Use a current version of Chrome, Edge, Safari or Firefox.",
      );
    }
    this.close();
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: deviceId ? { exact: deviceId } : undefined,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (error) {
      throw toMicError(error);
    }
    try {
      if (!BrowserMicCapture.loaded.has(this.context)) {
        await this.context.audioWorklet.addModule("/worklets/pcm-capture-worklet.js");
        BrowserMicCapture.loaded.add(this.context);
      }
      this.source = this.context.createMediaStreamSource(this.stream);
      this.node = new AudioWorkletNode(this.context, "pcm-capture", { numberOfInputs: 1, numberOfOutputs: 0 });
      this.node.port.onmessage = (event: MessageEvent<{ type: string; buffer?: ArrayBuffer; rms?: number; peak?: number }>) => {
        const data = event.data;
        if (data.type === "level") this.onLevel(data.rms ?? 0, data.peak ?? 0);
        else if (data.type === "frame" && data.buffer) this.onFrame?.(data.buffer);
        else if (data.type === "stopped") {
          this.stopWaiter?.();
          this.stopWaiter = null;
        }
      };
      this.source.connect(this.node);
    } catch (error) {
      this.close();
      throw toMicError(error);
    }
    const track = this.stream.getAudioTracks()[0];
    const settings = track?.getSettings() ?? {};
    track?.addEventListener("ended", () => this.close());
    this.caps = {
      deviceId: settings.deviceId ?? null,
      deviceLabel: track?.label || "Default microphone",
      sampleRate: this.context.sampleRate,
      echoCancellation: Boolean(settings.echoCancellation),
      noiseSuppression: Boolean(settings.noiseSuppression),
      autoGainControl: Boolean(settings.autoGainControl),
    };
    return this.caps;
  }

  get isOpen(): boolean {
    return this.stream !== null && this.stream.getAudioTracks().some((t) => t.readyState === "live");
  }

  /**
   * Start streaming 16 kHz PCM frames. With `preroll`, the last ~300 ms of audio (already
   * buffered on the audio thread) is sent first, so a voice-triggered turn keeps its first syllable.
   */
  capture(onFrame: (pcm: ArrayBuffer) => void, options: { preroll?: boolean } = {}): void {
    if (!this.node) throw new MicError("failed", "The microphone is not open.", "Start the microphone first.");
    this.onFrame = onFrame;
    this.node.port.postMessage({ type: "start", preroll: options.preroll ?? false, prerollSamples: 4800 });
  }

  /** Stop streaming; resolves after the final partial frame has been delivered. */
  async stop(): Promise<void> {
    if (!this.node || !this.onFrame) return;
    const done = new Promise<void>((resolve) => {
      this.stopWaiter = resolve;
      setTimeout(resolve, 300);
    });
    this.node.port.postMessage({ type: "stop" });
    await done;
    this.onFrame = null;
  }

  /** Release the microphone entirely (the browser's recording indicator turns off). */
  close(): void {
    this.onFrame = null;
    this.node?.port.close();
    this.node?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.node = null;
    this.source = null;
    this.stream = null;
  }

  capabilities(): AudioInputCapabilities | null {
    return this.caps;
  }
}
