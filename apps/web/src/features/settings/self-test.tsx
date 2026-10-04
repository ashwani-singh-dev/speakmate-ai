"use client";

import { CheckCircle2, CircleX, FlaskConical, Loader2 } from "lucide-react";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { decodePcm16 } from "@/features/conversation/audio/audio-player";
import { describeError } from "@/lib/api/client";
import { useSelfTest } from "@/lib/api/hooks";
import type { ProviderKind, SelfTestResult } from "@/lib/api/types";
import { formatMs } from "@/lib/utils";

const LABEL: Record<ProviderKind, string> = {
  stt: "Test speech recognition",
  llm: "Test language model",
  tts: "Test voice",
};

/** Runs a real end-to-end check of one provider (no mocks) and shows measured latency. */
export function SelfTestButton({ kind }: { kind: ProviderKind }) {
  const test = useSelfTest();
  const contextRef = useRef<AudioContext | null>(null);

  useEffect(() => () => void contextRef.current?.close(), []);

  const run = () =>
    test.mutate(kind, {
      onSuccess: (result) => {
        if (kind === "tts" && result.ok && result.audio_base64 && result.sample_rate) {
          void playSample(result, contextRef);
        }
      },
    });

  return (
    <div className="space-y-2">
      <Button size="sm" variant="outline" onClick={run} disabled={test.isPending}>
        {test.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <FlaskConical aria-hidden />}
        {test.isPending ? "Testing…" : LABEL[kind]}
      </Button>
      {test.data && <SelfTestOutcome result={test.data} />}
      {test.error && (
        <p role="alert" className="text-xs text-danger">
          {describeError(test.error).message}
        </p>
      )}
    </div>
  );
}

function SelfTestOutcome({ result }: { result: SelfTestResult }) {
  const Icon = result.ok ? CheckCircle2 : CircleX;
  const recovery = typeof result.detail?.recovery === "string" ? result.detail.recovery : null;
  return (
    <div role="status" className="flex items-start gap-2 rounded-lg bg-muted/60 px-3 py-2 text-xs">
      <Icon className={result.ok ? "mt-0.5 size-4 text-success" : "mt-0.5 size-4 text-danger"} aria-hidden />
      <div className="space-y-0.5">
        <p className="font-medium text-foreground">{result.ok ? "Passed" : "Failed"} — {result.message}</p>
        {result.latency_ms != null && (
          <p className="text-muted-foreground">
            Took {formatMs(result.latency_ms)}
            {result.cold_start ? " (included loading the model into memory — later requests are faster)" : ""}
          </p>
        )}
        {recovery && <p className="text-muted-foreground">{recovery}</p>}
      </div>
    </div>
  );
}

async function playSample(result: SelfTestResult, ref: { current: AudioContext | null }) {
  const context = ref.current ?? new AudioContext();
  ref.current = context;
  if (context.state === "suspended") await context.resume();
  const samples = decodePcm16(result.audio_base64 ?? "");
  const buffer = context.createBuffer(1, samples.length, result.sample_rate ?? 22050);
  buffer.copyToChannel(samples, 0);
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(context.destination);
  source.start();
}
