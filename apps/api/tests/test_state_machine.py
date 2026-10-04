from __future__ import annotations

import pytest

from app.conversation.state_machine import TRANSITIONS, ConversationState, InvalidTransition, StateMachine

S = ConversationState


def test_happy_path_voice_turn() -> None:
    sm = StateMachine()
    for target in (S.READY, S.LISTENING, S.TRANSCRIBING, S.THINKING, S.SPEAKING, S.READY):
        sm.transition(target)
    assert sm.state == S.READY


def test_cannot_speak_before_thinking() -> None:
    sm = StateMachine(S.LISTENING)
    with pytest.raises(InvalidTransition):
        sm.transition(S.SPEAKING)


def test_completed_is_terminal() -> None:
    sm = StateMachine(S.READY)
    sm.transition(S.COMPLETED)
    assert sm.terminal
    for target in S:
        if target != S.COMPLETED:
            with pytest.raises(InvalidTransition):
                sm.transition(target)


def test_every_non_terminal_state_can_end_and_fail() -> None:
    for state, targets in TRANSITIONS.items():
        if state == S.COMPLETED:
            continue
        assert S.COMPLETED in targets, state
        if state != S.ERROR:
            assert S.ERROR in targets, state


def test_interrupt_paths() -> None:
    for start in (S.THINKING, S.SPEAKING):
        sm = StateMachine(start)
        sm.transition(S.INTERRUPTED)
        sm.transition(S.LISTENING)
        assert sm.state == S.LISTENING


def test_same_state_transition_is_noop() -> None:
    sm = StateMachine(S.READY)
    assert sm.transition(S.READY) == S.READY
