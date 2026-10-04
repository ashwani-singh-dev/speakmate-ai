from __future__ import annotations

from app.conversation.context import HistoryTurn, build_messages
from app.conversation.text import SentenceChunker, count_words, find_foreign_speaker, sanitize_for_speech


def stream(text: str, size: int = 3) -> list[str]:
    chunker = SentenceChunker()
    out: list[str] = []
    for i in range(0, len(text), size):
        out += chunker.feed(text[i : i + size])
    return out + chunker.flush()


def test_chunker_splits_sentences_incrementally() -> None:
    assert stream("Hello there! How are you today? I'm fine.") == [
        "Hello there!",
        "How are you today?",
        "I'm fine.",
    ]


def test_chunker_keeps_abbreviations_and_decimals() -> None:
    assert stream("I met Dr. Smith at 3.5 p.m. yesterday. It was great.") == [
        "I met Dr. Smith at 3.5 p.m. yesterday.",
        "It was great.",
    ]


def test_chunker_splits_very_long_text_at_soft_breaks() -> None:
    long = "word, " * 60 + "end."
    chunks = stream(long, size=20)
    assert all(len(c) <= 230 for c in chunks)
    assert " ".join(chunks).replace("  ", " ").startswith("word, word")


def test_sanitize_removes_markdown_emoji_and_stage_directions() -> None:
    raw = "**Great** question! 😊 *smiles* Let's talk about `deploys` (laughs) [you were interrupted here]"
    assert sanitize_for_speech(raw) == "Great question! Let's talk about deploys"


def test_sanitize_keeps_emphasised_words_and_drops_actions() -> None:
    assert sanitize_for_speech("I *really* like that. *leans back in chair* So, tell me more.") == (
        "I really like that. So, tell me more."
    )
    assert sanitize_for_speech("*nods* Sure, go on.") == "Sure, go on."
    assert sanitize_for_speech("- First point\n- Second point") == "First point Second point"


def test_sanitize_strips_speaker_label() -> None:
    assert sanitize_for_speech("Interviewer: Tell me about yourself.") == "Tell me about yourself."
    assert sanitize_for_speech('"Quoted reply."') == "Quoted reply."


def test_foreign_speaker_detected() -> None:
    assert find_foreign_speaker("Sure thing.\nUser: I think so") == len("Sure thing.")
    assert find_foreign_speaker("You: nope") == 0
    assert find_foreign_speaker("Thank you: that's helpful") is None


def test_count_words_handles_contractions() -> None:
    assert count_words("I'm here, aren't you? 3 apps.") == 6


def test_context_window_is_bounded_and_annotated() -> None:
    history = [HistoryTurn(role="user" if i % 2 else "assistant", text=f"turn {i}") for i in range(30)]
    messages = build_messages("SYSTEM", history, max_turns=6)
    assert messages[0].role == "system"
    assert "omitted" in messages[0].content
    assert len(messages) <= 7
    assert messages[1].role == "user"  # window never starts with an assistant turn when truncated
    assert messages[-1].content == "turn 29"


def test_interrupted_assistant_turn_is_marked() -> None:
    history = [HistoryTurn("assistant", "Long answer", status="interrupted"), HistoryTurn("user", "Wait")]
    messages = build_messages("S", history, max_turns=10)
    assert messages[1].content.endswith("[you were interrupted here]")
