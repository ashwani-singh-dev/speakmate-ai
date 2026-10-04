from __future__ import annotations

from typing import Any

from app.feedback.evaluator import FeedbackEvaluator
from app.feedback.evidence import find_excerpt, validate_feedback_evidence
from app.feedback.metrics import TurnView, calculate_transcript_metrics
from app.providers.base import ChatMessage, ProviderError
from app.providers.llm.fake import FakeLanguageModel

TURNS = [
    TurnView("a1", 0, "assistant", "Hi! I'm Priya. How do you know the host?"),
    TurnView(
        "u1",
        1,
        "user",
        "Um, we, like, worked together at a startup a few years ago. It was, you know, intense.",
        speech_duration_ms=12_000,
    ),
    TurnView("a2", 2, "assistant", "Oh nice, what did the startup do?"),
    TurnView(
        "u2",
        3,
        "user",
        "We built scheduling software for clinics. What do you do?",
        speech_duration_ms=11_000,
    ),
    TurnView("a3", 4, "assistant", "I teach primary school. Do you cook?"),
    TurnView("u3", 5, "user", "Yes.", speech_duration_ms=900),
    TurnView(
        "u4",
        6,
        "user",
        "I mostly cook pasta on weekends because it's quick and my friends love it.",
        speech_duration_ms=9_000,
    ),
]


def test_metrics_are_counted_from_transcript() -> None:
    m = calculate_transcript_metrics(TURNS)
    assert m.user_turns == 4
    assert m.assistant_turns == 3
    assert m.filler_by_term == {"um / uh": 1, "like": 1, "you know": 1}
    assert m.questions_asked == 1
    assert [s.turn_id for s in m.short_answers] == ["u3"]
    assert m.long_answers == []
    # 4 timed turns, 32.9 s of speech → pace reported
    assert m.words_per_minute is not None
    assert 50 < m.words_per_minute < 80


def test_pace_withheld_without_enough_timed_speech() -> None:
    m = calculate_transcript_metrics(TURNS[:2])
    assert m.words_per_minute is None
    assert any("30 seconds" in n for n in m.notes)


def test_excerpt_must_be_verbatim() -> None:
    turn = TURNS[3]
    assert find_excerpt(turn, "built   scheduling software") is not None
    assert find_excerpt(turn, "“We built scheduling software for clinics.”") is not None
    assert find_excerpt(turn, "we made scheduling software") is None  # paraphrase rejected
    assert find_excerpt(turn, "We") is None  # too short to be meaningful evidence


def test_excerpt_offsets_map_to_original_text() -> None:
    turn = TurnView("t", 0, "user", "I  really   enjoyed the  “team” lunch.")
    span = find_excerpt(turn, 'enjoyed the "team" lunch')
    assert span is not None
    assert turn.text[span[0] : span[1]] == "enjoyed the  “team” lunch"


def test_validate_prefers_hinted_turn_and_filters_speaker() -> None:
    hit = validate_feedback_evidence(TURNS, "what did the startup do", turn_number=3, speaker=None)
    assert hit is not None and hit.turn_id == "a2"
    assert validate_feedback_evidence(TURNS, "what did the startup do", speaker="user") is None


def coaching(messages: list[ChatMessage]) -> dict[str, Any]:
    return {
        "summary": "You shared concrete details about your work and asked a question back.",
        "items": [
            {
                "category": "strength",
                "observation": "You gave a specific example of your past work.",
                "evidence": [{"turn": 4, "quote": "We built scheduling software for clinics"}],
                "suggestion": "Keep using concrete examples.",
                "alternative_wording": None,
            },
            {
                "category": "clarity",
                "observation": "You described the startup as a big success.",
                "evidence": [{"turn": 2, "quote": "it was a huge success for everyone"}],  # fabricated
                "suggestion": "Explain results.",
                "alternative_wording": None,
            },
            {
                "category": "word_choice",
                "observation": "You seemed nervous at the start.",  # trait claim
                "evidence": [{"turn": 2, "quote": "worked together at a startup"}],
                "suggestion": "Relax.",
                "alternative_wording": None,
            },
            {
                "category": "follow_up_question",
                "observation": "Priya mentioned teaching; you could ask about it.",
                "evidence": [{"turn": 5, "quote": "I teach primary school"}],
                "suggestion": "Ask what age group she teaches.",
                "alternative_wording": None,
            },
        ],
        "objectives": [
            {
                "objective": "Ask questions back to show interest",
                "status": "demonstrated",
                "evidence": [{"turn": 4, "quote": "What do you do?"}],
            },
            {"objective": "Find shared interests", "status": "not_observed", "evidence": []},
            {
                "objective": "Give answers with a detail",
                "status": "partly",
                "evidence": [{"turn": 6, "quote": "Yes, I love cooking pasta"}],
            },  # fabricated → discarded
        ],
        "next_exercise": {
            "title": "Ask two follow-ups",
            "instructions": "In your next chat, ask two follow-up questions about what your partner says.",
        },
    }


async def test_evaluator_keeps_only_evidence_backed_items() -> None:
    llm = FakeLanguageModel(json_reply=coaching)
    evaluation = await FeedbackEvaluator(llm).evaluate_transcript(
        TURNS,
        scenario={"title": "Party", "goal": "Keep it going", "ai_role": "Priya"},
        objectives=["Ask questions back to show interest"],
        intensity="detailed",
    )
    assert evaluation.ai_status == "ready"
    ai = [i for i in evaluation.items if i.kind == "ai_suggestion"]
    titles = [(i.category, i.observation) for i in ai]
    assert ("strength", "You gave a specific example of your past work.") in titles
    assert all("huge success" not in i.observation for i in ai)
    assert all("nervous" not in i.observation for i in ai)
    # partner quote allowed for follow-up opportunities
    follow = next(i for i in ai if i.category == "follow_up_question")
    assert follow.evidence[0].speaker == "assistant"
    objectives = [i for i in ai if i.category == "objective"]
    assert {o.observation for o in objectives} == {
        "Demonstrated in this conversation.",
        "Not observed in this conversation.",
    }
    assert evaluation.discarded_items == 3  # fabricated quote, trait claim, fabricated objective evidence
    for item in ai:
        for ev in item.evidence:
            turn = next(t for t in TURNS if t.id == ev.turn_id)
            assert turn.text[ev.start : ev.end] == ev.excerpt  # every excerpt is real
    assert evaluation.next_exercise and evaluation.next_exercise["title"] == "Ask two follow-ups"


async def test_evaluator_observed_items_have_real_evidence() -> None:
    evaluation = await FeedbackEvaluator(None).evaluate_transcript(TURNS, scenario={}, objectives=[])
    assert evaluation.ai_status == "skipped"
    kinds = {i.category: i for i in evaluation.items}
    assert kinds["filler_words"].kind == "observed"
    assert any("Um" in e.excerpt for e in kinds["filler_words"].evidence)
    assert kinds["speaking_pace"].kind == "audio"
    assert kinds["short_answers"].evidence[0].excerpt == "Yes."


async def test_insufficient_data_skips_ai() -> None:
    llm = FakeLanguageModel(json_reply=coaching)
    evaluation = await FeedbackEvaluator(llm).evaluate_transcript(TURNS[:2], scenario={}, objectives=[])
    assert evaluation.ai_status == "insufficient_data"
    assert not evaluation.sufficient
    assert llm.calls == []


async def test_llm_failure_is_reported_not_hidden() -> None:
    llm = FakeLanguageModel(
        fail_with=ProviderError("Ollama is not running", code="unreachable", provider="ollama")
    )
    evaluation = await FeedbackEvaluator(llm).evaluate_transcript(TURNS, scenario={}, objectives=[])
    assert evaluation.ai_status == "failed"
    assert evaluation.ai_error == "Ollama is not running"
    assert any(i.kind == "observed" for i in evaluation.items)


async def test_malformed_model_output_is_rejected() -> None:
    llm = FakeLanguageModel(json_reply=lambda _m: {"summary": "x", "items": [{"category": "nonsense"}]})
    evaluation = await FeedbackEvaluator(llm).evaluate_transcript(TURNS, scenario={}, objectives=[])
    assert evaluation.ai_status == "failed"
    assert all(i.kind != "ai_suggestion" for i in evaluation.items)


def test_summary_is_composed_only_from_validated_items() -> None:
    from app.feedback.evaluator import DraftEvidence, DraftItem, compose_summary

    evidence = [DraftEvidence("u2", "user", "We built scheduling software", 0, 28)]
    items = [
        DraftItem(
            "ai_suggestion", "strength", "What worked well", "You gave a concrete example.", evidence=evidence
        ),
        DraftItem(
            "ai_suggestion",
            "clarity",
            "Clarity",
            "Long sentence.",
            suggestion="Lead with the point.",
            evidence=evidence,
        ),
        DraftItem(
            "ai_suggestion", "objective", "Find shared interests", "Not observed in this conversation."
        ),
    ]
    assert (
        compose_summary(items) == "What worked: You gave a concrete example. Focus next: Lead with the point."
    )
    assert compose_summary(items[2:]) == "Focus next: Find shared interests — it didn't come up this time."
    assert compose_summary([]) is None


def test_leaked_field_names_are_removed() -> None:
    from app.feedback.evaluator import _clean

    assert _clean("alternative_wording: Consider asking a question.") == "Consider asking a question."
    assert _clean('Try: suggestion: "Lead with the point."') == "Lead with the point."
    assert _clean("   ") is None
