"use client";

import { KeyRound, Loader2, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { SectionCard } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { describeError } from "@/lib/api/client";
import { useCredentials, useDeleteCredential, useProviders, useSetCredential } from "@/lib/api/hooks";
import type { CredentialStatus } from "@/lib/api/types";

/** API keys are written to the macOS Keychain by the API and are never shown again. */
export function CredentialsSection() {
  const { data } = useCredentials();
  const { data: providers } = useProviders();
  const hybrid = providers?.ai_mode === "hybrid";
  return (
    <SectionCard
      id="credentials"
      title="Cloud credentials"
      description="Optional. Only needed if you enable cloud providers. Keys are stored in the macOS Keychain and never displayed after saving."
    >
      {!hybrid && (
        <p className="mb-4 rounded-xl bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
          Cloud providers are disabled (<code className="font-mono">AI_MODE=local</code>), so keys stored here are not used.
        </p>
      )}
      <ul className="space-y-3">
        {data?.map((credential) => (
          <CredentialRow key={credential.name} credential={credential} />
        ))}
      </ul>
    </SectionCard>
  );
}

function CredentialRow({ credential }: { credential: CredentialStatus }) {
  const [value, setValue] = useState("");
  const save = useSetCredential();
  const remove = useDeleteCredential();
  const name = credential.name as "ANTHROPIC_API_KEY" | "OPENAI_API_KEY";
  const id = `cred-${credential.name}`;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      { name, value },
      {
        onSuccess: () => {
          setValue("");
          toast.success("Key saved to the Keychain");
        },
        onError: (e) => toast.error(describeError(e).message),
      },
    );
  };

  return (
    <li className="rounded-xl border bg-surface-raised p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-medium">
          <KeyRound className="size-4 text-muted-foreground" aria-hidden />
          <code className="font-mono">{credential.name}</code>
          {credential.configured ? (
            <Badge className="bg-success-soft text-success hover:bg-success-soft">
              Configured ({credential.source === "environment" ? "environment" : "Keychain"})
            </Badge>
          ) : (
            <Badge variant="outline">Not set</Badge>
          )}
        </p>
        {credential.configured && credential.editable && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() =>
              remove.mutate(name, {
                onSuccess: () => toast.success("Key removed"),
                onError: (e) => toast.error(describeError(e).message),
              })
            }
          >
            <Trash2 aria-hidden /> Remove
          </Button>
        )}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">Used by: {credential.used_by.join(", ")}</p>
      {credential.editable ? (
        <form onSubmit={submit} className="mt-3 flex flex-col gap-2 sm:flex-row">
          <Label htmlFor={id} className="sr-only">
            {credential.configured ? "Replace" : "Set"} {credential.name}
          </Label>
          <Input
            id={id}
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={credential.configured ? "Paste a new key to replace it" : "Paste key"}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className="font-mono"
          />
          <Button type="submit" disabled={value.trim().length < 16 || save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />} {credential.configured ? "Replace" : "Save"}
          </Button>
        </form>
      ) : (
        credential.source === "environment" && (
          <p className="mt-2 text-xs text-muted-foreground">Set by an environment variable; change it in your .env file.</p>
        )
      )}
    </li>
  );
}
