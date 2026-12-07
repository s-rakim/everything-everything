"""Turns raw Whisper output into text that is ready to drop into a document.

Handles spacing between chunks, capitalisation after line breaks, and a few
voice commands ("new line", "new paragraph", "scratch that").
"""

import re
from dataclasses import dataclass, field

_END = ".!?"
_NO_SPACE_BEFORE = ".,;:!?)%"

_SPOKEN_PUNCT = [
    (r"full stop|period", "."),
    (r"comma", ","),
    (r"question mark", "?"),
    (r"exclamation (?:mark|point)", "!"),
    (r"semi[- ]?colon", ";"),
    (r"colon", ":"),
    (r"ellipsis", "..."),
]

# Whole-utterance commands. Short phrases get misheard a lot, so accept the usual variants.
_UNDO = re.compile(r"\W*(?:s?cratch|scrap|delete|undo|remove) (?:that|this)\W*", re.I)
_ENTER = re.compile(r"\W*(?:press enter|send message|hit enter)\W*", re.I)


@dataclass
class Result:
    kind: str  # "insert", "undo", "key" or "none"
    text: str = ""
    count: int = 0  # characters to delete when kind == "undo"


@dataclass
class Formatter:
    commands: bool = True
    spoken_punct: bool = False
    last: str = ""
    _stack: list = field(default_factory=list)

    def reset(self):
        """Forget context, e.g. when a new dictation session starts somewhere else."""
        self.last = ""
        self._stack.clear()

    def process(self, raw: str) -> Result:
        raw = raw.strip()
        if not raw:
            return Result("none")

        if self.commands and _UNDO.fullmatch(raw):
            if not self._stack:
                return Result("none")
            text, previous_last = self._stack.pop()
            self.last = previous_last
            return Result("undo", count=len(text))

        if self.commands and _ENTER.fullmatch(raw):
            self._stack.append(("\n", self.last))
            self.last = "\n"
            return Result("key", text="enter")

        text = raw
        if self.spoken_punct:
            text = self._spoken_punctuation(text)
        if self.commands:
            text = self._structure(text)
        text = self._tidy(text)
        if not text.strip(" \t"):
            return Result("none")

        if self.last and (self.last in "\n" or self.last in _END):
            text = self._capitalise(text)

        needs_space = (
            self.last
            and self.last != "\n"
            and not text[0].isspace()
            and text[0] not in _NO_SPACE_BEFORE
        )
        if needs_space:
            text = " " + text

        self._stack.append((text, self.last))
        self.last = text[-1]
        return Result("insert", text=text)

    @staticmethod
    def _spoken_punctuation(text: str) -> str:
        for words, mark in _SPOKEN_PUNCT:
            text = re.sub(rf"\s*\b(?:{words})\b[.,!?]?", mark, text, flags=re.I)
        text = re.sub(r"\s*\bopen (?:paren|parenthesis|bracket)\b[.,]?\s*", " (", text, flags=re.I)
        text = re.sub(r"\s*\bclose (?:paren|parenthesis|bracket)\b[.,]?", ")", text, flags=re.I)
        text = re.sub(r"\s*\bopen quote\b[.,]?\s*", ' "', text, flags=re.I)
        text = re.sub(r"\s*\bclose quote\b[.,]?", '"', text, flags=re.I)
        return text

    @staticmethod
    def _structure(text: str) -> str:
        text = re.sub(r"\s*\bnew paragraph\b[.,!?]?\s*", "\n\n", text, flags=re.I)
        text = re.sub(r"\s*\bnew ?line\b[.,!?]?\s*", "\n", text, flags=re.I)
        return text

    @staticmethod
    def _tidy(text: str) -> str:
        text = re.sub(r"(?<!\.)\.\.(?!\.)", ".", text)  # "Hello.." -> "Hello." but "..." stays
        text = re.sub(r"([,?!])\1+", r"\1", text)
        text = re.sub(r"[,;:]+(?=\n)", "", text)  # stray comma before a line break
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n[ \t]+", "\n", text)
        text = re.sub(r"\n([a-z])", lambda m: "\n" + m.group(1).upper(), text)
        return text

    @staticmethod
    def _capitalise(text: str) -> str:
        i = next((n for n, c in enumerate(text) if c.isalpha()), None)
        if i is None:
            return text
        return text[:i] + text[i].upper() + text[i + 1:]
