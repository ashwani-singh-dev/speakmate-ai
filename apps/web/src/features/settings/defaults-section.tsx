"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Save } from "lucide-react";
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { SectionCard } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { describeError } from "@/lib/api/client";
import { useConversationOptions, usePreferences, useUpdatePreferences } from "@/lib/api/hooks";
import type { Preferences } from "@/lib/api/types";

const schema = z.object({
  display_name: z
    .string()
    .max(40, "Use 40 characters or fewer.")
    .regex(/^[\p{L}\p{N} .'-]*$/u, "Use letters, numbers, spaces, apostrophes, dots or hyphens."),
  default_style: z.enum(["friendly", "neutral_professional", "busy_client", "curious_interviewer", "skeptical_stakeholder"]),
  default_difficulty: z.enum(["gentle", "standard", "challenging"]),
  default_feedback_intensity: z.enum(["light", "standard", "detailed"]),
  default_duration: z.enum(["0", "5", "10", "15", "20", "30"]),
  voice_enabled: z.boolean(),
  speech_speed: z.number().min(0.7).max(1.3),
});

type Values = z.infer<typeof schema>;

function toValues(p: Partial<Preferences> = {}): Values {
  return {
    display_name: p.display_name ?? "",
    default_style: p.default_style ?? "friendly",
    default_difficulty: p.default_difficulty ?? "standard",
    default_feedback_intensity: p.default_feedback_intensity ?? "standard",
    default_duration: String(p.default_duration_minutes ?? 0) as Values["default_duration"],
    voice_enabled: p.voice_enabled ?? true,
    speech_speed: p.speech_speed ?? 1,
  };
}

export function DefaultsSection() {
  const { data: prefs } = usePreferences();
  const { data: options } = useConversationOptions();
  const update = useUpdatePreferences();
  // Complete defaults even before preferences load (also during server rendering).
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: toValues(prefs) });
  const { control, register, handleSubmit, reset, formState } = form;

  useEffect(() => {
    if (prefs) reset(toValues(prefs));
  }, [prefs, reset]);

  const onSubmit = handleSubmit((values) =>
    update.mutate(
      {
        display_name: values.display_name.trim() || null,
        default_style: values.default_style,
        default_difficulty: values.default_difficulty,
        default_feedback_intensity: values.default_feedback_intensity,
        default_duration_minutes: Number(values.default_duration),
        voice_enabled: values.voice_enabled,
        speech_speed: values.speech_speed,
      },
      {
        onSuccess: (saved) => {
          reset(toValues(saved));
          toast.success("Practice defaults saved");
        },
        onError: (e) => toast.error(describeError(e).message),
      },
    ),
  );

  return (
    <SectionCard id="defaults" title="You and your practice defaults" description="Used whenever you press Start without customising.">
      <form onSubmit={(e) => void onSubmit(e)} className="space-y-5" noValidate>
        <div className="max-w-sm space-y-1.5">
          <Label htmlFor="display-name">Your name (optional)</Label>
          <Input id="display-name" autoComplete="given-name" aria-invalid={!!formState.errors.display_name} {...register("display_name")} />
          <p className="text-xs text-muted-foreground">Your partner may use it during role-plays. Stored only on this Mac.</p>
          {formState.errors.display_name && (
            <p role="alert" className="text-xs text-danger">
              {formState.errors.display_name.message}
            </p>
          )}
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <ControlledSelect control={control} name="default_style" label="Partner style" options={options?.styles.map((o) => [o.id, o.label]) ?? []} />
          <ControlledSelect control={control} name="default_difficulty" label="Difficulty" options={options?.difficulties.map((o) => [o.id, o.label]) ?? []} />
          <ControlledSelect
            control={control}
            name="default_feedback_intensity"
            label="Feedback detail"
            options={options?.feedback_intensities.map((o) => [o.id, o.label]) ?? []}
          />
          <ControlledSelect
            control={control}
            name="default_duration"
            label="Session length"
            options={[["0", "Open-ended"], ["5", "5 minutes"], ["10", "10 minutes"], ["15", "15 minutes"], ["20", "20 minutes"], ["30", "30 minutes"]]}
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Controller
            control={control}
            name="voice_enabled"
            render={({ field }) => (
              <Label htmlFor="default-voice" className="flex items-center gap-3 font-normal">
                <Switch id="default-voice" checked={field.value} onCheckedChange={field.onChange} />
                Spoken replies on by default
              </Label>
            )}
          />
          <Controller
            control={control}
            name="speech_speed"
            render={({ field }) => (
              <div className="space-y-2">
                <div className="flex justify-between text-sm">
                  <Label htmlFor="default-speed">Partner speaking pace</Label>
                  <span className="text-muted-foreground tabular-nums">{(field.value ?? 1).toFixed(2)}×</span>
                </div>
                <Slider id="default-speed" min={0.7} max={1.3} step={0.05} value={[field.value]} onValueChange={([v]) => field.onChange(v)} aria-label="Partner speaking pace" />
              </div>
            )}
          />
        </div>
        <Button type="submit" disabled={!formState.isDirty || update.isPending}>
          {update.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Save aria-hidden />} Save defaults
        </Button>
      </form>
    </SectionCard>
  );
}

function ControlledSelect({
  control,
  name,
  label,
  options,
}: {
  control: ReturnType<typeof useForm<Values>>["control"];
  name: "default_style" | "default_difficulty" | "default_feedback_intensity" | "default_duration";
  label: string;
  options: [string, string][];
}) {
  const id = `pref-${name}`;
  return (
    <Controller
      control={control}
      name={name}
      render={({ field }) => (
        <div className="space-y-1.5">
          <Label htmlFor={id}>{label}</Label>
          <Select value={field.value} onValueChange={field.onChange}>
            <SelectTrigger id={id} className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {options.map(([value, text]) => (
                <SelectItem key={value} value={value}>
                  {text}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}
    />
  );
}
