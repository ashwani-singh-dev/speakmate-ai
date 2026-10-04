"use client";

import { Mic, Square, Hand } from "lucide-react";
import type { PointerEvent } from "react";

import { cn } from "@/lib/utils";

export type TalkMode = "toggle" | "hold" | "hands_free";

/**
 * The primary talk control. Toggle mode: tap to start, tap to send.
 * Hold mode: press and hold to talk, release to send. Hands-free: speech is detected
 * automatically and sent after a short pause; tapping still starts or sends a turn manually.
 * Space works the same way as the button.
 */
export function TalkButton({
  mode,
  recording,
  autoSend = false,
  disabled,
  interrupting,
  onStart,
  onStop,
}: {
  mode: TalkMode;
  recording: boolean;
  /** The current turn was started by voice detection and will be sent after a pause. */
  autoSend?: boolean;
  disabled: boolean;
  interrupting: boolean;
  onStart: () => void;
  onStop: () => void;
}) {
  const label = recording
    ? mode === "hold"
      ? "Release to send"
      : autoSend
        ? "Listening… pause to send"
        : "Tap to send"
    : interrupting
      ? "Interrupt and speak"
      : mode === "hold"
        ? "Hold to talk"
        : mode === "hands_free"
          ? "Just start talking"
          : "Tap to talk";

  const pointerHandlers =
    mode === "hold"
      ? {
          onPointerDown: (event: PointerEvent<HTMLButtonElement>) => {
            if (disabled || event.button !== 0) return;
            event.currentTarget.setPointerCapture(event.pointerId);
            onStart();
          },
          onPointerUp: () => recording && onStop(),
          onPointerCancel: () => recording && onStop(),
        }
      : { onClick: () => (recording ? onStop() : onStart()) };

  const Icon = recording ? Square : interrupting ? Hand : Mic;
  return (
    <div className="flex flex-col items-center gap-3">
      <button
        type="button"
        disabled={disabled}
        aria-pressed={recording}
        aria-label={label}
        aria-keyshortcuts="Space"
        {...pointerHandlers}
        className={cn(
          "relative flex size-20 touch-none items-center justify-center rounded-full shadow-lg transition-[transform,background-color] duration-200 select-none sm:size-24",
          "focus-visible:ring-4 focus-visible:ring-ring/40 focus-visible:outline-none",
          "disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none",
          recording
            ? "scale-105 bg-user text-primary-foreground"
            : "bg-primary text-primary-foreground hover:scale-[1.03] active:scale-95",
        )}
      >
        {recording && (
          <span
            aria-hidden
            className="absolute inset-0 rounded-full bg-user/40 motion-safe:animate-breathe"
          />
        )}
        <Icon className="relative size-8 sm:size-9" aria-hidden strokeWidth={recording ? 2.5 : 2} />
      </button>
      <span className="text-sm font-medium text-foreground" aria-hidden>
        {label}
      </span>
      <span className="hidden text-xs text-muted-foreground sm:block" aria-hidden>
        {mode === "hands_free" ? "or tap / press " : `or ${mode === "hold" ? "hold" : "press"} `}
        <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-[0.7rem]">Space</kbd>
      </span>
    </div>
  );
}
