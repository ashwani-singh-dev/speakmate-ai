"""Bounded conversation context for the language model.

Memory layers are kept separate:
1. current turn  — the latest user message;
2. session history — the most recent turns of *this* session only, bounded by a
   turn count and a character budget, with an optional summary of older turns;
3. user preferences — only the display name, when the user has set one;
4. aggregated progress — never sent to the model.

Past sessions are never sent to the model.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.providers.base import ChatMessage


@dataclass(frozen=True, slots=True)
class HistoryTurn:
    role: str
    text: str
    status: str = "completed"


def build_messages(
    system_prompt: str,
    history: list[HistoryTurn],
    *,
    max_turns: int,
    max_chars: int = 6000,
    summary: str | None = None,
) -> list[ChatMessage]:
    window: list[HistoryTurn] = []
    used = 0
    for turn in reversed(history):
        if len(window) >= max_turns:
            break
        cost = len(turn.text)
        if window and used + cost > max_chars:
            break
        window.append(turn)
        used += cost
    window.reverse()

    # Chat templates expect the first non-system message to come from the user.
    while window and window[0].role == "assistant" and len(window) > 1 and len(window) < len(history):
        window.pop(0)

    system = system_prompt
    omitted = len(history) - len(window)
    if summary and omitted > 0:
        system += f"\n\nEarlier in this conversation (summary): {summary}"
    elif omitted > 0:
        system += "\n\n(Earlier parts of this conversation are omitted for brevity.)"

    messages = [ChatMessage(role="system", content=system)]
    for turn in window:
        content = turn.text
        if turn.role == "assistant" and turn.status == "interrupted":
            content += " [you were interrupted here]"
        messages.append(ChatMessage(role="user" if turn.role == "user" else "assistant", content=content))
    return messages
