"use client";

import { Search, SearchX } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/common/states";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { CATEGORY_META, type CategoryId } from "@/features/scenarios/meta";
import { ScenarioCard } from "@/features/scenarios/scenario-card";
import { useStartSession } from "@/features/scenarios/use-start-session";
import { useScenarios, type ScenarioFilters } from "@/lib/api/hooks";
import { cn } from "@/lib/utils";

export function ScenarioLibrary() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<CategoryId | "all">("all");
  const [difficulty, setDifficulty] = useState<ScenarioFilters["difficulty"] | "all">("all");
  const deferredQuery = useDeferredValue(query.trim());
  const filters: ScenarioFilters = {
    q: deferredQuery || undefined,
    category: category === "all" ? undefined : category,
    difficulty: difficulty === "all" ? undefined : difficulty,
  };
  const { data, error, isLoading, refetch, isFetching } = useScenarios(filters);
  const { start, pendingId } = useStartSession();
  const allCount = data?.categories.reduce((sum, c) => sum + c.count, 0) ?? 0;

  return (
    <div>
      <PageHeader
        title="Practice library"
        description="Pick a situation to rehearse. Start straight away, or customise the partner's style, difficulty and length first."
      />

      <div className="mb-6 space-y-4">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <label htmlFor="scenario-search" className="sr-only">
            Search scenarios
          </label>
          <Input
            id="scenario-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search scenarios, e.g. interview, client, small talk"
            className="h-10 pl-9"
          />
        </div>
        <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
          <ToggleGroup
            type="single"
            value={category}
            onValueChange={(value) => value && setCategory(value as CategoryId | "all")}
            aria-label="Filter by category"
            className="flex w-max gap-1.5"
          >
            <ToggleGroupItem value="all" className="rounded-full border px-3.5 data-[state=on]:border-primary/40">
              All {allCount ? <span className="text-muted-foreground">{allCount}</span> : null}
            </ToggleGroupItem>
            {(Object.keys(CATEGORY_META) as CategoryId[]).map((id) => {
              const meta = CATEGORY_META[id];
              const Icon = meta.icon;
              const count = data?.categories.find((c) => c.id === id)?.count;
              return (
                <ToggleGroupItem key={id} value={id} className="rounded-full border px-3.5 data-[state=on]:border-primary/40">
                  <Icon aria-hidden /> {meta.label}
                  {count !== undefined && <span className="text-muted-foreground">{count}</span>}
                </ToggleGroupItem>
              );
            })}
          </ToggleGroup>
        </div>
        <ToggleGroup
          type="single"
          value={difficulty}
          onValueChange={(value) => value && setDifficulty(value as ScenarioFilters["difficulty"] | "all")}
          aria-label="Filter by difficulty"
          className="flex w-max gap-1"
          size="sm"
        >
          {(["all", "beginner", "intermediate", "advanced"] as const).map((d) => (
            <ToggleGroupItem key={d} value={d} className="rounded-full px-3 capitalize">
              {d === "all" ? "Any level" : d}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      {error && <ErrorState error={error} onRetry={() => void refetch()} />}
      {isLoading && <LoadingRows rows={4} />}
      {data && data.items.length === 0 && (
        <EmptyState
          icon={SearchX}
          title="No scenarios match"
          description="Try a different search term or clear the filters."
        />
      )}
      {data && data.items.length > 0 && (
        <div
          className={cn("grid gap-4 sm:grid-cols-2 xl:grid-cols-3", isFetching && "opacity-80 transition-opacity")}
          aria-busy={isFetching}
        >
          {data.items.map((scenario) => (
            <ScenarioCard
              key={scenario.id}
              scenario={scenario}
              onQuickStart={(s) => void start(s)}
              starting={pendingId === scenario.id}
            />
          ))}
        </div>
      )}
    </div>
  );
}
