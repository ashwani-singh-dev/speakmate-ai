"use client";

import { Laptop, Moon, Sun } from "lucide-react";
import { toast } from "sonner";

import { SectionCard } from "@/components/common/states";
import { useTheme } from "@/components/theme-provider";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Switch } from "@/components/ui/switch";
import { describeError } from "@/lib/api/client";
import { usePreferences, useUpdatePreferences } from "@/lib/api/hooks";
import type { PreferencesUpdate } from "@/lib/api/types";
import type { MotionPreference, ThemePreference } from "@/lib/theme";

export function AppearanceSection() {
  const { theme, setTheme, motion, setMotion } = useTheme();
  return (
    <SectionCard id="appearance" title="Appearance" description="Saved in this browser.">
      <div className="grid gap-6 sm:grid-cols-2">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">Theme</legend>
          <RadioGroup value={theme} onValueChange={(v) => setTheme(v as ThemePreference)} className="grid grid-cols-3 gap-2">
            {(
              [
                ["system", "System", Laptop],
                ["light", "Light", Sun],
                ["dark", "Dark", Moon],
              ] as const
            ).map(([value, label, Icon]) => (
              <Label
                key={value}
                htmlFor={`theme-${value}`}
                className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border bg-card p-3 font-normal has-data-[state=checked]:border-primary/50 has-data-[state=checked]:bg-accent"
              >
                <Icon className="size-5" aria-hidden />
                <span className="text-sm">{label}</span>
                <RadioGroupItem id={`theme-${value}`} value={value} className="sr-only" />
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">Motion</legend>
          <RadioGroup value={motion} onValueChange={(v) => setMotion(v as MotionPreference)} className="space-y-1.5">
            {(
              [
                ["system", "Follow system setting"],
                ["reduce", "Reduce motion"],
                ["allow", "Allow animation"],
              ] as const
            ).map(([value, label]) => (
              <Label key={value} htmlFor={`motion-${value}`} className="flex items-center gap-3 font-normal">
                <RadioGroupItem id={`motion-${value}`} value={value} />
                {label}
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
      </div>
    </SectionCard>
  );
}

export function AccessibilitySection() {
  const { data: prefs } = usePreferences();
  const update = useUpdatePreferences();
  const save = (patch: PreferencesUpdate) =>
    update.mutate(patch, { onError: (e) => toast.error(describeError(e).message) });

  return (
    <SectionCard id="accessibility" title="Accessibility" description="Make conversations comfortable to follow and control.">
      <div className="grid gap-6 sm:grid-cols-2">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">Microphone button</legend>
          <RadioGroup
            value={prefs?.talk_mode ?? "toggle"}
            onValueChange={(v) => save({ talk_mode: v as "toggle" | "hold" | "hands_free" })}
            className="space-y-1.5"
          >
            <Label htmlFor="talk-toggle" className="flex items-start gap-3 font-normal">
              <RadioGroupItem id="talk-toggle" value="toggle" className="mt-0.5" />
              <span>
                Tap to start, tap to send <span className="block text-xs text-muted-foreground">Easiest if holding is hard.</span>
              </span>
            </Label>
            <Label htmlFor="talk-hold" className="flex items-start gap-3 font-normal">
              <RadioGroupItem id="talk-hold" value="hold" className="mt-0.5" />
              <span>
                Hold to talk <span className="block text-xs text-muted-foreground">Like a walkie-talkie. Space works too.</span>
              </span>
            </Label>
            <Label htmlFor="talk-hands-free" className="flex items-start gap-3 font-normal">
              <RadioGroupItem id="talk-hands-free" value="hands_free" className="mt-0.5" />
              <span>
                Hands-free{" "}
                <span className="block text-xs text-muted-foreground">
                  Just talk; a short pause sends your turn. Works best in a quiet room.
                </span>
              </span>
            </Label>
          </RadioGroup>
          <Label htmlFor="voice-interrupts" className="mt-3 flex items-start gap-3 font-normal">
            <Switch
              id="voice-interrupts"
              checked={prefs?.voice_interrupts ?? false}
              onCheckedChange={(v) => save({ voice_interrupts: v })}
              disabled={(prefs?.talk_mode ?? "toggle") !== "hands_free"}
            />
            <span className="text-sm">
              Interrupt by speaking (hands-free){" "}
              <span className="block text-xs text-muted-foreground">
                Use headphones, otherwise the partner&apos;s own voice can trigger it.
              </span>
            </span>
          </Label>
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">Transcript text size</legend>
          <RadioGroup
            value={prefs?.transcript_text_size ?? "standard"}
            onValueChange={(v) => save({ transcript_text_size: v as "standard" | "large" | "x-large" })}
            className="space-y-1.5"
          >
            {(
              [
                ["standard", "Standard"],
                ["large", "Large"],
                ["x-large", "Extra large"],
              ] as const
            ).map(([value, label]) => (
              <Label key={value} htmlFor={`size-${value}`} className="flex items-center gap-3 font-normal">
                <RadioGroupItem id={`size-${value}`} value={value} />
                {label}
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
        <Label htmlFor="hints-default" className="flex items-center gap-3 font-normal">
          <Switch id="hints-default" checked={prefs?.hints_enabled ?? true} onCheckedChange={(v) => save({ hints_enabled: v })} />
          Show the hints button during conversations
        </Label>
      </div>
      <p className="mt-5 text-xs text-muted-foreground">
        Keyboard: <kbd className="rounded border bg-muted px-1 font-mono">Space</kbd> talks,{" "}
        <kbd className="rounded border bg-muted px-1 font-mono">Esc</kbd> cancels recording or stops a reply. Conversation
        states are announced to screen readers, and every spoken reply also appears as text.
      </p>
    </SectionCard>
  );
}
