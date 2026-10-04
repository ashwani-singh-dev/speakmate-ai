"use client";

import { Loader2, Mic, Square } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { SectionCard } from "@/components/common/states";
import { HealthBadge } from "@/components/common/status";
import { Button } from "@/components/ui/button";
import { LevelStore } from "@/features/conversation/audio/level-store";
import { BrowserMicCapture, MicError } from "@/features/conversation/audio/mic-capture";
import { encodeWav } from "@/features/conversation/audio/wav";
import { LevelMeter } from "@/features/conversation/components/level-meter";
import { useMicrophoneReadiness } from "@/features/settings/setup-status";
import { describeError } from "@/lib/api/client";
import { transcribeTest } from "@/lib/api/hooks";
import type { TranscribeResult } from "@/lib/api/types";
import { formatMs } from "@/lib/utils";

const MAX_SECONDS = 8;

type Phase = "idle" | "recording" | "transcribing";

/**
 * Microphone test: records up to 8 seconds, shows the real input level, then sends the
 * recording to the configured speech recogniser. Nothing is saved.
 */
export function MicrophoneSection() {
  const readiness = useMicrophoneReadiness();
  const levels = useMemo(() => new LevelStore(48), []);
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<TranscribeResult | null>(null);
  const [error, setError] = useState<{ message: string; recovery?: string } | null>(null);
  const [device, setDevice] = useState<string | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const micRef = useRef<BrowserMicCapture | null>(null);
  const framesRef = useRef<ArrayBuffer[]>([]);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      micRef.current?.close();
      void contextRef.current?.close();
    },
    [],
  );

  const stop = async () => {
    if (timerRef.current) clearTimeout(timerRef.current);
    const mic = micRef.current;
    if (!mic) return;
    await mic.stop();
    mic.close(); // release the microphone immediately
    micRef.current = null;
    setPhase("transcribing");
    try {
      setResult(await transcribeTest(encodeWav(framesRef.current)));
    } catch (e) {
      const d = describeError(e);
      setError({ message: d.message, recovery: d.recovery });
    } finally {
      framesRef.current = [];
      setPhase("idle");
    }
  };

  const start = async () => {
    setError(null);
    setResult(null);
    framesRef.current = [];
    levels.clear();
    try {
      const context = contextRef.current ?? new AudioContext();
      contextRef.current = context;
      if (context.state === "suspended") await context.resume();
      const mic = new BrowserMicCapture(context, (rms) => levels.push("mic", rms));
      const caps = await mic.open();
      setDevice(caps.deviceLabel);
      micRef.current = mic;
      mic.capture((frame) => framesRef.current.push(frame));
      setPhase("recording");
      timerRef.current = setTimeout(() => void stop(), MAX_SECONDS * 1000);
    } catch (e) {
      const err = e instanceof MicError ? e : null;
      setError({ message: err?.message ?? "The microphone could not start.", recovery: err?.recovery });
    }
  };

  return (
    <SectionCard
      id="microphone"
      title="Microphone and audio"
      description="Check that SpeakMate can hear you clearly. The test recording is transcribed once and never stored."
      actions={<HealthBadge status={readiness.health} />}
    >
      <div className="space-y-4">
        <p className="text-sm text-muted-foreground">{readiness.message}</p>
        <div className="flex flex-wrap items-center gap-3">
          {phase === "recording" ? (
            <Button onClick={() => void stop()}>
              <Square aria-hidden /> Stop and transcribe
            </Button>
          ) : (
            <Button onClick={() => void start()} disabled={phase === "transcribing"}>
              {phase === "transcribing" ? <Loader2 className="animate-spin" aria-hidden /> : <Mic aria-hidden />}
              {phase === "transcribing" ? "Transcribing…" : "Test microphone"}
            </Button>
          )}
          {phase === "recording" && <span className="text-sm text-muted-foreground">Say a sentence — up to {MAX_SECONDS} seconds.</span>}
        </div>
        <div className="max-w-md [--meter-color:var(--user)]">
          <LevelMeter
            source={phase === "recording" ? "mic" : "none"}
            levels={levels}
            outputLevel={() => 0}
            label={phase === "recording" ? "Live microphone level" : "Microphone level (not recording)"}
            className="h-12"
          />
        </div>
        {device && <p className="text-xs text-muted-foreground">Input device: {device}</p>}
        {error && (
          <div role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm">
            <p className="font-medium">{error.message}</p>
            {error.recovery && <p className="text-muted-foreground">{error.recovery}</p>}
          </div>
        )}
        {result && (
          <div role="status" className="rounded-xl bg-muted/70 px-4 py-3 text-sm">
            {result.speech_detected && result.text ? (
              <>
                <p className="font-medium">“{result.text}”</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {(result.audio_ms / 1000).toFixed(1)} s of audio transcribed in {formatMs(result.processing_ms)}.
                </p>
              </>
            ) : (
              <p>
                No speech was detected. Check the input device in your system settings, move closer to the microphone and
                try again.
              </p>
            )}
          </div>
        )}
      </div>
    </SectionCard>
  );
}
