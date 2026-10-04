"use client";

import {
  ArrowLeft,
  AudioLines,
  BookOpenCheck,
  CircleCheck,
  CircleDashed,
  CircleHelp,
  Dumbbell,
  FileText,
  Info,
  Loader2,
  MessageSquareQuote,
  Mic,
  Play,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorState, LoadingRows } from "@/components/common/states";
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
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { partnerName } from "@/features/conversation/components/studio";
import { useStartSession } from "@/features/scenarios/use-start-session";
import { ApiError, describeError } from "@/lib/api/client";
import {
  useDeleteSession,
  useEndSession,
  useFeedback,
  useRateFeedback,
  useRegenerateFeedback,
  useSession,
} from "@/lib/api/hooks";
import type { Evidence, FeedbackItem, FeedbackReport, Metrics, SessionDetail, Turn } from "@/lib/api/types";
import { cn, formatDateTime, formatDuration } from "@/lib/utils";

interface Highlight {
  turnId: string;
  start: number;
  end: number;
}

export function SessionReview({ sessionId }: { sessionId: string }) {
  const session = useSession(sessionId);
  const feedback = useFeedback(sessionId);
  const [highlight, setHighlight] = useState<Highlight | null>(null);

  if (session.error) return <ErrorState error={session.error} onRetry={() => void session.refetch()} />;
  if (!session.data) return <LoadingRows rows={6} />;
  const detail = session.data;
  const feedbackMissing = feedback.error instanceof ApiError && feedback.error.code === "feedback_not_found";

  const showEvidence = (evidence: Evidence) => {
    setHighlight({ turnId: evidence.turn_id, start: evidence.char_start, end: evidence.char_end });
    const node = document.getElementById(`turn-${evidence.turn_id}`);
    node?.scrollIntoView({ behavior: "smooth", block: "center" });
    node?.focus({ preventScroll: true });
  };

  return (
    <div>
      <ReviewHeader session={detail} />
      {detail.status !== "completed" && <UnfinishedBanner session={detail} />}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(320px,400px)]">
        <div className="min-w-0 space-y-6">
          {feedbackMissing || detail.status !== "completed" ? (
            <EmptyState
              icon={BookOpenCheck}
              title="Feedback appears when the session ends"
              description="End the conversation to get observations and coaching based on what you said."
            />
          ) : feedback.error ? (
            <ErrorState error={feedback.error} onRetry={() => void feedback.refetch()} />
          ) : !feedback.data ? (
            <LoadingRows rows={4} />
          ) : (
            <FeedbackBody session={detail} report={feedback.data} onEvidence={showEvidence} />
          )}
        </div>
        <TranscriptColumn session={detail} highlight={highlight} />
      </div>
    </div>
  );
}

function ReviewHeader({ session }: { session: SessionDetail }) {
  const router = useRouter();
  const remove = useDeleteSession();
  const { start, pendingId } = useStartSession();
  const userTurns = session.turns.filter((t) => t.role === "user").length;
  return (
    <header className="mb-6 space-y-4">
      <Button variant="ghost" size="sm" asChild className="-ml-2">
        <Link href="/history">
          <ArrowLeft aria-hidden /> History
        </Link>
      </Button>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1.5">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Session review</p>
          <h1 className="font-display text-3xl font-medium tracking-tight text-balance">{session.title}</h1>
          <p className="text-sm text-muted-foreground">
            {formatDateTime(session.started_at)} · {formatDuration(session.active_seconds)} of practice · {userTurns}{" "}
            {userTurns === 1 ? "turn" : "turns"} from you
          </p>
        </div>
        <div className="flex gap-2">
          {session.scenario.id && (
            <Button
              onClick={() => void start({ id: session.scenario.id!, default_style: session.settings.style ?? "friendly" }, session.settings)}
              disabled={pendingId !== null}
            >
              {pendingId ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
              Practise again
            </Button>
          )}
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button variant="outline" size="icon" aria-label="Delete this session">
                <Trash2 aria-hidden />
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Delete this session?</AlertDialogTitle>
                <AlertDialogDescription>
                  The transcript, metrics and feedback are permanently removed from this Mac.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction
                  variant="destructive"
                  onClick={() =>
                    remove.mutate(session.id, {
                      onSuccess: () => {
                        toast.success("Session deleted");
                        router.replace("/history");
                      },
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
      </div>
    </header>
  );
}

function UnfinishedBanner({ session }: { session: SessionDetail }) {
  const end = useEndSession();
  return (
    <div className="mb-6 flex flex-col gap-3 rounded-2xl border border-warning/30 bg-warning-soft p-4 sm:flex-row sm:items-center">
      <Info className="size-5 shrink-0 text-warning" aria-hidden />
      <p className="flex-1 text-sm">
        This conversation was not ended. Continue where you left off, or end it now to get feedback.
      </p>
      <div className="flex gap-2">
        <Button size="sm" asChild>
          <Link href={`/practice/${session.id}`}>
            <Mic aria-hidden /> Continue
          </Link>
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={end.isPending}
          onClick={() => end.mutate(session.id, { onError: (e) => toast.error(describeError(e).message) })}
        >
          End and get feedback
        </Button>
      </div>
    </div>
  );
}

function FeedbackBody({
  session,
  report,
  onEvidence,
}: {
  session: SessionDetail;
  report: FeedbackReport;
  onEvidence: (e: Evidence) => void;
}) {
  const observed = report.items.filter((i) => i.kind === "observed");
  const audio = report.items.filter((i) => i.kind === "audio");
  const ai = report.items.filter((i) => i.kind === "ai_suggestion" && i.category !== "objective");
  const objectives = report.items.filter((i) => i.kind === "ai_suggestion" && i.category === "objective");

  return (
    <>
      <AiSummary session={session} report={report} />
      {report.metrics && <MetricTiles metrics={report.metrics} />}

      {report.status === "insufficient_data" && (
        <div className="rounded-2xl border bg-card p-5 text-sm">
          <p className="font-medium">Not enough conversation for detailed coaching</p>
          <p className="mt-1 text-muted-foreground">
            AI coaching needs at least two of your turns and about 25 words. Try a slightly longer conversation next
            time — the observations below are still based on what you said.
          </p>
        </div>
      )}

      {objectives.length > 0 && (
        <FeedbackSection
          icon={BookOpenCheck}
          title="Learning objectives"
          label="AI assessment"
          description="Checked against your transcript. Each “demonstrated” claim is backed by a quote."
        >
          <ul className="space-y-3">
            {objectives.map((item) => (
              <ObjectiveRow key={item.id} item={item} onEvidence={onEvidence} />
            ))}
          </ul>
        </FeedbackSection>
      )}

      {ai.length > 0 && (
        <FeedbackSection
          icon={Sparkles}
          title="Coaching suggestions"
          label="AI-generated"
          description="Suggestions from the language model. Every quote was checked word for word against your transcript."
        >
          <div className="space-y-4">
            {ai.map((item) => (
              <SuggestionCard key={item.id} sessionId={session.id} item={item} onEvidence={onEvidence} />
            ))}
          </div>
        </FeedbackSection>
      )}
      {report.discarded_items > 0 && (
        <p className="flex items-start gap-2 text-xs text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {report.discarded_items} AI suggestion{report.discarded_items === 1 ? " was" : "s were"} removed because the
          quoted words did not appear in your transcript or the suggestion commented on personal traits.
        </p>
      )}

      {observed.length > 0 && (
        <FeedbackSection
          icon={FileText}
          title="Observed in your transcript"
          label="Counted, not generated"
          description="Simple, transparent counts from the words you said."
        >
          <div className="space-y-4">
            {observed.map((item) => (
              <ObservationCard key={item.id} sessionId={session.id} item={item} onEvidence={onEvidence} />
            ))}
          </div>
        </FeedbackSection>
      )}

      {audio.length > 0 && (
        <FeedbackSection
          icon={AudioLines}
          title="Measured from audio"
          label="Approximate"
          description="Derived from speech-recognition timings of your spoken answers."
        >
          <div className="space-y-4">
            {audio.map((item) => (
              <ObservationCard key={item.id} sessionId={session.id} item={item} onEvidence={onEvidence} />
            ))}
          </div>
        </FeedbackSection>
      )}

      {report.next_exercise && (
        <section className="rounded-2xl border border-primary/25 bg-accent p-5 sm:p-6" aria-labelledby="next-exercise">
          <div className="flex items-start gap-3">
            <Dumbbell className="mt-0.5 size-5 text-primary" aria-hidden />
            <div className="space-y-1.5">
              <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Next practice · AI suggestion</p>
              <h2 id="next-exercise" className="font-semibold">
                {report.next_exercise.title}
              </h2>
              <p className="text-sm text-pretty text-foreground/90">{report.next_exercise.instructions}</p>
            </div>
          </div>
        </section>
      )}
      <MethodNote />
    </>
  );
}

function AiSummary({ session, report }: { session: SessionDetail; report: FeedbackReport }) {
  const regenerate = useRegenerateFeedback(session.id);
  if (report.ai_status === "pending" || report.status === "generating") {
    return (
      <section className="flex items-center gap-3 rounded-2xl border bg-card p-5" aria-busy="true">
        <Loader2 className="size-5 animate-spin text-primary" aria-hidden />
        <div>
          <p className="font-medium">Preparing your coaching…</p>
          <p className="text-sm text-muted-foreground">
            The local language model is reading your transcript. This usually takes 10–40 seconds.
          </p>
        </div>
      </section>
    );
  }
  if (report.ai_status === "failed") {
    return (
      <section role="alert" className="space-y-2 rounded-2xl border border-danger/30 bg-danger-soft p-5">
        <p className="font-medium">AI coaching could not be generated</p>
        <p className="text-sm text-muted-foreground">{report.ai_error ?? "The language model did not respond."}</p>
        <Button size="sm" variant="outline" onClick={() => regenerate.mutate()} disabled={regenerate.isPending}>
          <RefreshCw aria-hidden /> Try again
        </Button>
      </section>
    );
  }
  if (!report.summary) return null;
  return (
    <section className="rounded-2xl border bg-card p-5 sm:p-6" aria-labelledby="summary-title">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 id="summary-title" className="font-semibold">
          Summary
        </h2>
        <Badge variant="secondary" className="gap-1">
          <Sparkles className="size-3" aria-hidden /> AI-generated
        </Badge>
        {report.ai_model && <span className="text-xs text-muted-foreground">by {report.ai_model}</span>}
      </div>
      <p className="mb-2 text-xs text-muted-foreground">
        Built only from the suggestions below that passed the transcript check.
      </p>
      <p className="text-[0.95rem] leading-relaxed text-pretty">{report.summary}</p>
    </section>
  );
}

function MetricTiles({ metrics }: { metrics: Metrics }) {
  const tiles: { label: string; value: string; help: string; kind: "observed" | "audio" }[] = [
    { label: "Your turns", value: String(metrics.user_turns), help: "Number of times you spoke or typed a reply.", kind: "observed" },
    { label: "Words you said", value: String(metrics.user_words), help: "Total words across your turns.", kind: "observed" },
    {
      label: "Words per turn",
      value: metrics.avg_words_per_turn != null ? String(Math.round(metrics.avg_words_per_turn)) : "—",
      help: "Average length of your answers.",
      kind: "observed",
    },
    {
      label: "Questions asked",
      value: String(metrics.questions_asked),
      help: "Sentences ending in “?”, starting with a question word, or indirect questions like “I'd love to know…”.",
      kind: "observed",
    },
    {
      label: "Likely fillers",
      value: String(metrics.filler_count),
      help:
        metrics.filler_per_100_words != null
          ? `${metrics.filler_per_100_words} per 100 words. Rule-based detection; speech recognition often drops “um” and “uh”.`
          : "Rule-based detection of words like “um”, “like”, “you know”.",
      kind: "observed",
    },
    {
      label: "Speaking pace",
      value: metrics.words_per_minute != null ? `~${Math.round(metrics.words_per_minute)} wpm` : "—",
      help:
        metrics.words_per_minute != null
          ? "Approximate: words in spoken answers divided by recognised speech time (includes short pauses)."
          : "Needs at least 3 spoken answers and 30 seconds of recognised speech.",
      kind: "audio",
    },
  ];
  return (
    <section aria-label="At a glance" className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {tiles.map((tile) => (
        <div key={tile.label} className="rounded-2xl border bg-card p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted-foreground">{tile.label}</span>
            <Tooltip>
              <TooltipTrigger asChild>
                <button type="button" className="rounded-full text-muted-foreground hover:text-foreground" aria-label={`How “${tile.label}” is calculated`}>
                  <CircleHelp className="size-3.5" aria-hidden />
                </button>
              </TooltipTrigger>
              <TooltipContent className="max-w-60">{tile.help}</TooltipContent>
            </Tooltip>
          </div>
          <p className="mt-1.5 text-xl font-semibold tabular-nums">{tile.value}</p>
          <p className="mt-0.5 text-[0.7rem] text-muted-foreground">
            {tile.value === "—" && tile.kind === "audio"
              ? "Needs 30 s of speech"
              : tile.kind === "audio"
                ? "Measured from audio"
                : "From transcript"}
          </p>
        </div>
      ))}
    </section>
  );
}

function FeedbackSection({
  icon: Icon,
  title,
  label,
  description,
  children,
}: {
  icon: typeof Sparkles;
  title: string;
  label: string;
  description: string;
  children: React.ReactNode;
}) {
  const id = title.toLowerCase().replaceAll(" ", "-");
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Icon className="size-4 text-primary" aria-hidden />
          <h2 id={id} className="font-semibold">
            {title}
          </h2>
          <Badge variant="outline" className="font-normal">
            {label}
          </Badge>
        </div>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  );
}

function EvidenceQuotes({ evidence, onEvidence }: { evidence: Evidence[]; onEvidence: (e: Evidence) => void }) {
  if (evidence.length === 0) return null;
  return (
    <ul className="space-y-1.5">
      {evidence.map((e) => (
        <li key={`${e.turn_id}-${e.char_start}`}>
          <button
            type="button"
            onClick={() => onEvidence(e)}
            className="group flex w-full items-start gap-2 rounded-lg border-l-2 border-primary/40 bg-muted/60 px-3 py-2 text-left text-sm transition-colors hover:bg-muted"
          >
            <MessageSquareQuote className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
            <span className="flex-1">
              <span className="italic">“{e.excerpt}”</span>
              <span className="mt-0.5 block text-xs text-muted-foreground group-hover:text-foreground">
                {e.speaker === "user" ? "You" : "Partner"} · turn {e.sequence + 1} — show in transcript
              </span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function RatingButtons({ sessionId, item }: { sessionId: string; item: FeedbackItem }) {
  const rate = useRateFeedback(sessionId);
  const set = (rating: "useful" | "not_useful") =>
    rate.mutate(
      { itemId: item.id, rating: item.user_rating === rating ? null : rating },
      { onError: (e) => toast.error(describeError(e).message) },
    );
  return (
    <div className="flex items-center gap-1" role="group" aria-label="Was this useful?">
      <span className="mr-1 text-xs text-muted-foreground">Useful?</span>
      <Button
        size="icon-sm"
        variant={item.user_rating === "useful" ? "secondary" : "ghost"}
        aria-pressed={item.user_rating === "useful"}
        aria-label="Mark as useful"
        onClick={() => set("useful")}
      >
        <ThumbsUp aria-hidden />
      </Button>
      <Button
        size="icon-sm"
        variant={item.user_rating === "not_useful" ? "secondary" : "ghost"}
        aria-pressed={item.user_rating === "not_useful"}
        aria-label="Mark as not useful"
        onClick={() => set("not_useful")}
      >
        <ThumbsDown aria-hidden />
      </Button>
    </div>
  );
}

function SuggestionCard({ sessionId, item, onEvidence }: { sessionId: string; item: FeedbackItem; onEvidence: (e: Evidence) => void }) {
  const strength =
    item.evidence_strength === "multiple" ? `Based on ${item.evidence.length} excerpts` : "Based on 1 excerpt";
  return (
    <article className={cn("space-y-3 rounded-2xl border bg-card p-5", item.category === "strength" && "border-success/30")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          {item.category === "strength" && <CircleCheck className="size-4 text-success" aria-hidden />}
          {item.title}
        </h3>
        <span className="text-xs text-muted-foreground">{strength}</span>
      </div>
      <p className="text-sm text-pretty">{item.observation}</p>
      <EvidenceQuotes evidence={item.evidence} onEvidence={onEvidence} />
      {item.suggestion && (
        <p className="text-sm">
          <span className="font-medium">Try: </span>
          {item.suggestion}
        </p>
      )}
      {item.alternative_wording && (
        <div className="rounded-xl bg-user-soft px-3.5 py-2.5 text-sm">
          <span className="text-xs font-medium tracking-wide text-user uppercase">Alternative wording</span>
          <p className="mt-0.5">“{item.alternative_wording}”</p>
        </div>
      )}
      <div className="flex justify-end">
        <RatingButtons sessionId={sessionId} item={item} />
      </div>
    </article>
  );
}

function ObservationCard({ sessionId, item, onEvidence }: { sessionId: string; item: FeedbackItem; onEvidence: (e: Evidence) => void }) {
  return (
    <article className="space-y-3 rounded-2xl border bg-card p-5">
      <h3 className="text-sm font-semibold">{item.title}</h3>
      <p className="text-sm text-pretty text-muted-foreground">{item.observation}</p>
      <EvidenceQuotes evidence={item.evidence} onEvidence={onEvidence} />
      {item.suggestion && (
        <p className="text-sm">
          <span className="font-medium">Tip: </span>
          {item.suggestion}
        </p>
      )}
      <div className="flex justify-end">
        <RatingButtons sessionId={sessionId} item={item} />
      </div>
    </article>
  );
}

function ObjectiveRow({ item, onEvidence }: { item: FeedbackItem; onEvidence: (e: Evidence) => void }) {
  const status = item.observation.startsWith("Demonstrated")
    ? { label: "Demonstrated", icon: CircleCheck, tone: "text-success bg-success-soft" }
    : item.observation.startsWith("Partly")
      ? { label: "Partly", icon: CircleDashed, tone: "text-warning bg-warning-soft" }
      : { label: "Not observed", icon: CircleDashed, tone: "text-muted-foreground bg-muted" };
  const Icon = status.icon;
  return (
    <li className="space-y-2 rounded-2xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <span className="text-sm font-medium">{item.title}</span>
        <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", status.tone)}>
          <Icon className="size-3.5" aria-hidden /> {status.label}
        </span>
      </div>
      <EvidenceQuotes evidence={item.evidence} onEvidence={onEvidence} />
    </li>
  );
}

function MethodNote() {
  return (
    <details className="rounded-2xl border bg-card p-5 text-sm">
      <summary className="cursor-pointer font-medium">How this feedback is made</summary>
      <div className="mt-3 space-y-2 text-muted-foreground">
        <p>
          <strong className="text-foreground">Observed in your transcript</strong> — counted with simple rules (words,
          turns, questions, likely fillers). No AI is involved.
        </p>
        <p>
          <strong className="text-foreground">Measured from audio</strong> — timings from speech recognition. Shown only
          when there is enough speech, and always approximate.
        </p>
        <p>
          <strong className="text-foreground">AI suggestions</strong> — written by the language model. SpeakMate keeps a
          suggestion only if every quote it cites appears word for word in your transcript, and removes any that comment
          on personality, emotions, confidence or accent. AI suggestions can still be wrong — use your judgement.
        </p>
        <p>SpeakMate never scores your voice, accent or personality.</p>
      </div>
    </details>
  );
}

function TranscriptColumn({ session, highlight }: { session: SessionDetail; highlight: Highlight | null }) {
  const name = partnerName(session.scenario.ai_role);
  const turns = session.turns;
  return (
    <aside className="lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)] lg:overflow-y-auto" aria-label="Conversation transcript">
      <div className="rounded-2xl border bg-card p-5">
        <h2 className="mb-4 font-semibold">Transcript</h2>
        {turns.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing was said in this session.</p>
        ) : (
          <ol className="space-y-4">
            {turns.map((turn) => (
              <TranscriptTurn key={turn.id} turn={turn} name={name} highlight={highlight?.turnId === turn.id ? highlight : null} />
            ))}
          </ol>
        )}
      </div>
    </aside>
  );
}

function TranscriptTurn({ turn, name, highlight }: { turn: Turn; name: string; highlight: Highlight | null }) {
  const isUser = turn.role === "user";
  const parts = useMemo(() => {
    if (!highlight) return [turn.text];
    return [turn.text.slice(0, highlight.start), turn.text.slice(highlight.start, highlight.end), turn.text.slice(highlight.end)];
  }, [turn.text, highlight]);
  return (
    <li
      id={`turn-${turn.id}`}
      tabIndex={-1}
      className={cn("scroll-mt-24 rounded-xl p-3 outline-none", highlight && "ring-2 ring-primary/40", isUser ? "bg-user-soft/70" : "bg-muted/50")}
    >
      <p className={cn("mb-1 text-xs font-semibold tracking-wide uppercase", isUser ? "text-user" : "text-partner")}>
        {isUser ? "You" : name} <span className="font-normal text-muted-foreground normal-case">· turn {turn.sequence + 1}</span>
        {turn.status === "interrupted" && <span className="ml-1 font-normal normal-case text-muted-foreground">· interrupted</span>}
      </p>
      <p className="text-sm leading-relaxed">
        {parts.length === 3 ? (
          <>
            {parts[0]}
            <mark className="rounded bg-warning-soft px-0.5 text-foreground ring-1 ring-warning/40">{parts[1]}</mark>
            {parts[2]}
          </>
        ) : (
          parts[0]
        )}
      </p>
    </li>
  );
}
