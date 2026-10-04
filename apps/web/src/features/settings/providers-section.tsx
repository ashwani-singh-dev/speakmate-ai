"use client";

import { AudioLines, Brain, Cloud, Loader2, Volume2, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ErrorState, LoadingRows, SectionCard } from "@/components/common/states";
import { HealthBadge, LocalityBadge } from "@/components/common/status";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SelfTestButton } from "@/features/settings/self-test";
import { describeError } from "@/lib/api/client";
import { useCatalog, useLlmModels, useProviders, useSelectProvider, useVoices } from "@/lib/api/hooks";
import type { ProviderComponent, ProviderKind, ProviderOption } from "@/lib/api/types";
import { formatBytes } from "@/lib/utils";

const META: Record<ProviderKind, { title: string; icon: LucideIcon; blurb: string }> = {
  stt: { title: "Speech recognition", icon: AudioLines, blurb: "Turns your voice into text." },
  llm: { title: "Language model", icon: Brain, blurb: "Plays your conversation partner and writes coaching." },
  tts: { title: "Voice", icon: Volume2, blurb: "Speaks your partner's replies." },
};

export function ProvidersSection() {
  const { data, error, isLoading, refetch } = useProviders();
  return (
    <SectionCard
      id="providers"
      title="AI providers"
      description="Choose what processes each part of a conversation. Local providers keep everything on this Mac."
    >
      {error && <ErrorState error={error} onRetry={() => void refetch()} />}
      {isLoading && <LoadingRows rows={3} />}
      {data && (
        <div className="space-y-4">
          {data.ai_mode === "local" && (
            <p className="flex items-start gap-2 rounded-xl bg-success-soft px-3.5 py-2.5 text-sm">
              <Cloud className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
              <span>
                <strong>Local mode.</strong> Cloud providers are switched off, so nothing can be sent outside this Mac.
                To allow optional cloud providers, set <code className="font-mono text-xs">AI_MODE=hybrid</code> in{" "}
                <code className="font-mono text-xs">.env</code> and restart — each one still needs your consent.
              </span>
            </p>
          )}
          {data.components.map((component) => (
            <ProviderCard key={component.kind} component={component} />
          ))}
        </div>
      )}
    </SectionCard>
  );
}

function ProviderCard({ component }: { component: ProviderComponent }) {
  const meta = META[component.kind];
  const Icon = meta.icon;
  const status = component.status;
  const select = useSelectProvider();
  const [pendingCloud, setPendingCloud] = useState<ProviderOption | null>(null);

  const choose = (option: ProviderOption, confirm = false) => {
    if (option.requires_consent && !option.consented && !confirm) {
      setPendingCloud(option);
      return;
    }
    select.mutate(
      { kind: component.kind, provider: option.provider, confirm_data_transmission: confirm },
      {
        onSuccess: () => toast.success(`${meta.title}: ${option.display_name}`),
        onError: (e) => toast.error(describeError(e).message, { description: describeError(e).recovery }),
      },
    );
  };

  return (
    <article className="rounded-2xl border bg-surface-raised p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex size-9 items-center justify-center rounded-lg bg-secondary text-secondary-foreground">
            <Icon className="size-4" aria-hidden />
          </span>
          <div>
            <h3 className="text-sm font-semibold">{meta.title}</h3>
            <p className="text-xs text-muted-foreground">{meta.blurb}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <LocalityBadge locality={status.locality} />
          <HealthBadge status={status.health.status} />
        </div>
      </div>

      <div className="mt-4 space-y-1 text-sm">
        <p>
          <span className="text-muted-foreground">In use: </span>
          <span className="font-medium">
            {status.display_name}
            {status.model ? ` · ${status.model}` : ""}
            {status.voice && status.voice !== status.model ? ` · ${status.voice}` : ""}
          </span>
        </p>
        <p className="text-muted-foreground">{status.health.message}</p>
        {status.health.recovery && status.health.status !== "ready" && (
          <p className="font-medium">{status.health.recovery}</p>
        )}
      </div>

      {(status.capabilities.limitations ?? []).length > 0 && (
        <ul className="mt-3 list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {(status.capabilities.limitations ?? []).map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      )}

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Provider</legend>
          <RadioGroup
            value={component.selection.provider}
            onValueChange={(value) => {
              const option = component.options.find((o) => o.provider === value);
              if (option) choose(option);
            }}
            className="space-y-1.5"
            disabled={select.isPending}
          >
            {component.options.map((option) => (
              <Label
                key={option.provider}
                htmlFor={`${component.kind}-${option.provider}`}
                className="flex items-start gap-3 rounded-xl border bg-card p-3 font-normal has-data-[state=checked]:border-primary/50 has-[button:disabled]:opacity-60"
              >
                <RadioGroupItem
                  id={`${component.kind}-${option.provider}`}
                  value={option.provider}
                  disabled={!option.available}
                  className="mt-0.5"
                />
                <span className="min-w-0 flex-1 space-y-0.5">
                  <span className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    {option.display_name}
                    <LocalityBadge locality={option.locality} />
                  </span>
                  <span className="block text-xs text-muted-foreground">
                    {option.available ? option.description : option.unavailable_reason}
                  </span>
                  {option.data_sent.length > 0 && (
                    <span className="block text-xs text-warning">Sends: {option.data_sent.join(", ")}</span>
                  )}
                </span>
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
        <div className="space-y-4">
          <ModelPicker component={component} />
          <SelfTestButton kind={component.kind} />
        </div>
      </div>

      <AlertDialog open={pendingCloud !== null} onOpenChange={(open) => !open && setPendingCloud(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Send data to {pendingCloud?.display_name}?</AlertDialogTitle>
            <AlertDialogDescription>
              {pendingCloud?.display_name} is a cloud service. While it is selected, SpeakMate will send{" "}
              <strong>{pendingCloud?.data_sent.join(", ") || "session data"}</strong> to it over the internet. Its own
              privacy policy and costs apply. Nothing is sent until you start a session, and you can switch back to a
              local provider at any time.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it local</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (pendingCloud) choose(pendingCloud, true);
                setPendingCloud(null);
              }}
            >
              I understand — use it
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </article>
  );
}

function ModelPicker({ component }: { component: ProviderComponent }) {
  const provider = component.selection.provider;
  if (component.kind === "llm" && provider === "ollama") return <OllamaModelPicker component={component} />;
  if (component.kind === "stt" && provider === "whisper_cpp") return <WhisperModelPicker component={component} />;
  if (component.kind === "tts" && (provider === "piper" || provider === "macos_say")) return <VoicePicker component={component} />;
  return null;
}

function OllamaModelPicker({ component }: { component: ProviderComponent }) {
  const { data, isLoading } = useLlmModels();
  const select = useSelectProvider();
  if (isLoading) return <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label="Loading models" />;
  if (data?.error) {
    return (
      <p className="text-xs text-muted-foreground">
        {data.error} {data.recovery}
      </p>
    );
  }
  const current = component.selection.model ?? component.status.model ?? "";
  return (
    <div className="space-y-2">
      <Label htmlFor="llm-model" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        Installed model
      </Label>
      <Select
        value={current}
        onValueChange={(model) =>
          select.mutate(
            { kind: "llm", provider: "ollama", model },
            { onSuccess: () => toast.success(`Language model: ${model}`), onError: (e) => toast.error(describeError(e).message) },
          )
        }
      >
        <SelectTrigger id="llm-model" className="w-full">
          <SelectValue placeholder="Choose a model" />
        </SelectTrigger>
        <SelectContent>
          {data?.models.map((m) => (
            <SelectItem key={m.name} value={m.name}>
              {m.name} {m.parameter_size ? `· ${m.parameter_size}` : ""} {m.size_bytes ? `· ${formatBytes(m.size_bytes)}` : ""}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-xs text-muted-foreground">
        Install more with <code className="font-mono">ollama pull &lt;model&gt;</code>. On 16 GB, 3–8B models work well.
      </p>
    </div>
  );
}

function WhisperModelPicker({ component }: { component: ProviderComponent }) {
  const { data } = useCatalog();
  const select = useSelectProvider();
  const installed = data?.filter((m) => m.kind === "stt" && m.installed) ?? [];
  const current = component.selection.model ?? component.status.model ?? "";
  return (
    <div className="space-y-2">
      <Label htmlFor="stt-model" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        Speech model
      </Label>
      <Select
        value={current}
        onValueChange={(model) =>
          select.mutate(
            { kind: "stt", provider: "whisper_cpp", model },
            { onSuccess: () => toast.success(`Speech model: ${model}`), onError: (e) => toast.error(describeError(e).message) },
          )
        }
      >
        <SelectTrigger id="stt-model" className="w-full">
          <SelectValue placeholder="Choose a model" />
        </SelectTrigger>
        <SelectContent>
          {installed.map((m) => (
            <SelectItem key={m.file_name} value={m.file_name}>
              {m.title} · {formatBytes(m.size_bytes)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-xs text-muted-foreground">More models are listed under Storage &amp; models.</p>
    </div>
  );
}

function VoicePicker({ component }: { component: ProviderComponent }) {
  const { data, isLoading } = useVoices();
  const select = useSelectProvider();
  if (isLoading) return <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label="Loading voices" />;
  const current = component.selection.voice ?? component.status.voice ?? "";
  return (
    <div className="space-y-2">
      <Label htmlFor="tts-voice" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        Voice
      </Label>
      <Select
        value={current}
        onValueChange={(voice) =>
          select.mutate(
            { kind: "tts", provider: component.selection.provider, voice },
            { onSuccess: () => toast.success(`Voice: ${voice}`), onError: (e) => toast.error(describeError(e).message) },
          )
        }
      >
        <SelectTrigger id="tts-voice" className="w-full">
          <SelectValue placeholder="Choose a voice" />
        </SelectTrigger>
        <SelectContent>
          {data?.map((v) => (
            <SelectItem key={v.id} value={v.id}>
              {v.display_name} {v.language ? `· ${v.language}` : ""}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
