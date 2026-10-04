import { defineConfig } from "@playwright/test";
import path from "node:path";

/**
 * End-to-end tests drive the real browser audio path with Chrome's fake capture device.
 *
 *   pnpm test:e2e                 — runs against already-running servers (see docs/testing.md)
 *   SPEAKMATE_E2E_BASE_URL=...    — override the web app URL
 *
 * The `real-stack` project uses whatever providers the API is configured with (by default the
 * local whisper.cpp + Ollama + Piper stack). Nothing is mocked in that path.
 */
const speechFile = path.resolve(__dirname, "test-results/fixtures/user-turn.wav");

export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 60_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  globalSetup: "./e2e/global-setup.ts",
  use: {
    baseURL: process.env.SPEAKMATE_E2E_BASE_URL ?? "http://localhost:3000",
    channel: "chrome",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    permissions: ["microphone"],
    launchOptions: {
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        `--use-file-for-fake-audio-capture=${speechFile}%noloop`,
        "--autoplay-policy=no-user-gesture-required",
      ],
    },
  },
});
