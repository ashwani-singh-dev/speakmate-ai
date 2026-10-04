"use client";

import { RefreshCw } from "lucide-react";

import { ErrorState, LoadingRows, SectionCard } from "@/components/common/states";
import { HealthBadge } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { SelfTestButton } from "@/features/settings/self-test";
import { useDiagnostics } from "@/lib/api/hooks";
import { formatBytes, formatDuration, formatMs } from "@/lib/utils";

export function DiagnosticsSection() {
  const { data, error, isLoading, refetch, isFetching } = useDiagnostics();
  return (
    <SectionCard
      id="diagnostics"
      title="Diagnostics"
      description="Live checks and measured latency. Conversation content is never shown here."
      actions={
        <Button size="sm" variant="outline" onClick={() => void refetch()} disabled={isFetching}>
          <RefreshCw className={isFetching ? "animate-spin" : undefined} aria-hidden /> Refresh
        </Button>
      }
    >
      {error && <ErrorState error={error} onRetry={() => void refetch()} />}
      {isLoading && <LoadingRows rows={3} />}
      {data && (
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2">
            <InfoBlock
              title="System"
              rows={[
                ["Platform", `${data.system.platform} (${data.system.machine})`],
                ["API", `v${data.system.api_version} · Python ${data.system.python}`],
                ["Uptime", formatDuration(data.system.uptime_seconds)],
                ["Listening on", `${data.system.api_host}${data.system.loopback_only ? " (this Mac only)" : " (network!)"}`],
                ["Mode", data.system.ai_mode === "local" ? "Local only" : "Hybrid (cloud allowed with consent)"],
              ]}
            />
            <InfoBlock
              title="Database"
              status={data.database.status === "ok" ? "ready" : "unavailable"}
              rows={[
                ["Schema revision", data.database.schema_revision ?? "—"],
                ["Sessions", String(data.database.sessions)],
                ["Turns", String(data.database.turns)],
                ["Size", formatBytes(data.database.size_bytes)],
                ["Free disk", formatBytes(data.storage.disk_free_bytes)],
              ]}
            />
          </div>

          <div className="space-y-2">
            <h3 className="text-sm font-semibold">Providers</h3>
            <ul className="space-y-2">
              {data.providers.map((p) => (
                <li key={p.kind} className="flex flex-col gap-3 rounded-xl border bg-surface-raised p-4 sm:flex-row sm:items-start">
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      {p.display_name}
                      <HealthBadge status={p.health.status} />
                    </p>
                    <p className="text-xs text-muted-foreground">{p.health.message}</p>
                    {p.health.latency_ms != null && (
                      <p className="text-xs text-muted-foreground">Health check took {formatMs(p.health.latency_ms)}</p>
                    )}
                  </div>
                  <SelfTestButton kind={p.kind} />
                </li>
              ))}
            </ul>
          </div>

          <div className="space-y-2">
            <h3 className="text-sm font-semibold">Measured latency</h3>
            <p className="text-xs text-muted-foreground">{data.latency.note}</p>
            {data.latency.window_turns === 0 ? (
              <p className="rounded-xl bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
                No measurements yet. Have a short conversation and they will appear here.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-xl border">
                <table className="w-full min-w-[480px] text-sm">
                  <caption className="sr-only">Latency of recent replies, warm model</caption>
                  <thead>
                    <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                      <th scope="col" className="px-4 py-2.5 font-medium">Stage (model already loaded)</th>
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">Median</th>
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">90th pct</th>
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">Samples</th>
                    </tr>
                  </thead>
                  <tbody className="tabular-nums">
                    {data.latency.warm.map((stat) => (
                      <tr key={stat.metric} className="border-b last:border-0">
                        <th scope="row" className="px-4 py-2.5 text-left font-normal">{stat.label}</th>
                        <td className="px-4 py-2.5 text-right">{formatMs(stat.p50_ms)}</td>
                        <td className="px-4 py-2.5 text-right">{formatMs(stat.p90_ms)}</td>
                        <td className="px-4 py-2.5 text-right text-muted-foreground">{stat.count}</td>
                      </tr>
                    ))}
                    {data.latency.cold_llm_first_token && (
                      <tr>
                        <th scope="row" className="px-4 py-2.5 text-left font-normal">{data.latency.cold_llm_first_token.label}</th>
                        <td className="px-4 py-2.5 text-right">{formatMs(data.latency.cold_llm_first_token.p50_ms)}</td>
                        <td className="px-4 py-2.5 text-right">{formatMs(data.latency.cold_llm_first_token.p90_ms)}</td>
                        <td className="px-4 py-2.5 text-right text-muted-foreground">{data.latency.cold_llm_first_token.count}</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </SectionCard>
  );
}

function InfoBlock({
  title,
  rows,
  status,
}: {
  title: string;
  rows: [string, string][];
  status?: "ready" | "unavailable";
}) {
  return (
    <div className="rounded-xl border bg-surface-raised p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold">{title}</h3>
        {status && <HealthBadge status={status} />}
      </div>
      <dl className="space-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="text-right break-all">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
