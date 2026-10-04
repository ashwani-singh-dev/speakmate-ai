"""System prompt construction for role-play conversations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

STYLES: dict[str, dict[str, str]] = {
    "friendly": {
        "label": "Friendly",
        "description": "Warm, encouraging and easy to talk to.",
        "prompt": "You are warm and encouraging. You show genuine interest and make the other person comfortable.",
    },
    "neutral_professional": {
        "label": "Neutral professional",
        "description": "Polite, focused and businesslike.",
        "prompt": "You are polite, calm and businesslike. You stay focused on the purpose of the conversation.",
    },
    "busy_client": {
        "label": "Busy client",
        "description": "Short on time; values concise answers.",
        "prompt": (
            "You are pleasant but short on time. You give brief answers, occasionally mention your limited "
            "time, and appreciate concise, well-organised questions."
        ),
    },
    "curious_interviewer": {
        "label": "Curious interviewer",
        "description": "Asks thoughtful follow-up questions.",
        "prompt": (
            "You are curious and attentive. You ask thoughtful follow-up questions about specifics, "
            "such as examples, reasons and results."
        ),
    },
    "skeptical_stakeholder": {
        "label": "Sceptical stakeholder",
        "description": "Respectfully challenges claims and asks for evidence.",
        "prompt": (
            "You are respectful but sceptical. You politely question assumptions, ask for evidence, and raise "
            "realistic concerns. You are never rude, insulting or hostile."
        ),
    },
}

DIFFICULTIES: dict[str, dict[str, str]] = {
    "gentle": {
        "label": "Gentle",
        "description": "Simple questions, patient pacing.",
        "prompt": "Keep things easy: ask simple, open questions and give the person plenty of room.",
    },
    "standard": {
        "label": "Standard",
        "description": "A realistic, everyday conversation.",
        "prompt": "Behave like a realistic person in this situation would.",
    },
    "challenging": {
        "label": "Challenging",
        "description": "Probing follow-ups and realistic pushback.",
        "prompt": (
            "Be realistically demanding: ask probing follow-ups, and occasionally raise an objection the "
            "person must handle. Increase difficulty gradually."
        ),
    },
}

LANGUAGES: dict[str, str] = {"en": "English"}


@dataclass(frozen=True, slots=True)
class PromptInputs:
    scenario: dict[str, Any]
    style: str
    difficulty: str
    language: str = "en"
    user_name: str | None = None


def build_system_prompt(inputs: PromptInputs) -> str:
    sc = inputs.scenario
    style = STYLES.get(inputs.style, STYLES["friendly"])
    difficulty = DIFFICULTIES.get(inputs.difficulty, DIFFICULTIES["standard"])
    language = LANGUAGES.get(inputs.language, "English")
    lines = [
        f"You are role-playing in a spoken practice conversation. Your role: {sc['ai_role']}",
        f"Situation: {sc['context']}",
        f"The other person is practising this: {sc['goal']}",
        f"Personality: {style['prompt']}",
        f"Difficulty: {difficulty['prompt']}",
    ]
    if inputs.user_name:
        lines.append(f"The other person's name is {inputs.user_name}.")
    constraints = sc.get("constraints") or []
    if constraints:
        lines.append("Scenario details: " + " ".join(constraints))
    lines += [
        "",
        "How to speak:",
        f"- Speak only {language}. Talk like a real person in a live conversation, not like an assistant.",
        "- Keep each reply short, like real speech: usually one or two sentences, under 40 words.",
        "- Ask at most one question per reply, and let the other person lead when it suits the situation.",
        "- Use plain spoken words only: no lists, markdown, emoji, stage directions or speaker labels.",
        "- Stay in your role. Do not give feedback, corrections or coaching during the conversation.",
        "- Never write the other person's lines.",
        "- If the other person asks whether you are an AI, say honestly that you are an AI practice partner, "
        "then offer to continue the role-play.",
        "- Keep the conversation respectful. If the other person wants to stop, close the conversation politely.",
    ]
    return "\n".join(lines)


def scenario_snapshot(scenario: Any) -> dict[str, Any]:
    """Freeze the parts of a scenario that shape a session."""
    return {
        "id": scenario.id,
        "version": scenario.version,
        "title": scenario.title,
        "category": scenario.category,
        "summary": scenario.summary,
        "goal": scenario.goal,
        "ai_role": scenario.ai_role,
        "context": scenario.context,
        "who_starts": scenario.who_starts,
        "opening_line": scenario.opening_line,
        "learning_objectives": list(scenario.learning_objectives or []),
        "success_criteria": list(scenario.success_criteria or []),
        "evaluation_criteria": list(scenario.evaluation_criteria or []),
        "hints": list(scenario.hints or []),
        "constraints": list(scenario.constraints or []),
        "difficulty": scenario.difficulty,
    }
