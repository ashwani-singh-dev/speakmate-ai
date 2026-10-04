/**
 * Energy-based voice activity detection for hands-free mode.
 *
 * Fed with real RMS measurements from the microphone worklet (~every 50 ms). It keeps
 * an adaptive estimate of the background noise floor and uses hysteresis:
 *   - speech starts after the level stays above the start threshold for `startMs`;
 *   - speech ends after the level stays below the (lower) stop threshold for `endMs`.
 * It is deliberately simple and transparent; the server still rejects silence and
 * the speech recogniser decides what was said.
 */
export interface VadConfig {
  /** Minimum start threshold in dBFS, whatever the noise floor. */
  floorDb: number;
  /** How far above the noise floor speech must be to start (dB). */
  startMarginDb: number;
  /** How far above the noise floor the level may drop before counting as silence (dB). */
  stopMarginDb: number;
  startMs: number;
  endMs: number;
  /** Ignore input for this long after arming (e.g. right after the partner stops speaking). */
  cooldownMs: number;
}

export const DEFAULT_VAD: VadConfig = {
  floorDb: -46,
  startMarginDb: 12,
  stopMarginDb: 7,
  startMs: 150,
  endMs: 900,
  cooldownMs: 600,
};

export type VadEvent = "speech_start" | "speech_end" | null;

const toDb = (rms: number) => (rms > 1e-6 ? 20 * Math.log10(rms) : -120);

export class VoiceActivityDetector {
  private noiseDb = -60;
  private speaking = false;
  private aboveSince: number | null = null;
  private belowSince: number | null = null;
  private armedAt = 0;

  constructor(private readonly config: VadConfig = DEFAULT_VAD) {}

  get isSpeaking(): boolean {
    return this.speaking;
  }

  /** Reset and wait `cooldownMs` before detecting again. */
  arm(nowMs: number): void {
    this.speaking = false;
    this.aboveSince = null;
    this.belowSince = null;
    this.armedAt = nowMs;
  }

  thresholds(): { startDb: number; stopDb: number; noiseDb: number } {
    const startDb = Math.max(this.config.floorDb, this.noiseDb + this.config.startMarginDb);
    const stopDb = Math.max(this.config.floorDb - 4, this.noiseDb + this.config.stopMarginDb);
    return { startDb, stopDb, noiseDb: this.noiseDb };
  }

  update(rms: number, nowMs: number): VadEvent {
    const db = toDb(rms);
    if (!this.speaking) {
      // Track the noise floor while nobody is speaking: fall fast, rise slowly.
      this.noiseDb = db < this.noiseDb ? this.noiseDb * 0.7 + db * 0.3 : this.noiseDb * 0.98 + db * 0.02;
    }
    if (nowMs - this.armedAt < this.config.cooldownMs) return null;
    const { startDb, stopDb } = this.thresholds();

    if (!this.speaking) {
      if (db >= startDb) {
        this.aboveSince ??= nowMs;
        if (nowMs - this.aboveSince >= this.config.startMs) {
          this.speaking = true;
          this.belowSince = null;
          return "speech_start";
        }
      } else {
        this.aboveSince = null;
      }
      return null;
    }

    if (db < stopDb) {
      this.belowSince ??= nowMs;
      if (nowMs - this.belowSince >= this.config.endMs) {
        this.speaking = false;
        this.aboveSince = null;
        return "speech_end";
      }
    } else {
      this.belowSince = null;
    }
    return null;
  }
}
