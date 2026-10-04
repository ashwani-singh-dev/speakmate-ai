"use client";

import { BarChart3, CalendarDays, Clock, Flame, Mic, Target } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { CATEGORY_META, categoryMeta } from "@/features/scenarios/meta";
import { useProgress } from "@/lib/api/hooks";
import type { ProgressPoint } from "@/lib/api/types";
import { cn, formatMinutes } from "@/lib/utils";

type Range = "30" | "90" | "all";

interface MetricDef {
  key: string;
  title: string;
  unit: string;
  note: string;
  value: (p: ProgressPoint) => number | null;
  digits: number;
}

const METRICS: MetricDef[] = [
  {
    key: "words_per_turn",
    title: "Words per turn",
    unit: "words",
    note: "Average length of your answers. Longer isn't better — it depends on the situation.",
    value: (p) => p.avg_words_per_turn ?? null,
    digits: 0,
  },
  {
    key: "questions_per_turn",
    title: "Questions per turn",
    unit: "per turn",
    note: "Questions you asked divided by your turns — a rough sign of curiosity and balance.",
    value: (p) => (p.user_turns ? p.questions_asked / p.user_turns : null),
    digits: 2,
  },
  {
    key: "fillers",
    title: "Likely fillers per 100 words",
    unit: "per 100 words",
    note: "Rule-based count. Speech recognition often drops “um” and “uh”, so this undercounts.",
    value: (p) => p.filler_per_100_words ?? null,
    digits: 1,
  },
  {
    key: "wpm",
    title: "Speaking pace",
    unit: "words/min",
    note: "Approximate, from speech-recognition timings. Shown only for sessions with 30+ seconds of speech.",
    value: (p) => p.words_per_minute ?? null,
    digits: 0,
  },
];

const shortDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export function ProgressView() {
  const { data, error, isLoading, refetch, isFetching } = useProgress();
  const [range, setRange] = useState<Range>("all");
  // The cut-off is computed when the range changes (an event), keeping render pure.
  const [since, setSince] = useState<number | null>(null);
  const [view, setView] = useState<"charts" | "table">("charts");

  const changeRange = (value: Range) => {
    setRange(value);
    setSince(value === "all" ? null : Date.now() - Number(value) * 86_400_000);
  };

  const points = useMemo(() => {
    if (!data) return [];
    if (since === null) return data.points;
    return data.points.filter((p) => new Date(p.started_at).getTime() >= since);
  }, [data, since]);

  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (isLoading || !data) return <LoadingRows rows={4} />;

  if (data.sessions_completed === 0) {
    return (
      <div>
        <PageHeader title="Progress" description="Patterns across your sessions, calculated from your own transcripts." />
        <EmptyState
          icon={BarChart3}
          title="No completed sessions yet"
          description="Finish a practice session and your practice time and patterns will appear here. Nothing is estimated — every number comes from your own conversations."
          action={
            <Button asChild>
              <Link href="/scenarios">
                <Mic aria-hidden /> Start practising
              </Link>
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <PageHeader
        title="Progress"
        description="Patterns across your sessions, calculated from your own transcripts. They are not scores — no single number measures how well you communicate."
      />

      <section aria-label="Practice summary" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile icon={Target} label="Sessions completed" value={String(data.sessions_completed)} />
        <StatTile icon={Clock} label="Practice time" value={formatMinutes(data.total_practice_seconds)} />
        <StatTile icon={CalendarDays} label="Days practised (30 days)" value={String(data.practice_days_last_30)} />
        <StatTile icon={Flame} label="Current streak" value={`${data.current_streak_days} ${data.current_streak_days === 1 ? "day" : "days"}`} />
      </section>

      {/* One filter row above everything it scopes. */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <ToggleGroup
          type="single"
          value={range}
          onValueChange={(v) => v && changeRange(v as Range)}
          aria-label="Date range"
          size="sm"
          className="gap-1"
        >
          <ToggleGroupItem value="30" className="rounded-full px-3">Last 30 days</ToggleGroupItem>
          <ToggleGroupItem value="90" className="rounded-full px-3">Last 90 days</ToggleGroupItem>
          <ToggleGroupItem value="all" className="rounded-full px-3">All time</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup type="single" value={view} onValueChange={(v) => v && setView(v as typeof view)} aria-label="View" size="sm" className="gap-1">
          <ToggleGroupItem value="charts" className="rounded-full px-3">Charts</ToggleGroupItem>
          <ToggleGroupItem value="table" className="rounded-full px-3">Table</ToggleGroupItem>
        </ToggleGroup>
      </div>

      {!data.sufficient_data && (
        <div className="rounded-2xl border bg-card p-5 text-sm">
          <p className="font-medium">Trends need a little more practice</p>
          <p className="mt-1 text-muted-foreground">{data.message}</p>
        </div>
      )}

      <div className={cn("space-y-8 transition-opacity", isFetching && "opacity-70")}>
        {points.length === 0 ? (
          <p className="text-sm text-muted-foreground">No completed sessions in this date range.</p>
        ) : view === "table" ? (
          <ProgressTable points={points} />
        ) : (
          data.sufficient_data && (
            <div className="grid gap-4 md:grid-cols-2">
              {METRICS.map((metric) => (
                <TrendChart key={metric.key} metric={metric} points={points} />
              ))}
            </div>
          )
        )}

        {view === "charts" && <CategoryBreakdown counts={data.by_category} total={data.sessions_completed} />}
      </div>
    </div>
  );
}

function StatTile({ icon: Icon, label, value }: { icon: typeof Target; label: string; value: string }) {
  return (
    <div className="rounded-2xl border bg-card p-4">
      <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <Icon className="size-4" aria-hidden /> {label}
      </div>
      <p className="mt-2 text-2xl font-semibold tracking-tight">{value}</p>
    </div>
  );
}

function TrendChart({ metric, points }: { metric: MetricDef; points: ProgressPoint[] }) {
  const data = points.map((p) => ({ label: shortDate(p.started_at), title: p.title, id: p.session_id, value: metric.value(p) }));
  const withValues = data.filter((d) => d.value != null);
  const reduceMotion =
    typeof window !== "undefined" &&
    (document.documentElement.getAttribute("data-motion") === "reduce" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  return (
    <figure className="rounded-2xl border bg-card p-5">
      <figcaption className="mb-3 space-y-1">
        <h3 className="text-sm font-semibold">{metric.title}</h3>
        <p className="text-xs text-muted-foreground">{metric.note}</p>
      </figcaption>
      {withValues.length < 2 ? (
        <p className="py-10 text-center text-sm text-muted-foreground">Not enough sessions with this measurement yet.</p>
      ) : (
        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }} accessibilityLayer>
              <CartesianGrid vertical={false} stroke="var(--border)" strokeWidth={1} />
              <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} minTickGap={16} />
              <YAxis
                width={40}
                tickLine={false}
                axisLine={false}
                tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
                allowDecimals={metric.digits > 0}
                domain={[0, "auto"]}
              />
              <Tooltip
                cursor={{ stroke: "var(--muted-foreground)", strokeWidth: 1 }}
                content={(props) => <ChartTooltip active={props.active} payload={props.payload} metric={metric} />}
              />
              <Line
                type="monotone"
                dataKey="value"
                stroke="var(--chart-1)"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                connectNulls
                dot={{ r: 4, fill: "var(--chart-1)", stroke: "var(--card)", strokeWidth: 2 }}
                activeDot={{ r: 5, fill: "var(--chart-1)", stroke: "var(--card)", strokeWidth: 2 }}
                isAnimationActive={!reduceMotion}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  );
}

function ChartTooltip({
  active,
  payload,
  metric,
}: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: unknown }>;
  metric: MetricDef;
}) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload as { label: string; title: string; value: number | null };
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="text-sm font-semibold text-popover-foreground">
        {point.value == null ? "—" : point.value.toFixed(metric.digits)}{" "}
        <span className="font-normal text-muted-foreground">{metric.unit}</span>
      </p>
      <p className="text-muted-foreground">
        {point.label} · {point.title}
      </p>
    </div>
  );
}

function ProgressTable({ points }: { points: ProgressPoint[] }) {
  return (
    <div className="overflow-x-auto rounded-2xl border bg-card">
      <table className="w-full min-w-[720px] text-sm">
        <caption className="sr-only">Metrics for each completed session</caption>
        <thead>
          <tr className="border-b text-left text-xs text-muted-foreground">
            <th scope="col" className="px-4 py-3 font-medium">Session</th>
            <th scope="col" className="px-4 py-3 font-medium">Date</th>
            <th scope="col" className="px-4 py-3 text-right font-medium">Turns</th>
            <th scope="col" className="px-4 py-3 text-right font-medium">Words/turn</th>
            <th scope="col" className="px-4 py-3 text-right font-medium">Questions</th>
            <th scope="col" className="px-4 py-3 text-right font-medium">Fillers/100w</th>
            <th scope="col" className="px-4 py-3 text-right font-medium">Pace (wpm)</th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {[...points].reverse().map((p) => (
            <tr key={p.session_id} className="border-b last:border-0">
              <th scope="row" className="px-4 py-3 text-left font-medium">
                <Link href={`/sessions/${p.session_id}`} className="hover:underline">
                  {p.title}
                </Link>
              </th>
              <td className="px-4 py-3 text-muted-foreground">{shortDate(p.started_at)}</td>
              <td className="px-4 py-3 text-right">{p.user_turns}</td>
              <td className="px-4 py-3 text-right">{p.avg_words_per_turn != null ? Math.round(p.avg_words_per_turn) : "—"}</td>
              <td className="px-4 py-3 text-right">{p.questions_asked}</td>
              <td className="px-4 py-3 text-right">{p.filler_per_100_words ?? "—"}</td>
              <td className="px-4 py-3 text-right">{p.words_per_minute != null ? Math.round(p.words_per_minute) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CategoryBreakdown({ counts, total }: { counts: Record<string, number>; total: number }) {
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (rows.length === 0) return null;
  const max = Math.max(...rows.map(([, n]) => n));
  return (
    <section className="rounded-2xl border bg-card p-5" aria-labelledby="by-category">
      <h3 id="by-category" className="text-sm font-semibold">
        Sessions by category
      </h3>
      <p className="mb-4 text-xs text-muted-foreground">Completed sessions, all time ({total} total).</p>
      <ul className="space-y-3">
        {rows.map(([id, n]) => {
          const meta = categoryMeta(id);
          const Icon = meta.icon;
          return (
            <li key={id} className="grid grid-cols-[minmax(0,10rem)_1fr_2rem] items-center gap-3 text-sm">
              <span className="flex items-center gap-2 truncate">
                <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                {CATEGORY_META[id as keyof typeof CATEGORY_META]?.label ?? id}
              </span>
              <span className="h-2.5 rounded-full bg-muted" aria-hidden>
                <span className="block h-full rounded-full bg-[var(--chart-1)]" style={{ width: `${(n / max) * 100}%` }} />
              </span>
              <span className="text-right tabular-nums">{n}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
