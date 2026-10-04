"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { describeError } from "@/lib/api/client";
import { useCreateSession, usePreferences } from "@/lib/api/hooks";
import type { Preferences, ScenarioSummary, SessionSettings } from "@/lib/api/types";

export function defaultSettings(prefs: Preferences | undefined, scenario?: Pick<ScenarioSummary, "default_style">): SessionSettings {
  return {
    style: (scenario?.default_style as SessionSettings["style"]) ?? prefs?.default_style ?? "friendly",
    difficulty: prefs?.default_difficulty ?? "standard",
    duration_minutes: prefs?.default_duration_minutes ?? null,
    language: "en",
    voice_enabled: prefs?.voice_enabled ?? true,
    voice: null,
    speech_speed: prefs?.speech_speed ?? 1,
    feedback_intensity: prefs?.default_feedback_intensity ?? "standard",
    hints_enabled: prefs?.hints_enabled ?? true,
    focus_objectives: [],
  };
}

/** Create a session and open the studio. Shared by quick-start buttons and the setup form. */
export function useStartSession() {
  const router = useRouter();
  const create = useCreateSession();
  const { data: prefs } = usePreferences();
  const [pendingId, setPendingId] = useState<string | null>(null);

  const start = async (scenario: Pick<ScenarioSummary, "id" | "default_style">, settings?: SessionSettings) => {
    setPendingId(scenario.id);
    try {
      const session = await create.mutateAsync({
        scenario_id: scenario.id,
        settings: settings ?? defaultSettings(prefs, scenario),
      });
      router.push(`/practice/${session.id}`);
    } catch (error) {
      const { title, message, recovery } = describeError(error);
      toast.error(title, { description: [message, recovery].filter(Boolean).join(" ") });
      setPendingId(null);
    }
  };

  return { start, pendingId };
}
