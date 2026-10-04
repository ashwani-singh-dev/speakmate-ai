"""Deterministic transcript and audio metrics.

Everything here is computed directly from stored turns. Nothing is estimated by a
model. Audio-derived values (speaking pace) are reported only when enough timed
speech exists, and are labelled approximate because they include short pauses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from app.conversation.text import count_words

METHOD_VERSION = "metrics-v1"
RULES_PATH = Path(__file__).with_name("filler_rules.yaml")

LONG_ANSWER_WORDS = 150
SHORT_ANSWER_WORDS = 3
# Speaking pace is only reported with at least this much timed speech.
MIN_TIMED_SPEECH_MS = 30_000
MIN_TIMED_TURNS = 3

_QUESTION_SENTENCE = re.compile(r"[^.!?]*\?")
# Indirect questions ("I'd love to know what…") request information without a question mark.
_INDIRECT_QUESTION = re.compile(
    r"\b(?:I(?:'d| would) (?:love|like) to (?:know|hear|learn)|"
    r"I(?:'m| am| was) (?:curious|wondering)(?: about)? (?:how|what|why|whether|if|when|where|who|which)|"
    r"(?:could|can|would) you (?:tell|explain|walk|share|describe)|tell me (?:about|more)|"
    r"I(?:'d| would) be interested to (?:know|hear))\b[^.!?]*[.!?]?",
    re.IGNORECASE,
)
_INTERROGATIVE_START = re.compile(
    r"^(?:what|why|how|when|where|who|which|could you|can you|would you|do you|did you|are you|is there|"
    r"have you|will you|should we|shall we)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class TurnView:
    id: str
    sequence: int
    role: str
    text: str
    source: str = "voice"
    speech_duration_ms: int | None = None
    audio_duration_ms: int | None = None


@dataclass(frozen=True, slots=True)
class Span:
    turn_id: str
    sequence: int
    start: int
    end: int
    label: str


@dataclass(slots=True)
class TranscriptMetrics:
    method_version: str
    user_turns: int
    assistant_turns: int
    user_words: int
    avg_words_per_turn: float | None
    longest_turn_words: int
    longest_turn_id: str | None
    filler_count: int
    filler_by_term: dict[str, int]
    filler_per_100_words: float | None
    filler_spans: list[Span]
    questions_asked: int
    question_spans: list[Span]
    long_answers: list[Span]
    short_answers: list[Span]
    timed_speech_ms: int | None
    timed_words: int | None
    words_per_minute: float | None
    filler_per_minute: float | None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class FillerRule:
    term: str
    kind: str
    pattern: re.Pattern[str]


@lru_cache(maxsize=4)
def load_filler_rules(path: Path = RULES_PATH, language: str = "en") -> tuple[FillerRule, ...]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    rules = data.get("languages", {}).get(language, [])
    return tuple(
        FillerRule(
            term=r["term"], kind=r["kind"], pattern=re.compile(r["pattern"], re.IGNORECASE | re.MULTILINE)
        )
        for r in rules
    )


def find_fillers(turn: TurnView, rules: tuple[FillerRule, ...]) -> list[Span]:
    spans: list[Span] = []
    taken: list[tuple[int, int]] = []
    for rule in rules:
        for match in rule.pattern.finditer(turn.text):
            start, end = match.span()
            if end <= start or any(s < end and start < e for s, e in taken):
                continue
            taken.append((start, end))
            spans.append(Span(turn.id, turn.sequence, start, end, rule.term))
    return sorted(spans, key=lambda s: s.start)


def find_questions(turn: TurnView) -> list[Span]:
    spans = [
        Span(
            turn.id,
            turn.sequence,
            m.start() + (len(m.group()) - len(m.group().lstrip())),
            m.end(),
            "question",
        )
        for m in _QUESTION_SENTENCE.finditer(turn.text)
    ]
    for match in _INDIRECT_QUESTION.finditer(turn.text):
        if not any(sp.start <= match.start() < sp.end for sp in spans):
            spans.append(Span(turn.id, turn.sequence, match.start(), match.end(), "indirect question"))
    if not spans:
        # Transcripts sometimes miss question marks; fall back to an interrogative opening.
        stripped = turn.text.strip()
        if _INTERROGATIVE_START.match(stripped):
            first = re.split(r"(?<=[.!])\s", stripped, maxsplit=1)[0]
            offset = turn.text.find(first)
            spans.append(Span(turn.id, turn.sequence, offset, offset + len(first), "question"))
    return sorted(spans, key=lambda sp: sp.start)


def calculate_transcript_metrics(turns: list[TurnView], language: str = "en") -> TranscriptMetrics:
    rules = load_filler_rules(RULES_PATH, language)
    user = [t for t in turns if t.role == "user"]
    assistant = [t for t in turns if t.role == "assistant"]
    words = {t.id: count_words(t.text) for t in user}
    user_words = sum(words.values())

    filler_spans: list[Span] = []
    question_spans: list[Span] = []
    long_answers: list[Span] = []
    short_answers: list[Span] = []
    previous: TurnView | None = None
    for turn in turns:
        if turn.role == "user":
            filler_spans += find_fillers(turn, rules)
            question_spans += find_questions(turn)
            n = words[turn.id]
            if n > LONG_ANSWER_WORDS:
                long_answers.append(Span(turn.id, turn.sequence, 0, len(turn.text), f"{n} words"))
            # A very short reply to a question from the partner.
            if (
                n <= SHORT_ANSWER_WORDS
                and previous is not None
                and previous.role == "assistant"
                and "?" in previous.text
            ):
                short_answers.append(Span(turn.id, turn.sequence, 0, len(turn.text), f"{n} words"))
        previous = turn

    by_term: dict[str, int] = {}
    for span in filler_spans:
        by_term[span.label] = by_term.get(span.label, 0) + 1

    timed = [t for t in user if t.source == "voice" and t.speech_duration_ms]
    timed_ms = sum(t.speech_duration_ms or 0 for t in timed)
    timed_words = sum(words[t.id] for t in timed)
    notes: list[str] = []
    wpm: float | None = None
    fpm: float | None = None
    if len(timed) >= MIN_TIMED_TURNS and timed_ms >= MIN_TIMED_SPEECH_MS:
        minutes = timed_ms / 60_000
        wpm = round(timed_words / minutes, 1)
        timed_ids = {t.id for t in timed}
        timed_fillers = sum(1 for s in filler_spans if s.turn_id in timed_ids)
        fpm = round(timed_fillers / minutes, 2)
    else:
        notes.append("Speaking pace needs at least 3 spoken answers and 30 seconds of recognised speech.")

    longest = max(user, key=lambda t: words[t.id], default=None)
    return TranscriptMetrics(
        method_version=METHOD_VERSION,
        user_turns=len(user),
        assistant_turns=len(assistant),
        user_words=user_words,
        avg_words_per_turn=round(user_words / len(user), 1) if user else None,
        longest_turn_words=words[longest.id] if longest else 0,
        longest_turn_id=longest.id if longest else None,
        filler_count=len(filler_spans),
        filler_by_term=by_term,
        filler_per_100_words=round(len(filler_spans) * 100 / user_words, 2) if user_words else None,
        filler_spans=filler_spans,
        questions_asked=len(question_spans),
        question_spans=question_spans,
        long_answers=long_answers,
        short_answers=short_answers,
        timed_speech_ms=timed_ms or None,
        timed_words=timed_words or None,
        words_per_minute=wpm,
        filler_per_minute=fpm,
        notes=notes,
    )
