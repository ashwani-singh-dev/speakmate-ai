import { describe, expect, it } from "vitest";

import { DEFAULT_VAD, VoiceActivityDetector } from "@/features/conversation/audio/vad";

const db = (value: number) => 10 ** (value / 20);

/** Feed `ms` of a constant level in 50 ms steps; returns events with their times. */
function feed(vad: VoiceActivityDetector, start: number, ms: number, levelDb: number) {
  const events: [string, number][] = [];
  for (let t = start; t < start + ms; t += 50) {
    const event = vad.update(db(levelDb), t);
    if (event) events.push([event, t]);
  }
  return events;
}

describe("VoiceActivityDetector", () => {
  it("detects speech after the onset time and ends it after a pause", () => {
    const vad = new VoiceActivityDetector();
    vad.arm(0);
    expect(feed(vad, 0, 1000, -70)).toEqual([]); // quiet room, cooldown passes
    const start = feed(vad, 1000, 600, -22);
    expect(start).toEqual([["speech_start", 1000 + DEFAULT_VAD.startMs]]);
    expect(vad.isSpeaking).toBe(true);
    // A short gap inside speech (300 ms) does not end the turn.
    expect(feed(vad, 1600, 300, -70)).toEqual([]);
    expect(feed(vad, 1900, 400, -24)).toEqual([]);
    const end = feed(vad, 2300, 1500, -70);
    expect(end).toHaveLength(1);
    expect(end[0][0]).toBe("speech_end");
    expect(end[0][1]).toBeGreaterThanOrEqual(2300 + DEFAULT_VAD.endMs);
  });

  it("ignores brief clicks shorter than the onset time", () => {
    const vad = new VoiceActivityDetector();
    vad.arm(0);
    feed(vad, 0, 800, -70);
    expect(feed(vad, 800, 100, -15)).toEqual([]);
    expect(feed(vad, 900, 500, -70)).toEqual([]);
  });

  it("does not trigger during the cooldown after arming", () => {
    const vad = new VoiceActivityDetector();
    vad.arm(0);
    expect(feed(vad, 0, DEFAULT_VAD.cooldownMs - 50, -20)).toEqual([]);
  });

  it("adapts to steady background noise instead of treating it as speech", () => {
    const vad = new VoiceActivityDetector();
    vad.arm(0);
    // A steady fan at -45 dBFS: the noise floor rises to meet it, so it never counts as speech.
    expect(feed(vad, 0, 5000, -45)).toEqual([]);
    expect(vad.thresholds().noiseDb).toBeGreaterThan(-50);
    // Speech well above the fan is still detected.
    expect(feed(vad, 5000, 500, -20).map(([event]) => event)).toEqual(["speech_start"]);
  });
});
