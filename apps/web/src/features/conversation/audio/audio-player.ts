/**
 * Sequential playback of PCM chunks for one response at a time.
 *
 * - Chunks for a response are scheduled back to back on a single AudioContext,
 *   so playback never overlaps.
 * - Starting a different response, or calling stop(), stops everything at once.
 * - `onStart` fires when the first chunk actually begins playing (not when it
 *   arrives), so the UI never claims the partner is speaking before it is audible.
 * - `onEnd` fires once all chunks have played and the server said no more will come.
 */

export interface PlayerCallbacks {
  onStart: (responseId: string) => void;
  onEnd: (responseId: string) => void;
}

export function decodePcm16(base64: string): Float32Array<ArrayBuffer> {
  const binary = atob(base64);
  const view = new DataView(new ArrayBuffer(binary.length));
  for (let i = 0; i < binary.length; i++) view.setUint8(i, binary.charCodeAt(i));
  const samples = new Float32Array(Math.floor(binary.length / 2));
  for (let i = 0; i < samples.length; i++) samples[i] = view.getInt16(i * 2, true) / 0x8000;
  return samples;
}

export class AudioPlayer {
  private readonly gain: GainNode;
  readonly analyser: AnalyserNode;
  private active: string | null = null;
  private sources = new Set<AudioBufferSourceNode>();
  private nextTime = 0;
  private started = false;
  private audioDone = false;
  private startTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly levelBuffer: Float32Array<ArrayBuffer>;

  constructor(
    private readonly context: AudioContext,
    private readonly callbacks: PlayerCallbacks,
  ) {
    this.gain = context.createGain();
    this.analyser = context.createAnalyser();
    this.analyser.fftSize = 1024;
    this.levelBuffer = new Float32Array(this.analyser.fftSize);
    this.gain.connect(this.analyser);
    this.analyser.connect(context.destination);
  }

  get activeResponse(): string | null {
    return this.active;
  }

  get isPlaying(): boolean {
    return this.sources.size > 0;
  }

  enqueue(responseId: string, pcmBase64: string, sampleRate: number): void {
    if (responseId !== this.active) {
      this.stop();
      this.active = responseId;
    }
    const samples = decodePcm16(pcmBase64);
    if (samples.length === 0) return;
    const buffer = this.context.createBuffer(1, samples.length, sampleRate);
    buffer.copyToChannel(samples, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain);
    const when = Math.max(this.context.currentTime + 0.04, this.nextTime);
    source.start(when);
    this.nextTime = when + buffer.duration;
    this.sources.add(source);
    source.onended = () => {
      this.sources.delete(source);
      this.maybeFinish(responseId);
    };
    if (!this.started) {
      this.started = true;
      const delay = Math.max(0, (when - this.context.currentTime) * 1000);
      this.startTimer = setTimeout(() => {
        this.startTimer = null;
        if (this.active === responseId) this.callbacks.onStart(responseId);
      }, delay);
    }
  }

  /** The server finished sending audio for this response. */
  markDone(responseId: string): void {
    if (responseId !== this.active) {
      return;
    }
    this.audioDone = true;
    this.maybeFinish(responseId);
  }

  private maybeFinish(responseId: string): void {
    if (this.active !== responseId || !this.audioDone || this.sources.size > 0) return;
    const hadAudio = this.started;
    this.reset();
    if (hadAudio) this.callbacks.onEnd(responseId);
  }

  /** Stop immediately and forget the current response. */
  stop(): void {
    for (const source of this.sources) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // already stopped
      }
      source.disconnect();
    }
    this.reset();
  }

  private reset(): void {
    if (this.startTimer) clearTimeout(this.startTimer);
    this.startTimer = null;
    this.sources.clear();
    this.active = null;
    this.started = false;
    this.audioDone = false;
    this.nextTime = 0;
  }

  setMuted(muted: boolean): void {
    this.gain.gain.setTargetAtTime(muted ? 0 : 1, this.context.currentTime, 0.01);
  }

  /** RMS of what is actually being played right now (0 when silent). */
  outputLevel(): number {
    if (this.sources.size === 0) return 0;
    this.analyser.getFloatTimeDomainData(this.levelBuffer);
    let sum = 0;
    for (const v of this.levelBuffer) sum += v * v;
    return Math.sqrt(sum / this.levelBuffer.length);
  }

  dispose(): void {
    this.stop();
    this.gain.disconnect();
    this.analyser.disconnect();
  }
}
