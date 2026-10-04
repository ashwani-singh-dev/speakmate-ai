"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { API_BASE_URL, CLIENT_HEADER, api, toApiError, unreachableError, unwrap } from "@/lib/api/client";
import type {
  CreateSessionRequest,
  PreferencesUpdate,
  ProviderKind,
  SessionDetail,
  TranscribeResult,
} from "@/lib/api/types";

export const queryKeys = {
  health: ["health"] as const,
  providers: ["providers"] as const,
  scenarios: (filters: ScenarioFilters) => ["scenarios", filters] as const,
  scenario: (id: string) => ["scenario", id] as const,
  options: ["conversation-options"] as const,
  history: (filters: HistoryFilters) => ["history", filters] as const,
  historyAll: ["history"] as const,
  session: (id: string) => ["session", id] as const,
  feedback: (id: string) => ["feedback", id] as const,
  progress: ["progress"] as const,
  preferences: ["preferences"] as const,
  privacy: ["privacy"] as const,
  diagnostics: ["diagnostics"] as const,
  catalog: ["catalog"] as const,
  llmModels: ["llm-models"] as const,
  voices: ["tts-voices"] as const,
  credentials: ["credentials"] as const,
};

export interface ScenarioFilters {
  q?: string;
  category?: "everyday" | "workplace" | "interviews" | "freelancing" | "english" | "difficult";
  difficulty?: "beginner" | "intermediate" | "advanced";
}

export interface HistoryFilters {
  q?: string;
  category?: string;
  status?: "active" | "paused" | "completed" | "interrupted" | "failed";
  date_from?: string;
  limit?: number;
  offset?: number;
}

// --- queries ------------------------------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => unwrap(api.GET("/api/v1/health")),
    refetchInterval: 30_000,
    retry: false,
  });
}

export function useProviders(options: { refetchInterval?: number | false } = {}) {
  return useQuery({
    queryKey: queryKeys.providers,
    queryFn: () => unwrap(api.GET("/api/v1/providers")),
    refetchInterval: options.refetchInterval,
    retry: false,
  });
}

export function useScenarios(filters: ScenarioFilters = {}) {
  return useQuery({
    queryKey: queryKeys.scenarios(filters),
    queryFn: () => unwrap(api.GET("/api/v1/scenarios", { params: { query: filters } })),
    placeholderData: keepPreviousData,
  });
}

export function useScenario(id: string) {
  return useQuery({
    queryKey: queryKeys.scenario(id),
    queryFn: () => unwrap(api.GET("/api/v1/scenarios/{scenario_id}", { params: { path: { scenario_id: id } } })),
  });
}

export function useConversationOptions() {
  return useQuery({
    queryKey: queryKeys.options,
    queryFn: () => unwrap(api.GET("/api/v1/conversation-options")),
    staleTime: Infinity,
  });
}

export function useHistory(filters: HistoryFilters = {}) {
  return useQuery({
    queryKey: queryKeys.history(filters),
    queryFn: () => unwrap(api.GET("/api/v1/history", { params: { query: filters } })),
    placeholderData: keepPreviousData,
  });
}

export function useSession(id: string) {
  return useQuery({
    queryKey: queryKeys.session(id),
    queryFn: () => unwrap(api.GET("/api/v1/sessions/{session_id}", { params: { path: { session_id: id } } })),
  });
}

export function useFeedback(id: string) {
  return useQuery({
    queryKey: queryKeys.feedback(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/sessions/{session_id}/feedback", { params: { path: { session_id: id } } })),
    // Poll while AI coaching is still being prepared.
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data) return 2000;
      return data.status === "generating" || data.status === "pending" || data.ai_status === "pending"
        ? 1500
        : false;
    },
  });
}

export function useProgress() {
  return useQuery({ queryKey: queryKeys.progress, queryFn: () => unwrap(api.GET("/api/v1/progress")) });
}

export function usePreferences() {
  return useQuery({
    queryKey: queryKeys.preferences,
    queryFn: () => unwrap(api.GET("/api/v1/settings/preferences")),
    staleTime: 60_000,
  });
}

export function usePrivacy() {
  return useQuery({ queryKey: queryKeys.privacy, queryFn: () => unwrap(api.GET("/api/v1/settings/privacy")) });
}

export function useDiagnostics() {
  return useQuery({
    queryKey: queryKeys.diagnostics,
    queryFn: () => unwrap(api.GET("/api/v1/diagnostics")),
    retry: false,
  });
}

export function useCatalog() {
  return useQuery({ queryKey: queryKeys.catalog, queryFn: () => unwrap(api.GET("/api/v1/providers/catalog")) });
}

export function useLlmModels(enabled = true) {
  return useQuery({
    queryKey: queryKeys.llmModels,
    queryFn: () => unwrap(api.GET("/api/v1/providers/llm/models")),
    enabled,
  });
}

export function useVoices() {
  return useQuery({ queryKey: queryKeys.voices, queryFn: () => unwrap(api.GET("/api/v1/providers/tts/voices")) });
}

export function useCredentials() {
  return useQuery({
    queryKey: queryKeys.credentials,
    queryFn: () => unwrap(api.GET("/api/v1/settings/credentials")),
  });
}

// --- mutations ----------------------------------------------------------------------------

export function useCreateSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateSessionRequest) => unwrap(api.POST("/api/v1/sessions", { body })),
    onSuccess: (session: SessionDetail) => {
      client.setQueryData(queryKeys.session(session.id), session);
      void client.invalidateQueries({ queryKey: queryKeys.historyAll });
    },
  });
}

export function useEndSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.POST("/api/v1/sessions/{session_id}/end", { params: { path: { session_id: id } }, body: null })),
    onSuccess: (_data, id) => {
      void client.invalidateQueries({ queryKey: queryKeys.session(id) });
      void client.invalidateQueries({ queryKey: queryKeys.historyAll });
    },
  });
}

export function useDeleteSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.DELETE("/api/v1/sessions/{session_id}", { params: { path: { session_id: id } } })),
    onSuccess: (_data, id) => {
      client.removeQueries({ queryKey: queryKeys.session(id) });
      client.removeQueries({ queryKey: queryKeys.feedback(id) });
      void client.invalidateQueries({ queryKey: queryKeys.historyAll });
      void client.invalidateQueries({ queryKey: queryKeys.progress });
    },
  });
}

export function useDeleteAllSessions() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/sessions", { params: { query: { confirm: "delete-all" } } })),
    onSuccess: () => {
      void client.invalidateQueries();
    },
  });
}

export function useRateFeedback(sessionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, rating }: { itemId: string; rating: "useful" | "not_useful" | null }) =>
      unwrap(
        api.PUT("/api/v1/sessions/{session_id}/feedback/items/{item_id}/rating", {
          params: { path: { session_id: sessionId, item_id: itemId } },
          body: { rating },
        }),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.feedback(sessionId) }),
  });
}

export function useRegenerateFeedback(sessionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/feedback/regenerate", {
          params: { path: { session_id: sessionId } },
        }),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.feedback(sessionId) }),
  });
}

export function useUpdatePreferences() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PreferencesUpdate) => unwrap(api.PATCH("/api/v1/settings/preferences", { body })),
    onSuccess: (prefs) => client.setQueryData(queryKeys.preferences, prefs),
  });
}

export function useSelectProvider() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      kind: ProviderKind;
      provider: string;
      model?: string | null;
      voice?: string | null;
      confirm_data_transmission?: boolean;
    }) =>
      unwrap(
        api.PUT("/api/v1/providers/{kind}", {
          params: { path: { kind: input.kind } },
          body: {
            provider: input.provider,
            model: input.model ?? null,
            voice: input.voice ?? null,
            confirm_data_transmission: input.confirm_data_transmission ?? false,
          },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.providers });
      void client.invalidateQueries({ queryKey: queryKeys.voices });
      void client.invalidateQueries({ queryKey: queryKeys.llmModels });
      void client.invalidateQueries({ queryKey: queryKeys.privacy });
    },
  });
}

export function useRevokeConsent() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { kind: ProviderKind; provider: string }) =>
      unwrap(
        api.DELETE("/api/v1/providers/{kind}/consent/{provider}", {
          params: { path: { kind: input.kind, provider: input.provider } },
        }),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: queryKeys.providers }),
  });
}

export function useSelfTest() {
  return useMutation({
    mutationFn: (kind: ProviderKind) =>
      unwrap(api.POST("/api/v1/diagnostics/self-test/{kind}", { params: { path: { kind } } })),
  });
}

export function useSetCredential() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ name, value }: { name: "ANTHROPIC_API_KEY" | "OPENAI_API_KEY"; value: string }) =>
      unwrap(api.PUT("/api/v1/settings/credentials/{name}", { params: { path: { name } }, body: { value } })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.credentials });
      void client.invalidateQueries({ queryKey: queryKeys.providers });
    },
  });
}

export function useDeleteCredential() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: "ANTHROPIC_API_KEY" | "OPENAI_API_KEY") =>
      unwrap(api.DELETE("/api/v1/settings/credentials/{name}", { params: { path: { name } } })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.credentials });
      void client.invalidateQueries({ queryKey: queryKeys.providers });
    },
  });
}

/** Microphone test: send a short WAV recording for transcription (not stored). */
export async function transcribeTest(wav: Blob): Promise<TranscribeResult> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/diagnostics/transcribe`, {
      method: "POST",
      headers: { ...CLIENT_HEADER, "Content-Type": "audio/wav" },
      body: wav,
    });
  } catch {
    throw unreachableError();
  }
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw toApiError(response.status, body);
  return body as TranscribeResult;
}

export function exportUrl(ids?: string[]): string {
  const url = new URL(`${API_BASE_URL}/api/v1/sessions/export`);
  for (const id of ids ?? []) url.searchParams.append("ids", id);
  return url.toString();
}
