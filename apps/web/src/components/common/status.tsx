import { CheckCircle2, CircleAlert, CircleDashed, CircleX, type LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

export type Health = "ready" | "degraded" | "unavailable" | "not_configured" | "unknown";

const HEALTH: Record<Health, { label: string; icon: LucideIcon; className: string }> = {
  ready: { label: "Ready", icon: CheckCircle2, className: "text-success bg-success-soft" },
  degraded: { label: "Limited", icon: CircleAlert, className: "text-warning bg-warning-soft" },
  unavailable: { label: "Unavailable", icon: CircleX, className: "text-danger bg-danger-soft" },
  not_configured: { label: "Needs setup", icon: CircleAlert, className: "text-warning bg-warning-soft" },
  unknown: { label: "Checking", icon: CircleDashed, className: "text-muted-foreground bg-muted" },
};

/** Status is conveyed by icon + text, never by colour alone. */
export function HealthBadge({ status, className }: { status: Health; className?: string }) {
  const { label, icon: Icon, className: tone } = HEALTH[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        tone,
        className,
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}

const LOCALITY: Record<string, { label: string; className: string }> = {
  local: { label: "On this Mac", className: "text-success bg-success-soft" },
  network: { label: "Your network", className: "text-warning bg-warning-soft" },
  cloud: { label: "Cloud", className: "text-warning bg-warning-soft" },
  test: { label: "Test mode", className: "text-info bg-info-soft" },
};

export function LocalityBadge({ locality, className }: { locality: string; className?: string }) {
  const entry = LOCALITY[locality] ?? LOCALITY.local;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        entry.className,
        className,
      )}
    >
      {entry.label}
    </span>
  );
}
