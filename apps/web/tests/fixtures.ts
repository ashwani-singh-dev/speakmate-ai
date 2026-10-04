import type { FeedbackReport, ProvidersOut, SessionDetail, Turn } from "@/lib/api/types";

export const SESSION_ID = "11111111-2222-3333-4444-555555555555";

export function turn(partial: Partial<Turn> & Pick<Turn, "id" | "sequence" | "role" | "text">): Turn {
  return {
    status: "completed",
    source: partial.role === "user" ? "voice" : "voice",
    word_count: partial.text.split(/\s+/).length,
    audio_duration_ms: null,
    speech_duration_ms: null,
    latency: null,
    created_at: "2026-10-04T10:00:00Z",
    ...partial,
  };
}

export const SESSION: SessionDetail = {
  id: SESSION_ID,
  title: "Start a casual conversation",
  status: "completed",
  scenario: {
    id: "casual-coffee-chat",
    title: "Start a casual conversation",
    category: "everyday",
    goal: "Start a conversation and keep it going.",
    ai_role: "Sam, a friendly regular at a neighbourhood coffee shop.",
    who_starts: "user",
    learning_objectives: ["Ask open-ended follow-up questions"],
    hints: ["Comment on something you can both see."],
    success_criteria: [],
  },
  settings: {
    style: "friendly",
    difficulty: "standard",
    duration_minutes: null,
    language: "en",
    voice_enabled: true,
    voice: null,
    speech_speed: 1,
    feedback_intensity: "standard",
    hints_enabled: true,
    focus_objectives: [],
  },
  providers: {
    stt: { provider: "whisper_cpp", display_name: "whisper.cpp", model: "ggml-base.en.bin", voice: null, locality: "local" },
    llm: { provider: "ollama", display_name: "Ollama", model: "llama3.2:latest", voice: null, locality: "local" },
    tts: { provider: "piper", display_name: "Piper", model: null, voice: "en_US-ljspeech-medium", locality: "local" },
  },
  privacy_level: "local",
  active_seconds: 95,
  started_at: "2026-10-04T10:00:00Z",
  ended_at: "2026-10-04T10:02:00Z",
  last_activity_at: "2026-10-04T10:02:00Z",
  end_reason: "user_ended",
  user_turns: 2,
  feedback_status: "ready",
  turns: [
    turn({ id: "t1", sequence: 0, role: "user", text: "Hi, is this the line for coffee? I come here most mornings." }),
    turn({ id: "t2", sequence: 1, role: "assistant", text: "It is! What do you usually order?" }),
    turn({ id: "t3", sequence: 2, role: "user", text: "Usually an oat latte. What about you?" }),
  ],
};

export const REPORT: FeedbackReport = {
  session_id: SESSION_ID,
  status: "ready",
  ai_status: "ready",
  ai_model: "llama3.2:latest",
  ai_error: null,
  intensity: "standard",
  summary: "What worked: You opened with a natural question. Focus next: Share a little more about yourself.",
  next_exercise: { title: "Two follow-ups", instructions: "Ask two follow-up questions in your next chat." },
  discarded_items: 2,
  metrics: {
    method_version: "metrics-v1",
    user_turns: 2,
    assistant_turns: 1,
    user_words: 19,
    avg_words_per_turn: 9.5,
    longest_turn_words: 12,
    filler_count: 0,
    filler_per_100_words: 0,
    filler_by_term: {},
    questions_asked: 2,
    long_answers: 0,
    short_answers: 0,
    user_speaking_ms: null,
    words_per_minute: null,
    filler_per_minute: null,
    notes: [],
  },
  items: [
    {
      id: "i1",
      kind: "observed",
      category: "questions",
      title: "2 questions asked",
      observation: "You asked 2 questions across 2 turns.",
      suggestion: null,
      alternative_wording: null,
      evidence_strength: "multiple",
      user_rating: null,
      evidence: [
        { turn_id: "t1", sequence: 0, speaker: "user", excerpt: "Hi, is this the line for coffee?", char_start: 0, char_end: 32 },
      ],
    },
    {
      id: "i2",
      kind: "ai_suggestion",
      category: "strength",
      title: "What worked well",
      observation: "You opened with a natural question.",
      suggestion: "Keep using the shared situation as an opener.",
      alternative_wording: null,
      evidence_strength: "single",
      user_rating: null,
      evidence: [
        { turn_id: "t1", sequence: 0, speaker: "user", excerpt: "is this the line for coffee", char_start: 4, char_end: 31 },
      ],
    },
  ],
  created_at: "2026-10-04T10:02:00Z",
  completed_at: "2026-10-04T10:02:30Z",
};

function component(kind: "stt" | "llm" | "tts", status: "ready" | "unavailable", message: string, recovery?: string) {
  const names = { stt: "whisper.cpp", llm: "Ollama", tts: "Piper" } as const;
  return {
    kind,
    selection: { provider: { stt: "whisper_cpp", llm: "ollama", tts: "piper" }[kind], model: null, voice: null },
    status: {
      kind,
      provider: names[kind],
      display_name: names[kind],
      locality: "local" as const,
      model: kind === "llm" ? "llama3.2:latest" : null,
      voice: null,
      health: { status, message, recovery: recovery ?? null, latency_ms: 3, checked_at: "2026-10-04T10:00:00Z", details: {} },
      capabilities: {
        kind,
        provider: names[kind],
        display_name: names[kind],
        locality: "local" as const,
        model: null,
        voice: null,
        streaming_input: false,
        streaming_output: kind === "llm",
        languages: ["en"],
        input_formats: [],
        output_formats: [],
        sample_rate: null,
        structured_output: false,
        data_sent: [],
        limitations: [],
      },
    },
    options: [],
  };
}

export const PROVIDERS_OLLAMA_DOWN = {
  ai_mode: "local",
  privacy: { level: "local", ai_mode: "local", flows: [], audio_persisted: false, transcripts_persisted: true },
  components: [
    component("stt", "ready", "whisper.cpp is installed with ggml-base.en.bin."),
    component("llm", "unavailable", "Cannot reach Ollama at http://127.0.0.1:11434.", "Start Ollama (open the Ollama app, or run `ollama serve`), then retry."),
    component("tts", "ready", "Piper is installed."),
  ],
} as unknown as ProvidersOut;
