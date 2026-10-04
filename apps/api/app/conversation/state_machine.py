"""Conversation state machine (authoritative; the UI renders what this broadcasts)."""

from __future__ import annotations

from enum import StrEnum


class ConversationState(StrEnum):
    IDLE = "IDLE"
    READY = "READY"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


S = ConversationState

TRANSITIONS: dict[ConversationState, frozenset[ConversationState]] = {
    S.IDLE: frozenset({S.READY, S.ERROR, S.COMPLETED}),
    # READY → THINKING: typed input or the scenario's scripted opening line.
    S.READY: frozenset({S.LISTENING, S.THINKING, S.PAUSED, S.COMPLETED, S.ERROR}),
    S.LISTENING: frozenset({S.TRANSCRIBING, S.READY, S.PAUSED, S.COMPLETED, S.ERROR}),
    # TRANSCRIBING → READY: nothing intelligible was heard.
    S.TRANSCRIBING: frozenset({S.THINKING, S.READY, S.COMPLETED, S.ERROR}),
    # THINKING → READY: text-only reply finished (voice off or no audio produced).
    S.THINKING: frozenset({S.SPEAKING, S.READY, S.INTERRUPTED, S.PAUSED, S.COMPLETED, S.ERROR}),
    S.SPEAKING: frozenset({S.READY, S.INTERRUPTED, S.PAUSED, S.COMPLETED, S.ERROR}),
    S.INTERRUPTED: frozenset({S.READY, S.LISTENING, S.PAUSED, S.COMPLETED, S.ERROR}),
    S.PAUSED: frozenset({S.READY, S.COMPLETED, S.ERROR}),
    # ERROR → TRANSCRIBING/THINKING: retry the failed stage. ERROR → LISTENING: speak again.
    S.ERROR: frozenset({S.READY, S.LISTENING, S.TRANSCRIBING, S.THINKING, S.PAUSED, S.COMPLETED}),
    S.COMPLETED: frozenset(),
}

# States in which the user may start speaking. THINKING/SPEAKING count as barge-in.
CAN_START_LISTENING = frozenset({S.READY, S.ERROR, S.THINKING, S.SPEAKING, S.INTERRUPTED})
BUSY_STATES = frozenset({S.TRANSCRIBING, S.THINKING, S.SPEAKING})


class InvalidTransition(Exception):
    def __init__(self, current: ConversationState, target: ConversationState) -> None:
        super().__init__(f"Invalid transition {current} → {target}")
        self.current = current
        self.target = target


class StateMachine:
    def __init__(self, initial: ConversationState = S.IDLE) -> None:
        self._state = initial

    @property
    def state(self) -> ConversationState:
        return self._state

    def can(self, target: ConversationState) -> bool:
        return target in TRANSITIONS[self._state]

    def transition(self, target: ConversationState) -> ConversationState:
        """Apply a transition and return the previous state."""
        if target == self._state:
            return self._state
        if not self.can(target):
            raise InvalidTransition(self._state, target)
        previous = self._state
        self._state = target
        return previous

    @property
    def terminal(self) -> bool:
        return self._state == S.COMPLETED
