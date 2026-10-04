"use client";

import { Download, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ErrorState, LoadingRows, SectionCard } from "@/components/common/states";
import { LocalityBadge } from "@/components/common/status";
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
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { describeError } from "@/lib/api/client";
import { exportUrl, useDeleteAllSessions, usePrivacy, useUpdatePreferences } from "@/lib/api/hooks";

const KIND_LABEL: Record<string, string> = { stt: "Speech recognition", llm: "Language model", tts: "Voice" };
const RECEIVES: Record<string, string> = {
  stt: "Your recorded audio, per turn",
  llm: "Transcripts and the scenario prompt",
  tts: "Your partner's reply text",
};

export function PrivacySection() {
  const { data, error, isLoading, refetch } = usePrivacy();
  const update = useUpdatePreferences();
  const removeAll = useDeleteAllSessions();

  return (
    <SectionCard
      id="privacy"
      title="Privacy and data"
      description="Exactly what runs where, what is stored, and how to remove it."
    >
      {error && <ErrorState error={error} onRetry={() => void refetch()} />}
      {isLoading && <LoadingRows rows={2} />}
      {data && (
        <div className="space-y-6">
          <div className="overflow-x-auto rounded-xl border">
            <table className="w-full min-w-[520px] text-sm">
              <caption className="sr-only">Where each part of a conversation is processed</caption>
              <thead>
                <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
                  <th scope="col" className="px-4 py-2.5 font-medium">Component</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Provider</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Runs</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Receives</th>
                </tr>
              </thead>
              <tbody>
                {data.summary.flows.map((flow) => (
                  <tr key={flow.kind} className="border-b last:border-0">
                    <th scope="row" className="px-4 py-3 text-left font-medium">{KIND_LABEL[flow.kind]}</th>
                    <td className="px-4 py-3">{flow.provider}</td>
                    <td className="px-4 py-3"><LocalityBadge locality={flow.locality} /></td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {flow.provider === "none" ? "Nothing (voice off)" : RECEIVES[flow.kind]}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <Fact term="Audio recordings" detail="Never stored. Audio is kept in memory only until it has been transcribed." />
            <Fact
              term="Transcripts and feedback"
              detail={`Stored on this Mac in a local database (${data.stored.sessions} sessions, ${data.stored.turns} turns).`}
            />
            <Fact
              term="Logs"
              detail={data.logs_include_content ? "Developer logging of conversation content is ON (LOG_SENSITIVE_CONTENT)." : "Logs never contain your transcripts or audio."}
            />
            <Fact
              term="Network exposure"
              detail={data.api_bound_to_loopback ? "The SpeakMate API only accepts connections from this Mac." : "The API is bound to a network address. Check your configuration."}
            />
            <Fact
              term="Cloud providers"
              detail={data.cloud_providers_enabled ? "Allowed (AI_MODE=hybrid), but only used after you consent to each one." : "Disabled (AI_MODE=local). Nothing is sent to cloud services."}
            />
            <Fact term="Telemetry" detail="None. SpeakMate sends no analytics or usage data anywhere." />
          </dl>
          {data.stored.database_path && (
            <p className="text-xs break-all text-muted-foreground">
              Database location: <code className="font-mono">{data.stored.database_path}</code>
            </p>
          )}

          <div className="flex flex-col gap-4 border-t pt-5 sm:flex-row sm:items-end sm:justify-between">
            <div className="max-w-xs space-y-1.5">
              <Label htmlFor="retention">Automatically delete sessions older than</Label>
              <Select
                value={String(data.retention_days ?? 0)}
                onValueChange={(value) =>
                  update.mutate(
                    { retention_days: Number(value) as 0 | 7 | 30 | 90 | 365 },
                    {
                      onSuccess: () => {
                        toast.success("Retention updated");
                        void refetch();
                      },
                      onError: (e) => toast.error(describeError(e).message),
                    },
                  )
                }
              >
                <SelectTrigger id="retention" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="0">Keep until I delete them</SelectItem>
                  <SelectItem value="7">7 days</SelectItem>
                  <SelectItem value="30">30 days</SelectItem>
                  <SelectItem value="90">90 days</SelectItem>
                  <SelectItem value="365">1 year</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">Applied when the API starts and every six hours.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" asChild>
                <a href={exportUrl()} download="speakmate-export.json">
                  <Download aria-hidden /> Export my data
                </a>
              </Button>
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="destructive">
                    <Trash2 aria-hidden /> Delete all history
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Delete all history?</AlertDialogTitle>
                    <AlertDialogDescription>
                      All {data.stored.sessions} sessions — transcripts, metrics and feedback — will be permanently
                      deleted from this Mac. Settings and scenarios are kept.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction
                      variant="destructive"
                      onClick={() =>
                        removeAll.mutate(undefined, {
                          onSuccess: (r) => toast.success(`Deleted ${r.deleted} sessions`),
                          onError: (e) => toast.error(describeError(e).message),
                        })
                      }
                    >
                      Delete everything
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            </div>
          </div>
        </div>
      )}
    </SectionCard>
  );
}

function Fact({ term, detail }: { term: string; detail: string }) {
  return (
    <div className="rounded-xl bg-muted/50 px-4 py-3">
      <dt className="font-medium">{term}</dt>
      <dd className="mt-0.5 text-muted-foreground">{detail}</dd>
    </div>
  );
}
