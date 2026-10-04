"use client";

import { Loader2, MessageSquareText } from "lucide-react";
import { useEffect, useRef } from "react";

import type { TranscriptEntry } from "@/features/conversation/conversation-state";
import { cn } from "@/lib/utils";

export function TranscriptPanel({
  entries,
  partnerName,
  textSize,
  className,
}: {
  entries: TranscriptEntry[];
  partnerName: string;
  textSize: "standard" | "large" | "x-large";
  className?: string;
}) {
  const endRef = useRef<HTMLDivElement | null>(null);
  const lastText = entries.at(-1)?.text;

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [entries.length, lastText]);

  if (entries.length === 0) {
    return (
      <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-10 text-center", className)}>
        <MessageSquareText className="size-6 text-muted-foreground" aria-hidden />
        <p className="text-sm text-muted-foreground">The transcript of your conversation will appear here.</p>
      </div>
    );
  }

  return (
    <div className={cn("space-y-5", className)} data-transcript-size={textSize}>
      <ol className="space-y-5" aria-label="Conversation transcript">
        {entries.map((entry) => {
          const isUser = entry.role === "user";
          return (
            <li key={entry.key} className={cn("flex flex-col gap-1.5 motion-safe:animate-rise", isUser && "items-end")}>
              <span
                className={cn(
                  "text-xs font-semibold tracking-wide uppercase",
                  isUser ? "text-user" : "text-partner",
                )}
              >
                {isUser ? "You" : partnerName}
                {entry.source === "text" && isUser && <span className="ml-1 font-normal normal-case">(typed)</span>}
              </span>
              <div
                className={cn(
                  "transcript-text max-w-[92%] rounded-2xl px-4 py-3 text-[0.95rem] leading-relaxed",
                  isUser ? "rounded-tr-md bg-user-soft text-foreground" : "rounded-tl-md bg-surface-raised ring-1 ring-border",
                )}
              >
                {entry.status === "processing" && !entry.text ? (
                  <span className="inline-flex items-center gap-2 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" aria-hidden /> Transcribing your speech…
                  </span>
                ) : entry.text ? (
                  <p className="whitespace-pre-wrap">{entry.text}</p>
                ) : (
                  <span className="inline-flex items-center gap-2 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" aria-hidden /> Preparing a reply…
                  </span>
                )}
                {entry.status === "interrupted" && (
                  <p className="mt-1.5 text-xs text-muted-foreground">Interrupted</p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      <div ref={endRef} />
    </div>
  );
}
