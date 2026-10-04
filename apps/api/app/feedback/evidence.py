"""Evidence validation: an excerpt is accepted only if it appears verbatim in a turn.

Matching ignores case, whitespace runs, curly-vs-straight quotes and surrounding
punctuation — nothing else. There is no fuzzy matching, so an excerpt the model
paraphrased or invented is rejected rather than "corrected".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.feedback.metrics import TurnView

MIN_EXCERPT_CHARS = 8
MIN_EXCERPT_WORDS = 2
_QUOTE_MAP = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
_TRIM = " \t\n\"'.,;:!?…-()[]"


@dataclass(frozen=True, slots=True)
class ValidatedEvidence:
    turn_id: str
    sequence: int
    speaker: str
    excerpt: str
    start: int
    end: int


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """Lower-case, unify quotes and collapse whitespace, keeping an index map."""
    out: list[str] = []
    index: list[int] = []
    previous_space = True
    for i, ch in enumerate(text.translate(_QUOTE_MAP)):
        if ch.isspace():
            if previous_space:
                continue
            out.append(" ")
            index.append(i)
            previous_space = True
        else:
            out.append(ch.lower())
            index.append(i)
            previous_space = False
    return "".join(out), index


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_QUOTE_MAP)).strip().lower()


def find_excerpt(turn: TurnView, excerpt: str) -> tuple[int, int] | None:
    needle = _normalise(excerpt).strip(_TRIM)
    if len(needle) < MIN_EXCERPT_CHARS or len(needle.split()) < MIN_EXCERPT_WORDS:
        return None
    haystack, index = _normalise_with_map(turn.text)
    pos = haystack.find(needle)
    if pos < 0:
        return None
    start = index[pos]
    end = index[pos + len(needle) - 1] + 1
    return start, end


def validate_feedback_evidence(
    turns: list[TurnView],
    excerpt: str,
    *,
    turn_number: int | None = None,
    speaker: str | None = None,
) -> ValidatedEvidence | None:
    """Locate `excerpt` in the transcript. `turn_number` is the 1-based number shown to the model."""
    candidates = turns
    if speaker in ("user", "assistant"):
        candidates = [t for t in turns if t.role == speaker]
    ordered: list[TurnView] = []
    if turn_number is not None and 1 <= turn_number <= len(turns):
        hinted = turns[turn_number - 1]
        if hinted in candidates:
            ordered.append(hinted)
    ordered += [t for t in candidates if t not in ordered]
    for turn in ordered:
        span = find_excerpt(turn, excerpt)
        if span is not None:
            start, end = span
            return ValidatedEvidence(turn.id, turn.sequence, turn.role, turn.text[start:end], start, end)
    return None


def excerpt_window(text: str, start: int, end: int, *, context_words: int = 6) -> tuple[int, int]:
    """Widen a span to include a few surrounding words (for showing a filler in context)."""
    left = text[:start].split(" ")
    right = text[end:].split(" ")
    new_start = max(0, start - len(" ".join(left[-context_words:])))
    new_end = min(len(text), end + len(" ".join(right[: context_words + 1])))
    return new_start, new_end
