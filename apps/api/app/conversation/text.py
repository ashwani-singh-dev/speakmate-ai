"""Text utilities for streamed model output: sentence chunking and sanitising.

Model output is untrusted. It is displayed as plain text (never HTML) and spoken
by TTS, so markdown, emoji, stage directions and invented speaker labels are
removed, and the reply is cut if the model starts writing the user's lines.
"""

from __future__ import annotations

import re

_ABBREVIATIONS = {
    "mr",
    "mrs",
    "ms",
    "dr",
    "prof",
    "sr",
    "jr",
    "st",
    "vs",
    "etc",
    "e.g",
    "i.e",
    "approx",
    "dept",
    "inc",
    "ltd",
    "co",
    "u.s",
    "u.k",
    "a.m",
    "p.m",
    "no",
}
_SENTENCE_END = re.compile(r"([.!?…]+[\"')\]]*)(\s+)")
_MAX_CHUNK = 220
_SOFT_BREAK = re.compile(r"[,;:—–]\s")

# A line starting with a speaker label means the model began writing a script.
_FOREIGN_SPEAKER = re.compile(
    r"(?:^|\n)\s*(?:user|you|human|me|candidate|interviewee|client|customer|speaker\s*\d*)\s*:",
    re.IGNORECASE,
)
_LEADING_LABEL = re.compile(
    r"^\s*(?:assistant|ai|speakmate|coach|[A-Z][a-z]{1,20}(?: [A-Z][a-z]{1,20})?)\s*:\s+"
)
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ACTION_VERBS = (
    r"smiles?|smiling|laughs?|laughing|chuckles?|grins?|nods?|pauses?|sighs?|winks?|leans?|shrugs?"
)
# Stage directions: *smiles* (an action verb), *leans back in chair* (several words) or (laughs).
# A single emphasised word such as *really* is kept as plain text. Order matters: action verbs,
# then single-word emphasis, then multi-word directions (so asterisks never pair across words).
_ACTION_STAR = re.compile(rf"\*(?:{_ACTION_VERBS})\*", re.IGNORECASE)
_EMPHASIS = re.compile(r"\*([^*\s]+)\*")
_STAGE_MULTI = re.compile(r"\*[^*\n]*\s[^*\n]*\*")
_ACTION_PAREN = re.compile(rf"\((?:{_ACTION_VERBS})[^)]{{0,40}}\)", re.IGNORECASE)
_BRACKETED = re.compile(r"\[[^\]\n]{0,60}\]")
_MARKDOWN = re.compile(r"(\*+|`+|^#{1,6}\s+|^\s*[-•]\s+|^\s*\d+\.\s+)", re.MULTILINE)
_EMOJI = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff\U0001f900-\U0001f9ff️‍]")


class SentenceChunker:
    """Incrementally splits streamed text into speakable sentences."""

    def __init__(self, first_chunk_min_chars: int = 0) -> None:
        self._buffer = ""
        self._emitted = 0
        self._first_min = first_chunk_min_chars

    def feed(self, text: str) -> list[str]:
        self._buffer += text
        out: list[str] = []
        while True:
            sentence = self._take_sentence()
            if sentence is None:
                break
            out.append(sentence)
        return out

    def _take_sentence(self) -> str | None:
        start = 0
        for match in _SENTENCE_END.finditer(self._buffer, start):
            end = match.end(1)
            candidate = self._buffer[:end].strip()
            last_word = re.findall(r"[\w.]+$", self._buffer[: match.start(1)].strip())
            word = last_word[0].lower().rstrip(".") if last_word else ""
            if match.group(1).startswith(".") and (
                word in _ABBREVIATIONS or (len(word) == 1 and word.isalpha())
            ):
                continue
            if self._emitted == 0 and len(candidate) < self._first_min:
                continue
            self._buffer = self._buffer[match.end() :]
            self._emitted += 1
            return candidate
        if len(self._buffer) > _MAX_CHUNK:
            cut = max((m.end() for m in _SOFT_BREAK.finditer(self._buffer, 0, _MAX_CHUNK)), default=0)
            if cut == 0:
                cut = self._buffer.rfind(" ", 0, _MAX_CHUNK) + 1 or _MAX_CHUNK
            candidate = self._buffer[:cut].strip()
            self._buffer = self._buffer[cut:]
            self._emitted += 1
            return candidate
        return None

    def flush(self) -> list[str]:
        rest = self._buffer.strip()
        self._buffer = ""
        return [rest] if rest else []


def find_foreign_speaker(text: str) -> int | None:
    """Index where the model started writing someone else's line, if any."""
    match = _FOREIGN_SPEAKER.search(text)
    return match.start() if match else None


def sanitize_for_speech(text: str) -> str:
    text = _LEADING_LABEL.sub("", text)
    text = _BOLD.sub(lambda m: m.group(1) or m.group(2), text)
    text = _ACTION_STAR.sub(" ", text)
    text = _EMPHASIS.sub(r"\1", text)
    text = _STAGE_MULTI.sub(" ", text)
    text = _ACTION_PAREN.sub(" ", text)
    text = _BRACKETED.sub(" ", text)
    text = _MARKDOWN.sub("", text)
    text = _EMOJI.sub("", text)
    text = text.replace("\n", " ")
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    return text


def count_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9À-￿]+(?:['’][A-Za-z]+)?", text))
