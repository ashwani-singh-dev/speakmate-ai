"use client";

import {
  ArrowLeft,
  AudioLines,
  Keyboard,
  Lightbulb,
  Loader2,
  Mic,
  MicOff,
  Pause,
  Play,
  RefreshCw,
  Send,
  ShieldCheck,
  Square,
  Target,
  Volume2,
  VolumeX,
  WifiOff,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { LogoMark } from "@/components/brand/logo";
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
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { STATE_COPY } from "@/features/conversation/conversation-state";
import { LevelMeter, type MeterSource } from "@/features/conversation/components/level-meter";
import { StateIndicator } from "@/features/conversation/components/state-indicator";
import { TalkButton, type TalkMode } from "@/features/conversation/components/talk-button";
import { TranscriptPanel } from "@/features/conversation/components/transcript-panel";
import { useLiveConversation, type LiveConversation } from "@/features/conversation/use-live-conversation";
import { useEndSession, usePreferences } from "@/lib/api/hooks";
import type { SessionDetail } from "@/lib/api/types";
import { cn, formatDuration, formatMs } from "@/lib/utils";

const TALKABLE = new Set(["READY", "ERROR", "INTERRUPTED", "THINKING", "SPEAKING"]);

export function partnerName(aiRole: string): string {
  const first = aiRole.split(",")[0]?.trim() ?? "";
  return first.length > 0 && first.length <= 24 && /^[A-Z]/.test(first) && !first.includes(" a ") ? first : "Partner";
}

/**
 * Active practice time: the server's stored total plus time accumulated while this
 * page is running (paused time is excluded). Remounted (via `key`) when the server's
 * base changes, e.g. after a reconnect, so time is never counted twice.
 */
function SessionClock({ base, running, goalSeconds }: { base: number; running: boolean; goalSeconds: number | null }) {
  const [accumulated, setAccumulated] = useState(0);
  const [current, setCurrent] = useState(0);

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    const id = setInterval(() => setCurrent((Date.now() - start) / 1000), 1000);
    return () => {
      clearInterval(id);
      setAccumulated((total) => total + (Date.now() - start) / 1000);
      setCurrent(0);
    };
  }, [running]);

  const elapsed = base + accumulated + current;
  return (
    <div className="text-right font-mono text-sm tabular-nums" aria-label={`Practice time ${formatDuration(elapsed)}`}>
      {formatDuration(elapsed)}
      {goalSeconds && <span className="text-muted-foreground"> / {formatDuration(goalSeconds)}</span>}
    </div>
  );
}

export function Studio({ sessionId }: { sessionId: string }) {
  const { data: prefs } = usePreferences();
  // Hands-free can be switched per session; it starts from the saved preference.
  const [handsFreeOverride, setHandsFree] = useState<boolean | null>(null);
  const handsFree = handsFreeOverride ?? prefs?.talk_mode === "hands_free";
  const voiceInterrupts = prefs?.voice_interrupts ?? false;
  const liveOptions = useMemo(() => ({ handsFree, voiceInterrupts }), [handsFree, voiceInterrupts]);
  const live = useLiveConversation(sessionId, liveOptions);
  const router = useRouter();
  const manualMode: TalkMode = prefs?.talk_mode === "hold" ? "hold" : "toggle";
  const talkMode: TalkMode = handsFree ? "hands_free" : manualMode;
  const textSize = prefs?.transcript_text_size ?? "standard";
  const { state } = live;
  const session = state.session;

  useEffect(() => {
    if (state.ended) router.replace(`/sessions/${sessionId}`);
  }, [state.ended, router, sessionId]);

  useKeyboardShortcuts(live, talkMode);

  if (state.connection === "failed" || state.connection === "closed") {
    return <ConnectionFailed live={live} sessionId={sessionId} />;
  }
  if (!session) {
    return (
      <div className="flex min-h-dvh items-center justify-center" aria-busy="true">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Connecting to your practice session…
        </p>
      </div>
    );
  }
  return (
    <StudioLayout
      live={live}
      session={session}
      talkMode={talkMode}
      textSize={textSize}
      hintsEnabled={prefs?.hints_enabled ?? true}
      handsFree={handsFree}
      onHandsFreeChange={setHandsFree}
      voiceInterrupts={voiceInterrupts}
    />
  );
}

function StudioLayout({
  live,
  session,
  talkMode,
  textSize,
  hintsEnabled,
  handsFree,
  onHandsFreeChange,
  voiceInterrupts,
}: {
  live: LiveConversation;
  session: SessionDetail;
  talkMode: TalkMode;
  textSize: "standard" | "large" | "x-large";
  hintsEnabled: boolean;
  handsFree: boolean;
  onHandsFreeChange: (value: boolean) => void;
  voiceInterrupts: boolean;
}) {
  const { state, recording } = live;
  const name = partnerName(session.scenario.ai_role);
  const serverState = state.serverState;
  const connected = state.connection === "open";
  const running = live.started && connected && !["PAUSED", "COMPLETED", "IDLE"].includes(serverState);
  const goalSeconds = session.settings.duration_minutes ? session.settings.duration_minutes * 60 : null;
  const [typing, setTyping] = useState(false);

  const meterSource: MeterSource = recording ? "mic" : serverState === "SPEAKING" ? "output" : "none";
  const meterLabel =
    meterSource === "mic"
      ? "Live microphone level"
      : meterSource === "output"
        ? `Live level of ${name}'s voice`
        : "Audio level (idle)";
  const canTalk = connected && live.started && TALKABLE.has(serverState) && live.mic.status !== "unsupported";
  const interrupting = serverState === "THINKING" || serverState === "SPEAKING";

  return (
    <div className="flex h-dvh flex-col bg-background" data-transcript-size={textSize}>
      <StudioHeader live={live} session={session} running={running} goalSeconds={goalSeconds} />

      <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,1fr)_minmax(360px,440px)] lg:grid-rows-1">
        {/* Transcript (right on desktop, top on mobile) */}
        <aside
          aria-label="Transcript"
          className="order-1 min-h-0 overflow-y-auto border-b px-4 py-5 sm:px-6 lg:order-2 lg:border-b-0 lg:border-l lg:bg-surface-raised/50"
        >
          <div className="mb-4 hidden items-center justify-between lg:flex">
            <h2 className="text-sm font-semibold">Transcript</h2>
            {hintsEnabled && <HintsSheet session={session} />}
          </div>
          <TranscriptPanel entries={state.entries} partnerName={name} textSize={textSize} />
        </aside>

        {/* Stage + controls (left on desktop, docked at the bottom on mobile) */}
        <section
          aria-label="Conversation controls"
          className="order-2 flex flex-col items-center justify-center gap-5 bg-background px-4 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:px-6 lg:order-1 lg:gap-7 lg:py-10"
        >
          <PartnerCard name={name} role={session.scenario.ai_role} state={serverState} />
          <div className="flex flex-col items-center gap-3">
            <StateIndicator state={serverState} recording={recording !== null} />
            <div
              className={cn(
                "w-64 max-w-full sm:w-80",
                meterSource === "mic" ? "[--meter-color:var(--user)]" : "[--meter-color:var(--partner)]",
              )}
            >
              <LevelMeter source={meterSource} levels={live.levels} outputLevel={live.outputLevel} label={meterLabel} className="h-12 sm:h-16" />
            </div>
          </div>

          <Banners live={live} />

          {handsFree && live.started && (
            <p className="max-w-sm text-center text-xs text-muted-foreground" role="note">
              Hands-free is on: start talking and pause for a second to send.
              {voiceInterrupts ? " You can interrupt by speaking." : " Tap the button to interrupt a reply."}
            </p>
          )}

          <TalkButton
            mode={talkMode}
            recording={recording !== null}
            autoSend={recording?.source === "vad"}
            disabled={!canTalk && recording === null}
            interrupting={interrupting}
            onStart={() => void live.startTalking({ source: "manual" })}
            onStop={() => void live.stopTalking()}
          />

          <SecondaryControls
            live={live}
            onType={() => setTyping((t) => !t)}
            typing={typing}
            session={session}
            hintsEnabled={hintsEnabled}
            handsFree={handsFree}
            onHandsFreeChange={onHandsFreeChange}
          />
          {typing && <TypeInstead live={live} onDone={() => setTyping(false)} />}
        </section>
      </div>

      <StatusBar live={live} session={session} />
      <LiveAnnouncer live={live} />
      {!live.started && <BeginOverlay live={live} session={session} name={name} />}
    </div>
  );
}

function StudioHeader({
  live,
  session,
  running,
  goalSeconds,
}: {
  live: LiveConversation;
  session: SessionDetail;
  running: boolean;
  goalSeconds: number | null;
}) {
  const local = session.privacy_level === "local";
  return (
    <header className="flex items-center gap-3 border-b px-3 py-2.5 sm:px-5">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button asChild variant="ghost" size="icon" aria-label="Leave the studio (your conversation is saved)">
            <Link href="/history">
              <ArrowLeft aria-hidden />
            </Link>
          </Button>
        </TooltipTrigger>
        <TooltipContent>Leave — your conversation is saved and can be resumed</TooltipContent>
      </Tooltip>
      <LogoMark className="hidden size-7 sm:block" />
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-sm font-semibold sm:text-base">{session.title}</h1>
        <p className="hidden truncate text-xs text-muted-foreground sm:block">{session.scenario.goal}</p>
      </div>
      <Tooltip>
        <TooltipTrigger asChild>
          <span
            className={cn(
              "hidden items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium md:inline-flex",
              local ? "bg-success-soft text-success" : "bg-warning-soft text-warning",
            )}
          >
            <ShieldCheck className="size-3.5" aria-hidden />
            {local ? "Private · on this Mac" : session.privacy_level === "test" ? "Test providers" : "Uses cloud"}
          </span>
        </TooltipTrigger>
        <TooltipContent className="max-w-64">
          {local
            ? "Speech recognition, the language model and the voice all run locally. Audio is never stored."
            : "Some processing uses a provider outside this Mac. See Settings → Privacy."}
        </TooltipContent>
      </Tooltip>
      <SessionClock key={session.active_seconds} base={session.active_seconds} running={running} goalSeconds={goalSeconds} />
      <EndSessionButton live={live} sessionId={session.id} />
    </header>
  );
}

function EndSessionButton({ live, sessionId }: { live: LiveConversation; sessionId: string }) {
  const endRest = useEndSession();
  const router = useRouter();
  const [ending, setEnding] = useState(false);
  const userTurns = live.state.entries.filter((e) => e.role === "user" && e.status !== "processing").length;

  const onConfirm = async () => {
    setEnding(true);
    if (!live.end()) {
      // Not connected: end over REST instead so the session is still finalised.
      try {
        await endRest.mutateAsync(sessionId);
      } finally {
        router.replace(`/sessions/${sessionId}`);
      }
    }
  };

  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button size="sm" variant="outline" disabled={ending}>
          {ending ? <Loader2 className="animate-spin" aria-hidden /> : <Square aria-hidden />}
          End
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>End this conversation?</AlertDialogTitle>
          <AlertDialogDescription>
            {userTurns > 0
              ? "Your transcript is saved and SpeakMate will prepare feedback based on what you said."
              : "You haven’t spoken yet, so there won’t be much to review. You can end anyway."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep practising</AlertDialogCancel>
          <AlertDialogAction onClick={() => void onConfirm()}>End and review</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function PartnerCard({ name, role, state }: { name: string; role: string; state: string }) {
  const speaking = state === "SPEAKING";
  return (
    <div className="hidden flex-col items-center gap-3 text-center sm:flex">
      <div className="relative">
        {speaking && (
          <span aria-hidden className="absolute -inset-3 rounded-full bg-partner/15 motion-safe:animate-breathe" />
        )}
        <div
          className={cn(
            "relative flex size-20 items-center justify-center rounded-full font-display text-3xl font-medium ring-1 transition-colors lg:size-24",
            speaking ? "bg-partner text-primary-foreground ring-partner" : "bg-partner-soft text-partner ring-border",
          )}
          aria-hidden
        >
          {name === "Partner" ? "AI" : name.slice(0, 1)}
        </div>
      </div>
      <div>
        <p className="font-semibold">{name}</p>
        <p className="mx-auto max-w-sm text-xs text-pretty text-muted-foreground">
          AI practice partner · {role.split(",").slice(1).join(",").trim() || role}
        </p>
      </div>
    </div>
  );
}

function Banners({ live }: { live: LiveConversation }) {
  const { state, mic } = live;
  if (state.connection === "reconnecting") {
    return (
      <div role="status" className="flex w-full max-w-md items-center gap-3 rounded-xl bg-warning-soft px-4 py-3 text-sm">
        <WifiOff className="size-4 shrink-0 text-warning" aria-hidden />
        <span className="flex-1">Connection lost. Reconnecting…</span>
        <Button size="sm" variant="outline" onClick={live.reconnect}>
          Retry now
        </Button>
      </div>
    );
  }
  if (state.error) {
    return (
      <div role="alert" className="w-full max-w-md space-y-2 rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm">
        <p className="font-semibold">{state.error.message}</p>
        {state.error.recovery && <p className="text-muted-foreground">{state.error.recovery}</p>}
        <div className="flex flex-wrap gap-2 pt-1">
          {state.error.retryable && (
            <Button size="sm" onClick={live.retry}>
              <RefreshCw aria-hidden /> Retry
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={live.dismissError}>
            Dismiss
          </Button>
          <Button size="sm" variant="ghost" asChild>
            <Link href="/settings#diagnostics">Check setup</Link>
          </Button>
        </div>
      </div>
    );
  }
  if (mic.error && mic.status === "blocked") {
    return (
      <div role="alert" className="w-full max-w-md space-y-1 rounded-xl bg-warning-soft px-4 py-3 text-sm">
        <p className="flex items-center gap-2 font-semibold">
          <MicOff className="size-4 text-warning" aria-hidden /> {mic.error.message}
        </p>
        <p className="text-muted-foreground">{mic.error.recovery}</p>
        <p className="text-muted-foreground">You can keep practising by typing your replies.</p>
      </div>
    );
  }
  if (state.notice) {
    return (
      <div role="status" className="flex w-full max-w-md items-start gap-3 rounded-xl bg-info-soft px-4 py-3 text-sm">
        <p className="flex-1">{state.notice.message}</p>
        <button
          type="button"
          onClick={live.dismissNotice}
          className="rounded-md p-0.5 text-muted-foreground hover:text-foreground"
          aria-label="Dismiss message"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
    );
  }
  return null;
}

function SecondaryControls({
  live,
  onType,
  typing,
  session,
  hintsEnabled,
  handsFree,
  onHandsFreeChange,
}: {
  live: LiveConversation;
  onType: () => void;
  typing: boolean;
  session: SessionDetail;
  hintsEnabled: boolean;
  handsFree: boolean;
  onHandsFreeChange: (value: boolean) => void;
}) {
  const { state } = live;
  const s = state.serverState;
  const paused = s === "PAUSED";
  const replying = s === "SPEAKING" || s === "THINKING";
  const voiceAvailable = state.capabilities?.voice_output ?? false;
  return (
    <div className="flex flex-wrap items-center justify-center gap-2">
      {replying && (
        <Button variant="outline" size="sm" onClick={live.stopSpeaking}>
          <Square aria-hidden /> Stop reply
        </Button>
      )}
      <Button
        variant="outline"
        size="sm"
        onClick={paused ? live.resume : live.pause}
        disabled={!live.started || s === "TRANSCRIBING" || s === "IDLE"}
      >
        {paused ? <Play aria-hidden /> : <Pause aria-hidden />}
        {paused ? "Resume" : "Pause"}
      </Button>
      {live.mic.status !== "unsupported" && (
        <Button
          variant={handsFree ? "secondary" : "outline"}
          size="sm"
          aria-pressed={handsFree}
          onClick={() => onHandsFreeChange(!handsFree)}
          disabled={!live.started}
        >
          <AudioLines aria-hidden /> Hands-free
        </Button>
      )}
      <Button variant={typing ? "secondary" : "outline"} size="sm" onClick={onType} aria-expanded={typing} disabled={!live.started}>
        <Keyboard aria-hidden /> Type instead
      </Button>
      {voiceAvailable && (
        <Button
          variant="outline"
          size="sm"
          onClick={() => live.setVoiceEnabled(!state.voiceEnabled)}
          aria-pressed={!state.voiceEnabled}
        >
          {state.voiceEnabled ? <Volume2 aria-hidden /> : <VolumeX aria-hidden />}
          {state.voiceEnabled ? "Voice on" : "Voice off"}
        </Button>
      )}
      {hintsEnabled && (
        <span className="lg:hidden">
          <HintsSheet session={session} />
        </span>
      )}
    </div>
  );
}

function TypeInstead({ live, onDone }: { live: LiveConversation; onDone: () => void }) {
  const [text, setText] = useState("");
  const max = live.state.limits?.max_text_chars ?? 2000;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (live.sendText(text)) {
      setText("");
      onDone();
    }
  };
  return (
    <form onSubmit={submit} className="flex w-full max-w-md items-end gap-2">
      <label htmlFor="typed-reply" className="sr-only">
        Type your reply
      </label>
      <Textarea
        id="typed-reply"
        autoFocus
        value={text}
        maxLength={max}
        rows={2}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }
        }}
        placeholder="Type your reply and press Enter"
        className="min-h-12 resize-none"
      />
      <Button type="submit" size="icon-lg" aria-label="Send reply" disabled={!text.trim()}>
        <Send aria-hidden />
      </Button>
    </form>
  );
}

function HintsSheet({ session }: { session: SessionDetail }) {
  const { scenario, settings } = session;
  const objectives = settings.focus_objectives?.length ? settings.focus_objectives : scenario.learning_objectives;
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="ghost" size="sm">
          <Lightbulb aria-hidden /> Hints
        </Button>
      </SheetTrigger>
      <SheetContent className="w-full overflow-y-auto sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Goal and hints</SheetTitle>
          <SheetDescription>Use these if you feel stuck. They are optional.</SheetDescription>
        </SheetHeader>
        <div className="space-y-6 px-4 pb-6 text-sm">
          <section className="space-y-2">
            <h3 className="flex items-center gap-2 font-semibold">
              <Target className="size-4 text-primary" aria-hidden /> Your goal
            </h3>
            <p className="text-muted-foreground">{scenario.goal}</p>
          </section>
          <section className="space-y-2">
            <h3 className="font-semibold">You’re practising</h3>
            <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
              {objectives.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
          </section>
          {scenario.hints.length > 0 && (
            <section className="space-y-2">
              <h3 className="flex items-center gap-2 font-semibold">
                <Lightbulb className="size-4 text-warning" aria-hidden /> Hints
              </h3>
              <ul className="space-y-2">
                {scenario.hints.map((h) => (
                  <li key={h} className="rounded-lg bg-muted px-3 py-2">
                    {h}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function StatusBar({ live, session }: { live: LiveConversation; session: SessionDetail }) {
  const { state, mic } = live;
  const metrics = state.lastMetrics;
  const providers = session.providers;
  return (
    <footer className="hidden flex-wrap items-center gap-x-5 gap-y-1 border-t px-5 py-2 text-xs text-muted-foreground md:flex">
      <span className="flex items-center gap-1.5">
        {mic.status === "ready" ? <Mic className="size-3.5 text-success" aria-hidden /> : <MicOff className="size-3.5" aria-hidden />}
        {mic.status === "ready"
          ? `${mic.info?.deviceLabel ?? "Microphone"}${mic.info?.echoCancellation ? " · echo cancellation on" : ""}`
          : mic.status === "blocked"
            ? "Microphone blocked"
            : "Microphone off"}
      </span>
      <span>
        Speech: {providers.stt?.display_name ?? "—"} {providers.stt?.model ? `(${providers.stt.model})` : ""}
      </span>
      <span>
        Model: {providers.llm?.display_name ?? "—"} {providers.llm?.model ? `(${providers.llm.model})` : ""}
      </span>
      <span>
        Voice: {providers.tts?.display_name ?? "—"} {providers.tts?.voice ? `(${providers.tts.voice})` : ""}
      </span>
      {metrics?.first_audio_ms != null && (
        <span className="ml-auto" title="Measured from the end of your speech to the first audio of the reply">
          Last reply started in {formatMs(metrics.first_audio_ms)}
          {metrics.llm_cold_start ? " (model was loading)" : ""}
        </span>
      )}
      <Badge variant="outline" className="font-normal">
        {state.connection === "open" ? "Connected" : state.connection}
      </Badge>
    </footer>
  );
}

function LiveAnnouncer({ live }: { live: LiveConversation }) {
  const text = live.recording ? STATE_COPY.LISTENING.announce : STATE_COPY[live.state.serverState].announce;
  return (
    <div aria-live="polite" aria-atomic="true" className="sr-only">
      {live.started ? text : ""}
    </div>
  );
}

function BeginOverlay({ live, session, name }: { live: LiveConversation; session: SessionDetail; name: string }) {
  const [busy, setBusy] = useState(false);
  const resumed = session.turns.length > 0;
  const aiStarts = session.scenario.who_starts === "ai" && !resumed;
  const ready = live.state.connection === "open";
  const start = async (withMic: boolean) => {
    setBusy(true);
    try {
      await live.begin({ withMic });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="begin-title"
      className="fixed inset-0 z-40 flex items-end justify-center bg-background/80 p-4 backdrop-blur-sm sm:items-center"
    >
      <div className="w-full max-w-lg space-y-5 rounded-3xl border bg-card p-6 shadow-lg motion-safe:animate-rise sm:p-8">
        <div className="space-y-2">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            {resumed ? "Resume practice" : "Ready when you are"}
          </p>
          <h2 id="begin-title" className="font-display text-2xl font-medium text-balance">
            {session.title}
          </h2>
          <p className="text-sm text-muted-foreground">{session.scenario.goal}</p>
        </div>
        <div className="rounded-2xl bg-muted/70 p-4 text-sm">
          <p className="font-medium">
            {resumed
              ? `Pick up where you left off with ${name}.`
              : aiStarts
                ? `${name} will start the conversation.`
                : `You start the conversation — ${name} is waiting.`}
          </p>
          <p className="mt-1 text-muted-foreground">
            Tap the microphone to speak, then tap again to send. Your microphone is only recorded while the button
            is active. Audio is processed {session.privacy_level === "local" ? "on this Mac" : "by your selected providers"} and is never stored.
          </p>
        </div>
        {live.mic.error && (
          <div role="alert" className="rounded-2xl bg-warning-soft p-4 text-sm">
            <p className="font-semibold">{live.mic.error.message}</p>
            <p className="mt-1 text-muted-foreground">{live.mic.error.recovery}</p>
          </div>
        )}
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button size="lg" className="h-11 flex-1" disabled={!ready || busy} onClick={() => void start(true)} autoFocus>
            {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Mic aria-hidden />}
            {resumed ? "Resume conversation" : "Start conversation"}
          </Button>
          <Button size="lg" variant="outline" className="h-11" disabled={!ready || busy} onClick={() => void start(false)}>
            <Keyboard aria-hidden /> Type only
          </Button>
        </div>
        {!ready && (
          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" aria-hidden /> Connecting…
          </p>
        )}
      </div>
    </div>
  );
}

function ConnectionFailed({ live, sessionId }: { live: LiveConversation; sessionId: string }) {
  const ended = live.state.connectionDetail?.includes("already ended");
  return (
    <div className="flex min-h-dvh items-center justify-center p-6">
      <div className="max-w-md space-y-4 text-center">
        <WifiOff className="mx-auto size-8 text-muted-foreground" aria-hidden />
        <h1 className="text-xl font-semibold">{ended ? "This session has ended" : "Can't connect to the session"}</h1>
        <p className="text-sm text-muted-foreground">{live.state.connectionDetail}</p>
        {!ended && (
          <p className="text-sm text-muted-foreground">
            Make sure the SpeakMate API is running (<code className="font-mono">make dev</code>), then try again.
          </p>
        )}
        <div className="flex justify-center gap-2">
          {ended ? (
            <Button asChild>
              <Link href={`/sessions/${sessionId}`}>Open the review</Link>
            </Button>
          ) : (
            <Button onClick={live.reconnect}>
              <RefreshCw aria-hidden /> Try again
            </Button>
          )}
          <Button variant="outline" asChild>
            <Link href="/">Home</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return (
    target.isContentEditable ||
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    (tag === "BUTTON" && !target.hasAttribute("aria-keyshortcuts")) ||
    target.closest("[role=dialog]") !== null
  );
}

/** Space: talk (toggle or hold). Escape: cancel recording or stop the reply. */
function useKeyboardShortcuts(live: LiveConversation, mode: TalkMode) {
  const { startTalking, stopTalking, cancelTalking, stopSpeaking, recording, started } = live;
  const serverState = live.state.serverState;
  const isRecording = recording !== null;
  const handlers = useMemo(() => ({ startTalking, stopTalking, cancelTalking, stopSpeaking }), [
    startTalking,
    stopTalking,
    cancelTalking,
    stopSpeaking,
  ]);

  const onKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (!started || isTypingTarget(event.target)) return;
      if (event.code === "Space") {
        event.preventDefault();
        if (event.repeat) return;
        if (mode === "hold") {
          if (!isRecording) void handlers.startTalking();
        } else void (isRecording ? handlers.stopTalking() : handlers.startTalking());
      } else if (event.key === "Escape") {
        if (isRecording) void handlers.cancelTalking();
        else if (serverState === "SPEAKING" || serverState === "THINKING") handlers.stopSpeaking();
      }
    },
    [started, mode, isRecording, handlers, serverState],
  );

  const onKeyUp = useCallback(
    (event: KeyboardEvent) => {
      if (mode === "hold" && event.code === "Space" && isRecording) {
        event.preventDefault();
        void handlers.stopTalking();
      }
    },
    [mode, isRecording, handlers],
  );

  useEffect(() => {
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [onKeyDown, onKeyUp]);
}
