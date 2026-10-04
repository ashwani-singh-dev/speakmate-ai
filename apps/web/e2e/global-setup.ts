import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

/** Generates the spoken test input with macOS `say`, padded with silence for realistic turn timing. */
export default function globalSetup(): void {
  const dir = path.resolve(__dirname, "../test-results/fixtures");
  mkdirSync(dir, { recursive: true });
  const raw = path.join(dir, "say.wav");
  const out = path.join(dir, "user-turn.wav");
  const sentence =
    process.env.SPEAKMATE_E2E_SENTENCE ??
    "Hi! Is this the line for coffee? I come here most mornings before work, and the oat latte is really good.";
  execFileSync("/usr/bin/say", ["-v", "Samantha", "--file-format=WAVE", "--data-format=LEI16@48000", "-o", raw, sentence]);
  const wav = readFileSync(raw);
  const dataIndex = wav.indexOf("data");
  const pcm = wav.subarray(dataIndex + 8);
  const lead = Buffer.alloc(48000 * 2 * 0.8); // 0.8 s of silence before speaking
  const tail = Buffer.alloc(48000 * 2 * 1.2);
  const body = Buffer.concat([lead, pcm, tail]);
  const header = Buffer.alloc(44);
  header.write("RIFF", 0);
  header.writeUInt32LE(36 + body.length, 4);
  header.write("WAVE", 8);
  header.write("fmt ", 12);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(48000, 24);
  header.writeUInt32LE(48000 * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36);
  header.writeUInt32LE(body.length, 40);
  writeFileSync(out, Buffer.concat([header, body]));
  const seconds = body.length / (48000 * 2);
  writeFileSync(path.join(dir, "user-turn.json"), JSON.stringify({ sentence, seconds }));
}
