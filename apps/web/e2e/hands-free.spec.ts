import { expect, test } from "@playwright/test";

/**
 * Hands-free on the real browser audio path: no button is pressed to speak. Chrome's fake
 * microphone plays synthesized speech; voice activity detection must start the turn, send it
 * after the pause, and the real speech recogniser must transcribe it.
 */
const API = process.env.SPEAKMATE_E2E_API ?? "http://127.0.0.1:8765";
const HEADERS = { "X-SpeakMate-Client": "e2e", "Content-Type": "application/json" };

test.beforeEach(async ({ request }) => {
  await request.patch(`${API}/api/v1/settings/preferences`, { headers: HEADERS, data: { talk_mode: "hands_free" } });
});

test.afterEach(async ({ request }) => {
  await request.patch(`${API}/api/v1/settings/preferences`, { headers: HEADERS, data: { talk_mode: "toggle" } });
});

test("hands-free: speech is detected, sent after a pause and answered", async ({ page }) => {
  await page.goto("/scenarios");
  await page.getByRole("button", { name: "Start Start a casual conversation now" }).click();
  await page.waitForURL(/\/practice\//);
  // Opening the microphone starts the fake capture file (0.8 s silence, then the sentence).
  await page.getByRole("button", { name: "Start conversation" }).click();
  await expect(page.getByText(/Hands-free is on/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Hands-free" })).toHaveAttribute("aria-pressed", "true");

  // No clicks: voice detection starts the turn...
  await expect(page.getByRole("button", { name: "Listening… pause to send" })).toBeVisible({ timeout: 15_000 });
  // ...and sends it after the pause; the real recogniser transcribes it.
  const transcript = page.getByRole("list", { name: "Conversation transcript" });
  await expect(transcript.locator("li").first()).toContainText(/coffee/i, { timeout: 30_000 });
  await expect(transcript.locator("li")).toHaveCount(2, { timeout: 60_000 });
  await expect(page.locator('[data-state="READY"]')).toBeVisible({ timeout: 90_000 });
});
