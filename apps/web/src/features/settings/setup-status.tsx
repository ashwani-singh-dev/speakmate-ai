"use client";

import { AudioLines, Brain, Mic, Volume2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { HealthBadge, LocalityBadge, type Health } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { describeError } from "@/lib/api/client";
import { useProviders } from "@/lib/api/hooks";
import type { ProviderComponent } from "@/lib/api/types";
import { cn } from "@/lib/utils";

type MicPermission = "granted" | "denied" | "prompt" | "unsupported" | "unknown";

/** Real microphone readiness from the browser (permission state + device presence). */
export function useMicrophoneReadiness() {
  const [permission, setPermission] = useState<MicPermission>("unknown");
  const [devices, setDevices] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    let status: PermissionStatus | null = null;
    const update = async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        if (!cancelled) setPermission("unsupported");
        return;
      }
      try {
        const list = await navigator.mediaDevices.enumerateDevices();
        if (!cancelled) setDevices(list.filter((d) => d.kind === "audioinput").length);
      } catch {
        if (!cancelled) setDevices(null);
      }
      try {
        status = await navigator.permissions.query({ name: "microphone" as PermissionName });
        if (!cancelled) setPermission(status.state as MicPermission);
        status.onchange = () => !cancelled && status && setPermission(status.state as MicPermission);
      } catch {
        if (!cancelled) setPermission("prompt");
      }
    };
    void update();
    return () => {
      cancelled = true;
      if (status) status.onchange = null;
    };
  }, []);

  let health: Health = "unknown";
  let message = "Checking…";
  if (permission === "unsupported") {
    health = "unavailable";
    message = "This browser can't capture audio. You can still type.";
  } else if (permission === "denied") {
    health = "unavailable";
    message = "Blocked. Allow the microphone in your browser's site settings.";
  } else if (devices === 0) {
    health = "unavailable";
    message = "No microphone detected. Connect one, or type your replies.";
  } else if (permission === "granted") {
    health = "ready";
    message = devices ? `${devices} input device${devices === 1 ? "" : "s"} available.` : "Permission granted.";
  } else if (permission === "prompt") {
    health = "ready";
    message = "Your browser will ask for permission when you start.";
  }
  return { health, message, permission };
}

const COMPONENT_META: Record<string, { label: string; icon: LucideIcon }> = {
  stt: { label: "Speech recognition", icon: AudioLines },
  llm: { label: "Language model", icon: Brain },
  tts: { label: "Voice", icon: Volume2 },
};

export function SetupStatus({ className, compact = false }: { className?: string; compact?: boolean }) {
  const { data, isLoading, error, refetch, isFetching } = useProviders();
  const mic = useMicrophoneReadiness();

  return (
    <div className={cn("space-y-2", className)}>
      <StatusRow icon={Mic} label="Microphone" detail={mic.message} health={mic.health} locality="local" compact={compact} />
      {isLoading &&
        Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-14 w-full rounded-xl" />)}
      {error && (
        <div className="rounded-xl border border-danger/30 bg-danger-soft p-3 text-sm" role="alert">
          <p className="font-medium">{describeError(error).message}</p>
          <p className="text-muted-foreground">{describeError(error).recovery}</p>
          <Button size="sm" variant="outline" className="mt-2" onClick={() => void refetch()} disabled={isFetching}>
            Check again
          </Button>
        </div>
      )}
      {data?.components.map((component) => (
        <ProviderRow key={component.kind} component={component} compact={compact} />
      ))}
    </div>
  );
}

function ProviderRow({ component, compact }: { component: ProviderComponent; compact: boolean }) {
  const meta = COMPONENT_META[component.kind];
  const status = component.status;
  const name = [status.display_name, status.model ?? status.voice].filter(Boolean).join(" · ");
  const detail = status.health.status === "ready" ? name : status.health.message;
  return (
    <StatusRow
      icon={meta.icon}
      label={meta.label}
      detail={detail}
      recovery={status.health.status === "ready" ? undefined : status.health.recovery ?? undefined}
      health={status.health.status}
      locality={status.locality}
      compact={compact}
    />
  );
}

function StatusRow({
  icon: Icon,
  label,
  detail,
  recovery,
  health,
  locality,
  compact,
}: {
  icon: LucideIcon;
  label: string;
  detail: string;
  recovery?: string;
  health: Health;
  locality: string;
  compact: boolean;
}) {
  return (
    <div className="flex items-start gap-3 rounded-xl border bg-surface-raised px-3.5 py-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-medium">{label}</span>
          {!compact && <LocalityBadge locality={locality} />}
        </div>
        <p className="truncate text-xs text-muted-foreground" title={detail}>
          {detail}
        </p>
        {recovery && <p className="mt-1 text-xs text-foreground/80">{recovery}</p>}
      </div>
      <HealthBadge status={health} />
    </div>
  );
}

export function SetupStatusLink() {
  return (
    <Link href="/settings#providers" className="text-xs font-medium text-primary hover:underline">
      Manage providers
    </Link>
  );
}
