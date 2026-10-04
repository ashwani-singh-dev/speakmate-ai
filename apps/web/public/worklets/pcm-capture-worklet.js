/* SpeakMate microphone worklet.
 *
 * Runs on the audio rendering thread. It:
 *  - measures the real input level (RMS / peak) and posts it ~20 times per second;
 *  - continuously downmixes to mono and resamples to 16 kHz (box-filter decimator,
 *    adequate for speech recognition) into a short ring buffer (~0.5 s);
 *  - while recording, converts to signed 16-bit PCM and posts 100 ms frames to the
 *    main thread as transferable ArrayBuffers. `{type: "start", preroll: true}` first
 *    sends the ring buffer, so speech that triggered hands-free detection is not clipped.
 *
 * Audio leaves this thread only after the main thread sends {type: "start"}.
 */
const TARGET_RATE = 16000;
const FRAME_SAMPLES = 1600; // 100 ms at 16 kHz
const RING_SAMPLES = 8000; // 500 ms of pre-roll
const LEVEL_INTERVAL_S = 0.05;

class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.recording = false;
    this.step = TARGET_RATE / sampleRate; // output samples per input sample
    this.phase = 0;
    this.acc = 0;
    this.accCount = 0;
    this.ring = new Int16Array(RING_SAMPLES);
    this.ringWrite = 0;
    this.ringFilled = 0;
    this.frame = new Int16Array(FRAME_SAMPLES);
    this.frameOffset = 0;
    this.levelSum = 0;
    this.levelPeak = 0;
    this.levelCount = 0;
    this.port.onmessage = (event) => {
      const data = event.data || {};
      if (data.type === "start") {
        this.frameOffset = 0;
        if (data.preroll) this.flushRing(data.prerollSamples || RING_SAMPLES);
        this.recording = true;
      } else if (data.type === "stop") {
        this.flushFrame();
        this.recording = false;
        this.port.postMessage({ type: "stopped" });
      }
    };
  }

  flushRing(maxSamples) {
    const count = Math.min(this.ringFilled, maxSamples);
    const start = (this.ringWrite - count + RING_SAMPLES) % RING_SAMPLES;
    for (let i = 0; i < count; i++) this.pushFrameSample(this.ring[(start + i) % RING_SAMPLES]);
  }

  flushFrame() {
    if (this.frameOffset > 0) {
      const partial = this.frame.slice(0, this.frameOffset);
      this.port.postMessage({ type: "frame", buffer: partial.buffer }, [partial.buffer]);
      this.frameOffset = 0;
    }
  }

  pushFrameSample(value) {
    this.frame[this.frameOffset++] = value;
    if (this.frameOffset === FRAME_SAMPLES) {
      const full = this.frame;
      this.port.postMessage({ type: "frame", buffer: full.buffer }, [full.buffer]);
      this.frame = new Int16Array(FRAME_SAMPLES);
      this.frameOffset = 0;
    }
  }

  emit(value) {
    const clamped = Math.max(-1, Math.min(1, value));
    const sample = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    this.ring[this.ringWrite] = sample;
    this.ringWrite = (this.ringWrite + 1) % RING_SAMPLES;
    if (this.ringFilled < RING_SAMPLES) this.ringFilled++;
    if (this.recording) this.pushFrameSample(sample);
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || !input[0]) return true;
    const channels = input.length;
    const length = input[0].length;
    for (let i = 0; i < length; i++) {
      let sample = 0;
      for (let c = 0; c < channels; c++) sample += input[c][i];
      sample /= channels;

      this.levelSum += sample * sample;
      this.levelCount += 1;
      const magnitude = sample < 0 ? -sample : sample;
      if (magnitude > this.levelPeak) this.levelPeak = magnitude;

      this.acc += sample;
      this.accCount += 1;
      this.phase += this.step;
      if (this.phase >= 1) {
        this.phase -= 1;
        this.emit(this.acc / this.accCount);
        this.acc = 0;
        this.accCount = 0;
      }
    }
    if (this.levelCount >= sampleRate * LEVEL_INTERVAL_S) {
      this.port.postMessage({
        type: "level",
        rms: Math.sqrt(this.levelSum / this.levelCount),
        peak: this.levelPeak,
      });
      this.levelSum = 0;
      this.levelPeak = 0;
      this.levelCount = 0;
    }
    return true;
  }
}

registerProcessor("pcm-capture", PcmCaptureProcessor);
