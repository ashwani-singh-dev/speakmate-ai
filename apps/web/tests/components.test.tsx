import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorState } from "@/components/common/states";
import { StateIndicator } from "@/features/conversation/components/state-indicator";
import { TalkButton } from "@/features/conversation/components/talk-button";
import { TranscriptPanel } from "@/features/conversation/components/transcript-panel";
import { ScenarioCard } from "@/features/scenarios/scenario-card";
import { ApiError } from "@/lib/api/client";

describe("StateIndicator", () => {
  it("shows the state as text and an icon, never colour alone", () => {
    render(<StateIndicator state="THINKING" recording={false} />);
    const indicator = screen.getByText("Thinking").closest("[data-state]");
    expect(indicator).toHaveAttribute("data-state", "THINKING");
    expect(indicator?.querySelector("svg")).not.toBeNull();
  });

  it("shows Listening while the microphone is recording", () => {
    render(<StateIndicator state="READY" recording />);
    expect(screen.getByText("Listening")).toBeInTheDocument();
  });
});

describe("TalkButton", () => {
  it("toggles recording with clicks in toggle mode", async () => {
    const onStart = vi.fn();
    const onStop = vi.fn();
    const { rerender } = render(
      <TalkButton mode="toggle" recording={false} disabled={false} interrupting={false} onStart={onStart} onStop={onStop} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Tap to talk" }));
    expect(onStart).toHaveBeenCalledOnce();
    rerender(<TalkButton mode="toggle" recording disabled={false} interrupting={false} onStart={onStart} onStop={onStop} />);
    const send = screen.getByRole("button", { name: "Tap to send" });
    expect(send).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(send);
    expect(onStop).toHaveBeenCalledOnce();
  });

  it("starts on press and stops on release in hold mode", () => {
    const onStart = vi.fn();
    const onStop = vi.fn();
    const { rerender } = render(
      <TalkButton mode="hold" recording={false} disabled={false} interrupting={false} onStart={onStart} onStop={onStop} />,
    );
    fireEvent.pointerDown(screen.getByRole("button", { name: "Hold to talk" }), { button: 0, pointerId: 1 });
    expect(onStart).toHaveBeenCalledOnce();
    rerender(<TalkButton mode="hold" recording disabled={false} interrupting={false} onStart={onStart} onStop={onStop} />);
    fireEvent.pointerUp(screen.getByRole("button", { name: "Release to send" }), { pointerId: 1 });
    expect(onStop).toHaveBeenCalledOnce();
  });

  it("offers barge-in while the partner is replying, and can be disabled", () => {
    const { rerender } = render(
      <TalkButton mode="toggle" recording={false} disabled={false} interrupting onStart={vi.fn()} onStop={vi.fn()} />,
    );
    expect(screen.getByRole("button", { name: "Interrupt and speak" })).toBeEnabled();
    rerender(<TalkButton mode="toggle" recording={false} disabled interrupting={false} onStart={vi.fn()} onStop={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Tap to talk" })).toBeDisabled();
  });
});

describe("TranscriptPanel", () => {
  it("labels speakers and shows progress and interruption states", () => {
    render(
      <TranscriptPanel
        partnerName="Sam"
        textSize="standard"
        entries={[
          { key: "1", role: "user", text: "Hello!", status: "completed", source: "voice" },
          { key: "2", role: "assistant", text: "Hi, I was saying", status: "interrupted" },
          { key: "3", role: "user", text: "", status: "processing" },
        ]}
      />,
    );
    const list = screen.getByRole("list", { name: "Conversation transcript" });
    expect(list).toHaveTextContent("You");
    expect(list).toHaveTextContent("Sam");
    expect(screen.getByText("Interrupted")).toBeInTheDocument();
    expect(screen.getByText(/Transcribing your speech/)).toBeInTheDocument();
  });

  it("has a helpful empty state", () => {
    render(<TranscriptPanel partnerName="Sam" textSize="standard" entries={[]} />);
    expect(screen.getByText(/transcript of your conversation will appear here/)).toBeInTheDocument();
  });
});

describe("ScenarioCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the essentials and starts the scenario", async () => {
    const onQuickStart = vi.fn();
    const scenario = {
      id: "hr-interview",
      title: "Practise an HR interview",
      category: "interviews",
      summary: "A first-round interview with a recruiter.",
      difficulty: "intermediate",
      estimated_minutes: 10,
      default_style: "neutral_professional",
      who_starts: "ai",
      tags: [],
    };
    render(<ScenarioCard scenario={scenario} onQuickStart={onQuickStart} starting={false} />);
    expect(screen.getByText("Intermediate")).toBeInTheDocument();
    expect(screen.getByText("Partner starts")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start Practise an HR interview now" }));
    expect(onQuickStart).toHaveBeenCalledWith(scenario);
    expect(screen.getByRole("link", { name: "Customise Practise an HR interview" })).toHaveAttribute("href", "/scenarios/hr-interview");
  });
});

describe("ErrorState", () => {
  it("explains the failure and the recovery step, and offers retry", async () => {
    const onRetry = vi.fn();
    render(<ErrorState error={new ApiError(0, "api_unreachable", "Can't reach the API.", "Start it with make dev.")} onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("SpeakMate API is not running");
    expect(screen.getByText("Start it with make dev.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Retry/ }));
    await waitFor(() => expect(onRetry).toHaveBeenCalled());
  });
});
