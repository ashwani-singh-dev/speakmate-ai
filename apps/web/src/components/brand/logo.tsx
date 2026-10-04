import { cn } from "@/lib/utils";

/** SpeakMate mark: two voices in conversation — a partner arc and a "you" arc meeting in the middle. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("size-8", className)} aria-hidden="true" focusable="false">
      <rect width="32" height="32" rx="9" className="fill-primary" />
      <path
        d="M9 19.5c0-4.6 3.1-8 7-8"
        className="stroke-primary-foreground"
        strokeWidth="2.4"
        strokeLinecap="round"
        fill="none"
      />
      <path
        d="M23 12.5c0 4.6-3.1 8-7 8"
        className="stroke-primary-foreground/70"
        strokeWidth="2.4"
        strokeLinecap="round"
        fill="none"
      />
      <circle cx="16" cy="16" r="1.6" className="fill-primary-foreground" />
    </svg>
  );
}

export function Logo({ className, compact = false }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      {!compact && (
        <span className="flex flex-col leading-none">
          <span className="text-[0.95rem] font-semibold tracking-tight">SpeakMate</span>
          <span className="mt-0.5 text-[0.7rem] font-medium tracking-wide text-muted-foreground uppercase">
            Conversation coach
          </span>
        </span>
      )}
    </span>
  );
}
