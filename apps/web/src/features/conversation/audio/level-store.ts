/**
 * A tiny external store for high-frequency audio levels. Components that draw
 * levels read it inside requestAnimationFrame instead of re-rendering React trees
 * 20 times per second. Values are only ever written from real measurements.
 */
export type LevelSource = "mic" | "output";

export class LevelStore {
  private history: Record<LevelSource, number[]> = { mic: [], output: [] };
  private readonly size: number;

  constructor(size = 48) {
    this.size = size;
  }

  push(source: LevelSource, rms: number): void {
    const list = this.history[source];
    list.push(rms);
    if (list.length > this.size) list.shift();
  }

  clear(source?: LevelSource): void {
    if (source) this.history[source] = [];
    else this.history = { mic: [], output: [] };
  }

  read(source: LevelSource): readonly number[] {
    return this.history[source];
  }

  latest(source: LevelSource): number {
    const list = this.history[source];
    return list.length ? list[list.length - 1] : 0;
  }
}

/** Map RMS (0..1) to a perceptual 0..1 display value (dBFS from -60 to 0). */
export function levelToDisplay(rms: number): number {
  if (rms <= 0) return 0;
  const db = 20 * Math.log10(rms);
  return Math.min(1, Math.max(0, (db + 60) / 60));
}
