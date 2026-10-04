// Friendly aliases for generated API types. The source of truth is @speakmate/contracts.
import type { components } from "@speakmate/contracts";

type S = components["schemas"];

export type ScenarioSummary = S["ScenarioSummary"];
export type ScenarioDetail = S["ScenarioDetail"];
export type ScenarioCatalog = S["ScenarioCatalog"];
export type CategoryInfo = S["CategoryInfo"];
export type ConversationOptions = S["ConversationOptions"];
export type OptionInfo = S["OptionInfo"];

export type SessionSettings = S["SessionSettings"];
export type SessionDetail = S["SessionDetail"];
export type SessionListItem = S["SessionListItem"];
export type SessionPage = S["SessionPage"];
export type Turn = S["TurnOut"];
export type CreateSessionRequest = S["CreateSessionRequest"];

export type FeedbackReport = S["FeedbackReportOut"];
export type FeedbackItem = S["FeedbackItemOut"];
export type Evidence = S["EvidenceOut"];
export type Metrics = S["MetricsOut"];
export type ProgressSummary = S["ProgressSummary"];
export type ProgressPoint = S["ProgressPoint"];

export type ProvidersOut = S["ProvidersOut"];
export type ProviderComponent = S["ComponentOut"];
export type ProviderStatus = S["ProviderStatus"];
export type ProviderOption = S["ProviderOption"];
export type ProviderHealth = S["ProviderHealth"];
export type PrivacySummary = S["PrivacySummary"];
export type CatalogModel = S["CatalogModel"];
export type LlmModels = S["LlmModelsOut"];
export type VoiceInfo = S["VoiceInfo"];

export type Preferences = S["Preferences"];
export type PreferencesUpdate = S["PreferencesUpdate"];
export type PrivacyInfo = S["PrivacyInfo"];
export type CredentialStatus = S["CredentialStatus"];

export type Diagnostics = S["DiagnosticsOut"];
export type SelfTestResult = S["SelfTestResult"];
export type TranscribeResult = S["TranscribeResult"];

export type ServerEvent = S["ServerEvent"];
export type ClientEvent = S["ClientEvent"];
export type ConversationStateName = S["StateChanged"]["state"];
export type ErrorEvent = S["ErrorEvent"];
export type TurnMetrics = S["TurnMetrics"];
export type SessionSnapshot = S["SessionSnapshot"];

export type ProviderKind = "stt" | "llm" | "tts";
