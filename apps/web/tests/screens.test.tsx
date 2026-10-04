import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/app-shell/app-shell";
import { SessionReview } from "@/features/feedback/session-review";
import { AppearanceSection } from "@/features/settings/appearance-section";
import { DefaultsSection } from "@/features/settings/defaults-section";
import { SetupStatus } from "@/features/settings/setup-status";

import { PROVIDERS_OLLAMA_DOWN, REPORT, SESSION, SESSION_ID } from "./fixtures";
import { mockApi, renderWithProviders } from "./test-utils";

const navigation = vi.hoisted(() => ({ pathname: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => navigation.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
}));

beforeEach(() => {
  navigation.pathname = "/";
  localStorage.clear();
  document.documentElement.className = "";
});

describe("navigation", () => {
  it("marks the current section and keeps main navigation reachable", async () => {
    navigation.pathname = "/history";
    mockApi([["GET", /\/providers$/, PROVIDERS_OLLAMA_DOWN]]);
    renderWithProviders(<AppShell>content</AppShell>);
    const navs = screen.getAllByRole("navigation", { name: "Main" });
    expect(navs.length).toBeGreaterThan(0);
    const current = within(navs[0]).getByRole("link", { name: "History" });
    expect(current).toHaveAttribute("aria-current", "page");
    expect(within(navs[0]).getByRole("link", { name: "Practice" })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
  });
});

describe("provider status display", () => {
  it("shows each component's real readiness and the recovery step when one is down", async () => {
    mockApi([["GET", /\/providers$/, PROVIDERS_OLLAMA_DOWN]]);
    renderWithProviders(<SetupStatus />);
    expect(await screen.findByText("Language model")).toBeInTheDocument();
    expect(screen.getByText(/Cannot reach Ollama/)).toBeInTheDocument();
    expect(screen.getByText(/ollama serve/)).toBeInTheDocument();
    expect(screen.getAllByText("Ready").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThanOrEqual(1);
  });

  it("explains how to start the API when it is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderWithProviders(<SetupStatus />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/make dev/);
  });
});

describe("session review", () => {
  it("separates observed facts from AI suggestions and links quotes to the transcript", async () => {
    const { calls } = mockApi([
      ["GET", new RegExp(`/sessions/${SESSION_ID}$`), SESSION],
      ["GET", new RegExp(`/sessions/${SESSION_ID}/feedback$`), REPORT],
      ["PUT", /\/rating$/, null, 204],
    ]);
    renderWithProviders(<SessionReview sessionId={SESSION_ID} />);
    expect(await screen.findByRole("heading", { name: "Coaching suggestions" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Observed in your transcript" })).toBeInTheDocument();
    expect(screen.getByText(/Built only from the suggestions below/)).toBeInTheDocument();
    expect(screen.getByText(/2 AI suggestions were removed/)).toBeInTheDocument();
    expect(screen.getByText("Two follow-ups")).toBeInTheDocument();

    // Every quote corresponds to transcript text; clicking it highlights the exact excerpt.
    const quote = screen.getByRole("button", { name: /^“is this the line for coffee”/ });
    await userEvent.click(quote);
    const highlighted = document.querySelector("mark");
    expect(highlighted?.textContent).toBe("is this the line for coffee");

    // Rating feedback calls the API.
    await userEvent.click(screen.getAllByRole("button", { name: "Mark as useful" })[0]);
    await waitFor(() => expect(calls.some((c) => c.method === "PUT" && c.url.endsWith("/rating"))).toBe(true));
  });
});

describe("settings", () => {
  it("validates the display name before saving", async () => {
    const { calls } = mockApi([
      ["GET", /\/settings\/preferences$/, { display_name: null, default_style: "friendly", default_difficulty: "standard", default_feedback_intensity: "standard", default_duration_minutes: null, voice_enabled: true, speech_speed: 1, hints_enabled: true, talk_mode: "toggle", show_live_transcript: true, transcript_text_size: "standard", reduce_motion: "system", retention_days: null }],
      ["GET", /\/conversation-options$/, { styles: [], difficulties: [], feedback_intensities: [], languages: [] }],
    ]);
    renderWithProviders(<DefaultsSection />);
    const name = await screen.findByLabelText("Your name (optional)");
    await userEvent.type(name, "<script>");
    await userEvent.click(screen.getByRole("button", { name: /Save defaults/ }));
    expect(await screen.findByText(/Use letters, numbers, spaces/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("applies and remembers the theme choice", async () => {
    renderWithProviders(<AppearanceSection />);
    await userEvent.click(screen.getByLabelText("Dark"));
    await waitFor(() => expect(document.documentElement).toHaveClass("dark"));
    expect(localStorage.getItem("speakmate-theme")).toBe("dark");
    await userEvent.click(screen.getByLabelText("Light"));
    await waitFor(() => expect(document.documentElement).not.toHaveClass("dark"));
  });
});
