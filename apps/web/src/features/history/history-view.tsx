"use client";

import { Download, History as HistoryIcon, Loader2, Mic, Search, SearchX, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/common/states";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { CATEGORY_META, categoryMeta, type CategoryId } from "@/features/scenarios/meta";
import { describeError } from "@/lib/api/client";
import { exportUrl, useDeleteAllSessions, useDeleteSession, useHistory, type HistoryFilters } from "@/lib/api/hooks";
import type { SessionListItem } from "@/lib/api/types";
import { cn, formatDateTime, formatMinutes } from "@/lib/utils";

const PAGE = 15;
const RANGES = { all: null, "7": 7, "30": 30, "90": 90 } as const;
type Range = keyof typeof RANGES;

export function HistoryView() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<CategoryId | "all">("all");
  const [status, setStatus] = useState<"all" | "completed" | "interrupted">("all");
  const [range, setRange] = useState<Range>("all");
  // Computed when the range changes (an event); day granularity keeps the query key stable.
  const [dateFrom, setDateFrom] = useState<string | undefined>(undefined);
  const [limit, setLimit] = useState(PAGE);
  const deferredQuery = useDeferredValue(query.trim());

  const changeRange = (value: Range) => {
    setRange(value);
    const days = RANGES[value];
    if (!days) {
      setDateFrom(undefined);
      return;
    }
    const date = new Date();
    date.setHours(0, 0, 0, 0);
    date.setDate(date.getDate() - days);
    setDateFrom(date.toISOString());
  };

  const filters: HistoryFilters = {
    q: deferredQuery || undefined,
    category: category === "all" ? undefined : category,
    status: status === "all" ? undefined : status,
    date_from: dateFrom,
    limit,
  };
  const { data, error, isLoading, refetch, isFetching } = useHistory(filters);
  const filtered = Boolean(filters.q || filters.category || filters.status || filters.date_from);
  const total = data?.total ?? 0;

  return (
    <div>
      <PageHeader
        title="History"
        description="Every conversation is stored only on this Mac. Open one to read the transcript and feedback."
        actions={total > 0 || filtered ? <HistoryActions /> : undefined}
      />

      <div className="mb-6 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_auto_auto]">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Label htmlFor="history-search" className="sr-only">
            Search history
          </Label>
          <Input
            id="history-search"
            type="search"
            className="h-10 pl-9"
            placeholder="Search titles and transcripts"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(PAGE);
            }}
          />
        </div>
        <FilterSelect
          label="Scenario category"
          value={category}
          onChange={(v) => {
            setCategory(v as CategoryId | "all");
            setLimit(PAGE);
          }}
          options={[["all", "All categories"], ...Object.entries(CATEGORY_META).map(([id, m]) => [id, m.label] as [string, string])]}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={(v) => {
            setStatus(v as typeof status);
            setLimit(PAGE);
          }}
          options={[
            ["all", "Any status"],
            ["completed", "Completed"],
            ["interrupted", "Not finished"],
          ]}
        />
        <FilterSelect
          label="Date range"
          value={range}
          onChange={(v) => {
            changeRange(v as Range);
            setLimit(PAGE);
          }}
          options={[
            ["all", "All time"],
            ["7", "Last 7 days"],
            ["30", "Last 30 days"],
            ["90", "Last 90 days"],
          ]}
        />
      </div>

      {error && <ErrorState error={error} onRetry={() => void refetch()} />}
      {isLoading && <LoadingRows rows={5} />}
      {data && data.items.length === 0 && !filtered && (
        <EmptyState
          icon={HistoryIcon}
          title="No conversations yet"
          description="When you finish a practice session, its transcript and feedback will be listed here."
          action={
            <Button asChild>
              <Link href="/scenarios">
                <Mic aria-hidden /> Start practising
              </Link>
            </Button>
          }
        />
      )}
      {data && data.items.length === 0 && filtered && (
        <EmptyState icon={SearchX} title="No sessions match" description="Try different words or clear the filters." />
      )}
      {data && data.items.length > 0 && (
        <>
          <p className="mb-3 text-sm text-muted-foreground" aria-live="polite">
            {total} {total === 1 ? "session" : "sessions"}
            {filtered ? " match" : ""}
          </p>
          <ul className={cn("space-y-3", isFetching && "opacity-80")}>
            {data.items.map((session) => (
              <HistoryRow key={session.id} session={session} />
            ))}
          </ul>
          {data.items.length < total && (
            <div className="mt-6 flex justify-center">
              <Button variant="outline" onClick={() => setLimit((l) => l + PAGE)} disabled={isFetching}>
                {isFetching && <Loader2 className="animate-spin" aria-hidden />} Show more
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
}) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger aria-label={label} className="h-10 w-full sm:w-44">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map(([v, l]) => (
          <SelectItem key={v} value={v}>
            {l}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function HistoryActions() {
  const removeAll = useDeleteAllSessions();
  return (
    <>
      <Button variant="outline" asChild>
        <a href={exportUrl()} download="speakmate-export.json">
          <Download aria-hidden /> Export all
        </a>
      </Button>
      <AlertDialog>
        <AlertDialogTrigger asChild>
          <Button variant="outline">
            <Trash2 aria-hidden /> Delete all
          </Button>
        </AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete all history?</AlertDialogTitle>
            <AlertDialogDescription>
              Every transcript, metric and feedback report on this Mac will be permanently deleted. Scenarios and
              settings are kept. This cannot be undone — export first if you want a copy.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                removeAll.mutate(undefined, {
                  onSuccess: (result) => toast.success(`Deleted ${result.deleted} sessions`),
                  onError: (e) => toast.error(describeError(e).message),
                })
              }
            >
              Delete everything
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function HistoryRow({ session }: { session: SessionListItem }) {
  const remove = useDeleteSession();
  const meta = categoryMeta(session.category);
  const Icon = meta.icon;
  const unfinished = session.status !== "completed";
  return (
    <li className="flex flex-col gap-3 rounded-2xl border bg-card p-4 sm:flex-row sm:items-center">
      <Link href={`/sessions/${session.id}`} className="flex min-w-0 flex-1 items-start gap-3 rounded-lg">
        <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", meta.tone)}>
          <Icon className="size-5" aria-hidden />
        </span>
        <span className="min-w-0 flex-1 space-y-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{session.title}</span>
            {unfinished ? (
              <Badge variant="outline">Not finished</Badge>
            ) : session.feedback_status === "ready" ? (
              <Badge variant="secondary" className="gap-1">
                <Sparkles className="size-3" aria-hidden /> Feedback ready
              </Badge>
            ) : session.feedback_status === "insufficient_data" ? (
              <Badge variant="outline">Short session</Badge>
            ) : null}
          </span>
          <span className="block text-xs text-muted-foreground">
            {formatDateTime(session.started_at)} · {formatMinutes(session.active_seconds)} · {session.user_turns}{" "}
            {session.user_turns === 1 ? "turn" : "turns"} · {session.user_words} words
          </span>
          {session.preview && <span className="line-clamp-1 block text-sm text-muted-foreground">“{session.preview}”</span>}
        </span>
      </Link>
      <div className="flex shrink-0 gap-2 sm:pl-2">
        {unfinished && (
          <Button size="sm" asChild>
            <Link href={`/practice/${session.id}`}>
              <Mic aria-hidden /> Continue
            </Link>
          </Button>
        )}
        <Button size="sm" variant="outline" asChild>
          <Link href={`/sessions/${session.id}`}>Open</Link>
        </Button>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button size="icon-sm" variant="ghost" aria-label={`Delete ${session.title} from ${formatDateTime(session.started_at)}`}>
              <Trash2 aria-hidden />
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Delete this session?</AlertDialogTitle>
              <AlertDialogDescription>
                “{session.title}” from {formatDateTime(session.started_at)} and its feedback will be permanently deleted.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={() =>
                  remove.mutate(session.id, {
                    onSuccess: () => toast.success("Session deleted"),
                    onError: (e) => toast.error(describeError(e).message),
                  })
                }
              >
                Delete
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
    </li>
  );
}
