import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

/**
 * Acceptance test for the core loop on the real browser audio path:
 * microphone (Chrome fake capture device playing synthesized speech) → AudioWorklet → WebSocket
 * → speech-to-text → language model → text-to-speech → playback → transcript → end → review.
 *
 * Providers are whatever the running API is configured with. Against the default local stack
 * (whisper.cpp + Ollama + Piper) nothing in this path is mocked.
 */
const fixture = JSON.parse(
  readFileSync(path.resolve(__dirname, "../test-results/fixtures/user-turn.json"), "utf8"),
) as { sentence: string; seconds: number };

const normalise = (text: string) => text.replace(/[“”"]/g, "").replace(/\s+/g, " ").trim().toLowerCase();

test.beforeAll(async ({ request }) => {
  // Warm up routes so on-demand compilation in `next dev` never races the test.
  for (const route of ["/", "/scenarios", "/history"]) await request.get(route);
});

test("speak, hear a reply, type a reply, end and get grounded feedback", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && consoleErrors.push(msg.text()));

  await page.goto("/scenarios");
  await page.getByRole("button", { name: "Start Start a casual conversation now" }).click();
  await page.waitForURL(/\/practice\//);

  // Begin without opening the mic, so the fake capture file starts exactly when we press talk.
  await page.getByRole("button", { name: "Type only" }).click();
  await expect(page.locator('[data-state="READY"]')).toBeVisible();

  // --- Turn 1: speak --------------------------------------------------------------------
  await page.getByRole("button", { name: "Tap to talk" }).click();
  await expect(page.getByRole("button", { name: "Tap to send" })).toBeVisible();
  await expect(page.locator('[data-state="LISTENING"]')).toBeVisible();
  await page.waitForTimeout((fixture.seconds - 0.4) * 1000);
  await page.getByRole("button", { name: "Tap to send" }).click();

  const transcript = page.getByRole("list", { name: "Conversation transcript" });
  await expect(transcript.locator("li").first()).toContainText(/coffee/i); // real STT output
  await expect(transcript.locator("li")).toHaveCount(2);
  await expect(page.locator('[data-state="SPEAKING"]')).toBeVisible(); // only once audio is playing
  await expect(page.locator('[data-state="READY"]')).toBeVisible({ timeout: 90_000 });
  await expect(transcript.locator("li").nth(1)).not.toContainText("Preparing a reply");

  // --- Turn 2: type (accessible alternative to speaking) --------------------------------
  await page.getByRole("button", { name: "Type instead" }).click();
  await page.getByLabel("Type your reply").fill("I mostly build web apps with Python. What do you do for work, if you don't mind me asking?");
  await page.keyboard.press("Enter");
  await expect(transcript.locator("li")).toHaveCount(4, { timeout: 60_000 });
  await expect(page.locator('[data-state="READY"]')).toBeVisible({ timeout: 90_000 });

  // --- End and review ---------------------------------------------------------------------
  await page.getByRole("button", { name: "End", exact: true }).click();
  await page.getByRole("button", { name: "End and review" }).click();
  await page.waitForURL(/\/sessions\//);
  await expect(page.getByText("Session review", { exact: true })).toBeVisible();
  const reviewTranscript = page.getByRole("complementary", { name: "Conversation transcript" });
  await expect(reviewTranscript).toContainText(/coffee/i);
  await expect(page.getByRole("heading", { name: "Observed in your transcript" })).toBeVisible();

  // AI coaching (real local LLM) — either it arrives, or a visible, honest failure state.
  const aiDone = page.getByText("AI-generated").or(page.getByText("AI coaching could not be generated"));
  await expect(aiDone.first()).toBeVisible({ timeout: 150_000 });

  // Every quoted excerpt on the page must exist verbatim in the transcript.
  const transcriptText = normalise(await reviewTranscript.innerText());
  const quotes = await page.locator("button span.italic").allInnerTexts();
  expect(quotes.length).toBeGreaterThan(0);
  for (const quote of quotes) expect(transcriptText).toContain(normalise(quote));

  expect(consoleErrors).toEqual([]);
});
