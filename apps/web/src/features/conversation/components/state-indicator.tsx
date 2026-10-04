import {
  AlertTriangle,
  AudioLines,
  CircleCheck,
  CirclePause,
  Hand,
  Loader2,
  Mic,
  Sparkles,
  Volume2,
  type LucideIcon,
} from "lucide-react";

import { STATE_COPY } from "@/features/conversation/conversation-state";
import type { ConversationStateName } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const VISUAL: Record<ConversationStateName, { icon: LucideIcon; tone: string; spin?: boolean }> = {
  IDLE: { icon: Loader2, tone: "text-muted-foreground bg-muted", spin: true },
  READY: { icon: Hand, tone: "text-user bg-user-soft" },
  LISTENING: { icon: Mic, tone: "text-state-listening bg-user-soft" },
  TRANSCRIBING: { icon: AudioLines, tone: "text-state-transcribing bg-info-soft" },
  THINKING: { icon: Sparkles, tone: "text-state-thinking bg-partner-soft" },
  SPEAKING: { icon: Volume2, tone: "text-state-speaking bg-partner-soft" },
  INTERRUPTED: { icon: Hand, tone: "text-muted-foreground bg-muted" },
  PAUSED: { icon: CirclePause, tone: "text-state-paused bg-muted" },
  COMPLETED: { icon: CircleCheck, tone: "text-success bg-success-soft" },
  ERROR: { icon: AlertTriangle, tone: "text-danger bg-danger-soft" },
};

/** Conversation state shown with an icon AND a text label (never colour alone). */
export function StateIndicator({
  state,
  recording,
  className,
}: {
  state: ConversationStateName;
  recording: boolean;
  className?: string;
}) {
  // While the user holds/toggles the mic, the server may not have acknowledged yet.
  const effective: ConversationStateName = recording && state !== "LISTENING" ? "LISTENING" : state;
  const { icon: Icon, tone, spin } = VISUAL[effective];
  const busy = effective === "TRANSCRIBING" || effective === "THINKING";
  return (
    <span
      data-state={effective}
      className={cn(
        "inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-sm font-medium",
        tone,
        className,
      )}
    >
      {busy ? (
        <Loader2 className="size-4 animate-spin" aria-hidden />
      ) : (
        <Icon className={cn("size-4", spin && "animate-spin")} aria-hidden />
      )}
      {STATE_COPY[effective].label}
    </span>
  );
}
