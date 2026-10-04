import { mkdirSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

/**
 * Visual QA helper: captures every screen in light, dark and mobile layouts.
 * Opt-in: SPEAKMATE_SCREENSHOTS=1 pnpm test:e2e e2e/screens.spec.ts
 */
test.skip(!process.env.SPEAKMATE_SCREENSHOTS, "set SPEAKMATE_SCREENSHOTS=1 to capture screenshots");

const out = path.resolve(__dirname, "../test-results/screens");
mkdirSync(out, { recursive: true });

async function latestSessionId(page: Page): Promise<string | null> {
  const response = await page.request.get("http://127.0.0.1:8765/api/v1/history?limit=1&status=completed");
  const body = (await response.json()) as { items: { id: string }[] };
  return body.items[0]?.id ?? null;
}

for (const [mode, viewport] of [
  ["desktop-light", { width: 1366, height: 900 }],
  ["desktop-dark", { width: 1366, height: 900 }],
  ["mobile", { width: 390, height: 844 }],
] as const) {
  test(`screens — ${mode}`, async ({ page }) => {
    page.on("console", (msg) => msg.type() === "error" && console.log(`[${mode}] console error:`, msg.text()));
    await page.setViewportSize(viewport);
    if (mode === "desktop-dark") {
      await page.addInitScript(() => localStorage.setItem("speakmate-theme", "dark"));
    }
    const sessionId = await latestSessionId(page);
    const routes: [string, string][] = [
      ["dashboard", "/"],
      ["library", "/scenarios"],
      ["setup", "/scenarios/freelance-discovery-call"],
      ["history", "/history"],
      ["progress", "/progress"],
      ["settings", "/settings"],
    ];
    if (sessionId) routes.push(["review", `/sessions/${sessionId}`]);
    for (const [name, route] of routes) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(400);
      await page.screenshot({ path: path.join(out, `${mode}-${name}.png`), fullPage: true });
    }
    // Studio (fresh session; the begin overlay first, then the idle studio).
    await page.goto("/scenarios");
    await page.getByRole("button", { name: "Start Start a casual conversation now" }).click();
    await page.waitForURL(/\/practice\//);
    await expect(page.getByRole("button", { name: "Type only" })).toBeVisible();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(out, `${mode}-studio-begin.png`) });
    await page.getByRole("button", { name: "Type only" }).click();
    await page.waitForTimeout(500);
    await page.screenshot({ path: path.join(out, `${mode}-studio.png`) });
  });
}
