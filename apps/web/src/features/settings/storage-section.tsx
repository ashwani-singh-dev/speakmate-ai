"use client";

import { Check, Copy, ExternalLink, HardDrive } from "lucide-react";
import { useState } from "react";

import { ErrorState, LoadingRows, SectionCard } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useCatalog, useDiagnostics, useLlmModels } from "@/lib/api/hooks";
import { formatBytes } from "@/lib/utils";

export function StorageSection() {
  const catalog = useCatalog();
  const diagnostics = useDiagnostics();
  const llm = useLlmModels();
  const storage = diagnostics.data?.storage;

  return (
    <SectionCard
      id="storage"
      title="Storage and models"
      description="Models are only ever downloaded when you run the command yourself. SpeakMate never downloads anything automatically."
    >
      <div className="space-y-6">
        {storage && (
          <div className="grid gap-3 sm:grid-cols-3">
            <Metric label="Free disk space" value={formatBytes(storage.disk_free_bytes)} warn={storage.low_space_warning} />
            <Metric label="Speech models" value={formatBytes(storage.models_bytes)} />
            <Metric label="Practice history" value={formatBytes(diagnostics.data?.database.size_bytes)} />
          </div>
        )}
        {storage?.low_space_warning && (
          <p role="alert" className="rounded-xl bg-warning-soft px-4 py-3 text-sm">
            Less than 5 GB of disk space is free. Avoid downloading larger models until you free some space.
          </p>
        )}

        <div className="space-y-3">
          <h3 className="text-sm font-semibold">Speech models</h3>
          {catalog.error && <ErrorState error={catalog.error} onRetry={() => void catalog.refetch()} compact />}
          {catalog.isLoading && <LoadingRows rows={3} />}
          <ul className="space-y-2">
            {catalog.data?.map((model) => (
              <li key={model.id} className="rounded-xl border bg-surface-raised p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      {model.title}
                      {model.recommended && <Badge variant="secondary">Recommended</Badge>}
                      {model.installed ? (
                        <Badge className="gap-1 bg-success-soft text-success hover:bg-success-soft">
                          <Check className="size-3" aria-hidden /> Installed
                        </Badge>
                      ) : (
                        <Badge variant="outline">Not installed</Badge>
                      )}
                    </p>
                    <p className="text-xs text-muted-foreground">{model.description}</p>
                    <p className="text-xs text-muted-foreground">
                      {model.kind === "stt" ? "Speech recognition" : "Voice"} · {formatBytes(model.size_bytes)} ·{" "}
                      <a href={model.license_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 underline-offset-2 hover:underline">
                        {model.license} <ExternalLink className="size-3" aria-hidden />
                        <span className="sr-only">(opens in a new tab)</span>
                      </a>
                    </p>
                  </div>
                </div>
                {!model.installed && <CommandLine command={model.download_command} />}
              </li>
            ))}
          </ul>
        </div>

        <div className="space-y-3">
          <h3 className="text-sm font-semibold">Language models (Ollama)</h3>
          {llm.data?.error ? (
            <p className="text-sm text-muted-foreground">
              {llm.data.error} {llm.data.recovery}
            </p>
          ) : (
            <ul className="space-y-2">
              {llm.data?.models.map((m) => (
                <li key={m.name} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-surface-raised px-4 py-3 text-sm">
                  <span className="font-medium">
                    {m.name} {m.selected && <Badge variant="secondary" className="ml-1">In use</Badge>}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {[m.parameter_size, m.quantization, formatBytes(m.size_bytes)].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <div className="rounded-xl bg-muted/50 p-4 text-sm text-muted-foreground">
            <p className="flex items-center gap-2 font-medium text-foreground">
              <HardDrive className="size-4" aria-hidden /> Choosing a model for 16 GB of memory
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              <li>3–4B models (e.g. <code className="font-mono">llama3.2</code>) reply fastest and leave memory for everything else.</li>
              <li>7–8B models follow role-play instructions more closely but reply more slowly and use about 5 GB.</li>
              <li>If replies are slow or the Mac swaps, switch to a smaller model or Whisper tiny.</li>
            </ul>
          </div>
        </div>
      </div>
    </SectionCard>
  );
}

function Metric({ label, value, warn = false }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className={warn ? "rounded-xl bg-warning-soft p-4" : "rounded-xl bg-muted/50 p-4"}>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}

function CommandLine({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="mt-3 flex items-center gap-2 rounded-lg bg-sunken px-3 py-2">
      <code className="min-w-0 flex-1 truncate font-mono text-xs">{command}</code>
      <Button
        size="icon-xs"
        variant="ghost"
        aria-label="Copy command"
        onClick={() => {
          void navigator.clipboard?.writeText(command).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      </Button>
    </div>
  );
}
