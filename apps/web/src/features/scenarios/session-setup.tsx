"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, ChevronDown, Clock, Loader2, Mic, Target, UserRound } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { ErrorState, LoadingRows } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { categoryMeta } from "@/features/scenarios/meta";
import { DifficultyDots } from "@/features/scenarios/scenario-card";
import { defaultSettings, useStartSession } from "@/features/scenarios/use-start-session";
import { SetupStatus, SetupStatusLink } from "@/features/settings/setup-status";
import { useConversationOptions, usePreferences, useProviders, useScenario, useVoices } from "@/lib/api/hooks";
import type { ScenarioDetail, SessionSettings } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const DURATIONS = ["open", "5", "10", "15", "20", "30"] as const;

const setupSchema = z.object({
  style: z.enum(["friendly", "neutral_professional", "busy_client", "curious_interviewer", "skeptical_stakeholder"]),
  difficulty: z.enum(["gentle", "standard", "challenging"]),
  duration: z.enum(DURATIONS),
  feedback_intensity: z.enum(["light", "standard", "detailed"]),
  voice_enabled: z.boolean(),
  voice: z.string().nullable(),
  speech_speed: z.number().min(0.7).max(1.3),
  hints_enabled: z.boolean(),
  focus_objectives: z.array(z.string()).max(8, "Choose up to 8 objectives."),
});

type SetupValues = z.infer<typeof setupSchema>;

export function SessionSetup({ scenarioId }: { scenarioId: string }) {
  const { data: scenario, error, isLoading, refetch } = useScenario(scenarioId);
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (isLoading || !scenario) return <LoadingRows rows={5} />;
  return <SetupForm scenario={scenario} />;
}

function SetupForm({ scenario }: { scenario: ScenarioDetail }) {
  const { data: prefs } = usePreferences();
  const { data: options } = useConversationOptions();
  const { data: providers } = useProviders();
  const { data: voices } = useVoices();
  const { start, pendingId } = useStartSession();
  const meta = categoryMeta(scenario.category);
  const Icon = meta.icon;

  const toValues = (s: SessionSettings): SetupValues => ({
    style: s.style ?? "friendly",
    difficulty: s.difficulty ?? "standard",
    duration: s.duration_minutes ? (String(s.duration_minutes) as SetupValues["duration"]) : "open",
    feedback_intensity: s.feedback_intensity ?? "standard",
    voice_enabled: s.voice_enabled ?? true,
    voice: s.voice ?? null,
    speech_speed: s.speech_speed ?? 1,
    hints_enabled: s.hints_enabled ?? true,
    focus_objectives: s.focus_objectives ?? [],
  });

  const form = useForm<SetupValues>({
    resolver: zodResolver(setupSchema),
    defaultValues: toValues(defaultSettings(prefs, scenario)),
  });
  const { control, handleSubmit, reset, formState } = form;

  // Apply saved preferences once they load (unless the user already changed something).
  useEffect(() => {
    if (prefs && !formState.isDirty) reset(toValues(defaultSettings(prefs, scenario)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefs]);

  const llm = providers?.components.find((c) => c.kind === "llm");
  const tts = providers?.components.find((c) => c.kind === "tts");
  const llmReady = llm?.status.health.status === "ready";
  const voiceAvailable = tts ? tts.selection.provider !== "none" && tts.status.health.status !== "unavailable" : false;
  const voiceEnabled = useWatch({ control, name: "voice_enabled" });
  const [advancedOpen, setAdvancedOpen] = useState(false);

  const onSubmit = handleSubmit((values) =>
    start(scenario, {
      style: values.style,
      difficulty: values.difficulty,
      duration_minutes: values.duration === "open" ? null : Number(values.duration),
      language: "en",
      voice_enabled: values.voice_enabled && voiceAvailable,
      voice: values.voice,
      speech_speed: values.speech_speed,
      feedback_intensity: values.feedback_intensity,
      hints_enabled: values.hints_enabled,
      focus_objectives: values.focus_objectives,
    }),
  );

  return (
    <div>
      <Button variant="ghost" size="sm" asChild className="-ml-2 mb-4">
        <Link href="/scenarios">
          <ArrowLeft aria-hidden /> Practice library
        </Link>
      </Button>

      <header className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-start">
        <span className={cn("flex size-12 shrink-0 items-center justify-center rounded-2xl", meta.tone)}>
          <Icon className="size-6" aria-hidden />
        </span>
        <div className="space-y-2">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{meta.label}</p>
          <h1 className="font-display text-3xl font-medium tracking-tight text-balance">{scenario.title}</h1>
          <p className="max-w-2xl text-muted-foreground">{scenario.summary}</p>
          <div className="flex flex-wrap gap-4 pt-1">
            <DifficultyDots difficulty={scenario.difficulty} />
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Clock className="size-3.5" aria-hidden /> About {scenario.estimated_minutes} minutes
            </span>
            <span className="text-xs text-muted-foreground">
              {scenario.who_starts === "ai" ? "Your partner starts" : "You start the conversation"}
            </span>
          </div>
        </div>
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <form onSubmit={(e) => void onSubmit(e)} className="space-y-8" aria-label="Session settings">
          <section className="grid gap-4 rounded-2xl border bg-card p-5 sm:grid-cols-2 sm:p-6">
            <div className="space-y-1.5">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Target className="size-4 text-primary" aria-hidden /> Your goal
              </h2>
              <p className="text-sm text-muted-foreground">{scenario.goal}</p>
            </div>
            <div className="space-y-1.5">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <UserRound className="size-4 text-partner" aria-hidden /> Your partner
              </h2>
              <p className="text-sm text-muted-foreground">{scenario.ai_role}</p>
            </div>
          </section>

          <fieldset className="space-y-3">
            <legend className="text-sm font-semibold">Partner style</legend>
            <Controller
              control={control}
              name="style"
              render={({ field }) => (
                <RadioGroup value={field.value} onValueChange={field.onChange} className="grid gap-2 sm:grid-cols-2">
                  {options?.styles.map((style) => (
                    <Label
                      key={style.id}
                      htmlFor={`style-${style.id}`}
                      className="flex cursor-pointer items-start gap-3 rounded-xl border bg-card p-3.5 font-normal transition-colors has-data-[state=checked]:border-primary/50 has-data-[state=checked]:bg-accent"
                    >
                      <RadioGroupItem id={`style-${style.id}`} value={style.id} className="mt-0.5" />
                      <span className="space-y-0.5">
                        <span className="block text-sm font-medium">
                          {style.label}
                          {style.id === scenario.default_style && (
                            <span className="ml-1.5 text-xs font-normal text-muted-foreground">(suggested)</span>
                          )}
                        </span>
                        <span className="block text-xs text-muted-foreground">{style.description}</span>
                      </span>
                    </Label>
                  ))}
                </RadioGroup>
              )}
            />
          </fieldset>

          <div className="grid gap-6 sm:grid-cols-2">
            <fieldset className="space-y-3">
              <legend className="text-sm font-semibold">Difficulty</legend>
              <Controller
                control={control}
                name="difficulty"
                render={({ field }) => (
                  <RadioGroup value={field.value} onValueChange={field.onChange} className="space-y-1.5">
                    {options?.difficulties.map((d) => (
                      <Label key={d.id} htmlFor={`difficulty-${d.id}`} className="flex cursor-pointer items-center gap-3 font-normal">
                        <RadioGroupItem id={`difficulty-${d.id}`} value={d.id} />
                        <span className="text-sm">
                          <span className="font-medium">{d.label}</span>
                          <span className="text-muted-foreground"> — {d.description}</span>
                        </span>
                      </Label>
                    ))}
                  </RadioGroup>
                )}
              />
            </fieldset>
            <div className="space-y-3">
              <Label htmlFor="duration" className="text-sm font-semibold">
                Session length
              </Label>
              <Controller
                control={control}
                name="duration"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="duration" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {DURATIONS.map((d) => (
                        <SelectItem key={d} value={d}>
                          {d === "open" ? "Open-ended — end when you like" : `${d} minutes`}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
              <p className="text-xs text-muted-foreground">
                With a length set, you’ll get a gentle reminder — the conversation is never cut off.
              </p>
            </div>
          </div>

          <fieldset className="space-y-3">
            <legend className="text-sm font-semibold">What do you want to focus on?</legend>
            <p className="text-xs text-muted-foreground">
              Optional. Feedback will check these specifically. Leave all unticked to check every objective.
            </p>
            <Controller
              control={control}
              name="focus_objectives"
              render={({ field }) => (
                <div className="grid gap-2 sm:grid-cols-2">
                  {scenario.learning_objectives.map((objective, index) => {
                    const checked = field.value.includes(objective);
                    return (
                      <Label
                        key={objective}
                        htmlFor={`objective-${index}`}
                        className="flex cursor-pointer items-start gap-3 rounded-xl border bg-card p-3 text-sm font-normal has-data-[state=checked]:border-primary/50"
                      >
                        <Checkbox
                          id={`objective-${index}`}
                          checked={checked}
                          onCheckedChange={(value) =>
                            field.onChange(value ? [...field.value, objective] : field.value.filter((o) => o !== objective))
                          }
                          className="mt-0.5"
                        />
                        {objective}
                      </Label>
                    );
                  })}
                </div>
              )}
            />
          </fieldset>

          <div className="grid gap-6 sm:grid-cols-2">
            <fieldset className="space-y-3">
              <legend className="text-sm font-semibold">Feedback detail</legend>
              <Controller
                control={control}
                name="feedback_intensity"
                render={({ field }) => (
                  <RadioGroup value={field.value} onValueChange={field.onChange} className="space-y-1.5">
                    {options?.feedback_intensities.map((f) => (
                      <Label key={f.id} htmlFor={`fb-${f.id}`} className="flex cursor-pointer items-center gap-3 font-normal">
                        <RadioGroupItem id={`fb-${f.id}`} value={f.id} />
                        <span className="text-sm">
                          <span className="font-medium">{f.label}</span>
                          <span className="text-muted-foreground"> — {f.description}</span>
                        </span>
                      </Label>
                    ))}
                  </RadioGroup>
                )}
              />
            </fieldset>
            <div className="space-y-3">
              <span className="text-sm font-semibold">Spoken replies</span>
              <Controller
                control={control}
                name="voice_enabled"
                render={({ field }) => (
                  <Label htmlFor="voice-enabled" className="flex items-start gap-3 font-normal">
                    <Switch
                      id="voice-enabled"
                      checked={field.value && voiceAvailable}
                      onCheckedChange={field.onChange}
                      disabled={!voiceAvailable}
                    />
                    <span className="text-sm text-muted-foreground">
                      {voiceAvailable
                        ? "Hear your partner’s replies. You can switch this off during the session."
                        : "No voice is available. Replies will be shown as text. Set up a voice in Settings."}
                    </span>
                  </Label>
                )}
              />
            </div>
          </div>

          <Collapsible open={advancedOpen} onOpenChange={setAdvancedOpen} className="rounded-2xl border bg-card">
            <CollapsibleTrigger className="flex w-full items-center justify-between px-5 py-4 text-left text-sm font-semibold">
              Advanced
              <ChevronDown className={cn("size-4 transition-transform", advancedOpen && "rotate-180")} aria-hidden />
            </CollapsibleTrigger>
            <CollapsibleContent className="space-y-6 border-t px-5 py-5">
              <div className="space-y-2">
                <Label htmlFor="voice" className="text-sm font-medium">
                  Voice
                </Label>
                <Controller
                  control={control}
                  name="voice"
                  render={({ field }) => (
                    <Select
                      value={field.value ?? "default"}
                      onValueChange={(v) => field.onChange(v === "default" ? null : v)}
                      disabled={!voiceEnabled || !voiceAvailable}
                    >
                      <SelectTrigger id="voice" className="w-full sm:w-80">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="default">Default ({tts?.status.voice ?? "provider default"})</SelectItem>
                        {voices?.map((v) => (
                          <SelectItem key={v.id} value={v.id}>
                            {v.display_name} {v.language ? `· ${v.language}` : ""}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </div>
              <div className="max-w-sm space-y-3">
                <Controller
                  control={control}
                  name="speech_speed"
                  render={({ field }) => (
                    <>
                      <div className="flex items-center justify-between">
                        <Label htmlFor="speech-speed" className="text-sm font-medium">
                          Speaking pace
                        </Label>
                        <span className="text-sm text-muted-foreground tabular-nums">{field.value.toFixed(2)}×</span>
                      </div>
                      <Slider
                        id="speech-speed"
                        min={0.7}
                        max={1.3}
                        step={0.05}
                        value={[field.value]}
                        onValueChange={([v]) => field.onChange(v)}
                        disabled={!voiceEnabled || !voiceAvailable}
                        aria-label="Speaking pace"
                      />
                      <p className="text-xs text-muted-foreground">Slow the partner down if you are practising listening.</p>
                    </>
                  )}
                />
              </div>
              <Controller
                control={control}
                name="hints_enabled"
                render={({ field }) => (
                  <Label htmlFor="hints" className="flex items-center gap-3 font-normal">
                    <Switch id="hints" checked={field.value} onCheckedChange={field.onChange} />
                    <span className="text-sm">Show the hints panel during the conversation</span>
                  </Label>
                )}
              />
              <div className="space-y-1 text-sm">
                <p className="font-medium">Practice language</p>
                <p className="text-muted-foreground">
                  English. Other languages need a multilingual speech model (see Settings → Models).
                </p>
              </div>
            </CollapsibleContent>
          </Collapsible>

          <div className="sticky bottom-20 z-10 flex flex-col gap-2 rounded-2xl border bg-card/95 p-4 shadow-md backdrop-blur sm:flex-row sm:items-center lg:bottom-4">
            <p className="flex-1 text-sm text-muted-foreground">
              {llmReady
                ? "Everything is ready. Your partner will greet you when you start."
                : llm
                  ? `${llm.status.health.message} ${llm.status.health.recovery ?? ""}`
                  : "Checking that the language model is ready…"}
            </p>
            <Button type="submit" size="lg" className="h-11" disabled={!llmReady || pendingId !== null}>
              {pendingId ? <Loader2 className="animate-spin" aria-hidden /> : <Mic aria-hidden />}
              Start conversation
            </Button>
          </div>
        </form>

        <aside className="space-y-4" aria-label="Session details">
          <div className="rounded-2xl border bg-card p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold">Who processes this session</h2>
              <SetupStatusLink />
            </div>
            <SetupStatus compact />
            <p className="mt-3 text-xs text-muted-foreground">
              {providers?.privacy.level === "local"
                ? "Everything runs on this Mac. Audio is never stored; transcripts are saved locally so you can review them."
                : "Check Settings → Privacy to see which providers receive data."}
            </p>
          </div>
          {scenario.success_criteria.length > 0 && (
            <div className="rounded-2xl border bg-card p-5">
              <h2 className="mb-2 text-sm font-semibold">What success looks like</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                {scenario.success_criteria.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
