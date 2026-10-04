"use client";

import { ArrowRight, CalendarDays, Clock, History as HistoryIcon, Mic, PlayCircle, Sparkles, Target } from "lucide-react";
import Link from "next/link";

import { EmptyState, ErrorState, SectionCard } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { categoryMeta } from "@/features/scenarios/meta";
import { ScenarioCard } from "@/features/scenarios/scenario-card";
import { useStartSession } from "@/features/scenarios/use-start-session";
import { SetupStatus, SetupStatusLink } from "@/features/settings/setup-status";
import { useHistory, usePreferences, useProgress, useScenarios } from "@/lib/api/hooks";
import type { SessionListItem } from "@/lib/api/types";
import { cn, formatMinutes, formatRelative } from "@/lib/utils";

const FEATURED = [
  "casual-coffee-chat",
  "introduce-yourself-at-work",
  "explain-technical-project",
  "hr-interview",
  "freelance-discovery-call",
  "disagree-professionally",
];

export function Dashboard() {
  const { data: prefs } = usePreferences();
  const history = useHistory({ limit: 6 });
  const scenarios = useScenarios();
  const progress = useProgress();
  const { start, pendingId } = useStartSession();

  const items = history.data?.items ?? [];
  const unfinished = items.find((s) => s.status === "interrupted" || s.status === "active" || s.status === "paused");
  const featured = FEATURED.map((id) => scenarios.data?.items.find((s) => s.id === id)).filter(
    (s): s is NonNullable<typeof s> => Boolean(s),
  );
  const isFirstRun = history.isSuccess && history.data.total === 0;
  const name = prefs?.display_name;

  return (
    <div className="space-y-10">
      <section className="relative overflow-hidden rounded-3xl border bg-card px-6 py-8 sm:px-10 sm:py-10">
        <div aria-hidden className="pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-partner-soft blur-2xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-28 right-40 size-56 rounded-full bg-user-soft blur-2xl" />
        <div className="relative max-w-2xl space-y-4">
          <p className="text-sm font-medium text-muted-foreground">Practice conversations. Build confidence.</p>
          <h1 className="font-display text-3xl font-medium tracking-tight text-balance sm:text-4xl">
            {name ? `Welcome back, ${name}.` : isFirstRun ? "Welcome to SpeakMate." : "Welcome back."}
          </h1>
          <p className="max-w-xl text-pretty text-muted-foreground">
            {isFirstRun
              ? "Rehearse real conversations with a patient AI partner, then review feedback based on exactly what you said. Everything runs privately on this Mac."
              : "Pick up where you left off, or try something new. Go at your own pace."}
          </p>
          <div className="flex flex-wrap gap-2 pt-2">
            <Button size="lg" asChild className="h-11">
              <Link href="/scenarios">
                <Mic aria-hidden /> Start a conversation
              </Link>
            </Button>
            {featured[0] && (
              <Button size="lg" variant="outline" className="h-11" onClick={() => void start(featured[0])} disabled={pendingId !== null}>
                <PlayCircle aria-hidden /> Quick 5-minute chat
              </Button>
            )}
          </div>
        </div>
      </section>

      {unfinished && <ContinueCard session={unfinished} />}

      <section aria-labelledby="quick-start" className="space-y-4">
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 id="quick-start" className="text-lg font-semibold tracking-tight">
              Quick start
            </h2>
            <p className="text-sm text-muted-foreground">Popular situations to practise. Start now or customise first.</p>
          </div>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/scenarios">
              All scenarios <ArrowRight aria-hidden />
            </Link>
          </Button>
        </div>
        {scenarios.error && <ErrorState error={scenarios.error} onRetry={() => void scenarios.refetch()} />}
        {scenarios.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 3 }, (_, i) => (
              <Skeleton key={i} className="h-60 rounded-2xl" />
            ))}
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {featured.map((scenario) => (
              <ScenarioCard
                key={scenario.id}
                scenario={scenario}
                onQuickStart={(s) => void start(s)}
                starting={pendingId === scenario.id}
              />
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <SectionCard
          title="Recent sessions"
          description="Your latest practice, newest first."
          actions={
            items.length > 0 ? (
              <Button variant="ghost" size="sm" asChild>
                <Link href="/history">
                  View all <ArrowRight aria-hidden />
                </Link>
              </Button>
            ) : undefined
          }
        >
          {history.error && <ErrorState error={history.error} onRetry={() => void history.refetch()} compact />}
          {history.isLoading && <Skeleton className="h-32 w-full rounded-xl" />}
          {isFirstRun && (
            <EmptyState
              icon={HistoryIcon}
              title="No sessions yet"
              description="Your conversations will appear here with transcripts and feedback. Start with a short, friendly chat — five minutes is plenty."
              className="py-8"
            />
          )}
          {items.length > 0 && (
            <ul className="divide-y">
              {items.slice(0, 5).map((session) => (
                <RecentRow key={session.id} session={session} />
              ))}
            </ul>
          )}
        </SectionCard>

        <div className="space-y-6">
          <SectionCard title="Setup" description="Checked live on this Mac." actions={<SetupStatusLink />}>
            <SetupStatus compact />
          </SectionCard>
          {progress.data && progress.data.sessions_completed > 0 && (
            <SectionCard
              title="Your practice"
              description="Counted from completed sessions."
              actions={
                <Button variant="ghost" size="sm" asChild>
                  <Link href="/progress">Details</Link>
                </Button>
              }
            >
              <dl className="grid grid-cols-3 gap-3 text-center">
                <Stat icon={Target} label="Sessions" value={String(progress.data.sessions_completed)} />
                <Stat icon={Clock} label="Practised" value={formatMinutes(progress.data.total_practice_seconds)} />
                <Stat icon={CalendarDays} label="Days (30d)" value={String(progress.data.practice_days_last_30)} />
              </dl>
            </SectionCard>
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ icon: Icon, label, value }: { icon: typeof Target; label: string; value: string }) {
  return (
    <div className="rounded-xl bg-muted/60 px-2 py-3">
      <Icon className="mx-auto mb-1 size-4 text-muted-foreground" aria-hidden />
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
      <dt className="text-xs text-muted-foreground">{label}</dt>
    </div>
  );
}

function ContinueCard({ session }: { session: SessionListItem }) {
  const meta = categoryMeta(session.category);
  const Icon = meta.icon;
  return (
    <section
      aria-label="Continue previous practice"
      className="flex flex-col gap-4 rounded-2xl border border-primary/25 bg-accent p-5 sm:flex-row sm:items-center"
    >
      <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-xl", meta.tone)}>
        <Icon className="size-5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Continue where you left off</p>
        <p className="truncate font-semibold">{session.title}</p>
        <p className="text-sm text-muted-foreground">
          {session.user_turns} {session.user_turns === 1 ? "turn" : "turns"} so far · {formatRelative(session.started_at)}
        </p>
      </div>
      <div className="flex gap-2">
        <Button asChild>
          <Link href={`/practice/${session.id}`}>
            <Mic aria-hidden /> Continue
          </Link>
        </Button>
        <Button variant="outline" asChild>
          <Link href={`/sessions/${session.id}`}>Review</Link>
        </Button>
      </div>
    </section>
  );
}

function RecentRow({ session }: { session: SessionListItem }) {
  const meta = categoryMeta(session.category);
  const Icon = meta.icon;
  const statusLabel =
    session.status === "completed"
      ? session.feedback_status === "ready"
        ? "Feedback ready"
        : session.feedback_status === "generating"
          ? "Preparing feedback"
          : "Ended"
      : "Not finished";
  return (
    <li>
      <Link href={`/sessions/${session.id}`} className="flex items-center gap-3 py-3 hover:bg-muted/40 sm:-mx-2 sm:rounded-lg sm:px-2">
        <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", meta.tone)}>
          <Icon className="size-4" aria-hidden />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{session.title}</span>
          <span className="block truncate text-xs text-muted-foreground">
            {formatRelative(session.started_at)} · {session.user_turns} turns · {formatMinutes(session.active_seconds)}
          </span>
        </span>
        <span className="hidden items-center gap-1 text-xs text-muted-foreground sm:inline-flex">
          {session.feedback_status === "ready" && <Sparkles className="size-3.5 text-primary" aria-hidden />}
          {statusLabel}
        </span>
      </Link>
    </li>
  );
}
