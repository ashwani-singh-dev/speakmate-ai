"use client";

import { ArrowRight, Clock, Loader2, Mic, SlidersHorizontal } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { categoryMeta, DIFFICULTY_META } from "@/features/scenarios/meta";
import type { ScenarioSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export function DifficultyDots({ difficulty }: { difficulty: string }) {
  const meta = DIFFICULTY_META[difficulty] ?? DIFFICULTY_META.beginner;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
      <span className="flex gap-0.5" aria-hidden>
        {[1, 2, 3].map((n) => (
          <span key={n} className={cn("size-1.5 rounded-full", n <= meta.level ? "bg-foreground/70" : "bg-border")} />
        ))}
      </span>
      {meta.label}
    </span>
  );
}

export function ScenarioCard({
  scenario,
  onQuickStart,
  starting,
  className,
}: {
  scenario: ScenarioSummary;
  onQuickStart: (scenario: ScenarioSummary) => void;
  starting: boolean;
  className?: string;
}) {
  const meta = categoryMeta(scenario.category);
  const Icon = meta.icon;
  return (
    <article
      className={cn(
        "group flex flex-col rounded-2xl border bg-card p-5 shadow-xs transition-[box-shadow,border-color] hover:border-primary/30 hover:shadow-md",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <span className={cn("flex size-10 items-center justify-center rounded-xl", meta.tone)}>
          <Icon className="size-5" aria-hidden />
        </span>
        <span className="text-xs font-medium text-muted-foreground">{meta.label}</span>
      </div>
      <h3 className="mt-4 text-[1.02rem] leading-snug font-semibold">{scenario.title}</h3>
      <p className="mt-1.5 line-clamp-3 flex-1 text-sm text-pretty text-muted-foreground">{scenario.summary}</p>
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1">
        <DifficultyDots difficulty={scenario.difficulty} />
        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
          <Clock className="size-3.5" aria-hidden /> ~{scenario.estimated_minutes} min
        </span>
        <span className="text-xs text-muted-foreground">{scenario.who_starts === "ai" ? "Partner starts" : "You start"}</span>
      </div>
      <div className="mt-5 flex gap-2">
        <Button
          className="flex-1"
          onClick={() => onQuickStart(scenario)}
          disabled={starting}
          aria-label={`Start ${scenario.title} now`}
        >
          {starting ? <Loader2 className="animate-spin" aria-hidden /> : <Mic aria-hidden />}
          Start
        </Button>
        <Button variant="outline" asChild>
          <Link href={`/scenarios/${scenario.id}`} aria-label={`Customise ${scenario.title}`}>
            <SlidersHorizontal aria-hidden /> Customise
          </Link>
        </Button>
      </div>
    </article>
  );
}

export function ScenarioLink({ scenario }: { scenario: ScenarioSummary }) {
  const meta = categoryMeta(scenario.category);
  const Icon = meta.icon;
  return (
    <Link
      href={`/scenarios/${scenario.id}`}
      className="group flex items-center gap-3 rounded-xl border bg-card px-4 py-3 transition-colors hover:border-primary/30"
    >
      <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", meta.tone)}>
        <Icon className="size-4" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{scenario.title}</span>
        <span className="block truncate text-xs text-muted-foreground">{scenario.summary}</span>
      </span>
      <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
    </Link>
  );
}
