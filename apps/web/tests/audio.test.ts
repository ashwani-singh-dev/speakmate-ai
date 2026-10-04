import { describe, expect, it, vi } from "vitest";

import { decodePcm16 } from "@/features/conversation/audio/audio-player";
import { LevelStore, levelToDisplay } from "@/features/conversation/audio/level-store";
import { BrowserMicCapture, MicError, toMicError } from "@/features/conversation/audio/mic-capture";
import { encodeWav } from "@/features/conversation/audio/wav";

describe("audio helpers", () => {
  it("decodes little-endian 16-bit PCM", () => {
    const pcm = new Int16Array([0, 16384, -32768, 32767]);
    const base64 = btoa(String.fromCharCode(...new Uint8Array(pcm.buffer)));
    const samples = decodePcm16(base64);
    expect(Array.from(samples)).toEqual([0, 0.5, -1, 32767 / 32768]);
  });

  it("writes a valid mono 16 kHz WAV header", async () => {
    const frame = new Int16Array([1, 2, 3, 4]).buffer;
    const blob = encodeWav([frame, frame], 16000);
    const view = new DataView(await blob.arrayBuffer());
    const text = (offset: number) => String.fromCharCode(...new Uint8Array(view.buffer, offset, 4));
    expect(text(0)).toBe("RIFF");
    expect(text(8)).toBe("WAVE");
    expect(view.getUint16(22, true)).toBe(1); // mono
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint32(40, true)).toBe(16); // two 8-byte frames
  });

  it("keeps a bounded history of measured levels and maps them to a display scale", () => {
    const store = new LevelStore(3);
    [0.1, 0.2, 0.3, 0.4].forEach((v) => store.push("mic", v));
    expect(store.read("mic")).toEqual([0.2, 0.3, 0.4]);
    expect(store.read("output")).toEqual([]);
    expect(levelToDisplay(0)).toBe(0);
    expect(levelToDisplay(1)).toBe(1);
    expect(levelToDisplay(0.001)).toBe(0); // -60 dBFS is the floor
  });
});

describe("microphone permission handling", () => {
  it("explains a blocked microphone with recovery steps", () => {
    const error = toMicError(new DOMException("denied", "NotAllowedError"));
    expect(error.code).toBe("permission_denied");
    expect(error.recovery).toMatch(/site settings/);
    expect(toMicError(new DOMException("none", "NotFoundError")).code).toBe("no_device");
    expect(toMicError(new DOMException("busy", "NotReadableError")).code).toBe("device_busy");
  });

  it("rejects with a MicError when the user denies access", async () => {
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("AudioWorkletNode", class {});
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValue(new DOMException("denied", "NotAllowedError")) },
    });
    const capture = new BrowserMicCapture({} as AudioContext, () => {});
    await expect(capture.open()).rejects.toBeInstanceOf(MicError);
    await expect(capture.open()).rejects.toMatchObject({ code: "permission_denied" });
    expect(capture.isOpen).toBe(false);
  });
});
